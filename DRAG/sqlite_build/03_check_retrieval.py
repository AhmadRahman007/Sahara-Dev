"""Stage 3 closing check: salaried test questions must find their provisions. Deterministic; no LLM.

Reads   checks/retrieval_questions_<scope>.csv (salaried, business) (question, expected prov_ids separated by ';', the route it should take,
        checked_by: the person who confirmed the expected provisions against the law)
Writes  build_run / build_issue, reports/03_retrieval.json and reports/03_retrieval.txt (top 3 per question)

A question passes when every expected provision is in the top 3 of lookup.retrieve(). A hit on a sub-provision counts
for its parent (ITO/s13/ss7 answers ITO/s13).
  - ERROR retrieval_miss          an expected provision is not in the top 3
  - ERROR question_not_checked    checked_by is empty (results are still printed, so the expected answers can be judged)
  - ERROR question_expect_unknown an expected prov_id is not in the database
  - WARN  route_differs           found, but by another route than expected (e.g. BM25 where a concept term was meant)
Usage (from DRAG/sqlite_build/):
  python 03_check_retrieval.py
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import db
import lookup as L

STAGE = "03_check_retrieval"
TOP = 3


def covers(hit_id: str, want: str) -> bool:
    return hit_id == want or hit_id.startswith(want + "/")


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    ap.add_argument("--dense", action="store_true", help="check with meaning-based search switched on (dense.py)")
    ap.add_argument("--dense-mode", choices=["plain", "csls"], default=None, help="dense scoring (default plain)")
    args = ap.parse_args()
    if args.dense_mode:
        os.environ["SAHARA_DENSE_MODE"] = args.dense_mode
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str]] = []
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    # every retrieval_questions_<scope>.csv (salaried, business, ...)
    rows = []
    for f in sorted(Path(args.checks_dir).glob("retrieval_questions_*.csv")):
        for i, r in enumerate(csv.DictReader(open(f, encoding="utf-8-sig")), start=2):
            rows.append((f"{f.stem.split('_', 2)[2]} {i}", r))
    lines, passed = [], 0
    for n, r in rows:
        q, route = r["question"].strip(), r["route"].strip()
        want = [w.strip() for w in r["expect"].split(";") if w.strip()]
        if not (r.get("checked_by") or "").strip():
            issues.append(("ERROR", "question_not_checked", f"line {n}: {q!r}"))
        for w in want:
            if w not in known:
                issues.append(("ERROR", "question_expect_unknown", f"line {n}: {q!r} expects {w}, not in the database"))
        hits = L.retrieve(conn, q, dense=args.dense)[:TOP]
        ids = [h.prov_id for h in hits]
        missing = [w for w in want if not any(covers(i, w) for i in ids)]
        via = hits[0].via if hits else "none"
        ok = not missing
        passed += ok
        if missing:
            issues.append(("ERROR", "retrieval_miss", f"line {n}: {q!r} via {via}: missing {missing}, top {TOP} {ids}"))
        elif via != route:
            issues.append(("WARN", "route_differs", f"line {n}: {q!r} found via {via}, expected {route}"))
        lines.append(f"{'PASS' if ok else 'MISS'}  {q}\n      expect {';'.join(want)} ({route}); got via {via}: "
                     + ", ".join(f"{h.prov_id} {(h.heading or '')[:40]!r}" for h in hits))

    errors = [i for i in issues if i[0] == "ERROR"]
    for sev, code, msg in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "questions": len(rows),
               f"found_in_top{TOP}": passed, "issues": [f"{s} [{c}] {m}" for s, c, m in issues],
               "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "03_retrieval.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (db.HERE / "reports" / "03_retrieval.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
