"""
M1b on the server: the fine-tuned DistilBERT field tagger (full-accuracy fp32 ONNX) run with onnxruntime.

The steps are the ones the model was trained and scored with (training/documents/train_extractor.py):
  - the same table-aware text (linearize.py: "<Tax> 433,518"), mapped back to the original afterwards;
  - the same tokenizer (tokenizer.json), 512-token windows overlapping by 128;
  - each token keeps the prediction from the window where it is furthest from an edge;
  - neighbouring tokens with the same field join into one span, never across a line break or a column gap;
  - a span grows to the whole number or word it touches, and "Rs." / "PKR", "/-" and edge punctuation are trimmed;
  - a field found more than once keeps its most confident span.
test_reader.py checks this gives exactly what train_extractor.predict_fields gives.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from linearize import back, linearize

MAX_LEN, STRIDE = 512, 128

COLUMN_GAP = re.compile(r"\n|\t| {2,}")
EDGE_PUNCT = ":;,."
CURRENCY = re.compile(r"(?i)^(rs\.?|pkr)")
VALUE_CHAR = re.compile(r"[A-Za-z0-9,./\-]")
NUMBER_CHAR = re.compile(r"[0-9,.]")


ID_LABELS = {"ISSUER_NTN", "BUYER_NTN", "STRN", "ACCOUNT", "REF"}
ID_CHAR = re.compile(r"[A-Za-z0-9\-/]")


def whole(text: str, s: int, e: int, label: str | None = None) -> tuple[int, int]:
    """Same as train_extractor.whole()."""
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


class Reader:
    def __init__(self, model_dir: str | Path):
        model_dir = Path(model_dir)
        labels = json.loads((model_dir / "labels.json").read_text())
        self.tags: list[str] = labels["tags"]
        # models trained on table-aware text (run 4 on) say so; earlier models (run 3) read the text as it is
        self.prepare = labels.get("prepare") == "linearize"
        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.enable_truncation(max_length=MAX_LEN, stride=STRIDE)
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        onnx = model_dir / "onnx" / "model.onnx"
        self.session = ort.InferenceSession(str(onnx), opts, providers=["CPUExecutionProvider"])

    def windows(self, text: str):
        enc = self.tok.encode(text)
        return [enc] + list(enc.overflowing)

    def read(self, original: str) -> dict:
        if self.prepare:
            text, new_to_orig = linearize(original)  # table-aware text: "<Tax> 433,518"
        else:
            text, new_to_orig = original, list(range(len(original)))
        best: dict[tuple[int, int], tuple[int, np.ndarray]] = {}
        for w in self.windows(text):
            ids = np.array([w.ids], dtype=np.int64)
            att = np.array([w.attention_mask], dtype=np.int64)
            logits = self.session.run(None, {"input_ids": ids, "attention_mask": att})[0][0]
            z = np.exp(logits - logits.max(-1, keepdims=True))
            probs = z / z.sum(-1, keepdims=True)
            n = len(w.ids)
            for j, (s, e) in enumerate(w.offsets):
                if s == e or w.special_tokens_mask[j]:
                    continue
                edge = min(j, n - 1 - j)
                cur = best.get((s, e))
                if cur is None or edge > cur[0]:
                    best[(s, e)] = (edge, probs[j])
        spans: list[list] = []
        for (s, e), (_, p) in sorted(best.items()):
            k = int(p.argmax())
            tag = self.tags[k]
            if tag == "O":
                continue
            prefix, label = tag.split("-", 1)
            gap = text[spans[-1][2]:s] if spans else ""
            if spans and spans[-1][0] == label and (prefix == "I" or gap.strip() == "") and not COLUMN_GAP.search(gap):
                spans[-1][2] = e
                spans[-1][3].append(float(p[k]))
            else:
                spans.append([label, s, e, [float(p[k])]])
        out_spans = []
        for label, s, e, ps in spans:
            b = back(new_to_orig, s, e, len(original))
            if not b:
                continue
            s, e = whole(original, b[0], b[1], label)
            out_spans.append({"label": label, "start": s, "end": e, "confidence": round(float(np.mean(ps)), 4)})
        fields = {}
        for sp in out_spans:
            if sp["label"] not in fields or sp["confidence"] > fields[sp["label"]]["confidence"]:
                fields[sp["label"]] = {"value": original[sp["start"]:sp["end"]].strip(), **sp}
        return {"fields": fields, "spans": out_spans}
