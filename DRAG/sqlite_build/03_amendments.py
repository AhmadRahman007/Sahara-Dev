"""Stage 3b: attach the Finance Act 2026 amendments of the Income Tax Ordinance to the provisions they change.
Deterministic; no LLM. Amendments are attached, not merged: the Ordinance text stays as printed (Laiba's decision).

Reads   page rows of FA2026 (stage 1), provision rows of ITO2001 (stage 2), checks/scope_salaried.csv,
        checks/slab_salaried_ITO2001.csv
Writes  amendment (one row per instruction), build_run / build_issue, reports/03_amendments_FA2026.json/.csv

Checks (ERROR if the target is in the salaried scope, otherwise WARN, unless marked ERROR)
  - section_not_found           ERROR  "5. Amendments of the Income Tax Ordinance" not found, or s.6 not found after it
  - item_sequence_gap           ERROR  top-level items are not (1), (2), ... (N) without a gap
  - commencement_not_found      ERROR  s.1(2) "come into force on the first day of July, 2026" not found
  - numbering_irregular                the Act's own numbering slips ((33)(c) twice, (45)(c)(vi) twice)
  - no_instruction                     an item with no "shall be substituted/inserted/omitted/added"
  - quotes_unbalanced                  an item whose quotes do not pair up (old/new words may be cut wrong)
  - target_unresolved                  none of the provision ids its words point to exists
  - old_words_not_found                the words to be replaced (or the anchor) do not occur in the target text
  - slab_table_mismatch         ERROR  the new Division I table (44)(a)(i) differs from the signed TY2027 slab rows
A finding reviewed by a person and recorded in checks/amendment_verdicts_FA2026.csv (amend_id, issue, verdict,
checked_by, checked_on) is a WARN that names the reviewer, and the row is no longer needs_verification. A row whose
checked_by is empty counts for nothing. There are no waivers.
Every flagged instruction is stored with needs_verification = 1 and the reason.
Usage (from DRAG/sqlite_build/):
  python 03_amendments.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import db
import fa_amend as F

STAGE = "03_amendments"
DOC, TARGET_DOC, PREFIX = "FA2026", "ITO2001", "ITO"
START = re.compile(r"^\s*5\.\s+Amendments of the Income Tax Ordinance, 2001")
END = re.compile(r"^\s*6\.\s+Amendments? of")
COMMENCEMENT = re.compile(r"come\s+into\s+force\s+on\s+the\s+first\s+day\s+of\s+July,\s+2026", re.I)
EFFECTIVE_FROM, EFFECTIVE_TAX_YEAR = "2026-07-01", 2027      # s.1(2); a Finance Act of year N applies from tax year N+1


def comparable(s: str) -> str:
    """For finding old words in a provision: words and figures only (no markers, brackets, quotes, punctuation or
    line-break hyphens), single spaces, lower case. ', a non-banking finance company,' -> 'a non banking finance company'."""
    s = re.sub(r"\{\{fn:\d+\}\}", " ", s or "")
    s = re.sub(r"(?<=\w)[-‐‑]\s*(?=\w)", "", s)          # "non-banking" = "non- banking" (split over two lines)
    s = re.sub(r"[^\w%]+", " ", s)
    return " " + re.sub(r"\s+", " ", s).strip().lower() + " "


def slab_numbers(text: str) -> tuple[set[int], list[float]]:
    """Rupee amounts and percentages in a slab table text: 'Rs. 6,000 + 11%' -> {6000}, [11.0]."""
    amounts = {int(x.replace(",", "")) for x in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", text)}
    rates = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]
    return amounts, rates


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    checks = Path(args.checks_dir)
    issues: list[tuple] = []

    scope = [r["prov_id"].strip() for r in csv.DictReader(open(checks / "scope_salaried.csv", encoding="utf-8-sig"))
             if r["prov_id"].startswith(PREFIX + "/")] if (checks / "scope_salaried.csv").exists() else []
    # in scope = the provision the Act points at is a scope provision or inside one (not merely a parent of one:
    # "in Division IIB" falling back to Part I is not about Division I)
    in_scope = lambda pid: bool(pid) and any(pid == s or pid.startswith(s + "/") for s in scope)

    vfile = checks / f"amendment_verdicts_{DOC}.csv"
    verdicts = {(r["amend_id"], r["issue"]): r for r in csv.DictReader(open(vfile, encoding="utf-8-sig"))
                if (r.get("checked_by") or "").strip()} if vfile.exists() else {}

    def issue(sev, code, msg, page=None, obj=None, target=None):
        if sev == "SCOPED":
            sev = "ERROR" if in_scope(target) else "WARN"
        v = verdicts.get((obj, code))
        if v:
            sev, msg = "WARN", f"{msg} [reviewed by {v['checked_by']} {v.get('checked_on') or ''}: {v['verdict']}]"
        issues.append((sev, code, msg, page, obj))

    pages = conn.execute("SELECT pdf_page, printed_page, raw_text FROM page WHERE doc_id = ? ORDER BY pdf_page", (DOC,)).fetchall()
    if not pages:
        sys.exit(f"{DOC} is not in the database: run 01_extract_pages.py for the Finance Act first")
    if not any(COMMENCEMENT.search(t) for _, _, t in pages[:3]):
        issue("ERROR", "commencement_not_found", "s.1(2) 'come into force on the first day of July, 2026' not found on pp.1-3")
    lines = F.section_lines(pages, START, END)
    if not lines or not any(END.search(l) for _, _, t in pages for l in t.splitlines()):
        issue("ERROR", "section_not_found", "s.5 (Income Tax Ordinance) or the start of s.6 not found")
    tops, ins, problems = F.parse_section(lines, DOC, "s5")
    nums = [int(t.marker) for t in tops if t.marker.isdigit()]
    if nums != list(range(1, len(nums) + 1)) or len(nums) != len(tops):
        issue("ERROR", "item_sequence_gap", f"top-level items are {[t.marker for t in tops]}")
    for p in problems:
        code = "numbering_irregular" if "numbering" in p else "no_instruction" if "no 'shall be" in p else \
               "quotes_unbalanced" if "quote" in p else "item_structure"
        issue("WARN", code, p, int(re.match(r"p(\d+)", p).group(1)) if re.match(r"p\d+", p) else None)

    known = {pid: (text, status) for pid, text, status in conn.execute(
        "SELECT prov_id, text, status FROM provision WHERE doc_id = ?", (TARGET_DOC,))}
    if not known:
        sys.exit(f"{TARGET_DOC} has no provisions: run 02_parse_sections.py --doc-id {TARGET_DOC} first")

    def subtree_text(pid: str) -> str:
        return " ".join(t for p, (t, _) in known.items() if p == pid or p.startswith(pid + "/"))

    rows = []
    for i in ins:
        cands = F.target_candidates(i.target_raw, PREFIX)
        target = next((c for c in cands if c in known), None)
        intended = cands[0] if cands else None
        flags = []
        if not i.quotes_balanced:
            flags.append("quotes do not pair up in this item (old/new words may be cut wrong)")
            issue("SCOPED", "quotes_unbalanced", f"{i.amend_id}: quotes do not pair up", i.page, i.amend_id, intended)
        if not target:
            flags.append(f"no provision found for {cands or 'its words'}")
            issue("SCOPED", "target_unresolved", f"{i.amend_id}: '{i.target_raw[:90]}' -> {cands}", i.page, i.amend_id,
                  cands[-1] if cands else None)
        elif target != cands[0]:
            flags.append(f"attached to {target}: {cands[0]} is not a row (a clause, a new or an omitted provision)")
        if target and i.old_words and comparable(i.old_words) not in comparable(subtree_text(target)):
            flags.append(f"old words '{i.old_words[:60]}' not found in {target}")
            issue("SCOPED", "old_words_not_found", f"{i.amend_id}: '{i.old_words[:60]}' not in {target}", i.page, i.amend_id, intended)
        hard = [f for f in flags if not f.startswith("attached to")]
        needed = (["quotes_unbalanced"] if not i.quotes_balanced else []) + \
                 (["old_words_not_found"] if any(f.startswith("old words") for f in hard) else []) + \
                 (["target_unresolved"] if not target else [])
        if hard and all((i.amend_id, c) in verdicts for c in needed):
            flags.append("reviewed: " + "; ".join(f"{verdicts[(i.amend_id, c)]['verdict']} "
                                                  f"({verdicts[(i.amend_id, c)]['checked_by']})" for c in needed))
            hard = []
        rows.append(dict(
            amend_id=i.amend_id, doc_id=DOC, pdf_page=i.page, printed_page=i.printed, target_act=TARGET_DOC,
            target_raw=i.target_raw, target_prov_id=target, action=i.action, old_words=i.old_words, new_text=i.new_text,
            effective_from=EFFECTIVE_FROM, effective_tax_year=EFFECTIVE_TAX_YEAR,
            resolution="resolved" if target else "unresolved",
            resolution_note="; ".join([i.mode] + [f for f in flags if f.startswith("attached to")]),
            needs_verification=1 if hard else 0, verification_note="; ".join(hard) or None,
            in_scope=in_scope(intended)))

    # the new salaried slab table against the signed TY2027 rows (an independent reading of the same table)
    slab_file = checks / "slab_salaried_ITO2001.csv"
    table = [r for r in rows if r["target_prov_id"] and (r["target_prov_id"] == "ITO/sch1/pI/divI"
                                                         or r["target_prov_id"].startswith("ITO/sch1/pI/divI/"))
             and r["action"] == "substituted" and r["new_text"] and "TABLE" in r["new_text"].upper()]
    slab_check = "not run"
    if slab_file.exists():
        signed = [r for r in csv.DictReader(open(slab_file, encoding="utf-8-sig")) if r["tax_year"] == str(EFFECTIVE_TAX_YEAR)]
        if len(table) != 1:
            issue("ERROR", "slab_table_mismatch", f"expected one Division I table substitution, found {len(table)}")
        elif signed:
            amounts, rates = slab_numbers(table[0]["new_text"])
            want_amounts = {int(r[k]) for r in signed for k in ("lower_excl", "upper_incl", "fixed_amount")
                            if r[k] and int(r[k]) >= 1000}
            want_rates = sorted(float(r["rate_percent"]) for r in signed)
            missing, extra = want_amounts - amounts, amounts - want_amounts
            if missing or extra or sorted(rates) != want_rates:
                issue("ERROR", "slab_table_mismatch", f"{table[0]['amend_id']}: amounts missing {sorted(missing)}, extra "
                      f"{sorted(extra)}; rates in the Act {sorted(rates)}, signed {want_rates}", table[0]["pdf_page"],
                      table[0]["amend_id"])
                slab_check = "MISMATCH"
            else:
                slab_check = (f"{table[0]['amend_id']} matches the {len(signed)} signed TY{EFFECTIVE_TAX_YEAR} rows: "
                              f"{len(want_amounts)} amounts, rates {want_rates}")

    with conn:
        conn.execute("DELETE FROM amendment WHERE doc_id = ? AND target_act = ?", (DOC, TARGET_DOC))
        cols = [c for c in rows[0] if c != "in_scope"] if rows else []
        conn.executemany(f"INSERT INTO amendment ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         [tuple(r[c] for c in cols) for r in rows])
    for sev, code, msg, page, obj in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg, DOC, page, obj)
    errors = [i for i in issues if i[0] == "ERROR"]
    from collections import Counter
    summary = {
        "status": "failed" if errors else "passed", "run_id": run_id, "doc_id": DOC, "target": TARGET_DOC,
        "pages": f"{lines[0][0]}-{lines[-1][0]}" if lines else None,
        "top_level_items": len(tops), "instructions": len(rows),
        "actions": dict(Counter(r["action"] for r in rows)),
        "resolved": sum(r["resolution"] == "resolved" for r in rows),
        "attached_to_parent": sum("attached to" in (r["resolution_note"] or "") for r in rows),
        "needs_verification": sum(r["needs_verification"] for r in rows),
        "effective": f"from {EFFECTIVE_FROM} (s.1(2)), tax year {EFFECTIVE_TAX_YEAR} onwards unless the Act says otherwise",
        "salaried_scope_instructions": [f"{r['amend_id']} -> {r['target_prov_id']} ({r['action']})"
                                        + (" NEEDS VERIFICATION: " + r["verification_note"] if r["needs_verification"] else "")
                                        for r in rows if r["in_scope"]],
        "slab_table_check": slab_check,
        "issues": {f"{s} {c}": sum(1 for i in issues if i[0] == s and i[1] == c) for s, c in sorted({(i[0], i[1]) for i in issues})},
        "blocking_errors": len(errors),
    }
    db.finish_run(conn, run_id, summary["status"], summary)
    rep = db.HERE / "reports"
    rep.mkdir(exist_ok=True)
    (rep / f"03_amendments_{DOC}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(rep / f"03_amendments_{DOC}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["amend_id", "pdf_page", "printed_page", "action", "target_prov_id", "in_scope", "needs_verification",
                    "verification_note", "old_words", "new_text_start", "target_raw"])
        for r in rows:
            w.writerow([r["amend_id"], r["pdf_page"], r["printed_page"], r["action"], r["target_prov_id"], int(r["in_scope"]),
                        r["needs_verification"], r["verification_note"], r["old_words"], (r["new_text"] or "")[:120], r["target_raw"]])
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("--- issues ---")
    for sev, code, msg, page, obj in issues:
        if sev != "INFO":
            print(f"{sev} [{code}] {msg}")
    print("=== TO HERE ===")
    print(f"Every instruction, one per row: {rep / f'03_amendments_{DOC}.csv'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
