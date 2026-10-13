"""
SAHARA wealth statement reconciliation - Tax Year 2026.

The user supplies the facts: what they owned and owed on 30 June 2025 (opening) and
30 June 2026 (closing), their household expenses, and money that came in or went out
outside their income (gifts, inheritance, remittances).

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
              source), Zakat, donations, voluntary pension contributions, home-loan markup,
              the property expenses claimed against rent, loss on any vehicle or property sold

Loans need no entry here: a loan taken raises cash and a liability by the same amount,
and repaying it lowers both. Only the interest paid is an expense. (A loan that counts as
income under s.39(3) is still a liability; it is not added again as an inflow.)

School fees are part of household expenses: the user includes them there.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from calculator import Result, TaxCase, fmt, rs

TOLERANCE = Decimal("100")


def _total(items) -> Decimal:
    """Accepts a number or a {label: amount} dict."""
    if isinstance(items, dict):
        values = [rs(v) for v in items.values()]
    else:
        values = [rs(items)]
    for v in values:
        if v < 0:
            raise ValueError("wealth statement amounts cannot be negative")
    return sum(values, Decimal("0"))


@dataclass
class WealthInput:
    opening_assets: dict                      # {label: amount} on 30 June 2025, at cost
    closing_assets: dict                      # {label: amount} on 30 June 2026, at cost
    opening_liabilities: dict = field(default_factory=dict)
    closing_liabilities: dict = field(default_factory=dict)
    household_expenses: object = 0           # number or {category: amount}; excludes tax, Zakat, donations
    gifts_received: Decimal = Decimal("0")    # only gifts NOT already entered as receipts in the tax case
    inheritance: Decimal = Decimal("0")
    remittances: Decimal = Decimal("0")       # money from family abroad
    other_inflows: Decimal = Decimal("0")     # anything else that came in and is not income
    gifts_given: Decimal = Decimal("0")
    other_outflows: Decimal = Decimal("0")

    def __post_init__(self):
        for name in ("gifts_received", "inheritance", "remittances", "other_inflows",
                     "gifts_given", "other_outflows"):
            value = rs(getattr(self, name))
            if value < 0:
                raise ValueError(f"{name} cannot be negative")
            setattr(self, name, value)


@dataclass
class Reconciliation:
    opening_net_assets: Decimal
    inflows: dict
    outflows: dict
    expected_closing: Decimal
    declared_closing: Decimal
    gap: Decimal
    status: str                    # "balanced", "unexplained_increase" or "shortfall"
    steps: list = field(default_factory=list)
    hints: list = field(default_factory=list)


def reconcile(case: TaxCase, result: Result, w: WealthInput) -> Reconciliation:
    steps = []

    opening = _total(w.opening_assets) - _total(w.opening_liabilities)
    declared = _total(w.closing_assets) - _total(w.closing_liabilities)
    steps.append(f"Opening net assets (30 June 2025): {fmt(_total(w.opening_assets))} assets - "
                 f"{fmt(_total(w.opening_liabilities))} liabilities = {fmt(opening)}")

    # Gains and losses on assets sold
    gains = losses = Decimal("0")
    for a in list(case.vehicles) + list(case.properties):
        if a.state == "sold":
            diff = a.sale_price - a.cost
            if diff >= 0:
                gains += diff
            else:
                losses += -diff

    inflows = {
        "Salary (taxable + exempt)": result.gross_salary,
        "Rent received": case.rent_received,
        "Bank profit": case.bank_profit,
        "Savings certificates profit": case.savings_certificate_profit,
        "Dividends": case.dividends,
        "Gain on assets sold": gains,
        "Gifts received": w.gifts_received + sum((rc.amount for rc in case.receipts if rc.kind == "gift"),
                                                 Decimal("0")),
        "Inheritance": w.inheritance,
        "Remittances from family": w.remittances,
        "Other inflows": w.other_inflows,
    }
    property_expenses = (case.rent_property_tax + case.rent_insurance + case.rent_loan_profit
                         + case.rent_admin_costs + case.rent_other_deductions)
    outflows = {
        "Household expenses": _total(w.household_expenses),
        "Tax paid during the year": result.tax_paid,
        "Zakat": result.zakat,
        "Donations": case.donations + case.donations_to_associate,
        "Voluntary pension contribution": case.vps_contribution,
        "Home-loan markup": case.home_loan_markup,
        "Property expenses (against rent)": property_expenses,
        "Loss on assets sold": losses,
        "Gifts given": w.gifts_given,
        "Other outflows": w.other_outflows,
    }
    inflows = {k: v for k, v in inflows.items() if v}
    outflows = {k: v for k, v in outflows.items() if v}
    total_in = sum(inflows.values(), Decimal("0"))
    total_out = sum(outflows.values(), Decimal("0"))

    steps.append("Inflows: " + "; ".join(f"{k} {fmt(v)}" for k, v in inflows.items())
                 + f"; total {fmt(total_in)}")
    steps.append("Outflows: " + "; ".join(f"{k} {fmt(v)}" for k, v in outflows.items())
                 + f"; total {fmt(total_out)}")

    expected = opening + total_in - total_out
    gap = declared - expected
    steps.append(f"Expected closing net assets: {fmt(opening)} + {fmt(total_in)} - {fmt(total_out)} "
                 f"= {fmt(expected)}")
    steps.append(f"Declared closing net assets (30 June 2026): {fmt(_total(w.closing_assets))} assets - "
                 f"{fmt(_total(w.closing_liabilities))} liabilities = {fmt(declared)}")

    hints = []
    if abs(gap) <= TOLERANCE:
        status = "balanced"
        steps.append(f"Difference {fmt(gap)}: the wealth statement balances")
    elif gap > 0:
        status = "unexplained_increase"
        steps.append(f"Difference {fmt(gap)}: your wealth grew more than your income and inflows explain")
        hints = [
            "A gift, inheritance or remittance received but not entered",
            "Money from selling something (and the gain) not entered",
            "A loan taken but not listed as a liability on 30 June 2026",
            "An asset valued at today's price instead of what you paid for it",
            "Opening figures that do not match last year's wealth statement",
        ]
    else:
        status = "shortfall"
        steps.append(f"Difference {fmt(gap)}: you declared {fmt(-gap)} less wealth than your income explains")
        hints = [
            "Household expenses not fully entered (school fees, travel, fuel, functions, medical)",
            "An asset left out on 30 June 2026 (a bank account, cash at home, a prize bond)",
            "A gift given or a loan given to someone not entered",
            "A liability on 30 June 2026 that was already repaid",
        ]

    return Reconciliation(opening, inflows, outflows, expected, declared, gap, status, steps, hints)


def show(r: Reconciliation) -> str:
    out = "\n".join(r.steps)
    if r.hints:
        out += "\n\nThings to check (find real missing items; never adjust figures just to balance):\n- "
        out += "\n- ".join(r.hints)
    return out


if __name__ == "__main__":
    from calculator import Property, Vehicle, calculate, single

    case = single(
        gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
        employer_tax=272_400, zakat_deducted=9_500,
        properties=[Property("bought", "plot", cost=rs(3_000_000), advance_tax_236k=rs(45_000))],
        vehicles=[Vehicle("owned", "car", cost=rs(1_800_000))],
    )
    result = calculate(case)
    wealth = WealthInput(
        opening_assets={"Bank": 4_080_400, "Car": 1_800_000, "Gold": 300_000, "Household effects": 200_000},
        closing_assets={"Bank": 2_613_500, "Car": 1_800_000, "Gold": 300_000, "Household effects": 200_000,
                        "Plot": 3_000_000},
        household_expenses=1_200_000,
    )
    print("=== Golden person: wealth statement ===")
    print(show(reconcile(case, result, wealth)))
