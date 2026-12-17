"""The grounded signal (lookup.grounded, /retrieve "grounded") and reading a mixed-script question left to right."""

import csv
import importlib.util
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import lookup as L  # noqa: E402

REAL_DB = BUILD / "sahara.db"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, BUILD / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def signed_db(tmp_path, monkeypatch):
    """A copy of sahara.db with every concept, glossary and weak-term row loaded as if signed."""
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    checks = tmp_path / "checks"
    shutil.copytree(BUILD / "checks", checks)
    for f in list(checks.glob("concepts_*.csv")) + list(checks.glob("glossary_urdu*.csv")) + list(checks.glob("concept_rules*.csv")) + [checks / "weak_terms.csv", checks / "out_of_law_terms.csv"]:
        rows = list(csv.DictReader(open(f, encoding="utf-8-sig")))
        for r in rows:
            for a, b in (("approved_by", "approved_on"), ("checked_by", "checked_on")):
                if a in r and not r[a].strip():
                    r[a], r[b] = "TEST", "2026-12-02"
        with open(f, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    db_copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, db_copy)
    concepts, glossary = load("c03g", "03_load_concepts.py"), load("g05g", "05_load_glossary.py")
    monkeypatch.setattr(sys, "argv", ["03_load_concepts.py", "--db", str(db_copy), "--checks-dir", str(checks)])
    assert concepts.main() == 0
    files = sum((["--csv", str(f)] for f in sorted(checks.glob("glossary_urdu*.csv"))), [])
    monkeypatch.setattr(sys, "argv", ["05_load_glossary.py", "--db", str(db_copy)] + files)
    assert glossary.main() == 0
    return sqlite3.connect(db_copy)


def test_off_topic_questions_are_not_grounded(signed_db):
    for q in ["بچوں کی اسکول فیس پر جو ٹیکس کٹتا ہے، کیا اس کی واپسی یا چھوٹ مل سکتی ہے؟",   # school-fee tax (h21)
              "آئرس (IRIS) کا پاسورڈ بھول گیا ہوں اور سم بھی بند ہو گئی ہے، اب اکاؤنٹ کیسے کھلے گا؟",  # IRIS password (h24)
              "what is the weather today"]:
        assert not L.grounded(L.retrieve_law_sections(signed_db, q, dense=False), signed_db), q


def test_in_scope_questions_are_grounded(signed_db):
    for q in ["is my bonus taxable", "section 149", "کیا میرے بونس پر ٹیکس لگتا ہے؟", "minimum tax on turnover"]:
        assert L.grounded(L.retrieve_law_sections(signed_db, q, dense=False), signed_db), q


def test_a_phrase_split_across_scripts_reads_as_one(signed_db):
    rendering, found = L.render_english(signed_db, "کمرشل electricity bill میں جو advance tax کٹتا ہے")
    assert "electricity bill" in rendering and "advance tax" in rendering and "deducted" in rendering
    assert ("atl سے نکل", "not on atl") in L.glossary_english(signed_db, "اگر میرا نام ATL سے نکل جائے")


def test_mixed_glossary_rows_must_hold_both_alphabets():
    G = load("g05k", "05_load_glossary.py")
    rows = [{"term": "atl se nikal", "english": "not on atl", "kind": "mixed", "checked_by": "x", "checked_on": "2026-12-02"}]
    assert "glossary_kind_bad" in {c for s, c, m in G.check_rows(rows)[1]}


def test_cross_references_come_from_the_law_text(signed_db):
    assert L.cross_references(signed_db, "ITO/s37")[:1] == ["ITO/sch1/pI/divVIII"]       # s.37(1A) names Division VIII
    assert L.cross_references(signed_db, "ITO/s151")[0] == "ITO/s7B"                     # s.151(3): taxable under s.7B
    assert L.cross_references(signed_db, "ITO/sch1/pI/divI") == []                       # schedules do not cite onwards
    hits = L.retrieve_law_sections(signed_db, "capital gain on sale of plot", dense=False)
    ids = [h.prov_id for h in hits]
    assert "ITO/sch1/pI/divVIII" in ids[:3]
    assert [h.via for h in hits if h.prov_id == "ITO/sch1/pI/divVIII"] == ["xref"]


def test_combination_rules_outrank_single_terms_and_need_every_term(signed_db):
    assert L.retrieve_law_sections(signed_db, "why was advance tax taken from my salary", dense=False)[0].prov_id == "ITO/s149"
    assert L.retrieve_law_sections(signed_db, "how to pay quarterly advance tax", dense=False)[0].prov_id == "ITO/s147"   # no "salary"


def test_xref_hits_alone_do_not_ground(signed_db):
    h = L.Hit("ITO/sch1/pI/divVIII", "", "division", 1, 1, 0, via="xref")
    assert not L.grounded([h], signed_db)


def test_a_question_naming_another_law_is_not_grounded(signed_db):
    for q in ["how do i register for sales tax as a retailer", "what is the customs duty on a laptop"]:
        assert not L.grounded(L.retrieve_law_sections(signed_db, q, dense=False), signed_db, q), q
    q = "is my bonus taxable"
    assert L.grounded(L.retrieve_law_sections(signed_db, q, dense=False), signed_db, q)
    q = "section 147A sales tax registered person"                   # an exact section reference still grounds
    assert L.grounded(L.retrieve_law_sections(signed_db, q, dense=False), signed_db, q)
