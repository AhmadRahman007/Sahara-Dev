"""Retrieval measurement across languages (a report, not a gate). Deterministic; no LLM.

Reads   checks/eval_retrieval.csv: id, question, expect (prov_ids separated by ';'), lang (en / ur = Urdu script /
        roman = Roman Urdu / mixed = Urdu with English words), kind (translation / voice / recency / paraphrase),
        split (dev = may be looked at while tuning; test = only for the final comparison), checked_by
Writes  reports/05_eval_retrieval.json and reports/05_eval_retrieval.txt

Per question: the rank of the first expected provision in the top K of lookup.retrieve_law_sections() (a hit on a sub-provision
counts for its parent, as in 03_check_retrieval.py), and whether every expected provision is in the top 3.
Per language and split: top-3 pass rate, hit@1, MRR@K. Unchecked rows (checked_by empty) are measured but listed
separately, so numbers on expected answers nobody has confirmed are never quoted as results.

This file is not named retrieval_questions_*.csv on purpose: 03_check_retrieval.py (the build gate) does not read it.
Usage (from DRAG/sqlite_build/):
  python 05_eval_retrieval.py                 # split dev (default: what may be looked at while tuning)
  python 05_eval_retrieval.py --split test    # the final comparison only (used 2026-12-02)
  python 05_eval_retrieval.py --split outside-small --csv checks/eval_holdout_4.csv   # any outside batch: runs only
                                              # when every row is signed; kind "seen" rows are kept out of the totals;
                                              # grounded false alarms and misses are reported; the file's sha256 is printed
  python 05_eval_retrieval.py --split holdout # checks/eval_holdout.csv: questions written outside the team; runs only
                                              # when every row is checked (expect, or OUT_OF_SCOPE); run once
  python 05_eval_retrieval.py --split all --no-fill
  python 05_eval_retrieval.py                 # meaning-based search is on by default (needs 05_build_dense.py)
  python 05_eval_retrieval.py --no-dense      # BM25 only, for comparison
  --out reports/05_eval_bm25 keeps the two reports side by side
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

import db
import lookup as L

K = 10
TOP = 3


def covers(hit_id: str, want: str) -> bool:
    return hit_id == want or hit_id.startswith(want + "/")


def first_rank(hits: list[str], want: list[str]) -> int | None:
    for i, h in enumerate(hits, start=1):
        if any(covers(h, w) for w in want):
            return i
    return None


def all_in_top(hits: list[str], want: list[str], top: int = TOP) -> bool:
    return all(any(covers(h, w) for h in hits[:top]) for w in want)


def summarize(results: list[dict]) -> dict:
    n = len(results)
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "top3": sum(r["top3"] for r in results),
        "hit1": sum(r["rank"] == 1 for r in results),
        "mrr": round(sum(1 / r["rank"] for r in results if r["rank"]) / n, 3),
        "empty": sum(not r["hits"] for r in results),
    }


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--csv", default=str(db.HERE / "checks" / "eval_retrieval.csv"))
    ap.add_argument("--split", default="dev",
                    help="dev, test, all, or the split of an outside batch (holdout, outside-small, ...): an outside "
                         "split runs only when every row is signed")
    ap.add_argument("--no-fill", action="store_true", help="old behaviour: concept hits only, no BM25 fill-up")
    on = ap.add_mutually_exclusive_group()
    on.add_argument("--dense", dest="dense", action="store_const", const=True, default=None,
                    help="meaning-based search on (the default unless SAHARA_DENSE=0)")
    on.add_argument("--no-dense", dest="dense", action="store_const", const=False, help="BM25 only, for comparison")
    ap.add_argument("--dense-mode", choices=["plain", "csls"], default=None,
                    help="dense scoring (sets SAHARA_DENSE_MODE for this run; default plain)")
    ap.add_argument("--include-unchecked", action="store_true",
                    help="count unchecked rows in the groups too (a provisional look, labelled as such)")
    ap.add_argument("--out", default=str(db.HERE / "reports" / "05_eval_retrieval"))
    args = ap.parse_args()
    if args.dense_mode:
        os.environ["SAHARA_DENSE_MODE"] = args.dense_mode
    conn = db.connect(args.db)
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    if args.dense is None:
        args.dense = os.environ.get("SAHARA_DENSE", "1").strip() != "0"
    if args.dense:
        import dense as D
        if D.index_for(conn) is None:            # say it, rather than label a BM25 run as dense
            print("note: no usable dense vectors (missing or stale); this run is BM25 only")
            args.dense = False

    if args.split == "holdout" and Path(args.csv).name == "eval_retrieval.csv":
        args.csv = str(db.HERE / "checks" / "eval_holdout.csv")
    rows = list(csv.DictReader(open(args.csv, encoding="utf-8-sig")))
    if args.split not in ("dev", "test", "all"):  # an outside batch: measured once, on frozen and signed rows only
        open_rows = [r["id"] for r in rows if r["split"].strip() == args.split and not (r.get("checked_by") or "").strip()]
        if open_rows:
            raise SystemExit(f"holdout rows not checked yet: {', '.join(open_rows)}. Fill in expect and checked_by, "
                             "commit the file, then run this once.")
    results, out_of_scope = [], []
    for r in rows:
        if args.split != "all" and r["split"].strip() != args.split:
            continue
        want = [w.strip() for w in r["expect"].split(";") if w.strip()]
        if want == ["OUT_OF_SCOPE"]:             # not scored: shows what Sahara returns for a question it cannot answer
            hits = L.retrieve_law_sections(conn, r["question"].strip(), k=3, fill=not args.no_fill, dense=args.dense)
            out_of_scope.append({"id": r["id"], "question": r["question"].strip(), "lang": r["lang"].strip(),
                                 "kind": r["kind"].strip(), "grounded": L.grounded(hits, conn, r["question"].strip()),
                                 "hits": [{"prov_id": h.prov_id, "via": h.via} for h in hits]})
            continue
        unknown = [w for w in want if w not in known]
        if unknown:
            raise SystemExit(f"{r['id']}: expected {unknown} not in the database")
        hits = L.retrieve_law_sections(conn, r["question"].strip(), k=K, fill=not args.no_fill, dense=args.dense)
        ids = [h.prov_id for h in hits]
        results.append({
            "id": r["id"], "question": r["question"].strip(), "expect": want, "lang": r["lang"].strip(),
            "kind": r["kind"].strip(), "split": r["split"].strip(), "checked": bool((r.get("checked_by") or "").strip()),
            "hits": [{"prov_id": h.prov_id, "via": h.via} for h in hits],
            "rank": first_rank(ids, want), "top3": all_in_top(ids, want), "grounded": L.grounded(hits, conn, r["question"].strip()),
        })

    # kind "seen": a row known not to be unseen (e.g. a near-copy of an earlier question): reported, kept out of "all"
    seen = [r for r in results if r["kind"] == "seen"]
    results_all = results
    results = [r for r in results if r["kind"] != "seen"]
    checked = [r for r in results if r["checked"] or args.include_unchecked]
    unchecked = [r for r in results if not r["checked"]]
    label = "all (incl. unchecked: provisional)" if args.include_unchecked else "all (checked)"
    by = defaultdict(list)
    for r in checked:
        by[r["lang"]].append(r)
        by["kind:" + r["kind"]].append(r)
    table = {key: summarize(v) for key, v in sorted(by.items())}
    table[label] = summarize(checked)
    if not args.include_unchecked:
        table["unchecked (not results)"] = summarize(unchecked)
    if seen:
        table["seen (kept out of all)"] = summarize(seen)
    answerable = [r for r in checked]
    ground = {
        "answerable": len(answerable),
        "answerable_not_grounded (false alarms)": sum(not r["grounded"] for r in answerable),
        "out_of_scope": sum(r["kind"] != "seen" for r in out_of_scope),
        "out_of_scope_grounded (misses)": sum(r["grounded"] for r in out_of_scope if r["kind"] != "seen"),
    }
    csv_sha256 = hashlib.sha256(Path(args.csv).read_bytes()).hexdigest()

    lines = [f"Retrieval measurement, split={args.split}, fill={'off' if args.no_fill else 'on'}, "
             f"dense={(os.environ.get('SAHARA_DENSE_MODE') or 'plain') if args.dense else 'off'}, K={K}", ""]
    lines.append(f"{'group':26} {'n':>3} {'top-3':>7} {'hit@1':>7} {'MRR':>6} {'empty':>6}")
    for key, s in table.items():
        if s["n"]:
            lines.append(f"{key:26} {s['n']:>3} {s['top3']:>3}/{s['n']:<3} {s['hit1']:>3}/{s['n']:<3} {s['mrr']:>6} {s['empty']:>6}")
    lines.append("")
    lines.append(f"grounded: {ground['answerable_not_grounded (false alarms)']} of {ground['answerable']} answerable "
                 f"questions not grounded (false alarms); {ground['out_of_scope_grounded (misses)']} of "
                 f"{ground['out_of_scope']} out-of-scope questions grounded (misses)")
    lines.append(f"file: {args.csv} sha256 {csv_sha256}")
    lines.append("")
    for r in results_all:
        mark = "ok  " if r["top3"] else "MISS"
        top = ", ".join(f"{h['prov_id']} ({h['via']})" for h in r["hits"][:TOP]) or "(nothing)"
        flag = ("" if r["checked"] else "  [unchecked]") + ("  [seen: not in all]" if r["kind"] == "seen" else "") + \
            ("" if r["grounded"] else "  [not grounded]")
        lines.append(f"{mark} {r['id']} [{r['lang']}] {r['question']}{flag}")
        lines.append(f"       want {';'.join(r['expect'])}, rank {r['rank'] or '-'}; top 3: {top}")
    if out_of_scope:
        lines.append("")
        lines.append(f"Out of scope (not scored, {len(out_of_scope)}): what Sahara returns where the law it holds has no answer")
        for r in out_of_scope:
            top = ", ".join(f"{h['prov_id']} ({h['via']})" for h in r["hits"]) or "(nothing)"
            seen_mark = "  [seen: not counted]" if r["kind"] == "seen" else ""
            lines.append(f"     {r['id']} [{r['lang']}] {r['question']}  [grounded: {r['grounded']}]{seen_mark}")
            lines.append(f"       top 3: {top}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"split": args.split, "fill": not args.no_fill, "dense": args.dense,
                                                    "summary": table, "grounded": ground, "csv_sha256": csv_sha256,
                                                    "results": results_all, "out_of_scope": out_of_scope}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines[:len(table) + 7]))
    print(f"\nPer question: {out.with_suffix('.txt')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
