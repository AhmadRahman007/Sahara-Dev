"""Run with:  python -m pytest -q"""
# pyright: reportArgumentType=false
import copy
import json
import pathlib

import pytest
from pydantic import ValidationError

from form import TaxForm, process_tax_return

GOLDEN = json.loads(pathlib.Path(__file__).with_name("golden_form.json").read_text())


def form(**changes) -> dict:
    """Golden form with top-level sections replaced or merged (dicts are merged one level deep)."""
    f = copy.deepcopy(GOLDEN)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(f.get(key), dict):
            f[key].update(value)
        else:
            f[key] = value
    return f


def go(data: dict) -> dict:
    return process_tax_return(TaxForm.model_validate(data))


def fields(issues) -> set:
    return {i["field"] for i in issues}


# --- Golden person ------------------------------------------------------------------
def test_golden_form_calculates_refund_and_balances():
    r = go(GOLDEN)
    assert r["status"] == "calculated"
    assert r["tax"]["taxable_income"] == 2_870_500
    assert r["tax"]["total_tax"] == 270_215
    assert r["tax"]["outcome"] == "refund" and r["tax"]["balance"] == -47_185
    assert r["wealth"]["status"] == "balanced" and r["wealth"]["declared_closing"] == 7_913_500
    assert r["warnings"] == [] and r["missing"] == []


def test_result_is_plain_json():
    json.dumps(go(GOLDEN))           # no Decimals or dataclasses left


def test_document_source_shown_on_confirm_screen():
    r = go(GOLDEN)
    assert any("read from Salary certificate" in line for line in r["summary"])


# --- Unanswered is not zero ------------------------------------------------------------
def test_empty_form_lists_gates_and_questions():
    r = go({})
    assert r["status"] == "incomplete"
    assert {"gates.resident", "gates.pensioner", "answers.changed_jobs", "employers",
            "bills.telecom_tax_paid"} <= fields(r["missing"])
    assert r["tax"] is None


def test_two_million_and_nothing_else_does_not_calculate():
    r = go({"gates": GOLDEN["gates"], "employers": [{"gross_salary": 2_000_000}], "confirmed": True})
    assert r["status"] == "incomplete"
    assert {"employers[0].basic_salary", "employers[0].medical_allowance",
            "employers[0].tax_deducted"} <= fields(r["missing"])
    assert r["tax"] is None


def test_zero_is_a_real_answer():
    emp = dict(GOLDEN["employers"][0], tax_deducted=0, medical_allowance=0, medical_reimbursed=None)
    r = go(form(employers=[emp]))
    assert "employers[0].tax_deducted" not in fields(r["missing"])
    assert r["status"] == "calculated"


def test_missing_medical_reimbursed_question_only_when_allowance():
    emp = dict(GOLDEN["employers"][0], medical_reimbursed=None)
    assert "employers[0].medical_reimbursed" in fields(go(form(employers=[emp]))["missing"])


# --- Gates and hand-off -----------------------------------------------------------------
@pytest.mark.parametrize("gate, answer", [("resident", False), ("pensioner", True),
                                          ("business_or_freelance", True), ("foreign_over_limit", True)])
def test_gates_hand_off(gate, answer):
    r = go(form(gates={gate: answer}))
    assert r["status"] == "handoff" and r["handoff_reason"]
    assert r["tax"] is None


def test_calculator_hand_off_comes_through():
    # Large rent makes salary 75% or less of income
    r = go(form(answers={"other_income": True},
                other_income={"rent": {"rent_received": 3_000_000, "tax_deducted_by_tenant": 0}}))
    assert r["status"] == "handoff" and "75%" in r["handoff_reason"]


# --- Confirmation -------------------------------------------------------------------------
def test_complete_but_not_confirmed():
    r = go(form(confirmed=False))
    assert r["status"] == "needs_confirmation"
    assert r["summary"] and r["tax"] is None


# --- A "yes" opens its section --------------------------------------------------------------
def test_changed_jobs_needs_second_employer():
    assert "employers[1]" in fields(go(form(answers={"changed_jobs": True}))["missing"])


def test_one_employer_answer_with_two_certificates_is_invalid():
    r = go(form(employers=GOLDEN["employers"] * 2))
    assert r["status"] == "invalid"


def test_vehicle_yes_needs_a_vehicle():
    assert "vehicles" in fields(go(form(vehicles=[]))["missing"])


def test_vehicle_no_with_vehicle_is_invalid():
    assert go(form(answers={"vehicles": False}))["status"] == "invalid"


def test_property_bought_needs_236k_answer():
    r = go(form(properties=[{"kind": "plot", "state": "bought", "cost": 3_000_000}]))
    assert "properties[0].advance_tax_236k" in fields(r["missing"])


def test_property_sold_needs_sale_details():
    r = go(form(properties=[{"kind": "plot", "state": "sold", "cost": 3_000_000}]))
    assert {"properties[0].sale_price", "properties[0].advance_tax_236c",
            "properties[0].bought_this_year"} <= fields(r["missing"])


def test_gift_needs_bank_and_ntn_answers():
    r = go(form(answers={"gifts": True}, gifts={"gifts_received": [{"amount": 500_000}],
                                                 "inheritance": 0, "gifts_given": 0}))
    assert {"gifts.gifts_received[0].from_relative", "gifts.gifts_received[0].through_bank",
            "gifts.gifts_received[0].giver_has_ntn"} <= fields(r["missing"])


def test_arrears_need_year_and_that_years_income():
    r = go(form(answers={"bonus_or_arrears": True},
                salary_extras={"arrears_received": True, "arrears": [{"amount": 400_000}]}))
    assert {"salary_extras.arrears[0].tax_year",
            "salary_extras.arrears[0].that_year_taxable_income"} <= fields(r["missing"])


def test_children_need_school_fees_answer():
    r = go(form(answers={"married_or_children": True}, family={"children": 2}))
    assert "family.school_fees_paid" in fields(r["missing"])


def test_electricity_tax_needs_bills():
    r = go(form(bills={"telecom_tax_paid": 0, "electricity_tax_charged": True}))
    assert "bills.electricity_bills" in fields(r["missing"])


# --- Sanity warnings (shown, do not block) -----------------------------------------------------
def test_zero_236k_on_purchase_warns():
    r = go(form(properties=[{"kind": "plot", "state": "bought", "cost": 3_000_000, "advance_tax_236k": 0}]))
    assert "properties[0].advance_tax_236k" in fields(r["warnings"])
    assert r["status"] == "calculated"


def test_electricity_tax_while_filed_on_time_warns():
    r = go(form(bills={"telecom_tax_paid": 0, "electricity_tax_charged": True,
                       "electricity_bills": [{"month": "Jul 2025", "bill": 40_000, "tax": 3_000}]}))
    assert "bills.electricity_tax_charged" in fields(r["warnings"])


def test_employer_tax_far_off_warns():
    emp = dict(GOLDEN["employers"][0], tax_deducted=50_000)
    r = go(form(employers=[emp]))
    assert "employers[0].tax_deducted" in fields(r["warnings"])


# --- Everything flows through to the calculator ---------------------------------------------------
def test_full_form_maps_to_calculator():
    data = form(
        answers={"married_or_children": True, "other_income": True, "loans": True, "gifts": True,
                 "bonus_or_arrears": True},
        family={"children": 2, "school_fees_paid": 600_000},
        other_income={"bank_profit": {"amount": 80_000, "tax_deducted": 16_000}, "remittances": 100_000},
        loans={"loans_taken": [{"amount": 300_000, "through_bank": True, "giver_has_ntn": False}],
               "has_home_loan": True, "home_loan_markup": 300_000},
        gifts={"gifts_received": [{"amount": 200_000, "from_relative": False, "through_bank": True,
                                   "giver_has_ntn": True}], "inheritance": 0, "gifts_given": 0},
        salary_extras={"arrears_received": True,
                       "arrears": [{"tax_year": 2025, "amount": 100_000, "that_year_taxable_income": 900_000}]},
    )
    r = go(data)
    assert r["status"] == "calculated", r
    t = r["tax"]
    assert t["other_sources_income"] == 500_000          # loan from no-NTN lender + non-relative gift
    assert t["school_fee_allowance"] == 0                # income above 1.5M
    assert t["home_loan_credit"] > 0
    assert t["final_tax_total"] == 16_000
    assert r["wealth"]["inflows"]["Remittances from family"] == 100_000


# --- The form rejects bad shapes -----------------------------------------------------------------------
def test_document_source_needs_quote():
    with pytest.raises(ValidationError):
        TaxForm.model_validate(form(employers=[dict(GOLDEN["employers"][0],
                                                    tax_deducted={"value": 1, "source": {"kind": "document"}})]))


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        TaxForm.model_validate(form(salary=2_000_000))


def test_negative_amount_rejected():
    with pytest.raises(ValidationError):
        TaxForm.model_validate(form(other_tax_paid=-5))


def test_bad_state_rejected():
    with pytest.raises(ValidationError):
        TaxForm.model_validate(form(vehicles=[{"kind": "car", "state": "leased"}]))


def test_wrong_tax_year_rejected():
    with pytest.raises(ValidationError):
        TaxForm.model_validate(form(tax_year=2027))


# --- Wealth can come later ------------------------------------------------------------------------------
def test_tax_calculates_without_wealth():
    data = form()
    del data["wealth"]
    r = go(data)
    assert r["status"] == "calculated" and r["wealth"] is None
    assert "wealth" in fields(r["wealth_missing"])


# --- Wealth statement (IRIS headings) --------------------------------------------------------------------
def test_wealth_result_has_iris_views():
    w = go(GOLDEN)["wealth"]
    assert w["assets_by_head"]["Property (non-business)"] == {"opening": 0, "closing": 3_000_000}
    assert w["iris_expenses_total"] == 1_526_900


def test_wealth_item_needs_head_and_both_dates():
    data = form()
    data["wealth"]["assets"].append({"description": "Prize bonds"})
    r = go(data)
    assert {"wealth.assets[5].head", "wealth.assets[5].opening", "wealth.assets[5].closing"} <= fields(r["wealth_missing"])
    assert r["status"] == "calculated" and r["wealth"] is None        # tax still calculated; wealth waits


def test_every_expense_head_must_be_answered():
    data = form()
    del data["wealth"]["expenses"]["club"]
    assert "wealth.expenses.club" in fields(go(data)["wealth_missing"])


def test_wealth_warns_when_owned_vehicle_not_listed():
    data = form()
    data["wealth"]["assets"] = [a for a in data["wealth"]["assets"] if a["head"] != "motor_vehicle"]
    assert any("vehicle" in w["message"] for w in go(data)["warnings"])


def test_wealth_warns_when_no_bank_or_cash():
    data = form()
    data["wealth"]["assets"] = [a for a in data["wealth"]["assets"] if a["head"] != "cash"]
    assert any("bank account" in w["message"] for w in go(data)["warnings"])


def test_unknown_wealth_heading_rejected():
    data = form()
    data["wealth"]["assets"][0]["head"] = "crypto"
    with pytest.raises(ValidationError):
        TaxForm.model_validate(data)


def test_tax_figure_that_does_not_fit_the_vehicle_is_refused():
    # e.g. "bought" was picked first, 231B typed in, then changed to "owned": it must not count as tax paid
    f = copy.deepcopy(GOLDEN)
    f["vehicles"][0]["advance_tax_231b"] = 45000
    r = process_tax_return(TaxForm.model_validate(f))
    assert r["status"] == "invalid"
    assert [e["field"] for e in r["errors"]] == ["vehicles[0].advance_tax_231b"]


def test_sale_figures_on_property_not_sold_are_refused():
    f = copy.deepcopy(GOLDEN)
    f["properties"][0]["advance_tax_236c"] = 10000
    assert process_tax_return(TaxForm.model_validate(f))["status"] == "invalid"


def test_shares_sold_keep_the_wealth_statement_balanced():
    import copy, json, pathlib
    g = json.loads((pathlib.Path(__file__).parent / "golden_form.json").read_text())
    base = process_tax_return(TaxForm.model_validate(g))
    g["answers"]["other_income"] = True
    g["other_income"] = {**(g.get("other_income") or {}), "securities_sold": {"gain": 300000, "tax_deducted": 45000}}
    cash = [a for a in g["wealth"]["assets"] if a["head"] == "cash"][0]
    cash["closing"] += 300000 - 45000                    # the gain, after the tax NCCPL took, is in the bank
    r = process_tax_return(TaxForm.model_validate(g))
    assert r["status"] == "calculated" and r["wealth"]["status"] == "balanced"
    assert r["tax"]["balance"] == base["tax"]["balance"]


def test_shares_sold_need_both_figures():
    import json, pathlib
    g = json.loads((pathlib.Path(__file__).parent / "golden_form.json").read_text())
    g["answers"]["other_income"] = True
    g["other_income"] = {"securities_sold": {"gain": 300000}}
    r = process_tax_return(TaxForm.model_validate(g))
    assert any(m["field"] == "other_income.securities_sold.tax_deducted" for m in r["missing"])


def test_sold_property_dates_are_checked_and_reach_the_calculation():
    import copy, json
    from pathlib import Path
    from form import TaxForm, process_tax_return
    f = json.loads((Path(__file__).parent / "golden_form.json").read_text())
    f["answers"]["property"] = True
    sold = {"label": "Plot F-17", "kind": "plot", "state": "sold", "cost": 6000000, "sale_price": 9500000,
            "advance_tax_236c": 427500, "bought_this_year": False}
    # No date bought: still calculated, with a warning that the gain is left unworked
    r = process_tax_return(TaxForm.model_validate({**copy.deepcopy(f), "properties": [sold]}))
    assert any("date you bought it" in w["message"] for w in r.get("warnings", [])), r.get("warnings")
    # A sale date outside the tax year, or before the purchase, is refused
    bad = process_tax_return(TaxForm.model_validate({**copy.deepcopy(f), "properties": [{**sold, "acquired_on": "15/03/2019",
                                                                            "sold_on": "01/01/2025"}]}))
    assert any("between 1 July 2025" in e["message"] for e in bad["errors"])
    bad = process_tax_return(TaxForm.model_validate({**copy.deepcopy(f), "properties": [{**sold, "acquired_on": "31/02/2019"}]}))
    assert any("date like" in e["message"] for e in bad["errors"])
    ok = process_tax_return(TaxForm.model_validate({**copy.deepcopy(f), "properties": [{**sold, "acquired_on": "15/03/2019",
                                                                           "sold_on": "20/08/2025"}]}))
    assert ok["status"] == "calculated"
    line = next(ft for ft in ok["tax"]["final_taxes"] if ft["label"].startswith("Property gain"))
    assert float(line["rate"]) == 0


# --- last year's net assets (IRIS 703002) -------------------------------------------------------
def _with_previous(value):
    d = copy.deepcopy(GOLDEN)
    if value is None:
        d["wealth"].pop("previous_net_assets", None)
    else:
        d["wealth"]["previous_net_assets"] = value
    return d


def test_filed_last_year_needs_last_years_net_assets():
    r = go(_with_previous(None))
    assert "wealth.previous_net_assets" in fields(r["wealth_missing"])
    assert r["wealth"] is None  # no reconciliation until it is given


def test_not_filed_last_year_does_not_ask_for_it():
    d = _with_previous(None)
    d["answers"]["filed_last_year"] = False
    d["answers"].pop("filed_on_time", None)
    r = go(d)
    assert "wealth.previous_net_assets" not in fields(r["wealth_missing"])
    assert r["wealth"]["status"] == "balanced"


def test_matching_previous_net_assets_changes_nothing():
    r = go(_with_previous(6_380_400))
    assert r["wealth"]["status"] == "balanced" and r["wealth"]["opening_net_assets"] == 6_380_400
    assert "wealth.previous_net_assets" not in fields(r["warnings"])


def test_different_previous_net_assets_warns_and_starts_from_last_years_figure():
    # Last year's statement said 6,480,400: an asset worth 100,000 is missing from the 30 June 2025 values.
    r = go(_with_previous(6_480_400))
    assert "wealth.previous_net_assets" in fields(r["warnings"])
    w = next(x for x in r["warnings"] if x["field"] == "wealth.previous_net_assets")
    assert "more by Rs 100,000" in w["message"]
    # IRIS starts from 703002, so SAHARA does too: the 100,000 now shows as a gap to explain
    assert r["wealth"]["opening_net_assets"] == 6_480_400
    assert r["wealth"]["gap"] == -100_000 and r["wealth"]["status"] != "balanced"
    assert any("Last year's wealth statement says" in s for s in r["wealth"]["steps"])


def test_previous_net_assets_may_be_below_zero():
    r = go(_with_previous(-250_000))
    assert r["wealth"]["opening_net_assets"] == -250_000
    assert "less by Rs 6,630,400" in next(x for x in r["warnings"] if x["field"] == "wealth.previous_net_assets")["message"]


def test_atl_at_sale_defaults_to_filed_on_time_and_can_be_set():
    import copy, json
    from pathlib import Path
    from form import TaxForm, process_tax_return
    f = json.loads((Path(__file__).parent / "golden_form.json").read_text())
    f["answers"].update({"property": True, "filed_last_year": True, "filed_on_time": True})
    sold = {"label": "Plot B-17", "kind": "plot", "state": "sold", "cost": 3500000, "sale_price": 6000000,
            "advance_tax_236c": 164000, "bought_this_year": True, "acquired_on": "15/08/2025", "sold_on": "20/05/2026"}
    rate = lambda form: next(ft for ft in process_tax_return(TaxForm.model_validate(form))["tax"]["final_taxes"]
                             if ft["label"].startswith("Property gain"))["rate"]
    assert rate({**copy.deepcopy(f), "properties": [sold]}) == 15                     # filed on time: on the ATL
    assert rate({**copy.deepcopy(f), "properties": [{**sold, "on_atl_at_sale": False}]}) > 15
    late = copy.deepcopy(f); late["answers"]["filed_on_time"] = False
    assert rate({**late, "properties": [sold]}) > 15                                 # filed late: not on it


def test_capital_losses_only_2021_to_2025_and_one_line_per_year():
    import copy, json
    from pathlib import Path
    from form import TaxForm, process_tax_return
    f = json.loads((Path(__file__).parent / "golden_form.json").read_text())
    f["answers"]["other_income"] = True
    f["other_income"] = {"capital_losses": [{"tax_year": 2019, "amount": 1000}, {"tax_year": 2023, "amount": 5},
                                            {"tax_year": 2023, "amount": 7}]}
    r = process_tax_return(TaxForm.model_validate(f))
    fields = [e["field"] for e in r["errors"]]
    assert "other_income.capital_losses[0].tax_year" in fields and "other_income.capital_losses[2].tax_year" in fields
