"""Stage 1 tests on a small generated PDF (no real law PDFs needed).

Run from DRAG/sqlite_build/:  python -m pytest -q tests
"""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    import fitz

BUILD = Path(__file__).resolve().parents[1]
SCRIPT = BUILD / "01_extract_pages.py"


def make_pdf(path: Path, empty_last_page: bool = False, stray_number_on: int | None = None) -> None:
    """Page 1: cover, no number. Pages 2-5: law text, printed number = pdf_page - 1 at the bottom."""
    doc = fitz.open()
    cover = doc.new_page()
    cover.insert_text((72, 300), "INCOME TAX ORDINANCE, 2001", fontsize=18)
    for p in range(2, 6):
        page = doc.new_page()
        h = page.rect.height
        page.insert_text((72, 100), f"{p + 10}. Some section heading.-(1) Text of the section on page {p}.", fontsize=11)
        page.insert_text((72, h - 90), "1", fontsize=7)                              # a footnote marker line
        page.insert_text((90, h - 88), "Inserted by the Finance Act, 2016.", fontsize=8)
        number = "99" if p == stray_number_on else str(p - 1)
        page.insert_text((page.rect.width / 2, h - 40), number, fontsize=10)        # the printed page number
    if empty_last_page:
        doc.new_page()
    doc.save(path)


def run(tmp_path: Path, pdf: Path, *extra: str, waivers: str | None = None):
    db_path = tmp_path / "test.db"
    env_args = [sys.executable, str(SCRIPT), "--pdf", str(pdf), "--doc-id", "TEST", "--title", "Test",
                "--version-date", "2025-07-31", "--db", str(db_path), *extra]
    waiver_file = BUILD / "waivers.csv"
    backup = waiver_file.read_text(encoding="utf-8") if waiver_file.exists() else None
    try:
        if waivers is not None:
            waiver_file.write_text(waivers, encoding="utf-8")
        proc = subprocess.run(env_args, capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    finally:
        if waivers is not None:
            if backup is None:
                waiver_file.unlink()
            else:
                waiver_file.write_text(backup, encoding="utf-8")
    return proc, db_path


def summary_of(stdout: str) -> dict:
    block = stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return json.loads(block.split("\n--- sample")[0])


def test_clean_pdf_passes_and_records_pages(tmp_path):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf)
    proc, db_path = run(tmp_path, pdf, "--sample-pages", "2")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    s = summary_of(proc.stdout)
    assert s["pdf_pages"] == s["pages_stored"] == 5
    assert s["printed_page_runs"] == [
        {"pdf_pages": "1", "rule": "no printed number"},
        {"pdf_pages": "2-5", "rule": "printed = pdf_page - 1"},
    ]
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT pdf_page, printed_page, printed_page_status, method FROM page ORDER BY pdf_page").fetchall()
    assert rows[1] == (2, "1", "detected", "text_layer")      # footnote marker "1" is not taken as the page number
    assert rows[4] == (5, "4", "detected", "text_layer")
    assert "Some section heading" in conn.execute("SELECT raw_text FROM page WHERE pdf_page = 3").fetchone()[0]
    sha = conn.execute("SELECT sha256 FROM source_doc").fetchone()[0]
    assert len(sha) == 64
    assert conn.execute("SELECT COUNT(*) FROM span WHERE pdf_page = 2").fetchone()[0] >= 3


def test_scanned_page_fails_loudly(tmp_path):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf, empty_last_page=True)
    proc, _ = run(tmp_path, pdf)
    assert proc.returncode == 1
    s = summary_of(proc.stdout)
    assert s["status"] == "failed"
    assert {"severity": "ERROR", "code": "no_text_layer", "count": 1, "pdf_pages": [6]} in s["issues"]


def test_waiver_lets_a_known_error_pass(tmp_path):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf, empty_last_page=True)
    proc, _ = run(tmp_path, pdf, waivers="code,doc_id,object_id,reason,approved_by\n"
                                          "no_text_layer,TEST,6,blank back page,test\n")
    assert proc.returncode == 0, proc.stdout


def test_wrong_page_number_is_reported(tmp_path):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf, stray_number_on=3)
    proc, _ = run(tmp_path, pdf)
    s = summary_of(proc.stdout)
    assert {"pdf_pages": "3", "rule": "OUT OF SEQUENCE (printed 99)"} in s["printed_page_runs"]
    assert any(i["code"] == "printed_page_out_of_sequence" and i["pdf_pages"] == [3] for i in s["issues"])


def test_second_run_needs_replace_and_detects_a_different_file(tmp_path):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf)
    first, _ = run(tmp_path, pdf)
    assert first.returncode == 0
    again, _ = run(tmp_path, pdf)
    assert again.returncode != 0 and "already extracted from the same file" in again.stderr
    make_pdf(pdf, stray_number_on=4)          # a different file under the same doc_id
    changed, _ = run(tmp_path, pdf)
    assert "DIFFERENT file" in changed.stderr
    replaced, db_path = run(tmp_path, pdf, "--replace")
    assert replaced.returncode == 0
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM source_doc").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM page").fetchone()[0] == 5
