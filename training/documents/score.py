"""
Scores M1's field predictions. The rules baseline (evaluate_rules.mjs) and the browser evaluator
(frontend/lib/extract/evaluate.ts) use the same comparisons.

    python score.py data/test_v2.jsonl results/pred_m1b_test_v2.jsonl

Gold: synthetic rows carry character spans; real documents (test_real) carry {"gold": {FIELD: value or null}}, where
null means the field is not on the document.
Predictions: one line per document, {"id": ..., "fields": {"GROSS": "2,450,000", ...}}.

Reported
  amount_fields_correct           amounts right (digit for digit, ".00" ignored), out of amounts on the documents
  all_fields_correct              every field, lenient: text fields ignore case and punctuation, and a name that
                                  contains or is contained in the right one counts (as in earlier runs)
  all_fields_correct_strict       text fields must match exactly after removing case and punctuation (no containment)
  documents_with_every_amount_right
  invented_values                 of the fields this kind of document has but this document doesn't, the share the
                                  model filled in anyway (lower is better; a made-up figure is the costly mistake)
  ci95                            95% bootstrap intervals (documents resampled, 1,000 times) for the main numbers
  per_field, per_document_type
"""
from __future__ import annotations

import json
import random
import re
import sys

from gen.common import AMOUNT_LABELS as AMOUNTS, LABELS
from gen.registry import FIELDS

SCORED = set(LABELS)
NUMBERS = {"ISSUER_NTN", "BUYER_NTN", "STRN", "ACCOUNT", "REF"}  # compared on digits (and letters for REF)


def digits(s: str) -> str:
    return re.sub(r"[^0-9]", "", re.sub(r"\.0+$", "", str(s).strip()))


def loose(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def amount(s: str) -> float | None:
    """The number an amount string stands for: "1,000.00" -> 1000.0, "00" -> 0.0."""
    t = re.sub(r"[^0-9.]", "", str(s))
    try:
        return float(t) if t and t != "." else None
    except ValueError:
        return None


def same(label: str, got: str, gold: str, strict: bool = False) -> bool:
    if not got:
        return False
    if label in AMOUNTS:  # same number counts ("0" = "00", "1,000" = "1000.00")
        a, b = amount(got), amount(gold)
        return a is not None and b is not None and abs(a - b) < 0.005
    if label in NUMBERS - {"REF"}:
        return digits(got) == digits(gold)
    if label == "REF":
        return loose(got) == loose(gold)
    if label == "PERIOD":  # "01 FEB 2024 to 03 MAY 2024" = "01 FEB 2024 - 03 MAY 2024"
        got, gold = (re.sub(r"\b(to|till|until)\b", " ", str(x).lower()) for x in (got, gold))
    a, b = loose(got), loose(gold)
    if strict:
        return a == b
    return a == b or (len(a) > 2 and (a in b or b in a))


def gold_fields(row: dict) -> dict:
    """{FIELD: [accepted values]} for fields on the document, {FIELD: None} for fields known to be absent."""
    if "gold" in row:
        # a value may be a list of accepted answers (e.g. a brand and its legal name)
        return {k: (list(v) if isinstance(v, list) else [v]) if v not in (None, "", []) else None for k, v in row["gold"].items()}
    out: dict = {}
    for s in row["spans"]:
        out.setdefault(s["label"], []).append(row["text"][s["start"]:s["end"]])
    if row.get("source") != "tesseract":  # on OCR copies a missing field may just have been destroyed by the OCR
        for k in FIELDS.get(row["doc_type"], {}):
            out.setdefault(k, None)  # a field this type has, not on this document
    return out


def per_doc(row: dict, got: dict) -> dict:
    g = gold_fields(row)
    r = {"amount": [0, 0], "lenient": [0, 0], "strict": [0, 0], "absent": [0, 0], "fields": {}}
    for label, vals in g.items():
        if label not in SCORED:
            continue
        if vals is None:
            r["absent"][1] += 1
            r["absent"][0] += bool(got.get(label))
            continue
        ok = any(same(label, got.get(label, ""), v) for v in vals)
        ok_strict = any(same(label, got.get(label, ""), v, strict=True) for v in vals)
        r["lenient"][0] += ok
        r["lenient"][1] += 1
        r["strict"][0] += ok_strict
        r["strict"][1] += 1
        if label in AMOUNTS:
            r["amount"][0] += ok
            r["amount"][1] += 1
        r["fields"][label] = ok
    r["all_amounts_right"] = r["amount"][1] > 0 and r["amount"][0] == r["amount"][1]
    return r


def _ratio(docs, key):
    a = sum(d[key][0] for d in docs)
    b = sum(d[key][1] for d in docs)
    return a / b if b else None


def score(gold_rows: list, preds: dict, by_type: bool = True, ci: bool = False, seed: int = 0) -> dict:
    docs = [per_doc(row, preds.get(row["id"], {})) for row in gold_rows]
    per_field: dict = {}
    per_type: dict = {}
    for row, d in zip(gold_rows, docs):
        for label, ok in d["fields"].items():
            c = per_field.setdefault(label, [0, 0])
            c[0] += ok
            c[1] += 1
        t = per_type.setdefault(row["doc_type"], [0, 0])
        t[0] += d["lenient"][0]
        t[1] += d["lenient"][1]
    with_amounts = [d for d in docs if d["amount"][1]]
    out = {
        "documents": len(gold_rows),
        "amount_fields_correct": round(_ratio(docs, "amount") or 0, 4),
        "all_fields_correct": round(_ratio(docs, "lenient") or 0, 4),
        "all_fields_correct_strict": round(_ratio(docs, "strict") or 0, 4),
        "documents_with_every_amount_right": round(sum(d["all_amounts_right"] for d in with_amounts) / max(1, len(with_amounts)), 4),
        "invented_values": round(_ratio(docs, "absent") or 0, 4) if sum(d["absent"][1] for d in docs) else None,
        "per_field": {k: round(v[0] / v[1], 3) for k, v in sorted(per_field.items())},
    }
    if by_type:
        out["per_document_type"] = {k: round(v[0] / v[1], 3) for k, v in sorted(per_type.items()) if v[1]}
    if ci and docs:
        rng = random.Random(seed)
        samples = {"amount_fields_correct": [], "all_fields_correct": [], "all_fields_correct_strict": []}
        for _ in range(1000):
            bs = [docs[rng.randrange(len(docs))] for _ in docs]
            for k, key in (("amount_fields_correct", "amount"), ("all_fields_correct", "lenient"), ("all_fields_correct_strict", "strict")):
                samples[k].append(_ratio(bs, key) or 0)
        out["ci95"] = {k: [round(sorted(v)[25], 4), round(sorted(v)[974], 4)] for k, v in samples.items()}
    return out


if __name__ == "__main__":
    gold = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
    preds = {}
    for l in open(sys.argv[2], encoding="utf-8"):
        p = json.loads(l)
        preds[p["id"]] = p["fields"]
    print(json.dumps(score(gold, preds, ci=True), indent=2))
