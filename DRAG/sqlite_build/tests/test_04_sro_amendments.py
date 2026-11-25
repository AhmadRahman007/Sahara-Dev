"""Stage 4c: the Rules changes of SRO 17(I)/2026 and 879(I)/2026, read from their real OCR text."""

import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402
import fa_amend as F  # noqa: E402
import sro_amend as S  # noqa: E402

PAGES = json.loads((BUILD / "tests" / "fixtures" / "sro_pages.json").read_text(encoding="utf-8"))


def ins(doc):
    return S.instructions(doc, list(enumerate(PAGES[doc], start=1)))


def test_sro17_one_substitution_ocr_digits_fixed():
    out, problems = ins("SRO17_2026")
    assert problems == [] and len(out) == 1
    i = out[0]
    assert (i.amend_id, i.action, i.target_raw) == ("SRO17_2026/1", "substituted", "in rule 81B, for sub-rule (9)")
    assert F.target_candidates(i.target_raw, "ITR") == ["ITR/s81B/ss9", "ITR/s81B"]
    assert i.new_text.startswith("(9) In the case of a person on the active taxpayers' list")
    assert i.new_text.endswith("of the Ordinance.") and '"' not in i.new_text


def test_sro879_two_items():
    out, problems = ins("SRO879_2026")
    assert problems == []
    assert [(i.amend_id, i.action, i.target_raw) for i in out] == [
        ("SRO879_2026/1", "substituted", "in rule 80B, in sub-rule (1), for clause (a)"),
        ("SRO879_2026/2", "added", "in rule 80B, after sub-rule (5)")]
    assert out[0].new_text == "(a) number of CNIC, NICOP, POC or foreign passport"
    assert out[1].new_text.startswith("(6) Notwithstanding") and out[1].new_text.endswith("Percentageofshare.")


def test_drafts_and_standalone_give_no_instruction():
    assert ins("SRO1166_2026")[0] == [] and ins("SRO545_2026")[0] == []
    assert S.fix_digits("8lB") == "81B" and S.fix_digits("l8lA") == "181A"


def make_db(tmp_path, kind_879="final"):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("RULES2002", "SRO17_2026", "SRO879_2026", "SRO545_2026"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    for d in ("SRO17_2026", "SRO879_2026", "SRO545_2026"):
        for n, t in enumerate(PAGES[d], start=1):
            conn.execute("INSERT INTO page VALUES (?, ?, NULL, 'missing', 'text_layer', ?, 'h', ?, 612, 792)", (d, n, t, len(t)))
    for pid in ("ITR/s80B", "ITR/s80B/ss1", "ITR/s80B/ss5", "ITR/s81B"):           # no ITR/s81B/ss9: falls back to the rule
        conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                     "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, 'RULES2002', 'section', '0', ?, '', 't', 't', 'in_force', 1, 1, 0, 0, 't', 'x')", (pid, pid))
    for doc, no, kind, date in (("SRO17_2026", "17(I)/2026", "final", "2026-01-08"), ("SRO879_2026", "879(I)/2026", kind_879, "2026-05-20"),
                                ("SRO545_2026", "545(I)/2026", "draft", "2026-04-01")):
        conn.execute("INSERT INTO sro VALUES (?, ?, ?, 'FBR', 's.237(1)', ?, 'Income Tax Rules 2002', '', '', '', '', ?, 0, 0.8, '', "
                     "'T', '2026-11-26')", (doc, no, date, kind, int(kind == "final")))
    conn.commit()
    return path


def run(path):
    proc = subprocess.run([sys.executable, str(BUILD / "04_sro_amendments.py"), "--db", str(path)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def test_load_attaches_three_changes_and_never_a_draft(tmp_path):
    path = make_db(tmp_path)
    rc, s = run(path)
    assert rc == 0 and s["loaded"] == 3, s
    assert s["sros_amending_rules"] == ["SRO17_2026", "SRO879_2026"]
    conn = db.connect(path)
    got = conn.execute("SELECT amend_id, target_prov_id, effective_from, needs_verification FROM amendment ORDER BY amend_id").fetchall()
    assert got == [("SRO17_2026/1", "ITR/s81B", "2026-01-08", 1), ("SRO879_2026/1", "ITR/s80B/ss1", "2026-05-20", 1),
                   ("SRO879_2026/2", "ITR/s80B/ss5", "2026-05-20", 1)]


def test_a_draft_sro_is_not_read(tmp_path):
    rc, s = run(make_db(tmp_path, kind_879="draft"))
    assert rc == 0 and s["sros_amending_rules"] == ["SRO17_2026"] and s["loaded"] == 1
