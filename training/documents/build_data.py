"""
Training data for M1, SAHARA's document reader.

    python build_data.py                    # data/{train,val,test_synthetic}.jsonl
    python build_data.py --ocr-train 2500   # + that many training documents printed and read back by Tesseract,
                                            #   added to train, so the model learns OCR mistakes (about 15 min)
    python build_data.py --ocr-test 300     # + data/test_ocr.jsonl: test documents through Tesseract
Always writes data/test_v2.jsonl too: a second held-out test with 13 new layouts (gen/test_v2.py) written after the
first Colab results were analysed, so nothing was tuned to it.

M1 has two parts, trained on the same documents:
    M1a  document type   which of the 16 types this is (salary certificate, IESCO bill, invoice, ... or "other")
    M1b  field tagger    where each field is in the text (gross salary, tax deducted, NTN, bill month, ...)

16 document types (gen/registry.py): salary certificate, bank tax certificate, bank statement, 153 withholding
certificate, dividend / National Savings certificate, tax payment receipt (CPR / PSID), sales tax invoice,
electricity bill, phone / internet bill, token tax receipt, donation receipt, insurance / pension certificate,
last year's wealth statement, and three with no fields: rent agreement, property deed, other (not a tax document).

Each document type has several layouts. At least one layout per type is held out for test (and one for val where
there are four or more), so the test measures layouts the model has never seen. Types with a single layout
(rent agreement, deed) put 15% of their documents in each of val and test.

Each line: {"id", "doc_type", "layout", "text", "spans": [{"start", "end", "label"}], "source"}.
source is "synthetic" or "tesseract".
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

from gen.common import STYLE
from gen.registry import TYPES

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEED = 11
TRAIN_PER_LAYOUT = 260
HELDOUT_PER_LAYOUT = 120
NO_FIELD_DOCS = 400  # per layout for rent agreement / deed / other
COMPOSED_DOCS = 1000  # per type, from gen/compose.py (fields in random layouts)
FIELDLESS = {"rent_agreement", "property_deed", "other"}


def check(doc, doc_type):
    for s in doc.spans:
        v = doc.text[s["start"]:s["end"]]
        assert v and v == v.strip(), (doc_type, s, v)


def generate():
    out = collections.defaultdict(list)
    for doc_type, layouts, test, val in TYPES:
        single = not test and not val  # one layout only: split its documents instead
        for fn in layouts:
            name = fn.__name__
            if name in test:
                split, n = "test_synthetic", HELDOUT_PER_LAYOUT
            elif name in val:
                split, n = "val", HELDOUT_PER_LAYOUT
            else:
                split = "train"
                n = COMPOSED_DOCS if name.startswith("compose_") else NO_FIELD_DOCS if doc_type in FIELDLESS else TRAIN_PER_LAYOUT
            r = random.Random(f"{SEED}:{doc_type}:{name}")
            for i in range(n):
                STYLE[0] = r.random()
                d = fn(r)
                check(d, doc_type)
                s = split
                if single or (split == "train" and not val and r.random() < 0.12):
                    # single-layout types, and types without a val layout, lend some documents to val / test
                    u = r.random()
                    s = ("test_synthetic" if u < 0.5 else "val") if not single else \
                        ("test_synthetic" if u < 0.15 else "val" if u < 0.30 else "train")
                    if not single and s == "test_synthetic":
                        s = "val"  # test stays unseen layouts only
                out[s].append({"id": f"{name}-{i}", "doc_type": doc_type, "layout": name, "text": d.text,
                               "spans": d.spans, "source": "synthetic"})
    return out


def write(rows, path):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def summary(split, rows):
    types = collections.Counter(x["doc_type"] for x in rows)
    labels = collections.Counter(s["label"] for x in rows for s in x["spans"])
    print(f"{split:15s} {len(rows):6d} documents, {len(types)} types, {len({x['layout'] for x in rows})} layouts, "
          f"{sum(labels.values())} fields")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr-train", type=int, default=0)
    ap.add_argument("--ocr-test", type=int, default=0)
    args = ap.parse_args()
    r = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    out = generate()
    for rows in out.values():
        r.shuffle(rows)
    if args.ocr_train:
        from ocr_test import ocr_documents
        pick = [x for x in out["train"] if x["spans"] or r.random() < 0.3][: args.ocr_train]
        out["train"] += ocr_documents(pick, seed=3, fuzzy=True, drop_if_lost=True)
        r.shuffle(out["train"])
    for split, rows in out.items():
        write(rows, DATA / f"{split}.jsonl")
        summary(split, rows)
    # test_v2: a second held-out test (gen/test_v2.py), new layouts written after the first results were analysed
    from gen import test_v2
    v2 = []
    for doc_type, fn in test_v2.LAYOUTS.items():
        rv = random.Random(f"{SEED}:test_v2:{doc_type}")
        for i in range(100):
            STYLE[0] = rv.random()
            d = fn(rv)
            check(d, doc_type)
            v2.append({"id": f"{fn.__name__}-{i}", "doc_type": doc_type, "layout": fn.__name__, "text": d.text,
                       "spans": d.spans, "source": "synthetic"})
    write(v2, DATA / "test_v2.jsonl")
    summary("test_v2", v2)
    if args.ocr_test:
        from ocr_test import ocr_documents
        by = collections.defaultdict(list)
        for x in out["test_synthetic"]:
            by[x["doc_type"]].append(x)
        pick, k = [], max(1, args.ocr_test // len(by))
        for xs in by.values():
            pick += xs[:k]
        rows = ocr_documents(pick, seed=5, fuzzy=False, drop_if_lost=False, lost_report=DATA / "test_ocr_lost.json")
        write(rows, DATA / "test_ocr.jsonl")
        summary("test_ocr", rows)


if __name__ == "__main__":
    main()
