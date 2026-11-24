"""DIAGNOSTIC ONLY. The separator rule was tested on run 13 and rejected (it changed 50 pages in both directions);
the footnote zone does not use it. Kept to re-check the hypothesis later. READ-ONLY: changes nothing in the database.

Test the footnote-separator hypothesis on every page.

Hypothesis (from the dumps of pp. 391 and 641): a blank line in 12pt type sits directly above every real footnote
block. Rule tested: the footnote block of a page is every content line below the LAST blank line whose type is at
least 1.5pt larger than body text, lying below the page's first content line and above its printed page number
(the blank 12pt line under the running header, and the one after the page number, are not separators).

The rule's block is compared with the zone assigned by the last stage-2 run (table `line`), on lines that carry
text. Reported: pages with a block and a separator, with a block and no separator, with a separator and no
block, and every page whose footnote zone would change, salaried-scope pages first.

Usage (from DRAG/sqlite_build/):  python separator_report.py --doc-id ITO2001
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path

import db
import parse_lib as P


def separator_block(lines: list[P.Line], body_size: float, min_extra: float = 1.5):
    """(separator line or None, set of ids of the lines the rule puts in the footnote block)."""
    content = [l for l in lines if l.text.strip() and l.zone in ("body", "footnote")]
    if not content:
        return None, set()
    top = min(l.y0 for l in content)
    pn = [l.y0 for l in lines if l.zone == "page_number"]
    bottom = min(pn) if pn else float("inf")
    seps = [l for l in lines if not l.text.strip() and l.size is not None and l.size >= body_size + min_extra
            and top < l.y0 < bottom and any(c.y0 > l.y0 and c.y0 < bottom for c in content)]
    if not seps:
        return None, set()
    sep = max(seps, key=lambda l: l.y0)
    return sep, {id(c) for c in content if c.y0 > sep.y0 and c.y0 < bottom}


def analyse(lines_by_page: dict[int, list[P.Line]], body_size: float, scope_pages: set[int]) -> dict:
    has_text = lambda l: P.plain(l.text) != ""
    out = {"block_and_separator": [], "block_no_separator": [], "separator_no_block": [], "would_change": []}
    for page in sorted(lines_by_page):
        lines = lines_by_page[page]
        sep, rule = separator_block(lines, body_size)
        now = {id(l) for l in lines if l.zone == "footnote" and l.text.strip()}
        if now and sep:
            out["block_and_separator"].append(page)
        elif now:
            out["block_no_separator"].append(page)
        elif sep:
            out["separator_no_block"].append(page)
        text_now = {i for i in now if has_text(next(l for l in lines if id(l) == i))}
        text_rule = {i for i in rule if has_text(next(l for l in lines if id(l) == i))}
        if text_now != text_rule:
            by_id = {id(l): l for l in lines}
            into = sorted((by_id[i] for i in text_rule - text_now), key=lambda l: l.y0)
            outof = sorted((by_id[i] for i in text_now - text_rule), key=lambda l: l.y0)
            out["would_change"].append({
                "page": page, "salaried_scope": page in scope_pages,
                "separator_y": round(sep.y0, 1) if sep else None,
                "footnote_lines_now": len(text_now), "footnote_lines_under_rule": len(text_rule),
                "body_to_footnote": len(into), "footnote_to_body": len(outof),
                "first_body_to_footnote": P.plain(into[0].text)[:70] if into else None,
                "first_footnote_to_body": P.plain(outof[0].text)[:70] if outof else None,
            })
    return out


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--db", type=Path, default=db.DEFAULT_DB)
    ap.add_argument("--checks-dir", type=Path, default=db.HERE / "checks")
    args = ap.parse_args()
    conn = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)       # read-only (path may contain spaces)
    rows = conn.execute("SELECT pdf_page, idx, zone, owner, text, y0, x0, size, bold FROM line WHERE doc_id = ? ORDER BY pdf_page, idx",
                        (args.doc_id,)).fetchall()
    if not rows:
        sys.exit(f"no lines for {args.doc_id}: run 02_parse_sections.py first")
    lines_by_page: dict[int, list[P.Line]] = {}
    for page, idx, zone, owner, text, y0, x0, size, bold in rows:
        lines_by_page.setdefault(page, []).append(P.Line(page=page, idx=idx, text=text, y0=y0 or 0, x0=x0 or 0, size=size,
                                                         bold=bool(bold), zone=zone, owner=owner))
    body_size = P.body_font_size([l for ls in lines_by_page.values() for l in ls if l.zone == "body"])
    scope_ids = set()
    scope_file = args.checks_dir / "scope_salaried.csv"
    if scope_file.exists():
        scope_ids = {r["prov_id"].strip() for r in csv.DictReader(open(scope_file, encoding="utf-8-sig")) if r.get("prov_id")}
    scope_pages = {l.page for ls in lines_by_page.values() for l in ls
                   if l.owner and any(l.owner == s or l.owner.startswith(s + "/") for s in scope_ids)}

    res = analyse(lines_by_page, body_size, scope_pages)
    changes = res["would_change"]
    summary = {
        "doc_id": args.doc_id, "pages": len(lines_by_page), "body_font_size": body_size,
        "separator_rule": f"blank line of at least {body_size + 1.5}pt between the first content line and the page number",
        "pages_with_block_and_separator": len(res["block_and_separator"]),
        "pages_with_block_and_no_separator": len(res["block_no_separator"]),
        "pages_with_separator_and_no_block": len(res["separator_no_block"]),
        "pages_whose_footnote_zone_would_change": len(changes),
        "salaried_scope_pages_that_would_change": [c["page"] for c in changes if c["salaried_scope"]],
    }
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\npages with a footnote block and NO separator: {res['block_no_separator']}")
    print(f"pages with a separator and NO footnote block: {res['separator_no_block']}")
    print("\n--- pages whose footnote zone would change (salaried scope first) ---")
    for c in sorted(changes, key=lambda c: (not c["salaried_scope"], c["page"])):
        print(f"{'SCOPE ' if c['salaried_scope'] else ''}p{c['page']}: separator y={c['separator_y']}; footnote lines "
              f"{c['footnote_lines_now']} -> {c['footnote_lines_under_rule']} (+{c['body_to_footnote']} from body, "
              f"-{c['footnote_to_body']} to body); first moved in: {c['first_body_to_footnote']!r}; "
              f"first moved out: {c['first_footnote_to_body']!r}")
    print("=== TO HERE ===")
    out = args.db.resolve().parent / "reports" / f"separator_report_{args.doc_id}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({**summary, **res}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Full report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
