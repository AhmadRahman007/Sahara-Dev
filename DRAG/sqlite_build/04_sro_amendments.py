"""Stage 4c: attach the changes made to the Income Tax Rules, 2002 by in-force SROs. Deterministic; no LLM.

Reads   sro (stage 4b register: only final, not-superseded SROs whose instrument is the Rules), their pages, provision
Writes  amendment (one row per instruction, amend_id <doc>/<n>, attached, never merged), build_run / build_issue,
        reports/04_sro_amendments.json
Like the Finance Act (stage 3b), an amendment is attached to the deepest existing provision its address names
(rule 81B, sub-rule (9) -> ITR/s81B/ss9). The new text is OCR of a scanned notice: every row is needs_verification.
Checks
  ERROR sro_amend_unreadable   an in-force SRO that amends the Rules gives no instruction (or one without new text)
  ERROR sro_amend_from_draft   an amendment row exists for a draft or superseded SRO (must never happen)
  WARN  sro_amend_unresolved   no provision of the parsed Rules matches the address
Usage (from DRAG/sqlite_build/):
  python 04_sro_amendments.py
"""

from __future__ import annotations

import argparse
import json
import sys

import db
import fa_amend as F
import sro_amend as S

STAGE = "04_sro_amendments"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str, str | None]] = []
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision WHERE doc_id = 'RULES2002'")}
    sros = conn.execute("SELECT doc_id, sro_no, date FROM sro WHERE in_force = 1 AND instrument = 'Income Tax Rules 2002' "
                        "ORDER BY date, doc_id").fetchall()
    rows = []
    for doc, no, date in sros:
        pages = conn.execute("SELECT pdf_page, raw_text FROM page WHERE doc_id = ? ORDER BY pdf_page", (doc,)).fetchall()
        ins, problems = S.instructions(doc, pages)
        for p in problems:
            issues.append(("ERROR", "sro_amend_unreadable", p, doc))
        if not ins and not problems:
            issues.append(("ERROR", "sro_amend_unreadable", f"{doc}: no instruction found", doc))
        for i in ins:
            if i.action != "omitted" and not i.new_text:
                issues.append(("ERROR", "sro_amend_unreadable", f"{i.amend_id}: no new text", doc))
            cands = F.target_candidates(i.target_raw, "ITR")
            target = next((c for c in cands if c in known), None)
            if target is None:
                issues.append(("WARN", "sro_amend_unresolved", f"{i.amend_id}: {i.target_raw!r} -> {cands}: none in the Rules", doc))
            rows.append((i.amend_id, doc, i.pdf_page, None, "RULES2002", i.target_raw, target, i.action, None, i.new_text,
                         date, None, "resolved" if target else "unresolved",
                         f"S.R.O. {no}; candidates {cands}", 1,
                         "OCR of a scanned SRO: read the new text from the PDF before relying on it"))
    errors = [i for i in issues if i[0] == "ERROR"]
    with conn:
        conn.execute("DELETE FROM amendment WHERE doc_id IN (SELECT doc_id FROM sro)")
        if not errors:
            conn.executemany(
                "INSERT INTO amendment (amend_id, doc_id, pdf_page, printed_page, target_act, target_raw, target_prov_id, action, "
                "old_words, new_text, effective_from, effective_tax_year, resolution, resolution_note, needs_verification, "
                "verification_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        bad = conn.execute("SELECT a.amend_id FROM amendment a JOIN sro s ON s.doc_id = a.doc_id WHERE s.in_force = 0").fetchall()
    for (a,) in bad:
        issues.append(("ERROR", "sro_amend_from_draft", f"{a} comes from a draft or superseded SRO", a.split("/")[0]))
    errors = [i for i in issues if i[0] == "ERROR"]
    for sev, code, msg, obj in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg, doc_id=obj, object_id=obj)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "sros_amending_rules": [d for d, *_ in sros],
               "instructions": len(rows), "loaded": 0 if errors else len(rows),
               "attached": [f"{r[0]} {r[7]} -> {r[6]}" for r in rows],
               "issues": [f"{s} [{c}] {m}" for s, c, m, _ in issues], "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "04_sro_amendments.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
