"""Withholding tax certificates from a customer or payer (section 153: supplies, services, contracts), the
documents a small business owner collects. Fields: who deducted (ISSUER, ISSUER_NTN), the section, the gross
amount paid, the tax deducted, the period. Distractors: rates, net amounts, invoice numbers, the payee's own NTN."""
from __future__ import annotations

from .common import COMPANIES, EMPLOYERS, Doc, address, amt, cnic, date, money, ntn, pad, period, sep

DOC_TYPE = "wht_certificate"

SECTIONS = [("153(1)(a)", "sale of goods", 0.045), ("153(1)(b)", "rendering of services", 0.06),
            ("153(1)(c)", "execution of contract", 0.075), ("153(1)(b)", "services", 0.10), ("153(1)(a)", "supply of goods", 0.05)]


def numbers(r):
    sec, what, rate = r.choice(SECTIONS)
    gross = r.randrange(50_000, 25_000_000, 100)
    return dict(sec=sec, what=what, rate=rate, gross=gross, tax=round(gross * rate), net=gross - round(gross * rate))


def payer(r):
    return r.choice(COMPANIES + EMPLOYERS)


def wht_rule42(r):
    """The FBR form (Rule 42) as a sentence and a few lines."""
    d, n, who = Doc(), numbers(r), payer(r)
    d.add("CERTIFICATE OF COLLECTION OR DEDUCTION OF INCOME TAX").nl().add("[See rule 42]").nl(2)
    d.add(f"S. No. {r.randint(1, 9999)}    Date of issue: {date(r)}").nl(2)
    d.add("Certified that a sum of Rs. ").add(amt(r, n["tax"]), "TAX")
    d.add(f" on account of income tax has been deducted from {r.choice(COMPANIES)} (NTN {ntn(r)}) on payment of Rs. ")
    d.add(amt(r, n["gross"]), "AMOUNT")
    d.add(f" on account of {n['what']} under section ").add(n["sec"], "SECTION")
    d.add(" of the Income Tax Ordinance, 2001 during the period ").add(period(r), "PERIOD").add(".").nl(2)
    d.add("Name of withholding agent: ").add(who, "ISSUER").nl()
    d.add("NTN of withholding agent: ").add(ntn(r), "ISSUER_NTN").nl()
    d.add(f"Address: {address(r)}").nl()
    return d


def wht_keyvalue(r):
    d, n, who = Doc(), numbers(r), payer(r)
    d.add(who, "ISSUER").nl().add(address(r)).nl()
    d.add(r.choice(["NTN", "NTN No.", "Withholding Agent NTN"]) + sep(r)).add(ntn(r), "ISSUER_NTN").nl(2)
    d.add(r.choice(["WITHHOLDING TAX CERTIFICATE", "Tax Deduction Certificate", "Certificate of Income Tax Deducted"])).nl(2)
    d.add(f"Supplier / Vendor{sep(r)}{r.choice(COMPANIES)}").nl()
    d.add(f"Supplier NTN{sep(r)}{ntn(r)}").nl()
    d.add("Section" + sep(r)).add(n["sec"], "SECTION").nl()
    d.add("Period" + sep(r)).add(period(r), "PERIOD").nl()
    d.add(r.choice(["Gross Amount Paid", "Gross Payment", "Amount of Payment", "Taxable Amount"]) + sep(r)); money(d, r, n["gross"], "AMOUNT"); d.nl()
    d.add(f"Rate{sep(r)}{n['rate'] * 100:g}%").nl()
    d.add(r.choice(["Tax Deducted", "Income Tax Withheld", "WHT Amount", "Total Tax Deducted"]) + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
    d.add(f"Net Amount Paid{sep(r)}{amt(r, n['net'])}").nl()
    return d


def wht_invoice_table(r):
    """Several invoices paid during the year with the tax on each, and a total row (only the totals count)."""
    d, who = Doc(), payer(r)
    sec, what, rate = r.choice(SECTIONS)
    d.add(who, "ISSUER").nl().add("NTN: ").add(ntn(r), "ISSUER_NTN").nl(2)
    d.add(f"Statement of tax deducted u/s ").add(sec, "SECTION").add(" for the period ").add(period(r), "PERIOD").nl()
    d.add(f"Vendor: {r.choice(COMPANIES)}   NTN {ntn(r)}").nl(2)
    d.add(pad("Invoice", 12) + pad("Date", 14) + pad("Gross", 14) + "Tax").nl()
    tg = tt = 0
    for _ in range(r.randint(3, 9)):
        g = r.randrange(20_000, 3_000_000, 10)
        t = round(g * rate)
        tg, tt = tg + g, tt + t
        d.add(pad(f"INV-{r.randint(100, 9999)}", 12) + pad(date(r), 14) + pad(amt(r, g), 14) + amt(r, t)).nl()
    d.add(pad("Total", 26)).add(amt(r, tg), "AMOUNT").add("   ").add(amt(r, tt), "TAX").nl()
    return d


def wht_cpr_style(r):
    """Printed from the payer's accounts system: a payment advice with the deduction at the bottom."""
    d, n, who = Doc(), numbers(r), payer(r)
    d.add(f"{who.upper()}", "ISSUER").nl().add("PAYMENT ADVICE / TAX DEDUCTION").nl()
    d.add(f"Payee: {r.choice(COMPANIES)}    Payee CNIC/NTN: {r.choice([cnic(r), ntn(r)])}").nl()
    d.add(f"Payment date: ").add(date(r), "DATE").nl(2)
    d.add(pad("Bill amount", 26)).add(amt(r, n["gross"]), "AMOUNT").nl()
    d.add(pad(f"Less: income tax u/s {n['sec']}", 26)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("Cheque amount", 26) + amt(r, n["net"])).nl(2)
    d.add("Withholding agent NTN ").add(ntn(r), "ISSUER_NTN").nl()
    return d


def wht_monthly(r):
    """A month-by-month summary of payments and tax deducted for one vendor."""
    d, who = Doc(), payer(r)
    sec, what, rate = r.choice(SECTIONS)
    d.add(who, "ISSUER").nl().add("Withholding agent NTN ").add(ntn(r), "ISSUER_NTN").nl()
    d.add(f"Summary of income tax deducted under section ").add(sec, "SECTION").add(f" on {what}").nl()
    d.add("Tax period: ").add(period(r), "PERIOD").nl(2)
    d.add(pad("Month", 12) + pad("Payment", 14) + "Tax deducted").nl()
    tg = tt = 0
    for m in ["Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25", "Jan-26", "Feb-26", "Mar-26", "Apr-26", "May-26", "Jun-26"]:
        if r.random() < 0.3:
            continue
        g = r.randrange(10_000, 2_000_000, 10)
        t = round(g * rate)
        tg, tt = tg + g, tt + t
        d.add(pad(m, 12) + pad(amt(r, g), 14) + amt(r, t)).nl()
    d.add(pad("Total", 12)).add(amt(r, tg), "AMOUNT").add("  ").add(amt(r, tt), "TAX").nl()
    return d


LAYOUTS = [wht_rule42, wht_monthly, wht_keyvalue, wht_invoice_table, wht_cpr_style]
TEST = {"wht_invoice_table"}
VAL = {"wht_cpr_style"}
