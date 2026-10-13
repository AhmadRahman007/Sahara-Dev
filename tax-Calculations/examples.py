"""
Worked examples: run  python examples.py
Plain numbers are fine here: the calculator converts every input to Decimal.
"""
# pyright: reportArgumentType=false
from calculator import Arrear, Employer, Property, TaxCase, Vehicle, calculate, show, single

print("=== Golden person (one employer) ===")
print(show(calculate(single(
    gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
    employer_tax=272_400, zakat_deducted=9_500, other_tax_paid=45_000,
))))

print("\n=== Donations and voluntary pension ===")
print(show(calculate(single(
    gross_salary=2_400_000, basic_salary=1_500_000, medical_allowance=150_000, employer_tax=125_000,
    zakat_deducted=25_000, donations=100_000, vps_contribution=200_000,
))))

print("\n=== Golden person + rent + bank profit + dividends ===")
print(show(calculate(single(
    gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
    employer_tax=272_400, zakat_deducted=9_500, other_tax_paid=45_000,
    rent_received=600_000, rent_property_tax=12_000, rent_tax_deducted=0,
    bank_profit=80_000, bank_profit_tax_deducted=16_000,
    dividends=50_000, dividend_tax_deducted=7_500,
))))

print("\n=== First-time filer: phone tax + electricity tax (not on the ATL) ===")
print(show(calculate(single(
    gross_salary=1_000_000, basic_salary=600_000, medical_allowance=60_000, employer_tax=3_000,
    telecom_tax_paid=6_000,
    electricity_bills=[(40_000, 3_000)] * 4 + [(26_000, 1_950)] * 2,
))))

print("\n=== Golden person with the 45,000 shown as a plot purchase, plus an owned car ===")
print(show(calculate(single(
    gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
    employer_tax=272_400, zakat_deducted=9_500,
    properties=[Property("bought", "plot", cost=3_000_000, advance_tax_236k=45_000)],
    vehicles=[Vehicle("owned", "car", cost=1_800_000, token_tax_234=5_000)],
))))

print("\n=== Arrears for last year, election saves tax ===")
print(show(calculate(single(
    gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000, employer_tax=272_400,
    arrears=[Arrear(2025, 400_000, that_year_taxable_income=900_000)],
))))

print("\n=== Changed jobs in January ===")
print(show(calculate(TaxCase(employers=[
    Employer(1_300_000, 700_000, 70_000, 20_000, label="Employer A (Jul-Dec, incl. leave encashment 100,000)"),
    Employer(1_500_000, 900_000, 90_000, 100_000, label="Employer B (Jan-Jun)"),
]))))
