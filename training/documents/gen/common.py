"""Shared pieces for every document generator: the text builder, number and date styles, names and companies."""
from __future__ import annotations

import random
import re

# ------------------------------------------------------------------------------------------------------------
# Labels. Generic across document types; the document type says what each one means in the app
# (ISSUER is the employer on a salary certificate, the bank on a bank certificate, the seller on an invoice).
# ------------------------------------------------------------------------------------------------------------
LABELS = [
    "ISSUER", "ISSUER_NTN", "BUYER", "BUYER_NTN", "STRN", "PERIOD", "DATE", "SECTION", "ACCOUNT", "REF", "TAX_YEAR",
    "GROSS", "BASIC", "MEDICAL", "TAX", "PROFIT", "ZAKAT", "OPENING", "CLOSING", "AMOUNT", "VALUE_EXCL", "SALES_TAX",
    "TOTAL", "NET_ASSETS",
]
AMOUNT_LABELS = {"GROSS", "BASIC", "MEDICAL", "TAX", "PROFIT", "ZAKAT", "OPENING", "CLOSING", "AMOUNT", "VALUE_EXCL",
                 "SALES_TAX", "TOTAL", "NET_ASSETS"}


class Doc:
    """Builds a document's text and remembers where each labelled value is."""

    def __init__(self):
        self.text = ""
        self.spans: list[dict] = []

    def add(self, s: str, label: str | None = None) -> "Doc":
        if label:
            assert label in LABELS, label
            self.spans.append({"start": len(self.text), "end": len(self.text) + len(s), "label": label})
        self.text += s
        return self

    def nl(self, n: int = 1) -> "Doc":
        self.text += "\n" * n
        return self

    def kv(self, r, key: str, value: str, label: str | None = None) -> "Doc":
        return self.add(key + sep(r)).add(value, label).nl()


STYLE = [0.0]  # number style of the document being generated (set per document)


def amt(r: random.Random, n: int) -> str:
    """A number the way this document prints numbers (the span covers only the number)."""
    style = STYLE[0] if r.random() < 0.9 else r.random()
    if style < 0.55:
        return f"{n:,}"
    if style < 0.75:
        return f"{n:,}.00"
    if style < 0.9:
        return str(n)
    return f"{n:,.2f}"


def money(d: Doc, r: random.Random, n: int, label: str | None, prefix_ok: bool = True) -> Doc:
    pre = r.choice(["", "", "Rs. ", "Rs ", "PKR ", "Rs."]) if prefix_ok else ""
    post = r.choice(["", "", "", "/-"])
    return d.add(pre).add(amt(r, n), label).add(post)


def sep(r):
    return r.choice([": ", " : ", "  ", " - ", ":\t", "\t", "   "])


def pad(s: str, w: int) -> str:
    return s + " " * max(2, w - len(s))


def ntn(r):
    n = str(r.randint(1000000, 9999999))
    return r.choice([n, f"{n[:6]}-{n[6]}", f"{n}-{r.randint(0, 9)}"])


def strn(r):
    return "".join(str(r.randint(0, 9)) for _ in range(13)) if r.random() < 0.6 else \
        f"{r.randint(10, 99)}-{r.randint(10, 99)}-{r.randint(1000, 9999)}-{r.randint(100, 999)}-{r.randint(10, 99)}"


def cnic(r):
    return f"{r.randint(10000, 99999)}-{r.randint(1000000, 9999999)}-{r.randint(1, 9)}"


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December"]


def tax_year_month(r):
    """A month inside tax year 2026 (July 2025 - June 2026) as (month 1-12, year)."""
    i = r.randrange(12)
    return (7 + i, 2025) if i < 6 else (i - 5, 2026)


def date(r, month=None, year=None):
    m, y = (month, year) if month else tax_year_month(r)
    d = r.randint(1, 28)
    return r.choice([f"{d:02d}-{m:02d}-{y}", f"{d:02d}/{m:02d}/{y}", f"{d:02d}.{m:02d}.{y}",
                     f"{d} {MONTHS[m - 1][:3]} {y}", f"{MONTHS[m - 1]} {d}, {y}", f"{d:02d}-{MONTHS[m - 1][:3].upper()}-{str(y)[2:]}"])


def month_label(r, month=None, year=None):
    m, y = (month, year) if month else tax_year_month(r)
    return r.choice([f"{MONTHS[m - 1][:3].upper()} {str(y)[2:]}", f"{MONTHS[m - 1][:3].upper()}-{y}", f"{MONTHS[m - 1]} {y}",
                     f"{MONTHS[m - 1][:3]}-{str(y)[2:]}", f"{m:02d}/{y}"])


def period(r):
    return r.choice(["01-07-2025 to 30-06-2026", "01/07/2025 - 30/06/2026", "July 01, 2025 to June 30, 2026",
                     "1st July 2025 to 30th June 2026", "Jul-2025 to Jun-2026", "01.07.2025 - 30.06.2026",
                     "July 2025 to June 2026"])


def tax_year(r):
    return r.choice(["2026", "Tax Year 2026", "TY 2026", "2025-26", "2025-2026"])


def account_no(r):
    return r.choice(["".join(str(r.randint(0, 9)) for _ in range(14)),
                     f"{r.randint(1000, 9999)}-{r.randint(1000000, 9999999)}-{r.randint(10, 99)}",
                     f"0{r.randint(100, 999)}{r.randint(1000000, 9999999)}{r.randint(100, 999)}"])


def iban(r, bank):
    code = re.sub(r"[^A-Z]", "", bank.upper())[:4].ljust(4, "X")
    digits = "".join(str(r.randint(0, 9)) for _ in range(16))
    return r.choice([f"PK{r.randint(10, 99)}{code}{digits}",
                     f"PK{r.randint(10, 99)} {code} {' '.join(digits[i:i + 4] for i in range(0, 16, 4))}"])


def maybe_upper(r, s, p=0.25):
    return s.upper() if r.random() < p else s


NAMES = ["Muhammad Ali Khan", "Ahmed Raza", "Ayesha Siddiqui", "Fatima Noor", "Usman Tariq", "Hamza Iqbal", "Sana Malik",
         "Bilal Ahmed", "Zainab Hussain", "Omar Farooq", "Hira Shah", "Ali Hassan", "Maria Butt", "Saad Qureshi",
         "Nimra Akhtar", "Kashif Mehmood", "Rabia Aslam", "Fahad Chaudhry", "Talha Javed", "Amna Riaz"]
EMPLOYERS = ["Systems Limited", "NetSol Technologies Ltd", "Engro Fertilizers Limited", "Pakistan Telecommunication Company Ltd",
             "Nestle Pakistan Ltd", "Unilever Pakistan Limited", "Arbisoft (Pvt) Ltd", "10Pearls Pakistan (Pvt) Ltd",
             "Fauji Fertilizer Company Limited", "COMSATS University Islamabad", "Interloop Limited", "Dawlance (Pvt) Ltd",
             "TPL Trakker Limited", "Techlogix Pakistan (Pvt) Ltd", "Al Ghazi Tractors Ltd", "Lucky Cement Limited",
             "Packages Limited", "Shifa International Hospitals Ltd", "Pakistan State Oil Company Ltd",
             "Atlas Honda Limited", "Contour Software (Pvt) Ltd", "National Highway Authority", "Bahria University"]
BANKS = ["Habib Bank Limited", "HBL", "MCB Bank Limited", "United Bank Limited", "UBL", "Allied Bank Limited",
         "Meezan Bank Limited", "Bank Alfalah Limited", "Faysal Bank Limited", "BankIslami Pakistan Limited",
         "JS Bank Limited", "Standard Chartered Bank (Pakistan) Ltd", "National Bank of Pakistan", "The Bank of Punjab",
         "Askari Bank Limited", "Habib Metropolitan Bank", "Dubai Islamic Bank Pakistan Ltd", "Soneri Bank Limited",
         "Bank Al Habib Limited"]
COMPANIES = ["Al Hamd Traders", "Rehman Enterprises", "Star Builders (Pvt) Ltd", "Crescent Steel & Allied Products Ltd",
             "Pak Arab Refinery", "Noor Textile Mills", "City Electronics", "Bismillah Traders", "Faisal Movers",
             "Sapphire Fibres Ltd", "Khan Brothers Construction", "Prime Solutions (SMC-Pvt) Ltd", "Zeeshan Printing Press",
             "Madina Cash & Carry", "Indus Motor Company Ltd", "Hashoo Group", "Shan Foods (Pvt) Ltd", "Metro Pakistan",
             "Gul Ahmed Textile Mills", "Bestway Cement Limited"]
DESIGNATIONS = ["Software Engineer", "Senior Manager", "Assistant Professor", "Accountant", "Lecturer", "Team Lead",
                "Executive Officer", "Deputy Director", "Data Analyst", "HR Officer", "Associate", "Principal Engineer"]
CITIES = ["Islamabad", "Lahore", "Karachi", "Rawalpindi", "Peshawar", "Faisalabad", "Multan"]


def address(r):
    return r.choice([f"Plot {r.randint(1, 300)}, Sector I-{r.randint(8, 10)}, Islamabad",
                     f"{r.randint(1, 99)}-{r.choice('ABCDE')}, Gulberg III, Lahore",
                     f"Office {r.randint(1, 40)}, Blue Area, Islamabad", f"Shahrah-e-Faisal, Karachi",
                     f"House {r.randint(1, 500)}, Street {r.randint(1, 60)}, {r.choice(CITIES)}"])
