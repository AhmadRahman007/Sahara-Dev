"""Hand-entered data and sign-offs in checks/: re-checked on every test run, so a typo cannot slip in later."""

import csv
import re
from collections import defaultdict
from pathlib import Path

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def test_salaried_slab_tables_are_consistent():
    rows = defaultdict(list)
    for r in csv.DictReader(open(CHECKS / "slab_salaried_ITO2001.csv", encoding="utf-8-sig")):
        rows[int(r["tax_year"])].append(r)
    assert sorted(rows) == [2026, 2027]
    assert [len(rows[2026]), len(rows[2027])] == [6, 8]
    for year, slabs in rows.items():
        slabs.sort(key=lambda r: int(r["row_no"]))
        assert [int(r["row_no"]) for r in slabs] == list(range(1, len(slabs) + 1)), year
        assert int(slabs[0]["lower_excl"]) == 0 and int(slabs[0]["fixed_amount"]) == 0, year
        assert slabs[-1]["upper_incl"] == "", f"{year}: the last slab has no upper limit"
        for prev, cur in zip(slabs, slabs[1:]):
            lo, hi = int(prev["lower_excl"]), int(prev["upper_incl"])
            assert int(cur["lower_excl"]) == hi, f"{year} row {cur['row_no']}: slabs must be contiguous"
            assert float(cur["rate_percent"]) > float(prev["rate_percent"]), f"{year} row {cur['row_no']}: rates must rise"
            # each fixed amount is the tax due at the top of the slab before it
            expected = int(prev["fixed_amount"]) + round((hi - lo) * float(prev["rate_percent"]) / 100)
            assert int(cur["fixed_amount"]) == expected, f"{year} row {cur['row_no']}: {cur['fixed_amount']} != {expected}"
        assert all(r["verified_by"] and r["verified_on"] and r["source"] for r in slabs), year


def test_signoffs_file_is_well_formed():
    rows = list(csv.DictReader(open(CHECKS / "signoffs.csv", encoding="utf-8-sig")))
    assert {r["check"] for r in rows} == {"salaried_slab_table", "scope_bracket_warns", "section_inventory",
                                          "rules_scope_bracket_warns", "rules_form_pages", "rules_section_inventory",
                                          "fa2026_amendments", "salaried_slabs_loaded", "concept_table_salaried",
                                          "retrieval_check_salaried", "wht_card_ty2027", "sro_register",
                                          "sro_rules_amendments", "retrieval_after_sros",
                                          "business_bracket_warns", "business_slab_table",
                                          "concept_table_business", "retrieval_check_business",
                                          "concept_salaried_tax_deducted", "concept_shared_phrases",
                                          "retrieval_bm25_fill", "slab_table_pages"}
    for r in rows:
        assert r["status"] in ("open", "signed")
        if r["status"] == "signed":
            assert r["signed_by"] and r["signed_on"] and r["evidence"], r["check"]
            assert re.match(r"^\d{4}-\d{2}-\d{2}$", r["signed_on"]), (r["check"], r["signed_on"])


def test_bracket_verdicts_file():
    rows = list(csv.DictReader(open(CHECKS / "bracket_verdicts_ITO2001.csv", encoding="utf-8-sig")))
    # one row per unmatched bracket found by bracket_report.py on run 13 (s.114 has 7)
    assert len(rows) == 14
    for r in rows:
        assert r["verdict"] in ("", "source", "parser"), r
        if r["verdict"]:
            assert r["checked_by"], f"{r['prov_id']} p{r['pdf_page']}: a verdict needs checked_by"
    signed = {s["check"]: s for s in csv.DictReader(open(CHECKS / "signoffs.csv", encoding="utf-8-sig"))}
    if signed["scope_bracket_warns"]["status"] == "signed":
        assert all(r["verdict"] for r in rows), "sign-off 1 needs a verdict on every row"


def test_signed_inventory_has_every_hand_row_signed():
    signed = {s["check"]: s for s in csv.DictReader(open(CHECKS / "signoffs.csv", encoding="utf-8-sig"))}
    if signed["section_inventory"]["status"] != "signed":
        return
    rows = list(csv.DictReader(open(CHECKS / "inventory_ITO2001.csv", encoding="utf-8-sig")))
    hand = [r for r in rows if r["check"] == "hand"]
    assert len(hand) >= 40 and all(r["checked_by"] and r["checked_by"] != "auto" for r in hand)
    assert all(r["checked_by"] for r in rows)


def test_signed_rules_inventory_has_every_hand_row_signed():
    signed = {s["check"]: s for s in csv.DictReader(open(CHECKS / "signoffs.csv", encoding="utf-8-sig"))}
    if signed["rules_section_inventory"]["status"] != "signed":
        return
    rows = list(csv.DictReader(open(CHECKS / "inventory_RULES2002.csv", encoding="utf-8-sig")))
    hand = [r for r in rows if r["check"] == "hand"]
    assert len(hand) >= 40 and all(r["checked_by"] and r["checked_by"] != "auto" for r in hand)
    assert all(r["checked_by"] for r in rows)
    assert {"ITR/s3", "ITR/s4", "ITR/s5", "ITR/s6", "ITR/s7"} <= {r["prov_id"] for r in hand}


def test_business_bracket_verdicts_file():
    rows = list(csv.DictReader(open(CHECKS / "bracket_verdicts_business_ITO2001.csv", encoding="utf-8-sig")))
    # one row per unmatched bracket found by bracket_report.py on run 94 in the business scope (s.147 has 3)
    assert len(rows) == 9
    for r in rows:
        assert r["verdict"] in ("", "source", "parser"), r
        if r["verdict"]:
            assert r["checked_by"], f"{r['prov_id']} p{r['pdf_page']}: a verdict needs checked_by"
    signed = {s["check"]: s for s in csv.DictReader(open(CHECKS / "signoffs.csv", encoding="utf-8-sig"))}
    if signed.get("business_bracket_warns", {}).get("status") == "signed":
        assert all(r["verdict"] for r in rows), "the business bracket sign-off needs a verdict on every row"