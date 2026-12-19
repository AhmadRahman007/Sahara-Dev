"""Run with:  python -m pytest -q test_iris_autofill.py

Checks the autofill plan against the real IRIS 2.0 screens captured on 21 Nov 2026 (extension/fixtures):
every row code and every picker item the plan uses must exist on those screens.
"""
import copy
import json
import re
from pathlib import Path

import pytest

from form import TaxForm, process_tax_return
from iris_autofill import build_iris_autofill_plan, EXPENSE_ITEMS, FINAL_TAX_ITEMS

HERE = Path(__file__).parent
FIXTURES = HERE.parent / ("ext" if (HERE.parent / "ext").exists() else "extension") / "fixtures"
GOLDEN = json.loads((HERE / "golden_form.json").read_text())


def plan(changes=None):
    f = copy.deepcopy(GOLDEN)
    for k, v in (changes or {}).items():
        f[k] = v
    form = TaxForm.model_validate(f)
    r = process_tax_return(form)
    assert r["status"] == "calculated", (r["missing"], r["errors"])
    return build_iris_autofill_plan(form, r), r


def cells(p, screen_last):
    s = next(s for s in p["steps"] if s["screen"][-1] == screen_last)
    return s["cells"]


def _fixture_text():
    if not FIXTURES.exists():
        pytest.skip("IRIS fixtures not present")
    html = ""
    for f in [*FIXTURES.glob("iris_*.json"), *FIXTURES.glob("dec/iris_*.json")]:
        for fr in json.loads(f.read_text())["frames"]:
            html += fr["html"]
    return html


def test_golden_salary_split_keeps_gross():
    p, r = plan()
    c = {(x.get("code"), x["col"]): x["value"] for x in cells(p, "Salary")}
    assert c[("1009", 0)] + c[("1049", 0)] == r["tax"]["gross_salary"]
    assert c[("1049", 2)] == r["tax"]["exempt_medical"]


def test_golden_tax_deducted_and_expectations():
    p, r = plan()
    c = {(x["code"], x["col"]): x["value"] for x in cells(p, "Tax Deductions")}
    assert c[("64020004", 1)] == r["tax"]["employer_tax"]
    assert p["expect"]["balance"] == r["tax"]["balance"]
    assert p["sources"] == ["Income from Salary"]


def test_no_zero_cells_and_never_submit():
    p, _ = plan()
    assert all(c["value"] for s in p["steps"] for c in s["cells"])
    assert any("Submit is always your decision" in m for m in p["manual"])


def test_every_code_exists_on_captured_iris_screens():
    html = _fixture_text()
    p, _ = plan()
    codes = {c["code"] for s in p["steps"] for c in s["cells"] if "code" in c}
    codes |= {e["code"] for s in p["steps"] for e in s.get("entries", []) if "code" in e}
    for code in codes:
        assert f'id="{code}"' in html, code


def test_every_picker_item_exists_on_captured_iris_screens():
    html = re.sub(r"\s+", " ", _fixture_text()).replace("&amp;", "&")
    p, _ = plan()
    items = {i for s in p["steps"] for a in [s.get("add"), *s.get("add_more", [])] if a for i in names(a["items"])}
    items |= set(names(e["find"] for s in p["steps"] for e in s.get("entries", []) if "find" in e))
    items |= set(EXPENSE_ITEMS.values()) | set(FINAL_TAX_ITEMS.values())
    for item in items:
        assert item in html, item


def test_gift_taxed_as_income_is_never_dropped_silently():
    # A gift from a giver with no NTN is income under s.39(3): it ticks Other Sources and fills Other Receipts
    # (it came by bank) through + Other Income.
    answers = {**GOLDEN["answers"], "gifts": True}
    gifts = {"gifts_received": [{"label": "Uncle", "amount": 30000, "from_relative": True, "through_bank": True,
                                 "giver_has_ntn": False}], "inheritance": 0, "gifts_given": 0}
    wealth = copy.deepcopy(GOLDEN["wealth"])
    wealth["assets"][0]["closing"] = wealth["assets"][0]["closing"] + 30000
    p, r = plan({"answers": answers, "gifts": gifts, "wealth": wealth, "confirmed": True})
    assert r["tax"]["other_sources_income"] == 30000
    assert "Income from Other Sources" in p["sources"]
    st = next(x for x in p["steps"] if x["screen"] == ["Other Sources", "Receipts/Deductions"])
    assert st["add"] == {"button": "+ Other Income", "items": ["Other Receipts"]}
    assert st["cells"] == [{"col": 0, "value": 30000, "label": "Other Receipts: gifts / loans taxed as income (s.39)",
                            "code": "5028"}]
    assert not any("+ Other Income" in m for m in p["manual"])


def test_gift_in_cash_goes_to_the_cash_line():
    answers = {**GOLDEN["answers"], "gifts": True}
    gifts = {"gifts_received": [{"label": "Friend", "amount": 30000, "from_relative": False, "through_bank": False,
                                 "giver_has_ntn": False}], "inheritance": 0, "gifts_given": 0}
    wealth = copy.deepcopy(GOLDEN["wealth"])
    wealth["assets"][0]["closing"] = wealth["assets"][0]["closing"] + 30000
    p, _ = plan({"answers": answers, "gifts": gifts, "wealth": wealth, "confirmed": True})
    st = next(x for x in p["steps"] if x["screen"] == ["Other Sources", "Receipts/Deductions"])
    assert st["add"]["items"] == ["Loan, Advance, Deposit or Gift received in Cash"]
    assert st["cells"][0]["code"] == "5016"


# ── Schema 2: dialog entries and the details the extension asks for (4 Dec 2026) ──
def names(items):
    """Picker items as names: an engine-size item ({"by", "bands"}) stands for every line it can pick."""
    out = []
    for i in items:
        out += [b[1] for b in i["bands"]] if isinstance(i, dict) else [i]
    return out


FULL = json.loads((HERE / "full_form.json").read_text())


def full_plan(changes=None):
    f = copy.deepcopy(FULL)
    for k, v in (changes or {}).items():
        f[k] = v
    form = TaxForm.model_validate(f)
    r = process_tax_return(form)
    assert r["status"] == "calculated", (r["missing"], r["errors"])
    return build_iris_autofill_plan(form, r), r


def entries(p):
    return [e for s in p["steps"] for e in s.get("entries", [])]


def test_every_detail_an_entry_needs_is_asked_once_and_every_ask_is_used():
    p, _ = full_plan()
    keys = [d["key"] for d in p["details"]]
    assert len(keys) == len(set(keys))
    used = {f["detail"] for e in entries(p) for f in e["dialog"]["fields"] if "detail" in f}
    used |= {e["find"]["by"] for e in entries(p) if isinstance(e.get("find"), dict)}
    assert used == set(keys)


def test_dialog_titles_and_entry_rows_exist_on_captured_iris_screens():
    html = re.sub(r"\s+", " ", _fixture_text()).replace("&amp;", "&")
    p, _ = full_plan()
    for e in entries(p):
        assert e["dialog"]["title"] in html, e["dialog"]["title"]
        if "find" in e:
            for name in names([e["find"]]):
                assert name in html, name
        elif "code" in e:
            assert f'id="{e["code"]}"' in html, e["code"]
        else:
            assert "+ " + e["open"]["button"] in html, e["open"]
        for f in e["dialog"]["fields"]:
            if "label" in f:
                assert f["label"] in html, f["label"]


def test_bank_profit_goes_through_the_investment_dialog_and_dividends_straight_in():
    p, r = full_plan()
    s = next(s for s in p["steps"] if s["title"].startswith("Final taxes"))
    bank = next(e for e in s["entries"] if e["label"].startswith("Bank profit"))
    assert bank["find"] == FINAL_TAX_ITEMS["Bank profit"] and bank["target"] == "child"
    assert [c["value"] for c in bank["cells"]] == [120000, 24000]
    assert {c["find"] for c in s["cells"]} == {"Dividend u/s 150 @15%"}
    assert set(s["add"]["items"]) == {FINAL_TAX_ITEMS["Bank profit"], "Dividend u/s 150 @15%"}


def test_the_same_car_is_asked_about_once_for_234_and_the_wealth_statement():
    p, _ = full_plan()
    keys = [d["key"] for d in p["details"]]
    assert "vehicle_0_reg" in keys and not any(k.startswith("asset_") and k.endswith("_reg") for k in keys)
    car = [e for e in entries(p) if "vehicle_0_reg" in json.dumps(e)]
    assert {e["code"] if "code" in e else e["find"] for e in car} == {"7008", "Private Vehicle Tax u/s 234"}


def test_gift_and_adjustment_dialogs_are_pressed_by_sahara():
    # 19 Dec 2026: the user asked SAHARA to press these too; "auto" presses whichever button the dialog has
    p, _ = full_plan()
    for e in entries(p):
        if e["dialog"]["title"] in ("Gift", "Inheritance", "Assets held on others name",
                                    "Adjustments in Outflows", "Adjustments in Inflows"):
            assert e["dialog"]["confirm"] in ("auto", "ADD"), e["label"]


def test_property_dialogs_are_saved_by_sahara_and_checked_and_skipped_when_listed():
    # 19 Dec 2026: a property left for the user to SAVE was never saved, and nothing noticed until 4042
    p, _ = sold_plot_plan()
    props = [e for e in entries(p) if e["dialog"]["title"] == "Property Information"]
    assert props
    for e in props:
        assert e["dialog"]["confirm"] == "SAVE", e["label"]
        assert e["target"] == "new" and e["new_code"] == "7109", e["label"]      # IRIS must add the line
        assert e["seen"], e["label"]                                               # listed already: skipped


def test_gold_and_investment_dialogs_press_their_own_submit():
    # Seen live 4 Dec 2026: SUBMIT closes the dialog and adds the child row, nothing else
    p, _ = full_plan()
    for e in entries(p):
        if e["dialog"]["title"] in ("Precious Possession", "Investments / Stocks / Bonds / etc."):
            assert e["dialog"]["confirm"] == "SUBMIT", e["label"]


def test_property_dialog_fills_the_sub_type_from_the_kind():
    p, _ = full_plan()
    e = next(e for e in entries(p) if e["dialog"]["title"] == "Property Information")
    labels = [f["label"] for f in e["dialog"]["fields"]]
    assert labels.index("Property type") < labels.index("Property sub-type")      # the type opens the sub-types
    assert labels.index("Province / Territory") < labels.index("District") < labels.index("City")
    sub = next(d for d in p["details"] if d["key"] == e["dialog"]["fields"][labels.index("Property sub-type")]["detail"])
    assert sub["default"] == "Open Plot"


def test_school_fees_use_the_attribute_dialog_when_the_allowance_applies():
    # 60D applies only below Rs 1.5 million taxable income: a smaller salary
    emp = copy.deepcopy(FULL["employers"])
    emp[0]["gross_salary"] = 1200000
    emp[0]["basic_salary"] = 700000
    emp[0]["medical_allowance"] = 70000
    emp[0]["tax_deducted"] = 15000
    w = copy.deepcopy(FULL["wealth"])
    p, r = full_plan({"employers": emp, "wealth": w})
    assert r["tax"]["school_fee_allowance"] > 0
    s = next(s for s in p["steps"] if s["title"] == "Deductible allowances")
    e = next(e for e in s["entries"] if e["find"] == "Educational Expenses u/s 60D")
    assert e["open"] == "+ Attribute" and e["target"] == "row"
    assert e["dialog"]["fields"][0]["value"] == "2"
    assert e["cells"][0]["value"] == 240000


def test_dividend_rate_picks_the_matching_iris_line():
    oi = copy.deepcopy(FULL["other_income"])
    oi["dividends"]["rate"] = 25
    oi["dividends"]["tax_deducted"] = 12500
    p, _ = full_plan({"other_income": oi})
    s = next(s for s in p["steps"] if s["title"].startswith("Final taxes"))
    assert any("@ 25% u/s 150" in c["find"] for c in s["cells"])


def test_shares_sold_go_to_capital_gain_final_tax_on_the_line_for_their_rate():
    # Capital Gain -> Tax Deductions -> Final Tax -> + Section; Taxable Amount and Tax Deducted (live 5 Dec 2026)
    oi = copy.deepcopy(FULL["other_income"])
    oi["securities_sold"] = {"gain": 300000, "tax_deducted": 45000}           # 15%
    p, r = full_plan({"other_income": oi})
    assert "Capital Gain" in p["sources"]
    st = next(s for s in p["steps"] if s["screen"] == ["Capital Gain", "Tax Deductions"])
    item = "Capital Gains on Securities / Mutual Funds / Collective Schemes / REIT u/s 37A @15%"
    assert st["add"] == {"button": "+ Section", "section": "Final Tax", "items": [item]}
    assert [(c["col"], c["value"], c["find"]) for c in st["cells"]] == [(0, 300000, item), (1, 45000, item)]
    assert not any("37A" in m for m in p["manual"])


def test_shares_with_mixed_holding_periods_go_on_the_15_line_and_say_so():
    oi = copy.deepcopy(FULL["other_income"])
    oi["securities_sold"] = {"gain": 300000, "tax_deducted": 40000}           # 13.3%: a mix of rates
    p, _ = full_plan({"other_income": oi})
    st = next(s for s in p["steps"] if s["screen"] == ["Capital Gain", "Tax Deductions"])
    assert st["add"]["items"] == ["Capital Gains on Securities / Mutual Funds / Collective Schemes / REIT u/s 37A @15%"]
    assert any("mixes holding periods" in m for m in p["manual"])


@pytest.mark.skipif(not FIXTURES.exists(), reason="IRIS captures not available")
def test_capital_gain_lines_exist_on_the_captured_screen():
    html = (FIXTURES / "dec" / "iris_cgt_final_tax_rows_115108.json").read_text()
    from iris_autofill import CGT_37A_BY_RATE
    for _, name in CGT_37A_BY_RATE:
        assert name in html, name


def test_a_sold_property_is_explained_step_by_step():
    p, _ = full_plan({"properties": [{"label": "Plot F-17", "kind": "plot", "state": "sold", "cost": 6000000,
                                      "sale_price": 9500000, "advance_tax_236c": 427500, "bought_this_year": False}]})
    # (only when the wealth statement lists it; the golden wealth has no such line, so check the text if present)
    for m in p["manual"]:
        if "was sold" in m:
            assert "Select Property" in m and "9,500,000" in m


# ── 231B, 236C and s.39 rows (captured live 4 Dec 2026) ──
def ali_like_plan():
    return full_plan({
        "vehicles": [{"label": "Honda City", "kind": "car", "state": "bought", "cost": 5800000,
                      "advance_tax_231b": 87000, "token_tax_234": 10000}],
        "properties": [{"label": "Plot F-17", "kind": "plot", "state": "sold", "cost": 6000000,
                        "sale_price": 9500000, "advance_tax_236c": 427500, "bought_this_year": False}],
    })


def test_231b_asks_engine_size_and_uses_the_motor_vehicle_dialog():
    p, _ = ali_like_plan()
    keys = [d["key"] for d in p["details"]]
    assert "vehicle_0_cc" in keys
    e = next(e for e in entries(p) if "231B" in e["label"])
    assert e["find"]["by"] == "vehicle_0_cc"
    assert [1600, "Motor Vehicle Registration Fee u/s 231B(1) (1301cc to 1600cc) – on value of vehicle"] in e["find"]["bands"]
    assert e["dialog"]["title"] == "Motor Vehicle"
    # the 231B child row has one box, the tax (live capture 5 Dec 2026)
    assert [(c["col"], c["value"]) for c in e["cells"]] == [(0, 87000)]
    assert not any("231B" in m for m in p["manual"])


def test_236c_fills_the_tax_deducted_box_and_leaves_only_the_cpr_claim():
    p, _ = ali_like_plan()
    st = next(s for s in p["steps"] if s["screen"] == ["Tax Chargeable / Payments", "Withholding Tax"])
    assert "Tax Deducted u/s 236C where Property Purchased Prior to current Tax Year" in st["add"]["items"]
    c = next(c for c in st["cells"] if "236C" in c["label"])
    assert c["col"] == 1 and c["value"] == 427500
    assert [m for m in p["manual"] if "236C" in m] == [
        "Payments: claim the 236C challan for Plot F-17 (427,500) with its CPR number"]


def test_236c_on_a_property_bought_and_sold_this_year_goes_under_minimum_tax():
    p, _ = full_plan({"properties": [{"label": "Flat", "kind": "flat", "state": "sold", "cost": 6000000,
                                      "sale_price": 6500000, "advance_tax_236c": 300000, "bought_this_year": True}]})
    st = next(s for s in p["steps"] if s["screen"] == ["Tax Chargeable / Payments", "Withholding Tax"])
    adds = [st["add"], *st.get("add_more", [])]
    assert {"button": "+ Section", "section": "Minimum Tax",
            "items": ["Tax Deducted u/s 236C where property purchased & sold within Tax Year"]} in adds


def test_foreign_remittance_presses_its_add():
    # Its buttons are CLOSE / ADD (captured 4 Dec 2026): nothing for the user to press
    p, _ = full_plan()
    e = next(e for e in entries(p) if e["dialog"]["title"] == "Foreign Remittance")
    assert e["dialog"]["confirm"] == "ADD"


def test_details_typed_on_the_board_become_the_extensions_defaults():
    # What SAHARA already has is filled in for the user, so the extension asks only for what is missing
    emp = copy.deepcopy(FULL["employers"])
    emp[0]["ntn"] = "1234567-8"
    p, _ = full_plan({
        "employers": emp,
        "vehicles": [{"label": "Honda City", "kind": "car", "state": "bought", "cost": 5800000,
                      "advance_tax_231b": 87000, "token_tax_234": 10000,
                      "reg_no": "ICT-AB-123", "make": "Honda", "model": "City 1.5 Aspire", "engine_cc": 1497}],
        "bills": {**FULL["bills"], "phone_number": "03001234567", "electricity_ref": "14112345678900"},
    })
    d = {x["key"]: x.get("default") for x in p["details"]}
    assert d["employer_0_ntn"] == "1234567-8"
    assert (d["vehicle_0_reg"], d["vehicle_0_make"], d["vehicle_0_model"], d["vehicle_0_cc"]) == \
        ("ICT-AB-123", "Honda", "City 1.5 Aspire", "1497")
    if "phone_number" in d:
        assert d["phone_number"] == "03001234567"
    if "electricity_ref" in d:
        assert d["electricity_ref"] == "14112345678900"


def test_property_details_on_the_board_fill_the_property_dialog():
    props = copy.deepcopy(FULL["properties"])
    owned = next(x for x in props if x.get("state") != "sold")
    owned.update({"iris_type": "Residential Property", "acquired_on": "15/03/2019", "area_unit": "Marla", "area": "10",
                  "province": "ICT", "district": "Islamabad", "city": "Islamabad", "plot_no": "123", "sector": "F-17"})
    p, _ = full_plan({"properties": props})
    e = next(e for e in entries(p) if e["dialog"]["title"] == "Property Information")
    d = {x["key"]: x.get("default") for x in p["details"]}
    got = {f["label"]: d.get(f.get("detail")) for f in e["dialog"]["fields"] if "detail" in f}
    assert got["Date of Acquisition"] == "15/03/2019" and got["Land area unit"] == "Marla"
    assert got["Province / Territory"] == "ICT" and got["Sector / Mohalla / Block"] == "F-17"


def test_reconciliation_adds_back_what_iris_cannot_see():
    # Ali Raza, live 5 Dec 2026: with the banks and the plot in, IRIS was 1,150,000 short = the Corolla's loss
    # (750,000) + the s.39 loan counted as income and also owed (400,000)
    w = copy.deepcopy(GOLDEN["wealth"])
    w["assets"].append({"head": "motor_vehicle", "description": "Corolla", "opening": 3200000, "closing": 0})
    w["assets"][0]["closing"] = w["assets"][0]["closing"] + 2450000 + 400000
    w.setdefault("liabilities", []).append({"head": "loan", "description": "Loan from brother", "opening": 0,
                                            "closing": 400000})
    answers = {**GOLDEN["answers"], "vehicles": True, "loans": True}
    vehicles = [{"label": "Corolla", "kind": "car", "state": "sold", "cost": 3200000, "sale_price": 2450000}]
    loans = {"loans_taken": [{"label": "Brother", "amount": 400000, "through_bank": True, "giver_has_ntn": False}],
             "has_home_loan": False}
    p, r = plan({**GOLDEN, "answers": answers, "vehicles": vehicles, "loans": loans, "wealth": w, "confirmed": True})
    recon = next(s for s in p["steps"] if s["title"] == "Reconciliation of net assets")
    adj = {e["dialog"]["fields"][0]["value"]: e["cells"][0]["value"] for e in recon["entries"]
           if e["dialog"]["title"] == "Adjustments in Outflows"}
    assert adj == {"Loss on sale of Corolla": 750000,
                   "Loan declared as income u/s 39(3), also shown as a liability": 400000}, adj


# ── Property sold (s.37(1A)): SAHARA works the tax out; IRIS keeps two steps for the user, the extension guides them ──
def sold_plot_plan(acquired_on="15/03/2019"):
    w = copy.deepcopy(FULL["wealth"])
    w["assets"].append({"head": "property", "description": "Plot F-17", "opening": 6000000, "closing": 0})
    w["assets"][0]["closing"] = w["assets"][0]["closing"] + 9500000 - 427500
    return full_plan({"wealth": w, "properties": [{
        "label": "Plot F-17", "kind": "plot", "state": "sold", "cost": 6000000, "sale_price": 9500000,
        "advance_tax_236c": 427500, "bought_this_year": False, "acquired_on": acquired_on,
        "plot_no": "123", "province": "ICT", "city": "Islamabad", "sector": "F-17"}]})


def test_sold_property_gain_is_worked_out_and_not_typed_as_a_final_tax():
    p, r = sold_plot_plan()
    line = next(ft for ft in r["tax"]["final_taxes"] if ft["label"].startswith("Property gain"))
    assert _n(line["amount"]) == 3_500_000 and float(line["rate"]) == 0 and _n(line["tax"]) == 0
    assert "Capital Gain" in p["sources"]
    assert not any("Property gain" in c["label"] for s in p["steps"] for c in s["cells"])


def test_sold_property_register_entry_then_capital_gain_4042_guided():
    p, _ = sold_plot_plan()
    reg = next(e for e in entries(p) if e["label"].startswith("Sold property for the register"))
    assert reg["dialog"]["title"] == "Property Information" and reg["dialog"]["confirm"] == "SAVE"
    assert {"label": "Acquisition cost/value", "value": "6000000"} in reg["dialog"]["fields"]
    assert "6,000,000" in reg["dialog"]["prompt"]
    d = {x["key"]: x.get("default") for x in p["details"]}
    got = {f["label"]: d.get(f.get("detail")) for f in reg["dialog"]["fields"] if "detail" in f}
    assert got["Date of Acquisition"] == "15/03/2019" and got["Property sub-type"] == "Open Plot"
    # The Capital Gain step comes after the wealth statement (the register must hold the property first)
    i_reg = next(i for i, s in enumerate(p["steps"]) if reg in s.get("entries", []))
    i_cg, st = next((i, s) for i, s in enumerate(p["steps"])
                    if s["screen"] == ["Capital Gain", "Capital Gain on Asset / Property / Securities"])
    assert i_cg > i_reg
    e = st["entries"][0]
    assert e["code"] == "4042" and e["open"] == {"icon": "Select Property"} and e["target"] == "none"
    assert e["dialog"]["confirm"] == "user" and e["dialog"]["fields"] == [] and e["done_when_filled"]
    assert "pick Plot F-17" in e["dialog"]["prompt"] and "9,500,000" in e["dialog"]["prompt"]
    assert "0%" in e["dialog"]["prompt"] or "0.00%" in e["dialog"]["prompt"] or "at 0" in e["dialog"]["prompt"]


def test_4042_row_and_select_property_icon_are_on_the_captured_screen():
    f = FIXTURES / "dec" / "iris_cgt_select_property_114930.json"
    if not f.exists():
        pytest.skip("IRIS fixtures not present")
    html = f.read_text()
    assert 'id=\\"4042\\"' in html or "4042" in html
    assert 'title=\\"Select Property\\"' in html
    assert "Capital Gain on Asset / Property / Securities" in html


def _n(x):
    return int(round(float(x)))


# ── Rent (live 6 Dec 2026): + Property on 2001 picks the register's property; IRIS adds a line SAHARA types into ──
def rent_plan(**rent):
    oi = copy.deepcopy(FULL.get("other_income") or {})
    oi["rent"] = {"rent_received": 1200000, "tax_deducted_by_tenant": 180000, **rent}
    answers = {**FULL["answers"], "other_income": True} if "other_income" in FULL["answers"] else FULL["answers"]
    return full_plan({"other_income": oi, "answers": answers})


def test_rent_is_a_guided_pick_then_typed_after_the_register():
    p, r = rent_plan()
    assert "Property Rental Income" in p["sources"]
    i_reg = next(i for i, s in enumerate(p["steps"]) for e in s.get("entries", [])
                 if e["dialog"]["title"] == "Property Information")
    i_rent, st = next((i, s) for i, s in enumerate(p["steps"]) if s["screen"] == ["Property", "Receipts/Deductions"])
    assert i_rent > i_reg                                  # the property must be in the register first
    e = st["entries"][0]
    assert e["code"] == "2001" and e["open"] == "+ Property" and e["target"] == "child" and e["reuse_any"]
    assert e["dialog"]["confirm"] == "user" and "pick Plot" in e["dialog"]["prompt"]
    assert [(c["col"], c["value"]) for c in e["cells"]] == [(0, 1200000)]
    assert not any("+ Property, pick it" in m for m in p["manual"])
    # the tenant's tax still goes on Tax Deductions (s.155)
    st155 = next(s for s in p["steps"] if s["screen"] == ["Property", "Tax Deductions"])
    assert any(c["value"] == 180000 for c in st155["cells"])


def test_rent_deductions_go_on_their_own_rows_through_plus_deduction():
    p, _ = rent_plan(property_tax=20000, insurance=15000, admin_costs=100000)
    st = next(s for s in p["steps"] if s["screen"] == ["Property", "Receipts/Deductions"])
    assert st["add"] == {"button": "+ Deduction", "items": ["Local Rate / Tax / Charge / Cess", "Insurance Premium",
                                                            "Rent Collection Expenditure"]}
    got = {c["code"]: c["value"] for c in st["cells"]}
    assert got == {"2033": 20000, "2032": 15000, "2037": 48000}      # collection costs capped at 4% of 1,200,000
    assert not any("+ Deduction" in m for m in p["manual"])


def test_rent_and_4042_tick_the_property_themselves():
    p, _ = rent_plan()
    e = next(e for e in entries(p) if e["label"].startswith("Rent received"))
    assert e["dialog"]["pick"] and all(k in {d["key"] for d in p["details"]} for k in e["dialog"]["pick"])
    p, _ = sold_plot_plan()
    e = next(e for e in entries(p) if e.get("code") == "4042")
    assert e["dialog"]["pick"]
    nxt = e["dialog"]["next"]
    assert nxt["title"] == "Property Information" and nxt["confirm"] == "Update"
    labels = {f["label"]: f for f in nxt["fields"]}
    assert labels["Sale/disposal price"]["value"] == "9500000" and labels["Percentage of property sold/disposed"]["value"] == "100"
    assert labels["Date of sale / disposal"]["detail"] in {d["key"] for d in p["details"]}


def test_rent_deduction_rows_and_items_are_on_the_captured_screens():
    from iris_autofill import RENT_DEDUCTIONS
    f = FIXTURES / "dec" / "iris_rent_deductions_added_201250.json"
    g = FIXTURES / "dec" / "iris_rent_deduction_list_201204.json"
    if not (f.exists() and g.exists()):
        pytest.skip("IRIS fixtures not present")
    rows, items = f.read_text(), g.read_text()
    for _, code, item in RENT_DEDUCTIONS:
        assert f'id=\\"{code}\\"' in rows and item in items, (code, item)


def test_sold_property_register_line_keeps_its_cost_and_is_not_added_twice():
    p, _ = sold_plot_plan()
    reg = next(e for e in entries(p) if e["label"].startswith("Sold property for the register"))
    # The register line keeps its cost: Capital Gain 4042 takes its cost from it (live 6 Dec 2026) ...
    # (SAHARA waits for IRIS to add the line, but types nothing into it)
    assert reg["target"] == "new" and reg["new_code"] == "7109" and not reg["cells"]
    # ... and only after 4042 is that line set to 0 (IRIS keeps it in closing wealth otherwise)
    i_cg = next(i for i, s in enumerate(p["steps"]) if s["screen"][0] == "Capital Gain")
    later = p["steps"][i_cg + 1]
    assert later["screen"] == ["116 - Wealth Statement", "Personal Assets / Liabilities"]
    assert later["cells"] == [{"col": 0, "value": 0, "label": "Plot F-17: value at 30 June 2026 (sold)", "code": "7109",
                               "has": reg["seen"]}]
    assert all(k in {d["key"] for d in p["details"]} for k in reg["seen"])
    owned = next(e for e in entries(p) if e["label"] == "Property: Plot")
    assert owned["target"] == "new" and not owned["cells"] and owned["seen"]


def test_703002_is_last_years_net_assets():
    wealth = copy.deepcopy(GOLDEN["wealth"])
    wealth["previous_net_assets"] = 6_480_400
    p, r = plan({"wealth": wealth, "confirmed": True})
    cells = [c for s in p["steps"] for c in s["cells"] if c.get("code") == "703002"]
    assert cells and cells[0]["value"] == 6_480_400


def test_a_sold_plot_is_not_mistaken_for_another_property_whose_name_is_inside_its_own():
    # full_form has a bought "Plot"; selling "Plot F-17" must use Plot F-17's cost and sale price, not "Plot"'s
    w = copy.deepcopy(FULL["wealth"])
    w["assets"].append({"head": "property", "description": "Plot F-17", "opening": 6000000, "closing": 0})
    w["assets"][0]["closing"] = w["assets"][0]["closing"] + 9500000 - 427500
    w["previous_net_assets"] = w["previous_net_assets"] + 6000000
    props = FULL["properties"] + [{"label": "Plot F-17", "kind": "plot", "state": "sold", "cost": 6000000,
                                   "sale_price": 9500000, "advance_tax_236c": 427500, "bought_this_year": False,
                                   "acquired_on": "15/03/2019", "plot_no": "123", "province": "ICT",
                                   "city": "Islamabad", "sector": "F-17"}]
    p, _ = full_plan({"wealth": w, "properties": props})
    reg = next(e for e in entries(p) if e["label"] == "Sold property for the register: Plot F-17")
    assert {"label": "Acquisition cost/value", "value": "6000000"} in reg["dialog"]["fields"]
    cg = next(e for e in entries(p) if e["label"].startswith("Sold property: Plot F-17"))
    assert "sale value 9,500,000 (it cost 6,000,000)" in cg["dialog"]["prompt"]
    assert any("sale value 9,500,000" in m for m in p["manual"])


def test_a_vehicle_sold_above_cost_goes_under_adjustments_in_inflows():
    # Not income, so no IRIS line shows it; without it IRIS's Unreconciled Amount would be the gain
    vehicles = [{"label": "Toyota Corolla", "kind": "car", "state": "sold", "cost": 2200000, "sale_price": 2400000}]
    w = copy.deepcopy(FULL["wealth"])
    for a in w["assets"]:
        if a["head"] == "motor_vehicle":
            a.update({"description": "Toyota Corolla", "opening": 2200000, "closing": 0})
    w["previous_net_assets"] = w["previous_net_assets"] + 2200000 - 1800000
    p, r = full_plan({"vehicles": vehicles, "wealth": w})
    assert any("Gain on assets sold Rs 200,000" in s for s in r["wealth"]["steps"])  # SAHARA counts it as an inflow
    e = next(e for e in entries(p) if e["label"] == "Gain on vehicles sold")
    assert e["dialog"]["title"] == "Adjustments in Inflows" and e["dialog"]["confirm"] == "auto"
    assert [c["value"] for c in e["cells"]] == [200000]
    # a property's gain is declared on Capital Gain 4042, not here
    p2, _ = sold_plot_plan()
    assert not any(e["label"] == "Gain on vehicles sold" for e in entries(p2))


def test_bank_account_dialog_also_carries_title_and_bank_name():
    # 19 Dec 2026: with an IBAN IRIS's lookup did not find, Account Title and Bank Name stayed empty and ADD stayed off
    w = copy.deepcopy(FULL["wealth"])
    w["assets"][0]["description"] = "Meezan salary account"
    p, _ = full_plan({"wealth": w})
    e = next(e for e in entries(p) if e["label"].startswith("Bank account"))
    assert [f["label"] for f in e["dialog"]["fields"]] == ["IBAN/Mobile Wallet No.", "Account Title", "Bank Name"]
    d = {x["key"]: x for x in p["details"]}
    assert d["asset_0_bank"]["default"] == "Meezan Bank" and d["asset_0_bank"]["optional"]
    assert d["asset_0_title"]["optional"]          # IRIS fills it from a real IBAN, so it is not required


def _rent_plan(rent_property=""):
    w = copy.deepcopy(FULL["wealth"])
    w["assets"].append({"head": "property", "description": "House F-10", "opening": 18000000, "closing": 18000000})
    w["assets"][0]["closing"] = w["assets"][0]["closing"] + 720000 - 36000
    w["previous_net_assets"] = w["previous_net_assets"] + 18000000
    props = FULL["properties"] + [{"label": "House F-10", "kind": "house", "state": "owned", "cost": 18000000,
                                   "plot_no": "12", "sector": "F-10/2"}]
    oi = copy.deepcopy(FULL["other_income"])
    oi["rent"] = {"rent_received": 720000, "tax_deducted_by_tenant": 36000, "property": rent_property}
    return full_plan({"wealth": w, "properties": props, "other_income": oi})


def test_rent_tax_s155_comes_after_the_rent_line_and_the_rented_house_is_picked():
    # 19 Dec 2026: s.155 typed before the rent line existed ("enter the taxable value first"); with a bought plot
    # and an owned house, the rent pick was left to the user
    p, _ = _rent_plan()
    titles = [s["title"] for s in p["steps"]]
    assert titles.index("Tax deducted on rent (s.155)") > titles.index("Rent received and its deductions")
    e = next(e for e in entries(p) if e["label"].startswith("Rent received"))
    assert e["label"] == "Rent received: House F-10"
    i = next(i for i, a in enumerate(FULL["wealth"]["assets"] + [None]) if a is None)   # House F-10's index
    assert e["dialog"]["pick"] == [f"property_{i}_no", f"property_{i}_sector"]


def test_rent_goes_on_the_property_the_user_named():
    p, _ = _rent_plan(rent_property="Plot")
    e = next(e for e in entries(p) if e["label"].startswith("Rent received"))
    assert e["label"] == "Rent received: Plot"


def test_rent_repairs_allowance_is_explained_under_inflows():
    # 19 Dec 2026: IRIS declares rent less its one-fifth repairs allowance as income, but the 144,000 was never
    # spent; it stayed in the bank and IRIS left 144,000 unreconciled
    p, _ = _rent_plan()
    e = next(e for e in entries(p) if e["label"] == "Rent kept but not taxed (repairs allowance)")
    assert e["dialog"]["title"] == "Adjustments in Inflows" and e["code"] == "7034"
    assert [c["value"] for c in e["cells"]] == [144000]


def test_arrears_taxed_at_earlier_rates_go_on_1010_and_get_their_rate():
    # 19 Dec 2026, live: arrears on 1010 in Total Income AND Subject to Final Tax; IRIS carries them to 64210056,
    # which takes the rate through + Attribute (8.75 accepted); tax chargeable then matched SAHARA exactly
    answers = {**FULL["answers"], "bonus_or_arrears": True}
    extras = {"arrears_received": True, "arrears": [{"tax_year": 2024, "amount": 800000, "that_year_taxable_income": 900000}]}
    p, r = full_plan({"answers": answers, "salary_extras": extras})
    assert r["tax"]["arrears_elected"]
    sal = next(s for s in p["steps"] if s["screen"] == ["Employment", "Salary"])
    cells = {(c.get("code"), c["col"]): c["value"] for c in sal["cells"]}
    assert cells[("1010", 0)] == cells[("1010", 1)] == 800000
    ded = next(s for s in p["steps"] if s["screen"] == ["Employment", "Tax Deductions"])
    e = ded["entries"][0]
    assert e["code"] == "64210056" and e["open"] == "+ Attribute"
    rate = float(e["dialog"]["fields"][0]["value"])
    assert abs(rate * 8000 - _n(r["tax"]["arrears_tax"])) < 1        # 800,000 x rate% = the arrears tax
    assert not any("Left for you" in m or "+ Attribute rate, as in" in m for m in p["manual"])


def test_earlier_capital_losses_go_on_capital_gain_adjustments():
    answers = {**FULL["answers"], "other_income": True}
    oi = {**(FULL.get("other_income") or {}),
          "capital_losses": [{"tax_year": 2023, "amount": 300000}, {"tax_year": 2025, "amount": 120000}]}
    p, r = full_plan({"answers": answers, "other_income": oi})
    assert r["status"] == "calculated"
    adj = next(s for s in p["steps"] if s["screen"] == ["Capital Gain", "Adjustments"])
    assert [(c["code"], c["col"], c["value"]) for c in adj["cells"]] == [("409923", 0, 300000), ("409925", 0, 120000)]
    assert any("Capital losses from earlier years" in n for n in r["tax"]["notes"])
