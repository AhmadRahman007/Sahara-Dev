"""Stage 3b on the real Finance Act 2026 text (pdf pp.29-62, tests/fixtures), against a small Ordinance database."""

import json
import re
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402
import fa_amend as F  # noqa: E402

FIXTURE = BUILD / "tests" / "fixtures" / "fa2026_p29-62.txt"
START = re.compile(r"^\s*5\.\s+Amendments of the Income Tax Ordinance")
END = re.compile(r"^\s*6\.\s+Amendments of")


def parsed():
    pages = F.pages_from_dump(FIXTURE.read_text(encoding="utf-8"))
    return F.parse_section(F.section_lines(pages, START, END))


def by_id(ins):
    return {i.amend_id.replace("FA2026/s5/", ""): i for i in ins}


def test_items_and_instructions_of_section_5():
    tops, ins, problems = parsed()
    assert [t.marker for t in tops] == [str(n) for n in range(1, 46)]
    assert len(ins) == 121 and len({i.amend_id for i in ins}) == 121
    d = by_id(ins)
    assert (d["6/b"].action, d["6/b"].old_words, d["6/b"].new_text) == ("substituted", "7E", "7G")
    assert (d["34/i/a"].old_words, d["34/i/a"].new_text) == ("twenty", "one hundred")
    assert d["4"].action == "omitted" and d["4"].old_words is None                          # section 7E omitted
    assert d["5"].new_text.startswith("7G. Tax on certain payments")                         # new section, quoted
    assert (d["15/a/i#2"].action, d["15/a/i#2"].new_text) == ("added", "and")               # "after the semicolon, the word ―and‖"
    assert (d["22/e#2"].old_words, d["22/e#2"].new_text) == ("charterer", "or authorised shipping agent")
    assert F.target_candidates(d["20/b#2"].target_raw)[0] == "ITO/s134A/ss11"               # second instruction keeps the address
    # (33)(a) leaves a quote open in the Gazette; (33)(c)-(f) must still be read, and both printed (c)s kept
    assert {"33/c", "33/c~2/i", "33/c~2/ii", "33/c~2/iii", "33/d#1", "33/d#2", "33/e/i", "33/e/ii", "33/f"} <= set(d)
    assert not d["33/a"].quotes_balanced and not d["14"].quotes_balanced                     # flagged, not guessed
    assert any("(c) follows (a)" in p for p in problems)


def test_targets_for_the_salaried_scope():
    d = by_id(parsed()[1])
    assert F.target_candidates(d["44/a/i"].target_raw)[0] == "ITO/sch1/pI/divI/cl2"
    assert F.target_candidates(d["16/b"].target_raw)[0] == "ITO/s114/ss6"
    assert F.target_candidates(d["29"].target_raw)[0] == "ITO/s169/ss1"
    assert F.target_candidates(d["1/a"].target_raw) == ["ITO/s2/ss1A", "ITO/s2"]
    assert F.target_candidates(d["45/a/i/A"].target_raw)[:2] == ["ITO/sch2/pI/cl57", "ITO/sch2/pI"]


def make_db(tmp_path):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("FA2026", "ITO2001"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    pages = F.pages_from_dump(FIXTURE.read_text(encoding="utf-8"))
    pages = [(2, "528", "1. Short title and commencement.—(2) It shall, unless otherwise provided, come into force on "
                        "the first day of July, 2026.")] + pages + [(63, "589", "6.   Amendments of the Federal Excise Act")]
    for p, pp, t in pages:
        conn.execute("INSERT INTO page VALUES ('FA2026', ?, ?, 'detected', 'text_layer', ?, 'h', ?, 612, 792)", (p, pp, t, len(t)))
    provs = {
        "ITO/s8": "Tax on certain payments under sections 5, 6, 7, 7B and 7E", "ITO/s8/ss1": "sections 5, 6, 7 and 7E",
        "ITO/s114": "Return of income", "ITO/s114/ss2A": "old text", "ITO/s114/ss6": "the person discovers any omission therein",
        "ITO/s114/ss6A": "x", "ITO/s169": "Tax collected or deducted as a final tax",
        "ITO/s169/ss1": "under sections 148, 151, 152, 154, 154A, 156, 156A",
        "ITO/sch1": "", "ITO/sch1/pI": "", "ITO/sch1/pI/divI": "Rates of Tax for Individuals",
        "ITO/sch1/pI/divI/cl2": "the rates specified in the Table",
    }
    for pid, text in provs.items():
        conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                     "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, 'ITO2001', 'section', '0', ?, '', ?, ?, 'in_force', 1, 1, 0, 0, 't', 'x')", (pid, pid, text, text))
    conn.commit()
    checks = tmp_path / "checks"
    checks.mkdir()
    (checks / "scope_salaried.csv").write_text("prov_id,why\nITO/s114,x\nITO/s169,x\nITO/sch1/pI/divI,x\n", encoding="utf-8")
    (checks / "slab_salaried_ITO2001.csv").write_text((BUILD / "checks" / "slab_salaried_ITO2001.csv").read_text(encoding="utf-8"),
                                                      encoding="utf-8")
    return path, checks


def run(path, checks):
    proc = subprocess.run([sys.executable, str(BUILD / "03_amendments.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    block = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("--- issues ---")[0]
    return proc, json.loads(block)


def test_stage_attaches_and_checks_the_slab_table(tmp_path):
    path, checks = make_db(tmp_path)
    proc, s = run(path, checks)
    assert s["top_level_items"] == 45 and s["instructions"] == 121
    assert s["slab_table_check"].startswith("FA2026/s5/44/a/i matches the 8 signed TY2027 rows")
    assert proc.returncode == 0, proc.stdout                      # the scope instructions resolve and their old words exist
    scope = "\n".join(s["salaried_scope_instructions"])
    assert "FA2026/s5/44/a/i -> ITO/sch1/pI/divI/cl2 (substituted)" in scope and "NEEDS" not in scope
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM amendment WHERE doc_id = 'FA2026'").fetchone()[0] == 121
    assert conn.execute("SELECT effective_tax_year FROM amendment WHERE amend_id = 'FA2026/s5/6/b'").fetchone()[0] == 2027


def test_a_changed_slab_row_is_caught(tmp_path):
    path, checks = make_db(tmp_path)
    f = checks / "slab_salaried_ITO2001.csv"
    f.write_text(f.read_text(encoding="utf-8").replace("2027,4,2200000,3200000,116000,20", "2027,4,2200000,3200000,116000,21"),
                 encoding="utf-8")
    proc, s = run(path, checks)
    assert proc.returncode == 1 and s["slab_table_check"] == "MISMATCH"


def test_division_iib_table_is_not_the_salaried_table_and_old_words_ignore_punctuation():
    import importlib.util
    spec = importlib.util.spec_from_file_location("s3b", BUILD / "03_amendments.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.comparable(", a non-banking finance company,") in m.comparable("(b) a bank, a non- banking finance company, or")
    assert m.comparable("one") not in m.comparable("for every bonus")          # whole words only


def test_last_page_items_46_to_48():
    pages = F.pages_from_dump(FIXTURE.read_text(encoding="utf-8")) + \
        F.pages_from_dump((BUILD / "tests" / "fixtures" / "fa2026_p63.txt").read_text(encoding="utf-8"))
    tops, ins, problems = F.parse_section(F.section_lines(pages, START, END))
    d = by_id(ins)
    assert [t.marker for t in tops][-3:] == ["46", "47", "48"] and len(tops) == 48
    assert d["47/a"].action == "omitted" and d["47/b/i"].new_text.startswith("(aa) tax deducted under section 151B")
    assert not any("47 has sub-items" in p for p in problems)
    assert (d["45/c/vii"].old_words, d["45/c/vii"].new_text) == ("one", "two")


def test_a_reviewed_finding_needs_a_name(tmp_path):
    path, checks = make_db(tmp_path)
    conn = db.connect(path)
    conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, start_page, "
                 "end_page, start_line, end_line, parse_rule, text_sha256) VALUES ('ITO/s4AB', 'ITO2001', 'section', '4AB', "
                 "'0004AB', '', ?, ?, 'in_force', 34, 34, 0, 0, 't', 'x')",
                 ("(4AB) a surcharge ... (4AB) ... where the taxable income exceeds rupees ten million in a tax year",) * 2)
    conn.commit()
    conn.close()
    with open(checks / "scope_salaried.csv", "a", encoding="utf-8") as fh:
        fh.write("ITO/s4AB,x\n")
    f = checks / "amendment_verdicts_FA2026.csv"
    f.write_text("amend_id,issue,verdict,checked_by,checked_on,note\nFA2026/s5/2/b,old_words_not_found,target_correct,,,n\n",
                 encoding="utf-8")
    proc, s = run(path, checks)
    assert proc.returncode == 1 and s["issues"].get("ERROR old_words_not_found") == 1     # unsigned: counts for nothing
    f.write_text("amend_id,issue,verdict,checked_by,checked_on,note\nFA2026/s5/2/b,old_words_not_found,target_correct,Tester,"
                 "2026-11-25,n\n", encoding="utf-8")
    proc, s = run(path, checks)
    assert "ERROR old_words_not_found" not in s["issues"] and proc.returncode == 0, s["issues"]
    assert "FA2026/s5/2/b -> ITO/s4AB (substituted)" in "\n".join(s["salaried_scope_instructions"])
