"""
SAHARA wealth statement reconciliation - Tax Year 2026.

The user supplies the facts, item by item under the IRIS wealth statement headings (s.116):
every asset and liability with its value on 30 June 2025 (opening) and 30 June 2026 (closing),
at cost; the personal expenses under the IRIS expense heads; and money that came in or went
out outside their income (inheritance, remittances, gifts given...).

This module does only the arithmetic. It never changes the user's figures to make the
statement balance: it reports the gap and which side it is on, so the user (helped by
the AI later) can look for real missing items.

    expected closing net assets = opening net assets + inflows - outflows
    gap = declared closing net assets - expected closing net assets

    gap > 0  -> wealth grew more than income explains (FBR may treat it as hidden income)
    gap < 0  -> less wealth than expected (assets left out, or expenses not entered)
    |gap| <= Rs 100 -> balances

Taken automatically from the tax calculation (the user should NOT enter these again):
    inflows:  gross salary (taxable + exempt), gross rent, bank profit, savings certificate
              profit, dividends, gain on any vehicle or property sold, gifts entered as receipts
    outflows: all tax paid during the year (employer, advance taxes, bills, tax deducted at
              source), Zakat, donations, voluntary pension contributions (unless the pension account
              is listed as an investment), home-loan markup,
              the property expenses claimed against rent, loss on any vehicle or property sold

The IRIS expense head "Donation, Zakat, annuity, profit on debt, life insurance, tax" is
therefore NOT typed by the user: it is built from those automatic figures, plus any life
insurance / annuity / other profit on debt the user enters separately. That way nothing is
counted twice. Likewise the tax charged on phone, internet and electricity bills is taken out of
the bill heads, because the bills the user paid already include it.

Loans need no entry as inflows or outflows: a loan taken raises cash and a liability by the
same amount, and repaying it lowers both. Only the interest paid is an expense. (A loan that
counts as income under s.39(3) is still a liability; it is not added again as an inflow.)

The headings come from IRIS filing guides (the Rules' printed form is a scanned image):
confirm the exact labels on IRIS.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from calculator import Result, TaxCase, fmt, rs

TOLERANCE = Decimal("100")
ZERO = Decimal("0")

# IRIS wealth statement headings (code -> IRIS label)
ASSET_HEADS = {
    "property": "Property (non-business)",
    "business_capital": "Business capital",
    "equipment": "Equipment (non-business)",
    "animal": "Animal (non-business)",
    "investment": "Investment (non-business)",           # shares, funds, certificates, prize bonds, loans given
    "motor_vehicle": "Motor vehicle (non-business)",
    "precious_possession": "Precious possession",         # gold, jewellery
    "household_effects": "Household effects",
    "personal_items": "Personal items",
    "cash": "Cash (non-business)",                        # bank balances and cash in hand
    "other": "Any other asset",
    "in_others_name": "Assets in others' name",           # spouse / minor children who don't file
}
LIABILITY_HEADS = {
    "mortgage": "Mortgage",
    "loan": "Borrowing / loan",
    "advance_received": "Advance received",
    "payable": "Credit / payable",
}
# Personal expense heads the user types (IRIS order). The Donation / Zakat / tax head is computed.
EXPENSE_HEADS = {
    "rent": "Rent",
    "rates_taxes": "Rates / taxes / charges / cess",
    "vehicle": "Vehicle running & maintenance",
    "travel": "Travelling",
    "electricity": "Electricity",
    "water": "Water",
    "gas": "Gas",
    "telephone": "Telephone / internet",
    "insurance_security": "Asset insurance / security",
    "medical": "Medical",
    "education": "Educational",
    "club": "Club",
    "functions": "Functions & gatherings",
    "annuity_insurance_other": "Life insurance, annuity, other profit on debt (not entered elsewhere)",
    "other": "Other personal / household expenses",
}
DONATION_HEAD = "Donation, Zakat, annuity, profit on debt, life insurance, tax, etc."
FAMILY_HEAD = "Less: contribution by family members"


def _amount(x, what: str) -> Decimal:
    v = rs(x)
    if v < 0:
        raise ValueError(f"{what} cannot be negative")
    return v


@dataclass
class WealthItem:
    """One asset or liability: its value on 30 June 2025 and 30 June 2026, at cost.
    Bought during the year: opening 0. Sold / repaid / given away: closing 0."""
    head: str
    description: str = ""
    opening: Decimal = ZERO
    closing: Decimal = ZERO

    def __post_init__(self):
        self.opening = _amount(self.opening, f"{self.description or self.head} (30 June 2025)")
        self.closing = _amount(self.closing, f"{self.description or self.head} (30 June 2026)")


@dataclass
class WealthInput:
    assets: list                                   # list[WealthItem], head in ASSET_HEADS
    liabilities: list = field(default_factory=list)   # list[WealthItem], head in LIABILITY_HEADS
    expenses: dict = field(default_factory=dict)   # {EXPENSE_HEADS code: amount}
    family_contribution: Decimal = ZERO            # expenses paid for the user by family members
    gifts_received: Decimal = ZERO                 # only gifts NOT already entered as receipts in the tax case
    inheritance: Decimal = ZERO
    remittances: Decimal = ZERO                    # money from family abroad
    other_inflows: Decimal = ZERO                  # anything else that came in and is not income
    gifts_given: Decimal = ZERO
    other_outflows: Decimal = ZERO
    # Net assets on last year's wealth statement. When given, the reconciliation starts from it (IRIS 703002)
    # instead of from the sum of the 30 June 2025 values. May be below zero.
    previous_net_assets: Optional[Decimal] = None

    def __post_init__(self):
        for item in self.assets:
            if item.head not in ASSET_HEADS:
                raise ValueError(f"unknown asset heading: {item.head}")
        for item in self.liabilities:
            if item.head not in LIABILITY_HEADS:
                raise ValueError(f"unknown liability heading: {item.head}")
        for code in self.expenses:
            if code not in EXPENSE_HEADS:
                raise ValueError(f"unknown expense heading: {code}")
        self.expenses = {k: _amount(v, EXPENSE_HEADS[k]) for k, v in self.expenses.items()}
        for name in ("family_contribution", "gifts_received", "inheritance", "remittances", "other_inflows",
                     "gifts_given", "other_outflows"):
            setattr(self, name, _amount(getattr(self, name), name))


@dataclass
class Reconciliation:
    opening_net_assets: Decimal
    inflows: dict
    outflows: dict
    expected_closing: Decimal
    declared_closing: Decimal
    gap: Decimal
    status: str                    # "balanced", "unexplained_increase" or "shortfall"
    assets_by_head: dict = field(default_factory=dict)        # IRIS label -> {"opening", "closing"}
    liabilities_by_head: dict = field(default_factory=dict)
    iris_expenses: dict = field(default_factory=dict)         # IRIS expense statement, label -> amount
    iris_expenses_total: Decimal = ZERO
    steps: list = field(default_factory=list)
    hints: list = field(default_factory=list)


def _by_head(items: list, heads: dict) -> dict:
    out: dict = {}
    for it in items:
        row = out.setdefault(heads[it.head], {"opening": ZERO, "closing": ZERO})
        row["opening"] += it.opening
        row["closing"] += it.closing
    return out


def reconcile_wealth_statement(case: TaxCase, result: Result, w: WealthInput) -> Reconciliation:
    steps = []

    open_assets = sum((a.opening for a in w.assets), ZERO)
    close_assets = sum((a.closing for a in w.assets), ZERO)
    open_liab = sum((x.opening for x in w.liabilities), ZERO)
    close_liab = sum((x.closing for x in w.liabilities), ZERO)
    opening = open_assets - open_liab
    declared = close_assets - close_liab
    steps.append(f"Opening net assets (30 June 2025): {fmt(open_assets)} assets - {fmt(open_liab)} liabilities "
                 f"= {fmt(opening)}")
    if w.previous_net_assets is not None:
        previous = Decimal(str(w.previous_net_assets))
        if previous != opening:
            steps.append(f"Last year's wealth statement says {fmt(previous)}; the reconciliation starts from that "
                         f"figure, as IRIS does (703002)")
        opening = previous

    # Gains and losses on assets sold
    gains = losses = ZERO
    for a in list(case.vehicles) + list(case.properties):
        if a.state == "sold":
            diff = a.sale_price - a.cost
            if diff >= 0:
                gains += diff
            else:
                losses += -diff

    # Tax collected through phone, internet and electricity bills is inside the bill amounts the user paid
    # (Nisaab's bank lines and typed bills alike), and it is already an outflow under "Tax paid". Take it
    # out of the bill heads so it is not counted twice.
    expenses = dict(w.expenses)
    bill_tax = {"electricity": result.electricity_minimum_tax + result.electricity_tax_adjustable,
                "telephone": result.telecom_tax}
    left = ZERO
    for head, tax in bill_tax.items():
        take = min(tax, expenses.get(head, ZERO))
        if take:
            expenses[head] = expenses[head] - take
        left += tax - take
    if left and expenses.get("other", ZERO):
        take = min(left, expenses["other"])
        expenses["other"] = expenses["other"] - take
        left -= take
    removed = sum(bill_tax.values(), ZERO) - left
    if removed:
        steps.append(f"Tax charged on your phone, internet and electricity bills {fmt(removed)} is inside the bills "
                     f"you paid; it is counted once, under tax paid, and taken out of personal expenses")

    # A VPS contribution buys an investment. If the pension account is listed as an asset, the money is
    # already in the closing wealth, so it is not also an outflow.
    vps_listed = any(a.head == "investment" and any(k in a.description.lower() for k in ("vps", "pension"))
                     for a in w.assets)
    vps_out = ZERO if vps_listed else case.vps_contribution
    if case.vps_contribution and vps_listed:
        steps.append(f"Voluntary pension contribution {fmt(case.vps_contribution)} is listed as an investment "
                     f"in the wealth statement, so it is not counted again as an outflow")

    typed_expenses = sum(expenses.values(), ZERO)
    household = typed_expenses - w.family_contribution

    inflows = {
        "Salary (taxable + exempt)": result.gross_salary,
        "Rent received": case.rent_received,
        "Bank profit": case.bank_profit,
        "Savings certificates profit": case.savings_certificate_profit,
        "Dividends": case.dividends,
        "Gain on shares / mutual funds sold": case.securities_gain,
        "Gain on assets sold": gains,
        "Gifts received": w.gifts_received + sum((rc.amount for rc in case.receipts if rc.kind == "gift"), ZERO),
        "Inheritance": w.inheritance,
        "Remittances from family": w.remittances,
        "Other inflows": w.other_inflows,
    }
    property_expenses = (case.rent_property_tax + case.rent_insurance + case.rent_loan_profit
                         + case.rent_admin_costs + case.rent_other_deductions)
    outflows = {
        "Personal expenses": household,
        "Tax paid during the year": result.tax_paid,
        "Zakat": result.zakat,
        "Donations": case.donations + case.donations_to_associate,
        "Voluntary pension contribution": vps_out,
        "Home-loan markup": case.home_loan_markup,
        "Property expenses (against rent)": property_expenses,
        "Loss on assets sold": losses,
        "Gifts given": w.gifts_given,
        "Other outflows": w.other_outflows,
    }
    inflows = {k: v for k, v in inflows.items() if v}
    outflows = {k: v for k, v in outflows.items() if v}
    total_in = sum(inflows.values(), ZERO)
    total_out = sum(outflows.values(), ZERO)

    steps.append("Inflows: " + "; ".join(f"{k} {fmt(v)}" for k, v in inflows.items())
                 + f"; total {fmt(total_in)}")
    steps.append("Outflows: " + "; ".join(f"{k} {fmt(v)}" for k, v in outflows.items())
                 + f"; total {fmt(total_out)}")

    expected = opening + total_in - total_out
    gap = declared - expected
    steps.append(f"Expected closing net assets: {fmt(opening)} + {fmt(total_in)} - {fmt(total_out)} "
                 f"= {fmt(expected)}")
    steps.append(f"Declared closing net assets (30 June 2026): {fmt(close_assets)} assets - "
                 f"{fmt(close_liab)} liabilities = {fmt(declared)}")

    # IRIS personal expense statement: typed heads + the computed Donation / Zakat / tax line
    iris = {EXPENSE_HEADS[k]: expenses.get(k, ZERO) for k in EXPENSE_HEADS if k != "annuity_insurance_other"}
    iris[DONATION_HEAD] = (result.tax_paid + result.zakat + case.donations + case.donations_to_associate
                           + vps_out + case.home_loan_markup
                           + w.expenses.get("annuity_insurance_other", ZERO))
    iris[FAMILY_HEAD] = -w.family_contribution
    iris_total = sum(iris.values(), ZERO)

    hints = []
    if abs(gap) <= TOLERANCE:
        status = "balanced"
        steps.append(f"Difference {fmt(gap)}: the wealth statement balances")
    elif gap > 0:
        status = "unexplained_increase"
        steps.append(f"Difference {fmt(gap)}: your wealth grew more than your income and inflows explain")
        hints = [
            "A figure on the board entered too high, e.g. tax paid, Zakat or donations (check for an extra zero)",
            "A gift, inheritance or remittance received but not entered",
            "Money from selling something (and the gain) not entered",
            "A loan taken but not listed as a liability on 30 June 2026",
            "An asset valued at today's price instead of what you paid for it",
            "Expenses paid for you by family members not entered",
            "Opening figures that do not match last year's wealth statement",
        ]
    else:
        status = "shortfall"
        steps.append(f"Difference {fmt(gap)}: you declared {fmt(-gap)} less wealth than your income explains")
        hints = [
            "Personal expenses not fully entered (school fees, travel, fuel, functions, medical)",
            "An asset left out on 30 June 2026 (a bank account, cash at home, a prize bond)",
            "A gift given or a loan given to someone not entered",
            "A liability on 30 June 2026 that was already repaid",
        ]

    return Reconciliation(
        opening_net_assets=opening, inflows=inflows, outflows=outflows, expected_closing=expected,
        declared_closing=declared, gap=gap, status=status,
        assets_by_head=_by_head(w.assets, ASSET_HEADS), liabilities_by_head=_by_head(w.liabilities, LIABILITY_HEADS),
        iris_expenses=iris, iris_expenses_total=iris_total, steps=steps, hints=hints,
    )


def show(r: Reconciliation) -> str:
    out = "\n".join(r.steps)
    if r.hints:
        out += "\n\nThings to check (find real missing items; never adjust figures just to balance):\n- "
        out += "\n- ".join(r.hints)
    return out


if __name__ == "__main__":
    from calculator import Property, Vehicle, calculate_income_tax, single

    case = single(
        gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
        employer_tax=272_400, zakat_deducted=9_500,
        properties=[Property("bought", "plot", cost=rs(3_000_000), advance_tax_236k=rs(45_000))],
        vehicles=[Vehicle("owned", "car", cost=rs(1_800_000))],
    )
    result = calculate_income_tax(case)
    wealth = WealthInput(
        assets=[WealthItem("cash", "Bank account", rs(4_080_400), rs(2_613_500)),
                WealthItem("motor_vehicle", "Car", rs(1_800_000), rs(1_800_000)),
                WealthItem("precious_possession", "Gold", rs(300_000), rs(300_000)),
                WealthItem("household_effects", "Furniture and appliances", rs(200_000), rs(200_000)),
                WealthItem("property", "Plot", rs(0), rs(3_000_000))],
        expenses={"vehicle": 240_000, "travel": 60_000, "electricity": 180_000, "water": 12_000, "gas": 36_000,
                  "telephone": 48_000, "medical": 60_000, "functions": 84_000, "other": 480_000},
    )
    r = reconcile_wealth_statement(case, result, wealth)
    print("=== Golden person: wealth statement ===")
    print(show(r))
    print("\nIRIS assets by heading (30 Jun 2025 -> 30 Jun 2026):")
    for head, v in r.assets_by_head.items():
        print(f"  {head}: {fmt(v['opening'])} -> {fmt(v['closing'])}")
    print("\nIRIS personal expenses:")
    for head, v in r.iris_expenses.items():
        if v:
            print(f"  {head}: {fmt(v)}")
    print(f"  Total: {fmt(r.iris_expenses_total)}")
