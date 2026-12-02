"""checks/eval_retrieval.csv (the multilingual measurement set) stays well formed, and 05_eval_retrieval.py scores
ranks the same way as the build gate. The set is a report, never a gate: these tests check its shape, not scores."""

import csv
import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))
EVAL = BUILD / "checks" / "eval_retrieval.csv"
REAL_DB = BUILD / "sahara.db"

spec = importlib.util.spec_from_file_location("eval05", BUILD / "05_eval_retrieval.py")
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)

ROWS = list(csv.DictReader(open(EVAL, encoding="utf-8-sig")))


def test_columns_ids_and_values():
    assert list(ROWS[0].keys()) == ["id", "question", "expect", "lang", "kind", "split", "note", "checked_by", "checked_on"]
    ids = [r["id"] for r in ROWS]
    assert len(ids) == len(set(ids))
    for r in ROWS:
        assert r["lang"] in {"en", "ur", "roman", "mixed"}, r["id"]
        assert r["kind"] in {"translation", "voice", "recency", "paraphrase"}, r["id"]
        assert r["split"] in {"dev", "test"}, r["id"]
        assert r["question"].strip() and r["expect"].strip(), r["id"]
        if r["lang"] in {"ur", "mixed"}:
            assert any("؀" <= c <= "ۿ" for c in r["question"]), r["id"]


def test_not_read_by_the_build_gate():
    assert not EVAL.name.startswith("retrieval_questions_")


def test_every_language_has_test_rows():
    langs = {r["lang"] for r in ROWS if r["split"] == "test"}
    assert {"en", "ur", "mixed"} <= langs


def test_rank_rules_match_the_gate():
    assert E.covers("ITO/s13/ss7", "ITO/s13") and not E.covers("ITO/s130", "ITO/s13")
    assert E.first_rank(["ITO/s1", "ITO/s13/ss2", "ITO/s12"], ["ITO/s12", "ITO/s13"]) == 2
    assert E.all_in_top(["ITO/s149", "ITO/s1", "ITO/s168/ss1"], ["ITO/s149", "ITO/s168"])
    assert not E.all_in_top(["ITO/s149", "ITO/s1", "ITO/s2", "ITO/s168"], ["ITO/s149", "ITO/s168"])
    s = E.summarize([{"rank": 1, "top3": True, "hits": [1]}, {"rank": None, "top3": False, "hits": []}])
    assert s == {"n": 2, "top3": 1, "hit1": 1, "mrr": 0.5, "empty": 1}


@pytest.mark.skipif(not REAL_DB.exists(), reason="sahara.db not built on this machine")
def test_expected_provisions_exist():
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    for r in ROWS:
        for w in r["expect"].split(";"):
            assert w.strip() in known, (r["id"], w)


HOLDOUT = BUILD / "checks" / "eval_holdout.csv"


def test_holdout_rows_are_well_formed():
    rows = list(csv.DictReader(open(HOLDOUT, encoding="utf-8-sig")))
    assert list(rows[0].keys()) == ["id", "question", "expect", "lang", "kind", "split", "note", "checked_by", "checked_on"]
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert r["split"] == "holdout" and r["kind"] == "outside" and r["question"].strip(), r["id"]
        assert r["lang"] in {"en", "ur", "roman", "mixed"}, r["id"]
        if r["checked_by"].strip():                     # a signed row says what it expects, or that it is out of scope
            assert r["expect"].strip(), r["id"]


@pytest.mark.skipif(not REAL_DB.exists(), reason="sahara.db not built on this machine")
def test_holdout_expectations_exist():
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")} | {"OUT_OF_SCOPE"}
    for r in csv.DictReader(open(HOLDOUT, encoding="utf-8-sig")):
        for w in [w.strip() for w in r["expect"].split(";") if w.strip()]:
            assert w in known, (r["id"], w)


def test_holdout_refuses_to_run_before_every_row_is_signed(tmp_path, monkeypatch):
    f = tmp_path / "h.csv"
    f.write_text("id,question,expect,lang,kind,split,note,checked_by,checked_on\n"
                 "h01,kitna tax,,roman,outside,holdout,,,\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["05_eval_retrieval.py", "--split", "holdout", "--csv", str(f),
                                      "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit, match="not checked yet"):
        E.main()


def test_outside_batch_reports_grounded_and_keeps_seen_rows_out(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    f = tmp_path / "b.csv"
    f.write_text("id,question,expect,lang,kind,split,note,checked_by,checked_on\n"
                 "x1,is my bonus taxable,ITO/s12,en,outside,outside-small,made up for the test,T,2026-12-02\n"
                 "x2,section 149,ITO/s149,en,seen,outside-small,made up for the test,T,2026-12-02\n"
                 "x3,what is the weather today,OUT_OF_SCOPE,en,outside,outside-small,made up for the test,T,2026-12-02\n",
                 encoding="utf-8")
    import json
    monkeypatch.setattr(sys, "argv", ["05_eval_retrieval.py", "--split", "outside-small", "--csv", str(f),
                                      "--no-dense", "--out", str(tmp_path / "o")])
    assert E.main() == 0
    out = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert out["summary"]["all (checked)"]["n"] == 1                 # the seen row is not in all
    assert out["summary"]["seen (kept out of all)"]["n"] == 1
    assert out["grounded"]["out_of_scope"] == 1 and len(out["csv_sha256"]) == 64
