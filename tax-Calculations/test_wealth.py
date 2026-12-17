"""Run with:  python -m pytest -q"""
# pyright: reportArgumentType=false
import pytest

from calculator import Property, Receipt, Vehicle, calculate_income_tax, single
from wealth import DONATION_HEAD, FAMILY_HEAD, WealthInput, WealthItem, reconcile_wealth_statement


def golden_case(**changes):
    base = dict(gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
                employer_tax=272_400, zakat_deducted=9_500,
                properties=[Property("bought", "plot", cost=3_000_000, advance_tax_236k=45_000)],
                vehicles=[Vehicle("owned", "car", cost=1_800_000)])
    base.update(changes)
    return single(**base)


def assets(bank_close=2_613_500, **overrides):
    """The golden person's assets; overrides replace an item's (opening, closing) by description, None drops it."""
    items = {"Bank account": ("cash", 4_080_400, bank_close),
             "Car": ("motor_vehicle", 1_800_000, 1_800_000),
             "Gold": ("precious_possession", 300_000, 300_000),
             "Household effects": ("household_effects", 200_000, 200_000),
             "Plot": ("property", 0, 3_000_000)}
    out = []
    for desc, (head, o, c) in items.items():
        if desc in overrides:
            if overrides[desc] is None:
                continue
            o, c = overrides[desc]
        out.append(WealthItem(head, desc, o, c))
    return out


EXPENSES = {"vehicle": 240_000, "travel": 60_000, "electricity": 180_000, "water": 12_000, "gas": 36_000,
            "telephone": 48_000, "medical": 60_000, "functions": 84_000, "other": 480_000}   # = 1,200,000


def run(case=None, **wealth_changes):
    case = case or golden_case()
    w = dict(assets=assets(), expenses=dict(EXPENSES))
    w.update(wealth_changes)
    return reconcile_wealth_statement(case, calculate_income_tax(case), WealthInput(**w))


# --- Golden person -------------------------------------------------------------
def test_golden_wealth_balances_at_7_913_500():
    r = run()
    assert r.opening_net_assets == 6_380_400
    assert r.inflows == {"Salary (taxable + exempt)": 3_060_000}
    assert r.outflows == {"Personal expenses": 1_200_000, "Tax paid during the year": 317_400, "Zakat": 9_500}
    assert r.expected_closing == 7_913_500
    assert r.declared_closing == 7_913_500
    assert r.gap == 0 and r.status == "balanced" and r.hints == []


def test_within_100_rupees_still_balances():
    assert run(assets=assets(bank_close=2_613_580)).status == "balanced"


# --- IRIS views ---------------------------------------------------------------------
def test_assets_grouped_by_iris_heading():
    r = run(assets=assets() + [WealthItem("cash", "Cash in hand", 20_000, 20_000)])
    assert r.assets_by_head["Cash (non-business)"] == {"opening": 4_100_400, "closing": 2_633_500}
    assert r.assets_by_head["Property (non-business)"] == {"opening": 0, "closing": 3_000_000}


def test_iris_expenses_compute_the_donation_zakat_tax_line():
    r = run()
    assert r.iris_expenses[DONATION_HEAD] == 317_400 + 9_500          # tax paid + Zakat, never typed
    assert r.iris_expenses_total == 1_526_900                          # = all outflows
    assert r.iris_expenses_total == sum(r.outflows.values())


def test_life_insurance_typed_goes_into_the_donation_line():
    r = run(expenses=dict(EXPENSES, annuity_insurance_other=50_000), assets=assets(bank_close=2_563_500))
    assert r.iris_expenses[DONATION_HEAD] == 326_900 + 50_000
    assert r.status == "balanced"


def test_family_contribution_reduces_expenses():
    r = run(family_contribution=100_000, assets=assets(bank_close=2_713_500))
    assert r.outflows["Personal expenses"] == 1_100_000
    assert r.iris_expenses[FAMILY_HEAD] == -100_000
    assert r.status == "balanced"


def test_liabilities_by_heading():
    r = run(liabilities=[WealthItem("loan", "Car financing", 500_000, 300_000)],
            assets=assets(bank_close=2_413_500))                       # 200,000 principal repaid from the bank
    assert r.liabilities_by_head["Borrowing / loan"] == {"opening": 500_000, "closing": 300_000}
    assert r.status == "balanced"


# --- Gaps --------------------------------------------------------------------------
def test_understated_expenses_shows_shortfall():
    r = run(expenses=dict(EXPENSES, other=280_000))                    # 200,000 of spending left out
    assert r.gap == -200_000 and r.status == "shortfall"
    assert any("expenses" in h for h in r.hints)


def test_asset_at_market_value_shows_unexplained_increase():
    r = run(assets=assets(Gold=(300_000, 900_000)))                     # gold at today's price, not cost
    assert r.gap == 600_000 and r.status == "unexplained_increase"
    assert any("today's price" in h for h in r.hints)


def test_missing_asset_shows_shortfall():
    r = run(assets=assets(Gold=None))                                   # left out of BOTH years: cancels out
    assert r.gap == 0 and r.status == "balanced"
    r = run(assets=assets(Gold=(300_000, 0)))                           # left out of 30 June 2026 only
    assert r.gap == -300_000 and r.status == "shortfall"
    assert any("asset left out" in h for h in r.hints)


def test_figures_are_never_changed():
    r = run(expenses=dict(EXPENSES, other=280_000))
    assert r.outflows["Personal expenses"] == 1_000_000


# --- Inflows and outflows outside income ------------------------------------------
def test_gift_received_explains_extra_wealth():
    more = assets(bank_close=2_613_500 + 500_000)
    assert run(assets=more).status == "unexplained_increase"
    assert run(assets=more, gifts_received=500_000).status == "balanced"


def test_gift_given_explains_less_wealth():
    assert run(assets=assets(bank_close=2_513_500), gifts_given=100_000).status == "balanced"


def test_loan_taken_needs_no_inflow():
    r = run(assets=assets(bank_close=3_613_500), liabilities=[WealthItem("loan", "Bank loan", 0, 1_000_000)])
    assert r.status == "balanced"


# --- Assets sold --------------------------------------------------------------------
def test_gain_on_car_sold_is_an_inflow():
    case = golden_case(vehicles=[Vehicle("sold", "car", cost=1_800_000, sale_price=2_000_000)])
    r = run(case, assets=assets(bank_close=2_613_500 + 2_000_000, Car=(1_800_000, 0)))
    assert r.inflows["Gain on assets sold"] == 200_000
    assert r.status == "balanced"


def test_loss_on_asset_sold_is_an_outflow():
    case = golden_case(vehicles=[Vehicle("sold", "car", cost=1_800_000, sale_price=1_500_000)])
    r = run(case, assets=assets(bank_close=2_613_500 + 1_500_000, Car=(1_800_000, 0)))
    assert r.outflows["Loss on assets sold"] == 300_000
    assert r.status == "balanced"


# --- Income and outflows taken from the tax calculation ---------------------------------
def test_other_income_and_credits_flow_through():
    case = golden_case(bank_profit=80_000, bank_profit_tax_deducted=16_000,
                       rent_received=600_000, rent_property_tax=12_000, donations=50_000)
    # Cash effect: +80,000 +600,000 -16,000 -12,000 -50,000 = +602,000
    r = run(case, assets=assets(bank_close=2_613_500 + 602_000))
    assert r.status == "balanced", r.gap
    assert r.iris_expenses[DONATION_HEAD] == 317_400 + 16_000 + 9_500 + 50_000


def test_gift_receipt_flows_into_wealth():
    case = golden_case(receipts=[Receipt("gift", 500_000)])
    r = run(case, assets=assets(bank_close=2_613_500 + 500_000))
    assert r.inflows["Gifts received"] == 500_000 and r.status == "balanced"


def test_home_loan_markup_is_an_outflow():
    case = golden_case(home_loan_markup=300_000)
    r = run(case, assets=assets(bank_close=2_613_500 - 300_000))
    assert r.outflows["Home-loan markup"] == 300_000 and r.status == "balanced"


# --- Bad input -------------------------------------------------------------------------
def test_negative_amount_rejected():
    with pytest.raises(ValueError):
        run(expenses=dict(EXPENSES, other=-1))
    with pytest.raises(ValueError):
        WealthItem("cash", "Bank", -5, 0)


def test_unknown_heading_rejected():
    with pytest.raises(ValueError):
        run(assets=[WealthItem("crypto", "Wallet", 0, 10)])
    with pytest.raises(ValueError):
        run(expenses={"food": 100})


# --- Counted once: bill taxes and the VPS ------------------------------------------
def test_tax_inside_phone_and_electricity_bills_is_not_counted_twice():
    # Bills typed at what was paid, tax included: the tax comes out of the bill heads, not the balance
    case = golden_case(telecom_tax_paid=12_000, electricity_bills=[(40_000, 3_000)] * 2)
    r = run(case, assets=assets(bank_close=2_613_500))
    assert r.iris_expenses["Electricity"] == 180_000 - 6_000
    assert r.iris_expenses["Telephone / internet"] == 48_000 - 12_000
    assert r.outflows["Personal expenses"] == 1_200_000 - 18_000
    assert r.outflows["Tax paid during the year"] == 317_400 + 18_000
    assert r.status == "balanced"
    assert any("inside the bills" in s for s in r.steps)


def test_bill_tax_comes_out_of_other_when_bills_are_not_split():
    # Nisaab hands bills over under "other"
    exp = dict(EXPENSES, other=480_000 + 180_000 + 48_000, electricity=0, telephone=0)
    case = golden_case(telecom_tax_paid=12_000)
    r = run(case, expenses=exp)
    assert r.iris_expenses["Other personal / household expenses"] == 708_000 - 12_000
    assert r.outflows["Personal expenses"] == 1_200_000 - 12_000
    assert r.status == "balanced"


def test_vps_listed_as_an_investment_is_not_also_an_outflow():
    case = golden_case(vps_contribution=120_000)
    pension = WealthItem("investment", "VPS Meezan pension", 0, 120_000)
    r = run(case, assets=assets(bank_close=2_613_500 - 120_000 + calculate_income_tax(case).tax_paid - 317_400) + [pension])
    assert "Voluntary pension contribution" not in r.outflows
    assert r.iris_expenses[DONATION_HEAD] == calculate_income_tax(case).tax_paid + 9_500
    assert r.status == "balanced"


def test_vps_not_listed_is_still_an_outflow():
    case = golden_case(vps_contribution=120_000)
    r = run(case)
    assert r.outflows["Voluntary pension contribution"] == 120_000
