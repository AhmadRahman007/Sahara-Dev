"""Stage 2 fixes for pages that entered the business scope (run 91): footnotes the strict rule missed, a footnote
printed on the next page, and a bracketed sub-section number that looks like a section."""

import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import parse_lib as P  # noqa: E402


def L(page, idx, text, zone="body", x0=72.0):
    return P.Line(page=page, idx=idx, text=text, x0=x0, zone=zone, size=8.0 if zone == "footnote" else 10.0)


def codes(issues):
    return [i.code for i in issues if i.severity == "ERROR"]


def test_indented_footnote_with_finance_act_wording_is_accepted():
    # ITO p525: footnote 4 is indented; the quoted old text in footnote 3 must not open footnotes
    page = [L(525, 0, "x {{fn:3}}[ ] y {{fn:4}}[(ii) in case of ...]"),
            L(525, 1, "3 Sub-paragraph (ii) substituted by the Finance Act, 2015. Substituted sub-paragraph read", "footnote", 72),
            L(525, 2, '   follows:- "(ii) in any other case, six per cent of the gross amount payable."', "footnote", 76),
            L(525, 3, "            4 Sub-paragraph (ii) substituted by the Finance Act, 2025. Substituted sub-paragraph read",
              "footnote", 110),
            L(525, 4, "      as follows:- (ii) in cases other than 4[sub-paragraph (i)],", "footnote", 90)]
    notes, issues, stats = P.parse_footnotes({525: page})
    assert [n.marker for n in notes] == ["3", "4"] and notes[1].text.startswith("Sub-paragraph (ii) substituted by the Finance Act, 2025")
    assert "footnote_start_recovered" in [i.code for i in issues]


def test_footnote_number_with_stray_bracket_is_accepted():
    # ITO p547: "2[ Division XIV substituted through finance Act, 2019."
    page = [L(547, 0, "{{fn:1}}[ ] {{fn:2}}[Division XIV"),
            L(547, 1, "{{fn:1}}Division XIII omitted through Finance Act, 2020", "footnote", 72),
            L(547, 2, '{{fn:1}}["(3) In addition to tax collected', "footnote", 72),
            L(547, 3, "{{fn:2}}[ Division XIV substituted through finance Act, 2019. Substituted Division read as follows:-",
              "footnote", 72)]
    notes, issues, _ = P.parse_footnotes({547: page})
    assert [n.marker for n in notes] == ["1", "2"]


def test_quoted_line_without_finance_wording_stays_text():
    page = [L(9, 0, "a {{fn:1}}[ ] b {{fn:2}}[ ]"),
            L(9, 1, "1 Clause substituted by the Finance Act, 2015. It read as follows:", "footnote", 72),
            L(9, 2, "        2 in the case of a company, ten per cent;", "footnote", 100)]
    notes, _, _ = P.parse_footnotes({9: page})
    assert [n.marker for n in notes] == ["1"]               # footnote 2 really is missing: the check still says so


def test_footnote_printed_on_the_next_page_is_matched():
    # ITO p321 -> p322: markers 1 (twice) and 2 on p321, only footnote 1 there; footnotes 1 and 2 of the second
    # pair at the top of p322, whose own markers are 3..7
    body = [L(321, 0, "{{fn:1}}[153. Payments for goods.— a resident person {{fn:1}}[ ] {{fn:2}}[ ] —"),
            L(322, 0, "(a) for the sale of goods {{fn:3}}[including toll manufacturing]")]
    notes = [P.Footnote(321, "1", "Section 153 substituted by the Finance Act, 2011."),
             P.Footnote(322, "1", "The word or omitted"), P.Footnote(322, "2", "The words omitted"),
             P.Footnote(322, "3", "The words inserted")]
    issues, stats = P.check_footnotes(body, notes, [321, 322])
    assert codes(issues) == []
    assert sorted(i.object_id for i in issues if i.code == "footnote_on_next_page") == ["p321/fn1", "p321/fn2"]


def test_missing_footnote_still_an_error():
    body = [L(10, 0, "x {{fn:1}}[ ] y {{fn:2}}[ ]")]
    notes = [P.Footnote(10, "1", "Inserted by the Finance Act, 2020")]
    issues, _ = P.check_footnotes(body, notes, [10, 11])
    assert codes(issues) == ["marker_without_footnote"]


def test_rejected_candidate_that_is_a_parsed_subsection_is_info():
    body = [L(376, 0, "181. Taxpayer's registration.— (1) Every taxpayer shall apply"),
            L(376, 1, "{{fn:3}}[(1A) Every online marketplace or courier service, involved in e-commerce")]
    sub = P.Provision("ITO/s181/ss1A", "subsection", "1A", "1A", "ITO/s181", None, 1, lines=[body[1]])
    issues = P.check_rejected([P.Candidate(1, "1A", "", False, 1)], body, [sub])
    assert [(i.severity, i.code) for i in issues] == [("INFO", "rejected_candidate_is_subsection")]
    assert codes(P.check_rejected([P.Candidate(1, "1A", "", False, 1)], body, [])) == ["rejected_heading_candidate"]
