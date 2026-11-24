"""
Training data for M1, the document field extractor.

    python build_data.py            # data/{train,val,test_synthetic}.jsonl
    python build_data.py --ocr 150  # also data/test_ocr.jsonl: test documents printed to an image and read back
                                    # with Tesseract, the way a phone photo of a certificate reaches the model

The app gets the text of an upload first (the PDF's own text layer, or OCR for photos and scans). M1 reads that
text and marks where each field is. Fields per document:

    salary certificate     EMPLOYER  NTN  PERIOD  GROSS  BASIC  MEDICAL  TAX
    bank tax certificate   BANK  PROFIT  TAX_PROFIT  ZAKAT
    bank statement         BANK  ACCOUNT  PERIOD  OPENING  CLOSING

Every document is generated from a layout (key: value lists, tables, monthly + annual columns, the FBR
Rule 42 certificate written as a paragraph, labels and values on separate lines, payroll abbreviations,
several accounts with a total row, statements whose closing balance is only the last running balance ...). Each
layout also prints numbers that must NOT be picked: taxable income, net pay, tax payable, monthly figures,
per-account rows, exempt amounts, transaction amounts.

Layouts are split between train, val and test, so the test measures layouts the model has never seen.

Each line of the output: {"id", "doc_type", "layout", "text", "spans": [{"start", "end", "label"}]}.
The spans are character offsets into text.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEED = 11
PER_LAYOUT = 220

FIELDS = {
    "salary_certificate": ["EMPLOYER", "NTN", "PERIOD", "GROSS", "BASIC", "MEDICAL", "TAX"],
    "bank_tax_certificate": ["BANK", "PROFIT", "TAX_PROFIT", "ZAKAT"],
    "bank_statement": ["BANK", "ACCOUNT", "PERIOD", "OPENING", "CLOSING"],
}
LABELS = sorted({f for fs in FIELDS.values() for f in fs})

EMPLOYERS = ["Systems Limited", "NetSol Technologies Ltd", "Engro Fertilizers Limited", "Pakistan Telecommunication Company Ltd",
             "Nestle Pakistan Ltd", "Unilever Pakistan Limited", "Arbisoft (Pvt) Ltd", "10Pearls Pakistan (Pvt) Ltd",
             "Fauji Fertilizer Company Limited", "COMSATS University Islamabad", "Interloop Limited", "Dawlance (Pvt) Ltd",
             "TPL Trakker Limited", "Mobilink Microfinance Bank", "Techlogix Pakistan (Pvt) Ltd", "Al Ghazi Tractors Ltd",
             "Lucky Cement Limited", "Packages Limited", "Shifa International Hospitals Ltd", "K-Electric Limited",
             "Pakistan State Oil Company Ltd", "Habib Metropolitan Bank Ltd", "Atlas Honda Limited", "Contour Software (Pvt) Ltd",
             "Ufone (Pak Telecom Mobile Ltd)", "National Highway Authority", "Allied Engineering Services", "Bahria University"]
BANKS = ["Habib Bank Limited", "HBL", "MCB Bank Limited", "United Bank Limited", "UBL", "Allied Bank Limited", "Meezan Bank Limited",
         "Bank Alfalah Limited", "Faysal Bank Limited", "BankIslami Pakistan Limited", "JS Bank Limited", "Standard Chartered Bank (Pakistan) Ltd",
         "National Bank of Pakistan", "The Bank of Punjab", "Askari Bank Limited", "Habib Metropolitan Bank", "Dubai Islamic Bank Pakistan Ltd",
         "Soneri Bank Limited", "Bank Al Habib Limited", "Silkbank Limited"]
NAMES = ["Muhammad Ali Khan", "Ahmed Raza", "Ayesha Siddiqui", "Fatima Noor", "Usman Tariq", "Hamza Iqbal", "Sana Malik", "Bilal Ahmed",
         "Zainab Hussain", "Omar Farooq", "Hira Shah", "Ali Hassan", "Maria Butt", "Saad Qureshi", "Nimra Akhtar", "Kashif Mehmood"]
DESIGNATIONS = ["Software Engineer", "Senior Manager", "Assistant Professor", "Accountant", "Lecturer", "Team Lead", "Executive Officer",
                "Deputy Director", "Data Analyst", "HR Officer", "Associate", "Principal Engineer"]
CITIES = ["Islamabad", "Lahore", "Karachi", "Rawalpindi", "Peshawar", "Faisalabad", "Multan"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


# ------------------------------------------------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------------------------------------------------
class Doc:
    """Builds a document's text and remembers where each labelled value is."""

    def __init__(self):
        self.text = ""
        self.spans: list[dict] = []

    def add(self, s: str, label: str | None = None) -> "Doc":
        if label:
            self.spans.append({"start": len(self.text), "end": len(self.text) + len(s), "label": label})
        self.text += s
        return self

    def nl(self, n: int = 1) -> "Doc":
        self.text += "\n" * n
        return self


STYLE = [0.0]  # number style of the document being generated (set per document in main)


def amt(r: random.Random, n: int) -> str:
    """A number the way this document prints numbers (the span covers only the number)."""
    style = STYLE[0] if r.random() < 0.9 else r.random()
    if style < 0.55:
        s = f"{n:,}"
    elif style < 0.75:
        s = f"{n:,}.00"
    elif style < 0.9:
        s = str(n)
    else:
        s = f"{n:,.2f}"
    return s


def money(d: Doc, r: random.Random, n: int, label: str | None, prefix_ok: bool = True) -> Doc:
    pre = r.choice(["", "", "Rs. ", "Rs ", "PKR ", "Rs." if prefix_ok else ""]) if prefix_ok else ""
    post = r.choice(["", "", "", "/-"])
    return d.add(pre).add(amt(r, n), label).add(post)


def sep(r):
    return r.choice([": ", " : ", "  ", " - ", ":\t", "\t", "   "])


def pad(s: str, w: int) -> str:
    return s + " " * max(2, w - len(s))


def ntn(r):
    n = str(r.randint(1000000, 9999999))
    return r.choice([n, f"{n[:6]}-{n[6]}", f"{n}-{r.randint(0, 9)}"])


def period(r, short=False):
    a = r.random()
    if a < 0.3:
        return f"01-07-2025 to 30-06-2026"
    if a < 0.45:
        return f"01/07/2025 - 30/06/2026"
    if a < 0.6:
        return "July 01, 2025 to June 30, 2026"
    if a < 0.75:
        return "1st July 2025 to 30th June 2026"
    if a < 0.88:
        return "Jul-2025 to Jun-2026"
    return "01.07.2025 - 30.06.2026"


def cnic(r):
    return f"{r.randint(10000, 99999)}-{r.randint(1000000, 9999999)}-{r.randint(1, 9)}"


def iban(r, bank):
    code = re.sub(r"[^A-Z]", "", bank.upper())[:4].ljust(4, "X")
    digits = "".join(str(r.randint(0, 9)) for _ in range(16))
    return r.choice([f"PK{r.randint(10, 99)}{code}{digits}", f"PK{r.randint(10, 99)} {code} {' '.join(digits[i:i+4] for i in range(0, 16, 4))}"])


def account_no(r):
    return r.choice(["".join(str(r.randint(0, 9)) for _ in range(14)),
                     f"{r.randint(1000, 9999)}-{r.randint(1000000, 9999999)}-{r.randint(10, 99)}",
                     f"0{r.randint(100, 999)}{r.randint(1000000, 9999999)}{r.randint(100, 999)}"])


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


# ------------------------------------------------------------------------------------------------------------
# Salary certificate layouts
# ------------------------------------------------------------------------------------------------------------
def sal_header(d: Doc, r, emp, title=True):
    d.add(emp if r.random() < 0.8 else emp.upper(), "EMPLOYER").nl()
    if r.random() < 0.6:
        d.add(f"{r.choice(['Head Office', 'Plot', 'House'])} {r.randint(1, 200)}, {r.choice(CITIES)}").nl()
    if r.random() < 0.7:
        d.add(r.choice(["NTN", "NTN No.", "N.T.N", "National Tax Number", "Employer NTN"]) + sep(r)).add(ntn(r), "NTN").nl()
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
    d.add(emp, "EMPLOYER") if r.random() < 0.5 else d.add("us")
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
    d.add(emp.upper(), "EMPLOYER").add(" - PAYROLL DEPT").nl()
    d.add("EMP NTN ").add(ntn(r), "NTN").add(f"   EMP# {r.randint(1000, 9999)}").nl()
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
    d.add("Name of withholding agent: ").add(emp, "EMPLOYER").nl()
    d.add("NTN of withholding agent: ").add(ntn(r), "NTN").nl()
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


# ------------------------------------------------------------------------------------------------------------
# Bank tax (withholding) certificate layouts
# ------------------------------------------------------------------------------------------------------------
def bank_numbers(r):
    profit = r.randrange(5_000, 3_000_000, 1)
    rate = r.choice([0.15, 0.20, 0.30, 0.35])
    tax = round(profit * rate)
    zakat = r.choice([0, 0, round(r.randrange(50_000, 5_000_000) * 0.025)])
    return dict(profit=profit, tax=tax, zakat=zakat, rate=rate)


def btc_header(d, r, bank):
    d.add(bank if r.random() < 0.8 else bank.upper(), "BANK").nl()
    d.add(r.choice([f"{r.choice(CITIES)} Main Branch", f"Branch Code {r.randint(100, 9999)}", "Head Office"])).nl(2)
    d.add(r.choice(["WITHHOLDING TAX CERTIFICATE", "Tax Deduction Certificate", "CERTIFICATE OF DEDUCTION OF INCOME TAX ON PROFIT",
                    "Annual Tax Certificate", "Profit & Tax Certificate (Tax Year 2026)"])).nl(2)
    d.add(f"Account Title: {r.choice(NAMES)}").nl()
    d.add(f"Account No: {account_no(r)}").nl()
    d.add(f"CNIC: {cnic(r)}").nl()
    d.add(f"Period: {period(r)}").nl(2)


def btc_keyvalue(r):
    d, n, bank = Doc(), bank_numbers(r), r.choice(BANKS)
    btc_header(d, r, bank)
    d.add(r.choice(["Profit Paid", "Total Profit", "Gross Profit Credited", "Amount of Profit"]) + sep(r)); money(d, r, n["profit"], "PROFIT"); d.nl()
    if r.random() < 0.5:
        d.add(f"Tax Rate{sep(r)}{int(n['rate'] * 100)}%").nl()
    d.add(r.choice(["Withholding Tax Deducted", "Tax Deducted u/s 151", "Income Tax Deducted", "WHT Amount"]) + sep(r)); money(d, r, n["tax"], "TAX_PROFIT"); d.nl()
    d.add(r.choice(["Zakat Deducted", "Zakat", "Zakat Amount"]) + sep(r)); money(d, r, n["zakat"], "ZAKAT"); d.nl()
    if r.random() < 0.5:
        d.add(f"Net Profit Paid{sep(r)}{amt(r, n['profit'] - n['tax'])}").nl()
    return d


def btc_multi_account(r):
    """Several accounts and a total row: only the totals are the answer."""
    d, bank = Doc(), r.choice(BANKS)
    btc_header(d, r, bank)
    k = r.randint(2, 4)
    accts = [bank_numbers(r) for _ in range(k)]
    tp, tt, tz = sum(a["profit"] for a in accts), sum(a["tax"] for a in accts), sum(a["zakat"] for a in accts)
    d.add(pad("Account", 20) + pad("Profit", 16) + pad("Tax", 14) + "Zakat").nl()
    for a in accts:
        d.add(pad(account_no(r)[:14], 20) + pad(amt(r, a["profit"]), 16) + pad(amt(r, a["tax"]), 14) + amt(r, a["zakat"])).nl()
    d.add(pad("Total", 20)).add(amt(r, tp), "PROFIT").add(" " * max(2, 16 - len(amt(r, tp))))
    d.add(amt(r, tt), "TAX_PROFIT").add("    ").add(amt(r, tz), "ZAKAT").nl()
    return d


def btc_prose(r):
    d, n, bank = Doc(), bank_numbers(r), r.choice(BANKS)
    d.add(bank, "BANK").nl(2).add("TO WHOM IT MAY CONCERN").nl(2)
    d.add(f"This is to certify that a sum of Rs. ")
    d.add(amt(r, n["tax"]), "TAX_PROFIT")
    d.add(f" has been deducted as withholding tax under section 151 of the Income Tax Ordinance, 2001 on profit of Rs. ")
    d.add(amt(r, n["profit"]), "PROFIT")
    d.add(f" paid to {r.choice(NAMES)} (CNIC {cnic(r)}) on account number {account_no(r)} during the period {period(r)}.")
    if n["zakat"] or r.random() < 0.5:
        d.add(" Zakat of Rs. ").add(amt(r, n["zakat"]), "ZAKAT").add(" was also deducted under the Zakat and Ushr Ordinance, 1980.")
    d.nl(2).add("Branch Manager").nl()
    return d


def btc_monthly(r):
    """Month-by-month profit and tax, with a total row."""
    d, bank = Doc(), r.choice(BANKS)
    btc_header(d, r, bank)
    d.add(pad("Month", 14) + pad("Profit", 14) + "WHT").nl()
    tp = tt = 0
    for m in ["Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25", "Jan-26", "Feb-26", "Mar-26", "Apr-26", "May-26", "Jun-26"]:
        p = r.randrange(500, 200_000)
        t = round(p * 0.2)
        tp, tt = tp + p, tt + t
        d.add(pad(m, 14) + pad(amt(r, p), 14) + amt(r, t)).nl()
    d.add(pad("TOTAL", 14)).add(amt(r, tp), "PROFIT").add("   ").add(amt(r, tt), "TAX_PROFIT").nl()
    z = r.choice([0, round(r.randrange(50_000, 2_000_000) * 0.025)])
    d.add("Zakat deducted during the year: ").add(amt(r, z), "ZAKAT").nl()
    return d


def btc_split(r):
    d, n, bank = Doc(), bank_numbers(r), r.choice(BANKS)
    btc_header(d, r, bank)
    for k, v, lab in [("Profit Amount", n["profit"], "PROFIT"), ("Withholding Tax", n["tax"], "TAX_PROFIT"),
                      ("Zakat", n["zakat"], "ZAKAT"), ("Net Credited", n["profit"] - n["tax"], None)]:
        d.add(k).nl(); money(d, r, v, lab); d.nl()
    return d


# ------------------------------------------------------------------------------------------------------------
# Bank statement layouts
# ------------------------------------------------------------------------------------------------------------
CREDITS = ["SALARY CREDIT", "PROFIT CREDITED", "RAAST P2P IN", "CASH DEPOSIT", "IBFT INWARD", "FUNDS TRANSFER IN"]
DEBITS = ["ATM WDL", "POS PURCHASE", "1BILL IESCO", "WHT ON PROFIT", "JAZZ POSTPAID", "SMS CHARGES", "IBFT OUTWARD", "RAAST P2P OUT"]


def stmt_rows(d, r, opening, k):
    bal = opening
    days = sorted(r.sample(range(365), k))
    for day in days:
        amtv = r.randrange(500, 400_000)
        credit = r.random() < 0.4 or amtv > bal
        bal = bal + amtv if credit else bal - amtv
        m0 = day // 31
        mm, yy = (7 + m0, 2025) if m0 < 6 else (m0 - 5, 2026)
        dt = f"{day % 28 + 1:02d}-{mm:02d}-{yy}"
        d.add(f"{dt}  {pad(r.choice(CREDITS if credit else DEBITS), 18)}{pad('' if credit else amt(r, amtv), 12)}{pad(amt(r, amtv) if credit else '', 12)}")
        yield bal


def stmt_header(d, r, bank, labels=True):
    d.add(bank if r.random() < 0.7 else bank.upper(), "BANK").nl()
    d.add("ACCOUNT STATEMENT" if r.random() < 0.5 else "Statement of Account").nl(2)
    d.add(f"Account Title: {r.choice(NAMES)}").nl()
    if r.random() < 0.6:
        d.add(r.choice(["IBAN: ", "IBAN No. "])).add(iban(r, bank), "ACCOUNT").nl()
    else:
        d.add(r.choice(["Account No: ", "A/C No. ", "Account Number : "])).add(account_no(r), "ACCOUNT").nl()
    d.add(r.choice(["Statement Period: ", "Period: ", "From - To: "])).add(period(r), "PERIOD").nl(2)


def stmt_explicit(r):
    d, bank = Doc(), r.choice(BANKS)
    stmt_header(d, r, bank)
    opening = r.randrange(1_000, 5_000_000)
    d.add(r.choice(["Opening Balance", "Balance B/F", "Previous Balance"]) + sep(r)); money(d, r, opening, "OPENING"); d.nl(2)
    d.add(pad("Date", 12) + pad("Description", 18) + pad("Debit", 12) + pad("Credit", 12) + "Balance").nl()
    bal = opening
    for bal in stmt_rows(d, r, opening, r.randint(4, 14)):
        d.add(amt(r, bal)).nl()
    d.nl().add(r.choice(["Closing Balance", "Balance C/F", "Closing Balance as on 30-06-2026", "Ending Balance"]) + sep(r))
    money(d, r, bal, "CLOSING"); d.nl()
    return d


def stmt_summary_box(r):
    """A summary box at the top (opening, total debits, total credits, closing)."""
    d, bank = Doc(), r.choice(BANKS)
    stmt_header(d, r, bank)
    opening = r.randrange(1_000, 5_000_000)
    dr, cr = r.randrange(100_000, 3_000_000), r.randrange(100_000, 3_000_000)
    closing = max(0, opening + cr - dr)
    d.add("ACCOUNT SUMMARY").nl()
    d.add(pad("Opening Balance", 22)).add(amt(r, opening), "OPENING").nl()
    d.add(pad("Total Debits", 22) + amt(r, dr)).nl()
    d.add(pad("Total Credits", 22) + amt(r, cr)).nl()
    d.add(pad("Closing Balance", 22)).add(amt(r, closing), "CLOSING").nl(2)
    for bal in stmt_rows(d, r, opening, r.randint(3, 8)):
        d.add(amt(r, r.randrange(1_000, 5_000_000))).nl()
    return d


def stmt_running_only(r):
    """No closing balance line: the closing balance is the running balance on the last row."""
    d, bank = Doc(), r.choice(BANKS)
    stmt_header(d, r, bank)
    opening = r.randrange(1_000, 5_000_000)
    d.add(pad("Date", 12) + pad("Description", 18) + pad("Debit", 12) + pad("Credit", 12) + "Balance").nl()
    d.add(pad("01-07-2025", 12) + pad("OPENING BALANCE", 42)).add(amt(r, opening), "OPENING").nl()
    rows = list(range(r.randint(4, 14)))
    for i, bal in enumerate(stmt_rows(d, r, opening, len(rows))):
        d.add(amt(r, bal), "CLOSING" if i == len(rows) - 1 else None).nl()
    d.nl().add(f"Page 1 of 1   Generated on {r.randint(1, 28)}-07-2026").nl()
    return d


def stmt_bf_cf(r):
    d, bank = Doc(), r.choice(BANKS)
    stmt_header(d, r, bank)
    opening = r.randrange(1_000, 5_000_000)
    d.add(pad("", 12) + pad("BALANCE B/F", 42)).add(amt(r, opening), "OPENING").nl()
    bal = opening
    for bal in stmt_rows(d, r, opening, r.randint(4, 12)):
        d.add(amt(r, bal)).nl()
    d.add(pad("", 12) + pad("BALANCE C/F", 42)).add(amt(r, bal), "CLOSING").nl()
    return d


LAYOUTS = {
    "salary_certificate": [lay_keyvalue, lay_table, lay_monthly_annual, lay_prose, lay_split_lines, lay_payroll_abbrev,
                           lay_rule42, lay_breakdown_less],
    "bank_tax_certificate": [btc_keyvalue, btc_multi_account, btc_prose, btc_monthly, btc_split],
    "bank_statement": [stmt_explicit, stmt_summary_box, stmt_running_only, stmt_bf_cf],
}
# Layouts the model never trains on (held out for val and test). Chosen so each kind of document has an unseen
# layout, and the hard ones (prose, monthly columns, running balance) are tested, not memorised.
VAL = {"lay_split_lines", "btc_split", "stmt_bf_cf"}
TEST = {"lay_prose", "lay_monthly_annual", "btc_multi_account", "stmt_running_only"}


def check(doc: Doc):
    for s in doc.spans:
        v = doc.text[s["start"]:s["end"]]
        assert v and v == v.strip(), (s, v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr", type=int, default=0, help="also print and OCR this many test documents")
    args = ap.parse_args()
    r = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    out = collections.defaultdict(list)
    for doc_type, fns in LAYOUTS.items():
        for fn in fns:
            split = "val" if fn.__name__ in VAL else "test_synthetic" if fn.__name__ in TEST else "train"
            n = PER_LAYOUT * (3 if split == "train" else 1)
            for i in range(n):
                STYLE[0] = r.random()
                d = fn(r)
                check(d)
                out[split].append({"id": f"{fn.__name__}-{i}", "doc_type": doc_type, "layout": fn.__name__,
                                   "text": d.text, "spans": d.spans})
    for split, rows in out.items():
        r.shuffle(rows)
        with open(DATA / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        c = collections.Counter(s["label"] for row in rows for s in row["spans"])
        print(f"{split:15s} {len(rows):5d} documents, layouts {sorted({x['layout'] for x in rows})}")
        print("                " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    if args.ocr:
        from ocr_test import build_ocr_test
        build_ocr_test(out["test_synthetic"][: args.ocr], DATA / "test_ocr.jsonl")


if __name__ == "__main__":
    main()
