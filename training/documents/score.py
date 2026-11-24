"""
Scores M1's predictions exactly the way evaluate_rules.mjs scores the rules, so the two numbers compare.

    python score.py data/test_synthetic.jsonl results/pred_test_synthetic.jsonl

Predictions file: one line per document, {"id": ..., "fields": {"GROSS": "2,450,000", "TAX": "272,400", ...}}.
A field the model didn't find is left out (or ""). Use it from your own code: score(gold_rows, preds) -> dict.
"""
from __future__ import annotations

import json
import re
import sys

AMOUNTS = {"GROSS", "BASIC", "MEDICAL", "TAX", "PROFIT", "TAX_PROFIT", "ZAKAT", "OPENING", "CLOSING"}
SCORED = AMOUNTS | {"EMPLOYER", "NTN", "BANK", "ACCOUNT", "PERIOD"}


def digits(s: str) -> str:
    return re.sub(r"[^0-9]", "", re.sub(r"\.00$", "", str(s)))


def loose(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def same(label: str, got: str, gold: str) -> bool:
    if not got:
        return False
    if label in AMOUNTS or label in {"NTN", "ACCOUNT"}:
        return digits(got) == digits(gold)
    a, b = loose(got), loose(gold)
    return a == b or (len(a) > 2 and (a in b or b in a))


def score(gold_rows: list[dict], preds: dict[str, dict]) -> dict:
    per: dict[str, list[int]] = {}
    full = 0
    for row in gold_rows:
        got = preds.get(row["id"], {})
        gold: dict[str, list[str]] = {}
        for s in row["spans"]:
            gold.setdefault(s["label"], []).append(row["text"][s["start"]:s["end"]])
        all_ok = True
        for label, values in gold.items():
            if label not in SCORED:
                continue
            ok = any(same(label, got.get(label, ""), v) for v in values)
            c = per.setdefault(label, [0, 0])
            c[0] += ok
            c[1] += 1
            if label in AMOUNTS and not ok:
                all_ok = False
        full += all_ok
    amt = [sum(per[k][i] for k in per if k in AMOUNTS) for i in (0, 1)]
    return {
        "documents": len(gold_rows),
        "amount_fields_correct": round(amt[0] / max(1, amt[1]), 4),
        "documents_with_every_amount_right": round(full / max(1, len(gold_rows)), 4),
        "per_field": {k: round(v[0] / v[1], 3) for k, v in sorted(per.items())},
    }


if __name__ == "__main__":
    gold = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
    preds = {}
    for l in open(sys.argv[2], encoding="utf-8"):
        p = json.loads(l)
        preds[p["id"]] = p["fields"]
    print(json.dumps(score(gold, preds), indent=2))
