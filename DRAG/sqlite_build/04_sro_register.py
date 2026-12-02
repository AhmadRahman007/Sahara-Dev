"""Stage 4b: load the hand-checked SRO register and make the SRO texts searchable. Deterministic; no LLM.

Reads   checks/sro_register.csv (one row per SRO, checked_by filled), the SRO pages (stage 1, doc_ids SRO*)
Writes  sro, provision (one row per SRO, kind 'sro', prov_id SRO/<no>), build_run / build_issue, reports/04_sro.json

The register is the authority on draft / final and supersession; the OCR text is checked against it, never the
other way round. An SRO is in force only if it is final and not superseded; drafts and superseded SROs are stored
with status 'omitted' (BM25 searches in-force provisions only), so they can be shown but never applied.
Checks
  ERROR sro_not_checked          a register row has no checked_by (an unchecked row could let a draft be applied)
  ERROR sro_date_bad             date or checked_on is not YYYY-MM-DD
  ERROR sro_placeholder          a field still holds a template placeholder ("____", "MM", "<city>")
  ERROR sro_doc_missing          the register names a doc_id that was not extracted (stage 1)
  ERROR sro_unregistered         an SRO document was extracted but is not in the register
  ERROR sro_kind_contradicts_text  the register says final but the text says "proposes to make" / "draft", or the
                                 register says draft but the text says "is pleased to" and has no draft wording
  ERROR sro_supersession_inconsistent  A.superseded_by = B but B (registered) does not list A in supersedes, or back
  WARN  sro_kind_unreadable      neither wording is readable in the OCR (the register's word stands)
  WARN  sro_low_text_quality     text quality < 0.6: the searchable text is marked needs_verification
  WARN  sro_target_not_loaded    it changes an SRO that is not in the register (e.g. SRO 1712(I)/2024)
Usage (from DRAG/sqlite_build/):
  python 04_sro_register.py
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

STAGE = "04_sro_register"
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DRAFT_WORDS = re.compile(r"proposes\s+to\s+make|\bdraft\b", re.I)
FINAL_WORDS = re.compile(r"(?:is|are)\s+pleased\s+to", re.I)
WORD = re.compile(r"\S+")
CLEAN_WORD = re.compile(r"^[(\[\"'“]?[A-Za-z][a-z]+[.,;:)\]\"'”]*$|^[A-Z]{2,}[.,;:]?$|^[(\[]?\d[\d,./()]*[)\].,;:]?$")
QUALITY_MIN = 0.6


def text_quality(text: str) -> float:
    """Share of whitespace-separated tokens that look like a real word or number ('Revenue', 'FBR', '1,050,000');
    OCR noise ('ReYenue' passes, 'i55!U!-' and ':z' do not). 0 for an empty text."""
    toks = WORD.findall(text)
    return round(sum(1 for t in toks if CLEAN_WORD.match(t)) / len(toks), 3) if toks else 0.0


def sro_refs(field: str) -> list[str]:
    return [x.strip() for x in (field or "").split(";") if x.strip()]


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str, str | None]] = []

    reg = list(csv.DictReader(open(Path(args.checks_dir) / "sro_register.csv", encoding="utf-8-sig")))
    reg = [{k: (v or "").strip() for k, v in r.items()} for r in reg]
    by_no = {r["sro_no"]: r for r in reg}
    extracted = {d for (d,) in conn.execute("SELECT doc_id FROM source_doc WHERE doc_id LIKE 'SRO%'")}
    for d in sorted(extracted - {r["doc_id"] for r in reg}):
        issues.append(("ERROR", "sro_unregistered", f"{d} was extracted but is not in checks/sro_register.csv", d))

    loaded = []
    for r in reg:
        d = r["doc_id"]
        if not r["checked_by"]:
            issues.append(("ERROR", "sro_not_checked", f"{d} ({r['sro_no']}): checked_by is empty", d))
        for col in ("date", "checked_on"):
            if r[col] and not ISO.match(r[col]) or (col == "checked_on" and r["checked_by"] and not r[col]):
                issues.append(("ERROR", "sro_date_bad", f"{d}: {col} {r[col]!r}, write YYYY-MM-DD", d))
        for col, val in r.items():
            if col and re.search(r"__|\bMM\b|\bDD\b|<[a-z ]+>", val or ""):
                issues.append(("ERROR", "sro_placeholder", f"{d}: {col} still holds a placeholder: {val!r}", d))
        if r["kind"] not in ("final", "draft"):
            issues.append(("ERROR", "sro_kind_contradicts_text", f"{d}: kind {r['kind']!r} is neither final nor draft", d))
        if d not in extracted:
            issues.append(("ERROR", "sro_doc_missing", f"{d} is in the register but was not extracted (run 01_extract_pages.py)", d))
            continue
        pages = conn.execute("SELECT pdf_page, raw_text FROM page WHERE doc_id = ? ORDER BY pdf_page", (d,)).fetchall()
        text = "\n".join(t for _, t in pages)
        q = text_quality(text)
        says_draft, says_final = bool(DRAFT_WORDS.search(text)), bool(FINAL_WORDS.search(text))
        if r["kind"] == "final" and says_draft:
            issues.append(("ERROR", "sro_kind_contradicts_text", f"{d}: register says final, the text has draft wording", d))
        elif r["kind"] == "draft" and says_final and not says_draft:
            issues.append(("ERROR", "sro_kind_contradicts_text", f"{d}: register says draft, the text says 'is pleased to'", d))
        elif not says_draft and not says_final:
            issues.append(("WARN", "sro_kind_unreadable", f"{d}: neither draft nor final wording readable (quality {q})", d))
        if q < QUALITY_MIN:
            issues.append(("WARN", "sro_low_text_quality", f"{d}: text quality {q} < {QUALITY_MIN}; searchable text marked "
                                                         "needs_verification", d))
        m = re.match(r"SRO (\S+)", r["instrument"])
        if m and m.group(1) not in by_no:
            issues.append(("WARN", "sro_target_not_loaded", f"{d} changes SRO {m.group(1)}, which is not in the register", d))
        for old in sro_refs(r["supersedes"]):
            if old in by_no and r["sro_no"] not in sro_refs(by_no[old]["superseded_by"]):
                issues.append(("ERROR", "sro_supersession_inconsistent", f"{d} supersedes {old}, but {old} has superseded_by "
                                                                         f"{by_no[old]['superseded_by']!r}", d))
        for new in sro_refs(r["superseded_by"]):
            if new in by_no and r["sro_no"] not in sro_refs(by_no[new]["supersedes"]):
                issues.append(("ERROR", "sro_supersession_inconsistent", f"{d} is superseded by {new}, but {new} has "
                                                                         f"supersedes {by_no[new]['supersedes']!r}", d))
        in_force = int(r["kind"] == "final" and not r["superseded_by"])
        loaded.append((r, d, pages, text, q, in_force))

    errors = [i for i in issues if i[0] == "ERROR"]
    if not errors:
        with conn:
            conn.execute("DELETE FROM provision WHERE kind = 'sro'")
            conn.execute("DELETE FROM sro")
            for r, d, pages, text, q, in_force in loaded:
                conn.execute("INSERT INTO sro VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (d, r["sro_no"], r["date"] or None, r["issued_by"], r["under"], r["kind"], r["instrument"],
                              r["changes"], r["finalises_draft"], r["supersedes"], r["superseded_by"], in_force,
                              int(r["salaried_scope"] == "yes"), q, r["note"], r["checked_by"], r["checked_on"]))
                why = [] if in_force else ["DRAFT: never applied" if r["kind"] == "draft" else f"superseded by {r['superseded_by']}"]
                if q < QUALITY_MIN:
                    why.append(f"OCR text quality {q}: read the PDF")
                heading = f"S.R.O. {r['sro_no']}: {r['changes']}"[:300]
                conn.execute(
                    "INSERT INTO provision (prov_id, doc_id, parent_id, kind, number, sort_key, heading, text, text_marked, status, "
                    "start_page, end_page, start_line, end_line, parse_rule, text_sha256, needs_verification, verification_note) "
                    "VALUES (?, ?, NULL, 'sro', ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 'sro_register', ?, 1, ?)",
                    (f"SRO/{r['sro_no']}", d, r["sro_no"], f"{r['date']} {r['sro_no']}", heading, text, text,
                     "in_force" if in_force else "omitted", pages[0][0], pages[-1][0],
                     hashlib.sha256(text.encode("utf-8")).hexdigest(),
                     "; ".join(why + ["OCR text of a scanned notice: figures must be read from the PDF"])))
            conn.execute("INSERT INTO provision_fts(provision_fts) VALUES ('rebuild')")
    for sev, code, msg, obj in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg, doc_id=obj, object_id=obj)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "registered": len(reg),
               "loaded": 0 if errors else len(loaded),
               "in_force": sum(x[5] for x in loaded), "drafts": sum(1 for x in loaded if x[0]["kind"] == "draft"),
               "superseded": sum(1 for x in loaded if x[0]["superseded_by"]),
               "text_quality": {x[1]: x[4] for x in loaded},
               "issues": [f"{s} [{c}] {m}" for s, c, m, _ in issues], "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "04_sro.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
