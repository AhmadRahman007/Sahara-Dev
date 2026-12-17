"""Where does the right provision sit, for each dev question? Tells a ranking problem from a finding problem.

For every dev question in checks/eval_retrieval.csv (never the test half: that is kept for a final check on new
questions), it reports the rank of the first expected provision in:
  final   lookup.retrieve_law_sections(k=POOL), as the API runs it (exact, concept, then BM25 and dense fused)
  bm25    BM25 alone (the question plus the glossary's English), first POOL hits
  dense   meaning-based search alone, first WIDE families
and puts the question in one bucket:
  top3         already found in the top 3
  rerank       in the final list at 4..POOL: a reranker can lift it (it reorders these candidates)
  widen        not in the final POOL, but BM25 or dense has it within WIDE: a bigger candidate pool would help
  not_found    nowhere within WIDE: needs a concept entry, a translation of the question, or the text itself
The answer decides what to build: many in `rerank` -> a reranker; many in `not_found` -> concept entries.

Usage (from DRAG/sqlite_build/, venv active, after 05_build_dense.py):
  python 05_diagnose_recall.py
Writes reports/05_diagnose_recall.{txt,json}.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import db
import dense as D
import lookup as L

POOL = 30
WIDE = 100


def covers(hit_id: str, want: str) -> bool:
    """A hit counts for an expected provision when either is part of the other (ITO/s13/ss7 and ITO/s13)."""
    return hit_id == want or hit_id.startswith(want + "/") or want.startswith(hit_id + "/")


def rank_of(ids: list[str], want: list[str]) -> int | None:
    for i, h in enumerate(ids, start=1):
        if any(covers(h, w) for w in want):
            return i
    return None


def bucket(final: int | None, bm25: int | None, dense: int | None) -> str:
    if final is not None and final <= 3:
        return "top3"
    if final is not None:
        return "rerank"
    if bm25 is not None or dense is not None:
        return "widen"
    return "not_found"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--csv", default=str(db.HERE / "checks" / "eval_retrieval.csv"))
    ap.add_argument("--out", default=str(db.HERE / "reports" / "05_diagnose_recall"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    index = D.index_for(conn)
    if index is None:
        raise SystemExit("no usable dense vectors (missing or stale): run 05_build_dense.py first")

    results, lines = [], []
    for r in csv.DictReader(open(args.csv, encoding="utf-8-sig")):
        if r["split"].strip() != "dev":
            continue
        q = r["question"].strip()
        want = [w.strip() for w in r["expect"].split(";") if w.strip()]
        final_hits = L.retrieve_law_sections(conn, q, k=POOL, dense=True)
        final = rank_of([h.prov_id for h in final_hits], want)
        bm25 = rank_of([h.prov_id for h in L.search_by_keywords_bm25(conn, L.lexical_query(conn, q)[0], POOL)], want)
        dense = rank_of([pid for pid, _ in index.search(q, WIDE)], want)
        b = bucket(final, bm25, dense)
        results.append({"id": r["id"], "lang": r["lang"].strip(), "kind": r["kind"].strip(), "question": q,
                        "expect": want, "final": final, "bm25": bm25, "dense": dense, "bucket": b,
                        "top3": [f"{h.prov_id} ({h.via})" for h in final_hits[:3]]})
        lines.append(f"{b:<10} {r['id']} [{r['lang'].strip()}] final={final} bm25={bm25} dense={dense}  "
                     f"expect {';'.join(want)}\n           {q}\n           top 3: {', '.join(results[-1]['top3'])}")

    by = Counter(x["bucket"] for x in results)
    by_lang: dict[str, Counter] = {}
    for x in results:
        by_lang.setdefault(x["lang"], Counter())[x["bucket"]] += 1
    head = [f"Dev questions: {len(results)}  (POOL={POOL}, WIDE={WIDE})", ""]
    head += [f"  {b:<10} {by.get(b, 0)}" for b in ("top3", "rerank", "widen", "not_found")]
    head += ["", "By language:"]
    head += [f"  {lang:<7} " + "  ".join(f"{b} {c.get(b, 0)}" for b in ("top3", "rerank", "widen", "not_found"))
             for lang, c in sorted(by_lang.items())]
    text = "\n".join(head + [""] + lines) + "\n"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".txt").write_text(text, encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"pool": POOL, "wide": WIDE, "buckets": dict(by),
                                                    "results": results}, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
