"""Sales tax invoices (what a small business sends and receives every month): seller (ISSUER, ISSUER_NTN, STRN),
buyer (BUYER, BUYER_NTN), date, value excluding sales tax (VALUE_EXCL), sales tax (SALES_TAX) and total (TOTAL).
Distractors: line items, quantities, unit prices, discounts, further tax rate, invoice number."""
from __future__ import annotations

from .common import COMPANIES, Doc, address, amt, date, money, ntn, pad, sep, strn

DOC_TYPE = "invoice"

ITEMS = ["Cotton yarn 30s", "Steel bars 12mm", "Printing paper A4 (ream)", "Ceramic tiles 2x2", "PVC pipes 1 inch",
         "Electrical cable 7/29", "LED panel light 24W", "Office chairs", "Cement bags (50kg)", "Packaging cartons",
         "Laptop service charges", "Consultancy services", "Software maintenance", "Transport charges", "Fabric (meter)"]


def lines(r, k):
    out = []
    for _ in range(k):
        q, p = r.randint(1, 500), r.randrange(50, 50_000, 5)
        out.append((r.choice(ITEMS), q, p, q * p))
    return out


def totals(r, rows):
    excl = sum(x[3] for x in rows)
    rate = r.choice([0.18, 0.18, 0.17, 0.16])
    st = round(excl * rate)
    return excl, rate, st, excl + st


def header(d, r, seller):
    d.add(seller, "ISSUER").nl().add(address(r)).nl()
    d.add(r.choice(["NTN", "NTN #", "National Tax No."]) + sep(r)).add(ntn(r), "ISSUER_NTN").add("    ")
    d.add(r.choice(["STRN", "Sales Tax Reg. No.", "S.T.R.N"]) + sep(r)).add(strn(r), "STRN").nl(2)


def inv_standard(r):
    d, seller, buyer = Doc(), r.choice(COMPANIES), r.choice(COMPANIES)
    header(d, r, seller)
    d.add(r.choice(["SALES TAX INVOICE", "Sales Tax Invoice", "TAX INVOICE"])).nl()
    d.add(f"Invoice No{sep(r)}{r.choice(['INV', 'ST', 'SI'])}-{r.randint(100, 99999)}").nl()
    d.add("Date" + sep(r)).add(date(r), "DATE").nl(2)
    d.add("Buyer" + sep(r)).add(buyer, "BUYER").nl()
    d.add("Buyer NTN" + sep(r)).add(ntn(r), "BUYER_NTN").nl(2)
    rows = lines(r, r.randint(1, 7))
    d.add(pad("Description", 30) + pad("Qty", 8) + pad("Rate", 12) + "Amount").nl()
    for it, q, p, a in rows:
        d.add(pad(it, 30) + pad(str(q), 8) + pad(amt(r, p), 12) + amt(r, a)).nl()
    excl, rate, st, tot = totals(r, rows)
    d.add(pad("Value excluding sales tax", 50)).add(amt(r, excl), "VALUE_EXCL").nl()
    d.add(pad(f"Sales tax @ {rate * 100:g}%", 50)).add(amt(r, st), "SALES_TAX").nl()
    d.add(pad("Value including sales tax", 50)).add(amt(r, tot), "TOTAL").nl()
    return d


def inv_columns(r):
    """FBR-style invoice: a column for value excl. tax, sales tax and value incl. tax on every line, then totals."""
    d, seller, buyer = Doc(), r.choice(COMPANIES), r.choice(COMPANIES)
    header(d, r, seller)
    d.add("Invoice # " + str(r.randint(1000, 99999)) + "    Date: ").add(date(r), "DATE").nl()
    d.add("Customer: ").add(buyer, "BUYER").add("    NTN: ").add(ntn(r), "BUYER_NTN").nl(2)
    rows = lines(r, r.randint(2, 6))
    rate = r.choice([0.18, 0.17])
    d.add(pad("Item", 26) + pad("Qty", 6) + pad("Value Excl.", 14) + pad("S.Tax", 12) + "Value Incl.").nl()
    te = ts = 0
    for it, q, p, a in rows:
        s = round(a * rate)
        te, ts = te + a, ts + s
        d.add(pad(it, 26) + pad(str(q), 6) + pad(amt(r, a), 14) + pad(amt(r, s), 12) + amt(r, a + s)).nl()
    d.add(pad("TOTAL", 32)).add(amt(r, te), "VALUE_EXCL").add("   ").add(amt(r, ts), "SALES_TAX").add("   ").add(amt(r, te + ts), "TOTAL").nl()
    return d


def inv_receipt(r):
    """A short retail / POS receipt with an FBR invoice number."""
    d, seller = Doc(), r.choice(COMPANIES)
    d.add(seller.upper(), "ISSUER").nl()
    d.add("NTN ").add(ntn(r), "ISSUER_NTN").nl()
    d.add(f"FBR Invoice # {r.randint(100000, 999999)}{r.randint(10**9, 10**10 - 1)}").nl()
    d.add("Date: ").add(date(r), "DATE").nl()
    rows = lines(r, r.randint(1, 5))
    for it, q, p, a in rows:
        d.add(pad(f"{q} x {it}", 34) + amt(r, a)).nl()
    excl, rate, st, tot = totals(r, rows)
    disc = r.choice([0, round(excl * 0.05)])
    if disc:
        d.add(pad("Discount", 34) + amt(r, disc)).nl()
    d.add(pad("Sub total", 34)).add(amt(r, excl), "VALUE_EXCL").nl()
    d.add(pad(f"GST {rate * 100:g}%", 34)).add(amt(r, st), "SALES_TAX").nl()
    d.add(pad("Total", 34)).add(amt(r, tot), "TOTAL").nl()
    d.add(f"POS ID {r.randint(100000, 999999)}   Verify on FBR Tax Asaan app").nl()
    return d


def inv_purchase(r):
    """A purchase invoice from the buyer's side, with further tax and the buyer named first."""
    d, seller, buyer = Doc(), r.choice(COMPANIES), r.choice(COMPANIES)
    d.add("Bill to: ").add(buyer, "BUYER").nl().add("Buyer NTN: ").add(ntn(r), "BUYER_NTN").nl(2)
    d.add("From: ").add(seller, "ISSUER").nl().add("NTN ").add(ntn(r), "ISSUER_NTN").add("  STRN ").add(strn(r), "STRN").nl()
    d.add("Invoice date ").add(date(r), "DATE").nl(2)
    rows = lines(r, r.randint(1, 5))
    excl, rate, st, tot = totals(r, rows)
    further = round(excl * 0.04) if r.random() < 0.4 else 0
    d.add(pad("Taxable value", 30)); money(d, r, excl, "VALUE_EXCL"); d.nl()
    d.add(pad("Sales tax", 30)); money(d, r, st, "SALES_TAX"); d.nl()
    if further:
        d.add(pad("Further tax @ 4%", 30) + amt(r, further)).nl()
    d.add(pad("Grand total", 30)); money(d, r, tot + further, "TOTAL"); d.nl()
    return d


LAYOUTS = [inv_standard, inv_columns, inv_receipt, inv_purchase]
TEST = {"inv_purchase"}
VAL = {"inv_receipt"}
