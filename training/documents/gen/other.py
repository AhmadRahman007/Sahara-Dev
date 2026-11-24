"""Documents with no fields to read: kept as proof (rent agreement, property transfer deed), and documents that
are not for the tax return at all (so the document-type model can say "I don't recognise this")."""
from __future__ import annotations

from .common import CITIES, COMPANIES, NAMES, Doc, address, amt, cnic, date, pad

LOREM = ["The parties agree to the terms set out below.", "This agreement shall be governed by the laws of Pakistan.",
         "Any dispute shall be referred to arbitration.", "Witnesses have signed in the presence of both parties.",
         "The tenant shall not sublet the premises without written consent.", "Electricity and gas bills are payable by the tenant."]


def rent_agreement(r):
    d = Doc()
    d.add(r.choice(["RENT AGREEMENT", "TENANCY AGREEMENT", "Lease Deed"])).nl(2)
    d.add(f"This agreement is made at {r.choice(CITIES)} on {date(r)} between {r.choice(NAMES)} (CNIC {cnic(r)}), the landlord, "
          f"and {r.choice(NAMES)} (CNIC {cnic(r)}), the tenant, for the premises at {address(r)}.").nl(2)
    d.add(f"1. Monthly rent: Rs. {amt(r, r.randrange(20_000, 400_000, 1000))}, payable by the 5th of each month.").nl()
    d.add(f"2. Security deposit: Rs. {amt(r, r.randrange(50_000, 1_000_000, 5000))}.").nl()
    d.add(f"3. Period: {r.choice([11, 12, 24, 36])} months from {date(r)}.").nl()
    for s in r.sample(LOREM, 3):
        d.add(f"{r.randint(4, 9)}. {s}").nl()
    d.add("Landlord ____________    Tenant ____________").nl()
    return d


def property_deed(r):
    d = Doc()
    d.add(r.choice(["SALE DEED", "TRANSFER DEED", "Registry - Sale of Immovable Property", "Allotment Letter"])).nl(2)
    d.add(f"Plot / House No. {r.randint(1, 999)}, {r.choice(['Sector', 'Block', 'Phase'])} {r.choice('ABCDEFG')}-{r.randint(1, 12)}, "
          f"{r.choice(['DHA', 'Bahria Town', 'Gulberg', 'G-11', 'Model Town'])}, {r.choice(CITIES)}").nl()
    d.add(f"Area: {r.choice([5, 7, 10, 20])} Marla / {r.choice([1, 2])} Kanal").nl()
    d.add(f"Seller: {r.choice(NAMES)}  CNIC {cnic(r)}").nl()
    d.add(f"Purchaser: {r.choice(NAMES)}  CNIC {cnic(r)}").nl()
    d.add(f"Sale consideration: Rs. {amt(r, r.randrange(2_000_000, 90_000_000, 100_000))}").nl()
    d.add(f"Registered before the Sub-Registrar, {r.choice(CITIES)}, on {date(r)} as document no. {r.randint(100, 99999)}.").nl()
    return d


def not_tax(r):
    """Something people upload by mistake: a CV, a letter, a menu, a delivery note, a medical bill."""
    d = Doc()
    kind = r.randrange(5)
    if kind == 0:
        d.add(r.choice(NAMES)).nl().add("CURRICULUM VITAE").nl().add("Education: BS Computer Science").nl()
        d.add(f"Experience: {r.randint(1, 12)} years at {r.choice(COMPANIES)}").nl().add("Skills: Python, SQL, Excel").nl()
    elif kind == 1:
        d.add(f"{date(r)}").nl(2).add("Dear Sir,").nl().add(r.choice([
            "I am writing to request leave for three days due to a family wedding.",
            "Please find attached the minutes of the last meeting.",
            "We are pleased to invite you to our annual dinner."])).nl(2).add("Regards").nl()
    elif kind == 2:
        d.add(r.choice(["CAFE ALIZEH", "BBQ TONITE", "KABABJEES"])).nl()
        for item in r.sample(["Chicken Karahi", "Seekh Kabab", "Naan", "Raita", "Biryani", "Chai"], 4):
            d.add(pad(item, 24) + amt(r, r.randrange(100, 2500, 10))).nl()
    elif kind == 3:
        d.add("DELIVERY CHALLAN").nl().add(f"DC No. {r.randint(100, 9999)}   Date {date(r)}").nl()
        d.add(f"Delivered to: {r.choice(COMPANIES)}").nl().add(f"{r.randint(1, 200)} cartons, received in good condition").nl()
    else:
        d.add(r.choice(["SHIFA INTERNATIONAL HOSPITAL", "AGA KHAN UNIVERSITY HOSPITAL", "CHUGHTAI LAB"])).nl()
        d.add(f"Patient MR# {r.randint(10**5, 10**7)}").nl().add(f"Consultation {amt(r, r.randrange(1000, 8000))}").nl()
        d.add(f"Tests {amt(r, r.randrange(1000, 30000))}").nl()
    return d


def notice_letter(r):
    """A general letter on bank / company letterhead that isn't a certificate."""
    d = Doc()
    d.add(r.choice(COMPANIES)).nl().add(f"Ref: HR/{r.randint(100, 999)}/{r.randint(2025, 2026)}   {date(r)}").nl(2)
    d.add(r.choice(["EXPERIENCE CERTIFICATE", "APPOINTMENT LETTER", "NO OBJECTION CERTIFICATE"])).nl(2)
    d.add(f"This is to certify that {r.choice(NAMES)} has worked with us as {r.choice(['Engineer', 'Officer', 'Manager'])} "
          f"from {date(r)}. We wish them the best.").nl()
    return d


def other_letters(r):
    """Letters and forms people upload by mistake, some of which mention certificates, banks or tax."""
    d = Doc()
    kind = r.randrange(6)
    head = r.choice(COMPANIES + ["COMSATS University Islamabad", "Habib Bank Limited", "NADRA", "Passport Office"])
    d.add(head).nl().add(f"{date(r)}").nl(2)
    if kind == 0:
        d.add("ADMISSION OFFER").nl().add(f"We are pleased to offer {r.choice(NAMES)} admission to the BS programme for Fall 2026.").nl()
    elif kind == 1:
        d.add("ACCOUNT OPENING CONFIRMATION").nl().add("Welcome! Your account has been opened. Your debit card will be delivered in 7 days.").nl()
    elif kind == 2:
        d.add("CHARACTER CERTIFICATE").nl().add(f"Certified that {r.choice(NAMES)} bears a good moral character to the best of our knowledge.").nl()
    elif kind == 3:
        d.add("SALARY INCREMENT LETTER").nl().add(f"Your salary will increase by {r.randint(5, 30)}% from next month, subject to tax as applicable.").nl()
    elif kind == 4:
        d.add("DOMICILE CERTIFICATE").nl().add(f"Certified that {r.choice(NAMES)} is a permanent resident of {r.choice(CITIES)} District.").nl()
    else:
        d.add("FEE REFUND NOTICE").nl().add(f"A refund of Rs. {amt(r, r.randrange(5000, 90000))} will be credited to your account.").nl()
    d.add(f"Ref no. {r.randint(1000, 99999)}").nl()
    return d


RENT = ("rent_agreement", [rent_agreement], set(), set())
DEED = ("property_deed", [property_deed], set(), set())
OTHER = ("other", [not_tax, other_letters, notice_letter], {"notice_letter"}, set())
