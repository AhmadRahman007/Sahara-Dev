"""Run each test person through the real chat + board in a browser: answer the questions, upload
their documents, type the rest, check, confirm, and compare the result with tax-Calculations.

    python run_cases.py [case-name ...]
"""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

HERE = Path(__file__).parent
DOCS = HERE / "docs"
SHOTS = HERE / "shots"
SHOTS.mkdir(exist_ok=True)
EXP = json.loads((HERE / "expected.json").read_text())
ORDER = ["filed_last_year", "filed_on_time", "changed_jobs", "bonus_or_arrears", "married_or_children", "vehicles",
         "property", "other_income", "zakat_donations_pension", "loans", "gifts", "other_assets"]
report = {}


def num(s: str) -> int:
    return int(re.sub(r"[^\d]", "", s) or 0)


class Run:
    def __init__(self, page: Page, name: str):
        self.page, self.name, self.notes = page, name, []
        self.form = EXP[name]["form"]

    @property
    def board(self):
        return self.page.locator("[aria-label='Your filing board']")

    def note(self, msg):
        self.notes.append(msg)
        print(f"  [{self.name}] {msg}")

    # ── chat ──
    def answer_all(self):
        p = self.page
        p.get_by_role("button", name="Start filing").click()
        seq = ["yes", "no", "no", "no"]
        for k in ORDER:
            v = self.form["answers"].get(k)
            if v is None:
                continue
            seq.append("yes" if v else "no")
        for a in seq:
            btn = p.get_by_role("button", name=a.capitalize(), exact=True).last
            btn.wait_for()
            btn.click()
            p.wait_for_timeout(250)
        self.board.wait_for()

    def section(self, title):
        self.board.get_by_role("navigation").get_by_role("button", name=re.compile("^" + re.escape(title))).click()
        self.page.wait_for_timeout(120)

    # ── fields ──
    def scope(self, list_path=None, item=None, group=None):
        s = self.board
        if list_path is not None:
            s = s.locator(f"[data-list='{list_path}']")
            if item is not None:
                s = s.locator(f"[data-item='{item}']")
        if group is not None:
            s = s.locator(f"[data-group='{group}']")
        return s

    def amount(self, label, value, **where):
        f = self.scope(**where).get_by_label(label, exact=True).first
        f.fill(str(value))
        f.blur()

    def text(self, label, value, **where):
        self.scope(**where).get_by_label(label).first.fill(value)     # optional fields add "(optional)"

    def pick(self, option, **where):
        self.scope(**where).get_by_role("radio", name=option, exact=True).first.click()

    def select(self, label, option, **where):
        self.scope(**where).get_by_label(label, exact=True).first.select_option(label=option)

    def value(self, label, **where):
        return self.scope(**where).get_by_label(label, exact=True).first.input_value()

    def upload(self, button, file, **where):
        with self.page.expect_file_chooser() as fc:
            self.scope(**where).get_by_role("button", name=button).first.click()
        fc.value.set_files(str(DOCS / file))
        status = self.scope(**where).get_by_text(re.compile(r"Read \d+ figure|No figures found|couldn't be read")).last
        status.wait_for(timeout=90000)          # OCR can take a while
        self.page.wait_for_timeout(300)

    def expect_read(self, label, expected, **where):
        got = num(self.value(label, **where))
        ok = got == expected
        self.note(f"read {label!r}: {got:,} {'OK' if ok else f'WRONG (expected {expected:,})'}")
        if not ok:
            self.amount(label, expected, **where)     # the user would correct it
        return ok

    # ── board → result ──
    def wealth(self, skip_first_asset=True):
        w = self.form["wealth"]
        self.section("Wealth statement")
        heads = {"cash": "Cash / bank account", "property": "Property", "motor_vehicle": "Motor vehicle",
                 "precious_possession": "Gold / jewellery", "household_effects": "Household effects",
                 "investment": "Investment (shares, funds, certificates, prize bonds, loans given)"}
        lpath = "wealth.assets"
        existing = self.scope(list_path=lpath).locator("[data-item]").count()
        # if the bank statement filled item 0 and nothing else is there, the rest are added
        start = 1 if skip_first_asset else 0
        for i, a in enumerate(w["assets"][start:], start=start):
            if i >= existing:
                self.scope(list_path=lpath).get_by_role("button", name=re.compile(r"^\+ Add")).click()
            self.select("Kind", heads[a["head"]], list_path=lpath, item=i)
            self.text("Description", a["description"], list_path=lpath, item=i)
            self.amount("On 30 June 2025", a["opening"], list_path=lpath, item=i)
            self.amount("On 30 June 2026", a["closing"], list_path=lpath, item=i)
        lheads = {"mortgage": "Mortgage", "loan": "Loan / borrowing"}
        for i, x in enumerate(w["liabilities"]):
            self.scope(list_path="wealth.liabilities").get_by_role("button", name=re.compile(r"^\+ Add")).click()
            self.pick(lheads[x["head"]], list_path="wealth.liabilities", item=i)
            self.text("Description", x["description"], list_path="wealth.liabilities", item=i)
            self.amount("Owed on 30 June 2025", x["opening"], list_path="wealth.liabilities", item=i)
            self.amount("Owed on 30 June 2026", x["closing"], list_path="wealth.liabilities", item=i)
        labels = {"rent": "Rent", "rates_taxes": "Rates, taxes, charges, cess", "vehicle": "Vehicle running and maintenance",
                  "travel": "Travelling", "electricity": "Electricity", "water": "Water", "gas": "Gas",
                  "telephone": "Telephone and internet", "insurance_security": "Asset insurance and security",
                  "medical": "Medical", "education": "Education", "club": "Club", "functions": "Functions and gatherings",
                  "annuity_insurance_other": "Life insurance, annuity", "other": "Other household expenses",
                  "family_contribution": "Paid for you by family members"}
        for k, v in w["expenses"].items():
            self.amount(labels[k], v, group="wealth.expenses")

    def check_until_confirm(self):
        p = self.page
        for attempt in range(3):
            self.board.get_by_role("button", name="Check my board").click()
            p.wait_for_timeout(1500)
            if p.get_by_role("button", name="Confirm and calculate").count():
                return True
            # what does the board still want?
            issues = self.board.locator("[role=alert]").all_inner_texts()
            self.note(f"check #{attempt + 1} still needs: {issues[:6]}")
            return False
        return False

    def finish(self):
        p = self.page
        if not self.check_until_confirm():
            p.screenshot(path=str(SHOTS / f"{self.name}-stuck.png"))
            return
        p.screenshot(path=str(SHOTS / f"{self.name}-confirm.png"))
        p.get_by_role("button", name="Confirm and calculate").click()
        p.get_by_text(re.compile("You overpaid this much tax|Pay this before you file|Nothing to pay")).last.wait_for(timeout=10000)
        p.wait_for_timeout(500)
        p.screenshot(path=str(SHOTS / f"{self.name}-result.png"))
        figure = num(p.locator("[class*='resultFigure']").last.inner_text())
        label = p.locator("[class*='resultLabel']").last.inner_text()
        wealth = p.locator("[class*='wealthLine']").last.inner_text()
        exp = EXP[self.name]
        ok_tax = figure == abs(exp["balance"]) and (("overpaid" in label) == (exp["outcome"] == "refund"))
        ok_wealth = "balances" in wealth
        self.note(f"result: {label} Rs {figure:,} (expected {exp['outcome']} {abs(exp['balance']):,}) "
                  f"{'OK' if ok_tax else 'MISMATCH'}; wealth: {'balances' if ok_wealth else wealth[:120]}")
        report[self.name]["tax_ok"], report[self.name]["wealth_ok"] = ok_tax, ok_wealth
        # the IRIS filing draft
        card = p.get_by_text("Your IRIS filing draft").last
        card.wait_for()
        for sm in p.locator("[class*='draftSection'] summary").all():
            sm.click()
        card.scroll_into_view_if_needed()
        p.screenshot(path=str(SHOTS / f"{self.name}-draft.png"), full_page=True)
        with p.expect_download() as dl:
            p.get_by_role("button", name="Download draft").click()
        path = SHOTS / f"{self.name}-draft.html"
        dl.value.save_as(str(path))
        html = path.read_text()
        want = f"{abs(exp['balance']):,}"
        ok_draft = want in html and "Documents to keep" in html and "Unreconciled amount" in html
        self.note(f"draft: downloaded {path.name}, {'OK' if ok_draft else 'MISSING CONTENT'}")
        report[self.name]["draft_ok"] = ok_draft


# ───────────────────────────────── the four people ─────────────────────────────────
def employer_fields(r: Run, i, e, doc=None, scan=False):
    where = dict(list_path="employers", item=i)
    reads = []
    if doc:
        r.upload("Read salary certificate", doc, **where)
        for label, key in [("Gross salary for the year", "gross_salary"), ("Basic salary for the year", "basic_salary"),
                           ("Medical allowance for the year", "medical_allowance"),
                           ("Tax deducted by employer", "tax_deducted")]:
            reads.append(r.expect_read(label, e[key], **where))
    else:
        r.amount("Gross salary for the year", e["gross_salary"], **where)
        r.amount("Basic salary for the year", e["basic_salary"], **where)
        r.amount("Medical allowance for the year", e["medical_allowance"], **where)
        r.amount("Tax deducted by employer", e["tax_deducted"], **where)
    if e["medical_allowance"] > 0:
        r.scope(**where).get_by_role("radio", name="Yes" if e["medical_reimbursed"] else "No", exact=True).first.click()
    return reads


def bank_statement(r: Run, doc):
    r.section("Wealth statement")
    r.upload("Add a bank account from its statement", doc, group=None)
    a = r.form["wealth"]["assets"][0]
    ok1 = r.expect_read("On 30 June 2025", a["opening"], list_path="wealth.assets", item=0)
    ok2 = r.expect_read("On 30 June 2026", a["closing"], list_path="wealth.assets", item=0)
    return [ok1, ok2]


def bills(r: Run):
    b = r.form["bills"]
    r.section("Phone and electricity")
    r.amount("Tax on mobile and internet", b["telecom_tax_paid"], group="bills")
    r.scope(group="bills").get_by_role("radio", name="Yes" if b["electricity_tax_charged"] else "No", exact=True).click()
    for i, eb in enumerate(b.get("electricity_bills", [])):
        if i > 0:
            r.scope(list_path="bills.electricity_bills").get_by_role("button", name=re.compile(r"^\+ Add")).click()
        w = dict(list_path="bills.electricity_bills", item=i)
        r.text("Month", eb["month"], **w)
        r.amount("Bill amount", eb["bill"], **w)
        r.amount("Income tax on the bill", eb["tax"], **w)


def contributions(r: Run, skip_zakat=False):
    c = r.form["contributions"]
    r.section("Zakat, donations and pension")
    if not skip_zakat:
        r.amount("Zakat deducted by your bank", c["zakat_deducted"], group="contributions")
    r.amount("Donations to approved charities", c["donations"], group="contributions")
    r.amount("Voluntary pension contributions", c["vps_contribution"], group="contributions")


def case_A(r: Run):
    f = r.form
    reads = employer_fields(r, 0, f["employers"][0], "A_salary.pdf")
    r.section("Vehicles")
    w = dict(list_path="vehicles", item=0)
    r.text("Make and model (for your reference)", "Car", **w)
    r.pick("Car", **w); r.pick("Owned before July 2025", **w)
    r.amount("What you paid for it", 1800000, **w); r.amount("Income tax paid with token tax (234)", 0, **w)
    r.section("Property")
    w = dict(list_path="properties", item=0)
    r.text("Location (for your reference)", "Plot", **w)
    r.pick("Plot", **w); r.pick("Bought this year", **w)
    r.amount("What you paid, with registry and stamp duty", 3000000, **w)
    r.amount("Advance tax on purchase (236K)", 45000, **w)
    contributions(r)
    bills(r)
    reads += bank_statement(r, "A_bank.pdf")
    r.board.get_by_role("button", name=re.compile("^Add my")).click()   # car + plot from the sections above
    r.wealth()
    return reads


def case_B(r: Run):
    f = r.form
    reads = employer_fields(r, 0, f["employers"][0], "B_salary_1.pdf")
    r.board.get_by_role("button", name="+ Add another employer").click()
    reads += employer_fields(r, 1, f["employers"][1], "B_salary_2_scan.jpg", scan=True)
    r.section("Family")
    r.page.locator("[data-group='family']").get_by_label("Number of children").fill("2")
    r.amount("School tuition fees you paid this year", 300000, group="family")
    bills(r)
    reads += bank_statement(r, "B_bank.pdf")
    r.wealth()
    return reads


def case_C(r: Run):
    f = r.form
    reads = employer_fields(r, 0, f["employers"][0], "C_salary.pdf")
    r.section("Vehicles")
    w = dict(list_path="vehicles", item=0)
    r.text("Make and model (for your reference)", "Honda City", **w)
    r.pick("Car", **w); r.pick("Sold this year", **w)
    r.amount("What you paid for it", 2000000, **w); r.amount("What you sold it for", 2300000, **w)
    r.section("Other income")
    r.upload("Read bank tax certificate", "C_bank_tax_cert.pdf")
    reads.append(r.expect_read("Profit received", 120000, group="other_income.bank_profit"))
    reads.append(r.expect_read("Tax deducted by the bank", 24000, group="other_income.bank_profit"))
    r.scope(group="other_income.rent").get_by_label("Rent from property").check()
    r.amount("Rent received this year", 600000, group="other_income.rent")
    r.amount("Tax deducted by tenant", 30000, group="other_income.rent")
    r.section("Zakat, donations and pension")
    reads.append(r.expect_read("Zakat deducted by your bank", 12000, group="contributions"))
    contributions(r, skip_zakat=True)
    bills(r)
    reads += bank_statement(r, "C_bank.pdf")
    r.wealth()
    return reads


def case_D(r: Run):
    f = r.form
    reads = employer_fields(r, 0, f["employers"][0], "D_salary.pdf")
    r.section("Property")
    w = dict(list_path="properties", item=0)
    r.text("Location (for your reference)", "House, DHA", **w)
    r.pick("House", **w); r.pick("Owned before July 2025", **w)
    r.amount("What you paid, with registry and stamp duty", 25000000, **w)
    contributions(r)
    r.section("Loans")
    r.scope(list_path="loans.loans_taken").get_by_role("button", name=re.compile(r"^\+ Add")).click()
    w = dict(list_path="loans.loans_taken", item=0)
    r.text("Lender (for your reference)", "Bank personal loan", **w)
    r.amount("Amount", 1000000, **w)
    r.scope(**w).locator("[data-field]").nth(2).get_by_role("radio", name="Yes").click()
    r.scope(**w).locator("[data-field]").nth(3).get_by_role("radio", name="Yes").click()
    r.scope(group="loans").get_by_role("radio", name="Yes").click()
    r.amount("Markup paid this year", 400000, group="loans")
    r.section("Gifts and inheritance")
    r.scope(list_path="gifts.gifts_received").get_by_role("button", name=re.compile(r"^\+ Add")).click()
    w = dict(list_path="gifts.gifts_received", item=0)
    r.text("From whom (for your reference)", "From father", **w)
    r.amount("Amount", 500000, **w)
    for n in (2, 3, 4):
        r.scope(**w).locator("[data-field]").nth(n).get_by_role("radio", name="Yes").click()
    r.amount("Inheritance received", 0, group="gifts")
    r.amount("Gifts you gave", 100000, group="gifts")
    bills(r)
    reads += bank_statement(r, "D_bank.pdf")
    r.wealth()
    return reads


CASE_FUNCS = {"A_golden": case_A, "B_two_jobs_kids": case_B, "C_first_time_other_income": case_C,
              "D_high_earner": case_D}

if __name__ == "__main__":
    names = sys.argv[1:] or list(CASE_FUNCS)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name in names:
            print(f"\n=== {name} ===")
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://localhost:3000/dashboard/chat")
            r = Run(page, name)
            report[name] = {}
            try:
                r.answer_all()
                reads = CASE_FUNCS[name](r)
                report[name]["doc_reads"] = f"{sum(reads)}/{len(reads)}"
                r.finish()
            except Exception as e:
                page.screenshot(path=str(SHOTS / f"{name}-error.png"))
                r.note(f"ERROR {type(e).__name__}: {str(e)[:300]}")
                report[name]["error"] = str(e)[:300]
            report[name]["page_errors"] = errors
            report[name]["notes"] = r.notes
            page.close()
        browser.close()
    (HERE / "report.json").write_text(json.dumps(report, indent=1))
    print("\n", json.dumps({k: {x: v[x] for x in v if x != "notes"} for k, v in report.items()}, indent=1))
