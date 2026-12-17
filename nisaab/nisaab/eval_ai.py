"""
Scores version 0.4 classification (keyword rules, then SAHARA's Qwen server) against keyword rules alone, on the
real-statement sets. Nothing is fitted or tuned here.

    python -m nisaab.eval_ai --url https://...modal.run --token <READER_TOKEN>
    python -m nisaab.eval_ai data/real/test_real.jsonl --url ... --token ...     (one file)

Reports for each set:
  rules only        accuracy of the keyword rules' label (fallback other_in / other_out when they find nothing)
  rules + AI        accuracy of the label Nisaab proposes (rule if it fired, otherwise the AI's first choice)
  top-2             share where the truth is the proposal or the alternative (what the review screen offers)
  auto-applied      postings applied without review, and how many of those are right (the costly number)
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .ai_suggest import checked, remote_suggester
from .classifier import choose_transaction_category, evidence, keyword
from .corpus import read_records, to_rows

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SETS = ["data/real/test_real.jsonl", "data/real_external/more.jsonl", "data/prospective/test.jsonl"]


def evaluate(path: Path, suggester) -> dict:
    rows, truth = to_rows(read_records(path))
    unsettled = [t for t in rows if evidence(t)[0] is None]
    raw = suggester(unsettled) if unsettled else {}
    decided = [choose_transaction_category(t, checked(t, raw.get(t.id))) for t in rows]
    rules = [keyword(t) for t in rows]
    auto = [(d, y) for d, y in zip(decided, truth) if not d["review_required"]]
    errors = Counter((y, d["suggested_category"]) for d, y in zip(decided, truth) if d["suggested_category"] != y)
    n = len(rows)
    return {
        "set": str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path), "postings": n,
        "sent_to_ai": len(unsettled), "ai_answered": sum(1 for t in unsettled if checked(t, raw.get(t.id))),
        "rules_only_accuracy": sum(p == y for p, y in zip(rules, truth)) / n,
        "rules_plus_ai_accuracy": sum(d["suggested_category"] == y for d, y in zip(decided, truth)) / n,
        "top2_accuracy": sum(y in (d["suggested_category"], d["alternative"]) for d, y in zip(decided, truth)) / n,
        "auto_applied": len(auto), "auto_applied_correct": sum(d["category"] == y for d, y in auto),
        "review": n - len(auto),
        "truth_labels": dict(Counter(truth).most_common()),
        "top_errors": [f"{c}x  true {y} -> proposed {p}" for (y, p), c in errors.most_common(8)],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--out", default=str(ROOT / "reports/ai_eval.json"))
    args = ap.parse_args()
    suggester = remote_suggester(args.url, args.token)
    files = [Path(f) for f in args.files] or [ROOT / f for f in DEFAULT_SETS]
    results = []
    for f in files:
        if not f.exists():
            print(f"(missing {f}, skipped)")
            continue
        r = evaluate(f, suggester)
        results.append(r)
        print(f"\n{r['set']}: {r['postings']} postings, {r['sent_to_ai']} sent to the AI ({r['ai_answered']} answered)")
        print(f"  rules only      {r['rules_only_accuracy'] * 100:5.1f}%")
        print(f"  rules + AI      {r['rules_plus_ai_accuracy'] * 100:5.1f}%   (right answer in top 2: {r['top2_accuracy'] * 100:.1f}%)")
        a, c = r["auto_applied"], r["auto_applied_correct"]
        print(f"  auto-applied    {a} postings, {c} right" + (f" ({c / a * 100:.1f}%)" if a else "") + f"; {r['review']} sent to review")
        print(f"  truth labels    {r['truth_labels']}")
        for e in r["top_errors"]:
            print(f"    {e}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2))
    print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()
