"""06_failure_report.py: buckets, the gate snapshot and comparison, and the English dev set's shape."""

import csv
import importlib.util
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))
spec = importlib.util.spec_from_file_location("fr06", BUILD / "06_failure_report.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


def test_buckets():
    known = {"ITO/s1", "ITO/s2"}
    assert F.bucket(["ITO/s1"], {"ITO/s1": 2}, known, 5) is None
    assert F.bucket(["ITO/s1"], {"ITO/s1": 9}, known, 5) == "B"
    assert F.bucket(["ITO/s1", "ITO/s2"], {"ITO/s1": 1, "ITO/s2": None}, known, 5) == "A"
    assert F.bucket(["ITO/s9"], {"ITO/s9": None}, known, 5) == "C"


def test_compare_lists_only_what_got_worse():
    before = {"q1": {"ranks": {"ITO/s1": 1}}, "q2": {"ranks": {"ITO/s2": 3}}}
    now = {"q1": {"ranks": {"ITO/s1": 2}}, "q2": {"ranks": {"ITO/s2": 1}}}
    worse = F.compare(before, now)
    assert len(worse) == 1 and "q1" in worse[0]


def test_dev_english_is_english_and_well_formed():
    rows = list(csv.DictReader(open(BUILD / "checks" / "dev_english.csv", encoding="utf-8-sig")))
    assert list(rows[0].keys()) == ["id", "question", "expect", "topic", "split", "note", "checked_by", "checked_on"]
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert r["question"].isascii() and r["split"] == "dev-en" and r["expect"].strip(), r["id"]
    assert sum(r["expect"] == "OUT_OF_SCOPE" for r in rows) >= 15      # grounded is not tuned on fewer
