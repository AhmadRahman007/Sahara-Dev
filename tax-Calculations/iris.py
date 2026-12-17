"""
The IRIS filing draft: what to type into each IRIS screen, and which documents to keep.

Built from the confirmed form and the calculation (never recalculates anything). It follows the
order of the IRIS return for a salaried individual (Form 114(I) declaration, then the return and the
wealth statement, s.114 and s.116):

    Income (salary, property, other sources)  ->  Deductible allowances  ->  Tax credits
    ->  Final taxes  ->  Adjustable (withholding) taxes  ->  Computation  ->  Wealth statement
    (assets, liabilities, personal expenses, reconciliation)

Field names are IRIS's headings in plain words with the section of the law, not IRIS line codes:
the codes change between years, so the user matches them on screen. Everything SAHARA did not
collect (identity details, employer NTN, IBAN, addresses, registration numbers) is listed under
"Enter yourself in IRIS".

Documents are not uploaded with the return; they must be kept for six years after the tax year
(s.174(3)) and produced if the Commissioner asks.
"""
from __future__ import annotations

from typing import Any, Optional

from form import TaxForm, val
from wealth import ASSET_HEADS, LIABILITY_HEADS

Line = dict[str, Any]


def _line(label: str, value: Any, note: Optional[str] = None) -> Line:
    out: Line = {"label": label, "value": value}
    if note:
        out["note"] = note
    return out


def _n(x) -> int:
    return int(round(float(x or 0)))


def build_iris_draft(form: TaxForm, result: dict) -> dict:
    tax: dict = result["tax"]
    wealth: Optional[dict] = result.get("wealth")
    a = form.answers
    sections: list[dict] = []
    docs: list[dict] = []
    yourself: list[str] = [
        "Personal details: name, CNIC, address and contact details as in NADRA's record",
        "Your bank accounts (IBAN) in your IRIS profile",
    ]

    def doc(name: str, supports: str):
        docs.append({"name": name, "supports": supports})

    # ── Income from salary (Form 114(I) and the Salary screen) ──
    salary: list[Line] = []
    for i, e in enumerate(tax["employers"]):
        name = e["label"] or f"Employer {i + 1}"
        salary.append(_line(f"{name}: pay, wages and other remuneration (gross salary)", _n(e["gross_salary"])))
        if e["exempt_medical"]:
            salary.append(_line(f"{name}: medical allowance exempt (Second Schedule, Part I, cl. 139)",
                                _n(e["exempt_medical"]), "Up to 10% of basic salary"))
        salary.append(_line(f"{name}: taxable salary", _n(e["salary_income"])))
    salary.append(_line("Income from salary, all employers", _n(tax["salary_income"])))
    sections.append({"id": "salary", "title": "Income from salary", "where": "Salary screen and Form 114(I)",
                     "lines": salary})
    yourself.append("Each employer's name and NTN (on the salary certificate)")
    doc("Salary certificate from each employer (July 2025 to June 2026)", "Salary and tax deducted u/s 149")

    # ── Income from property ──
    if form.other_income and form.other_income.rent and a.other_income:
        r = form.other_income.rent
        rent = val(r.rent_received)
        lines = [_line("Rent received", _n(rent)),
                 _line("Repairs allowance, one-fifth of rent (s.15A(1)(a))", _n(rent / 5))]
        for label, amt in [("Property tax / local rates", r.property_tax), ("Insurance premium", r.insurance),
                           ("Profit on loan for the property", r.loan_profit),
                           ("Collection and admin costs (up to 4% of rent)", r.admin_costs),
                           ("Other allowed deductions", r.other_deductions)]:
            if val(amt):
                lines.append(_line(label, _n(val(amt))))
        lines.append(_line("Income from property", _n(tax["property_income"])))
        sections.append({"id": "property", "title": "Income from property", "where": "Property screen",
                         "lines": lines})
        yourself.append("The rented property's address, and the tenant's name and CNIC / NTN")
        doc("Tenancy agreement and record of rent received", "Income from property")
        doc("Tenant's certificate of tax deducted u/s 155", "Adjustable tax on rent")

    # ── Other sources (taxable gifts / loans, s.39) ──
    if tax["other_sources_income"]:
        sections.append({"id": "other_sources", "title": "Income from other sources", "where": "Other Sources screen",
                         "lines": [_line("Gifts / loans taxable as income (s.39)", _n(tax["other_sources_income"]),
                                         "Not from a relative, or not received through a bank from an NTN holder")]})

    # ── Deductible allowances ──
    allowances: list[Line] = []
    if tax["zakat"]:
        allowances.append(_line("Zakat paid under the Zakat and Ushr Ordinance (s.60)", _n(tax["zakat"])))
        doc("Bank's Zakat deduction certificate", "Zakat (s.60)")
    if tax["school_fee_allowance"]:
        allowances.append(_line("Education expenses / tuition fees (s.60D)", _n(tax["school_fee_allowance"]),
                                f"{form.family.children if form.family else 0} children"))
        doc("School fee receipts showing the school's NTN", "Education expenses (s.60D)")
        yourself.append("The school's name and NTN, and each child's details, for the s.60D allowance")
    if allowances:
        sections.append({"id": "allowances", "title": "Deductible allowances", "where": "Deductible Allowances screen",
                         "lines": allowances})

    # ── Tax credits ──
    credits: list[Line] = []
    ct = form.contributions
    if tax["donation_credit"] and ct:
        credits.append(_line("Charitable donations (s.61): amount donated",
                             _n(val(ct.donations) + val(ct.donations_to_associate))))
        credits.append(_line("Charitable donations (s.61): tax credit", _n(tax["donation_credit"])))
        doc("Donation receipts from approved organisations (paid by bank / cheque)", "Tax credit s.61")
        yourself.append("Each organisation's name and NTN for donations")
    if tax["vps_credit"] and ct:
        credits.append(_line("Contribution to approved pension fund (s.63): amount", _n(val(ct.vps_contribution))))
        credits.append(_line("Contribution to approved pension fund (s.63): tax credit", _n(tax["vps_credit"])))
        doc("Pension fund manager's contribution certificate", "Tax credit s.63")
    if tax["home_loan_credit"] and form.loans:
        credits.append(_line("Profit on loan for house construction / purchase (s.63A): markup paid",
                             _n(val(form.loans.home_loan_markup))))
        credits.append(_line("Profit on loan for house construction / purchase (s.63A): tax credit",
                             _n(tax["home_loan_credit"])))
        doc("Lender's certificate of markup paid", "Tax credit s.63A")
    if credits:
        sections.append({"id": "credits", "title": "Tax credits", "where": "Tax Credits screen", "lines": credits})

    # ── Final taxes ──
    if tax["final_taxes"]:
        lines = []
        for ft in tax["final_taxes"]:
            if ft["label"].startswith("Capital gain"):
                # shares / mutual funds (s.37A): IRIS takes these on the Capital Gain screen
                lines.append(_line(f"{ft['label']}: gain", _n(ft["amount"]), "Capital Gain screen (securities)"))
                lines.append(_line(f"{ft['label']}: tax deducted by NCCPL / the fund", _n(ft["deducted"]),
                                   "From the NCCPL capital gains certificate"))
                continue
            if ft["label"].startswith("Property gain"):
                # property sold (s.37(1A)): IRIS works the tax out itself on the Capital Gain screen (4042)
                lines.append(_line(f"{ft['label']}: gain", _n(ft["amount"]),
                                   f"Capital Gain screen (4042): tax at {ft['rate']}% = Rs {_n(ft['tax']):,}"))
                continue
            lines.append(_line(f"{ft['label']}: amount received", _n(ft["amount"])))
            lines.append(_line(f"{ft['label']}: tax deducted at source", _n(ft["deducted"]),
                               f"Final tax at {ft['rate']}%" + (f"; Rs {_n(ft['shortfall']):,} still due"
                                                                 if ft["shortfall"] else "")))
        sections.append({"id": "final", "title": "Final taxes (not added to taxable income)",
                         "where": "Final / Fixed Tax screen", "lines": lines})
        withheld = any(not ft["label"].startswith(("Capital gain", "Property gain")) for ft in tax["final_taxes"])
        if withheld:
            doc("Bank's annual certificate of profit and tax deducted (s.151)", "Final tax on bank profit")
        if form.other_income and form.other_income.dividends:
            doc("Dividend tax certificates (s.150)", "Final tax on dividends")
        if form.other_income and form.other_income.securities_sold:
            doc("NCCPL capital gains certificate, or the mutual fund's capital gains statement",
                "Gain on shares / mutual fund units sold and the tax deducted (s.37A)")
        if withheld:
            yourself.append("Each bank or company's name and NTN for the tax deducted at source")

    # ── Adjustable taxes (withholding) ──
    adj: list[Line] = []
    for e in tax["employers"]:
        adj.append(_line(f"Salary, s.149 ({e['label'] or 'employer'})", _n(e["tax_deducted"])))
    if tax["rent_tax_deducted"]:
        adj.append(_line("Rent of property, s.155", _n(tax["rent_tax_deducted"])))
    if tax["telecom_tax"]:
        adj.append(_line("Mobile phone and internet bills / top-ups, s.236", _n(tax["telecom_tax"])))
        doc("Mobile operator's annual tax certificate", "Adjustable tax s.236")
    elec = tax["electricity_tax_adjustable"] + tax["electricity_minimum_tax"]
    if elec:
        adj.append(_line("Electricity bills (domestic), s.235", _n(elec),
                         f"Rs {_n(tax['electricity_minimum_tax']):,} of this is minimum tax and cannot be refunded"))
        doc("Electricity bills showing income tax charged", "Tax s.235")
        yourself.append("Each electricity bill's reference number (consumer ID)")
    for v in form.vehicles:
        name = v.label or "Vehicle"
        if v.state == "bought" and val(v.advance_tax_231b):
            adj.append(_line(f"{name}: registration / transfer, s.231B", _n(val(v.advance_tax_231b))))
        if val(v.token_tax_234):
            adj.append(_line(f"{name}: tax with token tax, s.234", _n(val(v.token_tax_234))))
    if any(val(v.advance_tax_231b) or val(v.token_tax_234) for v in form.vehicles):
        doc("Excise challans for vehicle registration / transfer and token tax", "Tax s.231B / s.234")
        yourself.append("Each vehicle's registration number for the vehicle taxes")
    for p in form.properties:
        name = p.label or "Property"
        if p.state == "bought" and val(p.advance_tax_236k):
            adj.append(_line(f"{name}: purchase, s.236K", _n(val(p.advance_tax_236k))))
        if p.state == "sold" and val(p.advance_tax_236c):
            adj.append(_line(f"{name}: sale, s.236C", _n(val(p.advance_tax_236c)),
                             "Minimum tax: bought and sold in the same year" if p.bought_this_year else None))
    if any(val(p.advance_tax_236k) or val(p.advance_tax_236c) for p in form.properties):
        doc("Tax challans (CPR) for property purchase / sale", "Tax s.236K / s.236C")
        yourself.append("The CPR number on each property tax challan")
    if tax["other_tax_paid"]:
        adj.append(_line("Other advance tax paid by challan", _n(tax["other_tax_paid"])))
        doc("Challans (CPR) for any other tax paid", "Other tax paid")
    sections.append({"id": "adjustable", "title": "Tax already deducted or paid (adjustable)",
                     "where": "Adjustable Tax screen (Tax Chargeable / Payments)", "lines": adj,
                     "note": "For each, IRIS asks for the withholding agent's name and NTN / CNIC, as on the "
                             "certificate or challan."})

    # ── Computation ──
    comp = [_line("Taxable income", _n(tax["taxable_income"])),
            _line("Tax on taxable income (salaried slabs)", _n(tax["slab_tax"]))]
    if tax["surcharge"]:
        comp.append(_line("Surcharge, 9% (taxable income above Rs 10 million)", _n(tax["surcharge"])))
    total_credits = tax["donation_credit"] + tax["vps_credit"] + tax["home_loan_credit"]
    if total_credits:
        comp.append(_line("Less tax credits", _n(total_credits)))
    if tax["final_tax_total"]:
        comp.append(_line("Final taxes", _n(tax["final_tax_total"])))
    comp.append(_line("Total tax chargeable", _n(tax["total_tax"])))
    comp.append(_line("Tax already deducted or paid", _n(tax["tax_paid"])))
    balance = _n(tax["balance"])
    comp.append(_line("Tax overpaid (refundable)" if balance < 0 else "Tax payable with the return" if balance > 0
                      else "Balance", abs(balance),
                      "Pay it by creating a PSID in IRIS before submitting" if balance > 0 else
                      "Not paid automatically: apply for the refund in IRIS within three years (s.170); FBR "
                      "first sets it off against any other tax you owe" if balance < 0 else None))
    sections.append({"id": "computation", "title": "Computation (IRIS works this out; check it matches)",
                     "where": "Computation screen", "lines": comp})

    # ── Wealth statement ──
    if wealth and form.wealth:
        w = form.wealth
        lines = []
        for x in w.assets:
            label = f"{ASSET_HEADS[x.head or 'other']}: {x.description or 'item'}"
            lines.append(_line(label, f"{_n(val(x.opening)):,} → {_n(val(x.closing)):,}"))
        sections.append({"id": "assets", "title": "Wealth statement: assets (at cost)",
                         "where": "Wealth Statement, assets (30 June 2025 → 30 June 2026)", "lines": lines,
                         "note": "Declare everything at what you paid, never today's value."})
        if w.liabilities:
            sections.append({"id": "liabilities", "title": "Wealth statement: liabilities",
                             "where": "Wealth Statement, liabilities (30 June 2025 → 30 June 2026)",
                             "lines": [_line(f"{LIABILITY_HEADS[x.head or 'loan']}: {x.description or 'item'}",
                                             f"{_n(val(x.opening)):,} → {_n(val(x.closing)):,}")
                                       for x in w.liabilities]})
        sections.append({"id": "expenses", "title": "Personal expenses for the year",
                         "where": "Wealth Statement, personal expenses",
                         "lines": [_line(k, _n(v)) for k, v in wealth["iris_expenses"].items() if v]
                         + [_line("Total personal expenses", _n(wealth["iris_expenses_total"]))],
                         "note": "Enter 0 in every head not listed here."})
        rec = [_line("Net assets on 30 June 2025", _n(wealth["opening_net_assets"]))]
        rec += [_line(f"Inflow: {k}", _n(v)) for k, v in wealth["inflows"].items()]
        rec += [_line(f"Outflow: {k}", _n(v)) for k, v in wealth["outflows"].items()]
        rec.append(_line("Net assets on 30 June 2026", _n(wealth["declared_closing"])))
        rec.append(_line("Unreconciled amount", _n(wealth["gap"]),
                         "Must be 0 before IRIS lets you submit" if wealth["status"] == "balanced" else
                         "Not 0: fix the wealth statement before filing"))
        sections.append({"id": "reconciliation", "title": "Wealth reconciliation", "where": "Wealth Statement, reconciliation",
                         "lines": rec})
        doc("Bank statements for every account, 1 July 2025 to 30 June 2026", "Bank balances in the wealth statement")
        if form.answers.filed_last_year:
            doc("Last year's wealth statement", "Opening figures (30 June 2025)")
        if form.vehicles:
            doc("Vehicle registration books and purchase / sale papers", "Vehicles in the wealth statement")
        if form.properties:
            doc("Property transfer deeds or allotment letters", "Property in the wealth statement")
            yourself.append("Each property's address, area and your share, for the wealth statement")
        if w.liabilities:
            doc("Loan agreements and balance statements", "Liabilities in the wealth statement")
        if a.gifts:
            doc("Gift deeds and bank transfer proof; succession papers for inheritance", "Gifts and inheritance")
        if form.other_income and form.other_income.remittances:
            doc("Bank's proceeds realisation certificate (PRC) for remittances", "Remittances from abroad")

    if form.salary_extras and form.salary_extras.arrears:
        doc("Employer's breakdown of arrears by year, and those years' returns", "Arrears (s.12(7))")

    seen = set()
    docs = [d for d in docs if not (d["name"] in seen or seen.add(d["name"]))]
    yourself = list(dict.fromkeys(yourself))

    return {
        "title": "IRIS filing draft, tax year 2026",
        "outcome": tax["outcome"],
        "balance": balance,
        "wealth_balanced": bool(wealth and wealth["status"] == "balanced"),
        "deadline": "31 October 2026 (extended by FBR from 30 September 2026); check IRIS for any later change",
        "steps": [
            "Log in to IRIS (iris.fbr.gov.pk) with your CNIC and password.",
            "Declaration → Return of Income (114(1)) for tax year 2026; fill Form 114(I) for salaried persons.",
            "Enter each section below on its IRIS screen; IRIS works out the computation.",
            "Fill the wealth statement (116) and check the unreconciled amount is 0.",
            "If tax is payable, create a PSID and pay it before you submit.",
            "If you overpaid, the return shows the refund; apply for it separately in IRIS (s.170) if you want "
            "it paid out.",
            "Submit both the return and the wealth statement, then download the acknowledgement.",
        ],
        "sections": sections,
        "documents": docs,
        "documents_note": "Nothing is uploaded with the return. Keep these for six years after the tax year "
                          "(s.174(3)); FBR can ask for them.",
        "enter_yourself": yourself,
        # Things the calculation flagged (e.g. a capital gain it doesn't compute): check before filing
        "checks": list(dict.fromkeys([str(n) for n in tax.get("notes") or []]
                                     + [w["message"] for w in result.get("warnings") or []])),
        "disclaimer": "A draft prepared from what you entered. Check every figure against your documents and the "
                      "IRIS screens before you submit; SAHARA is not a tax adviser.",
    }
