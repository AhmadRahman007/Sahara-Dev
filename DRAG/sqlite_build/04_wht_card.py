"""Stage 4e: load FBR's Withholding Income Tax Rate Card into wht_rate. Deterministic; no LLM.

The card is not law (its own disclaimer: "the original statute shall always prevail"). Every row is stored with the
provision it cites; where the card and the database disagree, a build_issue says so and the law is never changed.

Reads   the card's spans (stage 1, doc WHT2027), provision, slab (stage 3c)
Writes  wht_rate, wht_endnote, build_run / build_issue, reports/04_wht_<doc>.json
Checks
  ERROR wht_parse_problem          the table could not be read (headers missing, text outside any row)
  ERROR wht_salary_slab_mismatch   the s.149 rows differ from the signed slab table of the same tax year
                                   (row count, bracket, fixed amount or rate)
  ERROR wht_salary_ref_missing     a s.149 row cites a First Schedule division that is not in the database
  WARN  wht_section_unknown        the row's section is neither a parsed section of the Ordinance nor inserted by a
                                   loaded Finance Act amendment
  WARN  wht_reference_unknown      the row's reference names no division/section in the database or in an amendment
  INFO  wht_inserted_by_amendment  section or division not in the Ordinance PDF (amended to 31 July 2025) but inserted
                                   by a Finance Act item: the row is linked to that amendment
  WARN  wht_card_mentions_surcharge  a rate cell mentions a surcharge: check it against s.4AB as amended
Rows confirmed against the law (the s.149 slabs) get needs_verification = 0; every other row keeps 1.
Usage (from DRAG/sqlite_build/):
  python 04_wht_card.py --doc-id WHT2027 --tax-year 2027
"""

from __future__ import annotations

import argparse
import json
import sys

import db
import wht_card as W

STAGE = "04_wht_card"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--doc-id", default="WHT2027")
    ap.add_argument("--tax-year", type=int, default=2027, help="the tax year the card is for (TY2027: FA 2026 card)")
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str, int | None, str | None]] = []   # severity, code, message, page, object

    spans = [dict(pdf_page=p, x0=x0, y0=y0, size=size, flags=flags, text=text) for p, x0, y0, size, flags, text in conn.execute(
        "SELECT pdf_page, x0, y0, size, flags, text FROM span WHERE doc_id = ? ORDER BY pdf_page, span_no", (args.doc_id,))]
    if not spans:
        sys.exit(f"no spans for {args.doc_id}: run 01_extract_pages.py first")
    rows, endnotes, problems = W.parse(spans)
    for p in problems:
        issues.append(("ERROR", "wht_parse_problem", p, None, None))
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    inserts = conn.execute("SELECT amend_id, target_prov_id, new_text FROM amendment WHERE action = 'inserted' "
                           "ORDER BY amend_id").fetchall()

    out = []
    for n, r in enumerate(rows, start=1):
        info_a, info_b = r.text("info_a"), r.text("info_b")
        if r.inherited and out:
            info_a, info_b = out[-1]["info_a"], out[-1]["info_b"]
        atl, non_atl, ref = r.text("atl"), r.text("non_atl"), r.text("reference")
        pct, fixed, over = W.rate(atl)
        lo, hi = W.bracket(info_a)
        pid, rid = W.section_prov_id(r.section), W.reference_prov_id(ref)
        notes = [r.inherited] if r.inherited else []
        if r.endnotes:
            notes.append("endnote " + ", ".join(map(str, r.endnotes)))
        amend = None
        if pid not in known:
            amend = W.inserted_by(inserts, pid)
            if amend:
                issues.append(("INFO", "wht_inserted_by_amendment", f"row {n} ({r.section}): {pid} inserted by {amend}",
                               r.pdf_page, str(n)))
                notes.append(f"{pid} inserted by {amend} (not in the Ordinance PDF)")
            else:
                issues.append(("WARN", "wht_section_unknown", f"row {n} ({r.section} {r.section_title}): {pid} not in the "
                               "Ordinance or any inserting amendment", r.pdf_page, str(n)))
            pid = None
        if rid is not None and rid not in known and W.inserted_by(inserts, rid):
            ins = W.inserted_by(inserts, rid)
            issues.append(("INFO", "wht_inserted_by_amendment", f"row {n} ({r.section}): {rid} inserted by {ins}", r.pdf_page, str(n)))
            notes.append(f"{rid} inserted by {ins}")
            amend = amend or ins
            rid = None
        elif rid is None or rid not in known:
            sev, code = ("ERROR", "wht_salary_ref_missing") if r.section == "149" else ("WARN", "wht_reference_unknown")
            issues.append((sev, code, f"row {n} ({r.section}): reference {ref!r} -> {rid} not in the database", r.pdf_page, str(n)))
            rid = None
        if "surcharge" in (atl + " " + non_atl).lower():
            amends = [a for (a,) in conn.execute("SELECT amend_id FROM amendment WHERE target_prov_id = 'ITO/s4AB' "
                                                 "OR target_prov_id LIKE 'ITO/s4AB/%' ORDER BY amend_id")]
            issues.append(("WARN", "wht_card_mentions_surcharge",
                           f"row {n} ({r.section} {r.section_title}): card says {atl!r}; check against s.4AB as amended "
                           f"({', '.join(amends) or 'no amendment attached'})", r.pdf_page, str(n)))
            notes.append("mentions a surcharge: see s.4AB and its amendments")
        out.append(dict(row_no=n, pdf_page=r.pdf_page, section=r.section, section_title=r.section_title, prov_id=pid,
                        info_a=info_a, info_b=info_b, atl_text=atl, non_atl_text=non_atl, reference=ref, ref_prov_id=rid, amend_id=amend,
                        atl_rate_percent=pct, atl_fixed_amount=fixed, atl_over_amount=over, lower_excl=lo, upper_incl=hi,
                        needs_verification=1, verification_note="; ".join(notes) or None))

    # s.149: the card's salary rows must be the signed slab table of the same tax year, row for row
    salary = [o for o in out if o["section"] == "149"]
    slabs = conn.execute("SELECT row_no, lower_excl, upper_incl, fixed_amount, rate_percent FROM slab WHERE tax_year = ? "
                         "AND schedule_path = 'ITO/sch1/pI/divI/cl2' ORDER BY row_no", (args.tax_year,)).fetchall()
    if not slabs:
        issues.append(("ERROR", "wht_salary_slab_mismatch", f"no signed slab table for TY{args.tax_year} (run 03_load_slabs.py)", None, None))
    elif len(salary) != len(slabs):
        issues.append(("ERROR", "wht_salary_slab_mismatch", f"card has {len(salary)} s.149 rows, the TY{args.tax_year} slab table "
                       f"has {len(slabs)}", None, None))
    else:
        for o, (no, lo, hi, fixed, pct) in zip(salary, slabs):
            card = (o["lower_excl"], o["upper_incl"], o["atl_fixed_amount"], o["atl_rate_percent"])
            # the first slab's "over" amount is 0 on the card ("Rs. 0%"); compare bracket, fixed amount and rate
            if card != (lo, hi, fixed, pct):
                issues.append(("ERROR", "wht_salary_slab_mismatch", f"card row {o['row_no']} (p{o['pdf_page']}) {card} != slab "
                               f"row {no} {(lo, hi, fixed, pct)}", o["pdf_page"], str(o["row_no"])))
            else:
                o["needs_verification"] = 0
                o["verification_note"] = f"equal to the signed TY{args.tax_year} slab row {no} (stage 3c)"

    errors = [i for i in issues if i[0] == "ERROR"]
    with conn:
        conn.execute("DELETE FROM wht_rate WHERE doc_id = ?", (args.doc_id,))
        conn.execute("DELETE FROM wht_endnote WHERE doc_id = ?", (args.doc_id,))
        if not errors:
            cols = list(out[0].keys())
            conn.executemany(f"INSERT INTO wht_rate (doc_id, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))})",
                             [(args.doc_id, *[o[c] for c in cols]) for o in out])
            conn.executemany("INSERT INTO wht_endnote VALUES (?, ?, ?, ?)", [(args.doc_id, no, pg, t) for no, pg, t in endnotes])
    for sev, code, msg, page, obj in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg, doc_id=args.doc_id, pdf_page=page, object_id=obj)
    by_code: dict[str, int] = {}
    for sev, code, *_ in issues:
        by_code[f"{sev} {code}"] = by_code.get(f"{sev} {code}", 0) + 1
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "doc_id": args.doc_id, "rows": len(out),
               "loaded": 0 if errors else len(out), "sections": len({o['section'] for o in out}), "endnotes": len(endnotes),
               "salary_rows_confirmed": sum(1 for o in salary if o["needs_verification"] == 0),
               "issue_counts": by_code,
               "issues": [f"{s} [{c}] {m}" for s, c, m, *_ in issues if s == "ERROR" or c == "wht_card_mentions_surcharge"],
               "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / f"04_wht_{args.doc_id}.json").write_text(
        json.dumps({**summary, "all_issues": [f"{s} [{c}] {m}" for s, c, m, *_ in issues]}, indent=2), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
