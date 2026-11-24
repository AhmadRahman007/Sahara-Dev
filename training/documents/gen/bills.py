"""Monthly bills and the token tax receipt. Electricity (income tax u/s 235), phone / internet (advance tax u/s 236),
vehicle token tax (income tax u/s 234). Fields: company (ISSUER), bill month (PERIOD), consumer / account / vehicle
number (REF), bill amount (AMOUNT), income tax (TAX). Distractors: GST, FED, electricity duty, TV fee, fuel price
adjustment, arrears, units, the amount after the due date."""
from __future__ import annotations

from .common import Doc, amt, cnic, date, month_label, pad, sep

DISCOS = ["IESCO", "LESCO", "K-Electric", "MEPCO", "FESCO", "GEPCO", "PESCO", "HESCO", "QESCO",
          "Islamabad Electric Supply Company", "Lahore Electric Supply Company"]
TELCOS = ["Jazz", "Zong", "Telenor", "Ufone", "PTCL", "Nayatel", "StormFiber", "Wateen", "Worldcall", "PTCL Flash Fiber"]


# ------------------------------------------------------------------------------------------------------------
# Electricity
# ------------------------------------------------------------------------------------------------------------
def elec_numbers(r):
    units = r.randint(80, 1800)
    energy = round(units * r.uniform(30, 62))
    gst = round(energy * 0.18)
    ed = round(energy * 0.015)
    fpa = r.randrange(0, 4000)
    tvfee = 35
    tax = round(energy * 0.075) if energy > 25000 else r.choice([0, 0, round(energy * 0.075)])
    total = energy + gst + ed + fpa + tvfee + tax
    return dict(units=units, energy=energy, gst=gst, ed=ed, fpa=fpa, tv=tvfee, tax=tax, total=total,
                late=round(total * 1.1), arrears=r.choice([0, 0, r.randrange(100, 20000)]))


def ref_no(r):
    return f"{r.randint(10, 99)} {r.randint(10000, 99999)} {r.randint(1000000, 9999999)} {r.choice(['U', 'R', ''])}".strip()


def elec_wapda(r):
    """The WAPDA-style bill used by IESCO / LESCO / MEPCO and the others: charges in a column on the right."""
    d, n = Doc(), elec_numbers(r)
    d.add(r.choice(DISCOS[:9] + DISCOS[9:]), "ISSUER").nl().add("ELECTRICITY CONSUMER BILL").nl()
    d.add("REFERENCE NO" + sep(r)).add(ref_no(r), "REF").nl()
    d.add("BILL MONTH" + sep(r)).add(month_label(r), "PERIOD").add(f"    READING DATE {date(r)}    DUE DATE {date(r)}").nl()
    d.add(f"UNITS CONSUMED{sep(r)}{n['units']}").nl(2)
    for k, v in [("COST OF ELECTRICITY", n["energy"]), ("FUEL PRICE ADJUSTMENT", n["fpa"]), ("ELECTRICITY DUTY", n["ed"]),
                 ("TV FEE", n["tv"]), ("GST", n["gst"])]:
        d.add(pad(k, 28) + amt(r, v)).nl()
    d.add(pad(r.choice(["INCOME TAX", "Income Tax", "INC. TAX"]), 28)).add(amt(r, n["tax"]), "TAX").nl()
    if n["arrears"]:
        d.add(pad("ARREAR/AGE", 28) + amt(r, n["arrears"])).nl()
    d.add(pad("PAYABLE WITHIN DUE DATE", 28)).add(amt(r, n["total"]), "AMOUNT").nl()
    d.add(pad("L.P.SURCHARGE", 28) + amt(r, n["late"] - n["total"])).nl()
    d.add(pad("PAYABLE AFTER DUE DATE", 28) + amt(r, n["late"])).nl()
    return d


def elec_ke(r):
    """K-Electric style: account number, a summary box and the tax lines listed separately."""
    d, n = Doc(), elec_numbers(r)
    d.add("K-Electric", "ISSUER").nl().add("Your Electricity Bill").nl()
    d.add("Account No." + sep(r)).add(f"0400{r.randint(10**7, 10**8 - 1)}", "REF").nl()
    d.add("Bill Month" + sep(r)).add(month_label(r), "PERIOD").nl()
    d.add(f"Contract No. {r.randint(10**8, 10**9 - 1)}   Tariff A-1(a)   Units {n['units']}").nl(2)
    d.add("Government Taxes and Duties").nl()
    d.add(pad("  Sales Tax", 26) + amt(r, n["gst"])).nl()
    d.add(pad("  Income Tax", 26)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("  Electricity Duty", 26) + amt(r, n["ed"])).nl()
    d.add(pad("  PTV Fee", 26) + amt(r, n["tv"])).nl()
    d.add(pad("Energy Charges", 28) + amt(r, n["energy"])).nl()
    d.add(pad("Amount Payable", 28)).add(amt(r, n["total"]), "AMOUNT").nl()
    d.add(pad("Late Payment Amount", 28) + amt(r, n["late"])).nl()
    return d


def elec_online(r):
    """The e-bill / app summary: one line per figure."""
    d, n = Doc(), elec_numbers(r)
    d.add(r.choice(DISCOS), "ISSUER").add(" e-Bill").nl()
    d.add("Consumer ID: ").add(f"{r.randint(10**9, 10**10 - 1)}", "REF").nl()
    d.add("Billing month: ").add(month_label(r), "PERIOD").nl()
    d.add(f"Units: {n['units']} kWh").nl()
    d.add("Current bill: ").add(amt(r, n["total"]), "AMOUNT").nl()
    d.add("Of which income tax: ").add(amt(r, n["tax"]), "TAX").add(f", GST: {amt(r, n['gst'])}").nl()
    d.add(f"Due date: {date(r)}   After due date: {amt(r, n['late'])}").nl()
    return d


# ------------------------------------------------------------------------------------------------------------
# Phone and internet
# ------------------------------------------------------------------------------------------------------------
def phone_numbers(r):
    charges = r.randrange(600, 25_000)
    st = round(charges * r.choice([0.15, 0.195]))
    tax = round(charges * 0.15)
    prev = r.choice([0, 0, r.randrange(100, 8000)])
    return dict(charges=charges, st=st, tax=tax, total=charges + st + tax, prev=prev)


def phone_postpaid(r):
    d, n = Doc(), phone_numbers(r)
    d.add(r.choice(TELCOS[:5]), "ISSUER").add(r.choice([" Postpaid", ""])).nl().add("MONTHLY BILL").nl()
    d.add("Mobile No." + sep(r)).add(f"03{r.randint(0, 4)}{r.randint(0, 9)}-{r.randint(1000000, 9999999)}", "REF").nl()
    d.add("Bill Period" + sep(r)).add(month_label(r), "PERIOD").nl()
    d.add(f"Customer ID{sep(r)}{r.randint(10**6, 10**7 - 1)}").nl(2)
    d.add(pad("Previous balance", 30) + amt(r, n["prev"])).nl()
    d.add(pad("Current charges", 30) + amt(r, n["charges"])).nl()
    d.add(pad(r.choice(["Sales Tax", "FED / Sales Tax"]), 30) + amt(r, n["st"])).nl()
    d.add(pad(r.choice(["Withholding Tax", "Advance Income Tax", "W.H.T u/s 236"]), 30)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("Total amount due", 30)).add(amt(r, n["total"] + n["prev"]), "AMOUNT").nl()
    d.add(f"Due date {date(r)}").nl()
    return d


def phone_broadband(r):
    d, n = Doc(), phone_numbers(r)
    d.add(r.choice(TELCOS[4:]), "ISSUER").nl().add("Invoice").nl()
    d.add("Account Number: ").add(f"{r.randint(10**7, 10**9)}", "REF").nl()
    d.add("Invoice Month: ").add(month_label(r), "PERIOD").nl()
    d.add(f"Package: {r.choice(['Fiber 50 Mbps', 'Home 20 Mbps', 'Flash Fiber 100 Mbps'])}").nl(2)
    d.add(pad("Monthly charges", 26) + amt(r, n["charges"])).nl()
    d.add(pad("Sales Tax 19.5%", 26) + amt(r, n["st"])).nl()
    d.add(pad("Income Tax 15%", 26)).add(amt(r, n["tax"]), "TAX").nl()
    d.add(pad("Total Payable", 26)).add(amt(r, n["total"]), "AMOUNT").nl()
    return d


def phone_annual_cert(r):
    """The yearly tax certificate a telco issues on request (all months together)."""
    d = Doc()
    d.add(r.choice(TELCOS), "ISSUER").nl().add(r.choice(["ANNUAL TAX CERTIFICATE", "Certificate of Advance Tax Collected u/s 236"])).nl(2)
    d.add(f"Subscriber CNIC: {cnic(r)}").nl()
    d.add("Number: ").add(f"03{r.randint(0, 4)}{r.randint(0, 9)}{r.randint(1000000, 9999999)}", "REF").nl()
    d.add("Period: ").add(r.choice(["July 2025 to June 2026", "01-07-2025 to 30-06-2026"]), "PERIOD").nl()
    total = r.randrange(5_000, 150_000)
    d.add("Total billed amount: ").add(amt(r, total), "AMOUNT").nl()
    d.add("Total advance tax collected: ").add(amt(r, round(total * 0.13)), "TAX").nl()
    return d


def phone_tax_letter(r):
    """A letter from the operator confirming the advance tax collected on a connection."""
    d = Doc()
    total = r.randrange(3_000, 120_000)
    d.add(r.choice(TELCOS), "ISSUER").add(r.choice([" Customer Services", " Billing Department", ""])).nl(2)
    d.add("To whom it may concern").nl(2)
    d.add("We confirm that advance income tax of Rs. ").add(amt(r, round(total * 0.15)), "TAX")
    d.add(" under section 236 was collected on the connection ")
    d.add(f"03{r.randint(0, 4)}{r.randint(0, 9)}{r.randint(1000000, 9999999)}", "REF")
    d.add(" during ").add(r.choice(["July 2025 to June 2026", "the tax year 2026", "01-07-2025 to 30-06-2026"]), "PERIOD")
    d.add(", on usage of Rs. ").add(amt(r, total), "AMOUNT").add(". The subscriber may claim it in their income tax return.").nl()
    return d


def elec_tax_certificate(r):
    """The yearly certificate of income tax collected through electricity bills (issued on request)."""
    d = Doc()
    d.add(r.choice(DISCOS), "ISSUER").nl().add(r.choice(["CERTIFICATE OF INCOME TAX COLLECTED", "Income Tax Certificate u/s 235"])).nl(2)
    d.add(f"Consumer name: as per record   CNIC {cnic(r)}").nl()
    d.add("Reference No: ").add(ref_no(r), "REF").nl()
    d.add("Period: ").add(r.choice(["July 2025 to June 2026", "01-07-2025 to 30-06-2026"]), "PERIOD").nl(2)
    d.add(pad("Month", 12) + pad("Bill", 12) + "Income tax").nl()
    tb = tt = 0
    for m in ["JUL-25", "AUG-25", "SEP-25", "OCT-25", "NOV-25", "DEC-25", "JAN-26", "FEB-26", "MAR-26", "APR-26", "MAY-26", "JUN-26"]:
        b = r.randrange(2_000, 90_000)
        t = round(b * 0.07)
        tb, tt = tb + b, tt + t
        d.add(pad(m, 12) + pad(amt(r, b), 12) + amt(r, t)).nl()
    d.add(pad("Total", 12)).add(amt(r, tb), "AMOUNT").add("  ").add(amt(r, tt), "TAX").nl()
    return d


# ------------------------------------------------------------------------------------------------------------
# Vehicle token tax
# ------------------------------------------------------------------------------------------------------------
def vehicle_no(r):
    return r.choice([f"{r.choice(['LEA', 'LEB', 'LEC', 'ICT', 'RIK', 'BKA', 'AEB', 'KHI'])}-{r.randint(1, 9999)}",
                     f"{r.choice(['LE', 'IDM', 'ABC', 'RL'])}-{r.randint(10, 26)}-{r.randint(1, 9999)}"])


def token_receipt(r):
    d = Doc()
    token = r.choice([1500, 2000, 4000, 5000, 7500, 10000, 15000])
    it = r.choice([800, 1500, 3000, 5000, 7500, 10000, 15000])
    prof = r.choice([0, 200, 500])
    d.add(r.choice(["Excise, Taxation & Narcotics Control Department", "Islamabad Excise & Taxation Department",
                    "Excise & Taxation Department Sindh"]), "ISSUER").nl()
    d.add("MOTOR VEHICLE TOKEN TAX RECEIPT").nl(2)
    d.add("Registration No" + sep(r)).add(vehicle_no(r), "REF").nl()
    d.add(f"Engine capacity{sep(r)}{r.choice([660, 800, 1000, 1300, 1500, 1800, 2400])} cc").nl()
    d.add(f"Owner CNIC{sep(r)}{cnic(r)}").nl()
    d.add("Payment date" + sep(r)).add(date(r), "DATE").nl()
    d.add(pad("Token Tax", 30) + amt(r, token)).nl()
    d.add(pad(r.choice(["Income Tax (u/s 234)", "Income Tax", "Advance Income Tax"]), 30)).add(amt(r, it), "TAX").nl()
    if prof:
        d.add(pad("Professional Tax", 30) + amt(r, prof)).nl()
    d.add(pad("Total", 30)).add(amt(r, token + it + prof), "AMOUNT").nl()
    return d


def token_eapp(r):
    d = Doc()
    it = r.choice([1500, 3000, 5000, 10000])
    token = r.choice([2000, 5000, 7500])
    d.add(r.choice(["e-Pay Punjab", "ICT Excise e-Pay", "Sindh Excise ePay"]), "ISSUER").add(" - Vehicle Tax Paid").nl()
    d.add("Vehicle: ").add(vehicle_no(r), "REF").nl()
    d.add("Paid on: ").add(date(r), "DATE").nl()
    d.add(f"Token tax {amt(r, token)} + Income tax ").add(amt(r, it), "TAX").add(" = ").add(amt(r, token + it), "AMOUNT").nl()
    d.add(f"PSID {r.randint(10**14, 10**15 - 1)}").nl()
    return d


def token_sticker(r):
    """The paper token booklet entry: amounts in a row."""
    d = Doc()
    it, token = r.choice([1500, 3000, 5000]), r.choice([1500, 2000, 4000])
    d.add("EXCISE & TAXATION", "ISSUER").nl().add(f"TOKEN FOR THE YEAR 2025-26").nl()
    d.add(pad("Reg. No.", 14) + pad("Token", 10) + pad("I.Tax", 10) + "Total").nl()
    d.add(pad("", 0)).add(vehicle_no(r), "REF").add("    " + pad(amt(r, token), 10)).add(amt(r, it), "TAX")
    d.add("    ").add(amt(r, token + it), "AMOUNT").nl()
    d.add("Date ").add(date(r), "DATE").nl()
    return d


ELECTRICITY = ("electricity_bill", [elec_wapda, elec_ke, elec_tax_certificate, elec_online], {"elec_online"}, set())
PHONE = ("phone_bill", [phone_postpaid, phone_broadband, phone_tax_letter, phone_annual_cert], {"phone_annual_cert"}, set())
TOKEN = ("token_tax_receipt", [token_receipt, token_eapp, token_sticker], {"token_sticker"}, set())
