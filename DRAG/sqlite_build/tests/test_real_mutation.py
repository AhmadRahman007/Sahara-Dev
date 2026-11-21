"""Mutation test on REAL pages of the Ordinance: needs the sahara.db built by stages 1 and 2 (skipped otherwise).

A copy of the database is made; on the chosen pages the footnote block is turned into body-size type, as if the PDF
had printed the old quoted table as ordinary text. Stage 2 is run on the copy and must fail with
quoted_text_in_body on every chosen page. p498 holds only the end of the old super tax table quoted from p497
(no "read as follows" on the page), so it proves the check does not depend on that phrase.

Run from DRAG/sqlite_build/:  python -m pytest -q tests/test_real_mutation.py
Override with SAHARA_DB, SAHARA_MUTATION_DOC (default ITO2001), SAHARA_MUTATION_PAGES (default 498,511).
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("SAHARA_DB", BUILD / "sahara.db"))
DOC = os.environ.get("SAHARA_MUTATION_DOC", "ITO2001")
PAGES = [int(p) for p in os.environ.get("SAHARA_MUTATION_PAGES", "498,511").split(",")]


def _ready() -> str | None:
    if not DB.exists():
        return f"{DB} not found (build it with stages 1 and 2 first)"
    conn = sqlite3.connect(DB)
    try:
        for p in PAGES:
            if not conn.execute("SELECT 1 FROM line WHERE doc_id = ? AND pdf_page = ? AND zone = 'footnote'", (DOC, p)).fetchone():
                return f"p{p} of {DOC} has no footnote lines in the last stage-2 run: nothing to mutate"
    except sqlite3.OperationalError as exc:
        return f"stage 2 has not been run on {DB}: {exc}"
    finally:
        conn.close()
    return None


@pytest.mark.skipif(_ready() is not None, reason=_ready() or "")
def test_real_quoted_table_in_body_fails(tmp_path):
    # control: the unmutated database's last stage-2 run has no quoted_text_in_body on these pages
    orig = sqlite3.connect(DB)
    last = orig.execute("SELECT MAX(run_id) FROM build_run WHERE stage = '02_parse_sections' AND args_json LIKE ?",
                        (f'%"doc_id": "{DOC}"%',)).fetchone()[0]
    before = orig.execute(f"SELECT COUNT(*) FROM build_issue WHERE run_id = ? AND code = 'quoted_text_in_body' "
                          f"AND pdf_page IN ({','.join('?' * len(PAGES))})", (last, *PAGES)).fetchone()[0]
    orig.close()
    assert before == 0, f"run {last} already has quoted_text_in_body on {PAGES}: the control must be clean"

    db_copy = tmp_path / "sahara.db"
    shutil.copy2(DB, db_copy)
    conn = sqlite3.connect(db_copy)
    body_size = conn.execute(
        "SELECT ROUND(size, 1) FROM span WHERE doc_id = ? AND (flags & 1) = 0 GROUP BY 1 ORDER BY SUM(LENGTH(text)) DESC LIMIT 1",
        (DOC,)).fetchone()[0]
    for p in PAGES:
        top = conn.execute("SELECT MIN(y0) FROM line WHERE doc_id = ? AND pdf_page = ? AND zone = 'footnote'", (DOC, p)).fetchone()[0]
        # the footnote block, and only it, becomes body-size, non-superscript text
        conn.execute("UPDATE span SET size = ?, flags = flags & ~1 WHERE doc_id = ? AND pdf_page = ? AND y0 >= ?",
                     (body_size, DOC, p, top - 0.5))
    conn.commit()
    conn.close()

    run = subprocess.run([sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", DOC, "--db", str(db_copy)],
                         capture_output=True, text=True, encoding="utf-8", cwd=BUILD, timeout=1800)
    assert run.returncode == 1, "the mutated build must fail\n" + run.stdout[-2000:] + run.stderr[-2000:]
    report = json.loads((tmp_path / "reports" / f"02_parse_{DOC}.json").read_text(encoding="utf-8"))
    errors = [(i["code"], i["pdf_page"]) for i in report["issue_detail"] if i["severity"] == "ERROR"]
    for p in PAGES:
        assert ("quoted_text_in_body", p) in errors, f"p{p}: no quoted_text_in_body; errors on the page: " + \
            str([e for e in errors if e[1] == p])
    if 498 in PAGES and DOC == "ITO2001":
        assert ("superseded_text_in_body", 498) not in errors, "p498 should be caught by the quotation marks alone"
