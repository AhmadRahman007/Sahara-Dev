"""
M1b: where is each field in the document's text? Token classification with DistilBERT.

    python train_extractor.py                       # full training (GPU: Colab T4 about 15 min)
    python train_extractor.py --smoke               # tiny local model, a few hundred documents: checks the
                                                    # whole script works (no download needed)

1. Labels. Every token gets B-<FIELD> (first token of a field), I-<FIELD> (the rest) or O, from the character
   spans in the data, using the tokenizer's offsets. 24 fields (gen/common.py LABELS) -> 49 tags.
1b. Tables. Before the model reads a document, every number in a table gets its column header written in front of it
   ("<Tax> 433,518"), so the model knows which column it sits under (linearize.py). Values keep their characters;
   spans are moved into the prepared text for training and mapped back to the original for reading.
2. Long documents. More than 512 tokens: overlapping windows (stride 128), so every part is seen. When windows
   overlap, each token keeps the prediction from the window where it sits furthest from the edge.
3. Training. Hugging Face Trainer, AdamW, linear decay, the best epoch by token-level F1 on val.
4. Reading the fields back. Consecutive tokens with the same field become one span (character offsets back into the
   text), never across a line break or a column gap; each span is grown to the whole number or word it touches.
   A field found more than once keeps its most confident span.
5. Scoring. score.py, the same comparison the rules baseline uses: val, test_synthetic (layouts never trained on)
   test_ocr (through Tesseract), and test_v2 / test_v2_ocr (13 layouts written after the first results were analysed).
   results/m1b_eval.json, predictions in results/pred_m1b_<split>.jsonl.
6. Saving. models/m1b/ (weights, tokenizer, labels) and models/m1b/onnx/model_quantized.onnx (int8), which the
   app runs in the browser with transformers.js.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
from pathlib import Path

import numpy as np
import torch

from gen.common import LABELS
from linearize import back, forward_map, linearize
from score import score

HERE = Path(__file__).resolve().parent
DATA, RESULTS, MODELS = HERE / "data", HERE / "results", HERE / "models"

TAGS = ["O"] + [f"{p}-{l}" for l in LABELS for p in ("B", "I")]
TAG2ID = {t: i for i, t in enumerate(TAGS)}


def load(split, limit=None):
    p = DATA / f"{split}.jsonl"
    if not p.exists():
        return []
    rows = [json.loads(l) for l in open(p, encoding="utf-8")]
    return rows[:limit] if limit else rows


# ------------------------------------------------------------------------------------------------------------
# 1-2. Tokens, tags and windows
# ------------------------------------------------------------------------------------------------------------
def prepared(rows):
    """Rows with the table-aware text (linearize.py) and their spans moved into it."""
    out = []
    for r in rows:
        text, m = linearize(r["text"])
        f = forward_map(m, len(r["text"]))
        spans = [{**s, "start": f[s["start"]], "end": f[s["end"] - 1] + 1} for s in r.get("spans", [])]
        out.append({**r, "text": text, "spans": spans, "_map": m, "_orig": r["text"]})
    return out


def encode(tok, rows, max_len, stride, with_labels=True):
    """One item per window: input_ids, attention_mask, labels (-100 on special tokens), plus where it came from.
    Rows must already be prepared()."""
    enc = tok([r["text"] for r in rows], truncation=True, max_length=max_len, stride=stride,
              return_overflowing_tokens=True, return_offsets_mapping=True)
    items = []
    for w, doc_i in enumerate(enc["overflow_to_sample_mapping"]):
        row = rows[doc_i]
        offsets = enc["offset_mapping"][w]
        item = {"input_ids": enc["input_ids"][w], "attention_mask": enc["attention_mask"][w], "doc": doc_i, "offsets": offsets}
        if with_labels:
            spans = sorted(row["spans"], key=lambda s: s["start"])
            labels, prev_span = [], None
            for (s, e) in offsets:
                if s == e:  # special token ([CLS], [SEP], padding)
                    labels.append(-100)
                    prev_span = None
                    continue
                hit = next((k for k, sp in enumerate(spans) if sp["start"] <= s < sp["end"]), None)
                if hit is None:
                    labels.append(TAG2ID["O"])
                else:
                    prefix = "I" if hit == prev_span else "B"
                    labels.append(TAG2ID[f"{prefix}-{spans[hit]['label']}"])
                prev_span = hit
            item["labels"] = labels
        items.append(item)
    return items


class Windows(torch.utils.data.Dataset):
    def __init__(self, items):
        self.items = items

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        it = self.items[i]
        return {k: it[k] for k in ("input_ids", "attention_mask", "labels") if k in it}


# ------------------------------------------------------------------------------------------------------------
# 4. From token predictions back to fields
# ------------------------------------------------------------------------------------------------------------
COLUMN_GAP = re.compile(r"\n|\t| {2,}")  # never join tokens across a line break or a column gap
EDGE_PUNCT = ":;,."
CURRENCY = re.compile(r"(?i)^(rs\.?|pkr)")
VALUE_CHAR = re.compile(r"[A-Za-z0-9,./\-]")  # what a value can be made of (not "|", brackets or other OCR junk)
NUMBER_CHAR = re.compile(r"[0-9,.]")


ID_LABELS = {"ISSUER_NTN", "BUYER_NTN", "STRN", "ACCOUNT", "REF"}
ID_CHAR = re.compile(r"[A-Za-z0-9\-/]")


def whole(text, s, e, label=None):
    """Grow a span to the whole number or word it starts and ends in ("3971" -> "713971", "dus Motor" -> "Indus
    Motor"), then drop what isn't the value: "Rs." / "PKR" in front, "/-" behind, and ':' ';' ',' '.' at either end.
    A number grows only through digits, ',' and '.', so OCR glue like "1,886,317.00.was" stays "1,886,317.00".
    NTN, STRN, account and reference numbers grow through letters, digits, '-' and '/' ("323910" -> "323910-5")."""
    if label in ID_LABELS:
        while s > 0 and ID_CHAR.match(text[s - 1]):
            s -= 1
        while e < len(text) and ID_CHAR.match(text[e]):
            e += 1
        while e > s and text[e - 1] in "-/.,:;":
            e -= 1
        while s < e and text[s] in "-/.,:;":
            s += 1
        return s, e
    numeric = any(c.isdigit() for c in text[s:e]) and not any(c.isalpha() for c in text[s:e])
    ok = NUMBER_CHAR if numeric else VALUE_CHAR
    while s > 0 and ok.match(text[s - 1]):
        s -= 1
    while e < len(text) and ok.match(text[e]):
        e += 1
    m = CURRENCY.match(text[s:e])
    if m and e - s > len(m.group()) and (text[s + len(m.group())].isdigit() or text[s + len(m.group())] in "-. "):
        s += len(m.group())
    changed = True
    while changed and e > s:
        changed = False
        if text[s:e].endswith("/-"):
            e -= 2
            changed = True
        while e > s and text[e - 1] in EDGE_PUNCT:
            e -= 1
            changed = True
    while s < e and text[s] in EDGE_PUNCT + "-":
        s += 1
    return s, e


def predict_fields(model, tok, rows, max_len, stride, batch=32, device="cpu"):
    """{doc id: {FIELD: value}} plus the spans with their confidence (offsets in the original text)."""
    rows = prepared(rows)
    items = encode(tok, rows, max_len, stride, with_labels=False)
    model.eval()
    # per document: per character-offset token -> (distance from window edge, probs)
    best: list[dict] = [dict() for _ in rows]
    for b in range(0, len(items), batch):
        chunk = items[b:b + batch]
        width = max(len(x["input_ids"]) for x in chunk)
        ids = torch.tensor([x["input_ids"] + [tok.pad_token_id] * (width - len(x["input_ids"])) for x in chunk], device=device)
        att = torch.tensor([x["attention_mask"] + [0] * (width - len(x["attention_mask"])) for x in chunk], device=device)
        with torch.no_grad():
            probs = torch.softmax(model(input_ids=ids, attention_mask=att).logits, -1).cpu().numpy()
        for x, p in zip(chunk, probs):
            n = len(x["input_ids"])
            for j, (s, e) in enumerate(x["offsets"]):
                if s == e:
                    continue
                edge = min(j, n - 1 - j)
                cur = best[x["doc"]].get((s, e))
                if cur is None or edge > cur[0]:
                    best[x["doc"]][(s, e)] = (edge, p[j])
    out, spans_out = {}, {}
    for row, toks in zip(rows, best):
        spans = []  # [label, start, end, [probs]]
        for (s, e), (_, p) in sorted(toks.items()):
            k = int(p.argmax())
            tag = TAGS[k]
            if tag == "O":
                continue
            prefix, label = tag.split("-", 1)
            gap = row["text"][spans[-1][2]:s] if spans else ""
            if spans and spans[-1][0] == label and (prefix == "I" or gap.strip() == "") and not COLUMN_GAP.search(gap):
                spans[-1][2] = e
                spans[-1][3].append(float(p[k]))
            else:
                spans.append([label, s, e, [float(p[k])]])
        orig, m = row["_orig"], row["_map"]
        mapped = []
        for l, s, e, ps in spans:
            b = back(m, s, e, len(orig))
            if b:
                mapped.append([l, *whole(orig, b[0], b[1], l), ps])
        spans = mapped
        fields, conf = {}, {}
        for label, s, e, ps in spans:
            c = float(np.mean(ps))
            if c > conf.get(label, -1):
                fields[label] = orig[s:e].strip()
                conf[label] = c
        out[row["id"]] = fields
        spans_out[row["id"]] = [{"label": l, "start": s, "end": e, "confidence": round(float(np.mean(ps)), 4)} for l, s, e, ps in spans]
    return out, spans_out


# ------------------------------------------------------------------------------------------------------------
# Token-level F1 for choosing the best epoch
# ------------------------------------------------------------------------------------------------------------
def token_f1(eval_pred):
    logits, labels = eval_pred
    pred = logits.argmax(-1)
    mask = labels != -100
    p, y = pred[mask], labels[mask]
    tp = np.sum((p == y) & (y != 0))
    fp = np.sum((p != y) & (p != 0))
    fn = np.sum((p != y) & (y != 0))
    prec, rec = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {"f1": 2 * prec * rec / max(1e-9, prec + rec), "precision": prec, "recall": rec}


# ------------------------------------------------------------------------------------------------------------
# A tiny local model for --smoke (no download): WordPiece tokenizer trained on our text + a 2-layer DistilBERT
# ------------------------------------------------------------------------------------------------------------
def smoke_model(train_rows, out_dir: Path):
    from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, trainers
    from transformers import DistilBertConfig, DistilBertForTokenClassification, PreTrainedTokenizerFast

    t = Tokenizer(models.WordPiece(unk_token="[UNK]"))
    t.normalizer = normalizers.BertNormalizer(lowercase=False)
    t.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    t.train_from_iterator((r["text"] for r in train_rows), trainers.WordPieceTrainer(
        vocab_size=4000, special_tokens=["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"]))
    from tokenizers.processors import TemplateProcessing
    t.post_processor = TemplateProcessing(single="[CLS] $A [SEP]", special_tokens=[("[CLS]", t.token_to_id("[CLS]")), ("[SEP]", t.token_to_id("[SEP]"))])
    tok = PreTrainedTokenizerFast(tokenizer_object=t, unk_token="[UNK]", pad_token="[PAD]", cls_token="[CLS]", sep_token="[SEP]",
                                  mask_token="[MASK]", model_max_length=512)
    cfg = DistilBertConfig(vocab_size=t.get_vocab_size(), dim=128, hidden_dim=256, n_layers=2, n_heads=2, num_labels=len(TAGS),
                           id2label=dict(enumerate(TAGS)), label2id=TAG2ID)
    return tok, DistilBertForTokenClassification(cfg)


# ------------------------------------------------------------------------------------------------------------
# 6. ONNX export for the browser
# ------------------------------------------------------------------------------------------------------------
def export_onnx(model, tok, out_dir: Path, check_rows=None, max_len=512, stride=128):
    """fp32 and int8 ONNX. The int8 model (what the browser downloads) is scored on real test documents, not just
    compared on one sentence, so the report says exactly what quantisation costs."""
    onnx_dir = out_dir / "onnx"
    onnx_dir.mkdir(parents=True, exist_ok=True)
    model = model.to("cpu").eval()
    sample = tok("Gross Salary 2,450,000", return_tensors="pt")
    torch.onnx.export(model, (sample["input_ids"], sample["attention_mask"]), str(onnx_dir / "model.onnx"),
                      input_names=["input_ids", "attention_mask"], output_names=["logits"],
                      dynamic_axes={"input_ids": {0: "batch", 1: "sequence"}, "attention_mask": {0: "batch", 1: "sequence"},
                                    "logits": {0: "batch", 1: "sequence"}}, opset_version=17, dynamo=False)
    from onnxruntime.quantization import QuantType, quantize_dynamic
    # per-channel int8 weights on the matrix multiplications only (attention and feed-forward); the rest stays fp32
    quantize_dynamic(str(onnx_dir / "model.onnx"), str(onnx_dir / "model_quantized.onnx"), weight_type=QuantType.QInt8,
                     per_channel=True, op_types_to_quantize=["MatMul"])
    import onnxruntime as ort

    class OnnxModel(torch.nn.Module):
        def __init__(self, path):
            super().__init__()
            self.sess = ort.InferenceSession(path)

        def forward(self, input_ids, attention_mask):
            out = self.sess.run(None, {"input_ids": input_ids.numpy().astype(np.int64), "attention_mask": attention_mask.numpy().astype(np.int64)})[0]
            class R: pass
            r = R()
            r.logits = torch.tensor(out)
            return r

    sizes = {p.name: round(p.stat().st_size / 1e6, 1) for p in onnx_dir.glob("*.onnx")}
    report = {"sizes_mb": sizes}
    if check_rows:
        for name in ("model.onnx", "model_quantized.onnx"):
            preds, _ = predict_fields(OnnxModel(str(onnx_dir / name)), tok, check_rows, max_len, stride, batch=8)
            sc = score(check_rows, preds, by_type=False)
            report[name] = {"amount_fields_correct": sc["amount_fields_correct"], "all_fields_correct": sc["all_fields_correct"]}
        preds, _ = predict_fields(model, tok, check_rows, max_len, stride, batch=8)
        sc = score(check_rows, preds, by_type=False)
        report["pytorch"] = {"amount_fields_correct": sc["amount_fields_correct"], "all_fields_correct": sc["all_fields_correct"]}
        report["checked_on"] = f"{len(check_rows)} test_synthetic documents"
    print(f"ONNX exported {sizes} MB; scores on the same documents: {json.dumps({k: v for k, v in report.items() if k not in ('sizes_mb',)})}")
    return report


# ------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="distilbert-base-cased")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--stride", type=int, default=128)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--limit", type=int, default=None, help="train on only this many documents (quick runs)")
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()

    from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification, Trainer,
                              TrainingArguments)

    random.seed(0)
    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    lim = args.limit or (400 if args.smoke else None)
    train, val = load("train", lim), load("val", 120 if args.smoke else None)
    tests = {s: load(s, 120 if args.smoke else None) for s in ("test_synthetic", "test_ocr", "test_v2", "test_v2_ocr", "test_v2_ocr_hard")}
    out_dir = MODELS / ("m1b_smoke" if args.smoke else "m1b")
    print(f"{len(train)} train / {len(val)} val documents, device {device}")

    if args.smoke:
        tok, model = smoke_model(train, out_dir)
        args.max_len, args.stride = 256, 64
    else:
        tok = AutoTokenizer.from_pretrained(args.model)
        model = AutoModelForTokenClassification.from_pretrained(args.model, num_labels=len(TAGS),
                                                                id2label=dict(enumerate(TAGS)), label2id=TAG2ID)
    tr_items, va_items = encode(tok, prepared(train), args.max_len, args.stride), encode(tok, prepared(val), args.max_len, args.stride)
    print(f"{len(tr_items)} train windows, {len(va_items)} val windows")

    epochs = args.epochs if (not args.smoke or args.limit) else 1
    steps = math.ceil(len(tr_items) / args.batch) * math.ceil(epochs)
    targs = TrainingArguments(
        output_dir=str(HERE / "checkpoints" / out_dir.name), num_train_epochs=epochs,
        learning_rate=1e-3 if args.smoke else args.lr, per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=args.batch * 2, warmup_steps=max(1, int(0.06 * steps)), weight_decay=0.01,
        eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True, metric_for_best_model="f1",
        save_total_limit=2, logging_steps=50, fp16=(device == "cuda"), report_to=[], seed=0)
    trainer = Trainer(model=model, args=targs, train_dataset=Windows(tr_items), eval_dataset=Windows(va_items),
                      data_collator=DataCollatorForTokenClassification(tok), compute_metrics=token_f1)
    trainer.train()
    model = trainer.model

    results = {"model": "smoke (2-layer, local tokenizer)" if args.smoke else args.model, "epochs": targs.num_train_epochs,
               "train_documents": len(train), "train_windows": len(tr_items), "token_f1_val": trainer.evaluate()["eval_f1"]}
    RESULTS.mkdir(exist_ok=True)
    for name, rows in [("val", val), *tests.items()]:
        if not rows:
            continue
        preds, spans = predict_fields(model, tok, rows, args.max_len, args.stride, device=device)
        results[name] = score(rows, preds, ci=True)
        tag = "smoke_" if args.smoke else ""
        with open(RESULTS / f"pred_m1b_{tag}{name}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({"id": r["id"], "doc_type": r["doc_type"], "fields": preds[r["id"]], "spans": spans[r["id"]]}) + "\n")
        print(f"{name:15s} amount fields {results[name]['amount_fields_correct']:.3f}   all fields {results[name]['all_fields_correct']:.3f}   "
              f"documents fully right {results[name]['documents_with_every_amount_right']:.3f}")

    out_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out_dir)
    tok.save_pretrained(out_dir)
    (out_dir / "labels.json").write_text(json.dumps({"tags": TAGS, "fields": LABELS, "prepare": "linearize"}, indent=1))
    if not args.no_export:
        check = tests["test_synthetic"][:300] if tests["test_synthetic"] else val[:300]
        random.Random(3).shuffle(check)
        results["onnx"] = export_onnx(model, tok, out_dir, check, args.max_len, args.stride)
    (RESULTS / ("m1b_smoke_eval.json" if args.smoke else "m1b_eval.json")).write_text(json.dumps(results, indent=2))
    print(f"saved {out_dir}")


if __name__ == "__main__":
    main()
