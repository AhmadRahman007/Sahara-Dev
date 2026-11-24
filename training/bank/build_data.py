"""
Training data for M2, the bank statement line classifier.

    python build_data.py

A user uploads a bank statement; every line has a narration ("PROFIT CREDITED FOR MAR-26"), a direction
(credit CR or debit DR) and an amount. SAHARA needs to know what each line is so it can fill the return:

    salary           pay from an employer                            -> salary (checked against the certificate)
    bank_profit      profit / interest on a savings or term deposit   -> profit on debt, 151 (500312)
    wht_profit       tax the bank deducted on that profit             -> tax already paid, 151(1)(b)
    zakat            zakat deducted by the bank                       -> Zakat allowance u/s 60
    electricity      electricity bill (IESCO, LESCO, K-Electric ...)  -> tax collected u/s 235
    phone_internet   mobile / internet bill or top-up                 -> tax collected u/s 236
    utility_other    gas, water and other bills                       -> household expenses
    rent_received    rent coming in from a tenant                     -> property income, 155
    rent_paid        rent the user pays                               -> household expenses
    education        school / university fee                          -> education expense, 60D check
    insurance        life / health insurance, pension fund            -> credits 62A / 63 check
    donation         charity / donation                               -> credit 61 check
    foreign_income   foreign remittance, freelance payout             -> freelancer / export income check
    transfer         money moved to or from a person or own account   -> ignored (not income)
    cash             ATM / cash withdrawal or deposit                 -> ignored
    spending         card and online shopping, fuel, food             -> household expenses
    bank_charges     fees, SMS charges, excise duty on fees           -> ignored
    loan             loan or car / house finance instalment           -> wealth statement (liabilities)

Narrations are generated from templates written in the style of Pakistani bank statements (HBL, Meezan, UBL,
MCB, Allied, Bank Alfalah, Faysal, Easypaisa / JazzCash), with random names, companies, months, references,
casing and abbreviations. Each template is a "family"; families are split between train, val and a synthetic
test, so a model can't pass the test by remembering a template it was trained on.

The hand-written test set (test_handwritten.py) is written separately and never used for training.

Writes data/train.jsonl, data/val.jsonl, data/test_synthetic.jsonl, each line {"text", "dir", "label", "family"}.
The model input is  f"{dir} {text}".
"""
from __future__ import annotations

import collections
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEED = 7
PER_FAMILY = 60  # lines generated per template family

LABELS = ["salary", "bank_profit", "wht_profit", "zakat", "electricity", "phone_internet", "utility_other",
          "rent_received", "rent_paid", "education", "insurance", "donation", "foreign_income", "transfer",
          "cash", "spending", "bank_charges", "loan"]

# ------------------------------------------------------------------------------------------------------------
# Fillers
# ------------------------------------------------------------------------------------------------------------
NAMES = ["MUHAMMAD ALI", "AHMED RAZA", "AYESHA KHAN", "FATIMA NOOR", "USMAN TARIQ", "HAMZA IQBAL", "SANA MALIK",
         "BILAL AHMED", "ZAINAB HUSSAIN", "OMAR FAROOQ", "HIRA SHAH", "ALI HASSAN", "MARIA BUTT", "SAAD QURESHI",
         "NIMRA AKHTAR", "FAHAD CHAUDHRY", "RABIA ASLAM", "KASHIF MEHMOOD", "AMNA RIAZ", "TALHA JAVED",
         "M ASIF", "SYED IMRAN", "RANA NADEEM", "MALIK SHAHID", "KHALID PERVAIZ"]
COMPANIES = ["SYSTEMS LTD", "NETSOL TECHNOLOGIES", "ENGRO FERTILIZERS", "PTCL", "NESTLE PAKISTAN",
             "UNILEVER PAK", "HABIB METRO", "PSO", "OGDCL", "K-ELECTRIC LTD", "JAZZ PMCL", "TPL CORP",
             "ARBISOFT", "10PEARLS", "FAUJI FOUNDATION", "COMSATS UNIVERSITY", "PIA CORP", "DAWLANCE",
             "INTERLOOP LTD", "GOVT OF PUNJAB", "FBR", "ABC TRADERS", "AL HAMD ENTERPRISES", "TECHNOVA PVT LTD"]
BANKS = ["HBL", "MCB", "UBL", "ABL", "MEEZAN", "BAFL", "FAYSAL", "BANK ISLAMI", "JS BANK", "SCB", "NBP", "BOP"]
CITIES = ["ISB", "RWP", "LHR", "KHI", "PSH", "MUL", "FSD", "ISLAMABAD", "LAHORE", "KARACHI"]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
SHOPS = ["DARAZ", "FOODPANDA", "IMTIAZ SUPER MARKET", "CARREFOUR", "METRO CASH CARRY", "KHAADI", "SAPPHIRE",
         "GUL AHMED", "SHELL", "PSO", "TOTAL PARCO", "ATTOCK PETROLEUM", "KFC", "MCDONALDS", "CHASE UP",
         "AL FATAH", "NETFLIX.COM", "SPOTIFY", "AMAZON WEB SERVICES", "CAREEM", "INDRIVE", "BAGALLERY",
         "J. DOT", "OUTFITTERS", "HYPERSTAR", "CHEEZIOUS", "SAVEMART", "GOOGLE *YOUTUBE", "STEAM GAMES"]
SCHOOLS = ["BEACONHOUSE", "ROOTS MILLENNIUM", "THE CITY SCHOOL", "LACAS", "FROEBELS", "HEADSTART",
           "COMSATS", "NUST", "FAST NUCES", "LUMS", "IQRA UNIVERSITY", "BAHRIA UNIVERSITY", "ALLAMA IQBAL OPEN UNI",
           "SPRINGFIELD SCHOOL", "DPS", "AITCHISON COLLEGE"]
INSURERS = ["STATE LIFE", "JUBILEE LIFE", "EFU LIFE", "ADAMJEE LIFE", "IGI LIFE", "TPL LIFE", "TAKAFUL PAK",
            "MEEZAN TAHAFFUZ", "AL MEEZAN PENSION FUND", "UBL RETIREMENT SAVINGS", "HBL PENSION FUND",
            "NAFA PENSION", "SALAAM TAKAFUL"]
CHARITIES = ["SHAUKAT KHANUM", "EDHI FOUNDATION", "SAYLANI WELFARE", "AKHUWAT", "INDUS HOSPITAL",
             "THE CITIZENS FOUNDATION", "ALKHIDMAT", "CHHIPA WELFARE", "SKMCH&RC", "JDC FOUNDATION",
             "LRBT", "PRIME MINISTER RELIEF FUND"]
DISCOS = ["IESCO", "LESCO", "K-ELECTRIC", "KE", "MEPCO", "FESCO", "GEPCO", "PESCO", "HESCO", "QESCO"]
TELCOS = ["JAZZ", "ZONG", "TELENOR", "UFONE", "PTCL", "NAYATEL", "STORMFIBER", "WORLDCALL", "WATEEN", "MOBILINK",
          "CYBERNET", "FIBERLINK"]
OTHER_UTIL = ["SNGPL", "SSGC", "SUI NORTHERN GAS", "SUI SOUTHERN GAS", "WASA", "CDA WATER", "KWSC",
              "LDA WATER", "BAHRIA TOWN MAINT", "DHA MAINTENANCE", "CANTT BOARD"]
FOREIGN = ["PAYONEER", "UPWORK ESCROW", "FIVERR", "WISE", "TRANSFERWISE", "WESTERN UNION", "MONEYGRAM",
           "REMITLY", "DEEL INC", "TOPTAL LLC", "STRIPE PAYMENTS", "XOOM", "RIA FINANCIAL", "PAYPAL"]
LENDERS = ["CAR IJARAH", "AUTO FINANCE", "HOUSE FINANCE", "MERA PAKISTAN MERA GHAR", "PERSONAL LOAN",
           "RUNNING FINANCE", "CREDIT CARD", "EASY MONTHLY INSTALMENT", "DIMINISHING MUSHARAKA", "BIKE LEASING"]
WALLETS = ["EASYPAISA", "JAZZCASH", "SADAPAY", "NAYAPAY", "UPAISA", "KONNECT"]


def ref(r):
    return str(r.randint(10 ** 5, 10 ** 12 - 1))[: r.choice([6, 8, 10, 12])]


def acc(r):
    return r.choice(["****", "XXXX", "**", "PK**", ""]) + str(r.randint(1000, 9999))


def mon(r):
    m, y = r.choice(MONTHS), r.choice(["25", "26", "2025", "2026"])
    return r.choice([f"{m}-{y}", f"{m} {y}", f"{m}{y[-2:]}", f"{MONTHS.index(m) + 1:02d}/{y}",
                     f"{m.title()}-{y}", m])


def date(r):
    return f"{r.randint(1, 28):02d}{r.choice(['/', '-', '.'])}{r.randint(1, 12):02d}"


SLOTS = {
    "NAME": lambda r: r.choice(NAMES), "CO": lambda r: r.choice(COMPANIES), "BANK": lambda r: r.choice(BANKS),
    "CITY": lambda r: r.choice(CITIES), "MON": mon, "DATE": date, "REF": ref, "ACC": acc,
    "SHOP": lambda r: r.choice(SHOPS), "SCHOOL": lambda r: r.choice(SCHOOLS),
    "INS": lambda r: r.choice(INSURERS), "CHAR": lambda r: r.choice(CHARITIES),
    "DISCO": lambda r: r.choice(DISCOS), "TEL": lambda r: r.choice(TELCOS), "UTIL": lambda r: r.choice(OTHER_UTIL),
    "FX": lambda r: r.choice(FOREIGN), "LEND": lambda r: r.choice(LENDERS), "WAL": lambda r: r.choice(WALLETS),
    "PCT": lambda r: r.choice(["15%", "20%", "30%", "35%", "40%"]), "CUR": lambda r: r.choice(["USD", "GBP", "EUR", "AED"]),
    "NUM": lambda r: str(r.randint(1, 99)),
}

# ------------------------------------------------------------------------------------------------------------
# Template families: label -> (direction, [templates]). Each template string is one family.
# ------------------------------------------------------------------------------------------------------------
T: dict[str, tuple[str, list[str]]] = {
    "salary": ("CR", [
        "SALARY CREDIT {MON} {CO}", "SAL {MON} FROM {CO}", "PAYROLL CREDIT {CO} REF {REF}",
        "IBFT SALARY {CO} {MON}", "{CO} SALARY FOR THE MONTH OF {MON}", "SALARY/{MON}/{CO}",
        "MONTHLY PAY {CO}", "PAY & ALLOWANCES {MON} {CO}", "SALARY TRANSFER FROM {CO} A/C {ACC}",
        "BULK CREDIT {CO} SAL {MON}", "Salary Disbursement {CO}", "INWARD IBFT {CO} SALARY {REF}",
        "STIPEND {MON} {CO}", "ARREARS OF PAY {CO}", "BONUS CREDIT {CO} {MON}", "GOVT SALARY AG OFFICE {CITY} {MON}",
    ]),
    "bank_profit": ("CR", [
        "PROFIT CREDITED FOR {MON}", "PROFIT PAID ON SAVINGS {ACC}", "INTEREST CREDIT {MON}",
        "PROFIT ON PLS SAVING A/C", "MONTHLY PROFIT {MON} {BANK}", "TDR PROFIT {REF}", "TERM DEPOSIT PROFIT {MON}",
        "PROFIT DISTRIBUTION {MON}", "Profit Credit - Savings Account", "INT PAID {MON}",
        "PROFIT ON KHALIS MUNAFA", "PROFIT ON TERM CERTIFICATE {REF}", "MUDARABA PROFIT {MON}",
        "NIT/NSS PROFIT {MON}", "PROFIT PAYMENT RUPEE TDR {REF}",
    ]),
    "wht_profit": ("DR", [
        "W.H.TAX ON PROFIT {MON}", "WHT U/S 151 {MON}", "WITHHOLDING TAX ON PROFIT {ACC}", "TAX DEDUCTED 151(1)(B)",
        "WHT ON PROFIT @{PCT}", "INCOME TAX ON PROFIT {MON}", "W/TAX PROFIT {REF}", "TAX ON INTEREST {MON}",
        "WHT DEDUCTION ON MUDARABA PROFIT", "Withholding Tax - Profit {MON}", "WHT PROFIT FILER {PCT}",
        "WHT 151 NON FILER {PCT}", "TAX ON TDR PROFIT {REF}",
    ]),
    "zakat": ("DR", [
        "ZAKAT DEDUCTION {MON}", "ZAKAT DEDUCTED AT SOURCE", "ZAKAT @2.5% {MON}", "ZAKAT ON SAVING A/C {ACC}",
        "ZAKAT 1ST RAMZAN", "Zakat Deduction - Valuation Date", "ZAKAT U/O 1980", "ZAKAT ON TDR {REF}",
        "COMPULSORY ZAKAT {MON}", "ZAKAT CHARGED", "ZAKAT CUT {MON}",
    ]),
    "electricity": ("DR", [
        "{DISCO} BILL PAYMENT {REF}", "1BILL {DISCO} {REF}", "ELECTRICITY BILL {DISCO} {MON}",
        "BILL PAY {DISCO} REF NO {REF}", "UTILITY PAYMENT {DISCO} {MON}", "{DISCO} ELEC BILL CONS {REF}",
        "IBFT BILL {DISCO}", "{WAL} {DISCO} BILL", "ELEC BILL {MON} {DISCO}", "Bill Payment - {DISCO}",
        "KUICKPAY {DISCO} {REF}", "{DISCO} ELECTRIC SUPPLY BILL",
    ]),
    "phone_internet": ("DR", [
        "{TEL} POSTPAID BILL {REF}", "{TEL} PREPAID TOPUP 03{REF}", "MOBILE TOPUP {TEL}", "1BILL {TEL} {REF}",
        "{TEL} INTERNET BILL {MON}", "BROADBAND {TEL} {MON}", "{TEL} LOAD 03{REF}", "RECHARGE {TEL} {REF}",
        "{WAL} {TEL} RECHARGE", "Bill Payment - {TEL} Postpaid", "{TEL} FIBER {MON}", "MOBILE PACKAGE {TEL}",
        "PTCL LANDLINE BILL {REF}",
    ]),
    "utility_other": ("DR", [
        "{UTIL} BILL PAYMENT {REF}", "GAS BILL {UTIL} {MON}", "1BILL {UTIL} {REF}", "WATER BILL {UTIL}",
        "{UTIL} CONS NO {REF}", "UTILITY PAYMENT {UTIL}", "Bill Payment - {UTIL}", "{WAL} {UTIL} BILL",
        "SEWERAGE CHARGES {UTIL}", "MAINTENANCE CHARGES {UTIL} {MON}", "PROPERTY TAX EXCISE {CITY}",
    ]),
    "rent_received": ("CR", [
        "RENT {MON} FROM {NAME}", "RENT RECEIVED {NAME}", "HOUSE RENT {MON} TENANT {NAME}", "IBFT RENT {NAME}",
        "SHOP RENT {MON}", "RENT OF FLAT {NUM} {MON}", "RAAST RENT {NAME}", "Rent Payment from {NAME}",
        "TENANT RENT {CITY} {MON}", "RENTAL INCOME {CO}", "OFFICE RENT RECEIVED {CO}", "PORTION RENT {NAME}",
    ]),
    "rent_paid": ("DR", [
        "RENT {MON} TO {NAME}", "HOUSE RENT PAID {NAME}", "IBFT RENT PAYMENT {NAME}", "RAAST RENT {MON} {NAME}",
        "MONTHLY RENT FLAT {NUM}", "Rent - Landlord {NAME}", "HOSTEL RENT {MON}", "RENT ADVANCE {NAME}",
        "PG RENT {CITY} {MON}", "OFFICE RENT {MON} {CO}",
    ]),
    "education": ("DR", [
        "{SCHOOL} FEE {MON}", "SCHOOL FEE {SCHOOL} {REF}", "1BILL {SCHOOL} FEE VOUCHER {REF}",
        "TUITION FEE {SCHOOL}", "{SCHOOL} CHALLAN {REF}", "SEMESTER FEE {SCHOOL}", "ADMISSION FEE {SCHOOL}",
        "Fee Payment - {SCHOOL}", "KUICKPAY {SCHOOL} {REF}", "EXAM FEE {SCHOOL}", "{WAL} {SCHOOL} FEE",
    ]),
    "insurance": ("DR", [
        "{INS} PREMIUM {REF}", "POLICY PREMIUM {INS} {MON}", "INSURANCE PREMIUM {INS}", "{INS} CONTRIBUTION {MON}",
        "TAKAFUL CONTRIBUTION {INS}", "VPS CONTRIBUTION {INS}", "Premium - Policy {REF}", "PENSION FUND {INS}",
        "HEALTH INSURANCE {INS}", "SI {INS} {REF}", "LIFE COVER {INS} {MON}",
    ]),
    "donation": ("DR", [
        "DONATION {CHAR}", "{CHAR} DONATION {REF}", "SADQA {CHAR}", "CHARITY {CHAR} {MON}", "IBFT {CHAR}",
        "ZAKAT TO {CHAR}", "Donation - {CHAR}", "{WAL} {CHAR} DONATION", "FITRANA {CHAR}", "RAAST {CHAR}",
        "FLOOD RELIEF {CHAR}",
    ]),
    "foreign_income": ("CR", [
        "HOME REMITTANCE {FX} {REF}", "FOREIGN REMITTANCE {FX}", "INWARD REMITTANCE {CUR} {FX}",
        "{FX} PAYOUT {REF}", "SWIFT INWARD {CUR} {REF}", "IT EXPORT REMITTANCE {FX}", "PRC {FX} {REF}",
        "Remittance Credit - {FX}", "RDA CREDIT {CUR}", "FREELANCE {FX} WITHDRAWAL", "{FX} TO BANK {REF}",
        "ROSHAN DIGITAL INWARD {CUR}",
    ]),
    "transfer": ("XX", [
        "IBFT {NAME} {REF}", "FUNDS TRANSFER TO {NAME}", "FT FROM {NAME} {ACC}", "RAAST P2P {NAME}",
        "TRANSFER TO OWN A/C {ACC}", "IBFT {BANK} {ACC}", "{WAL} TRANSFER {NAME}", "Funds Transfer - {NAME}",
        "INTERNET BANKING TRF {REF}", "RAAST ID {NAME} {REF}", "INTER BANK TRF {BANK}", "MOBILE APP TRF {NAME}",
        "CHQ {REF} {NAME}", "CLEARING CHQ {REF}", "{WAL} TO {BANK} {ACC}",
    ]),
    "cash": ("XX", [
        "ATM WDL {CITY} {REF}", "CASH WITHDRAWAL ATM {BANK}", "ATM CASH {REF} {CITY}", "CASH DEPOSIT {CITY}",
        "CASH WDL BRANCH {CITY}", "CDM DEPOSIT {REF}", "Cash Withdrawal - ATM {CITY}", "1LINK ATM {REF}",
        "ATM {BANK} {CITY} {REF}", "CASH CHQ {REF}", "CASH DEP BY SELF",
    ]),
    "spending": ("DR", [
        "POS {SHOP} {CITY}", "DEBIT CARD {SHOP} {REF}", "PURCHASE {SHOP}", "{SHOP} {CITY} POS {REF}",
        "ONLINE PURCHASE {SHOP}", "E-COM {SHOP} {REF}", "VISA {SHOP} {DATE}", "Card Transaction - {SHOP}",
        "QR PAYMENT {SHOP}", "{WAL} {SHOP}", "MASTERCARD {SHOP} {CUR}", "INTL TXN {SHOP} {CUR}", "PAYPAK {SHOP}",
    ]),
    "bank_charges": ("DR", [
        "SMS ALERT CHARGES {MON}", "FED ON CHARGES", "ATM CARD ANNUAL FEE", "EXCISE DUTY", "SERVICE CHARGES {MON}",
        "IBFT CHARGES {REF}", "CHEQUE BOOK CHARGES", "DEBIT CARD ISSUANCE FEE", "MIN BALANCE CHARGES {MON}",
        "Bank Charges - {MON}", "STATEMENT CHARGES", "FED @16% ON FEE", "ACCOUNT MAINTENANCE FEE",
        "SWIFT CHARGES {REF}",
    ]),
    "loan": ("DR", [
        "{LEND} INSTALMENT {MON}", "EMI {LEND} {REF}", "LOAN REPAYMENT {REF}", "{LEND} RENTAL {MON}",
        "MONTHLY INSTALLMENT {LEND}", "Finance Repayment - {LEND}", "CREDIT CARD PAYMENT {BANK}",
        "CC BILL PAYMENT {ACC}", "{LEND} MARKUP {MON}", "IJARAH RENTAL {REF}", "LOAN INSTL {MON} {BANK}",
    ]),
}


def noise(r, s):
    """Casing, separators and abbreviations the way different banks print them."""
    if r.random() < 0.25:
        s = s.title() if r.random() < 0.5 else s.lower()
    if r.random() < 0.2:
        s = s.replace(" ", r.choice(["/", "-", "  ", "_"]), r.randint(1, 3))
    if r.random() < 0.15:
        s = re.sub(r"\bPAYMENT\b", "PMT", s, flags=re.I)
    if r.random() < 0.15:
        s = re.sub(r"\bTRANSFER\b", "TRF", s, flags=re.I)
    if r.random() < 0.2:
        s = f"{date(r)} " + s if r.random() < 0.5 else s + f" {ref(r)}"
    return re.sub(r"\s+", " ", s).strip()


def fill(r, tpl):
    return re.sub(r"\{(\w+)\}", lambda m: SLOTS[m.group(1)](r), tpl)


def main():
    r = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    splits = collections.defaultdict(list)
    for label, (direction, templates) in T.items():
        fams = list(templates)
        r.shuffle(fams)
        # per label: ~70% of families train, ~15% val, ~15% synthetic test (at least one each)
        n = len(fams)
        n_val = n_test = max(1, round(n * 0.15))
        parts = {"test_synthetic": fams[:n_test], "val": fams[n_test:n_test + n_val], "train": fams[n_test + n_val:]}
        for split, fs in parts.items():
            for tpl in fs:
                seen = set()
                for _ in range(PER_FAMILY * 3):
                    if len(seen) >= PER_FAMILY:
                        break
                    text = noise(r, fill(r, tpl))
                    if text in seen:
                        continue
                    seen.add(text)
                    d = direction if direction != "XX" else r.choice(["CR", "DR"])
                    splits[split].append({"text": text, "dir": d, "label": label, "family": tpl})
    for split, rows in splits.items():
        r.shuffle(rows)
        with open(DATA / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        counts = collections.Counter(x["label"] for x in rows)
        print(f"{split:15s} {len(rows):6d} lines, {len({x['family'] for x in rows})} families, "
              f"smallest label {min(counts.values())}")


if __name__ == "__main__":
    main()
