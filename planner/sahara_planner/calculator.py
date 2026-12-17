"""
SAHARA tax calculator for one tax year: the source of truth for the planner.

Every figure the planner shows comes from here, never from the learned policy. The law is not in this
file: slabs, caps, rates and dates live in rules/TY<year>.json, so a Finance Act change is a new rules
file plus a passing test run, not a code change.

Supported (anything else raises Unsupported with the reason):
  - a resident individual, salaried (salary is the only ordinary income) or a sole proprietor
    (taxable business profit given, already computed)
  - Zakat paid (s.60), one VPS contribution (s.63), one donation to a non-associate approved recipient (s.61)
  - at most one PSX share lot (s.37A) and one open plot (s.37(1A)), both sold whole, gain already computed,
    seller on the Active Taxpayers List
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parents[1] / "rules"


class Unsupported(ValueError):
    """The case is outside what the calculator can compute reliably. The message says why."""


def load_rules(tax_year: int) -> dict:
    path = RULES_DIR / f"TY{tax_year}.json"
    if not path.exists():
        raise Unsupported(f"no verified rules for tax year {tax_year}")
    return json.loads(path.read_text())


def tax_year_of(d: date) -> int:
    """Pakistan's tax year runs 1 July to 30 June and is named after the year it ends in."""
    return d.year + 1 if d.month >= 7 else d.year


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _f(x) -> Fraction:
    return Fraction(str(x))


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February -> 28 February
        return d.replace(year=d.year + n, day=28)


def holding_band(acquired: date, sold: date) -> int:
    """1 = held up to 1 year, 2 = more than 1 and up to 2 years, ... 7 = more than 6 years."""
    if sold <= acquired:
        raise Unsupported("sale date must be after the purchase date")
    for n in range(1, 7):
        if sold <= add_years(acquired, n):
            return n
    return 7


@dataclass
class AssetSale:
    acquired: date
    sold: date
    gain: float                 # taxable gain, already computed on the right basis (NCCPL for shares)
    consideration: float = 0.0  # sale price; needed for property advance tax
    atl: bool = True            # on the Active Taxpayers List at purchase and sale
    kind: str = "shares"        # "shares" or "open_plot"


@dataclass
class YearInput:
    tax_year: int
    kind: str                         # "salaried" or "business"
    income: float                     # taxable salary or taxable business profit for the year
    zakat: float = 0.0
    vps: float = 0.0
    donation: float = 0.0
    shares: AssetSale | None = None
    plot: AssetSale | None = None


@dataclass
class Line:
    label: str
    amount: float
    ref: str


@dataclass
class YearResult:
    tax_year: int
    taxable_income: float
    tax_before_credits: float
    vps_credit: float
    donation_credit: float
    ordinary_tax: float
    share_tax: float
    plot_tax: float
    total_tax: float
    advance_tax_on_plot_sale: float     # cash collected at sale (s.236C); adjustable against total_tax
    payable_at_filing: float            # total_tax - advance tax; negative = refund due after filing
    lines: list[Line] = field(default_factory=list)
    rules_version: str = ""


def calculate_slab_tax(income: Fraction, rows: list) -> Fraction:
    base, lower, rate = Fraction(0), Fraction(0), Fraction(0)
    for lo, b, r in rows:
        if income > lo or lo == 0:
            lower, base, rate = _f(lo), _f(b), _f(r)
    return base + rate * max(income - lower, Fraction(0))


def _gain_tax(sale: AssetSale, block: dict, tax_year: int, what: str) -> tuple[Fraction, str]:
    if tax_year_of(sale.sold) != tax_year:
        raise Unsupported(f"{what} sale date {sale.sold} is not in tax year {tax_year}")
    if block.get("atl_required") and not sale.atl:
        raise Unsupported(f"{what}: seller not on the Active Taxpayers List (not supported)")
    if sale.gain < 0:
        raise Unsupported(f"{what}: losses are not supported")
    declining = block.get("declining") or block.get("declining_open_plot")
    flat = block["flat"]
    if sale.acquired >= _d(flat["acquired_from"]):
        return _f(flat["rate"]), "flat rate (acquired on or after %s)" % flat["acquired_from"]
    start = _d(declining["acquired_from"]) if "acquired_from" in declining else None
    if (start and sale.acquired < start) or sale.acquired > _d(declining["acquired_to"]):
        raise Unsupported(f"{what}: acquired {sale.acquired}, outside the supported purchase dates")
    band = holding_band(sale.acquired, sale.sold)
    rate = _f(declining["rates_by_completed_band"][band - 1])
    held = "more than 6 years" if band == 7 else (f"more than {band - 1} and up to {band} years" if band > 1 else "up to 1 year")
    return rate, f"held {held}"


def calculate_yearly_tax(y: YearInput, rules: dict | None = None) -> YearResult:
    rules = rules or load_rules(y.tax_year)
    if rules["tax_year"] != y.tax_year:
        raise Unsupported("rules file is for a different tax year")
    if y.kind not in ("salaried", "business"):
        raise Unsupported(f"taxpayer kind {y.kind!r} not supported (salaried or business only)")
    for name in ("income", "zakat", "vps", "donation"):
        if getattr(y, name) < 0:
            raise Unsupported(f"{name} cannot be negative")

    lines: list[Line] = []
    income = _f(y.income)
    zakat = min(_f(y.zakat), income)
    B = income - zakat
    if y.kind == "business" and B > rules["surcharge"]["planner_scope_limit"]:
        raise Unsupported("non-salaried taxable income above Rs 10 million (surcharge) is outside the planner")
    lines.append(Line("Taxable income", float(income), "s.9 / s.12" if y.kind == "salaried" else "s.18"))
    if zakat:
        lines.append(Line("Less Zakat paid", -float(zakat), rules["zakat"]["ref"]))

    slabs = rules["slabs"][y.kind]
    A = calculate_slab_tax(B, slabs["rows"])
    lines.append(Line("Tax on taxable income (before credits)", float(A), slabs["ref"]))

    vps_credit = don_credit = Fraction(0)
    if B > 0:
        avg = A / B
        if y.vps:
            eligible = min(_f(y.vps), _f(rules["vps"]["cap_of_taxable_income"]) * B)
            vps_credit = avg * eligible
            lines.append(Line(f"Pension (VPS) credit on {float(eligible):,.0f}", -float(vps_credit), rules["vps"]["ref"]))
        if y.donation:
            eligible = min(_f(y.donation), _f(rules["donation"]["cap_of_taxable_income"]) * B)
            don_credit = avg * eligible
            lines.append(Line(f"Donation credit on {float(eligible):,.0f}", -float(don_credit), rules["donation"]["ref"]))
    credits = min(vps_credit + don_credit, A)
    if credits < vps_credit + don_credit:  # scale both down so they never exceed the tax
        k = credits / (vps_credit + don_credit)
        vps_credit, don_credit = vps_credit * k, don_credit * k
    ordinary = A - credits

    share_tax = plot_tax = advance = Fraction(0)
    if y.shares:
        if y.shares.kind != "shares":
            raise Unsupported("shares entry must be a share lot")
        rate, why = _gain_tax(y.shares, rules["shares"], y.tax_year, "shares")
        share_tax = rate * _f(y.shares.gain)
        lines.append(Line(f"Tax on share gain {y.shares.gain:,.0f} at {float(rate) * 100:g}% ({why})", float(share_tax), rules["shares"]["ref"]))
    if y.plot:
        if y.plot.kind != rules["property"]["supported_kind"]:
            raise Unsupported(f"property kind {y.plot.kind!r} not supported (open plot only)")
        if tax_year_of(y.plot.acquired) == y.tax_year:
            raise Unsupported("plot bought and sold in the same tax year (advance tax becomes minimum tax): not supported")
        rate, why = _gain_tax(y.plot, rules["property"], y.tax_year, "plot")
        plot_tax = rate * _f(y.plot.gain)
        adv = rules["property"]["advance_tax_on_sale"]
        advance = _f(adv["rate_of_gross_consideration"]) * _f(y.plot.consideration)
        lines.append(Line(f"Tax on plot gain {y.plot.gain:,.0f} at {float(rate) * 100:g}% ({why})", float(plot_tax), rules["property"]["ref"]))
        lines.append(Line("Advance tax collected at sale (adjustable)", float(advance), adv["ref"]))

    total = ordinary + share_tax + plot_tax
    lines.append(Line("Total tax for the year", float(total), ""))
    if advance:
        lines.append(Line("Less advance tax already paid at sale", -float(advance), rules["property"]["advance_tax_on_sale"]["ref"] + "(2)"))
        lines.append(Line("Payable at filing (negative = refund due)", float(total - advance), ""))
    r = lambda x: float(round(x, 2))
    return YearResult(y.tax_year, r(B), r(A), r(vps_credit), r(don_credit), r(ordinary), r(share_tax), r(plot_tax),
                      r(total), r(advance), r(total - advance), lines, f"TY{rules['tax_year']}")
