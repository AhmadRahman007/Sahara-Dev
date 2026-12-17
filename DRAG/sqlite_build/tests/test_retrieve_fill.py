"""BM25 fill-up in lookup.retrieve (2026-11-28): concept hits keep their positions; BM25 only adds after them.
Runs against the real sahara.db (skipped when it has not been built on this machine)."""

import csv
import sqlite3
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import lookup as L  # noqa: E402

REAL_DB = BUILD / "sahara.db"
pytestmark = pytest.mark.skipif(not REAL_DB.exists(), reason="sahara.db not built on this machine")


@pytest.fixture(scope="module")
def conn():
    return sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)


def all_questions():
    qs = []
    for f in sorted((BUILD / "checks").glob("retrieval_questions_*.csv")) + [BUILD / "checks" / "known_gaps_retrieval.csv"]:
        qs += [r["question"] for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
    return qs


def test_fill_never_moves_what_worked_before(conn):
    """For every signed question (and the known gaps), the old result list is the start of the new one."""
    for q in all_questions():
        old = [h.prov_id for h in L.retrieve_law_sections(conn, q, 5, fill=False)]
        new = [h.prov_id for h in L.retrieve_law_sections(conn, q, 5, fill=True)]
        assert new[:len(old)] == old, q


def test_fill_adds_bm25_after_concept_hits_without_repeats(conn):
    hits = L.retrieve_law_sections(conn, "is my bonus taxable", 5)
    assert hits[0].prov_id == "ITO/s12" and hits[0].via == "concept"
    assert all(h.via in ("bm25", "xref") for h in hits[1:]) and len(hits) <= 5   # xref: provisions s.12's text names
    ids = [h.prov_id for h in hits]
    # no repeats, and no sub-provision of an earlier hit (ITO/s153/ss3 after ITO/s153)
    for i, a in enumerate(ids):
        assert not any(a == b or a.startswith(b + "/") for b in ids[:i]), ids


def test_fill_finds_what_a_partial_concept_match_used_to_hide(conn):
    # 'registration' (s.181, NTN) used to be the only answer; s.231B (motor vehicles) is now in the top 3 (BM25 fill-up
    # since 2026-11-28; concept rows 'car registration' since 2026-12-02, which put it first once loaded).
    ids = [h.prov_id for h in L.retrieve_law_sections(conn, "tax at car registration", 5)][:3]
    assert "ITO/s181" in ids and "ITO/s231B" in ids


def test_exact_lookup_is_unchanged(conn):
    assert [h.via for h in L.retrieve_law_sections(conn, "section 153", 5)] == ["exact"]
