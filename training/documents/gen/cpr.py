"""Tax payment receipts (CPR, the computerised payment receipt from a bank, or the PSID challan): advance tax paid
on property purchase / sale (236K / 236C), on registering a vehicle (231B), or any other payment. Fields: section,
tax paid (TAX), payment date, CPR / PSID number (REF), the value the tax was charged on if printed (AMOUNT).
Distractors: the payer's NTN / CNIC, tax year, branch code, amount in words."""
from __future__ import annotations

from .common import BANKS, CITIES, Doc, amt, cnic, date, money, ntn, pad, sep, tax_year

DOC_TYPE = "tax_payment_receipt"

PAYMENTS = [("236K", "Advance tax on purchase of immovable property", 0.03), ("236C", "Advance tax on sale of immovable property", 0.035),
            ("231B", "Advance tax on registration of motor vehicle", 0.02), ("236K", "Purchase / transfer of immovable property", 0.04),
            ("231B(1A)", "Advance tax on transfer of motor vehicle", 0.01), ("147", "Advance tax (quarterly instalment)", None)]


def numbers(r):
    sec, desc, rate = r.choice(PAYMENTS)
    value = r.randrange(1_500_000, 90_000_000, 50_000) if rate else None
    tax = round(value * rate) if rate else r.randrange(10_000, 900_000)
    return dict(sec=sec, desc=desc, value=value, tax=tax)


def cpr_bank(r):
    """The CPR a bank branch prints after the payment."""
    d, n = Doc(), numbers(r)
    d.add("FEDERAL BOARD OF REVENUE").nl().add("COMPUTERIZED PAYMENT RECEIPT (CPR)").nl().add("INCOME TAX").nl(2)
    d.add("CPR No" + sep(r)).add(f"IT-{r.randint(2025, 2026)}{r.randint(10**9, 10**10 - 1)}", "REF").nl()
    d.add(f"NTN/CNIC{sep(r)}{r.choice([cnic(r), ntn(r)])}").nl()
    d.add(f"Name{sep(r)}{r.choice(['M/S', 'Mr.', 'Ms.'])} taxpayer").nl()
    d.add(f"Tax Year{sep(r)}{tax_year(r)}").nl()
    d.add("Section" + sep(r)).add(n["sec"], "SECTION").add(f" - {n['desc']}").nl()
    if n["value"]:
        d.add(r.choice(["Value of property / vehicle", "Taxable amount", "Value"]) + sep(r)); money(d, r, n["value"], "AMOUNT"); d.nl()
    d.add("Amount" + sep(r)); money(d, r, n["tax"], "TAX"); d.nl()
    d.add(f"Amount in words{sep(r)}Rupees as above only").nl()
    d.add("Payment Date" + sep(r)).add(date(r), "DATE").nl()
    d.add(f"Bank{sep(r)}{r.choice(BANKS)}, {r.choice(CITIES)} Branch Code {r.randint(100, 9999)}").nl()
    return d


def psid_challan(r):
    """The PSID payment slip generated on IRIS, with a paid stamp."""
    d, n = Doc(), numbers(r)
    d.add("PAYMENT SLIP ID (PSID)").nl()
    d.add("PSID" + sep(r)).add(f"{r.randint(10**15, 10**16 - 1)}", "REF").nl()
    d.add(f"Tax Payer NTN/CNIC: {cnic(r)}").nl()
    d.add(pad("Payment Section", 22)).add(n["sec"], "SECTION").nl()
    d.add(pad("Nature", 22) + n["desc"]).nl()
    d.add(pad("Tax Period", 22) + tax_year(r)).nl()
    d.add(pad("Total Amount", 22)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(f"PAID   {r.choice(BANKS)}   ").add(date(r), "DATE").nl()
    return d


def cpr_property_deed_box(r):
    """The tax box printed on a property transfer or registration letter (Excise / registrar / society)."""
    d, n = Doc(), numbers(r)
    while not n["value"]:
        n = numbers(r)
    d.add(r.choice(["CAPITAL DEVELOPMENT AUTHORITY", "DHA LAHORE - TRANSFER SECTION", "Excise & Taxation Department, Punjab",
                    "Bahria Town Transfer Office"])).nl(2)
    d.add(f"Transfer / registration no. {r.randint(1000, 99999)}").nl()
    d.add(f"Buyer CNIC {cnic(r)}   Seller CNIC {cnic(r)}").nl()
    d.add(pad("Assessed value", 28)).add(amt(r, n["value"]), "AMOUNT").nl()
    d.add(pad(f"Advance tax u/s {n['sec']} collected", 28)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("Stamp duty", 28) + amt(r, round(n["value"] * 0.01))).nl()
    d.add(pad("Transfer fee", 28) + amt(r, r.randrange(5_000, 100_000))).nl()
    d.add(f"CPR No. ").add(f"IT-{r.randint(10**10, 10**11 - 1)}", "REF").add("  dated ").add(date(r), "DATE").nl()
    d.add("Section ").add(n["sec"], "SECTION").nl()
    return d


LAYOUTS = [cpr_bank, psid_challan, cpr_property_deed_box]
TEST = {"cpr_property_deed_box"}
VAL: set[str] = set()
