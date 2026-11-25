"""Stage 3c: load the signed salaried slab tables into the slab table. Deterministic; no LLM.

Reads   checks/slab_salaried_ITO2001.csv (hand-entered, verified_by filled: sign-off 2), the parsed Ordinance
        (ITO/sch1/pI/divI/cl2, TY2026) and the FA 2026 amendment (44)(a)(i) (TY2027)
Writes  slab (one row per bracket and tax year), build_run / build_issue, reports/03_slabs.json

Checks (all ERROR: the calculator must never read a number that is not confirmed by the law's own text)
  - slab_not_verified      a row has no verified_by
  - slab_chain_broken      a row does not start where the previous one ends, or the fixed amount is not the tax
                           of the previous bracket (fixed[n] = fixed[n-1] + rate[n-1] * (upper[n-1] - lower[n-1]))
  - slab_not_in_source     an amount or rate of the year is not in the source text: TY2026 the parsed Division I
                           clause (2) of the Ordinance; TY2027 the new Table of FA 2026 s.5 (44)(a)(i)
  - slab_source_missing    the source provision or amendment is not in the database
Usage (from DRAG/sqlite_build/):
  python 03_load_slabs.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import db

STAGE = "03_load_slabs"
PATH = "ITO/sch1/pI/divI/cl2"
SOURCES = {2026: ("provision", PATH, "ITO2001"), 2027: ("amendment", "FA2026/s5/44/a/i", "FA2026")}


def numbers_in(text: str) -> tuple[set[int], set[float]]:
    amounts = {int(x.replace(",", "")) for x in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", text)}
    rates = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)}
    return amounts, rates


def chain_problems(rows: list[dict]) -> list[str]:
    out = []
    for prev, cur in zip(rows, rows[1:]):
        if cur["lower_excl"] != prev["upper_incl"]:
            out.append(f"row {cur['row_no']} starts at {cur['lower_excl']}, row {prev['row_no']} ends at {prev['upper_incl']}")
        want = prev["fixed_amount"] + round(prev["rate_percent"] / 100 * (prev["upper_incl"] - prev["lower_excl"]))
        if cur["fixed_amount"] != want:
            out.append(f"row {cur['row_no']} fixed amount {cur['fixed_amount']}, the tax of row {prev['row_no']} is {want}")
    if rows and rows[-1]["upper_incl"] is not None:
        out.append(f"the last row ({rows[-1]['row_no']}) has an upper limit")
    return out


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str]] = []
    raw = list(csv.DictReader(open(Path(args.checks_dir) / "slab_salaried_ITO2001.csv", encoding="utf-8-sig")))
    years: dict[int, list[dict]] = {}
    for r in raw:
        row = dict(tax_year=int(r["tax_year"]), row_no=int(r["row_no"]), lower_excl=int(r["lower_excl"]),
                   upper_incl=int(r["upper_incl"]) if r["upper_incl"] else None, fixed_amount=int(r["fixed_amount"]),
                   rate_percent=float(r["rate_percent"]), source=r["source"], verified_by=(r.get("verified_by") or "").strip(),
                   checked_against=r.get("checked_against", ""))
        if not row["verified_by"]:
            issues.append(("ERROR", "slab_not_verified", f"TY{row['tax_year']} row {row['row_no']} has no verified_by"))
        years.setdefault(row["tax_year"], []).append(row)

    report = {}
    for ty, rows in sorted(years.items()):
        rows.sort(key=lambda r: r["row_no"])
        for p in chain_problems(rows):
            issues.append(("ERROR", "slab_chain_broken", f"TY{ty}: {p}"))
        kind, ref, doc = SOURCES.get(ty, (None, None, None))
        src = None
        if kind == "provision":
            src = conn.execute("SELECT text, start_page FROM provision WHERE prov_id = ?", (ref,)).fetchone()
        elif kind == "amendment":
            src = conn.execute("SELECT new_text, pdf_page FROM amendment WHERE amend_id = ?", (ref,)).fetchone()
        if not src or not src[0]:
            issues.append(("ERROR", "slab_source_missing", f"TY{ty}: {kind} {ref} not in the database"))
            report[ty] = {"rows": len(rows), "source": f"{kind} {ref}: MISSING"}
            continue
        amounts, rates = numbers_in(src[0])
        want_a = {r[k] for r in rows for k in ("lower_excl", "upper_incl", "fixed_amount") if r[k] and r[k] >= 1000}
        want_r = {r["rate_percent"] for r in rows}
        miss_a, miss_r = sorted(want_a - amounts), sorted(want_r - rates)
        if miss_a or miss_r:
            issues.append(("ERROR", "slab_not_in_source", f"TY{ty}: not in {ref}: amounts {miss_a}, rates {miss_r}"))
        report[ty] = {"rows": len(rows), "source": f"{kind} {ref} (pdf p{src[1]})",
                      "amounts_confirmed": len(want_a - set(miss_a)), "rates_confirmed": sorted(want_r - set(miss_r))}
        for r in rows:
            r.update(doc_id=doc, pdf_page=src[1], amend_id=ref if kind == "amendment" else None)

    errors = [i for i in issues if i[0] == "ERROR"]
    if not errors:
        with conn:
            conn.execute("DELETE FROM slab WHERE schedule_path = ?", (PATH,))
            conn.executemany(
                "INSERT INTO slab (tax_year, schedule_path, row_no, lower_excl, upper_incl, fixed_amount, rate_percent, amend_id, "
                "doc_id, pdf_page, entered_by, verified_by, verified_against_book) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(r["tax_year"], PATH, r["row_no"], r["lower_excl"], r["upper_incl"], r["fixed_amount"], r["rate_percent"],
                  r["amend_id"], r["doc_id"], r["pdf_page"], "hand-entered (checks/slab_salaried_ITO2001.csv)", r["verified_by"],
                  r["checked_against"]) for rows in years.values() for r in rows])
    for sev, code, msg in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id,
               "loaded": 0 if errors else sum(len(v) for v in years.values()), "tax_years": report,
               "issues": [f"{s} [{c}] {m}" for s, c, m in issues], "blocking_errors": len(errors)}
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "03_slabs.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
