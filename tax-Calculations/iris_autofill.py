"""
The IRIS autofill plan: SAHARA's figures turned into exact IRIS 2.0 instructions for the Chrome extension.

Built from the same confirmed form and calculation as the filing draft (iris.py); it never recalculates.
Every instruction names an IRIS screen (the left-menu path), a row and a column:

    {"code": "1009", "col": 0, "value": 2880000}            a fixed row, found by its line code
    {"find": "Cellphone Bill u/s 236(1)(a)", "col": 1, ...}  a row the extension adds through a "+" picker,
                                                             found by its description after it is added

Codes and picker item names were captured from the live IRIS 2.0 return 114(1) for tax year 2026
(see extension/IRIS_FIELD_MAP.md). Columns count from 0 in the order IRIS shows them.

Anything IRIS needs that SAHARA did not collect (NTNs, addresses, asset details) goes to "manual",
so the user sees exactly what is left to type. The extension never clicks Save or Submit.
"""
from __future__ import annotations

from typing import Any, Optional

from form import TaxForm, val
from wealth import EXPENSE_HEADS, DONATION_HEAD, FAMILY_HEAD

SCHEMA = "sahara-iris-autofill/1"

# Income-source tiles on the first IRIS screen (exact tile text)
TILE_SALARY = "Income from Salary"
TILE_PROPERTY = "Property Rental Income"
TILE_OTHER = "Income from Other Sources"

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

# SAHARA final-tax label -> IRIS withholding section (Other Sources -> Tax Deductions -> Final Tax)
FINAL_TAX_ITEMS = {
    "Bank profit": "Profit on Debt u/s 151(1)(b) from Bank Accounts / Deposits",
    "Savings certificates profit": "151(1)(a) - Profit on Debt u/s 151 from NSC / PO Deposits",
}


def _n(x) -> int:
    return int(round(float(x or 0)))


def _cell(code: Optional[str], col: int, value: Any, label: str, find: Optional[str] = None) -> dict:
    c: dict = {"col": col, "value": _n(value), "label": label}
    if code:
        c["code"] = code
    if find:
        c["find"] = find
    return c


def autofill_plan(form: TaxForm, result: dict) -> dict:
    tax: dict = result["tax"]
    wealth: Optional[dict] = result.get("wealth")
    steps: list[dict] = []
    manual: list[str] = []

    def step(screen: list[str], title: str, cells: list[dict], add: Optional[dict] = None):
        cells = [c for c in cells if c["value"]]
        if cells or add:
            s: dict = {"screen": screen, "title": title, "cells": cells}
            if add:
                s["add"] = add
            steps.append(s)

    # ── Income sources (first screen) ──
    sources = [TILE_SALARY]
    if tax["property_income"] or tax["rent_tax_deducted"]:
        sources.append(TILE_PROPERTY)
    if tax["other_sources_income"] or tax["final_taxes"]:
        sources.append(TILE_OTHER)

    # ── Employment -> Salary ──
    # IRIS keeps exempt amounts in their own column. SAHARA knows the exempt medical allowance, so it goes on
    # the Allowances row (total and exempt); the rest of gross salary is pay (1009).
    gross = sum(e["gross_salary"] for e in tax["employers"])
    exempt = sum(e["exempt_medical"] for e in tax["employers"])
    step(["Employment", "Salary"], "Income from salary", [
        _cell("1009", 0, gross - exempt, "Pay, wages or other remuneration"),
        _cell("1049", 0, exempt, "Allowances (medical allowance)"),
        _cell("1049", 2, exempt, "Allowances: exempt part (Second Schedule, Part I, cl. 139)"),
    ])
    for e in tax["employers"]:
        manual.append(f"Employment → Salary → + Add Employer Details: {e['label'] or 'your employer'}'s NTN and name")

    # ── Employment -> Tax Deductions (s.149) ──
    step(["Employment", "Tax Deductions"], "Tax deducted from salary (s.149)", [
        _cell("64020004", 0, tax["salary_income"], "Salary of employees u/s 149: taxable amount"),
        _cell("64020004", 1, tax["employer_tax"], "Salary of employees u/s 149: tax deducted"),
    ])

    # ── Property ──
    if TILE_PROPERTY in sources:
        manual.append("Property: declare the rented property in the Wealth Statement (Immovable Properties) first, "
                      "then Property → + Property and enter the rent received")
        step(["Property", "Tax Deductions"], "Tax deducted on rent (s.155)", [
            _cell("64080001", 1, tax["rent_tax_deducted"], "Rent of immovable property u/s 155: tax deducted"),
        ])

    # ── Other sources: final taxes on bank profit / certificates ──
    for ft in tax["final_taxes"]:
        item = FINAL_TAX_ITEMS.get(ft["label"])
        if not item:
            manual.append(f"Other Sources → Tax Deductions: {ft['label']} {_n(ft['amount']):,}, "
                          f"tax deducted {_n(ft['deducted']):,}")
            continue
        step(["Other Sources", "Tax Deductions"], f"{ft['label']} (final tax)", [
            _cell(None, 0, ft["amount"], f"{ft['label']}: amount", find=item),
            _cell(None, 1, ft["deducted"], f"{ft['label']}: tax deducted", find=item),
        ], add={"button": "+ Section", "section": "Final Tax", "items": [item]})

    # ── Tax chargeable: deductible allowances ──
    allow = []
    if tax["zakat"]:
        allow.append(("Zakat u/s 60", tax["zakat"]))
    if tax["school_fee_allowance"]:
        allow.append(("Educational Expenses u/s 60D", tax["school_fee_allowance"]))
    if allow:
        step(["Tax Chargeable / Payments", "Allowances, Reductions and Credits"], "Deductible allowances",
             [_cell(None, 0, v, k, find=k) for k, v in allow],
             add={"button": "+ Allowances", "items": [k for k, _ in allow]})

    # ── Tax credits ──
    ct = form.contributions
    credits = []
    if tax["donation_credit"] and ct:
        credits.append(("Tax Credit for Charitable Donations u/s 61", val(ct.donations) + val(ct.donations_to_associate)))
    if tax["vps_credit"] and ct:
        credits.append(("Tax Credit for Contribution to Approved Pension Fund u/s 63", val(ct.vps_contribution)))
    if tax["home_loan_credit"] and form.loans:
        credits.append(("Tax Credit for interest paid on low-cost housing loan u/s 63A", val(form.loans.home_loan_markup)))
    if credits:
        step(["Tax Chargeable / Payments", "Allowances, Reductions and Credits"], "Tax credits",
             [_cell(None, 0, v, k, find=k) for k, v in credits],
             add={"button": "+ Credits", "items": [k for k, _ in credits]})

    # ── Tax chargeable: adjustable withholding taxes ──
    # (section, taxable amount or None, tax). IRIS marks a row in error when Taxable Amount is empty and may
    # drop the tax (seen live on 23 Nov 2026 for 236K), so the taxable amount is filled wherever SAHARA knows it.
    wht: list[tuple[str, Optional[float], float]] = []
    if tax["telecom_tax"]:
        wht.append(("Cellphone Bill u/s 236(1)(a)", None, tax["telecom_tax"]))
        manual.append("Withholding Tax → Cellphone Bill u/s 236(1)(a): type the total of your phone bills in "
                      "Taxable Amount (IRIS may already show it from your operator's records)")
    elec = tax["electricity_tax_adjustable"] + tax["electricity_minimum_tax"]
    if elec:
        wht.append(("Electricity Bill of Domestic Consumer u/s 235", None, elec))
        manual.append("Withholding Tax → Electricity Bill u/s 235: type the total of your electricity bills "
                      "in Taxable Amount")
    for p in form.properties:
        if p.state == "bought" and val(p.advance_tax_236k):
            wht.append(("Purchase / Transfer of Immovable Property u/s 236K", val(p.cost) or None,
                        val(p.advance_tax_236k)))
        if p.state == "sold" and val(p.advance_tax_236c):
            wht.append(("Sale / Transfer of Immovable Property u/s 236C", val(p.sale_price) or None,
                        val(p.advance_tax_236c)))
    for v in form.vehicles:
        if val(v.token_tax_234):
            wht.append(("Private Vehicle Tax u/s 234", None, val(v.token_tax_234)))
        if v.state == "bought" and val(v.advance_tax_231b):
            manual.append(f"Tax Chargeable → Withholding Tax → + Section: {v.label or 'vehicle'} registration "
                          f"u/s 231B (pick the engine-size line), tax {_n(val(v.advance_tax_231b)):,}")
    if wht:
        cells = []
        for item, taxable, amount in wht:
            if taxable:
                cells.append(_cell(None, 0, taxable, f"{item}: taxable amount", find=item))
            cells.append(_cell(None, 1, amount, f"{item}: tax paid", find=item))
        # The same section can appear twice (two properties); the extension fills rows in order of appearance.
        step(["Tax Chargeable / Payments", "Withholding Tax"], "Tax already paid (adjustable)", cells,
             add={"button": "+ Section", "section": "Adjustable Tax", "items": [w[0] for w in wht]})
        manual.append("Withholding Tax: each section asks for the withholding agent's name and NTN, as on the "
                      "certificate or challan")
    if tax["other_tax_paid"]:
        manual.append(f"Other advance tax paid by challan: {_n(tax['other_tax_paid']):,} (add with its CPR number)")

    # ── Wealth statement ──
    if wealth and form.wealth:
        exp: dict[str, int] = {}
        for label, amount in wealth["iris_expenses"].items():
            item = EXPENSE_ITEMS.get(label)
            if item and amount:
                exp[item] = exp.get(item, 0) + _n(amount)
        family = _n(wealth["iris_expenses"].get(FAMILY_HEAD, 0))
        step(["116 - Wealth Statement", "Reconciliation of Net Assets"], "Reconciliation of net assets",
             [_cell("703002", 0, wealth["opening_net_assets"], "Net assets on 30 June 2025 (previous year)"),
              _cell("7088", 0, family, "Contribution in expenses by family members")]
             + [_cell(None, 0, v, k, find=k) for k, v in exp.items()],
             add={"button": "+ Expenses", "items": list(exp)} if exp else None)
        manual.append("Wealth Statement → Personal Assets / Liabilities: add each asset at cost "
                      "(bank accounts, vehicles, property, gold, household effects) with its details")
        manual.append("Press CALCULATE, then check the Unreconciled Amount (703000) is 0")

    manual.append("Check every figure against your documents, then Save. Submit is always your decision.")

    return {
        "schema": SCHEMA,
        "tax_year": 2026,
        "return": "114(1)",
        "sources": sources,
        "resident": True,
        "steps": steps,
        "manual": list(dict.fromkeys(manual)),
        "expect": {"total_tax": _n(tax["total_tax"]), "tax_paid": _n(tax["tax_paid"]),
                   "balance": _n(tax["balance"]), "taxable_income": _n(tax["taxable_income"])},
    }
