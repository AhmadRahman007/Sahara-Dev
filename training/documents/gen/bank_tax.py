"""Bank withholding tax certificates (profit, tax u/s 151, zakat)."""
from __future__ import annotations

from .common import (BANKS, CITIES, DESIGNATIONS, EMPLOYERS, NAMES, Doc, account_no, amt, cnic, iban, money, ntn,
                     pad, period, sep)

DOC_TYPE = "bank_tax_certificate"

def bank_numbers(r):
    profit = r.randrange(5_000, 3_000_000, 1)
    rate = r.choice([0.15, 0.20, 0.30, 0.35])
    tax = round(profit * rate)
    zakat = r.choice([0, 0, round(r.randrange(50_000, 5_000_000) * 0.025)])
    return dict(profit=profit, tax=tax, zakat=zakat, rate=rate)


def btc_header(d, r, bank):
    d.add(bank if r.random() < 0.8 else bank.upper(), "ISSUER").nl()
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
    d.add(r.choice(["Withholding Tax Deducted", "Tax Deducted u/s 151", "Income Tax Deducted", "WHT Amount"]) + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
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
    d.add(amt(r, tt), "TAX").add("    ").add(amt(r, tz), "ZAKAT").nl()
    return d


def btc_prose(r):
    d, n, bank = Doc(), bank_numbers(r), r.choice(BANKS)
    d.add(bank, "ISSUER").nl(2).add("TO WHOM IT MAY CONCERN").nl(2)
    d.add(f"This is to certify that a sum of Rs. ")
    d.add(amt(r, n["tax"]), "TAX")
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
    d.add(pad("TOTAL", 14)).add(amt(r, tp), "PROFIT").add("   ").add(amt(r, tt), "TAX").nl()
    z = r.choice([0, round(r.randrange(50_000, 2_000_000) * 0.025)])
    d.add("Zakat deducted during the year: ").add(amt(r, z), "ZAKAT").nl()
    return d


def btc_split(r):
    d, n, bank = Doc(), bank_numbers(r), r.choice(BANKS)
    btc_header(d, r, bank)
    for k, v, lab in [("Profit Amount", n["profit"], "PROFIT"), ("Withholding Tax", n["tax"], "TAX"),
                      ("Zakat", n["zakat"], "ZAKAT"), ("Net Credited", n["profit"] - n["tax"], None)]:
        d.add(k).nl(); money(d, r, v, lab); d.nl()
    return d



LAYOUTS = [btc_keyvalue, btc_multi_account, btc_prose, btc_monthly, btc_split]
TEST = {"btc_multi_account"}
VAL = {"btc_split"}
