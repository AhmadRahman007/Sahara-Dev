"""Stage 4d: SROs in retrieval: exact lookup by SRO number (drafts too), BM25 over in-force SROs only."""

import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402
import lookup as L  # noqa: E402

PROVS = [  # prov_id, doc, kind, sort_key, heading, text, status
    ("ITO/s149", "ITO2001", "section", "149", "Salary", "employer shall deduct tax from salary", "in_force"),
    ("SRO/17(I)/2026", "SRO17_2026", "sro", "2026-01-08 17(I)/2026", "S.R.O. 17(I)/2026: rule 81B active taxpayers",
     "active taxpayers list Azad Jammu and Kashmir Gilgit-Baltistan", "in_force"),
    ("SRO/545(I)/2026", "SRO545_2026", "sro", "2026-04-01 545(I)/2026", "S.R.O. 545(I)/2026: social media (draft)",
     "remunerative social media content revenue per mille", "omitted"),
]


def conn_with(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    for d in ("ITO2001", "SRO17_2026", "SRO545_2026"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    for pid, doc, kind, key, head, text, status in PROVS:
        conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                     "start_page, end_page, start_line, end_line, parse_rule, text_sha256, needs_verification) "
                     "VALUES (?, ?, ?, '0', ?, ?, ?, ?, ?, 1, 1, 0, 0, 't', 'x', ?)",
                     (pid, doc, kind, key, head, text, text, status, int(kind == "sro")))
    conn.execute("INSERT INTO provision_fts(provision_fts) VALUES ('rebuild')")
    conn.commit()
    return conn


def test_exact_sro_number_finds_drafts_too(tmp_path):
    conn = conn_with(tmp_path)
    assert [h.prov_id for h in L.find_exact_section(conn, "what does SRO 17(I)/2026 say")] == ["SRO/17(I)/2026"]
    assert [h.prov_id for h in L.find_exact_section(conn, "is SRO 545 in force")] == ["SRO/545(I)/2026"]      # shown, marked omitted
    assert L.find_exact_section(conn, "S.R.O. 999(I)/2026") == []


def test_bm25_searches_in_force_sros_not_drafts(tmp_path):
    conn = conn_with(tmp_path)
    hits = L.search_by_keywords_bm25(conn, "active taxpayers list Gilgit-Baltistan")
    assert hits[0].prov_id == "SRO/17(I)/2026" and hits[0].needs_verification == 1
    assert L.search_by_keywords_bm25(conn, "remunerative social media content") == []                 # the draft is never searched
    assert L.search_by_keywords_bm25(conn, "active taxpayers Gilgit", include_sro=False) == []
    assert [h.prov_id for h in L.retrieve_law_sections(conn, "tax from salary")][:1] == ["ITO/s149"]
