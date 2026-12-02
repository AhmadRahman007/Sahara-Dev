"""Find text in the stored pages of one document (stage 1 output); read-only.

Usage (from DRAG/sqlite_build/):
  python find_text.py --doc-id FA2026 --pattern "Income Tax Ordinance, 2001"
  python find_text.py --doc-id FA2026 --pattern "^\\s*\\d+\\.\\s+Amendments? of" --context 1
Prints pdf page, printed page and each matching line (with --context lines around it); also writes
reports/find_<doc>.txt so the result can be attached as a UTF-8 file.
"""

from __future__ import annotations

import argparse
import re
import sys

import db


def search(conn, doc_id: str, pattern: str, context: int = 0, flags: int = re.I) -> list[str]:
    rx = re.compile(pattern, flags | re.M)
    out = []
    for pdf_page, printed, raw in conn.execute(
            "SELECT pdf_page, printed_page, raw_text FROM page WHERE doc_id = ? ORDER BY pdf_page", (doc_id,)):
        lines = raw.splitlines()
        for i, line in enumerate(lines):
            if rx.search(line):
                lo, hi = max(0, i - context), min(len(lines), i + context + 1)
                block = " | ".join(l.strip() for l in lines[lo:hi] if l.strip())
                out.append(f"p{pdf_page} (printed {printed}): {block}")
    return out


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--pattern", help="regular expression, case-insensitive")
    ap.add_argument("--pages", help="instead of searching, write the full text of these pdf pages, e.g. 29-60")
    ap.add_argument("--context", type=int, default=0)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    args = ap.parse_args()
    conn = db.connect(args.db)
    if args.pages:
        lo, _, hi = args.pages.partition("-")
        rows = conn.execute("SELECT pdf_page, printed_page, raw_text FROM page WHERE doc_id = ? AND pdf_page BETWEEN ? AND ? "
                            "ORDER BY pdf_page", (args.doc_id, int(lo), int(hi or lo))).fetchall()
        out = db.HERE / "reports" / f"text_{args.doc_id}_{args.pages}.txt"
        out.parent.mkdir(exist_ok=True)
        out.write_text("".join(f"\n===== pdf page {p} (printed {pp}) =====\n{t}" for p, pp, t in rows), encoding="utf-8")
        print(f"{len(rows)} pages written to {out}")
        return 0
    if not args.pattern:
        sys.exit("give --pattern or --pages")
    hits = search(conn, args.doc_id, args.pattern, args.context)
    out = db.HERE / "reports" / f"find_{args.doc_id}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(hits) + "\n", encoding="utf-8")
    print("\n".join(hits))
    print(f"\n{len(hits)} matches; written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
