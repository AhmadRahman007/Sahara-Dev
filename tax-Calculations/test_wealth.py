"""Run with:  python -m pytest -q"""
# pyright: reportArgumentType=false
import pytest

from calculator import Property, Receipt, Vehicle, calculate, single
from wealth import WealthInput, reconcile


def golden_case(**changes):
    base = dict(gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
                employer_tax=272_400, zakat_deducted=9_500,
                properties=[Property("bought", "plot", cost=3_000_000, advance_tax_236k=45_000)],
                vehicles=[Vehicle("owned", "car", cost=1_800_000)])
    base.update(changes)
    return single(**base)


OPENING = {"Bank": 4_080_400, "Car": 1_800_000, "Gold": 300_000, "Household effects": 200_000}
CLOSING = {"Bank": 2_613_500, "Car": 1_800_000, "Gold": 300_000, "Household effects": 200_000,
           "Plot": 3_000_000}


def run(case=None, **wealth_changes):
    case = case or golden_case()
    w = dict(opening_assets=dict(OPENING), closing_assets=dict(CLOSING), household_expenses=1_200_000)
    w.update(wealth_changes)
    return reconcile(case, calculate(case), WealthInput(**w))


# --- Golden person -------------------------------------------------------------
def test_golden_wealth_balances_at_7_913_500():
    r = run()
    assert r.opening_net_assets == 6_380_400
    assert r.inflows == {"Salary (taxable + exempt)": 3_060_000}
    assert r.outflows == {"Household expenses": 1_200_000, "Tax paid during the year": 317_400,
                          "Zakat": 9_500}
    assert r.expected_closing == 7_913_500
    assert r.declared_closing == 7_913_500
    assert r.gap == 0 and r.status == "balanced" and r.hints == []


def test_expenses_by_category_same_as_total():
    r = run(household_expenses={"Rent": 0, "Utilities": 300_000, "Food": 600_000, "Car fuel": 300_000})
    assert r.status == "balanced"


def test_within_100_rupees_still_balances():
    closing = dict(CLOSING, Bank=2_613_580)
    assert run(closing_assets=closing).status == "balanced"


# --- Gaps --------------------------------------------------------------------------
def test_understated_expenses_shows_shortfall():
    r = run(household_expenses=1_000_000)        # 200,000 of spending left out
    assert r.gap == -200_000
    assert r.status == "shortfall"
    assert any("expenses" in h for h in r.hints)


def test_asset_at_market_value_shows_unexplained_increase():
    closing = dict(CLOSING, Gold=900_000)        # gold entered at today's price, not cost
    r = run(closing_assets=closing)
    assert r.gap == 600_000 and r.status == "unexplained_increase"
    assert any("today's price" in h for h in r.hints)


def test_missing_asset_shows_shortfall():
    closing = dict(CLOSING)
    del closing["Gold"]                          # forgot to list the gold
    r = run(closing_assets=closing)
    assert r.gap == -300_000 and r.status == "shortfall"
    assert any("asset left out" in h for h in r.hints)


def test_figures_are_never_changed():
    r = run(household_expenses=1_000_000)
    assert r.outflows["Household expenses"] == 1_000_000     # reported as given, not adjusted


# --- Inflows and outflows outside income ------------------------------------------
def test_gift_received_explains_extra_wealth():
    closing = dict(CLOSING, Bank=2_613_500 + 500_000)
    assert run(closing_assets=closing).status == "unexplained_increase"
    assert run(closing_assets=closing, gifts_received=500_000).status == "balanced"


def test_gift_given_explains_less_wealth():
    closing = dict(CLOSING, Bank=2_613_500 - 100_000)
    assert run(closing_assets=closing, gifts_given=100_000).status == "balanced"


def test_loan_taken_needs_no_inflow():
    # Bank loan of 1,000,000 still owed: cash up, liability up, net assets unchanged
    closing = dict(CLOSING, Bank=2_613_500 + 1_000_000)
    r = run(closing_assets=closing, closing_liabilities={"Bank loan": 1_000_000})
    assert r.status == "balanced"


# --- Assets sold --------------------------------------------------------------------
def test_gain_on_car_sold_is_an_inflow():
    case = golden_case(vehicles=[Vehicle("sold", "car", cost=1_800_000, sale_price=2_000_000)])
    closing = dict(CLOSING, Bank=2_613_500 + 2_000_000)
    del closing["Car"]
    r = run(case, closing_assets=closing)
    assert r.inflows["Gain on assets sold"] == 200_000
    assert r.status == "balanced"


def test_loss_on_asset_sold_is_an_outflow():
    case = golden_case(vehicles=[Vehicle("sold", "car", cost=1_800_000, sale_price=1_500_000)])
    closing = dict(CLOSING, Bank=2_613_500 + 1_500_000)
    del closing["Car"]
    r = run(case, closing_assets=closing)
    assert r.outflows["Loss on assets sold"] == 300_000
    assert r.status == "balanced"


# --- Income and outflows taken from the tax calculation ---------------------------------
def test_other_income_and_credits_flow_through():
    case = golden_case(bank_profit=80_000, bank_profit_tax_deducted=16_000,
                       rent_received=600_000, rent_property_tax=12_000,
                       donations=50_000)
    res = calculate(case)
    # Cash effect: +80,000 +600,000 -16,000 -12,000 -50,000 = +602,000
    closing = dict(CLOSING, Bank=2_613_500 + 602_000)
    r = reconcile(case, res, WealthInput(opening_assets=dict(OPENING), closing_assets=closing,
                                         household_expenses=1_200_000))
    assert r.status == "balanced", r.gap


def test_negative_amount_rejected():
    with pytest.raises(ValueError):
        run(household_expenses=-1)



def test_gift_receipt_flows_into_wealth():
    case = golden_case(receipts=[Receipt("gift", 500_000)])
    closing = dict(CLOSING, Bank=2_613_500 + 500_000)
    r = run(case, closing_assets=closing)
    assert r.inflows["Gifts received"] == 500_000
    assert r.status == "balanced"


def test_home_loan_markup_is_an_outflow():
    case = golden_case(home_loan_markup=300_000)
    res = calculate(case)
    # markup paid out of the bank; tax paid unchanged (the credit lowers tax due, not tax paid)
    closing = dict(CLOSING, Bank=2_613_500 - 300_000)
    r = reconcile(case, res, WealthInput(opening_assets=dict(OPENING), closing_assets=closing,
                                         household_expenses=1_200_000))
    assert r.outflows["Home-loan markup"] == 300_000
    assert r.status == "balanced"
