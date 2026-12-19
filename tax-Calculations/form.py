"""
SAHARA tax form - the contract between the questionnaire / AI and the calculator.

Rules:
  1. Every amount is either UNANSWERED (null) or a real answer. 0 is a real answer
     ("my employer deducted nothing"); null means "we don't know yet".
  2. Four gate questions first: any hand-off answer stops everything with a reason.
  3. Each of the 11 base questions must be answered yes or no. A "yes" opens its
     section, and everything in an opened section must be answered.
  4. Nothing is calculated until the tax part is complete AND the user has confirmed
     the plain-language summary (confirmed = true).
  5. Each amount may carry its source. A plain number means the user typed it. A figure
     read from a document must name the document and quote the line it came from.
     (The AI layer will only ever fill amounts with a document source, or ask the user.)
  6. Code checks for contradictions (block) and unusual figures (warnings shown on the
     confirm screen) before calculating.

Main entry point:  process_tax_return(form) -> dict  (JSON-ready; the API returns it as-is)
    status: "handoff" | "invalid" | "incomplete" | "needs_confirmation" | "calculated"
"""
from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

import tables as T
from calculator import (Arrear, Employer, HandOff, Property, Receipt, TaxCase, Vehicle, calculate_income_tax,
                        calculate_exempt_medical, fmt, calculate_slab_tax, whole)
from wealth import ASSET_HEADS, EXPENSE_HEADS, LIABILITY_HEADS, WealthInput, WealthItem, reconcile_wealth_statement


# ---------------------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------------------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")   # unknown fields are rejected, not ignored


class Source(_Strict):
    kind: Literal["user", "document"] = "user"
    document: Optional[str] = None      # e.g. "Salary certificate - Employer A"
    quote: Optional[str] = None         # the text the figure was read from

    @model_validator(mode="after")
    def _document_needs_quote(self):
        if self.kind == "document" and not (self.document and self.quote):
            raise ValueError("a figure read from a document needs the document name and the line it came from")
        return self


class Amount(_Strict):
    value: Decimal = Field(ge=0)
    source: Source = Field(default_factory=Source)

    @model_validator(mode="before")
    @classmethod
    def _bare_number(cls, v):
        if isinstance(v, bool):
            raise ValueError("expected an amount, not true/false")
        if isinstance(v, (int, float, str, Decimal)):
            return {"value": v}
        return v


class SignedAmount(Amount):
    """An amount that may be below zero: net assets, when debts were more than assets."""
    value: Decimal


Amt = Optional[Amount]          # None = not answered
ZERO = Decimal("0")


def _rs(n: Decimal) -> str:
    return f"Rs {'-' if n < 0 else ''}{abs(n):,.0f}"


def val(a: Amt) -> Decimal:
    return a.value if a is not None else Decimal("0")


# ---------------------------------------------------------------------------------------
# The form
# ---------------------------------------------------------------------------------------
class Gates(_Strict):
    resident: Optional[bool] = None                 # 183+ days in Pakistan, Jul 2025 - Jun 2026
    pensioner: Optional[bool] = None
    business_or_freelance: Optional[bool] = None
    foreign_over_limit: Optional[bool] = None       # foreign income > USD 10,000 or assets > USD 100,000


class Answers(_Strict):
    filed_last_year: Optional[bool] = None          # Q1
    filed_on_time: Optional[bool] = None            #    follow-up when Q1 = yes
    changed_jobs: Optional[bool] = None             # Q2
    bonus_or_arrears: Optional[bool] = None         # Q3
    married_or_children: Optional[bool] = None      # Q4
    vehicles: Optional[bool] = None                 # Q5
    property: Optional[bool] = None                 # Q6
    other_income: Optional[bool] = None             # Q7
    zakat_donations_pension: Optional[bool] = None  # Q8
    loans: Optional[bool] = None                    # Q9
    gifts: Optional[bool] = None                    # Q10
    other_assets: Optional[bool] = None             # Q11


class EmployerForm(_Strict):
    label: str = ""
    gross_salary: Amt = None
    basic_salary: Amt = None
    medical_allowance: Amt = None
    medical_reimbursed: Optional[bool] = None       # asked only when medical allowance > 0
    tax_deducted: Amt = None
    ntn: str = ""                                   # for IRIS only (Add Employer), optional


class ArrearForm(_Strict):
    tax_year: Optional[int] = None
    amount: Amt = None
    that_year_taxable_income: Amt = None


class SalaryExtras(_Strict):                        # Q3
    arrears_received: Optional[bool] = None
    arrears: list[ArrearForm] = []


class Family(_Strict):                              # Q4
    children: Optional[int] = Field(default=None, ge=0)
    school_fees_paid: Amt = None


class VehicleForm(_Strict):                         # Q5
    label: str = ""
    kind: Optional[Literal["car", "motorcycle", "other"]] = None
    state: Optional[Literal["owned", "bought", "sold"]] = None
    cost: Amt = None
    sale_price: Amt = None                          # sold
    advance_tax_231b: Amt = None                    # bought
    token_tax_234: Amt = None                       # cars owned or bought
    # For IRIS only (the Motor Vehicle dialog and the 231B line), optional: the extension asks for any left empty
    reg_no: str = ""
    make: str = ""
    model: str = ""
    engine_cc: Optional[int] = Field(default=None, ge=0)


class PropertyForm(_Strict):                        # Q6
    label: str = ""
    kind: Optional[Literal["plot", "house", "flat", "other"]] = None
    state: Optional[Literal["owned", "bought", "sold"]] = None
    cost: Amt = None
    sale_price: Amt = None                          # sold
    advance_tax_236k: Amt = None                    # bought
    advance_tax_236c: Amt = None                    # sold
    bought_this_year: Optional[bool] = None         # sold
    sold_on: str = ""                               # sold: DD/MM/YYYY (only needed near a holding-period edge)
    on_atl_at_sale: Optional[bool] = None           # sold: on the Active Taxpayers List on the date of sale
                                                    # (empty: yes if last year's return was filed on time)
    acquired_on: str = ""                           # DD/MM/YYYY; for a sale it sets the capital gain rate
    # For IRIS only (the Property Information dialog), optional
    iris_type: str = ""                             # Residential / Commercial / Agricultural / Industrial Property
    area_unit: str = ""                             # Marla, Kanal, Acre, Square Foot, Square Meter, Square Yard
    area: str = ""
    province: str = ""
    district: str = ""
    city: str = ""
    plot_no: str = ""
    sector: str = ""


class RentForm(_Strict):
    property: str = ""                              # which property is rented out (its name on the board), optional
    rent_received: Amt = None
    tax_deducted_by_tenant: Amt = None
    property_tax: Amt = None                        # optional deductions (0 if left empty)
    insurance: Amt = None
    loan_profit: Amt = None
    admin_costs: Amt = None
    other_deductions: Amt = None


class FinalTaxIncome(_Strict):
    amount: Amt = None
    tax_deducted: Amt = None


class DividendForm(FinalTaxIncome):
    rate: Optional[Decimal] = Field(default=None, ge=0, le=100)   # only if the certificate shows another rate


class SecuritiesSold(_Strict):
    """Shares or mutual fund units sold (s.37A). The gain and the tax come from the NCCPL capital gains certificate
    or the fund's statement: NCCPL / the fund works the gain out per holding period and deducts the tax, so SAHARA
    takes both as they are and does not recompute them."""
    gain: Amt = None
    tax_deducted: Amt = None


class CapitalLossForm(_Strict):
    """A capital loss from an earlier year not yet set off (s.59): carried forward up to six tax years, set off only
    against capital gains. IRIS: Capital Gain > Adjustments, one line per year (2021-2025 on the TY2026 return)."""
    tax_year: Optional[int] = None
    amount: Amt = None


class OtherIncome(_Strict):                         # Q7
    rent: Optional[RentForm] = None
    bank_profit: Optional[FinalTaxIncome] = None
    savings_certificates: Optional[FinalTaxIncome] = None
    dividends: Optional[DividendForm] = None
    securities_sold: Optional[SecuritiesSold] = None
    remittances: Amt = None                         # money from family abroad: wealth statement only
    capital_losses: list[CapitalLossForm] = []      # earlier years' capital losses not yet set off (s.59)

    def has_any(self) -> bool:
        return bool(self.capital_losses) or any(x is not None for x in (
            self.rent, self.bank_profit, self.savings_certificates, self.dividends, self.securities_sold,
            self.remittances))


class Contributions(_Strict):                       # Q8
    zakat_deducted: Amt = None
    donations: Amt = None
    donations_to_associate: Amt = None              # optional
    vps_contribution: Amt = None


class ReceiptForm(_Strict):
    label: str = ""
    amount: Amt = None
    from_relative: Optional[bool] = None            # gifts only
    through_bank: Optional[bool] = None
    giver_has_ntn: Optional[bool] = None
    cnic: str = ""                                  # gifts, for IRIS only (it looks the name up), optional


class Loans(_Strict):                               # Q9 (repaid / given loans live in the wealth statement)
    loans_taken: list[ReceiptForm] = []
    has_home_loan: Optional[bool] = None
    home_loan_markup: Amt = None


class Gifts(_Strict):                               # Q10
    gifts_received: list[ReceiptForm] = []
    inheritance: Amt = None
    gifts_given: Amt = None


class ElectricityBill(_Strict):
    month: str = ""
    bill: Amt = None
    tax: Amt = None


class Bills(_Strict):                               # always asked
    telecom_tax_paid: Amt = None
    electricity_tax_charged: Optional[bool] = None
    electricity_bills: list[ElectricityBill] = []
    phone_number: str = ""                          # for IRIS only, optional
    electricity_ref: str = ""                       # for IRIS only, optional


AssetHead = Literal["property", "business_capital", "equipment", "animal", "investment", "motor_vehicle",
                    "precious_possession", "household_effects", "personal_items", "cash", "other", "in_others_name"]
LiabilityHead = Literal["mortgage", "loan", "advance_received", "payable"]


class AssetItemForm(_Strict):
    """One asset under its IRIS heading, at cost. Bought this year: opening 0. Sold / given away: closing 0."""
    head: Optional[AssetHead] = None
    description: str = ""                           # e.g. "Meezan Bank current account", "Plot, DHA Lahore"
    opening: Amt = None                             # 30 June 2025
    closing: Amt = None                             # 30 June 2026


class LiabilityItemForm(_Strict):
    head: Optional[LiabilityHead] = None
    description: str = ""
    opening: Amt = None
    closing: Amt = None


class ExpensesForm(_Strict):
    """Personal expenses for the year under the IRIS heads. Tax, Zakat, donations, pension contributions and
    home-loan markup are NOT entered here: they come from the tax calculation."""
    rent: Amt = None
    rates_taxes: Amt = None
    vehicle: Amt = None
    travel: Amt = None
    electricity: Amt = None
    water: Amt = None
    gas: Amt = None
    telephone: Amt = None
    insurance_security: Amt = None
    medical: Amt = None
    education: Amt = None
    club: Amt = None
    functions: Amt = None
    annuity_insurance_other: Amt = None             # life insurance, annuity, other profit on debt
    other: Amt = None
    family_contribution: Amt = None                 # paid for you by family members


class WealthForm(_Strict):
    assets: list[AssetItemForm] = []
    liabilities: list[LiabilityItemForm] = []
    expenses: ExpensesForm = ExpensesForm()
    other_inflows: Amt = None
    other_outflows: Amt = None
    # "Net Assets Current Year" on last year's wealth statement (30 June 2025). IRIS's 703002 is this figure,
    # so the reconciliation starts from it; the 30 June 2025 values above are checked against it.
    previous_net_assets: Optional[SignedAmount] = None


class TaxForm(_Strict):
    tax_year: Literal[2026] = 2026
    gates: Gates = Gates()
    answers: Answers = Answers()
    employers: list[EmployerForm] = []
    salary_extras: Optional[SalaryExtras] = None
    family: Optional[Family] = None
    vehicles: list[VehicleForm] = []
    properties: list[PropertyForm] = []
    other_income: Optional[OtherIncome] = None
    contributions: Optional[Contributions] = None
    loans: Optional[Loans] = None
    gifts: Optional[Gifts] = None
    bills: Bills = Bills()
    other_tax_paid: Amt = None                      # any other adjustable tax paid (e.g. challan)
    wealth: Optional[WealthForm] = None
    confirmed: bool = False


# ---------------------------------------------------------------------------------------
# Checking the form
# ---------------------------------------------------------------------------------------
GATES = {
    "resident": ("Did you live in Pakistan for 183 days or more between 1 July 2025 and 30 June 2026?",
                 False, "You were not resident in Pakistan for the tax year. Non-resident returns are not "
                        "covered yet; please consult a tax adviser."),
    "pensioner": ("Are you retired or receiving a pension?",
                  True, "Pension income is not covered yet; please consult a tax adviser."),
    "business_or_freelance": ("Do you have freelance or business income?",
                              True, "Business and freelance income are not covered yet; please consult a "
                                    "tax adviser."),
    "foreign_over_limit": ("Do you have foreign income over USD 10,000 or foreign assets over USD 100,000?",
                           True, "Foreign income or assets above these limits need a separate foreign "
                                 "assets statement (s.116A), which is not covered yet; please consult a "
                                 "tax adviser."),
}

QUESTIONS = {
    "filed_last_year": "Did you file a tax return last year?",
    "changed_jobs": "Did you change jobs or work for more than one employer?",
    "bonus_or_arrears": "Did you get a bonus or arrears?",
    "married_or_children": "Are you married or do you have children?",
    "vehicles": "Do you own, or did you buy or sell, a vehicle?",
    "property": "Do you own, or did you buy or sell, any property?",
    "other_income": "Did you earn anything besides your salary, or sell shares or mutual fund units?",
    "zakat_donations_pension": "Did you pay Zakat, donate, or contribute to a voluntary pension?",
    "loans": "Did you take, repay or give any loan?",
    "gifts": "Did you receive or give a gift or inheritance?",
    "other_assets": "Do you have cash at home, gold, shares, mutual funds or prize bonds?",
}


@dataclasses.dataclass
class Issue:
    field: str
    message: str


@dataclasses.dataclass
class Check:
    missing: list = dataclasses.field(default_factory=list)          # blocks the tax calculation
    wealth_missing: list = dataclasses.field(default_factory=list)   # blocks only the wealth check
    errors: list = dataclasses.field(default_factory=list)           # contradictions: block
    warnings: list = dataclasses.field(default_factory=list)         # unusual: shown, do not block
    handoff: Optional[str] = None

    def miss(self, field, message):
        self.missing.append(Issue(field, message))

    def need(self, field, value, message) -> bool:
        if value is None:
            self.miss(field, message)
            return False
        return True

    def err(self, field, message):
        self.errors.append(Issue(field, message))

    def warn(self, field, message):
        self.warnings.append(Issue(field, message))


def check_tax_form(form: TaxForm) -> Check:
    c = Check()
    for key, (question, stop_when, reason) in GATES.items():
        answer = getattr(form.gates, key)
        if answer is None:
            c.miss(f"gates.{key}", question)
        elif answer == stop_when:
            c.handoff = reason
            return c

    a = form.answers
    for key, question in QUESTIONS.items():
        if getattr(a, key) is None:
            c.miss(f"answers.{key}", question)
    if a.filed_last_year and a.filed_on_time is None:
        c.miss("answers.filed_on_time", "Did you file last year's return on time?")

    _check_employers(form, c)
    _check_salary_extras(form, c)
    _check_family(form, c)
    _check_vehicles(form, c)
    _check_properties(form, c)
    _check_other_income(form, c)
    _check_contributions(form, c)
    _check_loans(form, c)
    _check_gifts(form, c)
    _check_bills(form, c)
    _check_wealth_section(form, c)
    return c


def _check_employers(form, c):
    emps, a = form.employers, form.answers
    if not emps:
        c.miss("employers", "Add your salary certificate: gross salary, basic salary, medical allowance "
                            "and tax deducted.")
    if a.changed_jobs is True and len(emps) == 1:
        c.miss("employers[1]", "You changed jobs or had two employers: add the salary certificate from "
                               "the other employer.")
    if a.changed_jobs is False and len(emps) > 1:
        c.err("employers", f"You said you had one employer, but {len(emps)} salary certificates are entered.")

    for i, e in enumerate(emps):
        p, name = f"employers[{i}]", e.label or f"Employer {i + 1}"
        c.need(f"{p}.gross_salary", e.gross_salary, f"{name}: gross salary for the year (salary certificate).")
        c.need(f"{p}.basic_salary", e.basic_salary, f"{name}: basic salary for the year.")
        c.need(f"{p}.medical_allowance", e.medical_allowance,
               f"{name}: medical allowance for the year; enter 0 if none.")
        c.need(f"{p}.tax_deducted", e.tax_deducted,
               f"{name}: tax deducted by the employer (salary certificate); enter 0 if none.")
        if e.medical_allowance is not None and e.medical_allowance.value > 0 and e.medical_reimbursed is None:
            c.miss(f"{p}.medical_reimbursed", f"{name}: does this employer also give free medical treatment "
                                              "or reimburse medical bills?")
        if e.gross_salary and e.basic_salary and e.basic_salary.value > e.gross_salary.value:
            c.err(f"{p}.basic_salary", f"{name}: basic salary is more than gross salary.")
        if e.gross_salary and e.medical_allowance and e.medical_allowance.value > e.gross_salary.value:
            c.err(f"{p}.medical_allowance", f"{name}: medical allowance is more than gross salary.")

    # One employer for the whole year: tax deducted should be close to the slab tax on that salary
    if len(emps) == 1:
        e = emps[0]
        if None not in (e.gross_salary, e.basic_salary, e.medical_allowance, e.tax_deducted):
            exempt = calculate_exempt_medical(e.medical_allowance.value, e.basic_salary.value, bool(e.medical_reimbursed))
            expected = whole(calculate_slab_tax(e.gross_salary.value - exempt)[0])
            deducted = e.tax_deducted.value
            if abs(deducted - expected) > max(Decimal("5000"), expected * Decimal("0.2")):
                c.warn("employers[0].tax_deducted",
                       f"Tax deducted ({fmt(deducted)}) is quite different from what this salary usually gives "
                       f"(about {fmt(expected)}). Check the figure on your salary certificate.")


def _check_salary_extras(form, c):
    a, s = form.answers, form.salary_extras
    if a.bonus_or_arrears is True:
        if s is None or s.arrears_received is None:
            c.miss("salary_extras.arrears_received",
                   "Was any of your salary this year for an earlier year (arrears)? A bonus needs no entry: "
                   "it is already in your gross salary.")
            return
        if s.arrears_received and not s.arrears:
            c.miss("salary_extras.arrears", "Add the arrears: amount, the tax year it relates to, and your "
                                            "taxable income in that year.")
        if not s.arrears_received and s.arrears:
            c.err("salary_extras.arrears", "You said no arrears were received, but arrears are entered.")
        for i, ar in enumerate(s.arrears):
            p = f"salary_extras.arrears[{i}]"
            if c.need(f"{p}.tax_year", ar.tax_year, "Which tax year do these arrears relate to?") \
                    and ar.tax_year >= T.TAX_YEAR:
                c.err(f"{p}.tax_year", "Arrears must relate to an earlier tax year.")
            c.need(f"{p}.amount", ar.amount, "Amount of these arrears.")
            c.need(f"{p}.that_year_taxable_income", ar.that_year_taxable_income,
                   "Your taxable income in that year, without these arrears (from that year's return).")
    elif a.bonus_or_arrears is False and s is not None and s.arrears:
        c.err("salary_extras", "You said you had no bonus or arrears, but arrears are entered.")


def _check_family(form, c):
    a, f = form.answers, form.family
    if a.married_or_children is True:
        if f is None or f.children is None:
            c.miss("family.children", "How many children do you have? Enter 0 if none.")
        elif f.children > 0:
            c.need("family.school_fees_paid", f.school_fees_paid,
                   "Total school tuition fees you paid this year for your children; enter 0 if none.")
    elif a.married_or_children is False and f is not None and (f.children or val(f.school_fees_paid)):
        c.err("family", "You said you are not married and have no children, but family details are entered.")


def _check_vehicles(form, c):
    a = form.answers
    if a.vehicles is True and not form.vehicles:
        c.miss("vehicles", "Add each vehicle you owned, bought or sold this year.")
    if a.vehicles is False and form.vehicles:
        c.err("vehicles", "You said you have no vehicle, but vehicles are entered.")
    for i, v in enumerate(form.vehicles):
        p, name = f"vehicles[{i}]", v.label or f"Vehicle {i + 1}"
        c.need(f"{p}.kind", v.kind, f"{name}: car, motorcycle or other?")
        c.need(f"{p}.state", v.state, f"{name}: owned before 1 July 2025, bought this year, or sold this year?")
        c.need(f"{p}.cost", v.cost, f"{name}: what you paid for it.")
        if v.state == "bought":
            if c.need(f"{p}.advance_tax_231b", v.advance_tax_231b,
                      f"{name}: advance tax (231B) on the registration or transfer challan; enter 0 if none.") \
                    and v.advance_tax_231b.value == 0 and v.kind == "car":
                c.warn(f"{p}.advance_tax_231b", f"{name}: a car bought or transferred usually has advance tax "
                                                "(231B) on its challan. Check it before confirming 0.")
        if v.state == "sold":
            c.need(f"{p}.sale_price", v.sale_price, f"{name}: what you sold it for.")
        if v.kind == "car" and v.state in ("owned", "bought"):
            c.need(f"{p}.token_tax_234", v.token_tax_234,
                   f"{name}: income tax paid with the yearly token tax (on the token tax receipt); enter 0 if none.")
        # A figure that doesn't fit what happened to the vehicle would be counted as tax paid: refuse it
        if v.state and v.state != "bought" and val(v.advance_tax_231b):
            c.err(f"{p}.advance_tax_231b", f"{name}: advance tax on registration or transfer (231B) is only paid "
                                           "when you buy a vehicle, but this one wasn't bought this year.")
        if v.state and v.state != "sold" and val(v.sale_price):
            c.err(f"{p}.sale_price", f"{name}: a sale price is entered, but the vehicle wasn't sold this year.")


def parse_date(text: str) -> dt.date | None:
    """DD/MM/YYYY (or D-M-YYYY), as on the transfer deed; None if empty or not a date."""
    bits = (text or "").strip().replace("-", "/").replace(".", "/").split("/")
    try:
        d, m, y = (int(b) for b in bits)
        return dt.date(y, m, d)
    except (ValueError, TypeError):
        return None


def _check_properties(form, c):
    a = form.answers
    if a.property is True and not form.properties:
        c.miss("properties", "Add each plot, house or flat you owned, bought or sold this year.")
    if a.property is False and form.properties:
        c.err("properties", "You said you have no property, but properties are entered.")
    for i, pr in enumerate(form.properties):
        p, name = f"properties[{i}]", pr.label or f"Property {i + 1}"
        c.need(f"{p}.kind", pr.kind, f"{name}: plot, house, flat or other?")
        c.need(f"{p}.state", pr.state, f"{name}: owned before 1 July 2025, bought this year, or sold this year?")
        c.need(f"{p}.cost", pr.cost, f"{name}: what you paid for it.")
        if pr.state == "bought":
            if c.need(f"{p}.advance_tax_236k", pr.advance_tax_236k,
                      f"{name}: advance tax paid on purchase (236K), from the challan; enter 0 if none.") \
                    and pr.advance_tax_236k.value == 0:
                c.warn(f"{p}.advance_tax_236k", f"{name}: buying property usually has advance tax (236K) on the "
                                                "transfer challan. Check it before confirming 0.")
        if pr.state == "sold":
            c.need(f"{p}.sale_price", pr.sale_price, f"{name}: what you sold it for.")
            if c.need(f"{p}.advance_tax_236c", pr.advance_tax_236c,
                      f"{name}: advance tax paid on sale (236C), from the challan; enter 0 if none.") \
                    and pr.advance_tax_236c.value == 0:
                c.warn(f"{p}.advance_tax_236c", f"{name}: selling property usually has advance tax (236C) on the "
                                                "transfer challan. Check it before confirming 0.")
            c.need(f"{p}.bought_this_year", pr.bought_this_year,
                   f"{name}: did you also buy it during this tax year (after 1 July 2025)?")
            for key, what in (("acquired_on", "date bought"), ("sold_on", "date sold")):
                raw = getattr(pr, key)
                if raw and parse_date(raw) is None:
                    c.err(f"{p}.{key}", f"{name}: {what} should be a date like 15/03/2019.")
            bought, sold = parse_date(pr.acquired_on), parse_date(pr.sold_on)
            if sold and not (dt.date(T.TAX_YEAR - 1, 7, 1) <= sold <= dt.date(T.TAX_YEAR, 6, 30)):
                c.err(f"{p}.sold_on", f"{name}: the sale must be between 1 July 2025 and 30 June 2026.")
            elif bought and sold and sold <= bought:
                c.err(f"{p}.sold_on", f"{name}: the date sold is before the date bought.")
            elif not pr.bought_this_year and not pr.acquired_on and val(pr.sale_price) > val(pr.cost):
                c.warn(f"{p}.acquired_on", f"{name}: add the date you bought it, so the capital gain tax "
                                           "(s.37(1A)) can be worked out. Without it the gain is left unworked.")
        if pr.state and pr.state != "bought" and val(pr.advance_tax_236k):
            c.err(f"{p}.advance_tax_236k", f"{name}: advance tax on purchase (236K) is only paid when you buy a "
                                           "property, but this one wasn't bought this year.")
        if pr.state and pr.state != "sold" and (val(pr.advance_tax_236c) or val(pr.sale_price)):
            c.err(f"{p}.advance_tax_236c" if val(pr.advance_tax_236c) else f"{p}.sale_price",
                  f"{name}: sale figures are entered, but the property wasn't sold this year.")


def _check_other_income(form, c):
    a, oi = form.answers, form.other_income
    if a.other_income is True:
        if oi is None or not oi.has_any():
            c.miss("other_income", "Add your other income: rent, bank profit, savings certificates, dividends, "
                                   "shares or mutual fund units sold, or money from family abroad.")
            return
        if oi.rent is not None:
            c.need("other_income.rent.rent_received", oi.rent.rent_received, "Total rent received this year.")
            c.need("other_income.rent.tax_deducted_by_tenant", oi.rent.tax_deducted_by_tenant,
                   "Tax deducted by your tenant from the rent; enter 0 if none.")
        for key, label in (("bank_profit", "Bank profit"), ("savings_certificates", "Savings certificates profit"),
                           ("dividends", "Dividends")):
            item = getattr(oi, key)
            if item is not None:
                c.need(f"other_income.{key}.amount", item.amount, f"{label}: total received this year.")
                c.need(f"other_income.{key}.tax_deducted", item.tax_deducted,
                       f"{label}: tax deducted at source (bank or company certificate); enter 0 if none.")
        if oi.securities_sold is not None:
            s = oi.securities_sold
            c.need("other_income.securities_sold.gain", s.gain,
                   "Capital gain on shares / mutual fund units sold, from the NCCPL certificate or the fund's statement.")
            c.need("other_income.securities_sold.tax_deducted", s.tax_deducted,
                   "Capital gains tax deducted by NCCPL or the fund; enter 0 if none.")
            if val(s.gain) and val(s.tax_deducted) > val(s.gain):
                c.err("other_income.securities_sold.tax_deducted", "The tax deducted can't be more than the gain.")
        years = set()
        for i, cl in enumerate(oi.capital_losses):
            p = f"other_income.capital_losses[{i}]"
            if c.need(f"{p}.tax_year", cl.tax_year, "Which tax year was this capital loss from?") \
                    and not 2021 <= cl.tax_year <= 2025:
                c.err(f"{p}.tax_year", "A capital loss can be carried forward for six years only: on the 2026 "
                      "return, losses from tax years 2021 to 2025 (IRIS has a line for each).")
            if cl.tax_year in years:
                c.err(f"{p}.tax_year", "Each year's loss goes on one line: add the amounts together.")
            years.add(cl.tax_year)
            c.need(f"{p}.amount", cl.amount, "The part of that year's capital loss not yet set off, from last "
                   "year's return (Capital Gain > Adjustments).")
    elif a.other_income is False and oi is not None and oi.has_any():
        c.err("other_income", "You said you had no other income, but other income is entered.")


def _check_contributions(form, c):
    a, ct = form.answers, form.contributions
    if a.zakat_donations_pension is True:
        ct = ct or Contributions()
        c.need("contributions.zakat_deducted", ct.zakat_deducted,
               "Zakat deducted by your bank (Zakat certificate); enter 0 if none. Zakat paid privately "
               "does not count.")
        c.need("contributions.donations", ct.donations,
               "Donations to approved charities, paid by bank or cheque; enter 0 if none.")
        c.need("contributions.vps_contribution", ct.vps_contribution,
               "Contributions to an approved voluntary pension fund; enter 0 if none.")
    elif a.zakat_donations_pension is False and ct is not None and any(
            val(x) for x in (ct.zakat_deducted, ct.donations, ct.donations_to_associate, ct.vps_contribution)):
        c.err("contributions", "You said you paid no Zakat, donations or pension contributions, but amounts "
                               "are entered.")


def _check_receipt(c, p, r, name, is_gift):
    c.need(f"{p}.amount", r.amount, f"{name}: amount.")
    if is_gift:
        c.need(f"{p}.from_relative", r.from_relative,
               f"{name}: is the giver a relative (parents, grandparents, children, brothers, sisters, "
               "uncles, aunts, cousins, or your spouse's family)?")
    c.need(f"{p}.through_bank", r.through_bank,
           f"{name}: did it come by bank transfer, cheque or digital payment (not cash)?")
    c.need(f"{p}.giver_has_ntn", r.giver_has_ntn,
           f"{name}: does the {'giver' if is_gift else 'lender'} have an NTN (answer yes for a bank)?")


def _check_loans(form, c):
    a, ln = form.answers, form.loans
    if a.loans is True:
        ln = ln or Loans()
        for i, r in enumerate(ln.loans_taken):
            _check_receipt(c, f"loans.loans_taken[{i}]", r, r.label or f"Loan {i + 1}", is_gift=False)
        if c.need("loans.has_home_loan", ln.has_home_loan,
                  "Did you pay markup on a loan for your house or flat, from a bank or approved lender?") \
                and ln.has_home_loan:
            c.need("loans.home_loan_markup", ln.home_loan_markup, "Markup paid on the home loan this year.")
    elif a.loans is False and ln is not None and (ln.loans_taken or val(ln.home_loan_markup)):
        c.err("loans", "You said you had no loans, but loans are entered.")


def _check_gifts(form, c):
    a, g = form.answers, form.gifts
    if a.gifts is True:
        g = g or Gifts()
        for i, r in enumerate(g.gifts_received):
            _check_receipt(c, f"gifts.gifts_received[{i}]", r, r.label or f"Gift {i + 1}", is_gift=True)
        c.need("gifts.inheritance", g.inheritance, "Value of any inheritance received this year; enter 0 if none.")
        c.need("gifts.gifts_given", g.gifts_given, "Total gifts you gave this year; enter 0 if none.")
        if not g.gifts_received and g.inheritance is not None and g.gifts_given is not None \
                and val(g.inheritance) == 0 and val(g.gifts_given) == 0:
            c.warn("gifts", "You said yes to gifts or inheritance, but nothing is entered.")
    elif a.gifts is False and g is not None and (g.gifts_received or val(g.inheritance) or val(g.gifts_given)):
        c.err("gifts", "You said you had no gifts or inheritance, but some are entered.")


def _check_bills(form, c):
    a, b = form.answers, form.bills
    c.need("bills.telecom_tax_paid", b.telecom_tax_paid,
           "Advance tax on your mobile and internet bills or top-ups (from the operator's tax certificate); "
           "enter 0 if none.")
    if b.electricity_tax_charged is None:
        c.miss("bills.electricity_tax_charged", "Was income tax charged on your home electricity bills? (Only "
                                                "people not on the Active Taxpayers List are charged.)")
    elif b.electricity_tax_charged:
        if not b.electricity_bills:
            c.miss("bills.electricity_bills", "Add each month's electricity bill and the income tax on it.")
        for i, eb in enumerate(b.electricity_bills):
            p, name = f"bills.electricity_bills[{i}]", eb.month or f"Bill {i + 1}"
            c.need(f"{p}.bill", eb.bill, f"{name}: total bill amount.")
            c.need(f"{p}.tax", eb.tax, f"{name}: income tax shown on the bill.")
            if eb.bill and eb.tax and eb.tax.value > eb.bill.value:
                c.err(f"{p}.tax", f"{name}: tax is more than the bill.")
        if a.filed_last_year and a.filed_on_time:
            c.warn("bills.electricity_tax_charged",
                   "You filed last year's return on time, so you should be on the Active Taxpayers List and no "
                   "income tax should be charged on your home electricity bills. Check the bills.")
    elif b.electricity_bills:
        c.err("bills.electricity_bills", "You said no electricity tax was charged, but bills with tax are entered.")


def _check_wealth_section(form, c):
    w = form.wealth
    if w is None:
        c.wealth_missing.append(Issue("wealth", "Fill in your wealth statement: what you owned and owed on "
                                                "30 June 2025 and 30 June 2026, and your household expenses."))
        return
    miss = lambda field, message: c.wealth_missing.append(Issue(field, message))
    last_year = " The 30 June 2025 figures must match the closing figures on last year's wealth statement." \
        if form.answers.filed_last_year else ""

    if not w.assets:
        miss("wealth.assets", "Add everything you owned on 30 June 2025 or 30 June 2026 (bank accounts, cash, "
                              "vehicles, property, gold, investments...), at what you paid." + last_year)
    for i, a in enumerate(w.assets):
        p, name = f"wealth.assets[{i}]", a.description or f"Asset {i + 1}"
        if a.head is None:
            miss(f"{p}.head", f"{name}: which heading (property, vehicle, cash / bank, investment, gold...)?")
        if a.opening is None:
            miss(f"{p}.opening", f"{name}: value on 30 June 2025 at cost; 0 if you got it during the year.")
        if a.closing is None:
            miss(f"{p}.closing", f"{name}: value on 30 June 2026 at cost; 0 if you sold or gave it away.")
    for i, x in enumerate(w.liabilities):
        p, name = f"wealth.liabilities[{i}]", x.description or f"Liability {i + 1}"
        if x.head is None:
            miss(f"{p}.head", f"{name}: mortgage, loan, advance received or payable?")
        if x.opening is None:
            miss(f"{p}.opening", f"{name}: amount owed on 30 June 2025; 0 if taken during the year.")
        if x.closing is None:
            miss(f"{p}.closing", f"{name}: amount owed on 30 June 2026; 0 if repaid.")

    # Last year's net assets: IRIS starts the reconciliation from it (703002), so it must be last year's figure.
    if form.answers.filed_last_year:
        if w.previous_net_assets is None:
            miss("wealth.previous_net_assets",
                 "Net assets on last year's wealth statement: copy 'Net Assets Current Year' from your 2025 "
                 "return (IRIS: last year's return, Wealth Statement). IRIS starts this year's wealth "
                 "statement from it.")
        elif all(a.opening is not None for a in w.assets) and all(x.opening is not None for x in w.liabilities):
            from_items = sum((val(a.opening) for a in w.assets), ZERO) - \
                sum((val(x.opening) for x in w.liabilities), ZERO)
            diff = w.previous_net_assets.value - from_items
            if abs(diff) >= 1:
                c.warn("wealth.previous_net_assets",
                       f"Last year's wealth statement says {_rs(w.previous_net_assets.value)}, but your 30 June 2025 "
                       f"values add up to {_rs(from_items)} ({'more' if diff > 0 else 'less'} by {_rs(abs(diff))}). "
                       f"SAHARA and IRIS use last year's figure. Check the 30 June 2025 values for an asset or "
                       f"debt that is missing, or a cost that differs from last year.")

    for code, label in EXPENSE_HEADS.items():
        if getattr(w.expenses, code) is None:
            miss(f"wealth.expenses.{code}", f"Personal expenses for the year: {label}; enter 0 if none.")
    if w.expenses.family_contribution is None:
        miss("wealth.expenses.family_contribution",
             "Expenses paid for you by family members (if you live with family); enter 0 if none.")

    # Cross-checks with the answers (warnings: the user may have a reason)
    heads = {a.head for a in w.assets}
    held = lambda items: [x for x in items if x.state in ("owned", "bought")]
    if held(form.vehicles) and "motor_vehicle" not in heads:
        c.warn("wealth.assets", "You own a vehicle, but no vehicle is listed in your wealth statement.")
    if held(form.properties) and "property" not in heads:
        c.warn("wealth.assets", "You own property, but no property is listed in your wealth statement.")
    if w.assets and "cash" not in heads:
        c.warn("wealth.assets", "No bank account or cash is listed. Add every bank account with its 30 June "
                                "balances, and cash in hand.")
    if form.answers.other_assets and not heads & {"cash", "precious_possession", "investment"}:
        c.warn("wealth.assets", "You said you have cash, gold, shares or prize bonds, but none are listed.")
    # Spouse / children's assets ("in_others_name") are only needed if they hold any and don't file
    # their own return, so their absence is not flagged.


# ---------------------------------------------------------------------------------------
# Form -> calculator inputs
# ---------------------------------------------------------------------------------------
def convert_form_to_tax_case(form: TaxForm) -> TaxCase:
    a = form.answers
    oi = form.other_income or OtherIncome()
    rent = oi.rent or RentForm()
    bank = oi.bank_profit or FinalTaxIncome()
    savings = oi.savings_certificates or FinalTaxIncome()
    div = oi.dividends or DividendForm()
    ct = form.contributions or Contributions()
    fam = form.family or Family()
    ln = form.loans or Loans()
    g = form.gifts or Gifts()
    extras = form.salary_extras or SalaryExtras()

    receipts = [Receipt("loan", val(r.amount), True, bool(r.through_bank), bool(r.giver_has_ntn), r.label)
                for r in ln.loans_taken] if a.loans else []
    if a.gifts:
        receipts += [Receipt("gift", val(r.amount), bool(r.from_relative), bool(r.through_bank),
                             bool(r.giver_has_ntn), r.label) for r in g.gifts_received]

    return TaxCase(
        employers=[Employer(gross_salary=val(e.gross_salary), basic_salary=val(e.basic_salary),
                            medical_allowance=val(e.medical_allowance), tax_deducted=val(e.tax_deducted),
                            medical_reimbursed=bool(e.medical_reimbursed), label=e.label)
                   for e in form.employers],
        zakat_deducted=val(ct.zakat_deducted) if a.zakat_donations_pension else ZERO,
        donations=val(ct.donations) if a.zakat_donations_pension else ZERO,
        donations_to_associate=val(ct.donations_to_associate) if a.zakat_donations_pension else ZERO,
        vps_contribution=val(ct.vps_contribution) if a.zakat_donations_pension else ZERO,
        other_tax_paid=val(form.other_tax_paid),
        rent_received=val(rent.rent_received), rent_tax_deducted=val(rent.tax_deducted_by_tenant),
        rent_property_tax=val(rent.property_tax), rent_insurance=val(rent.insurance),
        rent_loan_profit=val(rent.loan_profit), rent_admin_costs=val(rent.admin_costs),
        rent_other_deductions=val(rent.other_deductions),
        bank_profit=val(bank.amount), bank_profit_tax_deducted=val(bank.tax_deducted),
        savings_certificate_profit=val(savings.amount), savings_certificate_tax_deducted=val(savings.tax_deducted),
        dividends=val(div.amount), dividend_tax_deducted=val(div.tax_deducted),
        dividend_rate=div.rate if div.rate is not None else T.DIVIDEND_RATE,
        securities_gain=val((oi.securities_sold or SecuritiesSold()).gain) if a.other_income else ZERO,
        securities_tax_deducted=val((oi.securities_sold or SecuritiesSold()).tax_deducted) if a.other_income else ZERO,
        telecom_tax_paid=val(form.bills.telecom_tax_paid),
        electricity_bills=[(val(b.bill), val(b.tax)) for b in form.bills.electricity_bills]
        if form.bills.electricity_tax_charged else [],
        vehicles=[Vehicle(state=v.state or "", kind=v.kind or "car", cost=val(v.cost), sale_price=val(v.sale_price),
                          advance_tax_231b=val(v.advance_tax_231b), token_tax_234=val(v.token_tax_234),
                          label=v.label) for v in form.vehicles],
        properties=[Property(state=p.state or "", kind=p.kind or "plot", cost=val(p.cost), sale_price=val(p.sale_price),
                             advance_tax_236k=val(p.advance_tax_236k), advance_tax_236c=val(p.advance_tax_236c),
                             bought_this_year=bool(p.bought_this_year), label=p.label,
                             acquired_on=parse_date(p.acquired_on), sold_on=parse_date(p.sold_on),
                             on_atl=(p.on_atl_at_sale if p.on_atl_at_sale is not None
                                     else bool(a.filed_last_year and a.filed_on_time)))
                    for p in form.properties],
        school_fees_paid=val(fam.school_fees_paid) if a.married_or_children else ZERO,
        children=(fam.children or 0) if a.married_or_children else 0,
        home_loan_markup=val(ln.home_loan_markup) if a.loans and ln.has_home_loan else ZERO,
        receipts=receipts,
        arrears=[Arrear(ar.tax_year or 0, val(ar.amount), val(ar.that_year_taxable_income)) for ar in extras.arrears]
        if a.bonus_or_arrears and extras.arrears_received else [],
    )


def convert_form_to_wealth_input(form: TaxForm) -> WealthInput:
    w = form.wealth
    assert w is not None, "convert_form_to_wealth_input needs a wealth section"
    g = form.gifts or Gifts()
    oi = form.other_income or OtherIncome()
    item = lambda x: WealthItem(x.head or "other", x.description, val(x.opening), val(x.closing))
    return WealthInput(
        assets=[item(a) for a in w.assets],
        liabilities=[WealthItem(x.head or "loan", x.description, val(x.opening), val(x.closing))
                     for x in w.liabilities],
        expenses={code: val(getattr(w.expenses, code)) for code in EXPENSE_HEADS},
        family_contribution=val(w.expenses.family_contribution),
        inheritance=val(g.inheritance) if form.answers.gifts else ZERO,
        gifts_given=val(g.gifts_given) if form.answers.gifts else ZERO,
        remittances=val(oi.remittances) if form.answers.other_income else ZERO,
        other_inflows=val(w.other_inflows), other_outflows=val(w.other_outflows),
        previous_net_assets=(w.previous_net_assets.value
                             if w.previous_net_assets is not None and form.answers.filed_last_year else None),
    )


# ---------------------------------------------------------------------------------------
# Plain-language summary for the confirm screen
# ---------------------------------------------------------------------------------------
def _src(*amounts) -> str:
    docs = sorted({x.source.document for x in amounts if x is not None and x.source.kind == "document"})
    return f" (read from {', '.join(docs)})" if docs else ""


NO_LABELS = {
    "changed_jobs": "changing jobs", "bonus_or_arrears": "bonus or arrears",
    "married_or_children": "marriage or children", "vehicles": "vehicles", "property": "property",
    "other_income": "income besides salary", "zakat_donations_pension": "Zakat, donations or pension",
    "loans": "loans", "gifts": "gifts or inheritance", "other_assets": "cash, gold, shares or prize bonds",
}

def _first_up(name: str) -> str:
    """A name as typed, first letter up ("Plot I-14" stays; capitalize() made it "Plot i-14")."""
    return name[:1].upper() + name[1:]


STATE_WORDS = {"owned": "owned since before July 2025", "bought": "bought this year", "sold": "sold this year"}


def write_return_summary(form: TaxForm) -> list[str]:
    a, lines = form.answers, []
    lines.append("Lived in Pakistan for most of the year; not retired; no business, freelance or large "
                 "foreign income.")
    if a.filed_last_year is not None:
        lines.append("Filed a return last year" + (", on time." if a.filed_on_time else ", late.")
                     if a.filed_last_year else "First tax return.")
    for i, e in enumerate(form.employers):
        name = e.label or ("Employer" if len(form.employers) == 1 else f"Employer {i + 1}")
        lines.append(f"{name}: gross salary {fmt(val(e.gross_salary))} (basic {fmt(val(e.basic_salary))}, "
                     f"medical allowance {fmt(val(e.medical_allowance))}"
                     + (", employer also reimburses medical bills" if e.medical_reimbursed else "")
                     + f"); tax deducted {fmt(val(e.tax_deducted))}"
                     + _src(e.gross_salary, e.basic_salary, e.medical_allowance, e.tax_deducted) + ".")
    if a.bonus_or_arrears and form.salary_extras:
        for ar in form.salary_extras.arrears:
            lines.append(f"Arrears {fmt(val(ar.amount))} for tax year {ar.tax_year} (that year's taxable income "
                         f"{fmt(val(ar.that_year_taxable_income))}).")
    if a.married_or_children and form.family:
        f = form.family
        lines.append(f"{f.children or 0} children" + (f"; school fees {fmt(val(f.school_fees_paid))}"
                                                      if f.children else "") + ".")
    for v in form.vehicles:
        bits = [f"{_first_up(v.label or v.kind or 'vehicle')}, {STATE_WORDS.get(v.state or '', '')}, "
                f"cost {fmt(val(v.cost))}"]
        if v.state == "sold":
            bits.append(f"sold for {fmt(val(v.sale_price))}")
        if val(v.advance_tax_231b):
            bits.append(f"advance tax (231B) {fmt(val(v.advance_tax_231b))}")
        if val(v.token_tax_234):
            bits.append(f"token-tax income tax {fmt(val(v.token_tax_234))}")
        lines.append("; ".join(bits) + _src(v.cost, v.sale_price, v.advance_tax_231b, v.token_tax_234) + ".")
    for p in form.properties:
        bits = [f"{_first_up(p.label or p.kind or 'property')}, {STATE_WORDS.get(p.state or '', '')}, "
                f"cost {fmt(val(p.cost))}"]
        if p.state == "sold":
            bits.append(f"sold for {fmt(val(p.sale_price))}" + (" (also bought this year)" if p.bought_this_year
                                                                 else ""))
            if p.acquired_on:
                bits.append(f"bought on {p.acquired_on}" + (f", sold on {p.sold_on}" if p.sold_on else ""))
        if val(p.advance_tax_236k):
            bits.append(f"advance tax on purchase (236K) {fmt(val(p.advance_tax_236k))}")
        if val(p.advance_tax_236c):
            bits.append(f"advance tax on sale (236C) {fmt(val(p.advance_tax_236c))}")
        if p.state == "sold" and p.on_atl_at_sale is not None:
            bits.append("on the Active Taxpayers List on the date of sale" if p.on_atl_at_sale
                        else "not on the Active Taxpayers List on the date of sale")
        lines.append("; ".join(bits) + _src(p.cost, p.sale_price, p.advance_tax_236k, p.advance_tax_236c) + ".")
    oi = form.other_income
    if a.other_income and oi:
        if oi.rent:
            lines.append(f"Rent received {fmt(val(oi.rent.rent_received))}; tax deducted by tenant "
                         f"{fmt(val(oi.rent.tax_deducted_by_tenant))}.")
        for key, label in (("bank_profit", "Bank profit"), ("savings_certificates", "Savings certificates profit"),
                           ("dividends", "Dividends")):
            item = getattr(oi, key)
            if item:
                lines.append(f"{label} {fmt(val(item.amount))}; tax deducted {fmt(val(item.tax_deducted))}"
                             + _src(item.amount, item.tax_deducted) + ".")
        if oi.securities_sold:
            s = oi.securities_sold
            lines.append(f"Shares / mutual fund units sold: capital gain {fmt(val(s.gain))}; tax deducted by NCCPL or the "
                         f"fund {fmt(val(s.tax_deducted))}" + _src(s.gain, s.tax_deducted) + ".")
        if oi.remittances:
            lines.append(f"Money from family abroad {fmt(val(oi.remittances))}.")
    ct = form.contributions
    if a.zakat_donations_pension and ct:
        bits = [f"{label} {fmt(val(x))}" for label, x in (
            ("Zakat deducted by bank", ct.zakat_deducted), ("donations", ct.donations),
            ("donations to an associate", ct.donations_to_associate),
            ("voluntary pension", ct.vps_contribution)) if val(x)]
        if bits:
            text = "; ".join(bits)
            lines.append(text[0].upper() + text[1:] + ".")
    if a.loans and form.loans:
        for r in form.loans.loans_taken:
            lines.append(f"Loan taken {fmt(val(r.amount))}, "
                         + ("through the bank" if r.through_bank else "in cash")
                         + (", lender has an NTN." if r.giver_has_ntn else ", lender has no NTN."))
        if form.loans.has_home_loan:
            lines.append(f"Home-loan markup paid {fmt(val(form.loans.home_loan_markup))}.")
    if a.gifts and form.gifts:
        for r in form.gifts.gifts_received:
            lines.append(f"Gift received {fmt(val(r.amount))} from "
                         + ("a relative" if r.from_relative else "someone who is not a relative") + ", "
                         + ("through the bank" if r.through_bank else "in cash")
                         + (", giver has an NTN." if r.giver_has_ntn else ", giver has no NTN."))
        if val(form.gifts.inheritance):
            lines.append(f"Inheritance {fmt(val(form.gifts.inheritance))}.")
        if val(form.gifts.gifts_given):
            lines.append(f"Gifts given {fmt(val(form.gifts.gifts_given))}.")
    b = form.bills
    lines.append(f"Phone/internet tax {fmt(val(b.telecom_tax_paid))}; " + (
        f"electricity tax on {len(b.electricity_bills)} monthly bills, "
        f"{fmt(sum((val(x.tax) for x in b.electricity_bills), Decimal('0')))} in total."
        if b.electricity_tax_charged else "no tax on electricity bills."))
    if val(form.other_tax_paid):
        lines.append(f"Other tax paid {fmt(val(form.other_tax_paid))}.")
    no = [label for k, label in NO_LABELS.items() if getattr(a, k) is False]
    if no:
        lines.append("You said no to: " + "; ".join(no) + ".")
    return lines


# ---------------------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------------------
def _plain(x):
    """Decimals -> int (or float with 2 decimals); recurse into dataclasses, dicts and lists."""
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return _plain(dataclasses.asdict(x))
    if isinstance(x, Decimal):
        q = x.quantize(Decimal("0.01"))
        return int(q) if q == q.to_integral_value() else float(q)
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def process_tax_return(form: TaxForm) -> dict:
    c = check_tax_form(form)
    out = {"status": None, "missing": _plain(c.missing), "wealth_missing": _plain(c.wealth_missing),
           "errors": _plain(c.errors), "warnings": _plain(c.warnings), "handoff_reason": c.handoff,
           "summary": [], "tax": None, "wealth": None, "draft": None}
    if c.handoff:
        out["status"] = "handoff"
        return out
    if c.errors:
        out["status"] = "invalid"
        return out
    if c.missing:
        out["status"] = "incomplete"
        return out

    out["summary"] = write_return_summary(form)
    if not form.confirmed:
        out["status"] = "needs_confirmation"
        return out

    try:
        case = convert_form_to_tax_case(form)
        result = calculate_income_tax(case)
    except HandOff as e:
        out["status"], out["handoff_reason"] = "handoff", str(e)
        return out
    except ValueError as e:
        out["status"] = "invalid"
        out["errors"].append({"field": "", "message": str(e)})
        return out

    out["status"] = "calculated"
    out["tax"] = _plain(result)
    oi = form.other_income
    if form.answers.other_income and oi and oi.capital_losses:
        total = sum(val(cl.amount) for cl in oi.capital_losses)
        out["tax"]["notes"].append(
            f"Capital losses from earlier years (Rs {_rs(total)}) go on IRIS (Capital Gain > Adjustments) and are "
            "carried forward (s.59). IRIS sets them only against capital gains taxed at normal rates, not against "
            "shares (s.37A) or property (s.37(1A)) gains, which have their own rates (checked live, 19 Dec 2026), so "
            "they do not change this year's tax.")
    if not c.wealth_missing:
        out["wealth"] = _plain(reconcile_wealth_statement(case, result, convert_form_to_wealth_input(form)))
    from iris import build_iris_draft      # the IRIS filing draft, built from the figures above
    out["draft"] = build_iris_draft(form, out)
    return out


if __name__ == "__main__":
    import json
    import pathlib

    form = TaxForm.model_validate_json(pathlib.Path(__file__).with_name("golden_form.json").read_text())
    r = process_tax_return(form)
    print("Status:", r["status"])
    print("\nConfirm screen:")
    for line in r["summary"]:
        print(" -", line)
    print("\nTax working:")
    for line in r["tax"]["steps"]:
        print(" ", line)
    print("\nWealth statement:")
    for line in r["wealth"]["steps"]:
        print(" ", line)
    print("\nJSON keys returned:", ", ".join(r))
