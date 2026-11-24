"""Build checks/inventory_<doc>.csv for sign-off 3 from the inventory draft of the last stage-2 run.

Not every row is checked by hand. Rows are split in two:
  hand  checked against the reference book by a person: every salaried-scope provision, the known tricky
        provisions (re-inserted sections, the s.230E gap, Divisions IIIB/IV), and a fixed random sample of
        other sections spread over the chapters (seed recorded, so the sample can be reproduced);
  auto  not checked against the book; covered by the automated cross-checks of the stage-2 runs:
        an independent text extraction (pdftotext) giving the same section list apart from 6 explained
        differences, the running page header agreeing with the chapter on all 745 section-pages, every
        section-number gap explained by an omission footnote (except the known s.230E WARN), and the
        golden headings.
Hand rows come first with checked_by empty: fill in your name on each row you confirm against the book, and
write any difference in note. Until every hand row has a name, stage 2 fails with inventory_extra (as it should).

Usage (from DRAG/sqlite_build/):
  python make_inventory.py                 # reads reports/inventory_draft_ITO2001.csv
  python make_inventory.py --force         # overwrite an existing checks/inventory_ITO2001.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import defaultdict

import db

SEED = 2026
SAMPLE_SIZE = 20
TRICKY_ITO = {
    "ITO/s64B": "in force, but missed by the old text extraction",
    "ITO/s229": "omitted by FA 2005, re-inserted later",
    "ITO/s236Y": "omitted by FA 2021, re-inserted by FA 2022",
    "ITO/s230D": "just before the s.230E gap (no omission note)",
    "ITO/s230F": "just after the s.230E gap (no omission note)",
    "ITO/sch1/pI/divIIIB": "Division IV text sat under IIIB until DIVISION in capitals was recognised",
    "ITO/sch1/pI/divIV": "heading printed in capitals ([DIVISION IV)",
    "ITO/chIII": "chapter of the salary sections",
    "ITO/chIII/pII": "part 'Head of income: Salary'",
    "ITO/chX/pV": "part holding s.149 (salary withholding)",
    "ITO/sch1": "First Schedule",
    "ITO/sch1/pI": "First Schedule Part I (rates of tax)",
}
TRICKY_RULES = {
    "ITR/s6": "plain untitled line, accepted only because it fills the gap 5 -> 10 (Part I, Salary)",
    "ITR/s7": "plain untitled line, accepted only because it fills the gap 5 -> 10 (Part I, Salary)",
    "ITR/s13J": "its marker printed apart on its own line; earlier runs filed the whole rule as a footnote",
    "ITR/s19D": "printed '[19D]. Title' (bracket before the full stop)",
    "ITR/s19G": "printed '[19G]. Title'; followed by a bank-guarantee form",
    "ITR/s22": "rule with no title",
    "ITR/s27B": "rule with no title (Chapter VIA, 27B-27Q all untitled)",
    "ITR/s30": "rule with no title",
    "ITR/s45": "last rule before the omitted Part III: are rules 46-66 really that Part?",
    "ITR/s67": "first rule after the omitted Part III (46 omitted by its own note)",
    "ITR/s78K": "printed '1 [78K. ...' (marker glued to the number)",
    "ITR/s220B": "inside the long rule 220A area (pp.346-358)",
    "ITR/s231": "listed in the contents; found only after the marker fix",
    "ITR/chXI": "three-line running header 'title / CHAPTER - XI / title'",
    "ITR/chXIIIA": "heading printed in mixed case 'Chapter XIIIA' (SRO 1117(I)/2023)",
    "ITR/sch1/pIII": "heading printed in mixed case 'Part-III of the First Schedule'",
    "ITR/sch2": "Second Schedule: Parts III, V, VI, VIII named nowhere in the text; VII and IX are image pages",
}
TRICKY_BY_DOC = {"ITO2001": TRICKY_ITO, "RULES2002": TRICKY_RULES}
PREFIX_BY_DOC = {"ITO2001": "ITO", "RULES2002": "ITR"}
TRICKY = TRICKY_ITO   # kept for the tests and for older calls

AUTO_NOTE = ("auto: not checked against the book; covered by the stage-2 cross-checks (independent pdftotext "
             "section list, running headers 745/745, gaps explained by omission footnotes, golden headings)")


def build(draft_rows: list[dict], scope_ids: set[str], tricky: dict[str, str] | None = None) -> list[dict]:
    tricky = TRICKY if tricky is None else tricky
    hand, why = [], {}
    by_id = {r["prov_id"]: r for r in draft_rows}
    for r in draft_rows:
        pid = r["prov_id"]
        if any(pid == s or pid.startswith(s + "/") for s in scope_ids):
            why[pid] = "salaried scope"
        elif pid in tricky:
            why[pid] = tricky[pid]
    # random sample of the other sections, spread over the chapters (round-robin by chapter, fixed seed)
    rng = random.Random(SEED)
    by_chapter = defaultdict(list)
    chapter = None
    for r in draft_rows:
        if r["kind"] == "chapter":
            chapter = r["prov_id"]
        elif r["kind"] == "section" and r["prov_id"] not in why:
            by_chapter[chapter].append(r["prov_id"])
    pools = [rng.sample(v, len(v)) for _, v in sorted(by_chapter.items(), key=lambda kv: str(kv[0]))]
    picked = []
    while len(picked) < SAMPLE_SIZE and any(pools):
        for pool in pools:
            if pool and len(picked) < SAMPLE_SIZE:
                picked.append(pool.pop())
    for pid in picked:
        why[pid] = f"random sample (seed {SEED})"
    out = []
    for r in draft_rows:
        row = {k: r.get(k, "") for k in ("prov_id", "kind", "heading", "pdf_page", "printed_page")}
        if r["prov_id"] in why:
            row.update(check="hand", why=why[r["prov_id"]], checked_by="", note="")
            hand.append(row)
        else:
            row.update(check="auto", why="", checked_by="auto", note=AUTO_NOTE)
            out.append(row)
    missing = [pid for pid in tricky if pid not in by_id]
    if missing:
        print(f"note: not in the draft, so not listed: {missing}")
    return hand + out


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", default="ITO2001")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    draft = db.HERE / "reports" / f"inventory_draft_{args.doc_id}.csv"
    target = db.HERE / "checks" / f"inventory_{args.doc_id}.csv"
    if not draft.exists():
        sys.exit(f"{draft} not found: run 02_parse_sections.py --doc-id {args.doc_id} first")
    if target.exists() and not args.force:
        sys.exit(f"{target} already exists (it may hold your checks). Use --force to overwrite it.")
    rows = list(csv.DictReader(open(draft, encoding="utf-8-sig")))
    scope_file = db.HERE / "checks" / "scope_salaried.csv"
    prefix = PREFIX_BY_DOC.get(args.doc_id, "ITO")
    scope = {r["prov_id"].strip() for r in csv.DictReader(open(scope_file, encoding="utf-8-sig"))
             if r["prov_id"].strip().startswith(prefix + "/")} if scope_file.exists() else set()
    out = build(rows, scope, TRICKY_BY_DOC.get(args.doc_id, {}))
    with open(target, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["prov_id", "kind", "heading", "pdf_page", "printed_page", "check", "why", "checked_by", "note"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    hand = [r for r in out if r["check"] == "hand"]
    print(f"wrote {target}: {len(hand)} rows to check by hand (listed first), {len(out) - len(hand)} rows marked auto")
    for r in hand:
        print(f"  {r['prov_id']:<24} printed p.{r['printed_page']:<5} {r['heading'][:55]:<55}  ({r['why']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
