"""Receipts for tax credits and allowances, and last year's wealth statement.

donation_receipt       organisation (ISSUER, ISSUER_NTN), amount, date            -> credit u/s 61
insurance_certificate  insurer / pension fund (ISSUER), premium paid in the year (AMOUNT), policy no. (REF), period
                                                                                  -> credit u/s 62A / 63
wealth_statement       tax year (TAX_YEAR), net assets (NET_ASSETS); distractors: previous year's net assets,
                       total assets, liabilities, inflows, outflows
"""
from __future__ import annotations

from .common import Doc, amt, cnic, date, money, ntn, pad, period, sep

CHARITIES = ["Shaukat Khanum Memorial Cancer Hospital & Research Centre", "Edhi Foundation", "Saylani Welfare International Trust",
             "Akhuwat Foundation", "The Indus Hospital & Health Network", "The Citizens Foundation", "Alkhidmat Foundation Pakistan",
             "Chhipa Welfare Association", "JDC Foundation", "LRBT", "SOS Children's Villages Pakistan", "Namal University"]
INSURERS = ["State Life Insurance Corporation of Pakistan", "Jubilee Life Insurance", "EFU Life Assurance Ltd",
            "Adamjee Life Assurance", "IGI Life Insurance", "TPL Life Insurance", "Pak-Qatar Family Takaful",
            "Salaam Family Takaful", "Al Meezan Investment Management (Meezan Tahaffuz Pension Fund)",
            "UBL Retirement Savings Fund", "HBL Pension Fund", "NBP Islamic Pension Fund"]


# ------------------------------------------------------------------------------------------------------------
# Donations
# ------------------------------------------------------------------------------------------------------------
def don_receipt(r):
    d, a = Doc(), r.randrange(1_000, 2_000_000, 500)
    d.add(r.choice(CHARITIES), "ISSUER").nl().add(r.choice(["DONATION RECEIPT", "Official Receipt", "Acknowledgement of Donation"])).nl()
    d.add(f"Receipt No. {r.randint(10000, 999999)}").nl()
    d.add("Date" + sep(r)).add(date(r), "DATE").nl()
    d.add(f"Received with thanks from{sep(r)}{r.choice(['Mr.', 'Ms.'])} donor, CNIC {cnic(r)}").nl()
    d.add("Amount" + sep(r)); money(d, r, a, "AMOUNT"); d.nl()
    d.add(f"Mode{sep(r)}{r.choice(['Cheque', 'Online transfer', 'Cash', 'Credit card'])}").nl()
    d.add("NTN" + sep(r)).add(ntn(r), "ISSUER_NTN").nl()
    d.add("Approved non-profit organisation u/s 2(36) of the Income Tax Ordinance, 2001").nl()
    return d


def don_letter(r):
    d, a = Doc(), r.randrange(1_000, 2_000_000, 500)
    d.add(r.choice(CHARITIES), "ISSUER").nl(2)
    d.add(f"We gratefully acknowledge your generous donation of Rs. ").add(amt(r, a), "AMOUNT")
    d.add(" received on ").add(date(r), "DATE")
    d.add(f". This donation is eligible for tax credit under section 61 of the Income Tax Ordinance, 2001. Our NTN is ")
    d.add(ntn(r), "ISSUER_NTN").add(".").nl(2).add("Resource Mobilisation Department").nl()
    return d


def don_annual(r):
    d = Doc()
    d.add(r.choice(CHARITIES), "ISSUER").nl().add("Annual donation statement for ").add(period(r), "PERIOD").nl(2)
    tot = 0
    for _ in range(r.randint(2, 8)):
        a = r.randrange(500, 200_000, 500)
        tot += a
        d.add(pad(date(r), 16) + pad(f"Ref {r.randint(1000, 99999)}", 14) + amt(r, a)).nl()
    d.add(pad("Total donations", 30)).add(amt(r, tot), "AMOUNT").nl()
    return d


# ------------------------------------------------------------------------------------------------------------
# Insurance and pension
# ------------------------------------------------------------------------------------------------------------
def ins_premium_cert(r):
    d, prem = Doc(), r.randrange(10_000, 1_500_000, 100)
    d.add(r.choice(INSURERS), "ISSUER").nl().add(r.choice(["PREMIUM PAYMENT CERTIFICATE", "Certificate for Tax Purposes",
                                                          "Contribution Certificate"])).nl(2)
    d.add("Policy No." + sep(r)).add(f"{r.randint(10**6, 10**9)}", "REF").nl()
    d.add(f"Policy holder CNIC{sep(r)}{cnic(r)}").nl()
    d.add(f"Plan{sep(r)}{r.choice(['Sada Bahar', 'Jeevan Sathi', 'Smart Saver', 'Family Takaful Plan', 'Retirement Plan'])}").nl()
    d.add(f"Sum assured{sep(r)}{amt(r, r.randrange(500_000, 20_000_000, 50_000))}").nl()
    d.add("Period" + sep(r)).add(period(r), "PERIOD").nl()
    d.add(r.choice(["Premium paid during the period", "Total premium paid", "Contribution paid"]) + sep(r)); money(d, r, prem, "AMOUNT"); d.nl()
    d.add(f"Cash value as at 30-06-2026{sep(r)}{amt(r, prem * r.randint(2, 9))}").nl()
    return d


def ins_vps(r):
    """Voluntary pension scheme statement with contributions by month."""
    d = Doc()
    d.add(r.choice(INSURERS[8:]), "ISSUER").nl().add("Statement of Contributions (VPS)").nl()
    d.add("Participant ID: ").add(f"{r.randint(10**5, 10**7)}", "REF").nl()
    d.add("Period: ").add(period(r), "PERIOD").nl(2)
    tot = 0
    for _ in range(r.randint(1, 12)):
        a = r.randrange(5_000, 150_000, 1000)
        tot += a
        d.add(pad(date(r), 16) + pad("Contribution", 16) + amt(r, a)).nl()
    d.add(pad("Total contribution", 32)).add(amt(r, tot), "AMOUNT").nl()
    d.add(f"NAV {r.uniform(100, 600):.2f}   Units held {r.randint(100, 99999):,}").nl()
    return d


def ins_receipt(r):
    d, prem = Doc(), r.randrange(10_000, 600_000, 50)
    d.add(r.choice(INSURERS[:8]), "ISSUER").add(" - Premium Receipt").nl()
    d.add("Policy ").add(f"{r.randint(10**6, 10**8)}", "REF").add(f"   Due date {date(r)}").nl()
    d.add("Received premium of Rs. ").add(amt(r, prem), "AMOUNT").add(" on ").add(date(r), "DATE").nl()
    d.add(f"Next premium due {date(r)}   Late fee {amt(r, r.randrange(0, 2000))}").nl()
    return d


# ------------------------------------------------------------------------------------------------------------
# Last year's wealth statement
# ------------------------------------------------------------------------------------------------------------
def wealth_numbers(r):
    assets = r.randrange(500_000, 150_000_000, 1000)
    liab = r.choice([0, r.randrange(0, assets // 3, 1000)])
    net = assets - liab
    prev = max(0, net - r.randrange(-5_000_000, 20_000_000, 1000))
    return dict(assets=assets, liab=liab, net=net, prev=prev, inflow=r.randrange(500_000, 30_000_000), outflow=r.randrange(300_000, 9_000_000))


def wealth_iris(r):
    """The wealth statement as IRIS prints it (codes on the left)."""
    d, n = Doc(), wealth_numbers(r)
    d.add("WEALTH STATEMENT").nl().add("Tax Year" + sep(r)).add(r.choice(["2025", "2024-25", "2025 (01-07-2024 to 30-06-2025)"]), "TAX_YEAR").nl()
    d.add(f"Registration No. {cnic(r)}").nl(2)
    for code, k, v in [("7001", "Agricultural Property", r.randrange(0, 5_000_000, 1000)), ("7006", "Bank Balance", r.randrange(0, 9_000_000)),
                       ("7008", "Motor Vehicle", r.randrange(0, 9_000_000, 1000)), ("7019", "Total Assets inside Pakistan", n["assets"]),
                       ("7030", "Total Liabilities", n["liab"])]:
        d.add(pad(code, 8) + pad(k, 38) + amt(r, v)).nl()
    d.add(pad("703001", 8) + pad("Net Assets Current Year", 38)).add(amt(r, n["net"]), "NET_ASSETS").nl()
    d.add(pad("703002", 8) + pad("Net Assets Previous Year", 38) + amt(r, n["prev"])).nl()
    d.add(pad("703003", 8) + pad("Increase / Decrease in Assets", 38) + amt(r, n["net"] - n["prev"])).nl()
    d.add(pad("7049", 8) + pad("Inflows", 38) + amt(r, n["inflow"])).nl()
    d.add(pad("7089", 8) + pad("Outflows", 38) + amt(r, n["outflow"])).nl()
    return d


def wealth_summary(r):
    d, n = Doc(), wealth_numbers(r)
    d.add("Statement of Assets and Liabilities").nl().add("As on 30 June 2025 (tax year ").add("2025", "TAX_YEAR").add(")").nl(2)
    d.add(pad("Total assets", 34) + amt(r, n["assets"])).nl()
    d.add(pad("Less: liabilities", 34) + amt(r, n["liab"])).nl()
    d.add(pad("Net assets", 34)).add(amt(r, n["net"]), "NET_ASSETS").nl()
    d.add(pad("Net assets last year", 34) + amt(r, n["prev"])).nl()
    return d


def wealth_reconciliation(r):
    """The reconciliation part only, with net assets at the bottom of the working."""
    d, n = Doc(), wealth_numbers(r)
    d.add("Wealth Reconciliation - Tax Year ").add("2025", "TAX_YEAR").nl(2)
    d.add(pad("Net assets previous year", 36) + amt(r, n["prev"])).nl()
    d.add(pad("Add: inflows", 36) + amt(r, n["inflow"])).nl()
    d.add(pad("Less: outflows", 36) + amt(r, n["outflow"])).nl()
    d.add(pad("Net assets current year", 36)).add(amt(r, n["net"]), "NET_ASSETS").nl()
    d.add(pad("Unreconciled amount", 36) + amt(r, r.choice([0, 0, r.randrange(1, 50_000)]))).nl()
    return d


DONATION = ("donation_receipt", [don_receipt, don_letter, don_annual], {"don_letter"}, set())
INSURANCE = ("insurance_certificate", [ins_premium_cert, ins_vps, ins_receipt], {"ins_receipt"}, set())
WEALTH = ("wealth_statement", [wealth_iris, wealth_summary, wealth_reconciliation], {"wealth_reconciliation"}, set())
