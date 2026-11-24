"""
test_v2: a second held-out test, written after the first Colab results were analysed, so the generator fixes made
then could not have been tuned to it. One new layout per document type with fields; never in train or val, never
used to choose settings.
"""
from __future__ import annotations

from .common import (BANKS, COMPANIES, EMPLOYERS, NAMES, Doc, address, amt, cnic, date, month_label, ntn, pad, period,
                     strn)


def v2_salary(r):
    """An HR letter with a small earnings box and a deductions box side by side."""
    d = Doc()
    basic = r.randrange(800_000, 7_000_000, 1000)
    med, hra = round(basic * 0.1), round(basic * 0.45)
    gross = basic + med + hra
    tax = round((gross - med - 600_000) * r.uniform(0.06, 0.22))
    d.add(f"Human Resources Department · ").add(r.choice(EMPLOYERS), "ISSUER").nl()
    d.add(f"Our ref HR/SC/{r.randint(100, 999)}    NTN of company ").add(ntn(r), "ISSUER_NTN").nl(2)
    d.add(f"Annual earnings and tax statement of {r.choice(NAMES)} for ").add(period(r), "PERIOD").nl(2)
    d.add(pad("EARNINGS", 34) + "DEDUCTIONS").nl()
    b_txt = amt(r, basic)
    d.add("Basic pay        ").add(b_txt, "BASIC").add(" " * max(2, 17 - len(b_txt)))
    d.add("Income tax (149)  ").add(amt(r, tax), "TAX").nl()
    d.add(pad(f"House rent       {amt(r, hra)}", 34) + f"Provident fund    {amt(r, round(basic * 0.08))}").nl()
    d.add("Medical          ").add(amt(r, med), "MEDICAL").add(" " * 8 + f"Loan instalment   {amt(r, r.randrange(0, 200_000))}").nl()
    d.add("Total earnings   ").add(amt(r, gross), "GROSS").add(" " * 8 + f"Total deductions  {amt(r, tax + round(basic * 0.08))}").nl()
    return d


def v2_bank_tax(r):
    """A one-line-per-tax summary from an internet banking 'tax certificate' page."""
    d = Doc()
    profit = r.randrange(5_000, 3_000_000)
    tax, zakat = round(profit * r.choice([0.15, 0.2])), r.choice([0, round(r.randrange(100_000, 3_000_000) * 0.025)])
    d.add(r.choice(BANKS), "ISSUER").add(" · Internet Banking").nl().add("Tax certificate (download)").nl(2)
    d.add(f"Customer: {r.choice(NAMES)}  |  {cnic(r)}  |  {period(r)}").nl(2)
    d.add(f"Profit earned on your deposits ........ ").add(amt(r, profit), "PROFIT").nl()
    d.add(f"Income tax withheld on that profit .... ").add(amt(r, tax), "TAX").nl()
    d.add(f"Zakat deducted on 1st Ramzan .......... ").add(amt(r, zakat), "ZAKAT").nl()
    d.add(f"Profit after tax ...................... {amt(r, profit - tax)}").nl()
    return d


def v2_statement(r):
    """A mobile-app style statement summary: balances first, then a few transactions."""
    d = Doc()
    bank = r.choice(BANKS)
    opening, closing = r.randrange(5_000, 5_000_000), r.randrange(5_000, 5_000_000)
    d.add(bank, "ISSUER").nl().add("e-Statement").nl()
    d.add(f"{r.choice(NAMES)}   A/C ").add(f"{r.randint(10**13, 10**14 - 1)}", "ACCOUNT").nl()
    d.add("For ").add(period(r), "PERIOD").nl(2)
    d.add(f"Balance at start  ").add(amt(r, opening), "OPENING").add(f"     Money in   {amt(r, r.randrange(1, 9_000_000))}").nl()
    d.add(f"Balance at end    ").add(amt(r, closing), "CLOSING").add(f"     Money out  {amt(r, r.randrange(1, 9_000_000))}").nl(2)
    for _ in range(r.randint(3, 6)):
        d.add(f"{date(r)}  {pad(r.choice(['Raast transfer', 'Card payment', 'Salary', 'Bill payment']), 16)}{amt(r, r.randrange(500, 300_000))}").nl()
    return d


def v2_wht(r):
    """A customer's remittance advice that lists the tax withheld in a sentence at the bottom."""
    d = Doc()
    gross = r.randrange(100_000, 20_000_000, 100)
    rate = r.choice([0.045, 0.06, 0.08])
    tax = round(gross * rate)
    sec = r.choice(["153(1)(a)", "153(1)(b)", "153(1)(c)"])
    payer = r.choice(COMPANIES + EMPLOYERS)
    d.add("REMITTANCE ADVICE").nl().add(f"From: ").add(payer, "ISSUER").nl().add("NTN: ").add(ntn(r), "ISSUER_NTN").nl()
    d.add(f"To: {r.choice(COMPANIES)}").nl().add("Value date: ").add(date(r), "DATE").nl(2)
    d.add(f"We have paid your invoices totalling Rs. ").add(amt(r, gross), "AMOUNT")
    d.add(f" after withholding income tax of Rs. ").add(amt(r, tax), "TAX").add(" under section ").add(sec, "SECTION")
    d.add(f". The net amount of Rs. {amt(r, gross - tax)} has been transferred to your account. Our tax certificate for the "
          f"period ").add(period(r), "PERIOD").add(" is attached.").nl()
    return d


def v2_dividend(r):
    """A short SMS-style e-dividend credit advice."""
    d = Doc()
    gross = r.randrange(1_000, 900_000)
    tax = round(gross * 0.15)
    zakat = r.choice([0, round(gross * 0.025)])
    who = r.choice(["Fauji Fertilizer Company Ltd", "Pakistan Petroleum Ltd", "Meezan Islamic Fund", "Hub Power Company Ltd"])
    d.add("e-Dividend credited").nl().add("Company: ").add(who, "ISSUER").nl()
    d.add(f"Dividend {r.randint(10, 90)}% · credited on ").add(date(r), "DATE").nl()
    d.add("Gross ").add(amt(r, gross), "AMOUNT").add(" | WHT ").add(amt(r, tax), "TAX").add(" | Zakat ").add(amt(r, zakat), "ZAKAT")
    d.add(f" | Net {amt(r, gross - tax - zakat)}").nl()
    return d


def v2_cpr(r):
    """A bank's e-payment confirmation for an FBR tax payment, as shown after paying in a banking app."""
    d = Doc()
    sec = r.choice(["236K", "236C", "231B"])
    value = r.randrange(2_000_000, 80_000_000, 50_000)
    tax = round(value * r.choice([0.02, 0.03, 0.035]))
    d.add(f"{r.choice(BANKS)} - Payment successful").nl(2)
    d.add(f"Paid to: Federal Board of Revenue (Income Tax)").nl()
    d.add("PSID: ").add(f"{r.randint(10**15, 10**16 - 1)}", "REF").nl()
    d.add(f"Tax head: advance tax u/s ").add(sec, "SECTION").nl()
    d.add("Amount paid: Rs ").add(amt(r, tax), "TAX").nl()
    d.add("Transaction date: ").add(date(r), "DATE").nl()
    d.add(f"Remarks: on property / vehicle value of ").add(amt(r, value), "AMOUNT").nl()
    d.add(f"From account ****{r.randint(1000, 9999)}   Fee: Rs 0").nl()
    return d


def v2_invoice(r):
    """A services invoice with the totals block on the right and the parties in two columns at the top."""
    d = Doc()
    seller, buyer = r.choice(COMPANIES), r.choice(COMPANIES)
    excl = r.randrange(10_000, 15_000_000)
    st = round(excl * 0.18)
    d.add(pad("SUPPLIER", 40) + "CUSTOMER").nl()
    d.add(seller, "ISSUER").add(" " * max(2, 40 - len(seller))).add(buyer, "BUYER").nl()
    s_ntn, b_ntn = ntn(r), ntn(r)
    d.add("NTN ").add(s_ntn, "ISSUER_NTN").add(" " * max(2, 36 - len(s_ntn))).add("NTN ").add(b_ntn, "BUYER_NTN").nl()
    d.add("STRN ").add(strn(r), "STRN").nl(2)
    d.add("Tax invoice dated ").add(date(r), "DATE").nl(2)
    d.add(f"Professional services rendered ({r.randint(1, 40)} days)").nl(2)
    d.add(" " * 30 + "Amount before tax  ").add(amt(r, excl), "VALUE_EXCL").nl()
    d.add(" " * 30 + "Sales tax (18%)    ").add(amt(r, st), "SALES_TAX").nl()
    d.add(" " * 30 + "Amount due         ").add(amt(r, excl + st), "TOTAL").nl()
    return d


def v2_electricity(r):
    """The 'duplicate bill' printout: one long table of charges with codes."""
    d = Doc()
    energy = r.randrange(3_000, 90_000)
    gst, tax, ed = round(energy * 0.18), round(energy * 0.075), round(energy * 0.015)
    total = energy + gst + tax + ed + 35
    d.add("DUPLICATE BILL - ").add(r.choice(["IESCO", "LESCO", "FESCO", "MEPCO", "GEPCO"]), "ISSUER").nl()
    d.add("Ref: ").add(f"{r.randint(10, 99)} {r.randint(10000, 99999)} {r.randint(1000000, 9999999)}", "REF")
    d.add("   Month: ").add(month_label(r), "PERIOD").nl(2)
    for code, k, v, lab in [("01", "Energy charges", energy, None), ("02", "E.Duty", ed, None), ("03", "GST", gst, None),
                            ("04", "I.Tax", tax, "TAX"), ("05", "PTV", 35, None)]:
        d.add(f"{code}  {pad(k, 22)}").add(amt(r, v), lab).nl()
    d.add(f"    {pad('Bill amount', 22)}").add(amt(r, total), "AMOUNT").nl()
    d.add(f"    {pad('After due date', 22)}{amt(r, round(total * 1.1))}").nl()
    return d


def v2_phone(r):
    """A prepaid load receipt from a retailer: the tax is shown as 'deduction' on the load."""
    d = Doc()
    load = r.choice([100, 200, 500, 1000, 2000, 5000])
    tax = round(load * 0.15)
    d.add(r.choice(["Jazz", "Zong", "Telenor", "Ufone"]), "ISSUER").add(" Easyload receipt").nl()
    d.add("Number ").add(f"03{r.randint(0, 4)}{r.randint(0, 9)}{r.randint(1000000, 9999999)}", "REF").nl()
    d.add("Date ").add(month_label(r), "PERIOD").nl()
    d.add("Load amount ").add(amt(r, load), "AMOUNT").add("   tax deducted ").add(amt(r, tax), "TAX")
    d.add(f"   balance added {amt(r, load - tax)}").nl()
    return d


def v2_token(r):
    """The challan form with a box of heads and amounts."""
    d = Doc()
    it, tok = r.choice([1500, 3000, 5000, 7500]), r.choice([1500, 2500, 4000])
    d.add("CHALLAN FORM 32-A").nl().add(r.choice(["Excise & Taxation Office, Rawalpindi", "Excise & Taxation Office, Lahore"]), "ISSUER").nl()
    d.add("Vehicle: ").add(f"{r.choice(['LEC', 'RIM', 'ICT'])}-{r.randint(10, 9999)}", "REF").add(f"   Model {r.randint(2008, 2025)}").nl()
    d.add("+-----------------------------+----------+").nl()
    d.add("| Motor vehicle tax           | " + pad(amt(r, tok), 9) + "|").nl()
    d.add("| Withholding income tax 234  | ").add(amt(r, it), "TAX").add(" " * max(1, 9 - len(amt(r, it))) + "|").nl()
    d.add("| Total                       | ").add(amt(r, tok + it), "AMOUNT").add(" " * max(1, 9 - len(amt(r, tok + it))) + "|").nl()
    d.add("+-----------------------------+----------+").nl()
    d.add("Deposited on ").add(date(r), "DATE").nl()
    return d


def v2_donation(r):
    d = Doc()
    a = r.randrange(500, 900_000, 100)
    d.add("Thank you for your gift!").nl().add(r.choice(["Edhi Foundation", "Akhuwat Foundation", "Indus Hospital & Health Network"]), "ISSUER").nl()
    d.add(f"Gift ID {r.randint(10**6, 10**7)}  ·  ").add(date(r), "DATE").nl()
    d.add("You gave PKR ").add(amt(r, a), "AMOUNT").add(" by card.").nl()
    d.add("Tax-exempt organisation, NTN ").add(ntn(r), "ISSUER_NTN").nl()
    return d


def v2_insurance(r):
    d = Doc()
    prem = r.randrange(20_000, 900_000, 100)
    d.add("Annual statement · ").add(r.choice(["Jubilee Life Insurance", "EFU Life Assurance", "State Life Insurance Corporation"]), "ISSUER").nl()
    d.add("Policy ").add(f"{r.randint(10**6, 10**8)}", "REF").add(f" · Sum assured {amt(r, r.randrange(1_000_000, 9_000_000, 100_000))}").nl()
    d.add("Year covered: ").add(period(r), "PERIOD").nl()
    d.add("Premiums you paid this year: ").add(amt(r, prem), "AMOUNT").nl()
    d.add(f"Premium due next year: {amt(r, prem)}  ·  Surrender value {amt(r, prem * r.randint(2, 6))}").nl()
    return d


def v2_wealth(r):
    d = Doc()
    assets = r.randrange(1_000_000, 90_000_000, 1000)
    liab = r.randrange(0, assets // 4, 1000)
    d.add("Copy of wealth statement filed on IRIS").nl()
    d.add("Period ").add("2025", "TAX_YEAR").add(" · filed on " + date(r)).nl(2)
    d.add(f"Assets in Pakistan .......... {amt(r, assets)}").nl()
    d.add(f"Liabilities ................. {amt(r, liab)}").nl()
    d.add("Net assets .................. ").add(amt(r, assets - liab), "NET_ASSETS").nl()
    d.add(f"Last year ................... {amt(r, max(0, assets - liab - r.randrange(0, 5_000_000)))}").nl()
    return d


LAYOUTS = {
    "salary_certificate": v2_salary, "bank_tax_certificate": v2_bank_tax, "bank_statement": v2_statement,
    "wht_certificate": v2_wht, "dividend_certificate": v2_dividend, "tax_payment_receipt": v2_cpr, "invoice": v2_invoice,
    "electricity_bill": v2_electricity, "phone_bill": v2_phone, "token_tax_receipt": v2_token,
    "donation_receipt": v2_donation, "insurance_certificate": v2_insurance, "wealth_statement": v2_wealth,
}
