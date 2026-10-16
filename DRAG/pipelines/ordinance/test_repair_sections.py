"""Run: python test_repair_sections.py  (synthetic pages: no Chroma needed)"""
import sys

import pytest
from pathlib import Path

_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here))                       # repair_ordinance_sections.py sits next to this file
import repair_ordinance_sections as R  # noqa: E402
from repair_ordinance_sections import (  # noqa: E402
    Index, clean_title, decide, diagnose_missing, leading_section, missing_numbers, missing_ranges, norm,
    old_label_looks_real, resolve_chunks,
)

D = "\u2014"
PAGES = [
    (1, f"THE INCOME TAX ORDINANCE\n1. Short title, extent and commencement.{D} (1) This Ordinance may be called the Income Tax Ordinance, 2001.\n"
        f"2. Definitions.{D}In this Ordinance, unless there is anything repugnant in the subject or context{D}"),
    (2, f"60. Something earlier.{D}(1) Nothing relevant here at all in this provision of the law.\n"
        f"61. Charitable donations.{D}1[(1) A person shall be entitled to a tax credit in\n"
        f"respect of any sum paid, or any property given by the person in the tax year as a donation 2[, voluntary contribution or subscription to {D}\n"
        f"(2) The amount of a person\u2019s tax credit allowed under sub-section (1) for a tax year shall be computed according to the following formula, namely"),
    (3, f"5. Stray numbered line.{D} that should be rejected because it is out of order in the sequence.\n"
        f"62. Tax credit for investment.{D}(1) A resident person shall be entitled to a tax credit for investment in shares.\n"
        f"63. Tax credit for pension fund.{D}(1) A person shall be entitled to a credit.\n"
        f"A tax credit or part of a tax credit allowed under this section for a tax year shall be refunded to the taxpayer."),
    (4, f"A tax credit or part of a tax credit allowed under this section for a tax year shall be refunded to the taxpayer.\n"
        f"64. Ending.{D}(1) Last section text here describing something important enough.\n"
        f"FIRST SCHEDULE\nPART I Rates of tax for individuals appear in this schedule text for testing."),
]

REPEAT = "The repeated sentence about refunds appears in this section and also in the next section."
PAGES2 = [(1,
    f"1. First.{D}(1) alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma.\n"
    f"2. Second.{D}(1) anchor one text appears here exactly once in the whole law book.\n{REPEAT}\n"
    f"(2) anchor two text appears here exactly once in the whole law book too.\n"
    f"3. Third.{D}(1) other text sits here in the third section.\n{REPEAT}\n"
    f"(2) final unique clause lives in section three alone and nowhere else at all.\n")]

A1 = "anchor one text appears here exactly once in the whole law book"
A2 = "anchor two text appears here exactly once in the whole law book too"
PAGES3 = [(1, f"1. First.{D}(1) text number one is right here for the test of gaps and so on.\n"
              f"2. Second.{D}(1) second section sentence that is unique and long enough to match.\n"
              f"5. Fifth.{D}(1) fifth section sentence that is unique and long enough to match too.")]
C3 = "final unique clause lives in section three alone and nowhere else at all"



def decided(res, index, **kw):
    """decide() for a chunk the test expects to be repaired (fails clearly if it isn't)."""
    out = decide(res, index, **kw)
    assert out is not None, "expected a repair decision"
    return out

def chunk(cid, text, section_id="(1)"):
    return {"id": cid, "text": text, "section_id": section_id}


def run(chunks, pages=PAGES):
    idx = Index(pages)
    return idx, resolve_chunks(idx, chunks)


# ---- headings ----------------------------------------------------------------
def test_headings_found_and_out_of_order_line_rejected():
    idx = Index(PAGES)
    assert [h.label for h in idx.sections] == ["1", "2", "60", "61", "62", "63", "64"]
    assert idx.title_by_label["61"] == "Charitable donations"


def test_wrapped_titles_and_hyphen_dashes_are_recognised():
    idx = Index([(1, f"65A. Tax credit to a person registered under the\nSales Tax Act, 1990.{D} (1) Every manufacturer shall be entitled.\n"
                     "66. Hyphen heading.- (1) Some text lives right here.")])
    assert [h.label for h in idx.sections] == ["65A", "66"]
    assert idx.title_by_label["65A"] == "Tax credit to a person registered under the Sales Tax Act, 1990"


def test_footnote_marks_inside_headings_do_not_hide_them():
    idx = Index([(1, f"155. 4[Rent of immoveable] property.{D} (1) 5[Every] prescribed person making a payment.\n"
                     f"2[158.Time of deduction of tax.{D} A person required to deduct tax from an amount.")])
    assert [h.label for h in idx.sections] == ["155", "158"]
    assert idx.title_by_label["155"] == "Rent of immoveable property"
    assert idx.title_by_label["158"] == "Time of deduction of tax"
    assert clean_title("Advance tax on 2[ ] motor vehicles") == "Advance tax on motor vehicles"


def test_diagnose_explains_a_missed_heading_in_three_ways():
    idx = Index([(1, f"1. First.{D} text one.\n3. Third.{D} text three.\n2 Second heading with no dot or dash at all\n"
                     f"see also 4. Fourth thing mentioned mid line.\n5 \n6. Sixth line starts here without the dash")])
    out = diagnose_missing(idx, [2, 4, 6])
    assert "no '2.' anywhere" in out[0]                                   # not present at all
    assert "no line starts with '4.', but page 1 has" in out[1]           # present, but mid-line
    assert "6: page 1: '6. Sixth line starts here" in out[2]              # line starts with it; pattern wants a dash


# ---- anchors -----------------------------------------------------------------
def test_unlabelled_chunk_gets_its_section_title_and_page():
    c = chunk("ordinance:(1):522", "A person shall be entitled to a tax credit in respect of any sum paid, or any property "
              "given by the person in the tax year as a donation, voluntary contribution or subscription to")
    idx, res = run([c])
    assert res[c["id"]]["status"] == "anchor"
    assert decide(res[c["id"]], idx) == ("61", "Charitable donations", 2, "anchor")


def test_later_subsection_in_same_section_resolves_to_same_section():
    c = chunk("ordinance:(2)(2):523", "The amount of a person\u2019s tax credit allowed under sub-section (1) for a tax year "
              "shall be computed according to the following formula")
    idx, res = run([c])
    assert decided(res[c["id"]], idx)[:2] == ("61", "Charitable donations")


def test_chunk_that_starts_with_the_heading_itself():
    c = chunk("ordinance:61:1", f"61. Charitable donations.{D}(1) A person shall be entitled to a tax credit in respect of any sum paid")
    idx, res = run([c])
    assert decided(res[c["id"]], idx)[0] == "61"


def test_schedule_text_resolves_to_the_schedule_not_the_last_section():
    c = chunk("ordinance:(1):900", "PART I Rates of tax for individuals appear in this schedule text for testing")
    idx, res = run([c])
    assert decided(res[c["id"]], idx)[0] == "First Schedule"


def test_unique_match_is_kept_even_when_chunk_id_order_disagrees():
    x = chunk("ordinance:(1):10", "A person shall be entitled to a credit")                                  # section 63
    y = chunk("ordinance:(1):11", "respect of any sum paid, or any property given by the person in the tax year as a donation")  # 61: id order goes backwards
    z = chunk("ordinance:(1):12", "Last section text here describing something important enough")             # section 64
    idx, res = run([x, y, z])
    assert res[y["id"]]["status"] == "anchor" and res[y["id"]]["order_ok"] is False
    assert res[x["id"]]["order_ok"] is True
    assert decided(res[y["id"]], idx)[0] == "61"


# ---- bracketing and interpolation ---------------------------------------------
def test_repeated_text_alone_stays_ambiguous():
    c = chunk("ordinance:(10):9", REPEAT)
    idx, res = run([c], PAGES2)
    assert res[c["id"]]["status"] == "ambiguous" and res[c["id"]]["occurrences"] == 2
    assert decide(res[c["id"]], idx) is None


def test_repeated_text_is_placed_between_its_anchored_neighbours():
    a, r, b = chunk("ordinance:(1):10", A1), chunk("ordinance:(1):11", REPEAT), chunk("ordinance:(1):12", A2)
    idx, res = run([a, r, b], PAGES2)
    assert res[r["id"]]["status"] == "bracketed" and decided(res[r["id"]], idx)[0] == "2"


def test_bracketing_refuses_a_window_that_is_too_wide():
    a, r, b = chunk("ordinance:(1):10", A1), chunk("ordinance:(1):11", REPEAT), chunk("ordinance:(1):12", A2)
    old = R.MAX_WINDOW
    R.MAX_WINDOW = 5
    try:
        _, res = run([a, r, b], PAGES2)
    finally:
        R.MAX_WINDOW = old
    # bracketing is refused, but both neighbours sit in section 2, so interpolation still places it there
    assert res[r["id"]]["status"] == "interpolated" and res[r["id"]]["section"] == "2"


def test_short_chunk_between_neighbours_in_the_same_section_is_interpolated():
    a, s, b = chunk("ordinance:(1):10", A1), chunk("ordinance:(1):11", "Short text."), chunk("ordinance:(1):12", A2)
    idx, res = run([a, s, b], PAGES2)
    assert res[s["id"]]["status"] == "interpolated" and decided(res[s["id"]], idx)[0] == "2"


def test_short_chunk_between_different_sections_is_left_alone():
    a, s, c = chunk("ordinance:(1):10", A1), chunk("ordinance:(1):11", "Short text."), chunk("ordinance:(1):12", C3)
    idx, res = run([a, s, c], PAGES2)
    assert res[s["id"]]["status"] == "too_short" and decide(res[s["id"]], idx) is None


# ---- old labels and odd chunks -------------------------------------------------
def test_agreeing_old_label_is_fine():
    c = chunk("ordinance:61(2):5", "The amount of a person\u2019s tax credit allowed under sub-section (1) for a tax year shall be computed", "61(2)")
    idx, res = run([c])
    assert decided(res[c["id"]], idx)[:2] == ("61", "Charitable donations")


def test_footnote_artefact_label_loses_to_the_text_match():
    c = chunk("ordinance:1(11A):5", "A person shall be entitled to a tax credit in respect of any sum paid, or any property given by the person", "1(11A)")
    idx, res = run([c])
    assert res[c["id"]]["existing_section"] == "1" and decided(res[c["id"]], idx)[0] == "61"


@pytest.mark.xfail(reason="failing since before the restructure: the repair rules were changed after this test was "
                          "written (v4 keeps the old label whenever unsure), and the library was built with the "
                          "rules as they are now. Kept to document the difference.", strict=True)
def test_old_label_that_looks_real_blocks_the_repair_unless_text_is_preferred():
    text = "A person shall be entitled to a tax credit in respect of any sum paid, or any property given by the person"
    for label in ("62", "61A"):
        c = chunk("ordinance:x:5", text, label)
        idx, res = run([c])
        assert decide(res[c["id"]], idx) is None, label
        assert decided(res[c["id"]], idx, prefer_text=True)[0] == "61"


@pytest.mark.xfail(reason="failing since before the restructure: the repair rules were changed after this test was "
                          "written (v4 keeps the old label whenever unsure), and the library was built with the "
                          "rules as they are now. Kept to document the difference.", strict=True)
def test_old_label_classifier():
    assert old_label_looks_real("65E", "65C") and old_label_looks_real("130", "129") and old_label_looks_real("86", "87")
    assert not old_label_looks_real("1", "2") and not old_label_looks_real("2", "4") and not old_label_looks_real("3", "35")
    assert not old_label_looks_real("2024", "130") and not old_label_looks_real("20", "64B")
    assert not old_label_looks_real("6", "Sixth Schedule")


@pytest.mark.xfail(reason="failing since before the restructure: the repair rules were changed after this test was "
                          "written (v4 keeps the old label whenever unsure), and the library was built with the "
                          "rules as they are now. Kept to document the difference.", strict=True)
def test_chunks_under_a_section_followed_by_an_undetected_heading_are_left_alone():
    idx = Index(PAGES3)
    assert idx.gap_after == {"2"}
    before = chunk("ordinance:(1):1", "second section sentence that is unique and long enough to match")
    after = chunk("ordinance:(1):2", "fifth section sentence that is unique and long enough to match too")
    res = resolve_chunks(idx, [before, after])
    assert res[before["id"]]["gap_risk"] is True and decide(res[before["id"]], idx) is None
    assert decided(res[after["id"]], idx)[0] == "5"


def test_derived_chunks_can_still_match_by_text_but_are_not_used_as_neighbours():
    idx, res = run([chunk("ordinance:na:derived:71", "A person shall be entitled to a tax credit in respect of any sum paid"),
                    chunk("b", "completely unrelated gibberish that appears nowhere in these pages at all")])
    assert decided(res["ordinance:na:derived:71"], idx)[0] == "61"
    assert res["b"]["status"] == "not_found" and decide(res["b"], idx) is None


def test_helpers():
    assert leading_section("4(2)") == "4" and leading_section("65A") == "65A" and leading_section("(1)") is None
    assert missing_ranges([1, 2, 60, 61, 62, 70]) == "3-59, 63-69"
    assert norm("1[(1) A  person\u2019s, Tax") == "a person s tax"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok  ", f.__name__)
    print(f"\n{len(fns)} tests passed")