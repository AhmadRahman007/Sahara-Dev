"""Write every stored span of a document (page, position, font, text) to reports/spans_<doc>.csv.

Used to build test fixtures for table parsers (the WHT card is a table: its columns are read from x positions).
Usage (from DRAG/sqlite_build/):
  python dump_spans.py --doc-id WHT2027
"""

from __future__ import annotations

import argparse
import csv

import db


def main() -> None:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    args = ap.parse_args()
    conn = db.connect(args.db)
    rows = conn.execute("SELECT pdf_page, span_no, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), round(size, 1), "
                        "flags, font, text FROM span WHERE doc_id = ? ORDER BY pdf_page, span_no", (args.doc_id,)).fetchall()
    out = db.HERE / "reports" / f"spans_{args.doc_id}.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pdf_page", "span_no", "x0", "y0", "x1", "y1", "size", "flags", "font", "text"])
        w.writerows(rows)
    print(f"{len(rows)} spans -> {out}")


if __name__ == "__main__":
    main()
