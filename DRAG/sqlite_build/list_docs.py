"""List the documents in the database: pages, how many have a text layer, characters, and the first words of page 1.

Usage (from DRAG/sqlite_build/):
  python list_docs.py                 # every document
  python list_docs.py --prefix SRO    # only doc_ids starting with SRO
"""

from __future__ import annotations

import argparse
import re

import db


def main() -> None:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--prefix", default="")
    args = ap.parse_args()
    conn = db.connect(args.db)
    rows = conn.execute(
        "SELECT d.doc_id, d.page_count, sum(p.method = 'text_layer'), sum(p.method = 'no_text_layer'), sum(p.char_count), "
        "(SELECT raw_text FROM page WHERE doc_id = d.doc_id ORDER BY pdf_page LIMIT 1) "
        "FROM source_doc d JOIN page p ON p.doc_id = d.doc_id WHERE d.doc_id LIKE ? GROUP BY d.doc_id ORDER BY d.doc_id",
        (args.prefix + "%",)).fetchall()
    print(f"{'doc_id':<16}{'pages':>6}{'text':>6}{'scan':>6}{'chars':>9}  first words")
    for doc, n, text, scan, chars, first in rows:
        words = re.sub(r"\s+", " ", first or "").strip()[:70]
        print(f"{doc:<16}{n:>6}{text or 0:>6}{scan or 0:>6}{chars or 0:>9}  {words}")


if __name__ == "__main__":
    main()
