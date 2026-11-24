"""
M1a: what kind of document is this? (16 types: salary certificate, bank tax certificate, ..., "other")

    python train_doctype.py

Features: TF-IDF of words (1-2 grams) and of character 2-5-grams inside words (so OCR slips like "lncome Tax" or
"Salarv" still land close to the right words), each L2-normalised, sublinear tf.
Classifier: multinomial logistic regression. C, and whether to train on the Tesseract copies as well, are chosen
on val + val_ocr by macro-F1 (never on test).
Augmentation: each training document twice more, with 30% of its lines dropped and 1-4 lines of boilerplate every
kind of document can carry (letterheads, "certificate", dates, reference numbers) added, so only the words that
really tell the types apart can decide.

Evaluated on test_synthetic (layouts never trained on) and test_ocr (the same through Tesseract).
Writes results/m1a_eval.json and the model for the browser, models/m1a_doctype.json (vocabularies, idf, weights),
which frontend/lib/extract/docType.ts runs with no library; this script checks the exported model gives
scikit-learn's exact probabilities before saving it.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline, make_union

HERE = Path(__file__).resolve().parent
DATA, RESULTS, MODELS = HERE / "data", HERE / "results", HERE / "models"
MAX_FEATURES = 12000  # per vectoriser: keeps the browser model small


def load(split):
    p = DATA / f"{split}.jsonl"
    return [json.loads(l) for l in open(p, encoding="utf-8")] if p.exists() else []


# Words every kind of document can carry. Added at random to training documents (and lines dropped at random), so
# letterheads, "certificate", dates and reference numbers can't decide the type: the words that do differ must.
BOILERPLATE = ["TO WHOM IT MAY CONCERN", "CERTIFICATE", "Certificate", "Date of issue: 15-08-2025", "Signature ____________",
               "Authorised signatory", "Ref No. 10234", "Ref: HO/2026/118", "Head Office, Islamabad", "Plot 12, Blue Area, Islamabad",
               "Gulberg III, Lahore", "Tax Year 2026", "For the period July 2025 to June 2026", "CNIC 61101-1234567-1",
               "NTN 1234567-8", "This is a computer generated document and does not require a signature.", "Page 1 of 1",
               "Statement", "Receipt", "Total", "Amount", "Rs. 12,500", "Thank you", "Customer copy", "Stamp"]


def augment(rows, seed=0, copies=2):
    import random as _r
    rng = _r.Random(seed)
    out = list(rows)
    for row in rows:
        lines = row["text"].split("\n")
        for _ in range(copies):
            kept = [l for l in lines if rng.random() > 0.3] or lines[:1]
            for _ in range(rng.randint(1, 4)):
                kept.insert(rng.randrange(len(kept) + 1), rng.choice(BOILERPLATE))
            out.append({**row, "text": "\n".join(kept)})
    return out


def build(C):
    words = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=MAX_FEATURES)
    chars = TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=3,
                            max_features=MAX_FEATURES)
    return make_pipeline(make_union(words, chars), LogisticRegression(C=C, max_iter=3000))


# ------------------------------------------------------------------------------------------------------------
# The same maths in plain Python, exactly as the browser runs it (to check the export)
# ------------------------------------------------------------------------------------------------------------
WORD = re.compile(r"(?u)\b\w\w+\b")


def word_feats(text):
    toks = WORD.findall(text.lower())
    return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]


def char_feats(text):
    out = []
    for w in re.sub(r"\s\s+", " ", text.lower()).split():
        w = f" {w} "
        for n in range(2, 6):
            off = 0
            out.append(w[off:off + n])
            while off + n < len(w):
                off += 1
                out.append(w[off:off + n])
            if off == 0:
                break
    return out


def vec(feats, vocab, idf):
    counts = {}
    for f in feats:
        i = vocab.get(f)
        if i is not None:
            counts[i] = counts.get(i, 0) + 1
    v = {i: (1 + math.log(c)) * idf[i] for i, c in counts.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {i: x / norm for i, x in v.items()}


def predict_exported(m, text):
    w = vec(word_feats(text), m["words"]["vocab"], m["words"]["idf"])
    c = vec(char_feats(text), m["chars"]["vocab"], m["chars"]["idf"])
    nw = len(m["words"]["idf"])
    scores = []
    for k, row in enumerate(m["coef"]):
        s = m["intercept"][k]
        s += sum(x * row[i] for i, x in w.items())
        s += sum(x * row[nw + i] for i, x in c.items())
        scores.append(s)
    mx = max(scores)
    e = [math.exp(s - mx) for s in scores]
    z = sum(e)
    return [x / z for x in e]


def export(model, classes):
    union, lr = model.steps[0][1], model.steps[1][1]
    wv, cv = union.transformer_list[0][1], union.transformer_list[1][1]

    def part(v):
        vocab = {k: int(i) for k, i in v.vocabulary_.items()}
        return {"vocab": vocab, "idf": [round(float(x), 6) for x in v.idf_]}

    return {"kind": "sahara-m1a-doctype/1", "classes": classes, "words": part(wv), "chars": part(cv),
            "coef": [[round(float(x), 5) for x in row] for row in lr.coef_], "intercept": [round(float(x), 6) for x in lr.intercept_]}


def main():
    train_all, val, test, ocr = load("train"), load("val"), load("test_synthetic"), load("test_ocr")
    val_ocr = load("val_ocr")
    X = lambda rows: [r["text"] for r in rows]
    y = lambda rows: [r["doc_type"] for r in rows]
    # Chosen on val + val_ocr only (never on test): C, and whether to train on the Tesseract copies too.
    best = None
    for with_ocr in (False, True):
        train = augment([r for r in train_all if with_ocr or r.get("source") != "tesseract"])
        for C in [1, 4, 16, 64]:
            m = build(C).fit(X(train), y(train))
            f1 = (f1_score(y(val), m.predict(X(val)), average="macro") + (f1_score(y(val_ocr), m.predict(X(val_ocr)), average="macro") if val_ocr else 0)) / (2 if val_ocr else 1)
            print(f"OCR copies {'yes' if with_ocr else 'no '}  C={C:<3} val (+val_ocr) macro-F1 {f1:.4f}")
            if best is None or f1 > best[0]:
                best = (f1, C, m, with_ocr)
    f1, C, model, with_ocr = best
    classes = list(model.classes_)
    out = {"C": C, "trained_on_ocr_copies": with_ocr, "val_macro_f1": round(f1, 4)}
    for name, rows in [("test_synthetic", test), ("test_ocr", ocr)]:
        if not rows:
            continue
        pred = model.predict(X(rows))
        acc = float(np.mean([p == t for p, t in zip(pred, y(rows))]))
        out[name] = {"documents": len(rows), "accuracy": round(acc, 4),
                     "macro_f1": round(f1_score(y(rows), pred, average="macro"), 4),
                     "report": classification_report(y(rows), pred, output_dict=True, zero_division=0),
                     "confusion": {"labels": classes, "matrix": confusion_matrix(y(rows), pred, labels=classes).tolist()}}
        print(f"{name:15s} accuracy {acc:.4f}  macro-F1 {out[name]['macro_f1']:.4f}")
        for p, t, r in zip(pred, y(rows), rows):
            if p != t:
                print(f"   wrong: {t} -> {p}  ({r['layout']})")
                break
    m = export(model, classes)
    # the exported model must give scikit-learn's probabilities
    worst = 0.0
    for r in (val + test)[:400]:
        a = model.predict_proba([r["text"]])[0]
        b = predict_exported(m, r["text"])
        worst = max(worst, max(abs(x - z) for x, z in zip(a, b)))
    print(f"exported model vs scikit-learn: largest probability difference {worst:.2e}")
    assert worst < 1e-3, worst
    out["export_max_prob_diff"] = worst
    MODELS.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    (MODELS / "m1a_doctype.json").write_text(json.dumps(m, separators=(",", ":")))
    (RESULTS / "m1a_eval.json").write_text(json.dumps(out, indent=2))
    print(f"saved models/m1a_doctype.json ({(MODELS / 'm1a_doctype.json').stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
