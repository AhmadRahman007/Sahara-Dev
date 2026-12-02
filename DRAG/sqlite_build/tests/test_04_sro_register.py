"""Stage 4b: the SRO register against the real OCR text of nine SROs (tests/fixtures/sro_pages.json)."""

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402

spec = importlib.util.spec_from_file_location("sro_register", BUILD / "04_sro_register.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

PAGES = json.loads((BUILD / "tests" / "fixtures" / "sro_pages.json").read_text(encoding="utf-8"))
REGISTER = BUILD / "checks" / "sro_register.csv"


def register_rows(docs, **change):
    rows = [r for r in csv.DictReader(open(REGISTER, encoding="utf-8-sig")) if r["doc_id"] in docs]
    for r in rows:
        r.update(checked_by="Tester", checked_on="2026-11-26")
        if r["doc_id"] == "SRO651_2026":
            r.update(date="2026-04-21", instrument="", note="test: unreadable")
        r.update(change.get(r["doc_id"], {}))
    return rows


def make_db(tmp_path, rows, docs=None):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in docs or [r["doc_id"] for r in rows]:
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
        for n, t in enumerate(PAGES[d], start=1):
            conn.execute("INSERT INTO page VALUES (?, ?, NULL, 'missing', 'text_layer', ?, 'h', ?, 612, 792)", (d, n, t, len(t)))
    conn.commit()
    checks = tmp_path / "checks"
    checks.mkdir()
    with open(checks / "sro_register.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csv.DictReader(open(REGISTER, encoding="utf-8-sig")).fieldnames))
        w.writeheader()
        w.writerows(rows)
    return path, checks


def run(path, checks):
    proc = subprocess.run([sys.executable, str(BUILD / "04_sro_register.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def codes(s):
    return {i.split("[")[1].split("]")[0] for i in s["issues"]}


def test_register_draft_has_every_extracted_sro_and_two_drafts():
    rows = list(csv.DictReader(open(REGISTER, encoding="utf-8-sig")))
    assert len(rows) == 17 and {r["doc_id"] for r in rows if r["kind"] == "draft"} == {"SRO545_2026", "SRO546_2026"}
    assert {r["doc_id"] for r in rows if r["superseded_by"]} == {"SRO163_2026", "SRO332_2026"}


def test_text_quality_separates_readable_and_garbled_scans():
    assert R.text_quality("\n".join(PAGES["SRO644_2026"])) > 0.8
    assert R.text_quality("\n".join(PAGES["SRO651_2026"])) < 0.3


def test_load_drafts_and_superseded_are_not_in_force(tmp_path):
    rows = register_rows(PAGES)
    rc, s = run(*make_db(tmp_path, rows))
    assert rc == 0, s
    assert (s["loaded"], s["drafts"], s["superseded"]) == (11, 2, 1)
    assert {"sro_kind_unreadable", "sro_low_text_quality", "sro_target_not_loaded"} <= codes(s)
    conn = db.connect(tmp_path / "t.db")
    st = dict(conn.execute("SELECT doc_id, status FROM provision WHERE kind = 'sro'").fetchall())
    assert st["SRO545_2026"] == st["SRO163_2026"] == "omitted" and st["SRO644_2026"] == "in_force"


def test_register_saying_final_for_a_draft_blocks(tmp_path):
    rows = register_rows(["SRO545_2026"], SRO545_2026={"kind": "final"})
    rc, s = run(*make_db(tmp_path, rows))
    assert rc == 1 and s["loaded"] == 0 and "sro_kind_contradicts_text" in codes(s)


def test_unchecked_unregistered_and_one_sided_supersession_block(tmp_path):
    rows = register_rows(["SRO163_2026", "SRO644_2026"], SRO644_2026={"supersedes": "", "checked_by": ""})
    rc, s = run(*make_db(tmp_path, rows, docs=["SRO163_2026", "SRO644_2026", "SRO662_2026"]))
    assert rc == 1 and {"sro_not_checked", "sro_unregistered", "sro_supersession_inconsistent"} <= codes(s)


def test_template_placeholder_blocks(tmp_path):
    rows = register_rows(["SRO651_2026"], SRO651_2026={"instrument": "(SRO ____(I)/2024)"})
    rc, s = run(*make_db(tmp_path, rows))
    assert rc == 1 and "sro_placeholder" in codes(s)
