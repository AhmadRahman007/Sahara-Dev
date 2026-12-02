"""Show one parsed provision and check which strings are in its text; read-only.

Usage (from DRAG/sqlite_build/):
  python show_provision.py --prov-id ITO/sch1/pI/divI/cl1
  python show_provision.py --prov-id ITO/sch1/pI/divI/cl1 --absent "7.5%" "765,000"
--absent: strings that must NOT be in the display text (e.g. numbers of a superseded footnote table);
each is reported as absent (OK) or FOUND (the footnote leaked into the law text). Exit code 1 if any is found.
"""

from __future__ import annotations

import argparse
import sys

import db


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prov-id", required=True)
    ap.add_argument("--absent", nargs="*", default=[])
    ap.add_argument("--chars", type=int, default=3000, help="how much of the text to print")
    a = ap.parse_args()
    conn = db.connect()
    row = conn.execute("SELECT prov_id, heading, status, start_page, end_page, text FROM provision WHERE prov_id = ?",
                       (a.prov_id,)).fetchone()
    if not row:
        print(f"{a.prov_id}: not in the provision table")
        return 1
    pid, heading, status, p0, p1, text = row
    print(f"{pid} | {heading or ''} | {status} | pdf p{p0}-{p1} | {len(text)} chars")
    print("-" * 70)
    print(text[:a.chars] + ("\n[... cut; use --chars to see more]" if len(text) > a.chars else ""))
    print("-" * 70)
    found = 0
    for s in a.absent:
        if s in text:
            found += 1
            i = text.index(s)
            print(f"FOUND   {s!r}: ...{text[max(0, i - 60):i + 60]}...")
        else:
            print(f"absent  {s!r}  OK")
    if a.absent:
        print(f"{found} of {len(a.absent)} superseded strings found" + (": footnote text leaked into the law text" if found else ""))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
