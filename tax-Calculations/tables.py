"""
Tax tables for Tax Year 2026 (1 July 2025 - 30 June 2026).

Source: Income Tax Ordinance 2001, amended up to 31 July 2025 (Finance Act 2025).
  - Salaried slabs: First Schedule, Part I, Division I, clause (2)
  - Surcharge: section 4AB, proviso for salary income
  - Medical allowance exemption: Second Schedule, Part I, clause (139)
  - Tax credits: s.61 (donations), s.63 (approved pension fund)
  - Income from property: s.15, deductions s.15A; tenant's withholding s.155 (adjustable)
  - Profit on debt: s.7B + First Schedule Part I Division IIIA (final tax, s.8)
  - Dividends: s.5 + First Schedule Part I Division III (final tax, s.8)
  - Phone/internet advance tax: s.236 (adjustable)
  - Electricity advance tax: s.235 (not charged to domestic consumers on the ATL; for others
    s.235(4): tax on the first Rs 30,000 of a monthly bill is minimum tax, above that adjustable)
  - Vehicles: s.231B advance tax on registration/transfer (adjustable, s.231B(5));
    s.234 tax with the yearly token tax (adjustable)
  - Property: s.236K advance tax on purchase (adjustable, s.236K(2));
    s.236C advance tax on sale (adjustable, s.236C(2); MINIMUM tax if the property was bought
    and sold in the same tax year, proviso to s.236C(2))
  - Capital gain on property: s.37(1A), First Schedule Part I Division VIII (a separate block of tax,
    rates for a filer on the Active Taxpayers List): 15% if acquired on or after 1 July 2024; if acquired
    before, a rate by holding period and kind (open plot / constructed property / flat)
  - School fees: s.60D deductible allowance
  - Home-loan markup: s.63A tax credit
  - Gifts / loans as income: s.39(1)(la) (gift not from a relative, s.85(5)) and s.39(3)
    (gift or loan not received through a bank / cheque / digital means from an NTN holder)
  - Arrears: s.12(7) election to tax at the rates of the year the salary relates to.
    Earlier salaried tables are taken from the footnotes of the same First Schedule page.
"""
from decimal import Decimal

TAX_YEAR = 2026

# Each row: (income must EXCEED this, fixed tax, rate % on the part above it)
SALARIED_SLABS = [
    (Decimal("0"),         Decimal("0"),       Decimal("0")),
    (Decimal("600000"),    Decimal("0"),       Decimal("1")),
    (Decimal("1200000"),   Decimal("6000"),    Decimal("11")),
    (Decimal("2200000"),   Decimal("116000"),  Decimal("23")),
    (Decimal("3200000"),   Decimal("346000"),  Decimal("30")),
    (Decimal("4100000"),   Decimal("616000"),  Decimal("35")),
]

# Division I para (1): the general (non-salaried) table, TY2026 (Finance Act 2025). Used for a non-ATL property gain
# (Division VIII) when salary is not more than 75% of taxable income plus the gain (IRIS, live 19 Dec 2026)
GENERAL_SLABS = [
    (Decimal("0"),         Decimal("0"),       Decimal("0")),
    (Decimal("600000"),    Decimal("0"),       Decimal("15")),
    (Decimal("1200000"),   Decimal("90000"),   Decimal("20")),
    (Decimal("1600000"),   Decimal("170000"),  Decimal("30")),
    (Decimal("3200000"),   Decimal("650000"),  Decimal("40")),
    (Decimal("5600000"),   Decimal("1610000"), Decimal("45")),
]

# Earlier years' salaried tables (for arrears, s.12(7)); same (above, fixed, rate%) layout
SALARIED_SLABS_BY_YEAR = {
    2026: SALARIED_SLABS,                                          # Finance Act 2025
    2025: [(Decimal("0"), Decimal("0"), Decimal("0")),             # Finance Act 2024
           (Decimal("600000"), Decimal("0"), Decimal("5")),
           (Decimal("1200000"), Decimal("30000"), Decimal("15")),
           (Decimal("2200000"), Decimal("180000"), Decimal("25")),
           (Decimal("3200000"), Decimal("430000"), Decimal("30")),
           (Decimal("4100000"), Decimal("700000"), Decimal("35"))],
    2024: [(Decimal("0"), Decimal("0"), Decimal("0")),             # Finance Act 2023
           (Decimal("600000"), Decimal("0"), Decimal("2.5")),
           (Decimal("1200000"), Decimal("15000"), Decimal("12.5")),
           (Decimal("2400000"), Decimal("165000"), Decimal("22.5")),
           (Decimal("3600000"), Decimal("435000"), Decimal("27.5")),
           (Decimal("6000000"), Decimal("1095000"), Decimal("35"))],
    2023: [(Decimal("0"), Decimal("0"), Decimal("0")),             # Finance Act 2022
           (Decimal("600000"), Decimal("0"), Decimal("2.5")),
           (Decimal("1200000"), Decimal("15000"), Decimal("12.5")),
           (Decimal("2400000"), Decimal("165000"), Decimal("20")),
           (Decimal("3600000"), Decimal("405000"), Decimal("25")),
           (Decimal("6000000"), Decimal("1005000"), Decimal("32.5")),
           (Decimal("12000000"), Decimal("2955000"), Decimal("35"))],
}

SURCHARGE_THRESHOLD = Decimal("10000000")   # applies when taxable income exceeds Rs 10M
SURCHARGE_RATE = Decimal("9")               # % of the slab tax

MEDICAL_EXEMPT_PCT_OF_BASIC = Decimal("10") # medical allowance tax-free up to 10% of basic

# Tax credits (Part X of Chapter III), as % of taxable income
DONATION_CAP_PCT = Decimal("30")            # s.61(2), individual
DONATION_CAP_ASSOCIATE_PCT = Decimal("15")  # s.61(2) proviso, donation to an associate
VPS_CAP_PCT = Decimal("20")                 # s.63(2), approved pension fund
HOME_LOAN_CAP_PCT = Decimal("30")           # s.63A(2), markup on low-cost housing loan

# School fees, s.60D
SCHOOL_FEE_INCOME_LIMIT = Decimal("1500000")  # taxable income must be LESS than this
SCHOOL_FEE_PCT_OF_FEES = Decimal("5")
SCHOOL_FEE_PCT_OF_INCOME = Decimal("25")
SCHOOL_FEE_PER_CHILD = Decimal("60000")

# Salaried slabs apply only when salary EXCEEDS this % of taxable income
# (First Schedule, Part I, Division I, clause (2)). Otherwise: hand off.
SALARY_SHARE_PCT = Decimal("75")

# Income from property (s.15A)
RENT_REPAIRS_FRACTION = Decimal("0.2")      # s.15A(1)(a): one-fifth of rent, automatic
RENT_ADMIN_CAP_PCT = Decimal("4")           # s.15A(1)(h): admin/collection costs, up to 4% of rent

# Final taxes (s.8): taxed on the gross amount, kept out of taxable income
PROFIT_ON_DEBT_FINAL_LIMIT = Decimal("5000000")  # s.7B(3)(b): above this, s.7B does not apply -> hand off
BANK_PROFIT_RATE = Decimal("20")            # Division IIIA (a): bank / financial institution deposits
OTHER_PROFIT_ON_DEBT_RATE = Decimal("15")   # Division IIIA (c): e.g. savings certificates for individuals
DIVIDEND_RATE = Decimal("15")               # Division III (b): normal case

# Capital gain on property, s.37(1A), Division VIII (filer on the Active Taxpayers List)
PROPERTY_GAIN_FLAT_FROM = (2024, 7, 1)      # acquired on or after this date: one rate
PROPERTY_GAIN_FLAT_RATE = Decimal("15")
# Acquired on or before 30 June 2024: rate by holding period. Index 0 = held up to 1 year,
# 1 = more than 1 and up to 2 years, ... 6 = more than 6 years.
PROPERTY_GAIN_RATES = {
    "plot":  [Decimal(x) for x in ("15", "12.5", "10", "7.5", "5", "2.5", "0")],   # open plot
    "house": [Decimal(x) for x in ("15", "10", "7.5", "5", "0", "0", "0")],        # constructed property
    "flat":  [Decimal(x) for x in ("15", "7.5", "0", "0", "0", "0", "0")],
}

ELECTRICITY_MIN_TAX_MONTHLY_BILL = Decimal("30000")  # s.235(4)(a)/(b): up to Rs 360,000 a year
# Other dividend rates exist (mutual funds 25%/15% by debt/equity mix; 25% from companies paying
# no tax; 35% REIT SPV; 7.5% IPPs). For those, pass the rate shown on the certificate.


def check_slabs() -> None:
    """Each row's fixed tax must equal the tax built up by the rows before it."""
    for year, table in SALARIED_SLABS_BY_YEAR.items():
        for prev, cur in zip(table, table[1:]):
            expected = prev[1] + (cur[0] - prev[0]) * prev[2] / 100
            if expected != cur[1]:
                raise ValueError(f"TY{year} slab table error at Rs {cur[0]:,}: "
                                 f"fixed {cur[1]:,}, expected {expected:,}")


check_slabs()
