"""The real-life payable case, end to end in a browser:

  1. Dashboard -> John Days: upload both full-year bank statements, explain the highlighted
     transactions, add what he owns outside the bank, enter the tax inside his phone bills ->
     balanced -> "Use in my return".
  2. File the return: answer the questions; the board opens with the wealth statement (and Zakat,
     donations, gifts, phone tax) already filled in from John Days; read the salary certificates and
     the bank's tax certificate; type the rest; check, confirm -> tax payable.

    python case_e.py && python run_case_e.py      (backend on :8000, frontend on :3000)
"""
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

from run_cases import Run, employer_fields, num  # the filing helpers

HERE = Path(__file__).parent
DOCS, SHOTS = HERE / "docs", HERE / "shots"
SHOTS.mkdir(exist_ok=True)
CASE = json.loads((HERE / "case_e.json").read_text())
EXP = CASE["expected"]
notes = []


def note(m):
    notes.append(m)
    print("  [E]", m)


def john_days(page):
    page.goto("http://localhost:3000/dashboard")
    page.get_by_role("link", name=re.compile("Balance my wealth statement")).click()
    page.wait_for_url("**/dashboard/wealth")
    page.get_by_text("I'm John Days", exact=False).first.wait_for()
    with page.expect_file_chooser() as fc:
        page.get_by_role("button", name="Upload statements").click()
    fc.value.set_files([str(DOCS / "E_meezan_salary_account.pdf"), str(DOCS / "E_ubl_savings_account.pdf")])
    page.get_by_text(re.compile(r"Explain these \d+ transactions")).wait_for(timeout=60000)
    page.wait_for_timeout(1500)
    title = page.get_by_text(re.compile(r"Explain these \d+ transactions")).inner_text()
    note(f"statements read; {title}")
    page.screenshot(path=str(SHOTS / "E-john-1-uploaded.png"))

    # explain the three highlighted rows
    explain = {"IBFT from Muhammad Aslam": "Gift received", "IBFT to Sana Bilal": "Gift given",
               "Payment to Suzuki Lahore Motors": "Bought an asset"}
    for desc, label in explain.items():
        row = page.locator("tr", has_text=desc).first
        row.locator("select").select_option(label=label)
        page.wait_for_timeout(200)

    # what he owns outside the bank
    for a in CASE["assets"][2:]:
        page.get_by_role("button", name="+ Add something you own").click()
        row = page.locator("[class*='itemRow']").last
        heads = {"property": "Property", "precious_possession": "Gold / jewellery",
                 "household_effects": "Household effects", "motor_vehicle": "Motor vehicle"}
        row.locator("select").select_option(label=heads[a["head"]])
        row.get_by_label("Description").fill(a["description"])
        for lab, v in (("On 30 June 2025", a["opening"]), ("On 30 June 2026", a["closing"])):
            f = row.get_by_label(lab)
            f.fill(str(v))
            f.blur()
    f = page.get_by_label("Phone and internet tax")
    f.fill(str(CASE["telecom_tax"]))
    f.blur()
    page.get_by_role("button", name="Use in my return").wait_for(timeout=15000)
    page.wait_for_timeout(500)
    figure = num(page.locator("[class*='meterFigure']").inner_text())
    note(f"John Days: balanced at Rs {figure:,} (expected Rs {EXP['wealth_closing']:,}) "
         f"{'OK' if figure == EXP['wealth_closing'] else 'MISMATCH'}")
    tips = page.locator("[class*='findingTip'] [class*='findingTitle']").all_inner_texts()
    note(f"tips: {tips}")
    page.screenshot(path=str(SHOTS / "E-john-2-balanced.png"), full_page=True)

    # ask John something (rules mode here; Gemini when the key is set)
    page.get_by_label("Message John Days").fill("Is my wealth statement ready?")
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    page.get_by_role("button", name="Use in my return").click()
    page.get_by_text("Saved. When you file").wait_for()
    page.screenshot(path=str(SHOTS / "E-john-3-saved.png"))
    return figure == EXP["wealth_closing"]


def filing(page):
    page.goto("http://localhost:3000/dashboard/chat")
    r = Run.__new__(Run)
    r.page, r.name, r.notes, r.form = page, "E_real_life_payable", [], CASE["form"]
    r.answer_all()
    page.wait_for_timeout(1200)
    banner = page.get_by_text("filled in from your balanced wealth statement")
    note(f"board banner from John Days: {'shown' if banner.count() else 'MISSING'}")
    f = r.form
    reads = employer_fields(r, 0, f["employers"][0], "E_salary_lahore_soft.pdf")
    r.board.get_by_role("button", name="+ Add another employer").click()
    reads += employer_fields(r, 1, f["employers"][1], "E_salary_systems_digital.pdf")

    r.section("Vehicles")
    w = dict(list_path="vehicles", item=0)
    r.text("Make and model (for your reference)", "Suzuki Cultus", **w)
    r.pick("Car", **w); r.pick("Bought this year", **w)
    r.amount("What you paid for it", 4200000, **w)
    r.amount("Advance tax on registration or transfer (231B)", 42000, **w)
    r.amount("Income tax paid with token tax (234)", 0, **w)

    r.section("Property")
    w = dict(list_path="properties", item=0)
    r.text("Location (for your reference)", "Flat, Gulberg", **w)
    r.pick("Flat", **w); r.pick("Owned before July 2025", **w)
    r.amount("What you paid, with registry and stamp duty", 6500000, **w)

    r.section("Other income")
    r.upload("Read bank tax certificate", "E_ubl_tax_certificate.pdf")
    reads.append(r.expect_read("Profit received", 60000, group="other_income.bank_profit"))
    reads.append(r.expect_read("Tax deducted by the bank", 12000, group="other_income.bank_profit"))
    r.scope(group="other_income.rent").get_by_label("Rent from property").check()
    r.amount("Rent received this year", 600000, group="other_income.rent")
    r.amount("Tax deducted by tenant", 30000, group="other_income.rent")

    r.section("Zakat, donations and pension")
    prefilled = {k: num(r.value(k, group="contributions")) for k in
                 ("Zakat deducted by your bank", "Donations to approved charities", "Voluntary pension contributions")}
    note(f"contributions prefilled: {prefilled}")

    r.section("Gifts and inheritance")
    w = dict(list_path="gifts.gifts_received", item=0)
    note(f"gift received prefilled: Rs {num(r.value('Amount', **w)):,}; gifts given prefilled: "
         f"Rs {num(r.value('Gifts you gave', group='gifts')):,}")
    r.text("From whom (for your reference)", "From father", **w)
    r.scope(**w).locator("[data-field]").nth(2).get_by_role("radio", name="Yes").click()   # from a relative
    r.scope(**w).locator("[data-field]").nth(4).get_by_role("radio", name="Yes").click()   # giver has NTN
    r.amount("Inheritance received", 0, group="gifts")

    r.section("Phone and electricity")
    note(f"phone tax prefilled: Rs {num(r.value('Tax on mobile and internet', group='bills')):,}")
    r.scope(group="bills").get_by_role("radio", name="No", exact=True).click()

    r.section("Wealth statement")
    page.screenshot(path=str(SHOTS / "E-board-wealth-prefilled.png"))
    note(f"document readings correct: {sum(reads)}/{len(reads)}")

    r.board.get_by_role("button", name="Check my board").click()
    page.wait_for_timeout(1800)
    if not page.get_by_role("button", name="Confirm and calculate").count():
        note(f"STUCK: {r.board.locator('[role=alert]').all_inner_texts()[:8]}")
        page.screenshot(path=str(SHOTS / "E-stuck.png"))
        return False
    page.screenshot(path=str(SHOTS / "E-confirm.png"))
    page.get_by_role("button", name="Confirm and calculate").click()
    page.get_by_text(re.compile("Pay this before you file|You overpaid|Nothing to pay")).last.wait_for(timeout=10000)
    page.wait_for_timeout(600)
    page.screenshot(path=str(SHOTS / "E-result.png"))
    figure = num(page.locator("[class*='resultFigure']").last.inner_text())
    label = page.locator("[class*='resultLabel']").last.inner_text()
    wealth = page.locator("[class*='wealthLine']").last.inner_text()
    ok = figure == abs(EXP["balance"]) and "Pay this" in label
    note(f"result: {label} Rs {figure:,} (expected payable {abs(EXP['balance']):,}) {'OK' if ok else 'MISMATCH'}; "
         f"wealth: {'balances' if 'balances' in wealth else wealth[:100]}")
    return ok and "balances" in wealth


with sync_playwright() as pw:
    b = pw.chromium.launch()
    page = b.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    ok1 = john_days(page)
    ok2 = filing(page)
    note(f"page errors: {errors}")
    print("\nJOHN DAYS:", "OK" if ok1 else "FAIL", "| FILING:", "OK" if ok2 else "FAIL")
    b.close()
