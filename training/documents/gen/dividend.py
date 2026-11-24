"""Dividend certificates (companies, mutual funds, CDC) and National Savings profit certificates: gross dividend or
profit (AMOUNT), tax deducted u/s 150 / 151 (TAX), zakat, who paid (ISSUER) and when. Distractors: number of shares,
rate per share, net amount, face value."""
from __future__ import annotations

from .common import COMPANIES, Doc, amt, cnic, date, money, pad, period, sep

DOC_TYPE = "dividend_certificate"

PAYERS = ["Engro Corporation Limited", "Lucky Cement Limited", "Oil & Gas Development Company Ltd", "Pakistan Petroleum Ltd",
          "Meezan Islamic Fund", "Al Meezan Investment Management", "NBP Funds", "UBL Funds", "HBL Asset Management",
          "MCB-Arif Habib Savings", "Fauji Fertilizer Company Ltd", "Hub Power Company Ltd", "Systems Limited",
          "Mari Petroleum Company Ltd"]
SAVINGS = ["Central Directorate of National Savings", "National Savings Centre", "National Savings (Behbood Savings Certificate)",
           "National Savings (Regular Income Certificate)", "National Savings (Defence Savings Certificate)"]


def numbers(r):
    gross = r.randrange(2_000, 2_500_000)
    rate = r.choice([0.15, 0.25, 0.30])
    zakat = r.choice([0, 0, round(gross * 0.025)])
    return dict(gross=gross, tax=round(gross * rate), zakat=zakat, net=gross - round(gross * rate) - zakat, rate=rate)


def div_warrant(r):
    """A dividend warrant / tax certificate from a listed company's share registrar."""
    d, n, who = Doc(), numbers(r), r.choice(PAYERS)
    shares = r.randint(100, 50_000)
    d.add(who, "ISSUER").nl().add(r.choice(["DIVIDEND TAX CERTIFICATE", "Certificate of Deduction of Tax on Dividend",
                                           "e-Dividend Advice"])).nl(2)
    d.add(f"Shareholder: {r.choice(['Mr.', 'Ms.'])} Folio/CDC A/c {r.randint(1000, 99999)}  CNIC {cnic(r)}").nl()
    d.add(f"Dividend: {r.choice(['Final', 'Interim', '1st Interim', '2nd Interim'])} {r.randint(5, 150)}%   Payment date: ").add(date(r), "DATE").nl()
    d.add(f"No. of shares{sep(r)}{shares:,}").nl()
    d.add(f"Rate per share{sep(r)}Rs. {r.randint(1, 30)}.00").nl()
    d.add("Gross Dividend" + sep(r)); money(d, r, n["gross"], "AMOUNT"); d.nl()
    d.add(f"Income tax deducted u/s 150 @ {int(n['rate'] * 100)}%" + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
    d.add("Zakat deducted" + sep(r)); money(d, r, n["zakat"], "ZAKAT"); d.nl()
    d.add(f"Net Dividend Paid{sep(r)}{amt(r, n['net'])}").nl()
    return d


def div_fund_annual(r):
    """A mutual fund's annual tax certificate with a row per payout and a total."""
    d, who = Doc(), r.choice(PAYERS[4:10])
    d.add(who, "ISSUER").nl().add("ANNUAL TAX CERTIFICATE").nl()
    d.add("For the period ").add(period(r), "PERIOD").nl()
    d.add(f"Unit holder registration no. {r.randint(10000, 999999)}").nl(2)
    d.add(pad("Payout date", 16) + pad("Units", 10) + pad("Gross", 14) + pad("WHT", 12) + "Net").nl()
    tg = tt = 0
    for _ in range(r.randint(2, 6)):
        g = r.randrange(1_000, 400_000)
        t = round(g * 0.15)
        tg, tt = tg + g, tt + t
        d.add(pad(date(r), 16) + pad(f"{r.randint(10, 9999):,}", 10) + pad(amt(r, g), 14) + pad(amt(r, t), 12) + amt(r, g - t)).nl()
    d.add(pad("Total", 26)).add(amt(r, tg), "AMOUNT").add("    ").add(amt(r, tt), "TAX").nl()
    return d


def nss_profit(r):
    """National Savings profit / withholding certificate."""
    d, n, who = Doc(), numbers(r), r.choice(SAVINGS)
    d.add(who, "ISSUER").nl().add(r.choice(["CERTIFICATE OF PROFIT PAID AND TAX DEDUCTED", "Tax Deduction Certificate"])).nl(2)
    d.add(f"Name: {r.choice(['Mr.', 'Ms.'])} holder    CNIC {cnic(r)}").nl()
    d.add(f"Certificate / Account No.{sep(r)}{r.randint(100000, 9999999)}").nl()
    d.add(f"Face value{sep(r)}{amt(r, r.randrange(100_000, 10_000_000, 50_000))}").nl()
    d.add("Period" + sep(r)).add(period(r), "PERIOD").nl()
    d.add(r.choice(["Profit paid", "Amount of profit", "Gross profit"]) + sep(r)); money(d, r, n["gross"], "AMOUNT"); d.nl()
    d.add(r.choice(["Tax deducted u/s 151", "Withholding tax", "Income tax deducted"]) + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
    if n["zakat"]:
        d.add("Zakat" + sep(r)); money(d, r, n["zakat"], "ZAKAT"); d.nl()
    return d


def div_prose(r):
    d, n, who = Doc(), numbers(r), r.choice(PAYERS + SAVINGS)
    d.add(who, "ISSUER").nl(2)
    d.add(f"This is to certify that a dividend/profit of Rs. ").add(amt(r, n["gross"]), "AMOUNT")
    d.add(f" was paid to the holder of CNIC {cnic(r)} on ").add(date(r), "DATE")
    d.add(", on which income tax of Rs. ").add(amt(r, n["tax"]), "TAX")
    d.add(f" was deducted at source and deposited with the Federal Board of Revenue. The net amount of Rs. {amt(r, n['net'])} "
          f"was credited to the holder's bank account.").nl(2)
    d.add(f"For {r.choice(COMPANIES)} Share Registrar Services").nl()
    return d


def div_cdc_statement(r):
    """A CDC / brokerage statement of dividends received, one company per row."""
    d = Doc()
    d.add(r.choice(["Central Depository Company of Pakistan", "AKD Securities", "JS Global Capital", "Topline Securities"]), "ISSUER").nl()
    d.add("Statement of Dividend Income and Tax Deducted").nl().add("Period: ").add(period(r), "PERIOD").nl(2)
    d.add(pad("Company", 34) + pad("Gross dividend", 16) + pad("Tax u/s 150", 14) + "Zakat").nl()
    tg = tt = tz = 0
    for _ in range(r.randint(2, 7)):
        g = r.randrange(1_000, 600_000)
        t, z = round(g * 0.15), r.choice([0, round(g * 0.025)])
        tg, tt, tz = tg + g, tt + t, tz + z
        d.add(pad(r.choice(PAYERS[:4] + PAYERS[10:]), 34) + pad(amt(r, g), 16) + pad(amt(r, t), 14) + amt(r, z)).nl()
    d.add(pad("Total", 34)).add(amt(r, tg), "AMOUNT").add("    ").add(amt(r, tt), "TAX").add("    ").add(amt(r, tz), "ZAKAT").nl()
    return d


LAYOUTS = [div_warrant, div_cdc_statement, div_fund_annual, nss_profit, div_prose]
TEST = {"div_prose"}
VAL = {"div_fund_annual"}
