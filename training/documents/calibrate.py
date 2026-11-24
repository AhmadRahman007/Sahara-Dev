"""
Is M1b's confidence trustworthy, and where should the "check this" flag start?

    python calibrate.py results/            # uses pred_m1b_val.jsonl to choose, reports on the test sets

A field's confidence is the mean probability of its tokens (the span the app shows). For every predicted field on
documents where that field exists, we know whether the value was right. From that:
  - reliability: in each confidence band, how often it was right (a calibrated model is right 90% of the time when
    it says 0.9), and the expected calibration error (ECE, weighted gap between the two);
  - the threshold: the lowest confidence above which val predictions are right at least 99% of the time (1.0 if
    none is), chosen on val only; and the whole trade-off curve on every test set: at each cut-off, how many fields
    pass unflagged (coverage) and how many of those are right (precision). If no cut-off reaches 99%, confidence
    alone can't decide which figures to trust, and the user must confirm every figure (as the app does).
Writes results/calibration.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from score import gold_fields, same

HERE = Path(__file__).resolve().parent
TARGET_PRECISION = 0.99
BANDS = [0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99, 1.0001]


def pairs(split: str, results: Path):
    """(confidence, right?) for every predicted field that the document really has."""
    gold = {json.loads(l)["id"]: json.loads(l) for l in open(HERE / "data" / f"{split}.jsonl", encoding="utf-8")}
    out = []
    p = results / f"pred_m1b_{split}.jsonl"
    if not p.exists():
        return out
    for line in open(p, encoding="utf-8"):
        pr = json.loads(line)
        if pr["id"] not in gold:
            continue  # predictions from an older copy of the data
        g = gold_fields(gold[pr["id"]])
        best = {}
        for s in pr.get("spans", []):
            if s["confidence"] > best.get(s["label"], -1):
                best[s["label"]] = s["confidence"]
        for label, value in pr["fields"].items():
            vals = g.get(label)
            if vals is None or label not in best:
                continue  # field not on the document: counted as an invented value by score.py instead
            out.append((best[label], any(same(label, value, v) for v in vals)))
    return out


def reliability(ps):
    rows, ece = [], 0.0
    for lo, hi in zip(BANDS, BANDS[1:]):
        b = [(c, ok) for c, ok in ps if lo <= c < hi]
        if not b:
            continue
        conf = sum(c for c, _ in b) / len(b)
        acc = sum(ok for _, ok in b) / len(b)
        ece += len(b) / len(ps) * abs(conf - acc)
        rows.append({"band": f"{lo:.2f}-{min(hi, 1):.2f}", "fields": len(b), "mean_confidence": round(conf, 4), "right": round(acc, 4)})
    return rows, round(ece, 4)


def threshold(ps, target=TARGET_PRECISION):
    for t in sorted({round(c, 3) for c, _ in ps}):
        kept = [ok for c, ok in ps if c >= t]
        if kept and sum(kept) / len(kept) >= target:
            return t
    return 1.0


def at(ps, t):
    kept = [ok for c, ok in ps if c >= t]
    return {"coverage": round(len(kept) / max(1, len(ps)), 4), "precision_unflagged": round(sum(kept) / max(1, len(kept)), 4),
            "fields": len(ps)}


def main():
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results"
    val = pairs("val", results)
    t = threshold(val)
    out = {"chosen_on": "val", "target_precision": TARGET_PRECISION, "threshold": t, "old_threshold": 0.8}
    for split in ["val", "test_synthetic", "test_ocr", "test_v2", "test_v2_ocr", "test_v2_ocr_hard"]:
        ps = pairs(split, results)
        if not ps:
            continue
        rel, ece = reliability(ps)
        curve = {str(c): at(ps, c) for c in (0.5, 0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999)}
        out[split] = {"ece": ece, "reliability": rel, "at_threshold": at(ps, t), "curve": curve}
        print(f"{split:18s} ECE {ece:.3f}   " + "  ".join(f"{c}: {v['coverage']:.0%} kept, {v['precision_unflagged']:.1%} right" for c, v in curve.items() if c in ("0.8", "0.95", "0.99", "0.999")))
    (results / "calibration.json").write_text(json.dumps(out, indent=2))
    print(f"threshold chosen on val for {TARGET_PRECISION:.0%} precision: {t}")


if __name__ == "__main__":
    main()
