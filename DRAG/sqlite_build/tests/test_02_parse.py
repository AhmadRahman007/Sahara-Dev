"""Stage 2 tests on a generated Ordinance-like PDF: superscript footnote markers, 8pt footnotes, running
headers, an omitted section whose OLD text is quoted in a footnote, and a First Schedule.

The mutation tests break one thing at a time and check that the build fails loudly.
Run from DRAG/sqlite_build/:  python -m pytest -q tests
"""

import json
import sys as _sys
import sqlite3
import subprocess
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    import fitz

BUILD = Path(__file__).resolve().parents[1]

BODY = 'font-family: serif; font-size: 11pt; margin: 0 0 6pt 0'
NOTE = 'font-family: serif; font-size: 8pt; margin: 0'


def page(doc, header, body_html, notes_html, number):
    p = doc.new_page()
    w, h = p.rect.width, p.rect.height
    if header:
        p.insert_htmlbox(fitz.Rect(72, 30, w - 72, 50), f'<p style="font-size:9pt">{header}</p>')
    p.insert_htmlbox(fitz.Rect(72, 80, w - 72, h - 280), "".join(f'<p style="{BODY}">{x}</p>' for x in body_html))
    if notes_html:
        # ">" indents an entry, like the rows of an old table quoted inside a footnote; "!" prints it in
        # body-size type, like the closing ]” of a quote or a quoted table row on pp. 491, 497, 510, 511
        def note(x):
            style = NOTE
            if x.startswith("!"):
                x, style = x[1:], style.replace("8pt", "11pt")
            if x.startswith(">"):
                x, style = x[1:], style + "; margin-left: 30pt"
            return f'<p style="{style}">{x}</p>'
        p.insert_htmlbox(fitz.Rect(72, h - 260, w - 72, h - 62), "".join(note(x) for x in notes_html))
    if number:
        p.insert_htmlbox(fitz.Rect(w / 2 - 20, h - 50, w / 2 + 20, h - 35), f'<p style="font-size:10pt">{number}</p>')


def make_pdf(path: Path, drop_heading_6=False, drop_footnote=False, wrong_header=False, unindented_quote=False,
             notes_as_body=False) -> None:
    doc = fitz.open()
    page(doc, None, ['<b>INCOME TAX ORDINANCE, 2001</b>', 'AMENDED UPTO 31st JULY, 2025'], [], None)
    page(doc, "Chapter I – Preliminary______________",
         ['CHAPTER I', 'PRELIMINARY',
          '<b>1. Short title, extent and commencement.</b>—(1) This Ordinance may be called the Income Tax Ordinance, 2001.',
          '(2) It extends to the whole of Pakistan.',
          '<b>2. Definitions.</b>—In this Ordinance, unless there is anything repugnant in the subject or context,—',
          '<sup>1</sup>[(1A) “active taxpayer” means a taxpayer on the list;]'],
         ['<sup>1</sup>Clause (1A) inserted by the Finance Act, 2016.'], 1)
    page(doc, "Chapter I – Preliminary______________",
         ['<b>3. Ordinance to override other laws.</b>—The provisions of this Ordinance shall apply notwithstanding anything.',
          'CHAPTER II', 'CHARGE OF TAX',
          '<b>4. Tax on taxable income.</b>—(1) Subject to this Ordinance, income tax shall be imposed for each tax year.',
          '(2) The tax shall be computed by applying the rates in the <sup>1</sup>[First Schedule].',
          '<sup>2</sup>[ ]'],
         (['<sup>1</sup>The words “First Schedule” substituted by the Finance Act, 2019.'] if not drop_footnote else []) +
         ['<sup>2</sup> Section “5” omitted through Finance Act, 2006. The omitted section read as follows:',
          '“5. Old heading of the omitted section.—(1) This old text must never become a section.”'], 2)
    heading6 = '<b>6. Tax on dividends.</b>—(1) A tax shall be imposed on dividends received.' if not drop_heading_6 else \
        'Tax on dividends shall also be imposed on dividends received.'
    page(doc, "Chapter III – Tax on Taxable Income____" if wrong_header else "Chapter II – Charge of Tax______________",
         [heading6,
          '<b>7. Salary.</b>—(1) Any salary received by an employee in a tax year shall be chargeable to tax.',
          '(2) Salary is any amount received by an employee from any employment.',
          '(3) Salary is received when it is actually received.'],
         [], 3)
    if unindented_quote:
        page_ = lambda d, h, b, n, num: page(d, h, b, [x.replace(">", "", 1) for x in n], num)
    elif notes_as_body:
        page_ = lambda d, h, b, n, num: page(d, h, b, ["!" + x.lstrip("!") for x in n], num)
    else:
        page_ = page
    page_(doc, "First Schedule – Part I ____________",
         ['THE FIRST SCHEDULE', 'PART I', 'RATES OF TAX',
          '<sup>1</sup>[Division I', '[Rates of Tax for Individuals and Association of Persons]',
          '(1) Subject to clause (2), the rates of tax for every individual except a salaried individual are in the Table.]',
          '<sup>2</sup>[(2) Salaried individuals pay at the rates in the Table.]', 'Division II', '[Rates of Tax for Companies]',
          '(1) The rate of tax imposed on the taxable income of a company shall be 29%.'],
         ['<sup>1</sup> Division I substituted by the Finance Act, 2019. The substituted Division I read as follows:',
          '><sup>1</sup> [(1) The rates of tax on the taxable income of every individual,',
          '><sup>1</sup> Where the taxable income does not exceed Rs. 400,000 0%',
          '><sup>2</sup> Where the taxable income exceeds Rs. 400,000 Rs. 1,000',
          '><sup>3</sup> Where the taxable income exceeds Rs. 800,000 Rs. 2,000',
          '!><sup>4</sup> Where the taxable income exceeds Rs. 1,200,000 5% of the amount exceeding Rs. 1,200,000',
          '!>]”',
          '<sup>2</sup> Clause (2) inserted by the Finance Act, 2024.'], 4)
    doc.save(path)


def write_checks(dir_: Path, golden_extra: str = "") -> Path:
    dir_.mkdir(exist_ok=True)
    (dir_ / "scope_salaried.csv").write_text("prov_id,why\nITO/s4,test\nITO/s7,test\nITO/sch1/pI/divI,test\n", encoding="utf-8")
    (dir_ / "golden_TEST.csv").write_text("prov_id,heading\nITO/s1,Short title extent and commencement\nITO/s7,Salary\n" + golden_extra,
                                          encoding="utf-8")
    return dir_


def build(tmp_path: Path, golden_extra: str = "", **variant):
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf, **variant)
    db_path = tmp_path / "t.db"
    one = subprocess.run([sys.executable, str(BUILD / "01_extract_pages.py"), "--pdf", str(pdf), "--doc-id", "TEST", "--title", "T",
                          "--db", str(db_path)], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert one.returncode == 0, one.stdout + one.stderr
    checks = write_checks(tmp_path / "checks", golden_extra)
    two = subprocess.run([sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(db_path),
                          "--checks-dir", str(checks), "--sample", "ITO/s7"], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    block = two.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    summary = json.loads(block[:block.index("\n}") + 2])
    return two, summary, sqlite3.connect(db_path)


def codes(summary, severity="ERROR"):
    return {i["code"] for i in summary["issues"] if i["severity"] == severity}


def test_clean_document_passes(tmp_path):
    proc, s, conn = build(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    secs = [r[0] for r in conn.execute("SELECT prov_id FROM provision WHERE kind = 'section' ORDER BY start_line")]
    assert secs == ["ITO/s1", "ITO/s2", "ITO/s3", "ITO/s4", "ITO/s6", "ITO/s7"]
    # the old section 5 quoted inside a footnote is NOT a section, and its omission explains the gap
    assert "ITO/s5" not in secs
    parents = dict(conn.execute("SELECT prov_id, parent_id FROM provision"))
    assert parents["ITO/s7"] == "ITO/chII" and parents["ITO/s1"] == "ITO/chI" and parents["ITO/sch1/pI"] == "ITO/sch1"
    # First Schedule Part I is split into Divisions, and Divisions into clauses
    assert parents["ITO/sch1/pI/divI"] == "ITO/sch1/pI" and parents["ITO/sch1/pI/divII"] == "ITO/sch1/pI"
    assert parents["ITO/sch1/pI/divI/cl2"] == "ITO/sch1/pI/divI"
    heading = conn.execute("SELECT heading FROM provision WHERE prov_id = 'ITO/sch1/pI/divI'").fetchone()[0]
    assert heading == "Rates of Tax for Individuals and Association of Persons"
    assert "Salaried" in conn.execute("SELECT text FROM provision WHERE prov_id = 'ITO/sch1/pI/divI/cl2'").fetchone()[0]
    assert [r[0] for r in conn.execute("SELECT number FROM provision WHERE parent_id = 'ITO/s7' ORDER BY start_line")] == ["1", "2", "3"]
    # the old Division I table in the footnote is footnote text, not schedule text
    # the old table quoted in footnote 1, including its body-size row and the closing ]”, is not law text
    law = " ".join(r[0] for r in conn.execute("SELECT text FROM provision WHERE prov_id LIKE 'ITO/sch1%'"))
    assert "400,000" not in law and "1,200,000" not in law and "read as follows" not in law and "Division I" in law
    # the quoted old table's row numbers and nested marker stay inside footnote 1; footnote 2 is the next real one
    p5 = conn.execute("SELECT marker, text FROM footnote WHERE pdf_page = 5 ORDER BY marker").fetchall()
    assert [m for m, _ in p5] == ["1", "2"], p5
    assert "400,000" in p5[0][1] and "1,200,000" in p5[0][1] and "Clause (2)" in p5[1][1]
    # footnotes: linked to their provision, with action and instrument
    fn = conn.execute("SELECT prov_id, action, by_instrument FROM footnote WHERE pdf_page = 3 AND marker = '1'").fetchone()
    assert fn == ("ITO/s4", "substituted", "Finance Act, 2019")
    assert s["markers_without_footnote"] == 0 and s["footnotes_without_marker"] == 0
    # every body line has an owner; header and page number are not body
    assert conn.execute("SELECT COUNT(*) FROM line WHERE zone = 'body' AND owner IS NULL").fetchone()[0] == 0
    zones = dict(conn.execute("SELECT zone, COUNT(*) FROM line GROUP BY zone"))
    assert zones["header"] == 4 and zones["page_number"] == 4
    assert s["counts"]["chapter"] == 2 and s["counts"]["schedule"] == 1


def test_missed_heading_fails(tmp_path):
    proc, s, _ = build(tmp_path, drop_heading_6=True)
    assert proc.returncode == 1
    assert "section_gap" in codes(s)          # s.6 missing between s.4 and s.7, no omission footnote


def test_missing_footnote_fails(tmp_path):
    proc, s, _ = build(tmp_path, drop_footnote=True)
    assert proc.returncode == 1
    assert "marker_without_footnote" in codes(s)


def test_running_header_mismatch_fails(tmp_path):
    proc, s, _ = build(tmp_path, wrong_header=True)
    assert proc.returncode == 1
    assert "header_chapter_mismatch" in codes(s)


def test_golden_heading_mismatch_fails(tmp_path):
    proc, s, _ = build(tmp_path, golden_extra="ITO/s6,Tax on interest\n")
    assert proc.returncode == 1
    assert "golden_heading" in codes(s)


def test_reviewed_inventory_is_enforced(tmp_path):
    proc, s, conn = build(tmp_path)
    assert proc.returncode == 0
    draft = (tmp_path / "reports" / "inventory_draft_TEST.csv").read_text(encoding="utf-8").splitlines()
    reviewed = [draft[0]] + [r.replace(",,", ",Laiba,", 1) if r.count(",,") else r for r in draft[1:] if "ITO/s3," not in r]
    (tmp_path / "checks" / "inventory_TEST.csv").write_text("\n".join(reviewed) + "\n", encoding="utf-8")
    db_path = tmp_path / "t.db"
    again = subprocess.run([sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(db_path),
                            "--checks-dir", str(tmp_path / "checks")], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert again.returncode == 1 and "inventory_extra" in again.stdout     # s.3 parsed but not in the reviewed list


def test_quoted_table_rows_at_the_margin_fail_loudly(tmp_path):
    # if the old table's row numbers sat exactly where footnote numbers sit, they cannot be told apart:
    # the build must then fail on the pairing check rather than quietly pair them
    proc, s, _ = build(tmp_path, unindented_quote=True)
    assert proc.returncode == 1
    assert codes(s) & {"footnote_without_marker", "marker_without_footnote"}


def test_footnote_block_read_as_body_fails_loudly(tmp_path):
    # footnotes printed in body-size type cannot be told apart from law: the superseded-text check must fail
    proc, s, _ = build(tmp_path, notes_as_body=True)
    assert proc.returncode == 1
    assert "superseded_text_in_body" in codes(s)


def test_footnote_number_touching_its_text_is_a_footnote(tmp_path):
    # run 4 regression: "{{fn:1}}Clause (1A) inserted ..." (no space) must still open footnote 1
    proc, s, conn = build(tmp_path)
    assert proc.returncode == 0, proc.stdout
    assert conn.execute("SELECT text FROM footnote WHERE pdf_page = 2 AND marker = '1'").fetchone()[0].startswith("Clause (1A)")
    assert conn.execute("SELECT prov_id FROM footnote WHERE pdf_page = 3 AND marker = '1'").fetchone()[0] == "ITO/s4"


def _line(text, size, idx):
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    return P.Line(page=1, idx=idx, text=text, size=size, x0=72)


def test_zone_methods_agree_extend_or_disagree():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    body = [_line("12. Salary.—(1) Any salary received by an employee shall be chargeable.", 10, 0)]
    # agree: an ordinary footnote block
    rows = body + [_line("{{fn:1}}Inserted by the Finance Act, 2016.", 8, 1), _line("{{fn:2}}Substituted by the Finance Act, 2019.", 8, 2)]
    zone, verdict, _ = P.find_footnote_zone(rows, 10, False)
    assert verdict == "agree" and len(zone) == 2
    # only_B: the block ends in a body-size closing quote, which stops method A
    rows = body + [_line("{{fn:1}}Table substituted by the Finance Act, 2023. The substituted Table read as follows:", 8, 1),
                   _line("1. Where taxable income does not exceed Rs. 600,000 0%", 10, 2), _line("Rs. 600,000 but not exceeding Rs. 1,200,000", 10, 3)]
    zone, verdict, _ = P.find_footnote_zone(rows, 10, False)
    assert verdict == "only_B" and len(zone) == 3
    # disagree: a small-font block with no footnote 1 on a page that does not continue one (A finds it, B does not)
    rows = body + [_line("{{fn:2}}Omitted by the Finance Act, 2015.", 8, 1)]
    zone, verdict, detail = P.find_footnote_zone(rows, 10, False)
    assert verdict == "disagree" and len(zone) == 1 and "method A 1 text lines, method B 0 text lines" in detail


def test_footnote_count_drop_against_previous_run_fails(tmp_path):
    proc, s, _ = build(tmp_path)
    assert proc.returncode == 0
    pdf, db_path = tmp_path / "doc.pdf", tmp_path / "t.db"
    make_pdf(pdf, drop_footnote=True)                     # the same document, one footnote fewer on page 3
    one = subprocess.run([_sys.executable, str(BUILD / "01_extract_pages.py"), "--pdf", str(pdf), "--doc-id", "TEST", "--title", "T",
                          "--db", str(db_path), "--replace"], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert one.returncode == 0, one.stdout + one.stderr
    two = subprocess.run([_sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(db_path),
                          "--checks-dir", str(tmp_path / "checks")], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert two.returncode == 1
    assert "[footnote_count_dropped] p3" in two.stdout and '"footnote_regression_baseline": "run 2"' in two.stdout


def test_zone_methods_ignore_lines_without_text():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    # p235/p490 in run 7: on a page continuing a footnote, B's continuation step also takes a text-less "[ ]"
    # line above the continued text, which A stops before; the two agree on every line that has text
    rows = [_line("12. Salary.—(1) Any salary received by an employee shall be chargeable.", 10, 0),
            _line("[ ]", 10, 1),
            _line("continued text of the previous page's footnote", 8, 2),
            _line("{{fn:1}}Inserted by the Finance Act, 2016.", 8, 3),
            _line("{{fn:2}}Substituted by the Finance Act, 2019.", 8, 4)]
    zone, verdict, detail = P.find_footnote_zone(rows, 10, True)
    assert verdict == "agree" and "1 line(s) without text differ" in detail, (verdict, detail)
    assert [l.idx for l in zone] == [2, 3, 4]


def test_division_gaps_are_placed_and_explained():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    texts = ["THE FIRST SCHEDULE", "PART I", "Division I", "Rates for individuals.", "Division II", "Rates for companies.",
             "[DIVISION IV", "Rates for banks.", "Division VI", "Rates for others."]
    pages = {1: [P.Line(page=1, idx=i, text=t, size=10) for i, t in enumerate(texts[:6])],
             2: [P.Line(page=2, idx=i, text=t, size=10) for i, t in enumerate(texts[6:])]}
    note = P.Footnote(page=2, marker="1", text="“Division III” omitted by the Finance Act, 2013. The omitted Division read as follows")
    res = P.parse_structure(pages, "ITO", [note])
    found = {(i.code, i.object_id, i.page) for i in res.issues if i.code.startswith("division_gap")}
    # III is explained by the footnote; V is not; both are reported on the page where the gap is (2), not page 1
    assert ("division_gap_explained", "divIII", 2) in found and ("division_gap", "divV", 2) in found, found
    assert {p.prov_id for p in res.provisions if p.kind == "division"} == {"ITO/sch1/pI/divI", "ITO/sch1/pI/divII",
                                                                         "ITO/sch1/pI/divIV", "ITO/sch1/pI/divVI"}


def test_page_ending_in_a_closing_quote_continues_the_footnote():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    # p498: the rest of an old table quoted on the page before, ending in a body-size ”; method A finds nothing
    rows = [_line("(2) The rate of super tax shall be as follows.", 10, 0),
            _line("4. Where income exceeds Rs. 250 million 3% of the income", 8, 1),
            _line("5. Where income exceeds Rs. 300 million 4% of the income", 8, 2),
            _line("”", 10, 3)]
    zone, verdict, detail = P.find_footnote_zone(rows, 10, True)
    assert verdict == "extended" and [l.idx for l in zone] == [1, 2, 3], (verdict, detail)


def test_quoted_old_table_in_body_fails_without_read_as_follows():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    lines = [P.Line(page=7, idx=i, text=t, size=10) for i, t in enumerate(
        ["Division VIII", "(1) The rate of tax shall be 15%.", "“Table", "1. Where the gain does not exceed Rs. 5 million 10%", "”"])]
    prov = P.Provision("ITO/sch1/pI/divVIII", "division", "VIII", "div008", "ITO/sch1/pI", "Capital gains", 0, lines=lines)
    found = [(i.code, i.page) for i in P.check_superseded([prov], [])]
    assert found == [("quoted_text_in_body", 7), ("quoted_text_in_body", 7)], found


def test_division_omission_notes_naming_several_divisions():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    assert P.omitted_division_numbers("Division VI and VIA omitted by the Finance Act, 2021.") == {6}
    assert P.omitted_division_numbers("Divisions XXIV and XXV omitted through Finance Act, 2020") == {24, 25}
    assert P.omitted_division_numbers("DIVISION XXIII omitted by the Finance Act, 2022") == {23}
    assert P.omitted_division_numbers("Division VII of Part IV substituted by the Finance Act, 2015") == set()


def test_disagreement_split_continuation_vs_own_footnotes(monkeypatch):
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    # own footnotes: a page set entirely in small type (a schedule table) with footnote 1: A finds it, B cannot
    rows = [_line("S. No. Category Rate of tax", 8, 0), _line("{{fn:1}}Inserted by the Finance Act, 2016.", 8, 1)]
    zone, verdict, _ = P.find_footnote_zone(rows, 10, True)
    assert verdict == "disagree" and [l.idx for l in zone] == [1]
    # continued text only: the methods differ only on lines above footnote 1 of a page whose previous page had footnotes
    rows = [_line("(2) The rate shall be as follows.", 10, 0), _line("old row 1 continued", 8, 1),
            _line("old row 2 continued", 8, 2), _line("{{fn:1}}Inserted by the Finance Act, 2016.", 8, 3)]
    monkeypatch.setattr(P, "zone_small_run", lambda r, bs, prev, minor_ok=False: [r[3]])
    zone, verdict, detail = P.find_footnote_zone(rows, 10, True)
    assert verdict == "disagree_continuation" and [l.idx for l in zone] == [3], (verdict, detail)


def test_footnote_one_below_placeholder_only_body():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    # group A (p90, p132, p505): the body is only "1[ ] 2[ ]"; the rest of the page is footnotes quoting old text
    rows = [_line("{{fn:1}}[ ]", 10, 0), _line("{{fn:2}}[ ]", 10, 1),
            _line("{{fn:1}}Section 65C omitted by the Finance Act, 2021. The omitted section read as follows:", 8, 2),
            _line("“65C. Tax credit for enlistment.—(1) Where a taxpayer ...", 8, 3),
            _line("{{fn:2}}Added by the Finance Act, 2010.", 8, 4)]
    zone, verdict, detail = P.find_footnote_zone(rows, 10, False)
    assert verdict == "agree" and [l.idx for l in zone] == [2, 3, 4] and "placeholders only" in detail, (verdict, detail)
    # group B (p391): small-type law table rows above footnote 1 are NOT placeholders: B still finds nothing
    rows = [_line("] ]", 8, 0), _line("{{fn:1}}[21 Any person who purchases immovable property ...", 8, 1),
            _line("22 Where an offshore tax evader is involved ...", 8, 2),
            _line("{{fn:1}}New serial numbers (21 to 28) and corresponding entries added through Finance Act, 2019.", 8, 3)]
    _, verdict, detail = P.find_footnote_zone(rows, 10, False)
    assert verdict == "disagree" and "method B 0 text lines" in detail, (verdict, detail)


def test_needs_verification_pages_are_flagged_and_block_the_scope(tmp_path):
    proc, s, conn = build(tmp_path)
    assert proc.returncode == 0
    nv = dict(conn.execute("SELECT prov_id, needs_verification FROM provision"))
    assert not any(nv.values())                                   # nothing flagged without a listed page
    (tmp_path / "checks" / "needs_verification_pages.csv").write_text(
        "doc_id,pdf_page,reason\nTEST,3,law table in small type read as footnotes\n", encoding="utf-8")
    again = subprocess.run([_sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(tmp_path / "t.db"),
                            "--checks-dir", str(tmp_path / "checks")], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    conn = sqlite3.connect(tmp_path / "t.db")
    flagged = {r[0] for r in conn.execute("SELECT prov_id FROM provision WHERE needs_verification = 1")}
    assert {"ITO/s3", "ITO/s4"} <= flagged and "ITO/s7" not in flagged, flagged
    assert conn.execute("SELECT COUNT(*) FROM footnote WHERE pdf_page = 3 AND needs_verification = 1").fetchone()[0] == 2
    # ITO/s4 is in the test scope: a flagged scope provision fails the build
    assert again.returncode == 1 and "[scope_needs_verification]" in again.stdout


def test_separator_rule_on_the_p391_and_p641_layouts():
    _sys.path.insert(0, str(BUILD))
    import parse_lib as P
    import separator_report as S
    L = lambda t, y, size, zone="body": P.Line(page=1, idx=int(y), text=t, y0=y, size=size, zone=zone)
    # p391: blank 12pt under the header (not a separator), table rows 21-24 (22-24 wrongly footnote now),
    # blank 12pt at y=571.6 (the separator), the real footnote, the page number, a blank 12pt after it
    p391 = [L("Chapter X – Procedure", 36, 12, "header"), L("", 50, 12), L("{{fn:1}}[21 Any person who ...", 78, 8),
            L("22 Where an offshore tax evader ...", 155, 8, "footnote"), L("24 Any person who is involved ...", 410, 8, "footnote"),
            L("", 571.6, 12), L("{{fn:1}}New serial numbers (21 to 28) added through Finance Act, 2019.", 585, 8, "footnote"),
            L("390", 604, 12, "page_number"), L("", 618, 12)]
    # p641: no 12pt blank line at all (only 8pt blanks); items 10-41 wrongly footnote now
    p641 = [L("Second Schedule – Part IV", 36, 12, "header"), L("9. PCR Cabinet", 157, 8.4), L("", 192, 8),
            L("10 Real-time PCR kit", 171, 8.4, "footnote"), L("41 Face Shields", 576, 8.4, "footnote"), L("640", 604, 12, "page_number")]
    res = S.analyse({391: p391, 641: p641}, 10.0, {641})
    assert res["block_and_separator"] == [391] and res["block_no_separator"] == [641]
    ch = {c["page"]: c for c in res["would_change"]}
    assert ch[391]["footnote_lines_under_rule"] == 1 and ch[391]["footnote_to_body"] == 2     # rows 22 and 24 back to body
    assert ch[641]["footnote_lines_under_rule"] == 0 and ch[641]["salaried_scope"] is True


def test_bracket_report_finds_open_and_stray_brackets():
    _sys.path.insert(0, str(BUILD))
    import bracket_report as B
    lines = [(33, "(1) income tax {{fn:2}}[shall be imposed"), (33, "for each tax year]."),
             (34, "(2) the rates in the {{fn:3}}[First Schedule."), (34, "as specified]] below.")]
    found = [(k.split("'")[1], p, m) for k, p, _, _, m in B.unmatched(lines)]
    # line 1's "[" is closed on line 2; line 3's "[" is closed by the first "]" of line 4; the second "]" is stray
    assert found == [("]", 34, None)], found
    found = [(k.split("'")[1], p, m) for k, p, _, _, m in B.unmatched(lines[:3])]
    assert found == [("[", 34, "3")], found


def test_form_page_checks_are_warn_only_on_reviewed_listed_pages(tmp_path):
    # footnotes printed as body: the old text they quote lands in the law body (superseded/quoted ERRORs)
    proc, s, conn = build(tmp_path, notes_as_body=True)
    form = [d for d in json.loads((tmp_path / "reports" / "02_parse_TEST.json").read_text(encoding="utf-8"))["issue_detail"]
            if d["code"] in ("superseded_text_in_body", "quoted_text_in_body")]
    assert form and all(d["severity"] == "ERROR" for d in form)
    pages = sorted({d["pdf_page"] for d in form})
    (tmp_path / "checks" / "needs_verification_pages.csv").write_text(
        "doc_id,pdf_page,reason\n" + "".join(f"TEST,{p},form printed as image\n" for p in pages), encoding="utf-8")
    subprocess.run([_sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(tmp_path / "t.db"),
                    "--checks-dir", str(tmp_path / "checks")], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    again = [d for d in json.loads((tmp_path / "reports" / "02_parse_TEST.json").read_text(encoding="utf-8"))["issue_detail"]
             if d["code"] in ("superseded_text_in_body", "quoted_text_in_body")]
    assert again and all(d["severity"] == "WARN" and "needs_verification_pages.csv" in d["message"] for d in again)


def test_footnote_declared_and_dash_headed_sections():
    import parse_lib as P
    L = lambda pg, i, t, y, bold=False: P.Line(page=pg, idx=i, text=t, y0=y, y1=y + 10, x0=72.0, size=10.0, bold=bold)
    by_page = {
        33: [L(33, 0, "4. Tax on taxable income.—(1) Subject to this Ordinance, income tax shall be imposed", 100, True),
             L(33, 1, "(2) The income tax payable shall be computed", 120)],
        34: [L(34, 0, "{{fn:4}}[(4AB) Subject to this Ordinance, a surcharge shall be payable by every individual", 100),
             L(34, 1, "and association of persons at the rate of ten percent of the income tax", 112),
             L(34, 2, "(4AB) Where the income exceeds ten million rupees", 200),        # a quoted old sub-section
             L(34, 3, "4B. Super tax for rehabilitation of temporarily displaced persons.—(1) A", 300, True)],
        445: [L(445, 0, "{{fn:1}}[227D.- Automated impersonal tax regime.- (1) The Board may design an", 100)],
    }
    notes = [P.Footnote(page=34, marker="4", text="Section (4AB) inserted by the Finance Act, 2024.")]
    ids = {p.prov_id: p for p in P.parse_structure(by_page, "ITO", notes).provisions}
    assert {"ITO/s4", "ITO/s4AB", "ITO/s4B", "ITO/s227D"} <= set(ids)
    assert ids["ITO/s4"].end_page == 33 and ids["ITO/s227D"].heading == "Automated impersonal tax regime"
    # without the footnote, "(4AB) Subject to ..." stays a sub-section-shaped line, not a section
    assert "ITO/s4AB" not in {p.prov_id for p in P.parse_structure(by_page, "ITO", []).provisions}


def test_rerun_keeps_amendment_links(tmp_path):
    proc, s, conn = build(tmp_path)
    conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                 "extractor_version, extracted_at) VALUES ('FA', 't', 'f.pdf', 'fa', 1, 1, 'e', 'v', 'now')")
    for aid, target in (("FA/1", "ITO/s7"), ("FA/2", "ITO/s3")):
        conn.execute("INSERT INTO amendment (amend_id, doc_id, pdf_page, target_act, target_raw, target_prov_id, action, "
                     "resolution) VALUES (?, 'FA', 1, 'ITO2001', 'x', ?, 'substituted', 'resolved')", (aid, target))
    conn.commit()
    conn.close()
    two = subprocess.run([_sys.executable, str(BUILD / "02_parse_sections.py"), "--doc-id", "TEST", "--db", str(tmp_path / "t.db"),
                          "--checks-dir", str(tmp_path / "checks")], capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    assert "Traceback" not in two.stderr, two.stderr
    c = sqlite3.connect(tmp_path / "t.db")
    assert c.execute("SELECT target_prov_id, resolution FROM amendment WHERE amend_id = 'FA/1'").fetchone() == ("ITO/s7", "resolved")
