"""
Documents built from their fields in random layouts (training only).

The hand-written layouts (salary.py, bills.py, ...) taught the first M1b model where fields sit on those pages, and
on pages it had never seen it found almost nothing. Here every document is assembled from:
  - its fields, each printed with one of several wordings ("Gross Salary", "Total Emoluments", "Gross Pay" ...),
  - numbers that must NOT be picked (taxable income, net pay, GST, previous balance ...), also with varied wording,
  - in a random order, in one of seven styles: key: value, two-column table, label above value, value before label,
    bullets, a paragraph of sentences, or a table with two amount columns (monthly / annual, previous / current) in
    random order where only one column is the answer,
so the only thing that tells a field apart is the words next to it.

The held-out test layouts are never used here.
"""
from __future__ import annotations

import random

from .common import (BANKS, CITIES, COMPANIES, EMPLOYERS, NAMES, Doc, address, amt, cnic, date, month_label, ntn, pad,
                     period, sep, strn, tax_year)

# ------------------------------------------------------------------------------------------------------------
# What each document holds: fields (label, wordings, value) and distractors (wordings, value)
# ------------------------------------------------------------------------------------------------------------
def F(label, words, value, money=True):
    return {"label": label, "words": words, "value": value, "money": money}


def X(words, value, money=True):
    return {"label": None, "words": words, "value": value, "money": money}


def salary(r):
    basic = r.randrange(600_000, 9_000_000, 1000)
    hra, medical = round(basic * 0.45), round(basic * 0.1)
    bonus = r.choice([0, basic // 12])
    gross = basic + hra + medical + bonus + r.choice([0, 60_000, 120_000])
    tax = max(1000, round((gross - medical - 600_000) * r.uniform(0.05, 0.25)))
    return "Salary certificate", {"ISSUER": r.choice(EMPLOYERS), "ntn": True}, [
        F("BASIC", ["Basic Salary", "Basic Pay", "Basic", "Basic salary (annual)", "BASIC"], basic),
        F("MEDICAL", ["Medical Allowance", "Medical", "Medical Allow.", "Medical allowance (exempt up to 10%)"], medical),
        F("GROSS", ["Gross Salary", "Gross Pay", "Total Gross Salary", "Gross Emoluments", "Total Salary", "Total Earnings",
                    "Gross Total", "Total Remuneration", "Total Income from Salary"], gross),
        F("TAX", ["Income Tax Deducted", "Tax Deducted", "Tax Withheld u/s 149", "Income Tax", "Total Tax Deducted",
                  "I.Tax Ded.", "Tax deducted at source", "Withholding Tax on Salary"], tax),
        F("PERIOD", ["Period", "Salary Period", "For the period", "Tax period"], period(r), money=False),
    ], [
        X(["Net Salary", "Net Pay", "Net Amount Paid", "Take home"], gross - tax),
        X(["Taxable Income", "Taxable Salary", "Income chargeable to tax"], gross - medical),
        X(["House Rent Allowance", "House Rent", "HRA"], hra),
        X(["Bonus", "Performance Bonus"], bonus or r.randrange(10_000, 400_000)),
        X(["Tax Payable", "Tax chargeable", "Tax liability"], tax + r.randint(0, 9000)),
        X(["Provident Fund", "PF Deduction", "EOBI"], round(basic * 0.0833)),
        X(["Exempt medical allowance", "Exempt income"], medical),
    ]


def bank_tax(r):
    profit = r.randrange(5_000, 3_000_000)
    rate = r.choice([0.15, 0.2, 0.3])
    tax, zakat = round(profit * rate), r.choice([0, round(r.randrange(50_000, 4_000_000) * 0.025)])
    return "Withholding tax certificate", {"ISSUER": r.choice(BANKS)}, [
        F("PROFIT", ["Profit Paid", "Total Profit", "Profit Amount", "Return / Profit", "Interest Paid", "Gross Profit",
                     "Profit credited"], profit),
        F("TAX", ["Withholding Tax", "Tax Deducted u/s 151", "WHT", "Income Tax Deducted", "Tax on profit"], tax),
        F("ZAKAT", ["Zakat", "Zakat Deducted", "Zakat amount"], zakat),
    ], [
        X(["Net Profit", "Net profit paid", "Profit after tax"], profit - tax),
        X(["Tax Rate", "Rate of tax"], f"{int(rate * 100)}%", money=False),
        X(["Balance as at 30-06-2026", "Principal", "Deposit amount"], r.randrange(100_000, 20_000_000)),
        X(["Account No", "A/C No."], r.choice([f"{r.randint(1000, 9999)}-{r.randint(1000000, 9999999)}-{r.randint(10, 99)}"]), money=False),
    ]


def statement(r):
    opening = r.randrange(1_000, 6_000_000)
    dr, cr = r.randrange(50_000, 4_000_000), r.randrange(50_000, 4_000_000)
    closing = max(0, opening + cr - dr)
    bank = r.choice(BANKS)
    acct = r.choice([f"PK{r.randint(10, 99)}{bank[:4].upper().replace(' ', 'X')}{r.randint(10**15, 10**16 - 1)}",
                     f"{r.randint(1000, 9999)}-{r.randint(1000000, 9999999)}-{r.randint(10, 99)}"])
    return "Account statement", {"ISSUER": bank}, [
        F("ACCOUNT", ["Account No", "IBAN", "A/C No.", "Account Number"], acct, money=False),
        F("PERIOD", ["Statement Period", "Period", "From - To", "Statement for"], period(r), money=False),
        F("OPENING", ["Opening Balance", "Balance B/F", "Previous Balance", "Balance brought forward", "Opening"], opening),
        F("CLOSING", ["Closing Balance", "Balance C/F", "Ending Balance", "Balance as on 30-06-2026", "Closing",
                      "Balance carried forward"], closing),
    ], [
        X(["Total Debits", "Withdrawals", "Total Dr"], dr),
        X(["Total Credits", "Deposits", "Total Cr"], cr),
        X(["Average Balance", "Minimum balance"], (opening + closing) // 2),
        X(["No. of transactions"], str(r.randint(5, 300)), money=False),
    ]


SECTIONS_153 = ["153(1)(a)", "153(1)(b)", "153(1)(c)"]


def wht(r):
    gross = r.randrange(50_000, 25_000_000, 100)
    rate = r.choice([0.045, 0.06, 0.075, 0.1])
    tax = round(gross * rate)
    return "Certificate of deduction of income tax", {"ISSUER": r.choice(COMPANIES + EMPLOYERS), "ntn": True}, [
        F("SECTION", ["Section", "Under section", "Tax section", "u/s"], r.choice(SECTIONS_153), money=False),
        F("AMOUNT", ["Gross Amount", "Amount Paid", "Gross Payment", "Taxable Amount", "Invoice Value", "Amount of payment"], gross),
        F("TAX", ["Tax Deducted", "Income Tax Withheld", "WHT", "Tax withheld", "Income tax deducted"], tax),
        F("PERIOD", ["Period", "Tax period", "For the period"], period(r), money=False),
    ], [
        X(["Net Amount Paid", "Cheque amount", "Net payment"], gross - tax),
        X(["Rate", "Rate of deduction"], f"{rate * 100:g}%", money=False),
        X(["Supplier NTN", "Vendor NTN"], ntn(r), money=False),
        X(["Invoice No", "Bill No."], f"INV-{r.randint(100, 9999)}", money=False),
    ]


def dividend(r):
    gross = r.randrange(2_000, 2_500_000)
    tax, zakat = round(gross * r.choice([0.15, 0.25])), r.choice([0, round(gross * 0.025)])
    payer = r.choice(["Engro Corporation Limited", "Lucky Cement Limited", "Meezan Islamic Fund", "National Savings Centre",
                      "OGDCL", "Hub Power Company Ltd", "UBL Funds", "Central Directorate of National Savings"])
    return "Dividend / profit tax certificate", {"ISSUER": payer}, [
        F("AMOUNT", ["Gross Dividend", "Dividend Amount", "Profit Paid", "Gross Amount", "Amount of profit", "Gross profit"], gross),
        F("TAX", ["Tax Deducted u/s 150", "WHT", "Income Tax", "Tax deducted u/s 151", "Withholding tax"], tax),
        F("ZAKAT", ["Zakat", "Zakat Deducted"], zakat),
        F("DATE", ["Payment Date", "Date of Payment", "Paid on"], date(r), money=False),
    ], [
        X(["Net Dividend", "Net amount paid", "Net profit"], gross - tax - zakat),
        X(["Rate per share", "Dividend per unit"], f"Rs. {r.randint(1, 30)}.00", money=False),
        X(["No. of Shares", "Units held"], f"{r.randint(100, 50_000):,}", money=False),
        X(["Face value", "Investment"], r.randrange(100_000, 10_000_000, 50_000)),
    ]


def cpr(r):
    sec = r.choice(["236K", "236C", "231B", "236K", "147", "231B(1A)"])
    value = r.randrange(1_500_000, 90_000_000, 50_000)
    tax = round(value * r.choice([0.01, 0.02, 0.03, 0.04]))
    fields = [
        F("SECTION", ["Section", "Payment Section", "Tax section"], sec, money=False),
        F("TAX", ["Amount", "Tax Paid", "Total Amount", "Amount Deposited", "Advance tax paid"], tax),
        F("DATE", ["Payment Date", "Date", "Deposit date"], date(r), money=False),
        F("REF", ["CPR No", "PSID", "CPR Number", "Receipt No."], r.choice([f"IT-{r.randint(10**10, 10**11 - 1)}", str(r.randint(10**15, 10**16 - 1))]), money=False),
    ]
    if r.random() < 0.6:
        fields.append(F("AMOUNT", ["Value of property", "Taxable value", "Assessed value", "Value of vehicle"], value))
    return "Computerized payment receipt", {"ISSUER": None}, fields, [
        X(["Stamp duty", "Transfer fee", "Registration fee"], r.randrange(5_000, 900_000)),
        X(["Tax Year"], tax_year(r), money=False),
        X(["NTN/CNIC", "Taxpayer CNIC"], cnic(r), money=False),
        X(["Branch Code"], str(r.randint(100, 9999)), money=False),
    ]


def invoice(r):
    excl = r.randrange(5_000, 30_000_000)
    st = round(excl * r.choice([0.18, 0.17]))
    return "Sales tax invoice", {"ISSUER": r.choice(COMPANIES), "ntn": True, "strn": True}, [
        F("BUYER", ["Buyer", "Customer", "Bill to", "Sold to", "Buyer's name"], r.choice(COMPANIES), money=False),
        F("BUYER_NTN", ["Buyer NTN", "Customer NTN", "NTN of buyer"], ntn(r), money=False),
        F("DATE", ["Invoice Date", "Date", "Date of supply"], date(r), money=False),
        F("VALUE_EXCL", ["Value Excl. Sales Tax", "Taxable Value", "Sub Total", "Amount Excl. Tax", "Net Value", "Value of supply"], excl),
        F("SALES_TAX", ["Sales Tax", "GST", "S.Tax @18%", "Sales Tax Amount", "GST @ 18%"], st),
        F("TOTAL", ["Total", "Grand Total", "Value Incl. Sales Tax", "Amount Payable", "Invoice Total", "Total incl. tax"], excl + st),
    ], [
        X(["Discount"], round(excl * 0.05)),
        X(["Further tax @ 4%", "Extra tax"], round(excl * 0.04)),
        X(["Invoice No", "Invoice #"], f"INV-{r.randint(100, 99999)}", money=False),
        X(["Qty", "Quantity"], str(r.randint(1, 500)), money=False),
        X(["Unit price", "Rate"], r.randrange(50, 50_000)),
    ]


DISCOS = ["IESCO", "LESCO", "K-Electric", "MEPCO", "FESCO", "GEPCO", "PESCO", "HESCO", "QESCO"]
TELCOS = ["Jazz", "Zong", "Telenor", "Ufone", "PTCL", "Nayatel", "StormFiber", "Wateen"]


def electricity(r):
    energy = r.randrange(2_000, 120_000)
    gst, tax = round(energy * 0.18), round(energy * 0.075)
    total = energy + gst + tax + r.randrange(0, 4000)
    return "Electricity bill", {"ISSUER": r.choice(DISCOS)}, [
        F("REF", ["Reference No", "Consumer No", "Account No", "Consumer ID", "Ref. No."], f"{r.randint(10, 99)} {r.randint(10000, 99999)} {r.randint(1000000, 9999999)}", money=False),
        F("PERIOD", ["Bill Month", "Billing Month", "Month"], month_label(r), money=False),
        F("AMOUNT", ["Payable Within Due Date", "Amount Payable", "Current Bill", "Total Bill", "Net Payable"], total),
        F("TAX", ["Income Tax", "Inc. Tax", "Income Tax u/s 235", "I.Tax"], tax),
    ], [
        X(["Payable After Due Date", "Late Payment Amount"], round(total * 1.1)), X(["GST", "Sales Tax"], gst),
        X(["Electricity Duty", "ED"], round(energy * 0.015)), X(["TV Fee", "PTV Fee"], 35),
        X(["Fuel Price Adjustment", "FPA"], r.randrange(0, 5000)), X(["Units", "Units consumed"], str(r.randint(50, 2000)), money=False),
        X(["Arrears", "Arrear/Age"], r.randrange(0, 20_000)),
        X(["Cost of electricity", "Energy charges"], energy),
    ]


def phone(r):
    charges = r.randrange(600, 25_000)
    st, tax = round(charges * 0.195), round(charges * 0.15)
    return "Monthly bill", {"ISSUER": r.choice(TELCOS)}, [
        F("REF", ["Mobile No", "Account No", "Customer No", "Number"], f"03{r.randint(0, 4)}{r.randint(0, 9)}-{r.randint(1000000, 9999999)}", money=False),
        F("PERIOD", ["Bill Period", "Billing Month", "Invoice Month"], month_label(r), money=False),
        F("AMOUNT", ["Total Amount Due", "Total Payable", "Bill Amount", "Amount Due"], charges + st + tax),
        F("TAX", ["Withholding Tax", "Advance Income Tax", "W.H.T u/s 236", "Income Tax"], tax),
    ], [
        X(["Current charges", "Monthly charges"], charges), X(["Sales Tax", "FED / Sales Tax", "GST"], st),
        X(["Previous Balance", "Arrears"], r.randrange(0, 8000)), X(["Late fee", "Late payment surcharge"], r.randrange(100, 900)),
    ]


def token(r):
    tok, it = r.choice([1500, 2000, 4000, 5000, 7500]), r.choice([800, 1500, 3000, 5000, 7500, 10000])
    reg = f"{r.choice(['LEA', 'LEB', 'ICT', 'RIK', 'AEB', 'KHI'])}-{r.randint(1, 9999)}"
    return "Token tax receipt", {"ISSUER": r.choice(["Excise & Taxation Department", "ICT Excise", "Excise, Taxation & Narcotics Control"])}, [
        F("REF", ["Registration No", "Vehicle No", "Reg. No."], reg, money=False),
        F("DATE", ["Payment Date", "Date", "Paid on"], date(r), money=False),
        F("TAX", ["Income Tax", "Income Tax u/s 234", "Advance Income Tax"], it),
        F("AMOUNT", ["Total", "Total Paid", "Amount Paid"], tok + it),
    ], [X(["Token Tax", "Motor vehicle tax"], tok), X(["Professional Tax"], r.choice([200, 500])), X(["Engine capacity"], f"{r.choice([800, 1300, 1800])} cc", money=False)]


def donation(r):
    a = r.randrange(1_000, 2_000_000, 500)
    return "Donation receipt", {"ISSUER": r.choice(["Edhi Foundation", "Shaukat Khanum Memorial Cancer Hospital", "Saylani Welfare Trust",
                                                    "Akhuwat Foundation", "The Citizens Foundation", "Indus Hospital"])}, [
        F("AMOUNT", ["Amount", "Donation Amount", "Received", "Amount received"], a),
        F("DATE", ["Date", "Received on"], date(r), money=False),
        F("ISSUER_NTN", ["NTN", "Our NTN"], ntn(r), money=False),
    ], [X(["Receipt No"], str(r.randint(10000, 999999)), money=False), X(["Mode"], r.choice(["Cheque", "Online"]), money=False)]


def insurance(r):
    prem = r.randrange(10_000, 1_500_000, 100)
    return "Premium certificate", {"ISSUER": r.choice(["State Life Insurance Corporation", "Jubilee Life Insurance", "EFU Life",
                                                       "Adamjee Life", "Meezan Tahaffuz Pension Fund", "HBL Pension Fund"])}, [
        F("REF", ["Policy No", "Participant ID", "Policy number"], str(r.randint(10**6, 10**9)), money=False),
        F("AMOUNT", ["Premium Paid", "Total Premium", "Contribution Paid", "Premium", "Contribution"], prem),
        F("PERIOD", ["Period", "For the period"], period(r), money=False),
        *([F("DATE", ["Paid on", "Received on", "Payment date", "Date of payment"], date(r), money=False)] if r.random() < 0.6 else []),
    ], [X(["Due date", "Policy start date", "Maturity date"], date(r), money=False), X(["Sum Assured", "Cover"], r.randrange(500_000, 20_000_000, 50_000)), X(["Cash Value", "Fund value"], prem * r.randint(2, 9)),
        X(["Next premium due"], date(r), money=False)]


def wealth(r):
    assets = r.randrange(500_000, 150_000_000, 1000)
    liab = r.randrange(0, assets // 3, 1000)
    net = assets - liab
    return "Wealth statement", {"ISSUER": None}, [
        F("TAX_YEAR", ["Tax Year", "For tax year"], r.choice(["2025", "2024-25"]), money=False),
        F("NET_ASSETS", ["Net Assets", "Net Assets Current Year", "Net worth", "Net assets as on 30 June 2025"], net),
    ], [X(["Net Assets Previous Year", "Net assets last year"], max(0, net - r.randrange(-5_000_000, 20_000_000))),
        X(["Total Assets", "Assets"], assets), X(["Total Liabilities", "Liabilities"], liab),
        X(["Inflows", "Total inflows"], r.randrange(500_000, 30_000_000)), X(["Outflows", "Expenses"], r.randrange(300_000, 9_000_000))]


SPECS = {
    "salary_certificate": salary, "bank_tax_certificate": bank_tax, "bank_statement": statement, "wht_certificate": wht,
    "dividend_certificate": dividend, "tax_payment_receipt": cpr, "invoice": invoice, "electricity_bill": electricity,
    "phone_bill": phone, "token_tax_receipt": token, "donation_receipt": donation, "insurance_certificate": insurance,
    "wealth_statement": wealth,
}


# ------------------------------------------------------------------------------------------------------------
# Printing
# ------------------------------------------------------------------------------------------------------------
def value_text(r, item):
    v = item["value"]
    if not item["money"] or not isinstance(v, int):
        return "", str(v), ""
    return r.choice(["", "", "Rs. ", "Rs ", "PKR "]), amt(r, v), r.choice(["", "", "", "/-"])


def header(d: Doc, r, title, head):
    if head.get("ISSUER"):
        d.add(head["ISSUER"] if r.random() < 0.75 else head["ISSUER"].upper(), "ISSUER").nl()
        if r.random() < 0.5:
            d.add(address(r)).nl()
    if head.get("ntn"):
        d.add(r.choice(["NTN", "NTN No.", "N.T.N", "National Tax Number"]) + sep(r)).add(ntn(r), "ISSUER_NTN")
        if head.get("strn"):
            d.add(r.choice(["   STRN", "  S.T.R.N", "   Sales Tax Reg. No."]) + sep(r)).add(strn(r), "STRN")
        d.nl()
    elif head.get("strn"):
        d.add("STRN" + sep(r)).add(strn(r), "STRN").nl()
    d.nl()
    if r.random() < 0.85:
        d.add(title if r.random() < 0.6 else title.upper()).nl()
    for _ in range(r.randint(0, 2)):
        d.add(r.choice([f"Name: {r.choice(NAMES)}", f"CNIC: {cnic(r)}", f"Date of issue: {date(r)}", f"Ref: {r.randint(100, 9999)}/{r.randint(2025, 2026)}",
                        f"{r.choice(CITIES)} office"])).nl()
    d.nl()


def line_kv(d, r, item, style):
    word = r.choice(item["words"])
    word = word if r.random() < 0.75 else word.upper()
    pre, val, post = value_text(r, item)
    lab = item["label"]
    if style == "kv":
        d.add(word + sep(r)).add(pre).add(val, lab).add(post).nl()
    elif style == "table":
        d.add(pad(word, r.choice([26, 30, 36]))).add(pre).add(val, lab).add(post).nl()
    elif style == "split":
        d.add(word).nl().add(pre).add(val, lab).add(post).nl()
    elif style == "value_first":
        d.add(pre).add(val, lab).add(post).add(r.choice(["  ", "   ", " - "]) + word).nl()
    elif style == "bullets":
        d.add(r.choice(["- ", "* ", "• ", f"{r.randint(1, 9)}. "]) + word + r.choice([": ", " ", " = "])).add(pre).add(val, lab).add(post).nl()


SENTENCES = ["{w} of {v}", "{w} amounting to {v}", "{w}: {v}", "a {w} of {v}", "{v} as {w}", "{w} was {v}"]


def prose(d, r, items):
    r.shuffle(items)
    d.add(r.choice(["This is to certify that ", "We confirm that ", "Details for the year: ", ""]))
    for i, it in enumerate(items):
        word = r.choice(it["words"]).lower()
        pre, val, post = value_text(r, it)
        tpl = r.choice(SENTENCES)
        a, b = tpl.split("{v}")
        d.add(a.replace("{w}", word)).add(pre).add(val, it["label"]).add(post).add(b.replace("{w}", word))
        d.add(r.choice([", ", "; ", ". ", " and "]) if i < len(items) - 1 else ".")
    d.nl()


def two_columns(d, r, items):
    """Amounts in two columns, only one of which is the answer; the column order is random."""
    good, bad = r.choice([("Annual", "Monthly"), ("Current Year", "Previous Year"), ("This year", "Last year"),
                          ("Total", "Per month"), ("2025-26", "2024-25")])
    first_good = r.random() < 0.5
    d.add(pad("Particulars", 30) + pad(good if first_good else bad, 16) + (bad if first_good else good)).nl()
    for it in items:
        word = r.choice(it["words"])
        if it["money"] and isinstance(it["value"], int):
            other = it["value"] // 12 if "onth" in bad else max(0, it["value"] + r.randrange(-it["value"] // 3 - 1, it["value"] // 3 + 1))
            d.add(pad(word, 30))
            if first_good:
                v = amt(r, it["value"])
                d.add(v, it["label"]).add(" " * max(2, 16 - len(v))).add(amt(r, other)).nl()
            else:
                o = amt(r, other)
                d.add(o + " " * max(2, 16 - len(o))).add(amt(r, it["value"]), it["label"]).nl()
        else:
            pre, val, post = value_text(r, it)
            d.add(pad(word, 30)).add(val, it["label"]).nl()


def header_row(d, r, items):
    """Field names on one line, their values on the line below (like a receipt or a token tax booklet)."""
    for chunk in (items[i:i + r.choice([3, 4, 5])] for i in range(0, len(items), 5)):
        widths = []
        for it in chunk:
            word = r.choice(it["words"])
            pre, val, post = value_text(r, it)
            widths.append(max(len(word), len(pre + val + post)) + r.choice([2, 3, 4]))
            it["_shown"] = (word, pre, val, post)
        d.add("".join(pad(it["_shown"][0], w) for it, w in zip(chunk, widths)).rstrip()).nl()
        for it, w in zip(chunk, widths):
            word, pre, val, post = it["_shown"]
            d.add(pre).add(val, it["label"]).add(post + " " * max(2, w - len(pre + val + post)))
        d.nl()


def rows_total(d, r, items):
    """A row per month / account / invoice and a Total row: only the totals are the fields."""
    money = [i for i in items if i["money"] and isinstance(i["value"], int)]
    if not money:
        return False
    for it in [i for i in items if i not in money]:
        line_kv(d, r, it, "kv")
    names = [r.choice(it["words"]) for it in money]
    first = r.choice(["Month", "Account", "Invoice", "Date", "Description"])
    widths = [max(len(n), 12) + 3 for n in names]
    d.add(pad(first, 16) + "".join(pad(n, w) for n, w in zip(names, widths))).nl()
    k = r.randint(2, 7)
    shares = [[r.random() + 0.1 for _ in range(k)] for _ in money]
    for row in range(k):
        label = {"Month": ["Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25", "Jan-26"][row],
                 "Account": f"{r.randint(1000, 9999)}-{r.randint(100000, 999999)}", "Invoice": f"INV-{r.randint(100, 9999)}",
                 "Date": date(r), "Description": r.choice(["Payment", "Instalment", "Credit", "Bill"])}[first]
        d.add(pad(label, 16))
        for it, sh, w in zip(money, shares, widths):
            part = int(it["value"] * sh[row] / sum(sh))
            d.add(pad(amt(r, part), w))
        d.nl()
    d.add(pad(r.choice(["Total", "TOTAL", "Grand Total", "Total for the year"]), 16))
    for it, w in zip(money, widths):
        v = amt(r, it["value"])
        d.add(v, it["label"]).add(" " * max(2, w - len(v)))
    d.nl()
    return True


def running_balance(d, r, opening_item, closing_item):
    """A transaction table that starts from the opening balance and ends on the closing balance, unlabelled."""
    d.add(pad("Date", 14) + pad("Description", 16) + pad("Debit", 12) + pad("Credit", 12) + "Balance").nl()
    bal = opening_item["value"]
    if opening_item.get("_inline"):
        d.add(pad("", 14) + pad(r.choice(["OPENING BALANCE", "BALANCE B/F", "Brought forward"]), 40)).add(amt(r, bal), "OPENING").nl()
    rows = r.randint(3, 10)
    target = closing_item["value"]
    for i in range(rows):
        if i == rows - 1:
            delta = target - bal
        else:
            delta = r.randrange(-min(bal, 400_000), 400_000) if bal > 0 else r.randrange(1, 400_000)
        credit = delta >= 0
        bal += delta
        line = f"{date(r):<14}{pad(r.choice(['IBFT', 'ATM WDL', 'POS', 'SALARY CR', '1BILL', 'RAAST P2P']), 16)}"
        line += pad("" if credit else amt(r, -delta), 12) + pad(amt(r, delta) if credit else "", 12)
        d.add(line).add(amt(r, bal), "CLOSING" if i == rows - 1 else None).nl()


def statement_rows(d, r):
    """A few transaction lines: many amounts, none of them a field."""
    for _ in range(r.randint(2, 8)):
        a = r.randrange(500, 400_000)
        d.add(f"{date(r)}  {pad(r.choice(['IBFT', 'ATM WDL', 'POS', 'SALARY CR', '1BILL IESCO', 'RAAST P2P', 'CHQ']), 14)}{pad(amt(r, a), 14)}{amt(r, r.randrange(1_000, 5_000_000))}").nl()


def compose(doc_type):
    spec = SPECS[doc_type]

    def layout(r: random.Random) -> Doc:
        title, head, fields, distract = spec(r)
        d = Doc()
        if doc_type == "invoice" and r.random() < 0.45:
            # buyer printed first, the seller named lower down ("Bill to ... / From ...")
            seller = head["ISSUER"]
            head = {"ISSUER": None}
            fields = fields + [F("ISSUER", ["From", "Seller", "Supplier", "Sold by", "Vendor"], seller, money=False),
                               F("ISSUER_NTN", ["Seller NTN", "Supplier NTN", "NTN of seller", "Vendor NTN"], ntn(r), money=False),
                               F("STRN", ["Seller STRN", "STRN", "Sales Tax Reg. No."], strn(r), money=False)]
        header(d, r, title, head)
        if doc_type == "invoice" and r.random() < 0.5:
            for _ in range(r.randint(1, 6)):
                q, p = r.randint(1, 300), r.randrange(50, 40_000)
                d.add(pad(f"{q} x {r.choice(['Steel bars', 'Cement bag', 'LED light', 'Cable roll', 'Service charge', 'Fabric'])}", 30)
                      + pad(amt(r, p), 12) + amt(r, q * p)).nl()
            d.nl()
        hard, rest = distract[:2], distract[2:]  # the two most confusable numbers are always on the page
        items = fields + hard + r.sample(rest, k=r.randint(0, len(rest)))
        r.shuffle(items)
        if doc_type == "bank_statement" and r.random() < 0.55:
            # the closing balance is only the running balance on the last row
            closing = next(i for i in items if i["label"] == "CLOSING")
            opening = next(i for i in items if i["label"] == "OPENING")
            rest = [i for i in items if i is not closing and (i is not opening or r.random() < 0.5)]
            opening["_inline"] = opening not in rest
            for it in rest:
                line_kv(d, r, it, r.choice(["kv", "table"]))
            running_balance(d, r, opening, closing)
            for _ in range(r.randint(0, 3)):
                d.nl(r.randint(0, 1)).add(r.choice([f"Page 1 of {r.randint(1, 3)}", f"Generated on {date(r)}", "*** End of statement ***",
                                                    f"Total debits {amt(r, r.randrange(10_000, 3_000_000))}   Total credits {amt(r, r.randrange(10_000, 3_000_000))}",
                                                    "This is a system generated statement", f"Branch code {r.randint(100, 9999)}"])).nl()
            return d
        style = r.choice(["kv", "table", "split", "value_first", "bullets", "prose", "two_columns", "mixed", "mixed",
                          "header_row", "rows_total"])
        if style == "header_row":
            header_row(d, r, items)
        elif style == "rows_total":
            if not rows_total(d, r, items):
                for it in items:
                    line_kv(d, r, it, "kv")
        elif style == "prose":
            text_items = [i for i in items if not i["money"] or not isinstance(i["value"], int)]
            money_items = [i for i in items if i not in text_items]
            for it in text_items:
                line_kv(d, r, it, "kv")
            prose(d, r, money_items)
        elif style == "two_columns":
            two_columns(d, r, items)
        elif style == "mixed":  # blocks in different styles, like a real page
            r.shuffle(items)
            cut = r.randint(1, max(1, len(items) - 1))
            for it in items[:cut]:
                line_kv(d, r, it, r.choice(["kv", "table"]))
            if doc_type == "bank_statement" or r.random() < 0.3:
                statement_rows(d, r)
            rest = items[cut:]
            if rest and r.random() < 0.4:
                prose(d, r, rest)
            else:
                for it in rest:
                    line_kv(d, r, it, r.choice(["kv", "table", "split", "bullets"]))
        else:
            for it in items:
                line_kv(d, r, it, style)
        if r.random() < 0.4:
            d.nl().add(r.choice(["Authorised signatory", "This is a computer generated document.", "Stamp & signature",
                                 f"Printed on {date(r)}"])).nl()
        return d

    layout.__name__ = f"compose_{doc_type}"
    return layout


LAYOUTS = {t: compose(t) for t in SPECS}
