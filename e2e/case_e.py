# pyright: reportOperatorIssue=false, reportArgumentType=false, reportCallIssue=false
"""A real-life case where tax is payable: Bilal, a software engineer in Lahore.

- Changed jobs in January: employer 1 (Jul-Dec) and employer 2 (Jan-Jun). Employer 2 deducted tax
  as if its salary were his only income, so too little tax was deducted overall.
- Rents out a flat he inherited years ago (the tenant, a company, deducts tax).
- Savings account earns profit (bank deducts final tax); the bank deducted Zakat in Ramadan.
- Bought a car in March 2026 (advance tax 231B at registration).
- His father sent him Rs 500,000 by bank; he gave his sister Rs 100,000 for her wedding.
- Donated to Shaukat Khanum by bank. Mobile bills carry advance tax.

Two full-year bank statements with every transaction (salary account and savings account, with
monthly transfers between them), two salary certificates, and the bank's tax certificate.

    python case_e.py      -> docs/E_*.pdf and case_e.json (the transactions, the form, the expected result)
"""
import json
import sys
from datetime import date
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "tax-Calculations"))
from form import TaxForm, run  # noqa: E402

DOCS = HERE / "docs"
DOCS.mkdir(exist_ok=True)

E1 = dict(label="Lahore Soft (Pvt) Ltd", months=range(7, 13), year=2025, gross=300000, basic=180000, medical=18000,
          tax=33400)
E2 = dict(label="Systems Digital Ltd", months=range(1, 7), year=2026, gross=400000, basic=240000, medical=24000,
          tax=21480)
MONTHS = [(2025, m) for m in range(7, 13)] + [(2026, m) for m in range(1, 7)]

# category of each kind of row, as John Days should sort it (for checking the sorting)
salary_acct, savings_acct = [], []      # (date, description, amount, direction, expected category)


def row(acct, y, m, d, desc, amount, direction, cat):
    acct.append((date(y, m, d), desc, amount, direction, cat))


LESCO = [9800, 9100, 8200, 6100, 5200, 5600, 6000, 5900, 7400, 11800, 21500, 30500]
SNGPL = [1800, 1700, 1900, 2600, 5200, 8800, 9400, 8100, 4700, 2300, 1900, 1800]
for i, (y, m) in enumerate(MONTHS):
    e = E1 if y == 2025 else E2
    row(salary_acct, y, m, 1, f"Salary {e['label']}", e["gross"] - e["tax"], "in", "salary")
    row(salary_acct, y, m, 2, "IBFT to own UBL a/c", 100000, "out", "own_transfer")
    row(savings_acct, y, m, 2, "IBFT from own Meezan a/c", 100000, "in", "own_transfer")
    row(salary_acct, y, m, 3, "ATM cash withdrawal", 40000, "out", "cash_withdrawal")
    row(salary_acct, y, m, 5, "LESCO electricity bill", LESCO[i], "out", "exp_electricity")
    row(salary_acct, y, m, 6, "SNGPL gas bill", SNGPL[i], "out", "exp_gas")
    row(salary_acct, y, m, 7, "Stormfiber internet", 5000, "out", "exp_telephone")
    row(salary_acct, y, m, 8, "Jazz mobile top up", 2400, "out", "exp_telephone")      # includes s.236 tax
    row(salary_acct, y, m, 10, "POS Imtiaz Supermarket", 42000 + 1500 * (i % 4), "out", "exp_other")
    row(salary_acct, y, m, 14, "Foodpanda", 7500, "out", "exp_other")
    row(salary_acct, y, m, 18, "WASA water bill", 1200, "out", "exp_water")
    if (y, m) >= (2026, 3):
        row(salary_acct, y, m, 20, "PSO fuel", 18000, "out", "exp_vehicle")
    else:
        row(salary_acct, y, m, 20, "Careem rides", 6500, "out", "exp_travel")
    row(savings_acct, y, m, 5, "Rent from Indus Traders", 47500, "in", "rent_received")    # 50,000 - 2,500 tax

row(salary_acct, 2025, 8, 22, "PIA ticket Karachi", 45000, "out", "exp_travel")
row(salary_acct, 2025, 9, 15, "State Life insurance premium", 30000, "out", "exp_annuity_insurance_other")
row(salary_acct, 2025, 11, 12, "Chughtai Lab tests", 6500, "out", "exp_medical")
row(salary_acct, 2025, 12, 20, "IBFT to Sana Bilal", 100000, "out", "gift_given")          # sister's wedding
row(salary_acct, 2025, 12, 22, "Shadab Marquee booking", 60000, "out", "exp_functions")
row(salary_acct, 2026, 3, 5, "Shaukat Khanum donation", 25000, "out", "donation")
row(salary_acct, 2026, 4, 9, "Daraz online purchase", 15500, "out", "exp_other")
row(savings_acct, 2025, 12, 31, "Profit credited", 24000, "in", "bank_profit")          # 30,000 - 6,000 tax
row(savings_acct, 2026, 6, 30, "Profit credited", 24000, "in", "bank_profit")
row(savings_acct, 2026, 2, 18, "Zakat deduction", 30000, "out", "zakat")
row(savings_acct, 2026, 2, 25, "IBFT from Muhammad Aslam", 500000, "in", "gift_received")  # father
row(savings_acct, 2026, 3, 12, "Payment to Suzuki Lahore Motors", 4200000, "out", "asset_purchase")
row(savings_acct, 2026, 3, 14, "Excise vehicle registration WHT 231B", 42000, "out", "tax_paid")
row(savings_acct, 2026, 3, 14, "Excise registration fee", 18000, "out", "exp_rates_taxes")

OPEN = {"salary": 350000, "savings": 3000000}


def statement(name, bank, iban, opening, rows):
    rows = sorted(rows, key=lambda r: r[0])
    bal = opening
    lines = [bank, "STATEMENT OF ACCOUNT", f"IBAN: {iban}", "Account Title: BILAL ASLAM",
             "Period: 01-07-2025 to 30-06-2026", "",
             "Date        Description                              Debit          Credit          Balance",
             f"01-07-2025  Opening Balance                                                          {bal:,.2f}"]
    out = []
    for d, desc, amt, direction, cat in rows:
        bal += amt if direction == "in" else -amt
        assert bal >= 0, (name, d, bal)
        debit = f"{amt:,.2f}" if direction == "out" else ""
        credit = f"{amt:,.2f}" if direction == "in" else ""
        lines.append(f"{d:%d-%m-%Y}  {desc:<38} {debit:>14} {credit:>14} {bal:>16,.2f}")
        out.append({"date": d.isoformat(), "description": desc, "amount": amt, "direction": direction, "category": cat})
    lines.append(f"            Closing Balance                                                          {bal:,.2f}")
    c = canvas.Canvas(str(DOCS / name), pagesize=A4)
    c.setFont("Courier", 7.2)
    y = 810
    for line in lines:
        if y < 40:
            c.showPage(); c.setFont("Courier", 7.2); y = 810
        c.drawString(28, y, line)
        y -= 11
    c.save()
    return bal, out


def salary_cert(name, e):
    n = len(list(e["months"]))
    first, last = (f"01-{min(e['months']):02d}-{e['year']}", f"{30 if max(e['months']) in (6, 9, 11) else 31}-{max(e['months']):02d}-{e['year']}")
    lines = [e["label"], "SALARY CERTIFICATE", "Employer NTN: 4455667-1", "Employee Name: Bilal Aslam",
             f"Period: {first} to {last}", "",
             ("Basic Salary", f"{e['basic'] * n:,}"), ("House Rent Allowance", f"{e['basic'] * n * 45 // 100:,}"),
             ("Medical Allowance", f"{e['medical'] * n:,}"), ("Gross Salary", f"{e['gross'] * n:,}"),
             ("Income Tax Deducted", f"{e['tax'] * n:,}")]
    c = canvas.Canvas(str(DOCS / name), pagesize=A4)
    c.setFont("Helvetica", 10)
    y = 800
    for line in lines:
        if isinstance(line, tuple):
            c.drawString(60, y, line[0]); c.drawRightString(530, y, line[1])
        else:
            c.drawString(60, y, line)
        y -= 18
    c.save()
    return dict(label=e["label"], gross_salary=e["gross"] * n, basic_salary=e["basic"] * n,
                medical_allowance=e["medical"] * n, medical_reimbursed=False, tax_deducted=e["tax"] * n)


sal_close, sal_rows = statement("E_meezan_salary_account.pdf", "Meezan Bank Limited", "PK36MEZN0000001123456702",
                                OPEN["salary"], salary_acct)
sav_close, sav_rows = statement("E_ubl_savings_account.pdf", "United Bank Limited", "PK60UNIL0109000123456789",
                                OPEN["savings"], savings_acct)
emp1 = salary_cert("E_salary_lahore_soft.pdf", E1)
emp2 = salary_cert("E_salary_systems_digital.pdf", E2)
c = canvas.Canvas(str(DOCS / "E_ubl_tax_certificate.pdf"), pagesize=A4)
c.setFont("Helvetica", 10)
for i, line in enumerate(["United Bank Limited", "CERTIFICATE OF DEDUCTION OF INCOME TAX AND ZAKAT",
                          "Tax Year 2026 (July 2025 - June 2026)", "Account: PK60UNIL0109000123456789", ""]):
    c.drawString(60, 800 - 18 * i, line)
for i, (k, v) in enumerate([("Total profit paid", "60,000.00"), ("Income tax deducted u/s 151", "12,000.00"),
                            ("Zakat deducted", "30,000.00")]):
    c.drawString(60, 700 - 18 * i, k); c.drawRightString(530, 700 - 18 * i, v)
c.save()

# ── what each category adds up to (what John Days should find) ──
cats: dict = {}
for r in sal_rows + sav_rows:
    if r["category"] != "own_transfer":
        cats[r["category"]] = cats.get(r["category"], 0) + r["amount"]
TELECOM_TAX = 4800
spend = {k[4:]: v for k, v in cats.items() if k.startswith("exp_")}
spend["other"] = spend.get("other", 0) + cats["cash_withdrawal"]
spend["telephone"] -= TELECOM_TAX
expenses = {k: spend.get(k, 0) for k in ["rent", "rates_taxes", "vehicle", "travel", "electricity", "water", "gas",
                                         "telephone", "insurance_security", "medical", "education", "club", "functions",
                                         "annuity_insurance_other", "other"]} | {"family_contribution": 0}
assets = [dict(head="cash", description="Meezan Bank ••6702", opening=OPEN["salary"], closing=round(sal_close)),
          dict(head="cash", description="United Bank Limited ••6789", opening=OPEN["savings"], closing=round(sav_close)),
          dict(head="property", description="Flat, Gulberg (inherited, rented out)", opening=6500000, closing=6500000),
          dict(head="precious_possession", description="Gold", opening=800000, closing=800000),
          dict(head="household_effects", description="Furniture and appliances", opening=400000, closing=400000),
          dict(head="motor_vehicle", description="Suzuki Cultus", opening=0, closing=4200000)]

form = {
    "tax_year": 2026,
    "gates": dict(resident=True, pensioner=False, business_or_freelance=False, foreign_over_limit=False),
    "answers": dict(filed_last_year=True, filed_on_time=True, changed_jobs=True, bonus_or_arrears=False,
                    married_or_children=False, vehicles=True, property=True, other_income=True,
                    zakat_donations_pension=True, loans=False, gifts=True, other_assets=True),
    "employers": [emp1, emp2],
    "vehicles": [dict(label="Suzuki Cultus", kind="car", state="bought", cost=4200000, advance_tax_231b=42000,
                      token_tax_234=0)],
    "properties": [dict(label="Flat, Gulberg", kind="flat", state="owned", cost=6500000)],
    "other_income": dict(rent=dict(rent_received=600000, tax_deducted_by_tenant=30000),
                         bank_profit=dict(amount=60000, tax_deducted=12000)),
    "contributions": dict(zakat_deducted=30000, donations=25000, vps_contribution=0),
    "gifts": dict(gifts_received=[dict(label="From father", amount=500000, from_relative=True, through_bank=True,
                                       giver_has_ntn=True)], inheritance=0, gifts_given=100000),
    "bills": dict(telecom_tax_paid=TELECOM_TAX, electricity_tax_charged=False),
    "wealth": dict(assets=assets, liabilities=[], expenses=expenses),
    "confirmed": True,
}
r = run(TaxForm.model_validate(form))
assert r["status"] == "calculated", (r["missing"], r["errors"], r["wealth_missing"])
print(f"E: taxable {r['tax']['taxable_income']:,} tax {r['tax']['total_tax']:,} paid {r['tax']['tax_paid']:,} -> "
      f"{r['tax']['outcome']} {abs(r['tax']['balance']):,}; wealth {r['wealth']['status']} (gap {r['wealth']['gap']})")
for s in r["tax"]["steps"]:
    print("   ", s)
(HERE / "case_e.json").write_text(json.dumps({
    "form": form, "categories": cats, "expenses": expenses, "assets": assets, "telecom_tax": TELECOM_TAX,
    "closing": {"salary": round(sal_close), "savings": round(sav_close)},
    "transactions": {"salary": sal_rows, "savings": sav_rows},
    "expected": {"balance": r["tax"]["balance"], "outcome": r["tax"]["outcome"], "total_tax": r["tax"]["total_tax"],
                 "tax_paid": r["tax"]["tax_paid"], "wealth_closing": r["wealth"]["declared_closing"]},
}, indent=1, default=str))
