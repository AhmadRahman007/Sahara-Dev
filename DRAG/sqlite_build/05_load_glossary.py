"""Stage 5b: load the Urdu glossary (Urdu-script and Roman Urdu tax words -> English). Deterministic; no LLM.

The concept table and BM25 read only a-z words, so a question in Urdu script reached neither. lookup.retrieve_law_sections
appends the glossary's English for every glossary term in the question before the concept table and BM25 run
(dense search still reads the question as asked). "کیا میرے بونس پر ٹیکس لگتا ہے" -> + "bonus tax" -> concept bonus -> s.12.

Reads   checks/glossary_urdu*.csv (term, english, kind script|roman|mixed, why, checked_by, checked_on), every file
Writes  glossary, glossary_meta (rows, provisional, csv sha256, build run), build_run / build_issue,
        reports/05_glossary.json

Checks
  - ERROR glossary_not_checked     a row has no checked_by: nothing is loaded (with --provisional: loaded, and
                                   03_check_retrieval.py fails with glossary_provisional until every row is checked)
  - ERROR glossary_kind_bad        kind is not script, roman or mixed (both alphabets, e.g. "atl سے نکل"), or the term
                                   is not written that way
  - ERROR glossary_english_bad     english is not lower-case words separated by single spaces
  - ERROR glossary_duplicate       the same term (after folding spellings) twice
  - ERROR glossary_date_bad        checked_on is not YYYY-MM-DD
  - ERROR glossary_lookup_failed   after loading, the term does not find its own row in a question
  - INFO  english_reaches_concept  how many rows lead to a concept-table term
Usage (from DRAG/sqlite_build/):
  python 05_load_glossary.py
  python 05_load_glossary.py --provisional     # measure before every row is checked; never ship this
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import db
import lookup as L

STAGE = "05_load_glossary"
ENGLISH_RE = re.compile(r"^[a-z0-9]+( [a-z0-9]+)*$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS glossary (
    term       TEXT PRIMARY KEY,      -- folded with lookup.normalize
    english    TEXT NOT NULL,
    kind       TEXT NOT NULL,         -- script | roman
    checked_by TEXT NOT NULL          -- '' only in a provisional load
);
CREATE TABLE IF NOT EXISTS glossary_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def check_rows(rows: list[dict]) -> tuple[list[tuple], list[tuple[str, str, str]]]:
    """(term, english, kind, checked_by) rows that may be loaded, and the issues found."""
    issues, good, seen = [], [], {}
    unchecked = [r["term"] for r in rows if not (r.get("checked_by") or "").strip()]
    if unchecked:
        issues.append(("ERROR", "glossary_not_checked", f"{len(unchecked)} of {len(rows)} rows have no checked_by "
                                                         f"(first: {', '.join(unchecked[:5])})"))
    for n, r in enumerate(rows, start=2):
        raw, english, kind = r["term"].strip(), r["english"].strip(), r["kind"].strip()
        term = L.normalize(raw)
        latin = bool(re.search(r"[a-z]", term))
        urdu = bool(re.search(r"[؀-ۿ]", term))
        if kind not in ("script", "roman", "mixed") or not term or (kind == "script" and (latin or not urdu)) \
                or (kind == "roman" and (urdu or not latin)) or (kind == "mixed" and not (latin and urdu)):
            issues.append(("ERROR", "glossary_kind_bad", f"line {n}: {raw!r} kind {kind!r}"))
            continue
        if not ENGLISH_RE.match(english):
            issues.append(("ERROR", "glossary_english_bad", f"line {n}: {raw!r} -> {english!r}"))
            continue
        checked_by = (r.get("checked_by") or "").strip()
        if checked_by and not re.match(r"^\d{4}-\d{2}-\d{2}$", (r.get("checked_on") or "").strip()):
            issues.append(("ERROR", "glossary_date_bad", f"line {n}: checked_on {r.get('checked_on')!r}, write YYYY-MM-DD"))
        if term in seen:
            issues.append(("ERROR", "glossary_duplicate", f"line {n}: {raw!r} is line {seen[term]} after folding"))
            continue
        seen[term] = n
        good.append((term, english, kind, checked_by))
    return good, issues


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--csv", action="append", help="glossary file(s); default: every checks/glossary_urdu*.csv")
    ap.add_argument("--provisional", action="store_true",
                    help="load rows nobody has checked yet, for measuring only (the gate fails while this is loaded)")
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    files = [Path(f) for f in args.csv] if args.csv else sorted((db.HERE / "checks").glob("glossary_urdu*.csv"))
    raw = b"".join(f.read_bytes() for f in files)
    rows = [r for f in files for r in csv.DictReader(f.read_bytes().decode("utf-8-sig").splitlines())]
    good, issues = check_rows(rows)
    provisional = any(not g[3] for g in good)
    if args.provisional:
        issues = [("WARN", c, m) if c == "glossary_not_checked" else (s, c, m) for s, c, m in issues]

    blocking = [i for i in issues if i[0] == "ERROR"]
    conn.executescript(SCHEMA)
    loaded = 0
    if not blocking:
        with conn:
            conn.execute("DELETE FROM glossary")
            conn.execute("DELETE FROM glossary_meta")
            conn.executemany("INSERT INTO glossary (term, english, kind, checked_by) VALUES (?, ?, ?, ?)", good)
            meta = {"rows": str(len(good)), "provisional": "1" if provisional else "0",
                    "csv_sha256": hashlib.sha256(raw).hexdigest(), "built_at": db.utc_now(), "build_run": str(run_id)}
            conn.executemany("INSERT INTO glossary_meta (key, value) VALUES (?, ?)", meta.items())
        loaded = len(good)
        for term, english, *_ in good:
            if (term, english) not in L.glossary_english(conn, f"kya {term} hai"):
                issues.append(("ERROR", "glossary_lookup_failed", f"{term!r} does not find its own row"))
        concept_terms = {r[0] for r in conn.execute("SELECT term FROM concept")}
        reach = sum(1 for _, e, *_ in good if any(f" {t} " in f" {e} " for t in concept_terms))
        issues.append(("INFO", "english_reaches_concept", f"{reach} of {len(good)} rows lead to a concept-table term"))

    errors = [i for i in issues if i[0] == "ERROR"]
    if errors and loaded:
        with conn:
            conn.execute("DELETE FROM glossary")
            conn.execute("DELETE FROM glossary_meta")
        loaded = 0
    for sev, code, msg in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "rows_in_csv": len(rows),
               "loaded": loaded, "provisional": bool(loaded and provisional),
               "issues": [f"{s} [{c}] {m}" for s, c, m in issues], "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "05_glossary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
