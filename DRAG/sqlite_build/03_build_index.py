"""Stage 3d: build the full-text index (SQLite FTS5, BM25) over the parsed provisions and check retrieval. No LLM.

Reads   provision rows of the documents parsed by stage 2 (ITO2001, RULES2002)
Writes  provision_fts (rebuilt from provision), build_run / build_issue, reports/03_index.json

Checks
  - index_count_mismatch      ERROR  the index holds a different number of rows than provision
  - exact_lookup_failed       ERROR  "section N" / "rule N" does not return that section or rule (every one is tried)
  - scope_lookup_failed       ERROR  a salaried-scope provision is not returned by its own legal address
  - scope_heading_not_top3    WARN   searching a scope provision's own heading does not put it in the top 3 (BM25)
Usage (from DRAG/sqlite_build/):
  python 03_build_index.py
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import db
import lookup as L

STAGE = "03_build_index"
DOCS = {"ITO2001": "ITO", "RULES2002": "ITR"}


def address(prov_id: str) -> str | None:
    """The words a user would type for a provision id: ITO/s149/ss1 -> 's.149(1)', ITR/s4 -> 'rule 4',
    ITO/sch1/pI/divI -> 'First Schedule, Part I, Division I'."""
    p = prov_id.split("/")
    if p[1].startswith("s") and not p[1].startswith("sch"):
        n = p[1][1:]
        sub = f"({p[2][2:]})" if len(p) > 2 and p[2].startswith("ss") else ""
        return (f"rule {n}{sub}" if p[0] == "ITR" else f"s.{n}{sub}")
    if p[1].startswith("sch") and p[0] == "ITO":
        words = [f"{L.ORDINALS[int(p[1][3:]) - 1].title()} Schedule"]
        if len(p) > 2 and p[2].startswith("p"):
            words.append(f"Part {p[2][1:]}")
        if len(p) > 3 and p[3].startswith("div"):
            words.append(f"Division {p[3][3:]}")
        return ", ".join(words)
    return None


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple] = []

    def issue(sev, code, msg, doc=None, page=None, obj=None):
        issues.append((sev, code, msg, doc, page, obj))

    present = {d for (d,) in conn.execute("SELECT DISTINCT doc_id FROM provision")} & set(DOCS)
    for d in sorted(set(DOCS) - present):
        issue("WARN", "document_not_parsed", f"{d} has no provisions: run stage 2 for it first", d)

    conn.execute("INSERT INTO provision_fts(provision_fts) VALUES ('rebuild')")
    conn.commit()
    n_prov = conn.execute("SELECT COUNT(*) FROM provision").fetchone()[0]
    n_fts = conn.execute("SELECT COUNT(*) FROM provision_fts_docsize").fetchone()[0]
    if n_prov != n_fts:
        issue("ERROR", "index_count_mismatch", f"provision has {n_prov} rows, the index {n_fts}")

    # every section and rule must come back from its own address
    tried = failed = 0
    for pid, doc, page in conn.execute("SELECT prov_id, doc_id, start_page FROM provision WHERE kind = 'section' "
                                       "AND doc_id IN ('ITO2001', 'RULES2002') ORDER BY doc_id, sort_key").fetchall():
        q = address(pid) if "~" not in pid else None     # "~": a second row with the same number (duplicate_id)
        if not q:
            continue
        tried += 1
        got = [h.prov_id for h in L.exact(conn, q)]
        if got[:1] != [pid]:
            failed += 1
            issue("ERROR", "exact_lookup_failed", f"'{q}' returned {got or 'nothing'}, expected {pid}", doc, page, pid)

    # the salaried scope: its address, and its heading through BM25
    scope_file = Path(args.checks_dir) / "scope_salaried.csv"
    scope = [r["prov_id"].strip() for r in csv.DictReader(open(scope_file, encoding="utf-8-sig"))] if scope_file.exists() else []
    scope_results = {}
    for pid in dict.fromkeys(scope):
        row = conn.execute("SELECT heading, doc_id, start_page FROM provision WHERE prov_id = ?", (pid,)).fetchone()
        if not row:
            continue
        heading, doc, page = row
        q = address(pid)
        got = [h.prov_id for h in L.exact(conn, q)] if q else []
        if q and got[:1] != [pid]:
            issue("ERROR", "scope_lookup_failed", f"'{q}' returned {got or 'nothing'}, expected {pid}", doc, page, pid)
        top = [h.prov_id for h in L.bm25(conn, heading, k=3)] if heading else []
        if heading and pid not in top:
            issue("WARN", "scope_heading_not_top3", f"searching its heading '{heading}' gave {top}", doc, page, pid)
        scope_results[pid] = {"address": q, "exact": got[:1], "heading_search_top3": top}

    for sev, code, msg, doc, page, obj in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg, doc, page, obj)
    errors = [i for i in issues if i[0] == "ERROR"]
    summary = {
        "status": "failed" if errors else "passed", "run_id": run_id,
        "documents": sorted(present), "provisions": n_prov, "indexed": n_fts,
        "exact_lookups_tried": tried, "exact_lookups_failed": failed,
        "scope": scope_results,
        "issues": {f"{s} {c}": sum(1 for i in issues if i[0] == s and i[1] == c) for s, c in sorted({(i[0], i[1]) for i in issues})},
        "first_issues": [f"[{i[1]}] {i[2]}" for i in issues[:25]],
        "blocking_errors": len(errors),
    }
    db.finish_run(conn, run_id, summary["status"], summary)
    out = db.HERE / "reports" / "03_index.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
