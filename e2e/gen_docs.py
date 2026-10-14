"""Make the test documents: salary certificates in three layouts, bank statements (one with only a
running balance, no 'closing balance' line), a bank tax certificate, and one scanned photo."""
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
DOCS = HERE / "docs"
EXP = json.loads((HERE / "expected.json").read_text())
random.seed(7)


def rs(n):
    return f"{n:,.0f}"


def pdf(name, lines, size=10):
    c = canvas.Canvas(str(DOCS / name), pagesize=A4)
    c.setFont("Helvetica", size)
    y = 800
    for line in lines:
        if isinstance(line, tuple):                    # (left text, right-aligned amount)
            c.drawString(60, y, line[0])
            c.drawRightString(530, y, line[1])
        else:
            c.drawString(60, y, line)
        y -= 18
    c.save()


def salary_layout_1(e, cnic="35202-1234567-1"):
    return [e["label"], "SALARY CERTIFICATE", "Employer NTN: 1234567-8", f"Employee CNIC: {cnic}",
            "Employee Name: Test Person", "Period: 01-07-2025 to 30-06-2026", "",
            ("Basic Salary", rs(e["basic_salary"])),
            ("House Rent Allowance", rs(e["basic_salary"] * 0.45)),
            ("Medical Allowance", rs(e["medical_allowance"])),
            ("Gross Salary", rs(e["gross_salary"])),
            ("Income Tax Deducted", rs(e["tax_deducted"]))]


def salary_layout_2(e, period="July 01, 2025 to June 30, 2026"):
    hra = e["gross_salary"] - e["basic_salary"] - e["medical_allowance"]
    return [e["label"].upper(), "Head Office, Shahrah-e-Faisal", "",
            "CERTIFICATE OF SALARY AND DEDUCTION OF INCOME TAX", "(Under Rule 42 of the Income Tax Rules, 2002)",
            "NTN: 7654321-0", f"Tax Year: 2026   Period: {period}", "",
            ("Description", "Amount (Rs.)"),
            ("Basic Pay", rs(e["basic_salary"])),
            ("Medical Allowance", rs(e["medical_allowance"])),
            ("House Rent and Utilities", rs(hra)),
            ("Total Gross Salary", rs(e["gross_salary"])), "",
            ("Income Tax Deducted u/s 149", rs(e["tax_deducted"])),
            "", "This certificate is issued on request of the employee."]


def bank_statement_summary(bank, acct, opening, closing):
    return [bank, "Account Statement", f"Account No: {acct}", "Statement Period: 01-07-2025 to 30-06-2026", "",
            ("Opening Balance", rs(opening) + ".00"), ("Total Credits", "-"), ("Total Debits", "-"),
            ("Closing Balance", rs(closing) + ".00")]


def bank_statement_running(bank, acct, opening, closing):
    """Transactions with a running balance and no 'closing balance' line."""
    lines = [bank, "STATEMENT OF ACCOUNT", f"IBAN: {acct}", "From 01-07-2025 to 30-06-2026", "",
             "Date        Description                Debit        Credit       Balance",
             f"01-07-2025  Balance B/F                                           {rs(opening)}.00"]
    bal = opening
    months = ["07", "08", "09", "10", "11", "12", "01", "02", "03", "04", "05"]
    for i, m in enumerate(months):
        y = "2025" if int(m) >= 7 else "2026"
        credit = 120000
        bal += credit
        lines.append(f"0{1 + i % 8}-{m}-{y}  Salary credit                          {rs(credit)}.00   {rs(bal)}.00")
        debit = random.randint(80000, 140000)
        bal -= debit
        lines.append(f"1{i % 9}-{m}-{y}  Card / ATM            {rs(debit)}.00                {rs(bal)}.00")
    last = closing - bal
    kind = "Salary credit" if last >= 0 else "Rent paid"
    amt = f"{rs(abs(last))}.00"
    row = (f"28-06-2026  {kind:<22}                 {amt}   {rs(closing)}.00" if last >= 0 else
           f"28-06-2026  {kind:<22}{amt}                {rs(closing)}.00")
    lines.append(row)
    return lines


def scanned(name, lines):
    """Render a document as a phone photo: grey paper, slight tilt and blur."""
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    img = Image.new("L", (1240, 1754), 238)
    d = ImageDraw.Draw(img)
    y = 120
    for line in lines:
        if isinstance(line, tuple):
            d.text((110, y), line[0], fill=25, font=font)
            w = d.textlength(line[1], font=font)
            d.text((1130 - w, y), line[1], fill=25, font=font)
        else:
            d.text((110, y), line, fill=25, font=font)
        y += 46
    img = img.rotate(0.8, fillcolor=225, expand=False).filter(ImageFilter.GaussianBlur(0.6))
    noise = Image.effect_noise(img.size, 12)
    img = Image.blend(img, noise, 0.08)
    img.convert("RGB").save(DOCS / name, quality=85)


def emp(case, i):
    return EXP[case]["form"]["employers"][i]


def cash(case):
    a = EXP[case]["form"]["wealth"]["assets"][0]
    return a["opening"], a["closing"]


pdf("A_salary.pdf", salary_layout_1(emp("A_golden", 0)))
pdf("A_bank.pdf", bank_statement_summary("Meezan Bank Limited", "PK36MEZN0000001123456702", *cash("A_golden")))

pdf("B_salary_1.pdf", salary_layout_2(emp("B_two_jobs_kids", 0), period="July 01, 2025 to December 31, 2025"))
scanned("B_salary_2_scan.jpg", salary_layout_1(emp("B_two_jobs_kids", 1)))
pdf("B_bank.pdf", bank_statement_running("Habib Bank Limited (HBL)", "PK24HABB0000123456789012", *cash("B_two_jobs_kids")),
    size=9)

pdf("C_salary.pdf", salary_layout_2(emp("C_first_time_other_income", 0)))
pdf("C_bank_tax_cert.pdf", ["United Bank Limited", "CERTIFICATE OF DEDUCTION OF INCOME TAX AND ZAKAT",
                            "Tax Year 2026 (July 2025 - June 2026)", "Account: PK60UNIL0109000123456789", "",
                            ("Total profit paid", "120,000.00"),
                            ("Income tax deducted u/s 151", "24,000.00"),
                            ("Zakat deducted", "12,000.00")])
pdf("C_bank.pdf", bank_statement_summary("United Bank Limited", "PK60UNIL0109000123456789",
                                         *cash("C_first_time_other_income")))

pdf("D_salary.pdf", salary_layout_1(emp("D_high_earner", 0)))
pdf("D_bank.pdf", bank_statement_summary("Standard Chartered Bank (Pakistan) Limited", "PK72SCBL0000001987654301",
                                         *cash("D_high_earner")))
print(sorted(p.name for p in DOCS.iterdir()))
