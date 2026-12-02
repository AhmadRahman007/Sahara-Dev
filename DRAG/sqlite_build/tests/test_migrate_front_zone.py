"""An existing sahara.db (line table without zone 'front') is migrated in place, keeping every line."""

import sqlite3
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402


def test_line_table_gets_front_zone_and_keeps_rows(tmp_path):
    path = tmp_path / "old.db"
    old = (BUILD / "schema.sql").read_text(encoding="utf-8").replace(", 'front')", ")")
    c = sqlite3.connect(path)
    c.executescript(old)
    c.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, extractor_version, "
              "extracted_at) VALUES ('ITO2001', 't', 'f.pdf', 'x', 1, 1, 'e', 'v', 'now')")
    c.execute("INSERT INTO page VALUES ('ITO2001', 1, '1', 'detected', 'text_layer', 'raw', 'h', 3, 612, 792)")
    c.execute("INSERT INTO line VALUES ('ITO2001', 1, 0, 0, 'body', NULL, 'text', 0, 0, 10, 0)")
    c.commit()
    c.close()
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM line").fetchone()[0] == 1
    assert "'front'" in conn.execute("SELECT sql FROM sqlite_master WHERE name = 'line'").fetchone()[0]
    conn.execute("INSERT INTO line VALUES ('ITO2001', 1, 1, NULL, 'front', NULL, 'contents', 0, 0, 10, 0)")
    conn.commit()
    db.connect(path)   # second connect: nothing to migrate, still fine
