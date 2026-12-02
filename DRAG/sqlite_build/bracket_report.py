"""Where are the unmatched square brackets? READ-ONLY: changes nothing in the database.

For each provision it prints every '[' that is never closed and every ']' that closes nothing, with the PDF page,
the printed page, the line it is on, and the footnote whose marker sits on that bracket (the footnote usually says
what was inserted or substituted there). Use it to check each one against the printed page.

Usage (from DRAG/sqlite_build/):
  python bracket_report.py                       # the scope sections with brackets_unbalanced (salaried and business)
  python bracket_report.py ITO/s114 ITO/s116     # any provisions
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

import db
import parse_lib as P

SCOPE_WARNS = ["ITO/s4AB", "ITO/s13", "ITO/s60A", "ITO/s61", "ITO/s101", "ITO/s114", "ITO/s116", "ITO/s169",
               # business scope (run 94): its own sections and the sections sharing their pages
               "ITO/s18", "ITO/s21", "ITO/s56A", "ITO/s113", "ITO/s147", "ITO/s181", "ITO/s236K"]


def unmatched(lines: list[tuple[int, str]]):
    """lines: (pdf_page, marked text). Yields (kind, pdf_page, line_text, column, marker or None)."""
    stack = []
    out = []
    for page, marked in lines:
        text = P.clean(marked)
        # the footnote marker directly in front of each '[' in the marked text, by bracket order on the line
        markers = [m.group(1) for m in re.finditer(r"(?:\{\{fn:(\d+)\}\})?\s*\[", marked)]
        k = 0
        for col, ch in enumerate(text):
            if ch == "[":
                stack.append((page, text, col, markers[k] if k < len(markers) else None))
                k += 1
            elif ch == "]":
                if stack:
                    stack.pop()
                else:
                    out.append(("']' that closes nothing", page, text, col, None))
    out += [("'[' that is never closed", p, t, c, m) for p, t, c, m in stack]
    return sorted(out, key=lambda o: (o[1], o[3]))


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prov_ids", nargs="*", default=SCOPE_WARNS)
    ap.add_argument("--doc-id", default="ITO2001")
    ap.add_argument("--db", type=Path, default=db.DEFAULT_DB)
    args = ap.parse_args()
    conn = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    printed = dict(conn.execute("SELECT pdf_page, printed_page FROM page WHERE doc_id = ?", (args.doc_id,)))
    report = []
    for pid in args.prov_ids:
        rows = conn.execute("SELECT pdf_page, text FROM line WHERE doc_id = ? AND zone = 'body' AND owner = ? ORDER BY pdf_page, idx",
                            (args.doc_id, pid)).fetchall()
        if not rows:
            report.append(f"\n== {pid}: not found")
            continue
        text = "".join(P.clean(t) for _, t in rows)
        found = unmatched(rows)
        report.append(f"\n== {pid}: {text.count('[')} '[' vs {text.count(']')} ']' -> {len(found)} unmatched")
        for kind, page, line, col, marker in found:
            report.append(f"  {kind}: pdf p{page} (printed {printed.get(page)})")
            report.append(f"    line: {line.strip()[:150]}")
            report.append(f"          {' ' * (col - (len(line) - len(line.lstrip())))}^")
            if marker:
                fn = conn.execute("SELECT text FROM footnote WHERE doc_id = ? AND pdf_page = ? AND marker = ?",
                                  (args.doc_id, page, marker)).fetchone()
                report.append(f"    footnote {marker} on that page: {(fn[0] if fn else '(not found)')[:160]}")
    out = "\n".join(report)
    print(out)
    path = args.db.resolve().parent / "reports" / "bracket_report.txt"
    path.parent.mkdir(exist_ok=True)
    path.write_text(out + "\n", encoding="utf-8")
    print(f"\nSaved: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
