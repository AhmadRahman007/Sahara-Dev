"""
The IRIS autofill plan: SAHARA's figures turned into exact IRIS 2.0 instructions for the Chrome extension.

Built from the same confirmed form and calculation as the filing draft (iris.py); it never recalculates.
Every instruction names an IRIS screen (the left-menu path), a row and a column:

    {"code": "1009", "col": 0, "value": 2880000}            a fixed row, found by its line code
    {"find": "Zakat u/s 60", "col": 0, ...}                  a row the extension adds through a "+" picker,
                                                             found by its description after it is added

Schema 2 (4 Dec 2026) adds **entries**: lines IRIS fills through a dialog. The section row stays locked; its
Add icon opens a dialog (utility, investment, motor vehicle, bank account, gift ...), and ADD creates a child row
with editable boxes (seen live on 235 and 151, 3-4 Dec 2026). Some dialog fields need details SAHARA does not
collect (an electricity consumer ID, a vehicle registration number); those are listed in "details", the
extension asks the user for them before filling, and an entry whose detail stays empty is skipped and reported.

    entry = {"label", "find" | "code",                       the row that owns the dialog
             "open": "add-icon" | "+ Attribute" | {"button": "<text>"},
             "dialog": {"title", "fields": [{"label" | "pos", "value" | "detail"}], "confirm": "ADD" | "user"},
             "target": "child" | "row" | "none",            where the amounts go afterwards
             "cells": [{"col", "value", "label"}]}

A dialog's own SUBMIT is pressed when it is known to only add the line (Precious Possession and Investments, which
share one dialog: live 4 Dec 2026 it closed and added a child row, no message). A SAVE that may store a record
outside the return (a property, a gift giver) is left to the user ("confirm": "user"): the extension fills the
fields and waits. The return's own Save / Submit are never pressed. Codes, dialogs and picker items were captured from the live IRIS 2.0
return 114(1) for tax year 2026 (claude/iris-field-map-v2.md). Columns count from 0 in IRIS's order.

Anything IRIS needs that SAHARA did not collect and the extension cannot fill goes to "manual".
The extension never clicks Save or Submit on the return.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from decimal import Decimal

import tables as T
from form import TaxForm, convert_form_to_tax_case, val
from wealth import EXPENSE_HEADS, DONATION_HEAD, FAMILY_HEAD

SCHEMA = "sahara-iris-autofill/2"

# Income-source tiles on the first IRIS screen (exact tile text)
TILE_SALARY = "Income from Salary"
TILE_PROPERTY = "Property Rental Income"
TILE_OTHER = "Income from Other Sources"
TILE_CAPITAL_GAIN = "Capital Gain"
# Shares / mutual funds sold (s.37A): Capital Gain -> Tax Deductions -> Final Tax -> + Section, one line per rate;
# each line takes Taxable Amount (the gain) and Tax Deducted (live capture 5 Dec 2026). SAHARA has the year's
# totals from the NCCPL / fund certificate, so the line is picked by the rate they imply.
CGT_37A_BY_RATE = [
    (Decimal("15"), "Capital Gains on Securities / Mutual Funds / Collective Schemes / REIT u/s 37A @15%"),
    (Decimal("12.5"), "Capital Gains on Securities u/s 37A @12.5% (where securities acquired between July 01, 2013 "
                      "to June 30,2022)"),
    (Decimal("10"), "Capital Gains on Securities u/s 37A @10%(where securities acquired between 1st day of July, "
                    "2022 and 30th June, 2024)"),
    (Decimal("7.5"), "Capital Gains on Securities u/s 37A @7.5%"),
    (Decimal("5"), "Capital Gains on Securities u/s 37A @5% (PMEX/Cash Settled Securities)"),
    (Decimal("2.5"), "Capital Gains on Securities u/s 37A @2.5%"),
    (Decimal("0"), "Capital Gains on Securities u/s 37A @0% (where security was acquired prior to July 01,2013)"),
]

# SAHARA expense head label -> IRIS "+ Expenses" picker item
EXPENSE_ITEMS = {
    EXPENSE_HEADS["rent"]: "Rent",
    EXPENSE_HEADS["rates_taxes"]: "Rates / Taxes / Charge / Cess",
    EXPENSE_HEADS["vehicle"]: "Vehicle Running / Maintenance",
    EXPENSE_HEADS["travel"]: "Local Traveling",
    EXPENSE_HEADS["electricity"]: "Electricity",
    EXPENSE_HEADS["water"]: "Water",
    EXPENSE_HEADS["gas"]: "Gas",
    EXPENSE_HEADS["telephone"]: "Telephone",
    EXPENSE_HEADS["insurance_security"]: "Asset Insurance / Security",
    EXPENSE_HEADS["medical"]: "Medical",
    EXPENSE_HEADS["education"]: "Educational",
    EXPENSE_HEADS["club"]: "Club",
    EXPENSE_HEADS["functions"]: "Functions / Gatherings",
    EXPENSE_HEADS["annuity_insurance_other"]: "Donation, Zakat, Annuity, Profit on Debt, Life Insurance Premium, etc.",
    DONATION_HEAD: "Donation, Zakat, Annuity, Profit on Debt, Life Insurance Premium, etc.",
    EXPENSE_HEADS["other"]: "Other Personal / Household Expenses",
}

# SAHARA final-tax label -> IRIS item (Other Sources -> Tax Deductions -> Final Tax + Section)
FINAL_TAX_ITEMS = {
    "Bank profit": "Profit on Debt u/s 151(1)(b) from Bank Accounts / Deposits",
    "Savings certificates profit": "151(1)(a) - Profit on Debt u/s 151 from NSC / PO Deposits",
}
# Final-tax lines that IRIS fills through the "Investment" dialog (the rest are typed straight into the row)
FINAL_TAX_DIALOG = {"Bank profit", "Savings certificates profit"}
# Dividend rate (%) -> IRIS Final Tax item
DIVIDEND_ITEMS = {
    0: "Dividend u/s 150 @0%",
    7.5: "Dividend u/s 150 @7.5%",
    15: "Dividend u/s 150 @15%",
    25: "Person receiving dividend from a company where the company's income is exempt from tax u/s 5 (@ 25% u/s 150)",
    35: "Dividend u/s 150 @35%",
}

# Adjustable withholding items (Tax Chargeable / Payments -> Withholding Tax -> Adjustable Tax + Section)
WHT_ELECTRICITY = "Electricity Bill of Domestic Consumer u/s 235"
WHT_CELLPHONE = "Cellphone Bill u/s 236(1)(a)"
WHT_VEHICLE_234 = "Private Vehicle Tax u/s 234"
WHT_236K = "Purchase / Transfer of Immovable Property u/s 236K"
# s.236C on a property sold: adjustable when it was bought in an earlier year (row 64150303), minimum tax when
# bought and sold in the same year (64150302, under Minimum Tax). Only the Tax Deducted box is open (live 4 Dec 2026).
WHT_236C = "Tax Deducted u/s 236C where Property Purchased Prior to current Tax Year"
MIN_236C = "Tax Deducted u/s 236C where property purchased & sold within Tax Year"
# s.231B on a vehicle registered this year: IRIS has one line per engine size. SAHARA does not ask the engine
# size, so the extension does: "bands" maps the cc the user types to the line (live list, 4 Dec 2026). The line
# opens the same Motor Vehicle dialog as 234.
WHT_231B_BANDS = [[cc, f"Motor Vehicle Registration Fee u/s 231B(1) ({band}) – on value of vehicle"]
                  for cc, band in [(850, "Up to 850 cc"), (1000, "851cc to 1000cc"), (1300, "1001cc to 1300cc"),
                                   (1600, "1301cc to 1600cc"), (1800, "1601cc to 1800cc"), (2000, "1801cc to 2000cc"),
                                   (2500, "2001cc to 2500cc"), (3000, "2501cc to 3000cc"), (99999, "Above 3000cc")]]
# Gifts / loans taxed as income (s.39): Other Sources -> + Other Income. Columns: Total Amount | Subject to Final
# Tax | Subject to Exemption | Subject to Normal Tax (IRIS works out the last).
OTHER_RECEIPTS = ("5028", "Other Receipts")                               # by bank / cheque / digital transfer
OTHER_CASH = ("5016", "Loan, Advance, Deposit or Gift received in Cash")

# Wealth statement pickers (Personal Assets / Liabilities)
FIN_SECTION = "Financial Assets & Investments (Non-Business)"
MOV_SECTION = "Moveable Assets (Non-Business)"
FIN_ITEMS = {"7006": "Investments / Stocks / Bonds / etc.", "7007": "Advances / Prepayments / Receivables",
             "7012": "Cash in hand", "7030": "Bank Account(s)"}
MOV_ITEMS = {"7004": "Equipment(s)", "7005": "Animal(s)", "7008": "Motor Vehicle(s)", "7009": "Precious Possession",
             "7010": "Household Effects", "7011": "Personal Items"}
# SAHARA asset head -> IRIS line typed straight in (summed per line)
DIRECT_ASSET_LINES = {"equipment": "7004", "animal": "7005", "household_effects": "7010", "personal_items": "7011"}

# SAHARA property kind -> IRIS sub-type (the same four for residential and commercial, live 4 Dec 2026)
PROPERTY_SUBTYPE = {"plot": "Open Plot", "house": "Constructed Property", "flat": "Flat"}


def _veh(form: TaxForm, i: int, attr: str) -> str:
    """What the board has for vehicle i (registration no., make, model), or "" so the extension asks."""
    return getattr(form.vehicles[i], attr, "") if 0 <= i < len(form.vehicles) else ""


# Short names people use for their account -> the bank's name (first match wins; longer names first)
BANKS = [("bank al habib", "Bank Al Habib"), ("habib metro", "Habib Metropolitan Bank"), ("meezan", "Meezan Bank"),
         ("hbl", "HBL"), ("habib bank", "HBL"), ("ubl", "UBL"), ("united bank", "UBL"), ("mcb", "MCB Bank"),
         ("allied", "Allied Bank"), ("abl", "Allied Bank"), ("alfalah", "Bank Alfalah"), ("askari", "Askari Bank"),
         ("faysal", "Faysal Bank"), ("standard chartered", "Standard Chartered"), ("scb", "Standard Chartered"),
         ("national bank", "National Bank of Pakistan"), ("nbp", "National Bank of Pakistan"),
         ("bank of punjab", "The Bank of Punjab"), ("bop", "The Bank of Punjab"), ("soneri", "Soneri Bank"),
         ("js bank", "JS Bank"), ("dubai islamic", "Dubai Islamic Bank"), ("bankislami", "BankIslami"),
         ("bank islami", "BankIslami"), ("al baraka", "Al Baraka Bank"), ("silk", "Silkbank"), ("sindh bank", "Sindh Bank"),
         ("nayapay", "NayaPay"), ("sadapay", "SadaPay"), ("jazzcash", "JazzCash"), ("easypaisa", "Easypaisa")]


def _bank_name(desc: str) -> str:
    """The bank named in SAHARA's description of the account ("Meezan salary account" -> Meezan Bank), if any."""
    d = " " + re.sub(r"[^a-z ]", " ", desc.lower()) + " "
    return next((name for short, name in BANKS if f" {short} " in d or (len(short) > 4 and short in d)), "")


def _property_of(form: TaxForm, desc: str):
    """The property on the board this wealth-statement line is about, if any: the one with exactly this name, else
    the one with the longest name inside it ("Plot F-17" is Plot F-17, not a second property called "Plot")."""
    d = desc.strip().lower()
    named = [(p, (p.label or "").strip().lower()) for p in form.properties or []]
    for p, name in named:
        if name and name == d:
            return p
    inside = [(len(name), p) for p, name in named if name and name in d]
    return max(inside, key=lambda x: x[0])[1] if inside else None


def _kind_of(form: TaxForm, desc: str) -> str:
    """The kind SAHARA was told for the property with this name (plot / house / flat), if any."""
    p = _property_of(form, desc)
    return (p.kind or "") if p else ""


MOTOR_FIELDS = ["Vehicle Registration No.", "Chassis No.", "Make", "Model"]
SCREEN_ASSETS = ["116 - Wealth Statement", "Personal Assets / Liabilities"]
SCREEN_RECON = ["116 - Wealth Statement", "Reconciliation of Net Assets"]
SCREEN_WHT = ["Tax Chargeable / Payments", "Withholding Tax"]
SCREEN_ALLOW = ["Tax Chargeable / Payments", "Allowances, Reductions and Credits"]


def _n(x) -> int:
    return int(round(float(x or 0)))


def _cell(code: Optional[str], col: int, value: Any, label: str, find: Optional[str] = None) -> dict:
    c: dict = {"col": col, "value": _n(value), "label": label}
    if code:
        c["code"] = code
    if find:
        c["find"] = find
    return c


def _f(label: Optional[str] = None, value: Any = None, detail: Optional[str] = None, pos: Optional[int] = None,
       lookup: bool = False):
    """One dialog field: matched by its label (without the *), or by position when the label is unknown.
    lookup: the box has a search icon; IRIS fetches the rest (the name from a CNIC) after it is pressed."""
    out: dict = {}
    if lookup:
        out["lookup"] = True
    if label is not None:
        out["label"] = label
    if pos is not None:
        out["pos"] = pos
    if detail:
        out["detail"] = detail
    else:
        out["value"] = "" if value is None else str(value)
    return out


def build_iris_autofill_plan(form: TaxForm, result: dict) -> dict:
    tax: dict = result["tax"]
    wealth: Optional[dict] = result.get("wealth")
    steps: list[dict] = []
    manual: list[str] = []
    details: list[dict] = []

    def ask(key: str, question: str, hint: str = "", default: str = "", optional: bool = False):
        if any(x["key"] == key for x in details):      # asked once, used by several dialogs
            return key
        d = {"key": key, "ask": question}
        if hint:
            d["hint"] = hint
        if default:
            d["default"] = default
        if optional:
            d["optional"] = True
        details.append(d)
        return key

    def step(screen: list[str], title: str, cells: list[dict], add: Optional[dict] = None,
             entries: Optional[list[dict]] = None, add_more: Optional[list[dict]] = None):
        cells = [c for c in cells if c["value"] or c.get("has")]      # a "has" line can be set to 0 on purpose
        entries = [e for e in (entries or []) if e]
        if cells or add or entries:
            s: dict = {"screen": screen, "title": title, "cells": cells}
            if add:
                s["add"] = add
            if add_more:
                s["add_more"] = add_more        # a second picker on the same screen
            if entries:
                s["entries"] = entries
            steps.append(s)

    def entry(label: str, dialog_title: str, fields: list[dict], cells: list[dict], *, find: str = None,
              code: str = None, open_: Any = "add-icon", target: str = "child", confirm: str = "ADD") -> dict:
        e: dict = {"label": label, "open": open_,
                   "dialog": {"title": dialog_title, "fields": fields, "confirm": confirm},
                   "target": target, "cells": [c for c in cells if c["value"]]}
        if find:
            e["find"] = find
        if code:
            e["code"] = code
        return e

    # ── Income sources (first screen) ──
    sources = [TILE_SALARY]
    if tax["property_income"] or tax["rent_tax_deducted"]:
        sources.append(TILE_PROPERTY)
    cgt = [ft for ft in tax["final_taxes"] if ft["label"].startswith(("Capital gain", "Property gain"))]
    if tax["other_sources_income"] or len(tax["final_taxes"]) > len(cgt):
        sources.append(TILE_OTHER)
    losses = (form.other_income.capital_losses if form.other_income and form.answers.other_income else [])
    if cgt or any(p.state == "sold" for p in form.properties) or losses:
        sources.append(TILE_CAPITAL_GAIN)

    # ── Employment -> Salary ──
    # IRIS keeps exempt amounts in their own column. SAHARA knows the exempt medical allowance, so it goes on
    # the Allowances row (total and exempt); the rest of gross salary is pay (1009).
    gross = sum(e["gross_salary"] for e in tax["employers"])
    exempt = sum(e["exempt_medical"] for e in tax["employers"])
    employer_entries = []
    for i, e in enumerate(tax["employers"]):
        name = e["label"] or "your employer"
        ntn = ask(f"employer_{i}_ntn", f"{name}: employer's NTN / registration no.",
                  "Printed on the salary certificate",
                  default=form.employers[i].ntn if i < len(form.employers) else "")
        nm = ask(f"employer_{i}_name", f"{name}: employer's name as registered with FBR",
                 default=e["label"] if e["label"] and not e["label"].startswith("Employer") else "")
        employer_entries.append(entry(
            f"Employer details: {name}", "Add Employer",
            [_f("Employer Registration No.", detail=ntn), _f("Add Employer Name", detail=nm)], [],
            open_={"button": "Add Employer Details"}, target="none", confirm="Add"))
    # Arrears taxed at earlier years' rates (s.12(7)), live 19 Dec 2026: they go on 1010 in Total Income AND
    # "Subject to Final Tax" (else IRIS adds them to normal income on Calculate and empties the 12(7) line); IRIS
    # then carries them to Employment > Tax Deductions > 64210056 itself, which needs only its rate (+ Attribute).
    arrears = 0
    if tax.get("arrears_elected") and form.salary_extras:
        arrears = _n(sum(val(a.amount) for a in form.salary_extras.arrears))
    salary_cells = [
        _cell("1009", 0, gross - exempt - arrears, "Pay, wages or other remuneration"),
        _cell("1049", 0, exempt, "Allowances (medical allowance)"),
        _cell("1049", 2, exempt, "Allowances: exempt part (Second Schedule, Part I, cl. 139)"),
    ]
    if arrears:
        salary_cells += [_cell("1010", 0, arrears, "Arrears of salary (s.12(7))"),
                         _cell("1010", 1, arrears, "Arrears of salary: taxed at earlier years' rates")]
    step(["Employment", "Salary"], "Income from salary", salary_cells, entries=employer_entries)

    # ── Employment -> Tax Deductions (s.149) ──
    ded_entries = []
    if arrears:
        # The relevant rate: the extra tax the arrears cause in their own years, over the arrears (IRIS takes 8.75)
        rate = (Decimal(str(tax["arrears_tax"])) * 100 / arrears).quantize(Decimal("0.01"))
        rate_txt = f"{rate:f}".rstrip("0").rstrip(".")
        ded_entries.append(entry(
            "Salary arrears u/s 12(7): relevant rate", "Relevant Tax Rate for Salary Arrears u/s 12(7)",
            [_f("Relevant Tax Rate for Salary Arrears u/s 12(7)", rate_txt)], [],
            code="64210056", open_="+ Attribute", target="none", confirm="auto"))
        ded_entries[-1]["expect"] = f"Chargeable to Tax at Relevant Rate: {rate_txt}"
        manual.append(f"Arrears (s.12(7)): SAHARA puts {arrears:,} on Arrears of Salary (1010) and sets the rate "
                      f"{rate_txt}% on 'Salary Arrears u/s 12(7)'. After Calculate that line should show tax "
                      f"{_n(tax['arrears_tax']):,}")
    step(["Employment", "Tax Deductions"], "Tax deducted from salary (s.149)", [
        _cell("64020004", 0, tax["salary_income"] - arrears, "Salary of employees u/s 149: taxable amount"),
        _cell("64020004", 1, tax["employer_tax"], "Salary of employees u/s 149: tax deducted"),
    ], entries=ded_entries)

    # ── Property ──
    rent = form.other_income.rent if form.other_income else None
    if TILE_PROPERTY in sources:
        if not (wealth and form.wealth):
            manual.append("Property: the rented property must be in the Wealth Statement (Immovable Properties) "
                          "first; then Property → Receipts/Deductions → + Property, pick it and enter the rent "
                          "received" + (f" ({_n(val(rent.rent_received)):,})" if rent else ""))
    def rent_tax_step():
        # IRIS takes the s.155 rent only once the rent line (2001) exists ("Please enter the taxable value before
        # entering the tax", live 19 Dec 2026), so with a wealth statement this step comes after the rent step
        step(["Property", "Tax Deductions"], "Tax deducted on rent (s.155)", [
            _cell("64080001", 0, val(rent.rent_received) if rent else 0, "Rent of immovable property u/s 155: rent"),
            _cell("64080001", 1, tax["rent_tax_deducted"], "Rent of immovable property u/s 155: tax deducted"),
        ])
    rent_after = bool(TILE_PROPERTY in sources and wealth and form.wealth and rent and val(rent.rent_received))
    if TILE_PROPERTY in sources and not rent_after:
        rent_tax_step()

    # ── Other sources: gifts / loans taxed as income (s.39) ──
    # A plain row added through + Other Income (live 4 Dec 2026): the amount goes in Total Amount
    if tax["other_sources_income"]:
        taxed = [r for r in convert_form_to_tax_case(form).receipts if r.taxable_reason()]
        by_line: dict = {}
        for r in taxed:
            line = OTHER_RECEIPTS if r.through_bank else OTHER_CASH
            by_line[line] = by_line.get(line, 0) + r.amount
        if not taxed:                                     # the calculation counted it, the form lost the detail
            by_line = {OTHER_RECEIPTS: tax["other_sources_income"]}
        step(["Other Sources", "Receipts/Deductions"], "Gifts and loans taxed as income (s.39)",
             [_cell(code, 0, amt, f"{name}: gifts / loans taxed as income (s.39)") for (code, name), amt in by_line.items()],
             add={"button": "+ Other Income", "items": [name for (_, name) in by_line]})

    # ── Other sources: final taxes (bank profit, certificates, dividends) ──
    ft_items, ft_cells, ft_entries = [], [], []
    cgt_items, cgt_cells = [], []
    for ft in tax["final_taxes"]:
        if ft["label"].startswith("Property gain"):
            continue                    # IRIS works this one out itself once the sale is on 4042
        if ft["label"].startswith("Capital gain"):
            gain, ded = _n(ft["amount"]), _n(ft["deducted"])
            rate = (Decimal(ded) * 100 / Decimal(gain)) if gain else Decimal("0")
            close = [name for r, name in CGT_37A_BY_RATE if abs(rate - r) <= Decimal("0.2")]
            item = close[0] if close else CGT_37A_BY_RATE[0][1]
            cgt_items.append(item)
            cgt_cells += [_cell(None, 0, gain, "Shares / mutual funds sold (s.37A): gain", find=item),
                          _cell(None, 1, ded, "Shares / mutual funds sold (s.37A): tax deducted", find=item)]
            if not close:
                manual.append(f"Capital Gain → Tax Deductions: the tax on your shares ({ded:,} on a gain of {gain:,}) "
                              f"mixes holding periods. SAHARA put it all on the 15% line; split it by rate as your "
                              f"NCCPL certificate shows")
            continue
        if ft["label"] == "Dividends":
            item = DIVIDEND_ITEMS.get(float(ft["rate"]))
        else:
            item = FINAL_TAX_ITEMS.get(ft["label"])
        if not item:
            manual.append(f"Other Sources → Tax Deductions → Final Tax: {ft['label']} {_n(ft['amount']):,}, "
                          f"tax deducted {_n(ft['deducted']):,}")
            continue
        ft_items.append(item)
        if ft["label"] in FINAL_TAX_DIALOG:
            key = "bank_profit" if ft["label"] == "Bank profit" else "savings_certificates"
            what = ask(f"{key}_account",
                       "Bank and account the profit came from" if key == "bank_profit"
                       else "National Savings certificate / account number",
                       "e.g. Meezan Bank, A/C 0101-xxxx (as on the tax certificate)")
            ft_entries.append(entry(
                f"{ft['label']} (final tax)", "Investment",
                [_f("Investment", detail=what), _f("Contents", f"{ft['label']}, tax year 2026")],
                [_cell(None, 0, ft["amount"], f"{ft['label']}: amount"),
                 _cell(None, 1, ft["deducted"], f"{ft['label']}: tax deducted")], find=item))
        else:
            ft_cells += [_cell(None, 0, ft["amount"], f"{ft['label']}: amount", find=item),
                         _cell(None, 1, ft["deducted"], f"{ft['label']}: tax deducted", find=item)]
    if ft_items:
        step(["Other Sources", "Tax Deductions"], "Final taxes (bank profit, certificates, dividends)", ft_cells,
             add={"button": "+ Section", "section": "Final Tax", "items": ft_items}, entries=ft_entries)
    if cgt_items:
        step(["Capital Gain", "Tax Deductions"], "Shares and mutual funds sold (s.37A)", cgt_cells,
             add={"button": "+ Section", "section": "Final Tax", "items": cgt_items})

    # ── Capital Gain -> Adjustments: earlier years' capital losses not yet set off (s.59) ──
    if losses:
        step(["Capital Gain", "Adjustments"], "Capital losses from earlier years (s.59)", [
            _cell(f"4099{cl.tax_year % 100:02d}", 0, _n(val(cl.amount)),
                  f"Unadjusted capital loss from tax year {cl.tax_year}") for cl in losses])
        manual.append("Capital losses from earlier years: SAHARA puts them on Capital Gain > Adjustments; IRIS "
                      "keeps them for gains taxed at normal rates, so shares and property tax stay as they are")

    # ── Tax chargeable: deductible allowances ──
    allow_items, allow_cells, allow_entries = [], [], []
    if tax["zakat"]:
        allow_items.append("Zakat u/s 60")
        allow_cells.append(_cell(None, 0, tax["zakat"], "Zakat u/s 60", find="Zakat u/s 60"))
    if tax["school_fee_allowance"] and form.family:
        item = "Educational Expenses u/s 60D"
        allow_items.append(item)
        # IRIS asks for the number of children (+ Attribute), then takes the fees paid; it works out the admissible part
        allow_entries.append(entry(
            "Educational expenses u/s 60D", "No. of children for whom Educational Fee is paid",
            [_f("No. of children for whom Educational Fee is paid", form.family.children or 0)],
            [_cell(None, 0, val(form.family.school_fees_paid), "Educational expenses u/s 60D: fees paid")],
            find=item, open_="+ Attribute", target="row", confirm="Add"))
    if allow_items:
        step(SCREEN_ALLOW, "Deductible allowances", allow_cells,
             add={"button": "+ Allowances", "items": allow_items}, entries=allow_entries)

    # ── Tax credits ──
    ct = form.contributions
    credits = []
    if tax["donation_credit"] and ct:
        credits.append(("Tax Credit for Charitable Donations u/s 61", val(ct.donations)))
        if val(ct.donations_to_associate):
            credits.append(("Tax Credit for Charitable Donations where Donation is Made to Associate u/s 61",
                            val(ct.donations_to_associate)))
    if tax["vps_credit"] and ct:
        credits.append(("Tax Credit for Contribution to Approved Pension Fund u/s 63", val(ct.vps_contribution)))
    if tax["home_loan_credit"] and form.loans:
        credits.append(("Tax Credit for interest paid on low-cost housing loan u/s 63A", val(form.loans.home_loan_markup)))
    credits = [(k, v) for k, v in credits if _n(v)]
    if credits:
        step(SCREEN_ALLOW, "Tax credits",
             [_cell(None, 0, v, k, find=k) for k, v in credits],
             add={"button": "+ Credits", "items": [k for k, _ in credits]})

    # ── Tax chargeable: adjustable withholding taxes ──
    wht_items, wht_cells, wht_entries = [], [], []
    min_items, min_cells = [], []
    if tax["telecom_tax"]:
        wht_items.append(WHT_CELLPHONE)
        phone = ask("phone_number", "Mobile number (or internet account) the tax was deducted on",
                    "As on your operator's tax certificate", default=form.bills.phone_number if form.bills else "")
        wht_entries.append(entry(
            "Mobile phone / internet tax u/s 236(1)", "Utility",
            [_f(pos=0, detail=phone), _f(pos=1, value="Tax on mobile and internet, tax year 2026")],
            [_cell(None, 1, tax["telecom_tax"], "Mobile phone / internet: tax deducted u/s 236(1)")],
            find=WHT_CELLPHONE))
    elec = tax["electricity_tax_adjustable"] + tax["electricity_minimum_tax"]
    if elec:
        wht_items.append(WHT_ELECTRICITY)
        bills = form.bills.electricity_bills if form.bills else []
        ref = ask("electricity_ref", "Electricity consumer ID / reference no.", "Printed on your electricity bill",
                  default=form.bills.electricity_ref if form.bills else "")
        wht_entries.append(entry(
            "Electricity bills u/s 235", "Utility",
            [_f("Utility", detail=ref), _f("Contents", "Income tax on domestic electricity bills, July 2025 - June 2026")],
            [_cell(None, 0, sum(val(b.bill) for b in bills), "Electricity bills: amount of bills"),
             _cell(None, 1, elec, "Electricity bills: income tax u/s 235")],
            find=WHT_ELECTRICITY))
    for i, p in enumerate(form.properties):
        if p.state == "bought" and val(p.advance_tax_236k):
            wht_items.append(WHT_236K)
            wht_cells += [_cell(None, 0, val(p.cost), f"{p.label or 'Property'}: value u/s 236K", find=WHT_236K),
                          _cell(None, 1, val(p.advance_tax_236k), f"{p.label or 'Property'}: tax u/s 236K", find=WHT_236K)]
        if p.state == "sold" and val(p.advance_tax_236c):
            item = MIN_236C if p.bought_this_year else WHT_236C
            (min_items if p.bought_this_year else wht_items).append(item)
            (min_cells if p.bought_this_year else wht_cells).append(
                _cell(None, 1, val(p.advance_tax_236c), f"{p.label or 'Property'}: tax u/s 236C", find=item))
            manual.append(f"Payments: claim the 236C challan for {p.label or 'the property'} "
                          f"({_n(val(p.advance_tax_236c)):,}) with its CPR number")
    for i, v in enumerate(form.vehicles):
        name = v.label or f"Vehicle {i + 1}"
        if val(v.token_tax_234):
            wht_items.append(WHT_VEHICLE_234)
            reg = ask(f"vehicle_{i}_reg", f"{name}: registration number", "e.g. LEA-1234", default=_veh(form, i, "reg_no"))
            make = ask(f"vehicle_{i}_make", f"{name}: make", "e.g. Suzuki", default=_veh(form, i, "make"))
            model = ask(f"vehicle_{i}_model", f"{name}: model", "e.g. Cultus 2021", default=_veh(form, i, "model"))
            wht_entries.append(entry(
                f"{name}: tax with token tax u/s 234", "Motor Vehicle",
                [_f("Vehicle Registration No.", detail=reg), _f("Make", detail=make), _f("Model", detail=model)],
                [_cell(None, 1, val(v.token_tax_234), f"{name}: tax u/s 234")], find=WHT_VEHICLE_234))
        if v.state == "bought" and val(v.advance_tax_231b):
            cc = ask(f"vehicle_{i}_cc", f"{name}: engine size (cc)", "From the registration book, e.g. 1497",
                     default=str(v.engine_cc or ""))
            band = {"by": cc, "bands": WHT_231B_BANDS}
            wht_items.append(band)
            reg = ask(f"vehicle_{i}_reg", f"{name}: registration number", "e.g. LEA-1234", default=_veh(form, i, "reg_no"))
            make = ask(f"vehicle_{i}_make", f"{name}: make", "e.g. Suzuki", default=_veh(form, i, "make"))
            model = ask(f"vehicle_{i}_model", f"{name}: model", "e.g. Cultus 2021", default=_veh(form, i, "model"))
            wht_entries.append(entry(
                f"{name}: registration u/s 231B", "Motor Vehicle",
                [_f("Vehicle Registration No.", detail=reg), _f("Make", detail=make), _f("Model", detail=model)],
                # The 231B child row has a single box, the tax deducted (live capture 5 Dec 2026)
                [_cell(None, 0, val(v.advance_tax_231b), f"{name}: tax u/s 231B")], find=band))
    if wht_items or min_items:
        # The same section can appear twice (two properties); the extension fills rows in order of appearance.
        uniq = lambda xs: [x for i, x in enumerate(xs) if x not in xs[:i]]
        adds = []
        if wht_items:
            adds.append({"button": "+ Section", "section": "Adjustable Tax", "items": uniq(wht_items)})
        if min_items:
            adds.append({"button": "+ Section", "section": "Minimum Tax", "items": uniq(min_items)})
        step(SCREEN_WHT, "Tax already paid (adjustable and minimum)", wht_cells + min_cells,
             add=adds[0], add_more=adds[1:], entries=wht_entries)
    if tax["other_tax_paid"]:
        manual.append(f"Other advance tax paid by challan: {_n(tax['other_tax_paid']):,} "
                      f"(Payments tab: claim it with its CPR number)")

    # ── Wealth statement ──
    if wealth and form.wealth:
        sold_props, owned_props = _wealth_steps(form, wealth, step, entry, ask, manual)
        for i, desc, pf in sold_props:
            _sold_property_step(tax, i, desc, pf, step, entry, ask, manual)
        if rent_after:
            _rent_step(form, rent, owned_props, step, entry, manual)
            rent_tax_step()
    elif any(p.state == "sold" for p in form.properties):
        manual.append("Property sold: add it in Wealth Statement → Immovable Properties (Add Property), then on "
                      "Capital Gain → 4042 → Select Property pick it and enter the sale value")

    manual.append("Check every figure against your documents, then Save. Submit is always your decision.")

    return {
        "schema": SCHEMA,
        "tax_year": 2026,
        "return": "114(1)",
        "sources": sources,
        "resident": True,
        "steps": steps,
        "details": details,
        "manual": list(dict.fromkeys(manual)),
        "expect": {"total_tax": _n(tax["total_tax"]), "tax_paid": _n(tax["tax_paid"]),
                   "balance": _n(tax["balance"]), "taxable_income": _n(tax["taxable_income"])},
    }


PROPERTY_LINE = "7109"                  # a property's own line under Immovable Properties (live 6 Dec 2026)
# Property → Receipts/Deductions → "+ Deduction" (live 6 Dec 2026): each item adds a plain row, Total Amount open
RENT_DEDUCTIONS = (("property_tax", "2033", "Local Rate / Tax / Charge / Cess"),
                   ("insurance", "2032", "Insurance Premium"),
                   ("loan_profit", "2035", "Profit on Capital borrowed for Investment in Property"),
                   ("admin_costs", "2037", "Rent Collection Expenditure"),
                   ("other_deductions", "2098", "Other Deductions against Rent"))


def _rent_step(form: TaxForm, rent, owned: list, step, entry, manual: list[str]) -> None:
    """Rent Received 2001: "+ Property" opens IRIS's list of the register's properties; SAHARA ticks the one rented
    out (by its house no. and sector) and presses ADD. IRIS adds "Rent Received or Receivable - <property>" with an
    open Total Amount box (live 6 Dec 2026), which SAHARA fills. The 1/5th for repairs (2031) IRIS works out."""
    amount = _n(val(rent.rent_received))
    # Which property is rented out: the one the user named, else the only one, else the only one held all year
    # (a property bought this year is rarely the rented one); otherwise the user picks it
    named = _property_of(form, rent.property) if (rent.property or "").strip() else None
    one = next((o for o in owned if named is not None and _property_of(form, o[1]) is named), None)
    if not one and len(owned) == 1:
        one = owned[0]
    if not one and not (rent.property or "").strip():
        whole_year = [o for o in owned if (_property_of(form, o[1]) or None) and _property_of(form, o[1]).state == "owned"]
        one = whole_year[0] if len(whole_year) == 1 else None
    which = one[1] if one else "the property you rent out"
    e = entry(f"Rent received: {which}", "Select Property", [],
              [_cell(None, 0, amount, "Rent received (2001)")], code="2001", open_="+ Property", confirm="user")
    if one:
        e["dialog"]["pick"] = [f"property_{one[0]}_no", f"property_{one[0]}_sector"]
    e["dialog"]["prompt"] = f"in the list, pick {which}. SAHARA then types the rent received, {amount:,}."
    e["reuse_any"] = True
    # Deductions SAHARA allowed (s.15A), on their own rows; collection costs as capped
    items, cells = [], []
    for key, code, item in RENT_DEDUCTIONS:
        v = val(getattr(rent, key))
        if key == "admin_costs":
            v = min(v, val(rent.rent_received) * T.RENT_ADMIN_CAP_PCT / 100)
        if v:
            items.append(item)
            cells.append(_cell(code, 0, v, f"Rent deduction: {item}"))
    step(["Property", "Receipts/Deductions"], "Rent received and its deductions", cells,
         add={"button": "+ Deduction", "items": items} if items else None, entries=[e])


SCREEN_CGT = ["Capital Gain", "Capital Gain on Asset / Property / Securities"]


def _sold_property_step(tax: dict, i: int, desc: str, pf, step, entry, ask, manual: list[str]) -> None:
    """Capital Gain u/s 37(1A) (Property) 4042: SAHARA opens "Select Property", ticks the sold property, presses
    NEXT, types the date of sale, 100% and the sale price, and presses Update (passed live 6 Dec 2026). Only if it
    cannot tell which card is the property does it say what to pick and type, and wait."""
    sale = _n(val(pf.sale_price)) if pf else 0
    cost = _n(val(pf.cost)) if pf else 0
    line = next((ft for ft in tax["final_taxes"] if ft["label"].startswith("Property gain") and desc.lower()
                 in ft["label"].lower()), None) or next(
        (ft for ft in tax["final_taxes"] if ft["label"].startswith("Property gain")), None)
    worked = (f" SAHARA worked out a gain of {_n(line['amount']):,} taxed at {line['rate']}% = "
              f"{_n(line['tax']):,}: IRIS should show the same." if line else "")
    e = entry(f"Sold property: {desc} (Capital Gain 4042)", "Select Property", [], [], code="4042",
              open_={"icon": "Select Property"}, target="none", confirm="user")
    e["dialog"]["prompt"] = (f"in the list, pick {desc} and enter the sale value {sale:,} (it cost {cost:,})."
                             + worked)
    # SAHARA ticks it (by house no. and sector) and presses NEXT; IRIS then opens the sale's "Property Information":
    # date of sale, percentage sold, sale price, its own "Update" button (live 6 Dec 2026). IRIS works out the gain
    # and tax on a 4042 child line.
    e["dialog"]["pick"] = [f"property_{i}_no", f"property_{i}_sector"]
    sold_on = ask(f"property_{i}_sold_on", f"{desc}: date sold", "DD/MM/YYYY, from the transfer deed",
                  default=(pf.sold_on if pf else ""))
    e["dialog"]["next"] = {"title": "Property Information", "confirm": "Update", "fields": [
        _f("Date of sale / disposal", detail=sold_on),
        _f("Percentage of property sold/disposed", 100),
        _f("Sale/disposal price", sale),
    ]}
    e["done_when_filled"] = True
    step(SCREEN_CGT, f"Property sold (s.37(1A)): {desc}", [], entries=[e])
    # Only after 4042 has taken its cost from the register line: that line goes to 0, as the plot is no longer owned
    # (live 6 Dec 2026: IRIS kept it in closing wealth, and 4042 keeps its 6,000,000 once the line is 0). Live 19 Dec
    # 2026 IRIS removed the line itself after 4042; the extension then reports it done ("took it out").
    zero = _cell(PROPERTY_LINE, 0, 0, f"{desc}: value at 30 June 2026 (sold)")
    zero["has"] = [f"property_{i}_no", f"property_{i}_sector"]
    step(["116 - Wealth Statement", "Personal Assets / Liabilities"], f"{desc}: sold, so 0 at 30 June 2026", [zero])
    manual.append(f"{desc} was sold: SAHARA saves it in the property register (1. Add my assets), then puts the "
                  f"sale (sale value {sale:,}) on Capital Gain 4042 (2. Fill the rest); IRIS then takes it out of the wealth "
                  f"statement (SAHARA sets its line to 0 if IRIS keeps it). "
                  f"After Calculate, check the gain and tax IRIS shows on 4042 against SAHARA's")


def _property_fields(form: TaxForm, ask, i: int, desc: str, cost: int) -> list[dict]:
    """The Property Information dialog (wealth statement, Immovable Properties 999902), from the board's answers."""
    k = f"property_{i}"
    pf = _property_of(form, desc)
    dflt = lambda attr: getattr(pf, attr, "") if pf else ""
    fields = [
        _f("Property/ Plot/ House/ Shop No.", detail=ask(f"{k}_no", f"{desc}: plot / house / shop no.",
                                                          default=dflt("plot_no"))),
        _f("Property type", detail=ask(f"{k}_type", f"{desc}: property type",
                                       "Residential Property, Commercial Property, Agricultural Property "
                                       "or Industrial Property", default=dflt("iris_type") or "Residential Property")),
        _f("Property sub-type", detail=ask(f"{k}_subtype", f"{desc}: property sub-type",
                                           "Open Plot, Constructed Property, Flat or Farm House",
                                           default=PROPERTY_SUBTYPE.get(_kind_of(form, desc), ""))),
        _f("Date of Acquisition", detail=ask(f"{k}_date", f"{desc}: date bought", "DD/MM/YYYY",
                                            default=dflt("acquired_on"))),
        _f("Land area unit", detail=ask(f"{k}_unit", f"{desc}: land area unit",
                                        "Marla, Kanal, Acre, Square Foot, Square Meter or Square Yard",
                                        default=dflt("area_unit"))),
        _f("Land area", detail=ask(f"{k}_area", f"{desc}: land area", "In the unit above, e.g. 10",
                                  default=dflt("area"))),
        _f("Acquisition cost/value", cost),
        _f("Province / Territory", detail=ask(f"{k}_province", f"{desc}: province / territory",
                                              "Punjab, Sindh, Khyber Pakhtunkhwa, Balochistan, ICT, AJK "
                                              "or Gilgit Baltistan (ICT for Islamabad)",
                                              default=dflt("province"))),
        _f("District", detail=ask(f"{k}_district", f"{desc}: district", "As IRIS lists it, e.g. Islamabad",
                                 default=dflt("district"))),
        _f("City", detail=ask(f"{k}_city", f"{desc}: city / tehsil", "As IRIS lists it, e.g. Islamabad",
                             default=dflt("city"))),
        _f("Sector / Mohalla / Block", detail=ask(f"{k}_sector", f"{desc}: sector / mohalla / block",
                                                 default=dflt("sector"))),
    ]
    return fields


def _wealth_steps(form: TaxForm, wealth: dict, step, entry, ask, manual: list[str]) -> list:
    w = form.wealth
    fin_items, mov_items = [], []
    direct: dict[str, int] = {}
    cash_in_hand = 0
    entries: list[dict] = []
    # The k-th vehicle in the wealth statement is the k-th vehicle SAHARA asked about: same registration details
    vehicles = [v for v in form.vehicles if v.state != "sold"]
    vk = 0
    sold_props: list = []               # properties sold: (index, description, board entry)
    owned_props: list = []              # properties in the register still owned (one may be rented out)
    for i, a in enumerate(w.assets):
        closing = _n(val(a.closing))
        head = a.head or "other"
        desc = (a.description or "").strip() or head.replace("_", " ").capitalize()
        if not closing and head != "property":
            continue
        if head == "cash":
            if any(k in desc.lower() for k in ("bank", "account", "iban", "wallet", "deposit")):
                fin_items.append(FIN_ITEMS["7030"])
                iban = ask(f"asset_{i}_iban", f"{desc}: IBAN or mobile wallet number",
                           "24 characters, e.g. PK36MEZN0001234567890123. IRIS fills the title and bank from it")
                # IRIS fills Account Title and Bank Name from the IBAN; when its lookup finds nothing it leaves them
                # empty and ADD stays off (19 Dec 2026), so SAHARA types them where IRIS leaves the boxes open
                title = ask(f"asset_{i}_title", f"{desc}: account title (the name on the account)",
                            "As your bank shows it", optional=True)
                bank = ask(f"asset_{i}_bank", f"{desc}: bank name", "e.g. Meezan Bank",
                           default=_bank_name(desc), optional=True)
                entries.append(entry(
                    f"Bank account: {desc}", "Bank Account",
                    [_f("IBAN/Mobile Wallet No.", detail=iban, lookup=True), _f("Account Title", detail=title),
                     _f("Bank Name", detail=bank)],
                    [_cell(None, 0, closing, f"Bank account: {desc}")], code="7030"))
            else:
                fin_items.append(FIN_ITEMS["7012"])
                cash_in_hand += closing
        elif head == "investment":
            fin_items.append(FIN_ITEMS["7006"])
            entries.append(entry(
                f"Investment: {desc}", "Investments / Stocks / Bonds / etc.",
                [_f("Investments / Stocks / Bonds / etc.", desc), _f("Description", desc)],
                [_cell(None, 0, closing, f"Investment: {desc}")], code="7006", confirm="SUBMIT"))
        elif head == "motor_vehicle":
            mov_items.append(MOV_ITEMS["7008"])
            if vk < len(vehicles):
                k = form.vehicles.index(vehicles[vk])
                name = vehicles[vk].label or f"Vehicle {k + 1}"
                reg = ask(f"vehicle_{k}_reg", f"{name}: registration number", "e.g. LEA-1234", default=_veh(form, k, "reg_no"))
                make = ask(f"vehicle_{k}_make", f"{name}: make", "e.g. Suzuki", default=_veh(form, k, "make"))
                model = ask(f"vehicle_{k}_model", f"{name}: model", "e.g. Cultus 2021", default=_veh(form, k, "model"))
            else:
                reg = ask(f"asset_{i}_reg", f"{desc}: registration number", "e.g. LEA-1234")
                make = ask(f"asset_{i}_make", f"{desc}: make", "e.g. Suzuki")
                model = ask(f"asset_{i}_model", f"{desc}: model", "e.g. Cultus 2021")
            vk += 1
            entries.append(entry(
                f"Motor vehicle: {desc}", "Motor Vehicle",
                [_f("Vehicle Registration No.", detail=reg), _f("Make", detail=make), _f("Model", detail=model)],
                [_cell(None, 0, closing, f"Motor vehicle: {desc}")], code="7008"))
        elif head == "precious_possession":
            mov_items.append(MOV_ITEMS["7009"])
            entries.append(entry(
                f"Precious possession: {desc}", "Precious Possession",
                [_f("Precious Possession", desc), _f("Contents", desc)],
                [_cell(None, 0, closing, f"Precious possession: {desc}")], code="7009", confirm="SUBMIT"))
        elif head in DIRECT_ASSET_LINES:
            code = DIRECT_ASSET_LINES[head]
            mov_items.append(MOV_ITEMS[code])
            direct[code] = direct.get(code, 0) + closing
        elif head == "other":
            entries.append(entry(
                f"Other asset: {desc}", "Any Other Asset(s)", [_f("Description", desc)],
                [_cell(None, 0, closing, f"Other asset: {desc}")], code="7013"))
        elif head == "in_others_name":
            cnic = ask(f"asset_{i}_holder_cnic", f"{desc}: CNIC of the person it is held by")
            holder = ask(f"asset_{i}_holder_name", f"{desc}: name of the person it is held by", optional=True)
            entries.append(entry(
                f"Asset in another's name: {desc}", "Assets held on others name",
                [_f("Registration No./CNIC/POC/Passport No.", detail=cnic, lookup=True), _f("Name", detail=holder),
                 _f("Description", desc)],
                [_cell(None, 0, closing, f"Asset in another's name: {desc}")], code="7014", confirm="auto"))
        elif head == "property" and closing:
            # "Add Property" icon on Immovable Properties (999902) -> Property Information dialog (live 4 Dec 2026).
            # Its lists are picked by their text. SAHARA presses the dialog's SAVE (19 Dec 2026: the user's SAVE was
            # missed and nothing noticed) and then checks IRIS added the property's 7109 line; a property already
            # listed (its no. and sector on a line) is skipped.
            fields = _property_fields(form, ask, i, desc, closing)
            e = entry(f"Property: {desc}", "Property Information", fields, [], code="999902",
                      target="new", confirm="SAVE")
            e["new_code"] = PROPERTY_LINE
            e["seen"] = [f"property_{i}_no", f"property_{i}_sector"]
            entries.append(e)
            owned_props.append((i, desc))
        elif head == "property":
            # IRIS's Capital Gain screen picks a sold property from the wealth statement's property register
            # ("Select Property": "Can't find properties? Please add through Wealth Statement / Immoveable
            # properties", live 5 Dec 2026). So SAHARA fills the register's dialog with the purchase details and the
            # user presses SAVE; the Capital Gain step then has the user pick it (see _sold_property_step).
            pf = _property_of(form, desc)
            cost = _n(val(pf.cost)) if pf else 0
            e = entry(f"Sold property for the register: {desc}", "Property Information",
                      _property_fields(form, ask, i, desc, cost), [], code="999902", target="new", confirm="SAVE")
            e["new_code"] = PROPERTY_LINE
            e["dialog"]["prompt"] = (f"{desc} was sold this year, but IRIS can only take its sale from its property "
                                     f"register. SAHARA saves it there with its purchase details (cost {cost:,}).")
            # The register's cost is also the cost Capital Gain 4042 uses (live 6 Dec 2026: a line set to 0 gave
            # 4042 a cost of 0), so the line keeps its cost
            e["seen"] = [f"property_{i}_no", f"property_{i}_sector"]
            entries.append(e)
            sold_props.append((i, desc, pf))
        else:
            manual.append(f"Wealth Statement: {desc} ({head.replace('_', ' ')}) {closing:,}")

    cells = [_cell("7012", 0, cash_in_hand, "Cash in hand")]
    cells += [_cell(code, 0, v, MOV_ITEMS[code]) for code, v in direct.items()]
    for i, l in enumerate(w.liabilities):
        closing = _n(val(l.closing))
        if not closing:
            continue
        desc = (l.description or "").strip() or (l.head or "loan").replace("_", " ").capitalize()
        entries.append(entry(
            f"Liability: {desc}", "Payables ( Borrowing / Loan / Credits, etc.)", [_f("Description", desc)],
            [_cell(None, 0, closing, f"Payable: {desc}")], code="7021"))
    adds = []
    if fin_items:
        adds.append({"button": "+ Assets", "section": FIN_SECTION, "items": list(dict.fromkeys(fin_items))})
    if mov_items:
        adds.append({"button": "+ Assets", "section": MOV_SECTION, "items": list(dict.fromkeys(mov_items))})
    step(SCREEN_ASSETS, "Wealth statement: assets and liabilities (30 June 2026, at cost)", cells,
         add=adds[0] if adds else None, add_more=adds[1:] or None, entries=entries)

    # ── Reconciliation of net assets ──
    exp: dict[str, int] = {}
    for label, amount in wealth["iris_expenses"].items():
        item = EXPENSE_ITEMS.get(label)
        if item and amount:
            exp[item] = exp.get(item, 0) + _n(amount)
    family = _n(wealth["iris_expenses"].get(FAMILY_HEAD, 0))
    rec_entries = []
    g = form.gifts
    if g:
        for j, gift in enumerate(g.gifts_received or []):
            amt = _n(val(gift.amount))
            if not amt:
                continue
            who = gift.label or f"Giver {j + 1}"
            cnic = ask(f"gift_{j}_cnic", f"Gift from {who}: giver's CNIC / registration no.",
                       "13 digits; IRIS looks the name up from it", default=gift.cnic)
            name = ask(f"gift_{j}_name", f"Gift from {who}: giver's name", default=gift.label or "", optional=True)
            rec_entries.append(entry(
                f"Gift received from {who}", "Gift",
                [_f("Registration No./CNIC/POC/Passport No.", detail=cnic, lookup=True), _f("Name", detail=name),
                 _f("Description", "Gift received")],
                [_cell(None, 0, amt, f"Gift received from {who}")], code="7037", confirm="auto"))
        if _n(val(g.inheritance)):
            cnic = ask("inheritance_cnic", "Inheritance: CNIC / registration no. of the person it came from")
            name = ask("inheritance_name", "Inheritance: name of the person it came from", optional=True)
            rec_entries.append(entry(
                "Inheritance", "Inheritance",
                [_f("Registration No./CNIC/POC/Passport No.", detail=cnic, lookup=True), _f("Name", detail=name),
                 _f("Description", "Inheritance")],
                [_cell(None, 0, val(g.inheritance), "Inheritance")], code="7036", confirm="auto"))
        if _n(val(g.gifts_given)):
            cnic = ask("gift_given_cnic", "Gift you gave: receiver's CNIC / registration no.")
            name = ask("gift_given_name", "Gift you gave: receiver's name", optional=True)
            rec_entries.append(entry(
                "Gift given", "Gift",
                [_f("Registration No./CNIC/POC/Passport No.", detail=cnic, lookup=True), _f("Name", detail=name),
                 _f("Description", "Gift given")],
                [_cell(None, 0, val(g.gifts_given), "Gift given")], code="7091", confirm="auto"))
    oi = form.other_income
    if oi and _n(val(oi.remittances)):
        sender = ask("remittance_sender", "Money from abroad: sender's name")
        relation = ask("remittance_relation", "Money from abroad: sender's relation to you", "e.g. Brother")
        country = ask("remittance_country", "Money from abroad: country it came from", "As IRIS lists it, e.g. "
                      "United Arab Emirates", optional=True)
        rec_entries.append(entry(
            "Foreign remittance", "Foreign Remittance",
            [_f("Amount", _n(val(oi.remittances))), _f("Sender Name", detail=sender),
             _f("Relation with Sender", detail=relation), _f("Country", detail=country)],
            [], code="7035", target="none", confirm="ADD"))   # its button is ADD (captured 4 Dec 2026)
    if _n(val(w.other_inflows)):
        rec_entries.append(entry(
            "Other inflows", "Adjustments in Inflows", [_f("Description", "Other inflows (not income)")],
            [_cell(None, 0, val(w.other_inflows), "Adjustments in inflows")], code="7034"))
    if _n(val(w.other_outflows)):
        rec_entries.append(entry(
            "Other outflows", "Adjustments in Outflows", [_f("Description", "Other outflows")],
            [_cell(None, 0, val(w.other_outflows), "Adjustments in outflows")], code="7098", confirm="auto"))
    # IRIS's reconciliation counts only what the return declares. Two things SAHARA counts that IRIS cannot see
    # (live 5 Dec 2026, Ali Raza: -1,150,000 left once banks and the plot were in):
    # - a loss on an asset sold (a car sold below cost): the money is gone, but no income line shows it;
    # - a loan taxed as income under s.39: IRIS adds it as income AND it is still owed (a liability), so it is
    #   counted twice; one of the two is taken back out here.
    loss = _n(wealth["outflows"].get("Loss on assets sold", 0))
    if loss:
        sold = [v.label for v in form.vehicles if v.state == "sold" and val(v.sale_price) < val(v.cost)]
        sold += [p.label for p in form.properties or [] if p.state == "sold" and val(p.sale_price) < val(p.cost)]
        what = ", ".join(x for x in sold if x) or "assets sold"
        rec_entries.append(entry(
            "Loss on assets sold", "Adjustments in Outflows", [_f("Description", f"Loss on sale of {what}")],
            [_cell(None, 0, loss, f"Loss on sale of {what}")], code="7098", confirm="auto"))
    # - a gain on a vehicle sold above cost: not income (no IRIS line shows it), but the money is in the bank, so
    #   IRIS would show it as unexplained. A property's gain is declared on Capital Gain 4042, so it is not added here.
    car_gains = [(v.label or "vehicle", _n(val(v.sale_price)) - _n(val(v.cost))) for v in form.vehicles
                 if v.state == "sold" and val(v.sale_price) > val(v.cost)]
    if car_gains:
        what = ", ".join(lbl for lbl, _ in car_gains)
        gain = sum(g for _, g in car_gains)
        rec_entries.append(entry(
            "Gain on vehicles sold", "Adjustments in Inflows", [_f("Description", f"Gain on sale of {what} (not income)")],
            [_cell(None, 0, gain, f"Gain on sale of {what}")], code="7034", confirm="auto"))
    # - rent: IRIS declares the rent less the one-fifth repairs allowance (2031) as income, but that allowance is
    #   not money spent; the cash is still in the bank, so IRIS shows it as unexplained (live 19 Dec 2026: 144,000
    #   left on 720,000 rent). Same for admin costs above the 4% cap: spent, but not deducted.
    rent = form.other_income.rent if form.other_income else None
    rent_v = _n(val(rent.rent_received)) if rent else 0
    if rent_v:
        spent = sum(_n(val(x)) for x in (rent.property_tax, rent.insurance, rent.loan_profit, rent.admin_costs,
                                         rent.other_deductions))
        admin = min(val(rent.admin_costs) or 0, val(rent.rent_received) * T.RENT_ADMIN_CAP_PCT / 100)
        allowed = (rent_v * T.RENT_REPAIRS_FRACTION + val(rent.property_tax) + val(rent.insurance)
                   + val(rent.loan_profit) + admin + val(rent.other_deductions))
        declared = max(rent_v - allowed, 0)
        extra = _n(rent_v - spent - declared)
        if extra > 0:
            rec_entries.append(entry(
                "Rent kept but not taxed (repairs allowance)", "Adjustments in Inflows",
                [_f("Description", "Repairs allowance on rent (one-fifth), deducted but not spent")],
                [_cell(None, 0, extra, "Repairs allowance on rent (one-fifth), not spent")],
                code="7034", confirm="auto"))
    taxed_loans = sum(r.amount for r in convert_form_to_tax_case(form).receipts if r.kind == "loan" and r.taxable_reason())
    still_owed = sum(_n(x["closing"]) for x in wealth.get("liabilities_by_head", {}).values())
    if taxed_loans and still_owed:
        twice = _n(taxed_loans)
        rec_entries.append(entry(
            "Loan taxed as income (s.39)", "Adjustments in Outflows",
            [_f("Description", "Loan declared as income u/s 39(3), also shown as a liability")],
            [_cell(None, 0, twice, "Loan declared as income u/s 39(3), also shown as a liability")],
            code="7098", confirm="auto"))
        manual.append(f"Reconciliation: the loan of {_n(taxed_loans):,} is declared as income (s.39) and is also "
                      f"still owed, so IRIS would count it twice; SAHARA adds it back under Adjustments in "
                      f"Outflows. Ask a tax adviser if you are unsure how to show such a loan")
    step(SCREEN_RECON, "Reconciliation of net assets",
         [_cell("703002", 0, wealth["opening_net_assets"], "Net assets on 30 June 2025 (previous year)"),
          _cell("7088", 0, family, "Contribution in expenses by family members")]
         + [_cell(None, 0, v, k, find=k) for k, v in exp.items()],
         add={"button": "+ Expenses", "items": list(exp)} if exp else None, entries=rec_entries)
    manual.append("Press Calculate (top of the page), then check the Unreconciled Amount (703000) is 0")
    return sold_props, owned_props
