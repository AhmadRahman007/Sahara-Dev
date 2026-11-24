"""Rules 2002 profile (prefix ITR), built from the layouts of RULES2002 pdf pp.13, 17, 129, 420, 432 (run 21 dump).
The Ordinance profile must be unchanged; the Ordinance-shaped tests in test_02_parse.py cover that."""

import importlib.util
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import parse_lib as P  # noqa: E402

H = 792.0  # letter page


def L(page, idx, text, y, size=9.5, bold=False):
    return P.Line(page=page, idx=idx, text=text, y0=y, y1=y + size, x0=126.0, size=size, bold=bold)


def stage1():
    spec = importlib.util.spec_from_file_location("stage1", BUILD / "01_extract_pages.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_printed_page_found_in_rules_footer():
    s1 = stage1()
    span = lambda t, y: dict(text=t, y0=y, y1=y + 11, flags=0)
    # "Income Tax Rules, 2002 38" at y=682.6 on a letter page: outside the 10% band, inside the 15% fallback
    assert s1.find_printed_page([span("Income Tax Rules, 2002 38", 682.6)], H) == "38"
    assert s1.find_printed_page([span("Income Tax Rules, 2002", 682.6), span("38", 682.6)], H) == "38"
    assert s1.find_printed_page([span("420", 683.8)], H) == "420"
    assert s1.find_printed_page([span("Income Tax Rules, 2002   i", 682.6)], H) == "i"
    # the Ordinance layout (number inside the 10% band) is found exactly as before
    assert s1.find_printed_page([span("1", 650.0), span("46", 740.0)], H) == "46"


def test_rules_footer_header_and_footnotes_are_classified():
    lines = [
        L(17, 0, "CHAPTER - II DETERMINATION OF INCOME - HEADS OF INCOME", 99.3, 11.0, True),
        L(17, 1, "PART-II : INCOME FROM BUSINESS", 126.4, 10.0, True),
        L(17, 2, "10. Entertainment expenditure.-", 154.5, bold=True),
        L(17, 3, "(1) For the purpose of clause (d) of section 21,", 176.4),
        L(17, 4, "1  Clause \"(f)\" omitted by SRO 392(I)/2009, dated May 19, 2009.", 656.9, 8.0),
        L(17, 5, "Income Tax Rules, 2002 5", 682.6, 11.0, True),
    ]
    header, (verdict, _) = P.classify_page(lines, H, "5", 9.5, False, P.profile_for("ITR"))
    assert header and header.startswith("CHAPTER - II")
    assert [l.zone for l in lines] == ["header", "body", "body", "body", "footnote", "page_number"]
    assert verdict == "agree"   # the footer is no longer read as part of the footnote block


def test_ordinance_profile_does_not_take_rules_headers():
    lines = [L(17, 0, "CHAPTER - II DETERMINATION OF INCOME - HEADS OF INCOME", 99.3, 11.0, True),
             L(17, 1, "body text", 150.0)]
    header, _ = P.classify_page(lines, H, None, 9.5, False, P.profile_for("ITO"))
    assert header is None and lines[0].zone == "body"


def body_lines():
    rows = [
        (13, "CHAPTER - I", 13.0, True), (13, "1. Short title and commencement.-", 9.5, True),
        (13, "(1) These rules may be called the Income Tax Rules, 2002.", 9.5, False),
        (17, "CHAPTER - II", 13.0, True), (17, "DETERMINATION OF INCOME", 11.0, True),
        (17, "PART-II : INCOME FROM BUSINESS", 10.0, True),
        (17, "10. Entertainment expenditure.-", 9.5, True), (17, "(1) For the purpose of clause (d).", 9.5, False),
        (18, "12. Agricultural produce.-", 9.5, True), (18, "(1) This rule applies.", 9.5, False),
        (420, "{{fn:1}}[PART-IX OF THE FIRST SCHEDULE", 11.5, True), (420, "FORM OF E-ENROLMENT", 11.5, True),
        (420, "Name ______", 9.5, False),
        (432, "PART-II OF THE SECOND SCHEDULE", 9.6, True), (432, "Return form text", 9.5, False),
    ]
    by_page = {}
    for i, (pg, t, size, bold) in enumerate(rows):
        by_page.setdefault(pg, []).append(L(pg, i, t, 100.0 + i, size, bold))
    return by_page


def test_rules_structure_chapters_parts_and_schedules():
    res = P.parse_structure(body_lines(), "ITR", [P.Footnote(page=18, marker="1", text="Rule 11 omitted by SRO 1/2009.")])
    ids = {p.prov_id: p for p in res.provisions}
    assert {"ITR/chI", "ITR/chII", "ITR/chII/pII", "ITR/s1", "ITR/s10", "ITR/s12"} <= set(ids)
    assert ids["ITR/chII"].heading == "DETERMINATION OF INCOME"
    assert ids["ITR/chII/pII"].heading == "INCOME FROM BUSINESS"
    # the last rule ends where the First Schedule begins
    assert "ITR/sch1" in ids and "ITR/sch1/pIX" in ids and "ITR/sch2/pII" in ids
    assert ids["ITR/s12"].end_page == 18
    assert ids["ITR/sch1/pIX"].heading == "FORM OF E-ENROLMENT"
    assert ids["ITR/sch2/pII"].parent_id == "ITR/sch2"


def test_rule_gaps_are_explained_by_rule_omission_notes():
    res = P.parse_structure(body_lines(), "ITR", [])
    note = P.Footnote(page=18, marker="1", text="Rule 11 omitted by SRO 392(I)/2009.")
    gaps = [i for i in P.check_gaps(res.provisions, [note], "rule") if i.code == "section_gap"]
    assert [g.object_id for g in gaps] == [f"s{n}" for n in range(2, 10)]          # 11 explained, 2-9 not
    gaps_as_sections = [i for i in P.check_gaps(res.provisions, [note], "section") if i.code == "section_gap"]
    assert "s11" in [g.object_id for g in gaps_as_sections]                        # the Ordinance wording does not


def test_schedule_header_must_match_body():
    res = P.parse_structure(body_lines(), "ITR", [])
    ok = P.check_running_header(res.provisions, {420: "PART-IX FIRST SCHEDULE", 432: "PART-II SECOND SCHEDULE"})
    assert not [i for i in ok if i.code == "header_schedule_mismatch"]
    bad = P.check_running_header(res.provisions, {18: "PART-I FIRST SCHEDULE"})
    assert [i.page for i in bad if i.code == "header_schedule_mismatch"] == [18]


def test_stage2_runs_end_to_end_with_the_rules_profile(tmp_path):
    """Runs 25/26 crashed after parsing (zone CHECK, then a missing verdict for front pages): run the whole of
    stage 2 with --prefix ITR on the generated document, whose unnumbered cover page becomes front matter."""
    import json
    import sqlite3
    import subprocess
    sys.path.insert(0, str(BUILD / "tests"))
    from test_02_parse import make_pdf, write_checks
    pdf, db_path = tmp_path / "doc.pdf", tmp_path / "t.db"
    make_pdf(pdf)
    one = subprocess.run([sys.executable, str(BUILD / "01_extract_pages.py"), "--pdf", str(pdf), "--doc-id", "TEST",
                          "--title", "T", "--db", str(db_path)], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert one.returncode == 0, one.stdout + one.stderr
    checks = write_checks(tmp_path / "checks")
    two = subprocess.run([sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(db_path),
                          "--checks-dir", str(checks), "--prefix", "ITR"], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert "Traceback" not in two.stderr, two.stderr
    block = two.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    summary = json.loads(block[:block.index("\n}") + 2])
    assert summary["footnote_zone_verdicts"].get("front") == 1
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM line WHERE zone = 'front' AND pdf_page = 1").fetchone()[0] > 0
    assert conn.execute("SELECT COUNT(*) FROM provision WHERE prov_id = 'ITR/s1'").fetchone()[0] == 1


def test_three_line_running_header_is_one_header():
    # pdf p189: chapter number on the left, its title wrapped on the right, then the real chapter heading
    lines = [L(189, 0, "FURNISHING OF DOCUMENTS; SERVICE OF", 96.3, 11.0, True),
             L(189, 1, "CHAPTER - XI", 102.7, 11.0, True),
             L(189, 2, "DOCUMENTS; FORMS AND NOTICES", 108.9, 11.0, True),
             L(189, 3, "CHAPTER - XI", 129.7, 13.0, True),
             L(189, 4, "73. Furnishing of documents and returns etc.-", 183.4, 9.6, True)]
    header, _ = P.classify_page(lines, H, None, 9.5, False, P.profile_for("ITR"))
    assert header.startswith("CHAPTER - XI") and "FORMS AND NOTICES" in header
    assert [l.zone for l in lines] == ["header", "header", "header", "body", "body"]


def test_mixed_case_chapter_heading_with_its_title():
    by_page = {
        259: [L(259, 0, "CHAPTER - XIII", 130.0, 13.0, True), L(259, 1, "83. Something.-", 160.0, bold=True)],
        260: [L(260, 0, "{{fn:1}}[Chapter XIIIA", 126.1, 12.0), L(260, 1, "Record of Beneficial Owners", 140.2, 12.0, True),
              L(260, 2, "83A. Application of Chapter. – (1) The rules in this chapter apply.", 166.5, bold=True)],
    }
    ids = {p.prov_id: p for p in P.parse_structure(by_page, "ITR", []).provisions}
    assert ids["ITR/chXIIIA"].heading == "Record of Beneficial Owners"
    assert ids["ITR/s83A"].parent_id == "ITR/chXIIIA"
    # the Ordinance profile does not take a mixed-case "Chapter" line as a heading
    assert "ITO/chXIIIA" not in {p.prov_id for p in P.parse_structure(by_page, "ITO", []).provisions}


def test_table_of_contents_confirms_gaps_and_finds_missed_rules():
    res = P.parse_structure(body_lines(), "ITR", [])          # rules 1, 10, 12 parsed
    front = [L(3, 0, "1. Short title and commencement 1", 100), L(3, 1, "10. Entertainment expenditure 5", 110),
             L(3, 2, "11. Agricultural produce 5", 120), L(3, 3, "12. Something else 6", 130)]
    gaps = P.check_gaps(res.provisions, [], "rule")           # 2-9 and 11 missing, no omission notes
    issues = P.check_toc(res.provisions, front, gaps)
    assert [i.object_id for i in issues if i.code == "toc_rule_not_parsed"] == ["s11"]
    assert {g.object_id for g in gaps if g.code == "gap_matches_toc"} == {f"s{n}" for n in range(2, 10)}
    assert [g.object_id for g in gaps if g.code == "section_gap"] == ["s11"]   # listed in the contents: still a gap
    assert P.check_toc(res.provisions, [], gaps) == []                          # no contents (Ordinance): no check


def test_incompletely_read_contents_confirms_nothing():
    res = P.parse_structure(body_lines(), "ITR", [])           # rules 1, 10, 12
    front = [L(3, 0, "12. Something else 6", 130)]             # the reader found only one entry
    gaps = P.check_gaps(res.provisions, [], "rule")
    issues = P.check_toc(res.provisions, front, gaps)
    assert not [g for g in gaps if g.code == "gap_matches_toc"]
    assert [i.severity for i in issues if i.code == "toc_compared"] == ["WARN"]
    assert not [i for i in issues if i.code in ("toc_rule_not_parsed", "rule_not_in_toc")]   # no per-rule noise


def test_untitled_bold_rule_is_a_heading_in_the_rules_only():
    by_page = {
        130: [L(130, 0, "29. Books of account.-", 120.0, bold=True), L(130, 1, "(1) Every person shall keep books.", 140.0),
              L(130, 2, "30. In particular, and without prejudice to the generality of rule 29, every taxpayer", 160.0, bold=True),
              L(130, 3, "shall issue and maintain the following minimum books of account", 172.0),
              L(130, 4, "31. Every taxpayer deriving income from salary shall keep records", 190.0, bold=True)],
    }
    ids = {p.prov_id for p in P.parse_structure(by_page, "ITR", []).provisions}
    assert {"ITR/s29", "ITR/s30", "ITR/s31"} <= ids
    assert "ITO/s30" not in {p.prov_id for p in P.parse_structure(by_page, "ITO", []).provisions}


def P15_16():
    def l(pg, i, t, y, bold=False, x=126.0):
        line = L(pg, i, t, y, 9.5, bold)
        line.x0 = x
        return line
    return {
        15: [l(15, 0, "{{fn:1}}[PART-l: SALARY", 175.8, x=262.2),
             l(15, 1, "3. Valuation of perquisites, allowances and benefits.-", 198.2, True),
             l(15, 2, "4. Valuation of accommodation.-", 274.7, True),
             l(15, 3, "5. Valuation of conveyance.-", 449.5, True),
             l(15, 4, "(i) Partly for personal 5% of:", 504.1, x=167.4)],
        16: [l(16, 0, "6. For the purpose of this part, \"employee\" includes a director of a company.", 195.9),
             l(16, 1, "7. These rules shall be applicable for the salary income received after thirtieth", 217.8),
             l(16, 2, "of June, 2006.]", 228.7)],
        17: [l(17, 0, "PART-II : INCOME FROM BUSINESS", 126.4, True, x=220.5),
             l(17, 1, "10. Entertainment expenditure.-", 154.5, True),
             l(17, 2, "1. a numbered list item at the heading margin", 300.0)],
    }


def test_plain_untitled_rules_fill_a_gap_only():
    res = P.parse_structure(P15_16(), "ITR", [])
    secs = [p.prov_id for p in res.provisions if p.kind == "section"]
    assert secs == ["ITR/s3", "ITR/s4", "ITR/s5", "ITR/s6", "ITR/s7", "ITR/s10"]     # "1." after rule 10 is not a rule
    notes = [P.Footnote(page=16, marker="1", text="Rule “8” omitted due to substitution of “Part-I” vide SRO 668(I)/2006."),
             P.Footnote(page=16, marker="2", text="Rule “9” omitted due to substitution of “Part-I” vide SRO 668(I)/2006.")]
    assert not [g for g in P.check_gaps(res.provisions, notes, "rule") if g.code == "section_gap"]
    assert "ITO/s6" not in {p.prov_id for p in P.parse_structure(P15_16(), "ITO", []).provisions}


def test_verb_first_rule_omission_and_omitted_part():
    by_page = {187: [L(187, 0, "45. Statement of tax deducted under the Sixth Schedule.-", 221.7, bold=True)],
               188: [L(188, 0, "67. Application of Chapter.-", 189.6, bold=True)]}
    res = P.parse_structure(by_page, "ITR", [])
    notes = [P.Footnote(page=187, marker="2", text="Omitted “rule 46” due to substitution by S.R.O. 651(I)/2004."),
             P.Footnote(page=187, marker="3", text="Part III omitted by SRO 641(I)/2005, dated 27th June, 2005.")]
    gaps = P.check_gaps(res.provisions, notes, "rule")
    assert not [g for g in gaps if g.code == "section_gap"]
    assert len([g for g in gaps if g.code == "gap_explained_by_omitted_part"]) == 20           # rules 47-66
    assert len([g for g in P.check_gaps(res.provisions, notes, "section") if g.code == "section_gap"]) == 21  # Ordinance wording


def test_loose_titles_of_bold_rules():
    by_page = {153: [L(153, 0, "33B. Obligations.- (1) A person shall integrate.", 120.0, bold=True),
                     L(153, 1, "33C. Accreditation of points of sales (POS) systems.− (1) A vendor, who", 140.0, bold=True),
                     L(153, 2, "wishes to be accredited shall apply to the Board in the form", 150.0),
                     L(153, 3, "specified by it and shall be accredited within thirty days", 160.0),
                     L(153, 4, "33D. Record, access and examination.- (1) The Board may access.", 180.0, bold=True)],
               205: [L(205, 0, "76M. Uploading Manual Orders/letters Received: The Commissioner Inland", 120.0, bold=True),
                     L(205, 1, "76N. Electronic Order: The order passed electronically on Iris web portal", 140.0, bold=True)],
               327: [L(327, 0, "199. The sum under rule 198, shall be calculated on the scale fixed by", 120.0, bold=True)]}
    ids = {p.prov_id: p.heading for p in P.parse_structure(by_page, "ITR", []).provisions if p.kind == "section"}
    assert ids["ITR/s33C"] == "Accreditation of points of sales (POS) systems"
    assert ids["ITR/s76M"] == "Uploading Manual Orders/letters Received" and ids["ITR/s76N"] == "Electronic Order"
    assert ids["ITR/s199"] == ""                                   # a sentence, not a title


def test_detached_markers_keep_the_rule_in_the_body():
    # pdf p27: tiny "1" on its own line above "[13J. Exchange of information.-", then the page's footnotes
    lines = [L(27, 0, "CHAPTER - II DETERMINATION OF INCOME - HEADS OF INCOME", 99.3, 11.0, True),
             L(27, 1, "13I. Maintenance of records.-", 181.8, bold=True),
             L(27, 2, "(f) record of funds withdrawn from the investors brokerage account.", 507.2),
             L(27, 3, "1", 540.8, 6.1, True),
             L(27, 4, "[13J. Exchange of information.-", 545.7, 9.6, True),
             L(27, 5, "Information regarding member, broker, investor shall be obtained from NCCPL.]", 567.5, 9.6),
             L(27, 6, "1  Rule 13J substituted by SRO 1149(I)/2011, dated December 27, 2011.", 636.7, 8.0),
             L(27, 7, "2  The expression inserted by the SRO 1145(I)/2016 dated 7th December, 2016.", 647.6, 8.0),
             L(27, 8, "Income Tax Rules, 2002 15", 682.6, 11.0, True)]
    P.classify_page(lines, H, "15", 9.5, False, P.profile_for("ITR"))
    assert lines[4].zone == "body" and lines[4].text.startswith("{{fn:1}}[13J.")
    assert lines[5].zone == "body" and lines[6].zone == "footnote"
    # p245: "1 [78K. Record keeping ..." on one line
    l245 = [L(245, 0, "1 [78K. Record keeping for due diligence procedures.– Reporting", 122.8, 9.5, True)]
    P.classify_page(l245, H, None, 9.5, False, P.profile_for("ITR"))
    assert l245[0].text.startswith("{{fn:1}}[78K.")
    # the Ordinance profile leaves both alone
    o = [L(27, 0, "1  [13J. something", 122.8)]
    P.classify_page(o, H, None, 9.5, False, P.profile_for("ITO"))
    assert o[0].text == "1  [13J. something"


def test_bracket_closed_before_the_full_stop():
    by_page = {102: [L(102, 0, "19C. Certificate for tax sparing credit.-", 120.0, bold=True)],
               105: [L(105, 0, "{{fn:2}}[19D]. Application for initiation of Mutual Agreement Procedure (MAP).-", 487.0, 9.6, True)],
               106: [L(106, 0, "{{fn:1}}[19E]. Action by the Competent Authority of Pakistan on an application", 504.3, 9.6, True),
                     L(106, 1, "received through the Competent Authority of a treaty partner", 515.5, 9.6, True),
                     L(106, 2, "country.-", 526.5, 9.6, True)],
               114: [L(114, 0, "{{fn:1}}[19H. Application of this rule: - (1) This rule applies", 497.3, 9.6)]}
    ids = {p.prov_id: p.heading for p in P.parse_structure(by_page, "ITR", []).provisions if p.kind == "section"}
    assert ids["ITR/s19D"] == "Application for initiation of Mutual Agreement Procedure (MAP)"
    assert ids["ITR/s19E"].startswith("Action by the Competent Authority")
    assert "ITO/s19D" not in {p.prov_id for p in P.parse_structure(by_page, "ITO", []).provisions}


def test_mixed_case_schedule_part_only_in_bold_inside_the_schedules():
    by_page = {
        188: [L(188, 0, "68. Amended assessment notice.-", 244.2, 9.6, True),
              L(188, 1, "Part III of the First Schedule", 287.9, 9.6)],          # text of rule 68, not bold
        406: [L(406, 0, "PART-II OF THE FIRST SCHEDULE", 126.4, 10.0, True), L(406, 1, "FORM", 140.0, 10.0, True)],
        407: [L(407, 0, "Part-III of the First Schedule", 137.9, 10.0, True), L(407, 1, "Government of Pakistan", 160.3)],
        409: [L(409, 0, "Part-IV of the First Schedule", 126.4, 10.2, True), L(409, 1, "Government of Pakistan", 148.8)],
    }
    ids = {p.prov_id: p for p in P.parse_structure(by_page, "ITR", []).provisions}
    assert {"ITR/sch1/pII", "ITR/sch1/pIII", "ITR/sch1/pIV"} <= set(ids)
    assert ids["ITR/s68"].end_page == 188            # rule 68 is not cut short by the plain mention
