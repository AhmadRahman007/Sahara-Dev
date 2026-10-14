"""Four test people. For each: the filled form (as the board would send it), the expected result from
tax-Calculations, and the documents they'd upload (PDFs with a text layer, plus a scanned photo).

The bank statement's closing balance is set so the wealth statement balances, the way a real
person's would."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tax-Calculations"))
from form import TaxForm, run  # noqa: E402

HERE = Path(__file__).parent
DOCS = HERE / "docs"
DOCS.mkdir(exist_ok=True)

NO = dict(filed_last_year=False, filed_on_time=None, changed_jobs=False, bonus_or_arrears=False,
          married_or_children=False, vehicles=False, property=False, other_income=False,
          zakat_donations_pension=False, loans=False, gifts=False, other_assets=False)
GATES = dict(resident=True, pensioner=False, business_or_freelance=False, foreign_over_limit=False)
EXP0 = {k: 0 for k in ["rent", "rates_taxes", "vehicle", "travel", "electricity", "water", "gas", "telephone",
                       "insurance_security", "medical", "education", "club", "functions",
                       "annuity_insurance_other", "other", "family_contribution"]}


def answers(**yes):
    a = dict(NO, **yes)
    return {k: v for k, v in a.items() if v is not None}


CASES = {}

# A. The golden person: salary certificate (PDF) + bank statement (PDF)
CASES["A_golden"] = {
    "answers": answers(filed_last_year=True, filed_on_time=True, vehicles=True, property=True,
                       zakat_donations_pension=True, other_assets=True),
    "employers": [dict(label="Acme Textiles (Pvt) Ltd", gross_salary=3060000, basic_salary=1800000,
                       medical_allowance=180000, medical_reimbursed=False, tax_deducted=272400)],
    "vehicles": [dict(label="Car", kind="car", state="owned", cost=1800000, token_tax_234=0)],
    "properties": [dict(label="Plot", kind="plot", state="bought", cost=3000000, advance_tax_236k=45000)],
    "contributions": dict(zakat_deducted=9500, donations=0, vps_contribution=0),
    "bills": dict(telecom_tax_paid=0, electricity_tax_charged=False),
    "wealth": dict(assets=[dict(head="cash", description="Meezan Bank account", opening=4080400, closing=None),
                           dict(head="motor_vehicle", description="Car", opening=1800000, closing=1800000),
                           dict(head="property", description="Plot", opening=0, closing=3000000),
                           dict(head="precious_possession", description="Gold", opening=300000, closing=300000),
                           dict(head="household_effects", description="Furniture", opening=200000, closing=200000)],
                   liabilities=[],
                   expenses=dict(EXP0, vehicle=240000, travel=60000, electricity=180000, water=12000, gas=36000,
                                 telephone=48000, medical=60000, functions=84000, other=480000)),
}

# B. Changed jobs, married with 2 children: two salary certificates (one PDF, one SCANNED photo),
#    school fees (income under 1.5M), phone tax.
CASES["B_two_jobs_kids"] = {
    "answers": answers(filed_last_year=True, filed_on_time=True, changed_jobs=True, married_or_children=True),
    "employers": [dict(label="Lahore Foods Ltd", gross_salary=720000, basic_salary=432000, medical_allowance=43200,
                       medical_reimbursed=False, tax_deducted=1200),
                  dict(label="Indus Pharma (Pvt) Ltd", gross_salary=780000, basic_salary=468000,
                       medical_allowance=46800, medical_reimbursed=False, tax_deducted=6000)],
    "family": dict(children=2, school_fees_paid=300000),
    "bills": dict(telecom_tax_paid=3500, electricity_tax_charged=False),
    "wealth": dict(assets=[dict(head="cash", description="HBL account", opening=650000, closing=None),
                           dict(head="household_effects", description="Furniture", opening=150000, closing=150000)],
                   liabilities=[],
                   expenses=dict(EXP0, rent=360000, electricity=96000, gas=24000, telephone=30000, education=300000,
                                 medical=40000, other=420000)),
}

# C. First-time filer with other income: bank tax certificate (PDF), rent, donations, car sold,
#    income tax charged on electricity bills (not on the ATL), employer pays medical bills.
CASES["C_first_time_other_income"] = {
    "answers": answers(vehicles=True, other_income=True, zakat_donations_pension=True, other_assets=True),
    "employers": [dict(label="Karachi Logistics (Pvt) Ltd", gross_salary=4200000, basic_salary=2520000,
                       medical_allowance=252000, medical_reimbursed=True, tax_deducted=600000)],
    "vehicles": [dict(label="Honda City", kind="car", state="sold", cost=2000000, sale_price=2300000)],
    "other_income": dict(rent=dict(rent_received=600000, tax_deducted_by_tenant=30000),
                         bank_profit=dict(amount=120000, tax_deducted=24000)),
    "contributions": dict(zakat_deducted=12000, donations=50000, vps_contribution=0),
    "bills": dict(telecom_tax_paid=6000, electricity_tax_charged=True,
                  electricity_bills=[dict(month="July 2025", bill=40000, tax=3000),
                                     dict(month="August 2025", bill=36000, tax=2700)]),
    "wealth": dict(assets=[dict(head="cash", description="UBL account", opening=1500000, closing=None),
                           dict(head="motor_vehicle", description="Honda City", opening=2000000, closing=0),
                           dict(head="property", description="Flat, Clifton (rented out)", opening=9000000,
                                closing=9000000),
                           dict(head="precious_possession", description="Gold", opening=500000, closing=500000)],
                   liabilities=[],
                   expenses=dict(EXP0, vehicle=120000, travel=150000, electricity=420000, gas=40000, telephone=60000,
                                 medical=80000, functions=200000, other=900000)),
}

# D. High earner (surcharge), owns a house with a home loan, took a bank loan, got a gift from his father.
CASES["D_high_earner"] = {
    "answers": answers(filed_last_year=True, filed_on_time=True, property=True, loans=True, gifts=True,
                       zakat_donations_pension=True),
    "employers": [dict(label="Pak Telecom Ltd", gross_salary=13200000, basic_salary=7920000, medical_allowance=792000,
                       medical_reimbursed=False, tax_deducted=3600000)],
    "properties": [dict(label="House, DHA", kind="house", state="owned", cost=25000000)],
    "loans": dict(loans_taken=[dict(label="Bank personal loan", amount=1000000, through_bank=True, giver_has_ntn=True)],
                  has_home_loan=True, home_loan_markup=400000),
    "gifts": dict(gifts_received=[dict(label="From father", amount=500000, from_relative=True, through_bank=True,
                                       giver_has_ntn=True)], inheritance=0, gifts_given=100000),
    "contributions": dict(zakat_deducted=0, donations=200000, vps_contribution=300000),
    "bills": dict(telecom_tax_paid=12000, electricity_tax_charged=False),
    "wealth": dict(assets=[dict(head="cash", description="Standard Chartered account", opening=3000000, closing=None),
                           dict(head="property", description="House, DHA", opening=25000000, closing=25000000),
                           dict(head="investment", description="Mutual funds", opening=2000000, closing=2500000)],
                   liabilities=[dict(head="mortgage", description="Home loan", opening=8000000, closing=7400000),
                                dict(head="loan", description="Bank personal loan", opening=0, closing=950000)],
                   expenses=dict(EXP0, vehicle=600000, travel=900000, electricity=700000, gas=80000, telephone=120000,
                                 medical=300000, education=1200000, club=250000, functions=500000, other=2400000)),
}


def build(spec):
    f = {"tax_year": 2026, "gates": GATES, "answers": spec["answers"], "confirmed": True}
    for k in ["employers", "family", "vehicles", "properties", "other_income", "contributions", "loans", "gifts",
              "bills", "wealth"]:
        if k in spec:
            f[k] = copy.deepcopy(spec[k])
    return f


expected = {}
for name, spec in CASES.items():
    f = build(spec)
    cash = f["wealth"]["assets"][0]
    cash["closing"] = 0
    r = run(TaxForm.model_validate(f))
    assert r["status"] == "calculated", (name, r["status"], r["missing"], r["errors"], r["wealth_missing"])
    cash["closing"] = -r["wealth"]["gap"]           # the balance that makes the statement balance
    assert cash["closing"] >= 0, (name, cash["closing"])
    r = run(TaxForm.model_validate(f))
    assert r["wealth"]["status"] == "balanced"
    spec["wealth"]["assets"][0]["closing"] = cash["closing"]
    expected[name] = {"form": f, "balance": r["tax"]["balance"], "outcome": r["tax"]["outcome"],
                      "total_tax": r["tax"]["total_tax"], "taxable_income": r["tax"]["taxable_income"],
                      "tax_paid": r["tax"]["tax_paid"], "wealth_closing": r["wealth"]["declared_closing"],
                      "warnings": [w["message"] for w in r["warnings"]], "notes": r["tax"]["notes"]}
    print(f"{name}: taxable {r['tax']['taxable_income']:,} tax {r['tax']['total_tax']:,} paid {r['tax']['tax_paid']:,}"
          f" -> {r['tax']['outcome']} {abs(r['tax']['balance']):,}; bank closing {cash['closing']:,}")
    for line in r["tax"]["steps"]:
        print("    ", line)

(HERE / "expected.json").write_text(json.dumps(expected, indent=1, default=str))
