"""Urdu glossary: spelling folding, matching, the loader's checks, and retrieval through it (no model needed)."""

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
CSVS = sorted((BUILD / "checks").glob("glossary_urdu*.csv"))


def load_module(name, file):
    spec = importlib.util.spec_from_file_location(name, BUILD / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = load_module("glossary05", "05_load_glossary.py")


def test_normalize_folds_urdu_spellings_and_drops_punctuation():
    assert L.normalize("زکوٰۃ") == "زکوۃ"                                    # superscript alef dropped
    assert L.normalize("كيا") == L.normalize("کیا")                          # Arabic kaf and yeh
    assert L.normalize("ٹیکس؟ ہے۔ Tax-kat، gaya") == "ٹیکس ہے tax kat gaya"


def test_the_csv_passes_its_own_checks_apart_from_signatures():
    rows = [r for f in CSVS for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
    good, issues = G.check_rows(rows)
    assert [c for s, c, m in issues if s == "ERROR" and c != "glossary_not_checked"] == []
    assert len(good) == len(rows)


def test_loader_checks_catch_bad_rows():
    rows = [{"term": "بونس", "english": "bonus", "kind": "roman", "checked_by": "x", "checked_on": "2026-12-02"},
            {"term": "kata", "english": "Deducted!", "kind": "roman", "checked_by": "x", "checked_on": "2026-12-02"},
            {"term": "kati", "english": "deducted", "kind": "roman", "checked_by": "x", "checked_on": "02-12-26"},
            {"term": "زکات", "english": "zakat", "kind": "script", "checked_by": "", "checked_on": ""},
            {"term": "زكات", "english": "zakat", "kind": "script", "checked_by": "x", "checked_on": "2026-12-02"}]
    codes = {c for s, c, m in G.check_rows(rows)[1]}
    assert {"glossary_kind_bad", "glossary_english_bad", "glossary_date_bad", "glossary_not_checked",
            "glossary_duplicate"} <= codes


def unsigned_copy(tmp_path) -> Path:
    """The glossary with every signature removed, so these tests do not depend on whether the real file is signed."""
    rows = [r for f in CSVS for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
    out = tmp_path / "glossary_unsigned.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows([dict(r, checked_by="", checked_on="") for r in rows])
    return out


@pytest.fixture()
def glossary_db(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, copy)
    monkeypatch.setattr(sys, "argv", ["05_load_glossary.py", "--db", str(copy), "--csv", str(unsigned_copy(tmp_path)),
                                      "--provisional"])
    assert G.main() == 0
    return copy


def test_unchecked_rows_load_only_when_provisional_and_then_the_gate_fails(glossary_db, monkeypatch, tmp_path):
    conn = sqlite3.connect(glossary_db)
    assert dict(conn.execute("SELECT key, value FROM glossary_meta"))["provisional"] == "1"
    monkeypatch.setattr(sys, "argv", ["05_load_glossary.py", "--db", str(glossary_db),
                                      "--csv", str(tmp_path / "glossary_unsigned.csv")])
    assert G.main() == 1                                 # without --provisional the unchecked rows are refused
    assert dict(conn.execute("SELECT key, value FROM glossary_meta"))["provisional"] == "1"   # earlier load kept
    gate = load_module("gate03g", "03_check_retrieval.py")
    monkeypatch.setattr(sys, "argv", ["03_check_retrieval.py", "--db", str(glossary_db), "--no-dense"])
    monkeypatch.setattr(gate.db, "HERE", tmp_path)       # reports go to the temporary folder
    assert gate.main() == 1


def test_an_urdu_question_reaches_the_concept_table_through_the_glossary(glossary_db):
    conn = sqlite3.connect(glossary_db)
    q = "کیا میرے بونس پر ٹیکس لگتا ہے؟"
    assert ("بونس", "bonus") in L.glossary_english(conn, q)
    hits = L.retrieve_law_sections(conn, q, dense=False)
    assert hits[0].prov_id == "ITO/s12" and hits[0].via == "concept" and "glossary" in hits[0].snippet


def test_longer_terms_win_and_are_not_matched_twice(glossary_db):
    conn = sqlite3.connect(glossary_db)
    found = L.glossary_english(conn, "ٹیکس ریٹرن کی آخری تاریخ")
    assert ("ٹیکس ریٹرن", "tax return") in found and ("آخری تاریخ", "last date") in found
    assert not any(t in ("ٹیکس", "ریٹرن") for t, _ in found)


def test_english_questions_are_unchanged(glossary_db):
    with_g = sqlite3.connect(glossary_db)
    without = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    for q in ["is my bonus taxable", "withholding tax on payments to a supplier", "section 149"]:
        assert [h.prov_id for h in L.retrieve_law_sections(with_g, q, dense=False)] == \
               [h.prov_id for h in L.retrieve_law_sections(without, q, dense=False)], q


def test_urdu_sentence_forms():
    assert L.urdu_forms("خرچہ") == ["خرچہ", "خرچے", "خرچوں"]
    assert L.urdu_forms("کرایہ") == ["کرایہ", "کرائے", "کرایوں"]
    assert L.urdu_forms("کاٹا") == ["کاٹا", "کاٹے", "کاٹی"]
    assert L.urdu_forms("مکان کا کرایہ")[1] == "مکان کا کرائے"
    assert L.urdu_forms("kata") == ["kata"]                    # Roman Urdu: listed as rows, no rule


def test_a_sentence_form_finds_its_row(glossary_db):
    conn = sqlite3.connect(glossary_db)
    found = L.glossary_english(conn, "دکان کے خرچے کتنے ہیں")
    assert ("خرچہ", "expenses") in found


def test_numbered_concept_files_keep_their_scope():
    import re
    assert re.sub(r"_\d+$", "", "concepts_general_2".split("_", 1)[1]) == "general"
    assert re.sub(r"_\d+$", "", "concepts_salaried".split("_", 1)[1]) == "salaried"
