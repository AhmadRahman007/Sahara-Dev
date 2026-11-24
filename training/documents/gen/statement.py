"""Bank account statements (personal or business): bank, account, period, opening and closing balance."""
from __future__ import annotations

from .common import (BANKS, CITIES, DESIGNATIONS, EMPLOYERS, NAMES, Doc, account_no, amt, cnic, iban, money, ntn,
                     pad, period, sep)

DOC_TYPE = "bank_statement"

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
    d.add(bank if r.random() < 0.7 else bank.upper(), "ISSUER").nl()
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



LAYOUTS = [stmt_explicit, stmt_summary_box, stmt_running_only, stmt_bf_cf]
TEST = {"stmt_running_only"}
VAL = {"stmt_bf_cf"}
