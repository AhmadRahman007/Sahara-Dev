"""Stage 3d: exact lookup, concept table, BM25, and the 03_build_index checks, on a small hand-made database."""

import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402
import lookup as L  # noqa: E402

PROVS = [
    # prov_id, doc, parent, kind, number, sort_key, heading, text
    ("ITO/s12", "ITO2001", None, "section", "12", "0012", "Salary",
     "Any salary received by an employee in a tax year shall be chargeable to tax under the head Salary."),
    ("ITO/s12/ss1", "ITO2001", "ITO/s12", "subsection", "(1)", "0012/01", None,
     "Any salary received by an employee in a tax year, other than salary that is exempt from tax."),
    ("ITO/s149", "ITO2001", None, "section", "149", "0149", "Salary",
     "Every employer paying salary to an employee shall deduct tax from the amount paid."),
    ("ITO/s149/ss1", "ITO2001", "ITO/s149", "subsection", "(1)", "0149/01", None,
     "Every employer paying salary to an employee shall, at the time of payment, deduct tax."),
    ("ITO/s4B", "ITO2001", None, "section", "4B", "0004B", "Super tax for rehabilitation of temporarily displaced persons",
     "A super tax shall be imposed for tax year 2015 and onwards."),
    ("ITO/sch1", "ITO2001", None, "schedule", "1", "9001", "THE FIRST SCHEDULE", ""),
    ("ITO/sch1/pI", "ITO2001", "ITO/sch1", "schedule_part", "I", "9001/I", "RATES OF TAX", ""),
    ("ITO/sch1/pI/divI", "ITO2001", "ITO/sch1/pI", "division", "I", "9001/I/I", "Rates of Tax for Individuals",
     "The rates of tax imposed on the taxable income of an individual."),
    ("ITR/s4", "RULES2002", None, "section", "4", "0004", "Valuation of accommodation",
     "The value of accommodation provided by an employer to the employee shall be taken equal to the amount."),
    ("ITR/s5", "RULES2002", None, "section", "5", "0005", "Valuation of conveyance",
     "The value of conveyance provided by the employer to the employee shall be taken equal to an amount."),
]


def make_db(tmp_path):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("ITO2001", "RULES2002"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    for pid, doc, parent, kind, num, key, head, text in PROVS:
        conn.execute("INSERT INTO provision (prov_id, doc_id, parent_id, kind, number, sort_key, heading, text, text_marked, "
                     "status, start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_force', 1, 1, 0, 0, 'test', 'x')",
                     (pid, doc, parent, kind, num, key, head, text, text))
    conn.execute("INSERT INTO provision_fts(provision_fts) VALUES ('rebuild')")
    conn.commit()
    return path, conn


def test_exact_lookup_by_legal_address(tmp_path):
    _, conn = make_db(tmp_path)
    ids = lambda q: [h.prov_id for h in L.find_exact_section(conn, q)]
    assert ids("what does s.149(1) say?") == ["ITO/s149/ss1"]
    assert ids("section 149") == ["ITO/s149"]
    assert ids("sec. 12(7)") == ["ITO/s12"]                  # (7) is not a row: falls back to the section
    assert ids("s 4B") == ["ITO/s4B"]
    assert ids("rule 4 and rule 5") == ["ITR/s4", "ITR/s5"]
    assert ids("the First Schedule, Part I, Division I") == ["ITO/sch1/pI/divI"]
    assert ids("is salary taxable?") == []                    # no address: nothing (not a guess)
    assert ids("it's 2026") == []                             # an apostrophe-s is not a section


def test_concept_then_bm25(tmp_path):
    _, conn = make_db(tmp_path)
    conn.execute("INSERT INTO concept VALUES ('car', 'ITR/s5', 'salaried', 'test')")
    conn.commit()
    assert [h.prov_id for h in L.retrieve_law_sections(conn, "my company gives me a car")] == ["ITR/s5"]   # concept
    hits = L.retrieve_law_sections(conn, "value of accommodation provided by employer")                  # no concept: BM25
    assert hits and hits[0].via == "bm25" and hits[0].prov_id == "ITR/s4"
    assert L.retrieve_law_sections(conn, "s.149")[0].via == "exact"                                     # exact wins


def test_fts_query_cannot_inject_operators():
    q = L.fts_query('salary" OR NEAR(x) * -tax')
    assert q == '"salary" OR "OR" OR "NEAR" OR "tax"'


def test_build_index_stage_checks_every_address(tmp_path):
    path, conn = make_db(tmp_path)
    conn.close()
    checks = tmp_path / "checks"
    checks.mkdir()
    (checks / "scope_salaried.csv").write_text("prov_id,why\nITO/s149,x\nITR/s4,x\nITO/sch1/pI/divI,x\n", encoding="utf-8")
    proc = subprocess.run([sys.executable, str(BUILD / "03_build_index.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    s = json.loads(proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0])
    assert s["indexed"] == s["provisions"] == len(PROVS)
    assert s["exact_lookups_tried"] == 5 and s["exact_lookups_failed"] == 0
    assert s["scope"]["ITO/sch1/pI/divI"]["exact"] == ["ITO/sch1/pI/divI"]
    assert s["scope"]["ITR/s4"]["heading_search_top3"][0] == "ITR/s4"


def test_rate_tables_are_searchable(tmp_path):
    _, conn = make_db(tmp_path)
    assert "ITO/sch1/pI/divI" in [h.prov_id for h in L.search_by_keywords_bm25(conn, "rates of tax for individuals", k=3)]
