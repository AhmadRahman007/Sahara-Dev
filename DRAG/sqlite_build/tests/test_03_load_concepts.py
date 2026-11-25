"""Stage 3e: the concept table loads only when every row is approved and points at a real provision."""

import csv
import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402

DRAFT = BUILD / "checks" / "concepts_salaried.csv"
SCOPE = BUILD / "checks" / "scope_salaried.csv"


def draft_rows():
    return list(csv.DictReader(open(DRAFT, encoding="utf-8-sig")))


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["term", "prov_id", "why", "approved_by", "approved_on"])
        w.writeheader()
        w.writerows(rows)


def make_db(tmp_path, rows, drop=()):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("ITO2001", "RULES2002"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    pids = {r["prov_id"] for r in rows} | {r["prov_id"] for r in csv.DictReader(open(SCOPE, encoding="utf-8-sig"))}
    for pid in sorted(pids - set(drop)):
        conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                     "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, ?, 'section', '0', ?, 'h', 'text', 'text', 'in_force', 1, 1, 0, 0, 't', 'x')",
                     (pid, "RULES2002" if pid.startswith("ITR/") else "ITO2001", pid))
    conn.commit()
    checks = tmp_path / "checks"
    checks.mkdir()
    write_csv(checks / "concepts_salaried.csv", rows)
    (checks / "scope_salaried.csv").write_text(SCOPE.read_text(encoding="utf-8-sig"), encoding="utf-8")
    return path, checks


def run(path, checks):
    proc = subprocess.run([sys.executable, str(BUILD / "03_load_concepts.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def approved(rows):
    return [dict(r, approved_by="Tester", approved_on="2026-11-25") for r in rows]


def codes(s):
    return {i.split("[")[1].split("]")[0] for i in s["issues"]}


def test_draft_points_only_at_scope_provisions():
    scope = {r["prov_id"] for r in csv.DictReader(open(SCOPE, encoding="utf-8-sig"))}
    assert {r["prov_id"] for r in draft_rows()} <= scope


def test_unapproved_rows_load_nothing(tmp_path):
    rows = [dict(r, approved_by="", approved_on="") for r in draft_rows()]
    rc, s = run(*make_db(tmp_path, rows))
    assert rc == 1 and s["loaded"] == 0 and "concept_not_approved" in codes(s)


def test_approved_draft_loads_and_every_term_finds_its_provision(tmp_path):
    rows = approved(draft_rows())
    path, checks = make_db(tmp_path, rows)
    rc, s = run(path, checks)
    assert rc == 0 and s["loaded"] == len(rows), s
    assert db.connect(path).execute("SELECT count(*) FROM concept WHERE scope = 'salaried'").fetchone() == (len(rows),)


def test_missing_target_and_bad_term_block(tmp_path):
    rows = approved(draft_rows()) + [dict(term="Car  Allowance", prov_id="ITO/s12", why="", approved_by="T", approved_on="")]
    path, checks = make_db(tmp_path, rows, drop=("ITO/s60",))
    rc, s = run(path, checks)
    assert rc == 1 and s["loaded"] == 0
    assert {"concept_target_missing", "concept_term_bad"} <= codes(s)
    assert db.connect(path).execute("SELECT count(*) FROM concept").fetchone() == (0,)


def test_excel_style_date_blocks(tmp_path):
    rows = [dict(r, approved_on="25-11-26") for r in approved(draft_rows())]
    rc, s = run(*make_db(tmp_path, rows))
    assert rc == 1 and "concept_date_bad" in codes(s)
