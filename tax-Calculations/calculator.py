"""
SAHARA tax calculator - Tax Year 2026.

Who this covers: a resident salaried person with ONE OR MORE employers during the year
(job change, or two jobs at once).

Inputs per employer (from that employer's salary certificate):
    gross salary, basic salary, medical allowance, tax deducted by that employer.
    Exit payments from a job left during the year (leave encashment, notice pay, etc.)
    are salary: include them in that employer's gross salary.
Inputs for the person:
    Zakat deducted by the bank, other adjustable tax already paid (e.g. advance tax),
    donations (s.61) and voluntary pension contributions (s.63).

Other income:
  - Rent: normal income ("Income from Property"), added to salary after s.15A deductions.
    Tax deducted by the tenant (s.155) counts as tax already paid.
  - Bank profit, savings certificates, dividends: FINAL taxes on the gross amount (s.8).
    Kept out of taxable income; their tax is added separately. If too little was deducted,
    the shortfall is payable. Extra deducted is not refunded here (noted for review).
  - Money from family abroad is not income (it only matters for the wealth statement).

Tax on bills:
  - Phone / internet advance tax (s.236): counts as tax already paid (with the operator certificate).
  - Electricity advance tax (s.235): only charged to people NOT on the Active Taxpayers List.
    For each month, tax on the first Rs 30,000 of the bill is MINIMUM tax (it can never be
    refunded: tax on taxable income cannot fall below it); tax on the rest of the bill is
    adjustable like any other tax paid.

Assets (vehicles and property), from the challans:
  - Car bought or transferred: s.231B advance tax, adjustable. Yearly token tax: s.234, adjustable.
  - Property bought: s.236K advance tax, adjustable.
  - Property sold: s.236C advance tax, adjustable; but MINIMUM tax (never refunded) if the
    property was bought and sold in the same tax year.
  - Capital gain on selling property (s.37(1A)): sale price minus cost, taxed as a separate block
    at 15% if bought on or after 1 July 2024, else at a rate by how long it was held and its kind
    (open plot / house / flat), reaching 0% after 6, 4 and 2 years. Needs the date bought (and the
    date sold when the rate depends on it). A personal car sold is not a capital gain.
  Cost and sale price are captured now for the wealth statement later.

School fees (s.60D): deductible allowance, only if taxable income is LESS than Rs 1.5M:
  lesser of 5% of fees paid, 25% of taxable income, Rs 60,000 per child. Needs the school's NTN.
  Either parent may claim, not both.

Home-loan markup (s.63A): tax credit at the average rate on the lesser of the markup paid and
  30% of taxable income. Loan from a bank / SECP-regulated institution / government body, for one
  house (land up to 2,500 sq ft) or flat (up to 2,000 sq ft); once per house in 15 tax years.

Gifts and loans received (s.39): treated as income ("Income from Other Sources") when
  - a gift is NOT from a relative (s.85(5): ancestors, descendants of grandparents, adopted
    children, of you or your spouse, and their spouses), or
  - any gift or loan did NOT come by crossed cheque / bank / digital transfer from a person
    holding an NTN (s.39(3)) - even from a relative.

Arrears (s.12(7)): salary for an earlier year paid this year. By default it is taxed with this
  year's salary. If that puts it in a higher rate, the person may elect to tax it at the rates of
  the year it relates to: tax(that year's income + arrears) - tax(that year's income), using that
  year's table. The calculator works out both and uses the election only when it gives less tax.
  Supported years: TY2023 to TY2025.

Medical allowance: tax-free up to 10% of basic ONLY when the employer does not also provide
free treatment or reimburse medical bills (Second Schedule clause 139(b)).

Hand-off (no calculation): salary not more than 75% of taxable income; profit on debt
over Rs 5 million. Raised as HandOff with a reason.

Pipeline:
  for each employer: gross salary - exempt medical (up to 10% of that employer's basic)
  = income from salary (all employers added together)
  + income from property (rent - s.15A deductions)
  - Zakat
  = taxable income
  -> slab tax on the COMBINED income (+ 9% surcharge if taxable income > Rs 10M)
  - tax credits: donations (s.61) and voluntary pension (s.63)
  + final taxes on bank profit, savings certificates, dividends
  - tax already paid (all employers + other adjustable tax)
  = refund or payable

Why a job change often means tax payable: each employer deducts tax as if its salary
were your only income, so each one uses the lower slabs. Added together, the income
reaches a higher slab, and the difference is due with the return.

Tax credits (s.61, s.63; s.63A later uses the same formula):
  credit = (tax / taxable income) x lesser of (amount paid, cap)
  cap: donations 30% of taxable income (15% for donations to an associate);
       voluntary pension 20% of taxable income.
  "Tax" here is the slab tax before any credit. Whether the 9% surcharge belongs in it
  is not settled (VERIFY): it is left out, which gives the smaller, safer credit.

Not covered yet: arrears, assets, wealth statement.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import tables as T


def rs(x) -> Decimal:
    return Decimal(str(x))


def whole(x: Decimal) -> Decimal:
    """Round to the nearest rupee (half up)."""
    return x.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def fmt(x: Decimal) -> str:
    return f"Rs {x:,.0f}"


class HandOff(Exception):
    """This case is outside what SAHARA calculates; the reason goes to the user."""


def _clean(obj, names):
    for name in names:
        value = rs(getattr(obj, name))
        if value < 0:
            raise ValueError(f"{name} cannot be negative")
        setattr(obj, name, value)


@dataclass
class Employer:
    gross_salary: Decimal
    basic_salary: Decimal
    medical_allowance: Decimal = Decimal("0")   # medical allowance included in gross salary
    tax_deducted: Decimal = Decimal("0")        # tax this employer deducted (salary certificate)
    medical_reimbursed: bool = False            # employer also gives free treatment / reimburses bills
    label: str = ""                             # e.g. "Employer A (Jul-Dec)"; never a real name is needed

    def __post_init__(self):
        _clean(self, ("gross_salary", "basic_salary", "medical_allowance", "tax_deducted"))
        if self.basic_salary > self.gross_salary:
            raise ValueError(f"{self.label or 'employer'}: basic salary cannot be more than gross salary")
        if self.medical_allowance > self.gross_salary:
            raise ValueError(f"{self.label or 'employer'}: medical allowance cannot be more than gross salary")


@dataclass
class Receipt:
    """A gift or loan received during the year."""
    kind: str                       # "gift" or "loan"
    amount: Decimal
    from_relative: bool = True      # relative as defined in s.85(5)
    through_bank: bool = True       # crossed cheque, bank transfer or digital means
    giver_has_ntn: bool = True      # the giver / lender holds a National Tax Number
    label: str = ""

    def __post_init__(self):
        if self.kind not in ("gift", "loan"):
            raise ValueError("receipt kind must be 'gift' or 'loan'")
        _clean(self, ("amount",))

    def taxable_reason(self) -> str:
        if self.kind == "gift" and not self.from_relative:
            return "gift from someone who is not a relative (s.39(1)(la))"
        if not (self.through_bank and self.giver_has_ntn):
            how = "not received through a bank, cheque or digital transfer" if not self.through_bank \
                else "the giver has no NTN"
            return f"{self.kind} {how} (s.39(3))"
        return ""


@dataclass
class Arrear:
    """Salary for an earlier tax year paid in this year (included in this year's gross salary)."""
    tax_year: int                   # the year the salary relates to
    amount: Decimal
    that_year_taxable_income: Decimal   # taxable income declared for that year, without these arrears

    def __post_init__(self):
        _clean(self, ("amount", "that_year_taxable_income"))


VEHICLE_STATES = ("owned", "bought", "sold")
PROPERTY_STATES = ("owned", "bought", "sold")


@dataclass
class Vehicle:
    state: str                                  # "owned" (before 1 July), "bought" or "sold" during the year
    kind: str = "car"                           # car / motorcycle / other
    cost: Decimal = Decimal("0")                # purchase cost (for the wealth statement)
    sale_price: Decimal = Decimal("0")          # if sold
    advance_tax_231b: Decimal = Decimal("0")    # s.231B, paid at registration / transfer (challan)
    token_tax_234: Decimal = Decimal("0")       # s.234, income tax paid with the yearly token tax
    label: str = ""

    def __post_init__(self):
        if self.state not in VEHICLE_STATES:
            raise ValueError(f"vehicle state must be one of {VEHICLE_STATES}")
        _clean(self, ("cost", "sale_price", "advance_tax_231b", "token_tax_234"))


@dataclass
class Property:
    state: str                                  # "owned", "bought" or "sold" during the year
    kind: str = "plot"                          # plot / house / flat / other
    cost: Decimal = Decimal("0")
    sale_price: Decimal = Decimal("0")          # if sold
    advance_tax_236k: Decimal = Decimal("0")    # s.236K, paid by the buyer (challan)
    advance_tax_236c: Decimal = Decimal("0")    # s.236C, paid by the seller (challan)
    bought_this_year: bool = False              # for a sale: was it also bought during this tax year?
    label: str = ""
    acquired_on: date | None = None             # for a sale: the date bought (sets the capital gain rate)
    sold_on: date | None = None                 # for a sale: the date sold (only needed near a band edge)
    on_atl: bool = True                         # for a sale: on the Active Taxpayers List on the date of sale

    def __post_init__(self):
        if self.state not in PROPERTY_STATES:
            raise ValueError(f"property state must be one of {PROPERTY_STATES}")
        _clean(self, ("cost", "sale_price", "advance_tax_236k", "advance_tax_236c"))
        if self.state == "bought":
            self.bought_this_year = True


@dataclass
class TaxCase:
    employers: list[Employer]
    zakat_deducted: Decimal = Decimal("0")      # Zakat deducted by the bank (private Zakat does not count)
    other_tax_paid: Decimal = Decimal("0")      # other adjustable tax already paid (e.g. advance tax)
    donations: Decimal = Decimal("0")           # s.61: to approved bodies/NPOs, paid by bank (cash in hand does not count)
    donations_to_associate: Decimal = Decimal("0")  # s.61 proviso: donations to an associate (cap 15%)
    vps_contribution: Decimal = Decimal("0")    # s.63: contribution to an approved pension fund (VPS)

    # Rent (Income from Property)
    rent_received: Decimal = Decimal("0")       # gross rent for the year
    rent_property_tax: Decimal = Decimal("0")   # s.15A(1)(c): property tax paid to local government/province
    rent_insurance: Decimal = Decimal("0")      # s.15A(1)(b): building insurance premium
    rent_loan_profit: Decimal = Decimal("0")    # s.15A(1)(e)/(g): profit on loan taken for the property
    rent_admin_costs: Decimal = Decimal("0")    # s.15A(1)(h): admin/collection costs (capped at 4% of rent)
    rent_other_deductions: Decimal = Decimal("0")  # s.15A(1)(d),(i),(j): ground rent, legal costs, bad rent
    rent_tax_deducted: Decimal = Decimal("0")   # s.155: tax deducted by tenant (adjustable)

    # Final-tax income (s.8)
    bank_profit: Decimal = Decimal("0")         # profit on bank deposits / savings accounts
    bank_profit_tax_deducted: Decimal = Decimal("0")
    savings_certificate_profit: Decimal = Decimal("0")  # National Savings / other profit on debt
    savings_certificate_tax_deducted: Decimal = Decimal("0")
    dividends: Decimal = Decimal("0")
    dividend_tax_deducted: Decimal = Decimal("0")
    dividend_rate: Decimal = T.DIVIDEND_RATE    # change only for mutual funds etc., per the certificate
    # Shares / mutual fund units sold (s.37A): a separate block of income, taxed at source by NCCPL or the fund
    # (per holding period). Taken from the certificate as it is; not recomputed here.
    securities_gain: Decimal = Decimal("0")
    securities_tax_deducted: Decimal = Decimal("0")

    # Tax on bills
    telecom_tax_paid: Decimal = Decimal("0")    # s.236: mobile + internet advance tax (operator certificates)
    electricity_bills: list = field(default_factory=list)  # s.235: [(monthly bill, tax charged), ...]

    # Assets
    vehicles: list = field(default_factory=list)     # list[Vehicle]
    properties: list = field(default_factory=list)   # list[Property]

    # Family / deductions / credits added later
    school_fees_paid: Decimal = Decimal("0")    # s.60D: tuition fees paid this year (schools with NTN)
    children: int = 0                           # children the fees were paid for
    home_loan_markup: Decimal = Decimal("0")    # s.63A: markup / rent share paid on an eligible house loan
    receipts: list = field(default_factory=list)    # list[Receipt]: gifts and loans received
    arrears: list = field(default_factory=list)     # list[Arrear]

    def __post_init__(self):
        if not self.employers:
            raise ValueError("at least one employer is needed")
        _clean(self, ("zakat_deducted", "other_tax_paid", "donations",
                      "donations_to_associate", "vps_contribution",
                      "rent_received", "rent_property_tax", "rent_insurance", "rent_loan_profit",
                      "rent_admin_costs", "rent_other_deductions", "rent_tax_deducted",
                      "bank_profit", "bank_profit_tax_deducted", "savings_certificate_profit",
                      "savings_certificate_tax_deducted", "dividends", "dividend_tax_deducted",
                      "dividend_rate", "securities_gain", "securities_tax_deducted",
                      "telecom_tax_paid", "school_fees_paid", "home_loan_markup"))
        if self.children < 0:
            raise ValueError("children cannot be negative")
        bills = []
        for bill, tax in self.electricity_bills:
            bill, tax = rs(bill), rs(tax)
            if bill < 0 or tax < 0:
                raise ValueError("electricity bill and tax cannot be negative")
            if tax > bill:
                raise ValueError("electricity tax cannot be more than the bill")
            bills.append((bill, tax))
        self.electricity_bills = bills
        for i, v in enumerate(self.vehicles, start=1):
            if not v.label:
                v.label = f"{v.kind.capitalize()} {i}" if len(self.vehicles) > 1 else v.kind.capitalize()
        for i, pr in enumerate(self.properties, start=1):
            if not pr.label:
                pr.label = f"{pr.kind.capitalize()} {i}" if len(self.properties) > 1 else pr.kind.capitalize()
        for i, e in enumerate(self.employers, start=1):
            if not e.label:
                e.label = f"Employer {i}" if len(self.employers) > 1 else "Employer"


def single(gross_salary, basic_salary, medical_allowance=0, employer_tax=0, **person) -> TaxCase:
    """Shortcut for the one-employer case. Extra keywords go to TaxCase (zakat_deducted, donations, ...)."""
    return TaxCase(
        employers=[Employer(rs(gross_salary), rs(basic_salary), rs(medical_allowance), rs(employer_tax))],
        **person,
    )


@dataclass
class EmployerLine:
    label: str
    gross_salary: Decimal
    exempt_medical: Decimal
    salary_income: Decimal
    tax_deducted: Decimal


@dataclass
class FinalTaxLine:
    label: str
    amount: Decimal
    rate: Decimal
    tax: Decimal            # tax due at the legal rate
    deducted: Decimal       # tax deducted at source
    shortfall: Decimal      # tax due minus deducted, if positive


@dataclass
class Result:
    employers: list[EmployerLine]
    gross_salary: Decimal
    exempt_medical: Decimal
    salary_income: Decimal
    property_income: Decimal
    other_sources_income: Decimal     # taxable gifts / loans (s.39)
    zakat: Decimal
    school_fee_allowance: Decimal
    taxable_income: Decimal
    slab_tax: Decimal
    surcharge: Decimal
    tax_before_credits: Decimal
    donation_credit: Decimal
    vps_credit: Decimal
    home_loan_credit: Decimal
    arrears_elected: bool
    arrears_tax: Decimal             # tax on arrears at earlier years' rates (only when elected)
    tax_on_taxable_income: Decimal   # slab tax + surcharge - credits
    final_taxes: list[FinalTaxLine]
    final_tax_total: Decimal
    total_tax: Decimal               # tax on taxable income + final taxes
    employer_tax: Decimal
    rent_tax_deducted: Decimal
    telecom_tax: Decimal
    electricity_tax_adjustable: Decimal
    electricity_minimum_tax: Decimal
    asset_tax_adjustable: Decimal    # 231B + 234 + 236K + 236C (adjustable part)
    asset_minimum_tax: Decimal       # 236C on property bought and sold in the same year
    other_tax_paid: Decimal
    tax_paid: Decimal
    balance: Decimal                 # positive = payable, negative = refund
    outcome: str                     # "payable", "refund" or "nil"
    steps: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def calculate_exempt_medical(medical_allowance: Decimal, basic_salary: Decimal, reimbursed: bool = False) -> Decimal:
    if reimbursed:
        return Decimal("0")
    limit = basic_salary * T.MEDICAL_EXEMPT_PCT_OF_BASIC / 100
    return min(medical_allowance, limit)


def calculate_slab_tax(taxable_income: Decimal) -> tuple[Decimal, str]:
    """Tax from the TY2026 salaried slab table. Returns (tax, explanation)."""
    if taxable_income <= T.SALARIED_SLABS[1][0]:
        return Decimal("0"), f"Taxable income does not exceed {fmt(T.SALARIED_SLABS[1][0])}, so slab tax is Rs 0"
    above, fixed, rate = [s for s in T.SALARIED_SLABS if taxable_income > s[0]][-1]
    tax = fixed + (taxable_income - above) * rate / 100
    return tax, f"Slab tax = {fmt(fixed)} + {rate}% of ({fmt(taxable_income)} - {fmt(above)}) = {fmt(tax)}"


def general_slab_tax(income: Decimal) -> Decimal:
    """Tax from Division I para (1), the general (non-salaried) table."""
    above, fixed, rate = [r for r in T.GENERAL_SLABS if income > r[0]][-1]
    return fixed + (income - above) * rate / 100


def calculate_surcharge(taxable_income: Decimal, tax: Decimal) -> Decimal:
    if taxable_income > T.SURCHARGE_THRESHOLD:
        return tax * T.SURCHARGE_RATE / 100
    return Decimal("0")


def calculate_average_rate_credit(tax: Decimal, taxable_income: Decimal, amount: Decimal, cap: Decimal) -> Decimal:
    """(A / B) x C, where C is the lesser of the amount paid and the cap."""
    if taxable_income <= 0 or tax <= 0:
        return Decimal("0")
    return tax / taxable_income * min(amount, cap)


def slab_tax_for_year(taxable_income: Decimal, year: int) -> Decimal:
    table = T.SALARIED_SLABS_BY_YEAR[year]
    if taxable_income <= table[1][0]:
        return Decimal("0")
    above, fixed, rate = [s for s in table if taxable_income > s[0]][-1]
    return fixed + (taxable_income - above) * rate / 100


def _add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:                          # 29 February
        return d.replace(year=d.year + n, day=28)


def _held_band(acquired: date, sold: date) -> int:
    """0 = held up to 1 year, 1 = more than 1 and up to 2 years, ... 6 = more than 6 years."""
    for n in range(1, 7):
        if sold <= _add_years(acquired, n):
            return n - 1
    return 6


HELD_WORDS = ["up to 1 year", "1 to 2 years", "2 to 3 years", "3 to 4 years", "4 to 5 years", "5 to 6 years",
              "more than 6 years"]


def property_gain_rate(pr: "Property") -> tuple[Decimal, str] | None:
    """The s.37(1A) rate for a property sold this tax year, and why; None if it can't be worked out."""
    first, last = date(T.TAX_YEAR - 1, 7, 1), date(T.TAX_YEAR, 6, 30)
    if pr.bought_this_year or (pr.acquired_on and pr.acquired_on >= date(*T.PROPERTY_GAIN_FLAT_FROM)):
        return T.PROPERTY_GAIN_FLAT_RATE, "bought on or after 1 July 2024"
    if not pr.acquired_on or pr.kind not in T.PROPERTY_GAIN_RATES:
        return None
    table = T.PROPERTY_GAIN_RATES[pr.kind]
    if pr.sold_on:
        band = _held_band(pr.acquired_on, pr.sold_on)
        return table[band], f"held {HELD_WORDS[band]}"
    # No sale date: it was sold during the tax year. If the rate is the same either way, the date doesn't matter
    early, late = _held_band(pr.acquired_on, first), _held_band(pr.acquired_on, last)
    if table[early] == table[late]:
        return table[early], f"held {HELD_WORDS[early]}" if early == late else f"held at least {HELD_WORDS[early]}"
    return None


def calculate_income_tax(case: TaxCase) -> Result:
    """Full calculation. With arrears, also tries the s.12(7) election and keeps the lower tax."""
    full = _calculate(case)
    if not case.arrears:
        return full

    total_arrears = sum((a.amount for a in case.arrears), Decimal("0"))
    if total_arrears > full.salary_income:
        raise ValueError("arrears cannot be more than income from salary")
    lines, extra = [], Decimal("0")
    for a in case.arrears:
        if a.tax_year not in T.SALARIED_SLABS_BY_YEAR or a.tax_year >= T.TAX_YEAR:
            raise HandOff(f"Arrears for tax year {a.tax_year} cannot be worked out here (tables cover "
                          f"2023 to {T.TAX_YEAR - 1}). Please consult a tax adviser.")
        if a.that_year_taxable_income + a.amount > T.SURCHARGE_THRESHOLD:
            raise HandOff(f"With arrears, your tax year {a.tax_year} income exceeds Rs 10 million, where a "
                          "surcharge applied. Please consult a tax adviser.")
        before = slab_tax_for_year(a.that_year_taxable_income, a.tax_year)
        after = slab_tax_for_year(a.that_year_taxable_income + a.amount, a.tax_year)
        extra += after - before
        lines.append(f"Arrears {fmt(a.amount)} for tax year {a.tax_year}: tax on that year's income "
                     f"{fmt(a.that_year_taxable_income)} rises from {fmt(before)} to {fmt(after)}, "
                     f"so {fmt(after - before)}")
    extra = whole(extra)
    elected = _calculate(case, exclude_salary=total_arrears)
    if elected.total_tax + extra >= full.total_tax:
        full.notes.append(f"Taxing your arrears at earlier years' rates would not lower your tax "
                          f"({fmt(elected.total_tax + extra)} against {fmt(full.total_tax)}), so they are "
                          "taxed with this year's salary.")
        return full

    r = elected
    r.salary_income += total_arrears
    r.arrears_elected, r.arrears_tax = True, extra
    r.total_tax += extra
    r.balance = whole(r.total_tax - r.tax_paid)
    r.outcome = "payable" if r.balance > 0 else "refund" if r.balance < 0 else "nil"
    outcome_line = r.steps.pop()
    r.steps.append(f"Arrears of {fmt(total_arrears)} taken out of this year's income (s.12(7) election):")
    r.steps.extend("  " + l for l in lines)
    r.steps.append(f"Total tax including arrears at earlier rates: {fmt(r.total_tax)}")
    r.steps.append(f"Tax payable with the return: {fmt(r.balance)}" if r.balance > 0
                   else f"Refund due: {fmt(-r.balance)}" if r.balance < 0 else "Nothing to pay and no refund")
    r.notes.append(f"Electing to tax your arrears at the rates of the years they relate to saves "
                   f"{fmt(full.total_tax - r.total_tax)}. The election must be made by notice to the "
                   "Commissioner by the return due date (s.12(8)).")
    return r


def _calculate(case: TaxCase, exclude_salary: Decimal = Decimal("0")) -> Result:
    steps, notes = [], []
    several = len(case.employers) > 1

    # 1. Salary income, employer by employer
    lines = []
    for e in case.employers:
        exempt = calculate_exempt_medical(e.medical_allowance, e.basic_salary, e.medical_reimbursed)
        line = EmployerLine(e.label, e.gross_salary, exempt, e.gross_salary - exempt, e.tax_deducted)
        lines.append(line)
        prefix = f"{e.label}: " if several else ""
        if e.medical_reimbursed and e.medical_allowance:
            why = (f"none, because the employer also reimburses medical bills, so the allowance of "
                   f"{fmt(e.medical_allowance)} is taxable")
        else:
            why = (f"lesser of {fmt(e.medical_allowance)} and 10% of basic {fmt(e.basic_salary)}: "
                   f"{fmt(exempt)}")
        steps.append(f"{prefix}Gross salary {fmt(e.gross_salary)}; exempt medical allowance {why}; "
                     f"income from salary {fmt(line.salary_income)}")

    gross = sum((l.gross_salary for l in lines), Decimal("0"))
    exempt_total = sum((l.exempt_medical for l in lines), Decimal("0"))
    salary_income = sum((l.salary_income for l in lines), Decimal("0"))
    if several:
        steps.append(f"Income from salary, all employers: {fmt(salary_income)}")
    if exclude_salary:
        salary_income -= exclude_salary
        steps.append(f"Less arrears taxed at earlier years' rates: {fmt(exclude_salary)}; "
                     f"this year's salary income {fmt(salary_income)}")

    # 2. Income from property (rent)
    property_income = Decimal("0")
    if case.rent_received:
        rent = case.rent_received
        repairs = rent * T.RENT_REPAIRS_FRACTION
        admin = min(case.rent_admin_costs, rent * T.RENT_ADMIN_CAP_PCT / 100)
        deductions = (repairs + case.rent_property_tax + case.rent_insurance + case.rent_loan_profit
                      + admin + case.rent_other_deductions)
        property_income = max(rent - deductions, Decimal("0"))
        parts = [f"repairs allowance 1/5 {fmt(repairs)}"]
        for label, v in (("property tax", case.rent_property_tax), ("insurance", case.rent_insurance),
                         ("loan profit", case.rent_loan_profit), ("admin (max 4%)", admin),
                         ("other", case.rent_other_deductions)):
            if v:
                parts.append(f"{label} {fmt(v)}")
        steps.append(f"Rent received {fmt(rent)}; less {', '.join(parts)}; "
                     f"income from property {fmt(property_income)}")
        if rent - deductions < 0:
            notes.append("Your property expenses are more than the rent. The loss is not carried into "
                         "this calculation; check with a tax adviser.")

    # 2b. Gifts and loans that count as income (s.39)
    other_sources = Decimal("0")
    for rc in case.receipts:
        reason = rc.taxable_reason()
        if reason:
            other_sources += rc.amount
            steps.append(f"{rc.label or rc.kind.capitalize()} {fmt(rc.amount)} counts as income: {reason}")
    if other_sources:
        notes.append("Gifts and loans count as income unless they come through a bank, cheque or digital "
                     "transfer from someone with an NTN (and, for gifts, from a relative). Keep the bank "
                     "records and the giver's NTN.")

    # 3. Taxable income
    income = salary_income + property_income + other_sources
    if property_income or other_sources:
        steps.append(f"Total income: {fmt(income)}")
    zakat = min(case.zakat_deducted, income)
    taxable = income - zakat
    if zakat:
        steps.append(f"Less Zakat deducted by bank: {fmt(zakat)}")

    # School fees (s.60D) - only below Rs 1.5M taxable income
    fee_allowance = Decimal("0")
    if case.school_fees_paid:
        if taxable < T.SCHOOL_FEE_INCOME_LIMIT and case.children > 0:
            fee_allowance = whole(min(case.school_fees_paid * T.SCHOOL_FEE_PCT_OF_FEES / 100,
                                      taxable * T.SCHOOL_FEE_PCT_OF_INCOME / 100,
                                      T.SCHOOL_FEE_PER_CHILD * case.children))
            taxable -= fee_allowance
            steps.append(f"Less school fee allowance (lesser of 5% of fees {fmt(case.school_fees_paid)}, "
                         f"25% of income, Rs 60,000 x {case.children} children): {fmt(fee_allowance)}")
            notes.append("School fee allowance needs the school's NTN on the receipts, and only one parent "
                         "can claim it.")
        else:
            notes.append("School fees give no allowance here: it applies only when taxable income is below "
                         "Rs 1.5 million (and children are entered).")
    steps.append(f"Taxable income: {fmt(taxable)}")

    # Salaried slabs only if salary is MORE than 75% of taxable income
    if taxable > 0 and (salary_income + exclude_salary) * 100 <= (taxable + exclude_salary) * T.SALARY_SHARE_PCT:
        share = (salary_income + exclude_salary) / (taxable + exclude_salary) * 100
        raise HandOff(f"Your salary is {share:.1f}% of your taxable income. Salaried tax rates apply only "
                      "when salary is more than 75%, so your return needs the non-salaried rates. "
                      "Please consult a tax adviser.")

    # Profit on debt above Rs 5M falls outside the final-tax regime
    profit_on_debt = case.bank_profit + case.savings_certificate_profit
    if profit_on_debt > T.PROFIT_ON_DEBT_FINAL_LIMIT:
        raise HandOff(f"Your profit on debt is {fmt(profit_on_debt)}, above Rs 5 million, so it is taxed "
                      "as normal income rather than at the flat rate. Please consult a tax adviser.")

    # 4. Tax on taxable income
    tax, how = calculate_slab_tax(taxable)
    steps.append(how)
    extra = calculate_surcharge(taxable, tax)
    if extra:
        steps.append(f"Surcharge 9% (taxable income above {fmt(T.SURCHARGE_THRESHOLD)}): {fmt(extra)}")
    before_credits = whole(tax + extra)
    if case.donations or case.donations_to_associate or case.vps_contribution or case.home_loan_markup:
        steps.append(f"Tax before credits: {fmt(before_credits)}")

    # 4b. Tax credits, all at the average rate of the slab tax
    pct = lambda share: taxable * share / 100
    donation_credit = vps_credit = Decimal("0")
    if case.donations or case.donations_to_associate:
        assoc = min(case.donations_to_associate, pct(T.DONATION_CAP_ASSOCIATE_PCT))
        allowed = min(case.donations + assoc, pct(T.DONATION_CAP_PCT))
        donation_credit = whole(calculate_average_rate_credit(tax, taxable, allowed, allowed))
        paid_total = case.donations + case.donations_to_associate
        steps.append(f"Donation credit: donations {fmt(paid_total)}, allowed {fmt(allowed)} "
                     f"(cap 30% of taxable income = {fmt(pct(T.DONATION_CAP_PCT))}"
                     + (f"; associate donations capped at 15% = {fmt(pct(T.DONATION_CAP_ASSOCIATE_PCT))}"
                        if case.donations_to_associate else "")
                     + f"); credit = {fmt(tax)} / {fmt(taxable)} x {fmt(allowed)} = {fmt(donation_credit)}")
        if allowed < paid_total:
            notes.append(f"Only {fmt(allowed)} of your {fmt(paid_total)} donations counts for the credit "
                         "because of the legal cap.")
    if case.vps_contribution:
        allowed = min(case.vps_contribution, pct(T.VPS_CAP_PCT))
        vps_credit = whole(calculate_average_rate_credit(tax, taxable, allowed, allowed))
        steps.append(f"Voluntary pension credit: contribution {fmt(case.vps_contribution)}, allowed "
                     f"{fmt(allowed)} (cap 20% of taxable income = {fmt(pct(T.VPS_CAP_PCT))}); "
                     f"credit = {fmt(tax)} / {fmt(taxable)} x {fmt(allowed)} = {fmt(vps_credit)}")
        if allowed < case.vps_contribution:
            notes.append(f"Only {fmt(allowed)} of your {fmt(case.vps_contribution)} pension contribution "
                         "counts for the credit because of the legal cap.")
    home_credit = Decimal("0")
    if case.home_loan_markup:
        allowed = min(case.home_loan_markup, pct(T.HOME_LOAN_CAP_PCT))
        home_credit = whole(calculate_average_rate_credit(tax, taxable, allowed, allowed))
        steps.append(f"Home-loan markup credit: markup {fmt(case.home_loan_markup)}, allowed {fmt(allowed)} "
                     f"(cap 30% of taxable income = {fmt(pct(T.HOME_LOAN_CAP_PCT))}); credit = {fmt(tax)} / "
                     f"{fmt(taxable)} x {fmt(allowed)} = {fmt(home_credit)}")
        notes.append("Home-loan credit applies only to a loan from a bank, SECP-regulated institution or "
                     "government body for one house (land up to 2,500 sq ft) or flat (up to 2,000 sq ft), "
                     "and only once per house in 15 years.")
    credits = donation_credit + vps_credit + home_credit
    normal_tax = max(before_credits - credits, Decimal("0"))
    if credits:
        steps.append(f"Tax after credits: {fmt(normal_tax)}")

    # 4c. Electricity tax: minimum-tax part vs adjustable part, month by month (s.235(4))
    elec_min = elec_adj = Decimal("0")
    for bill, charged in case.electricity_bills:
        if not charged:
            continue
        above = max(bill - T.ELECTRICITY_MIN_TAX_MONTHLY_BILL, Decimal("0"))
        adjustable = charged * above / bill if bill else Decimal("0")
        elec_adj += adjustable
        elec_min += charged - adjustable
    elec_min, elec_adj = whole(elec_min), whole(elec_adj)
    if elec_min or elec_adj:
        steps.append(f"Electricity tax charged {fmt(elec_min + elec_adj)}: minimum tax on the first "
                     f"Rs 30,000 of each monthly bill {fmt(elec_min)}; adjustable {fmt(elec_adj)}")
        notes.append("Electricity tax is only charged to people who are not on the Active Taxpayers List. "
                     "Filing this return puts you on the list, so it should stop.")
        if normal_tax < elec_min:
            steps.append(f"Tax on taxable income raised to the electricity minimum tax: {fmt(elec_min)}")
            normal_tax = elec_min

    # 4d. Advance tax on assets
    asset_adj = asset_min = Decimal("0")
    for v in case.vehicles:
        paid_v = v.advance_tax_231b + v.token_tax_234
        asset_adj += paid_v
        bits = []
        if v.advance_tax_231b:
            bits.append(f"advance tax (231B) {fmt(v.advance_tax_231b)}")
        if v.token_tax_234:
            bits.append(f"token-tax income tax (234) {fmt(v.token_tax_234)}")
        if bits:
            steps.append(f"{v.label} ({v.state}): " + ", ".join(bits) + " - adjustable")
    for pr in case.properties:
        if pr.advance_tax_236k:
            asset_adj += pr.advance_tax_236k
            steps.append(f"{pr.label} ({pr.state}): advance tax on purchase (236K) "
                         f"{fmt(pr.advance_tax_236k)} - adjustable")
        if pr.advance_tax_236c:
            if pr.state == "sold" and pr.bought_this_year:
                asset_min += pr.advance_tax_236c
                steps.append(f"{pr.label} (bought and sold this year): advance tax on sale (236C) "
                             f"{fmt(pr.advance_tax_236c)} - minimum tax, not refundable")
            else:
                asset_adj += pr.advance_tax_236c
                steps.append(f"{pr.label} ({pr.state}): advance tax on sale (236C) "
                             f"{fmt(pr.advance_tax_236c)} - adjustable")
    if asset_min and normal_tax < elec_min + asset_min:
        steps.append(f"Tax on taxable income raised to the minimum tax: {fmt(elec_min + asset_min)}")
        normal_tax = elec_min + asset_min

    # 5. Final taxes (bank profit, savings certificates, dividends)
    finals = []
    for label, amount, rate, deducted in (
        ("Bank profit", case.bank_profit, T.BANK_PROFIT_RATE, case.bank_profit_tax_deducted),
        ("Savings certificates profit", case.savings_certificate_profit, T.OTHER_PROFIT_ON_DEBT_RATE,
         case.savings_certificate_tax_deducted),
        ("Dividends", case.dividends, case.dividend_rate, case.dividend_tax_deducted),
    ):
        if not amount:
            continue
        due = whole(amount * rate / 100)
        tax_line = max(due, deducted)
        shortfall = max(due - deducted, Decimal("0"))
        finals.append(FinalTaxLine(label, amount, rate, tax_line, deducted, shortfall))
        steps.append(f"{label} {fmt(amount)}: final tax {rate}% = {fmt(due)}; deducted at source {fmt(deducted)}"
                     + (f"; short by {fmt(shortfall)}" if shortfall else ""))
        if deducted > due:
            notes.append(f"More tax was deducted on your {label.lower()} ({fmt(deducted)}) than the "
                         f"{rate}% rate gives ({fmt(due)}). The extra is not counted as a refund here; "
                         "it may be because you were not on the Active Taxpayers List. Check with a tax adviser.")
    # Shares / mutual fund units sold (s.37A): a separate block, settled by the tax NCCPL or the fund deducted
    if case.securities_gain:
        cgt = case.securities_tax_deducted
        rate = (cgt * 100 / case.securities_gain).quantize(Decimal("0.01")) if case.securities_gain else Decimal("0")
        finals.append(FinalTaxLine("Capital gain on shares / mutual funds (s.37A)", case.securities_gain, rate, cgt,
                                   cgt, Decimal("0")))
        steps.append(f"Capital gain on shares / mutual funds {fmt(case.securities_gain)}: taxed separately (s.37A); "
                     f"tax worked out and deducted by NCCPL or the fund {fmt(cgt)}")
        notes.append("The capital gain on shares and mutual fund units and its tax are taken from your NCCPL "
                     "certificate (or the fund's statement) as they are: NCCPL works the tax out by how long each "
                     "holding was kept. A capital loss is not carried forward here.")
    # Property sold (s.37(1A)): the gain is taxed as a separate block; 236C paid on the sale is adjustable against it
    for pr in case.properties:
        if pr.state != "sold":
            continue
        name = pr.label or pr.kind
        gain = pr.sale_price - pr.cost
        if gain <= 0:
            steps.append(f"{name} sold for {fmt(pr.sale_price)}, cost {fmt(pr.cost)}: no capital gain, no tax on it")
            if gain < 0:
                notes.append(f"You made a loss of {fmt(-gain)} on {name}. A loss on property is not set off "
                             "against other income.")
            continue
        found = property_gain_rate(pr)
        if found is None:
            why = ("the kind of property is 'other'" if pr.kind not in T.PROPERTY_GAIN_RATES and pr.acquired_on
                   else "the date you bought it is missing" if not pr.acquired_on
                   else "the rate depends on the date you sold it, which is missing")
            notes.append(f"You sold {name} at a gain of {fmt(gain)}. Its capital gain tax (s.37(1A)) could not be "
                         f"worked out because {why}. Add it, or check with a tax adviser.")
            continue
        rate, why = found
        cgt = whole(gain * rate / 100)
        if not pr.on_atl and why.startswith("bought on or after"):
            # Division VIII: not on the ATL on the date of sale -> the Division I (slab) rates, not less than 15%.
            # IRIS (live 19 Dec 2026) taxes the gain at the average rate of the slab tax on taxable income plus
            # the gain: 600,000 on 4,661,000 -> 1,022,350 / 5,261,000 = 19.43% -> 116,596.
            # Which Division I table: the salaried one only while salary is more than 75% of taxable income plus
            # the gain (IRIS, live 19 Dec 2026: salary 2,700,000 of 4,476,000 -> the general table, 1,160,400 =
            # 25.92% -> 311,099; plan 3, salary over 75% of 5,261,000 -> the salaried table)
            base = taxable + gain
            salaried = salary_income * 100 > base * T.SALARY_SHARE_PCT
            slab = calculate_slab_tax(base)[0] if salaried else general_slab_tax(base)
            avg = slab * 100 / base if base > 0 else Decimal("0")
            if avg > rate:
                rate = avg.quantize(Decimal("0.01"))
                cgt = whole(gain * slab / base)
                why += (", and you were not on the Active Taxpayers List on the date of sale, so the slab rates "
                        f"apply ({'salaried' if salaried else 'general, as salary is not more than 75% of it'}): "
                        f"tax on {fmt(base)} (taxable income + gain) is {fmt(whole(slab))}, an average of "
                        f"{rate}% (not less than 15%)")
            else:
                why += ", and you were not on the Active Taxpayers List on the date of sale (slab rates, at least 15%)"
        # Bought on or before 30 June 2024: Division VIII's holding-period table applies whether or not the seller is
        # on the ATL (checked with Vakil, 19 Dec 2026)
        finals.append(FinalTaxLine(f"Property gain on {name} (s.37(1A))", gain, rate, cgt, Decimal("0"), cgt))
        steps.append(f"{name}: sold for {fmt(pr.sale_price)} - cost {fmt(pr.cost)} = gain {fmt(gain)}; "
                     f"{why}, so {rate}% = {fmt(cgt)} (s.37(1A), taxed separately)")
    if any(f.label.startswith("Property gain") for f in finals):
        notes.append("Advance tax paid on a property sale (236C) is set against the total tax. The gain's rate "
                     "depends on whether you were on the Active Taxpayers List on the date of sale.")
    final_total = sum((f.tax for f in finals), Decimal("0"))

    total = normal_tax + final_total
    if finals:
        steps.append(f"Total tax: {fmt(normal_tax)} on taxable income + {fmt(final_total)} final taxes "
                     f"= {fmt(total)}")
    elif not credits or elec_min + asset_min > before_credits - credits:
        steps.append(f"Total tax: {fmt(total)}")

    # 6. Tax already paid
    employer_tax = sum((l.tax_deducted for l in lines), Decimal("0"))
    final_deducted = sum((f.deducted for f in finals), Decimal("0"))
    paid = (employer_tax + case.rent_tax_deducted + case.telecom_tax_paid + elec_min + elec_adj
            + asset_adj + asset_min + case.other_tax_paid + final_deducted)
    parts = [f"{l.label} {fmt(l.tax_deducted)}" for l in lines] if several else [f"employer {fmt(employer_tax)}"]
    if case.rent_tax_deducted:
        parts.append(f"tenant {fmt(case.rent_tax_deducted)}")
    if case.telecom_tax_paid:
        parts.append(f"phone/internet {fmt(case.telecom_tax_paid)}")
    if elec_min or elec_adj:
        parts.append(f"electricity {fmt(elec_min + elec_adj)}")
    if asset_adj or asset_min:
        parts.append(f"vehicles/property {fmt(asset_adj + asset_min)}")
    if case.other_tax_paid:
        parts.append(f"other {fmt(case.other_tax_paid)}")
    if final_deducted:
        parts.append(f"deducted on bank profit/dividends/shares {fmt(final_deducted)}")
    steps.append(f"Tax already paid: {' + '.join(parts)} = {fmt(paid)}")

    # 7. Refund or payable
    balance = whole(total - paid)
    if balance > 0:
        outcome = "payable"
        steps.append(f"Tax payable with the return: {fmt(balance)}")
        if several and employer_tax < normal_tax:
            notes.append(
                "Each employer deducted tax as if its salary were your only income. Added together, "
                "your salary falls in a higher slab, so the difference is payable with the return."
            )
    elif balance < 0:
        outcome = "refund"
        steps.append(f"Refund due: {fmt(-balance)}")
    else:
        outcome = "nil"
        steps.append("Nothing to pay and no refund")

    return Result(
        employers=lines, gross_salary=gross, exempt_medical=exempt_total,
        salary_income=salary_income, property_income=property_income,
        other_sources_income=other_sources, zakat=zakat, school_fee_allowance=fee_allowance,
        taxable_income=taxable, slab_tax=whole(tax), surcharge=whole(extra),
        tax_before_credits=before_credits, donation_credit=donation_credit, vps_credit=vps_credit,
        home_loan_credit=home_credit, arrears_elected=False, arrears_tax=Decimal("0"),
        tax_on_taxable_income=normal_tax, final_taxes=finals, final_tax_total=final_total,
        total_tax=total, employer_tax=employer_tax, rent_tax_deducted=case.rent_tax_deducted,
        telecom_tax=case.telecom_tax_paid, electricity_tax_adjustable=elec_adj,
        electricity_minimum_tax=elec_min, asset_tax_adjustable=asset_adj, asset_minimum_tax=asset_min,
        other_tax_paid=case.other_tax_paid, tax_paid=paid,
        balance=balance, outcome=outcome, steps=steps, notes=notes,
    )


def show(r: Result) -> str:
    out = "\n".join(r.steps)
    if r.notes:
        out += "\n\nNote: " + "\nNote: ".join(r.notes)
    return out
