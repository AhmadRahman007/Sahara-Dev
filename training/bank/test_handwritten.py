"""
Hand-written test set for M2: statement lines written the way real statements print them, NOT from the
templates in build_data.py. Never used for training.

    python test_handwritten.py      -> data/test_handwritten.jsonl

Add real lines from your own (anonymised) statements to REAL at the bottom: remove names, account numbers and
amounts first. Real lines are the strongest test we can show.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

LINES = [
    # (direction, narration, label)
    ("CR", "Inward IBFT-SYSTEMS LIMITED-Salary Oct 2026", "salary"),
    ("CR", "SAL-NOV26-ARBISOFT PVT LTD", "salary"),
    ("CR", "Credit: Monthly Remuneration - Pak Telecom", "salary"),
    ("CR", "BULK PAYROLL/0098812/ENGRO", "salary"),
    ("CR", "Pay Oct-2026 Accountant General Punjab", "salary"),
    ("CR", "Honorarium Visiting Faculty COMSATS", "salary"),
    ("CR", "Profit Paid 01-Oct-26 To 31-Oct-26", "bank_profit"),
    ("CR", "PROFIT ON DEPOSIT ACCOUNT", "bank_profit"),
    ("CR", "Hasanat Profit Credit", "bank_profit"),
    ("CR", "Behbood Savings Profit", "bank_profit"),
    ("CR", "Return on Investment - Savings", "bank_profit"),
    ("DR", "Tax on profit u/s 151 @15%", "wht_profit"),
    ("DR", "W/H TAX ON PROFIT PAID", "wht_profit"),
    ("DR", "WHT Profit Non-ATL", "wht_profit"),
    ("DR", "Income Tax Deducted - Profit Oct", "wht_profit"),
    ("DR", "Zakat Deducted 1447 AH", "zakat"),
    ("DR", "ZAKAT 2.5PCT ON BALANCE", "zakat"),
    ("DR", "Zakat Recovery", "zakat"),
    ("DR", "1Bill Invoice IESCO 14-11115-0012345", "electricity"),
    ("DR", "K Electric Bill Pmt via App", "electricity"),
    ("DR", "LESCO Ref 0412345678901", "electricity"),
    ("DR", "MEPCO E-Bill Oct", "electricity"),
    ("DR", "Bill: Electricity GEPCO", "electricity"),
    ("DR", "Jazz Postpaid 0300XXXXXXX", "phone_internet"),
    ("DR", "Zong 4G Bundle", "phone_internet"),
    ("DR", "StormFiber Monthly Package", "phone_internet"),
    ("DR", "Nayatel Invoice Nov", "phone_internet"),
    ("DR", "Telenor Easyload 0345", "phone_internet"),
    ("DR", "Ufone Prepaid Recharge", "phone_internet"),
    ("DR", "SNGPL Gas Bill Consumer 12345678", "utility_other"),
    ("DR", "Sui Southern Bill Pmt", "utility_other"),
    ("DR", "CDA Water Charges Sector G-9", "utility_other"),
    ("DR", "DHA Islamabad Maintenance Bill", "utility_other"),
    ("CR", "Rent Nov upper portion - Kashif", "rent_received"),
    ("CR", "IBFT from tenant H#12 St 5", "rent_received"),
    ("CR", "Shop No 4 rent Oct", "rent_received"),
    ("CR", "Raast: Monthly rent flat 3B", "rent_received"),
    ("DR", "Rent Dec to landlord", "rent_paid"),
    ("DR", "House rent transfer Mr Aslam", "rent_paid"),
    ("DR", "Hostel Charges Nov", "rent_paid"),
    ("DR", "Beaconhouse Fee Voucher Nov", "education"),
    ("DR", "University Fee Challan FAST", "education"),
    ("DR", "1Bill Fee Roots IVY", "education"),
    ("DR", "Tuition Fee Grade 6", "education"),
    ("DR", "Academy fee Nov", "education"),
    ("DR", "State Life Policy No 1234 Premium", "insurance"),
    ("DR", "Jubilee Family Takaful Contribution", "insurance"),
    ("DR", "Meezan Tahaffuz Pension Fund VPS", "insurance"),
    ("DR", "EFU Health Plan Premium", "insurance"),
    ("DR", "Shaukat Khanum Memorial Donation", "donation"),
    ("DR", "Edhi donation via app", "donation"),
    ("DR", "Saylani monthly sadqa", "donation"),
    ("DR", "Indus Hospital Gift", "donation"),
    ("CR", "Payoneer Withdrawal to Bank", "foreign_income"),
    ("CR", "Inward Remittance USD 500 Upwork", "foreign_income"),
    ("CR", "Home Remittance Western Union", "foreign_income"),
    ("CR", "Wise Inward PKR Transfer", "foreign_income"),
    ("CR", "Export proceeds IT services", "foreign_income"),
    ("DR", "IBFT to Ayesha Khan MCB", "transfer"),
    ("CR", "Raast P2P from Hamza Iqbal", "transfer"),
    ("DR", "Fund Trf to own Meezan a/c", "transfer"),
    ("DR", "Easypaisa to 0333XXXXXXX", "transfer"),
    ("CR", "Funds received from Abbu", "transfer"),
    ("DR", "Sent to Ammi JazzCash", "transfer"),
    ("DR", "ATM Withdrawal F-7 Markaz", "cash"),
    ("DR", "Cash Wdl 1LINK ATM HBL Blue Area", "cash"),
    ("CR", "Cash Deposit CDM Saddar", "cash"),
    ("DR", "Self Cheque Cash", "cash"),
    ("DR", "POS Imtiaz Islamabad", "spending"),
    ("DR", "Foodpanda Order", "spending"),
    ("DR", "Daraz.pk purchase", "spending"),
    ("DR", "Shell Petrol Station Kashmir Hwy", "spending"),
    ("DR", "Netflix Subscription USD", "spending"),
    ("DR", "Careem ride", "spending"),
    ("DR", "Amazon Prime Video", "spending"),
    ("DR", "Medicine Shaheen Chemist", "spending"),
    ("DR", "SMS Banking Charges Q3", "bank_charges"),
    ("DR", "FED on Service Charges", "bank_charges"),
    ("DR", "Debit Card Annual Fee Gold", "bank_charges"),
    ("DR", "Below Minimum Balance Fee", "bank_charges"),
    ("DR", "IBFT Fee", "bank_charges"),
    ("DR", "Car Ijarah Rental Civic", "loan"),
    ("DR", "Personal Finance EMI 12/36", "loan"),
    ("DR", "Credit Card Bill Payment Alfalah", "loan"),
    ("DR", "Home Finance Instalment Nov", "loan"),
    ("DR", "Bike installment Honda 125", "loan"),
]

# Real (anonymised) lines from team members' statements go here, same format.
REAL: list[tuple[str, str, str]] = []


def main():
    out = HERE / "data" / "test_handwritten.jsonl"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for d, text, label in LINES + REAL:
            f.write(json.dumps({"text": text, "dir": d, "label": label, "real": (d, text, label) in REAL}) + "\n")
    print(f"{len(LINES)} hand-written + {len(REAL)} real lines -> {out}")


if __name__ == "__main__":
    main()
