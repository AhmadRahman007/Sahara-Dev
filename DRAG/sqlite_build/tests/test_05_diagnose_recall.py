"""05_diagnose_recall.py: buckets and a run with a stand-in index (no model download)."""

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import dense as D  # noqa: E402

REAL_DB = BUILD / "sahara.db"
spec = importlib.util.spec_from_file_location("diag05", BUILD / "05_diagnose_recall.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def test_rank_counts_parents_and_children():
    assert M.rank_of(["ITO/s12", "ITO/s13/ss7"], ["ITO/s13"]) == 2
    assert M.rank_of(["ITO/s116"], ["ITO/s116/ss1"]) == 1
    assert M.rank_of(["ITO/s1"], ["ITO/s13"]) is None          # s1 is not a part of s13


def test_buckets():
    assert M.bucket(2, None, None) == "top3"
    assert M.bucket(7, 40, 3) == "rerank"
    assert M.bucket(None, None, 55) == "widen"
    assert M.bucket(None, None, None) == "not_found"


def test_runs_on_the_dev_half_only(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")

    class Index:
        def search(self, q, k=30, mode="plain"):
            return [("ITO/s116", 0.9), ("ITO/s12", 0.5)]
    monkeypatch.setattr(D, "index_for", lambda c: Index())
    out = tmp_path / "diag"
    monkeypatch.setattr(sys, "argv", ["05_diagnose_recall.py", "--out", str(out)])
    assert M.main() == 0
    data = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    import csv
    dev = [r["id"] for r in csv.DictReader(open(BUILD / "checks" / "eval_retrieval.csv", encoding="utf-8-sig"))
           if r["split"].strip() == "dev"]
    assert [r["id"] for r in data["results"]] == dev
    assert sum(data["buckets"].values()) == len(dev)
