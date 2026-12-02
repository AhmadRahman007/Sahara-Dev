"""Compare the issues of two build runs, page by page. Every run's issues stay in build_issue, so this works on
any past run without re-running it.

Usage (from DRAG/sqlite_build/):
  python diff_runs.py 2 3                                  # every code whose issues changed
  python diff_runs.py 2 3 --code marker_without_footnote   # one code, with the issue on each page
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import db


def issues_of(conn, run_id: int, code: str | None):
    q = "SELECT code, severity, pdf_page, COALESCE(object_id, ''), message FROM build_issue WHERE run_id = ?"
    args = [run_id]
    if code:
        q += " AND code = ?"
        args.append(code)
    out = defaultdict(dict)
    for c, sev, page, obj, msg in conn.execute(q, args):
        out[c][(page, obj)] = (sev, msg)
    return out


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_a", type=int)
    ap.add_argument("run_b", type=int)
    ap.add_argument("--code")
    ap.add_argument("--db", type=Path, default=db.DEFAULT_DB)
    args = ap.parse_args()
    conn = sqlite3.connect(str(args.db))
    for r in (args.run_a, args.run_b):
        if not conn.execute("SELECT 1 FROM build_run WHERE run_id = ?", (r,)).fetchone():
            sys.exit(f"run {r} is not in {args.db}")
    a, b = issues_of(conn, args.run_a, args.code), issues_of(conn, args.run_b, args.code)
    for code in sorted(set(a) | set(b)):
        ka, kb = set(a.get(code, {})), set(b.get(code, {}))
        if ka == kb:
            continue
        print(f"\n{code}: run {args.run_a} had {len(ka)}, run {args.run_b} has {len(kb)}")
        for page, obj in sorted(kb - ka, key=lambda k: (k[0] or 0, k[1])):
            print(f"  + p{page} {obj}: {b[code][(page, obj)][1][:110]}")
        for page, obj in sorted(ka - kb, key=lambda k: (k[0] or 0, k[1])):
            print(f"  - p{page} {obj}: {a[code][(page, obj)][1][:110]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
