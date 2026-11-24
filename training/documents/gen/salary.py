"""Salary certificates: key-value lists, tables, monthly + annual columns, prose, split lines, payroll exports, FBR Rule 42, earnings with exemptions."""
from __future__ import annotations

from .common import (BANKS, CITIES, DESIGNATIONS, EMPLOYERS, NAMES, Doc, account_no, amt, cnic, iban, money, ntn,
                     pad, period, sep)

DOC_TYPE = "salary_certificate"

def salary_numbers(r):
    basic = r.randrange(600_000, 9_000_000, 1000)
    hra = round(basic * r.choice([0.45, 0.5, 0.4]))
    util = round(basic * r.choice([0.1, 0.05, 0.0]))
    medical = round(basic * 0.1) if r.random() < 0.8 else 0
    conv = r.choice([0, 60_000, 96_000, 120_000])
    bonus = r.choice([0, 0, basic // 12, basic // 6])
    gross = basic + hra + util + medical + conv + bonus
    taxable = gross - medical
    tax = max(0, round((taxable - 600_000) * r.uniform(0.05, 0.25)))
    return dict(basic=basic, hra=hra, util=util, medical=medical, conv=conv, bonus=bonus, gross=gross,
                taxable=taxable, tax=tax, net=gross - tax, pf=round(basic * 0.0833), eobi=r.choice([0, 3_960, 4_800]))


def sal_header(d: Doc, r, emp, title=True):
    d.add(emp if r.random() < 0.8 else emp.upper(), "ISSUER").nl()
    if r.random() < 0.6:
        d.add(f"{r.choice(['Head Office', 'Plot', 'House'])} {r.randint(1, 200)}, {r.choice(CITIES)}").nl()
    if r.random() < 0.7:
        d.add(r.choice(["ISSUER_NTN", "NTN No.", "N.T.N", "National Tax Number", "Employer NTN"]) + sep(r)).add(ntn(r), "ISSUER_NTN").nl()
    d.nl()
    if title:
        d.add(r.choice(["SALARY CERTIFICATE", "Salary Certificate", "TO WHOM IT MAY CONCERN", "CERTIFICATE OF SALARY AND TAX DEDUCTION",
                        "Annual Salary Certificate - Tax Year 2026"])).nl(2)


def sal_employee(d: Doc, r):
    for k, v in [("Employee Name", r.choice(NAMES)), ("Designation", r.choice(DESIGNATIONS)), ("CNIC", cnic(r)),
                 ("Employee No", str(r.randint(1000, 99999)))]:
        if r.random() < 0.8:
            d.add(k + sep(r) + v).nl()


def lay_keyvalue(r):
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp)
    sal_employee(d, r)
    d.add(r.choice(["Period", "Salary Period", "For the period", "Tax Year 2026"]) + sep(r)).add(period(r), "PERIOD").nl(2)
    rows = [("Basic Salary", n["basic"], "BASIC"), ("House Rent Allowance", n["hra"], None), ("Utilities Allowance", n["util"], None),
            ("Medical Allowance", n["medical"], "MEDICAL"), ("Conveyance Allowance", n["conv"], None), ("Bonus", n["bonus"], None)]
    for k, v, lab in rows:
        if v:
            d.add(k + sep(r)); money(d, r, v, lab); d.nl()
    d.add(r.choice(["Gross Salary", "Total Gross Salary", "Gross Emoluments", "Total Salary"]) + sep(r)); money(d, r, n["gross"], "GROSS"); d.nl()
    if r.random() < 0.5:
        d.add(r.choice(["Taxable Income", "Taxable Salary"]) + sep(r)); money(d, r, n["taxable"], None); d.nl()
    d.add(r.choice(["Income Tax Deducted", "Tax Deducted u/s 149", "Total Tax Deducted", "Income Tax Withheld"]) + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
    if r.random() < 0.6:
        d.add(r.choice(["Net Salary Paid", "Net Pay", "Net Amount"]) + sep(r)); money(d, r, n["net"], None); d.nl()
    return d


def lay_table(r):
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp)
    sal_employee(d, r)
    d.add("Period: ").add(period(r), "PERIOD").nl(2)
    d.add(pad("Description", 34) + "Amount (Rs.)").nl()
    d.add("-" * 48).nl()
    for k, v, lab in [("Basic Pay", n["basic"], "BASIC"), ("House Rent", n["hra"], None), ("Utilities", n["util"], None),
                      ("Medical Allowance", n["medical"], "MEDICAL"), ("Conveyance", n["conv"], None),
                      ("Bonus / Incentive", n["bonus"], None), ("Provident Fund (Employer)", n["pf"], None)]:
        if v:
            d.add(pad(k, 34)).add(amt(r, v), lab).nl()
    d.add("-" * 48).nl()
    d.add(pad(r.choice(["Gross Total", "Total", "Gross Salary"]), 34)).add(amt(r, n["gross"]), "GROSS").nl(2)
    d.add(pad("Deductions", 34)).nl()
    d.add(pad("Income Tax", 34)).add(amt(r, n["tax"]), "TAX").nl()
    if n["eobi"]:
        d.add(pad("EOBI", 34)).add(amt(r, n["eobi"])).nl()
    d.add(pad("Provident Fund", 34)).add(amt(r, n["pf"])).nl()
    return d


def lay_monthly_annual(r):
    """Monthly and annual columns: only the annual figures are the answer."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp)
    sal_employee(d, r)
    d.add(r.choice(["Tax Year: 2026 (", "Period ("])).add(period(r), "PERIOD").add(")").nl(2)
    d.add(pad("Particulars", 30) + pad("Monthly", 14) + "Annual").nl()
    for k, v, lab in [("Basic Salary", n["basic"], "BASIC"), ("House Rent Allowance", n["hra"], None),
                      ("Medical Allowance", n["medical"], "MEDICAL"), ("Utility Allowance", n["util"], None)]:
        if v:
            d.add(pad(k, 30) + pad(amt(r, v // 12), 14)).add(amt(r, v), lab).nl()
    d.add(pad("Gross Salary", 30) + pad(amt(r, n["gross"] // 12), 14)).add(amt(r, n["gross"]), "GROSS").nl()
    d.add(pad("Income Tax", 30) + pad(amt(r, n["tax"] // 12), 14)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("Net Salary", 30) + pad(amt(r, n["net"] // 12), 14) + amt(r, n["net"])).nl()
    return d


def lay_prose(r):
    """The certificate written as a paragraph (common for universities and government offices)."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp, title=r.random() < 0.7)
    who = r.choice(NAMES)
    d.add(f"This is to certify that {r.choice(['Mr.', 'Ms.', 'Dr.', ''])} {who}, {r.choice(DESIGNATIONS)}, CNIC No. {cnic(r)}, "
          f"is employed with ")
    d.add(emp, "ISSUER") if r.random() < 0.5 else d.add("us")
    d.add(" and has been paid a gross salary of ")
    money(d, r, n["gross"], "GROSS")
    d.add(f" ({r.choice(['inclusive of all allowances', 'including allowances', 'before deductions'])}) during the period ")
    d.add(period(r), "PERIOD")
    if r.random() < 0.6:
        d.add(", which includes basic pay of "); money(d, r, n["basic"], "BASIC")
        if n["medical"]:
            d.add(" and medical allowance of "); money(d, r, n["medical"], "MEDICAL")
    d.add(". Income tax amounting to "); money(d, r, n["tax"], "TAX")
    d.add(f" has been deducted at source under section 149 of the Income Tax Ordinance, 2001 and deposited in the government treasury.")
    if r.random() < 0.5:
        d.add(" The taxable income for the year was "); money(d, r, n["taxable"], None); d.add(".")
    d.nl(2).add(r.choice(["Manager Payroll", "Accounts Officer", "Treasurer", "Director Finance"])).nl()
    return d


def lay_split_lines(r):
    """Label on one line and its value on the next: what OCR does to a two-column print."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp)
    d.add("Salary Period").nl().add(period(r), "PERIOD").nl(2)
    for k, v, lab in [("Basic Salary", n["basic"], "BASIC"), ("Medical Allowance", n["medical"], "MEDICAL"),
                      ("Other Allowances", n["hra"] + n["util"] + n["conv"], None), ("Gross Salary", n["gross"], "GROSS"),
                      ("Taxable Salary", n["taxable"], None), ("Tax Deducted", n["tax"], "TAX"), ("Net Salary", n["net"], None)]:
        if v:
            d.add(k).nl(); money(d, r, v, lab); d.nl()
    return d


def lay_payroll_abbrev(r):
    """Payroll system export with abbreviations."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    d.add(emp.upper(), "ISSUER").add(" - PAYROLL DEPT").nl()
    d.add("EMP NTN ").add(ntn(r), "ISSUER_NTN").add(f"   EMP# {r.randint(1000, 9999)}").nl()
    d.add("PRD ").add(period(r), "PERIOD").nl()
    d.add("-" * 40).nl()
    for k, v, lab in [("BASIC", n["basic"], "BASIC"), ("H.R.A", n["hra"], None), ("UTIL", n["util"], None), ("MED.ALW", n["medical"], "MEDICAL"),
                      ("CONV", n["conv"], None), ("GROSS EMOL.", n["gross"], "GROSS"), ("TAXABLE", n["taxable"], None),
                      ("I.TAX DED.", n["tax"], "TAX"), ("PF DED.", n["pf"], None), ("NET PAYABLE", n["net"], None)]:
        if v:
            d.add(pad(k, 16)).add(str(v), lab).nl()
    return d


def lay_rule42(r):
    """FBR certificate of deduction of income tax on salary (Rule 42 style)."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    d.add("CERTIFICATE OF COLLECTION OR DEDUCTION OF INCOME TAX (INCLUDING SALARY)").nl()
    d.add("[See rule 42]").nl(2)
    d.add(f"S.No. {r.randint(1, 999)}   Date of issue {r.randint(1, 28)}-0{r.randint(7, 9)}-2026").nl()
    d.add("Certified that a sum of Rupees ")
    money(d, r, n["tax"], "TAX", prefix_ok=False)
    d.add(f" on account of income tax has been deducted from {r.choice(NAMES)}, CNIC {cnic(r)}, on "
          f"{r.choice(['the sum of Rs. ', 'payment of Rs. '])}")
    d.add(amt(r, n["gross"]), "GROSS")
    d.add(" during the period ").add(period(r), "PERIOD").add(" under section 149 of the Income Tax Ordinance, 2001.").nl(2)
    d.add("Name of withholding agent: ").add(emp, "ISSUER").nl()
    d.add("NTN of withholding agent: ").add(ntn(r), "ISSUER_NTN").nl()
    d.add(f"Signature   Designation {r.choice(['Accounts Officer', 'CFO', 'Payroll Manager'])}").nl()
    return d


def lay_breakdown_less(r):
    """Earnings, then 'Less:' exemptions and deductions (many numbers that are not the answer)."""
    d, n, emp = Doc(), salary_numbers(r), r.choice(EMPLOYERS)
    sal_header(d, r, emp)
    sal_employee(d, r)
    d.add("For the tax year 2026 (").add(period(r), "PERIOD").add(")").nl(2)
    d.add("EARNINGS").nl()
    for k, v, lab in [("Basic", n["basic"], "BASIC"), ("House Rent", n["hra"], None), ("Medical", n["medical"], "MEDICAL"),
                      ("Utilities", n["util"], None), ("Bonus", n["bonus"], None)]:
        if v:
            d.add(f"  {pad(k, 28)}"); money(d, r, v, lab); d.nl()
    d.add(f"{pad('Total Earnings', 30)}"); money(d, r, n["gross"], "GROSS"); d.nl()
    d.add(f"Less: Exempt medical allowance  ({amt(r, n['medical'])})").nl()
    d.add(f"{pad('Taxable Income', 30)}{amt(r, n['taxable'])}").nl()
    d.add(f"{pad('Tax Payable', 30)}{amt(r, n['tax'] + r.randint(0, 5000))}").nl()
    d.add(f"{pad('Tax Deducted / Paid', 30)}"); money(d, r, n["tax"], "TAX"); d.nl()
    return d



LAYOUTS = [lay_keyvalue, lay_table, lay_monthly_annual, lay_prose, lay_split_lines, lay_payroll_abbrev, lay_rule42,
           lay_breakdown_less]
TEST = {"lay_prose", "lay_monthly_annual"}
VAL = {"lay_split_lines"}
