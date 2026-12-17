"""Stage 3 closing check: salaried test questions must find their provisions. Deterministic; no LLM.

Reads   checks/retrieval_questions_<scope>.csv (salaried, business) (question, expected prov_ids separated by ';', the route it should take,
        checked_by: the person who confirmed the expected provisions against the law)
Writes  build_run / build_issue, reports/03_retrieval.json and reports/03_retrieval.txt (top 3 per question)

A question passes when every expected provision is in the top 3 of lookup.retrieve_law_sections(). A hit on a sub-provision counts
for its parent (ITO/s13/ss7 answers ITO/s13).
  - ERROR retrieval_miss          an expected provision is not in the top 3
  - ERROR question_not_checked    checked_by is empty (results are still printed, so the expected answers can be judged)
  - ERROR question_expect_unknown an expected prov_id is not in the database
  - WARN  route_differs           found, but by another route than expected (e.g. BM25 where a concept term was meant)
Meaning-based search (dense.py) is on by default, as in the API, so the gate checks what users get:
  - WARN  dense_missing           no vectors in the database: checked with BM25 only (run 05_build_dense.py)
  - WARN  dense_stale             vectors built from older text: ignored, checked with BM25 only (rerun 05_build_dense.py)
  - ERROR dense_unavailable       vectors are there but the model cannot be loaded (would silently fall back to BM25)
  With --dense, missing or stale vectors are errors too.
  - ERROR glossary_provisional    the Urdu glossary was loaded with rows nobody has checked (05_load_glossary.py --provisional)
Usage (from DRAG/sqlite_build/):
  python 03_check_retrieval.py               # as the API runs (dense on unless SAHARA_DENSE=0)
  python 03_check_retrieval.py --no-dense    # BM25 only, for comparison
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


def dense_check(conn, asked: bool | None, issues: list) -> tuple[bool, str]:
    """Whether this run uses meaning-based search, and a one-line note for the summary."""
    wanted = asked if asked is not None else os.environ.get("SAHARA_DENSE", "1").strip() != "0"
    if not wanted:
        return False, "off"
    try:
        import dense as D
        st = D.status(conn)
    except ImportError as e:
        issues.append(("ERROR", "dense_unavailable", f"dense.py cannot be imported: {e}"))
        return False, "unavailable"
    must = "ERROR" if asked else "WARN"
    if not st["present"]:
        issues.append((must, "dense_missing", "no dense vectors in the database: checked with BM25 only "
                                              "(python 05_build_dense.py)"))
        return False, "missing"
    if not st["fresh"]:
        issues.append((must, "dense_stale", "dense vectors were built from older text and are ignored: checked with "
                                            "BM25 only (python 05_build_dense.py)"))
        return False, "stale"
    try:
        D.index_for(conn).encode_query("check")
    except Exception as e:                       # the API would fall back to BM25 without saying so to the user
        issues.append(("ERROR", "dense_unavailable", f"model {st['model']} cannot be loaded: {type(e).__name__}: {e}"[:400]))
        return False, "unavailable"
    return True, f"on ({st['model']}, {st['pieces']} pieces, {os.environ.get('SAHARA_DENSE_MODE', 'plain')})"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    on = ap.add_mutually_exclusive_group()
    on.add_argument("--dense", dest="dense", action="store_const", const=True, default=None,
                    help="require meaning-based search (missing or stale vectors are errors)")
    on.add_argument("--no-dense", dest="dense", action="store_const", const=False, help="BM25 only")
    ap.add_argument("--dense-mode", choices=["plain", "csls"], default=None, help="dense scoring (default plain)")
    args = ap.parse_args()
    if args.dense_mode:
        os.environ["SAHARA_DENSE_MODE"] = args.dense_mode
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str]] = []
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    use_dense, dense_note = dense_check(conn, args.dense, issues)
    try:
        gmeta = dict(conn.execute("SELECT key, value FROM glossary_meta").fetchall())
    except Exception:                            # sqlite3.OperationalError: no glossary loaded in this database
        gmeta = {}
    if gmeta.get("provisional") == "1":
        issues.append(("ERROR", "glossary_provisional", "the Urdu glossary holds unchecked rows: check them, then "
                                                        "python 05_load_glossary.py"))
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
        hits = L.retrieve_law_sections(conn, q, dense=use_dense)[:TOP]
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
               "blocking_errors": len(errors), "dense": dense_note,
               "glossary": f"{gmeta.get('rows')} rows{' (provisional)' if gmeta.get('provisional') == '1' else ''}"
                           if gmeta else "none"}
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
