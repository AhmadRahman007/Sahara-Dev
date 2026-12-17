"""Run with:  python -m pytest -q"""
import copy
import json
from pathlib import Path

from form import TaxForm, process_tax_return

GOLDEN = json.loads((Path(__file__).parent / "golden_form.json").read_text())


def draft(changes=None):
    f = copy.deepcopy(GOLDEN)
    for k, v in (changes or {}).items():
        f[k] = v
    r = process_tax_return(TaxForm.model_validate(f))
    assert r["status"] == "calculated", (r["missing"], r["errors"])
    return r["draft"], r


def section(d, sid):
    return next((s for s in d["sections"] if s["id"] == sid), None)


def lines(d, sid):
    s = section(d, sid)
    return {l["label"]: l["value"] for l in s["lines"]} if s else {}


def test_draft_only_after_calculation():
    r = process_tax_return(TaxForm.model_validate(dict(GOLDEN, confirmed=False)))
    assert r["status"] == "needs_confirmation" and r["draft"] is None


def test_golden_salary_and_computation():
    d, r = draft()
    sal = lines(d, "salary")
    assert sal["Employer: pay, wages and other remuneration (gross salary)"] == 3_060_000
    assert sal["Employer: medical allowance exempt (Second Schedule, Part I, cl. 139)"] == 180_000
    assert sal["Income from salary, all employers"] == 2_880_000
    comp = lines(d, "computation")
    assert comp["Taxable income"] == 2_870_500
    assert comp["Total tax chargeable"] == 270_215
    assert comp["Tax already deducted or paid"] == 317_400
    assert comp["Tax overpaid (refundable)"] == 47_185
    assert d["outcome"] == "refund" and d["balance"] == -47_185


def test_golden_adjustable_taxes_and_allowances():
    d, _ = draft()
    adj = lines(d, "adjustable")
    assert adj["Salary, s.149 (Employer)"] == 272_400
    assert adj["Plot: purchase, s.236K"] == 45_000
    assert sum(adj.values()) == 317_400                   # every rupee of tax paid has a line
    assert lines(d, "allowances") == {"Zakat paid under the Zakat and Ushr Ordinance (s.60)": 9_500}
    assert section(d, "credits") is None and section(d, "final") is None and section(d, "property") is None


def test_golden_wealth_statement():
    d, r = draft()
    rec = lines(d, "reconciliation")
    assert rec["Net assets on 30 June 2025"] == 6_380_400
    assert rec["Net assets on 30 June 2026"] == 7_913_500
    assert rec["Unreconciled amount"] == 0
    exp = lines(d, "expenses")
    assert exp["Total personal expenses"] == 1_526_900
    assert exp["Donation, Zakat, annuity, profit on debt, life insurance, tax, etc."] == 326_900
    assert lines(d, "assets")["Property (non-business): Plot"] == "0 → 3,000,000"
    assert d["wealth_balanced"] is True


def test_golden_documents():
    d, _ = draft()
    names = [x["name"] for x in d["documents"]]
    assert names[0].startswith("Salary certificate")
    assert "Bank's Zakat deduction certificate" in names
    assert "Tax challans (CPR) for property purchase / sale" in names
    assert "Last year's wealth statement" in names
    assert len(names) == len(set(names))
    assert "six years" in d["documents_note"] and "s.174(3)" in d["documents_note"]
    assert any("NTN" in x for x in d["enter_yourself"])


def test_rent_bank_profit_donations():
    d, r = draft({"answers": dict(GOLDEN["answers"], other_income=True),
                  "other_income": {"rent": {"rent_received": 600000, "tax_deducted_by_tenant": 30000},
                                   "bank_profit": {"amount": 100000, "tax_deducted": 20000}},
                  "contributions": {"zakat_deducted": 9500, "donations": 50000, "vps_contribution": 0},
                  "wealth": None, "confirmed": True})
    prop = lines(d, "property")
    assert prop["Rent received"] == 600_000 and prop["Income from property"] == 480_000
    fin = lines(d, "final")
    assert fin["Bank profit: amount received"] == 100_000 and fin["Bank profit: tax deducted at source"] == 20_000
    assert lines(d, "adjustable")["Rent of property, s.155"] == 30_000
    assert lines(d, "credits")["Charitable donations (s.61): amount donated"] == 50_000
    assert section(d, "assets") is None                   # no wealth statement entered here
    assert lines(d, "computation")["Total tax chargeable"] == r["tax"]["total_tax"]


def test_payable_says_psid():
    d, _ = draft({"employers": [dict(GOLDEN["employers"][0], tax_deducted=100000)]})
    comp = next(s for s in d["sections"] if s["id"] == "computation")["lines"][-1]
    assert comp["label"] == "Tax payable with the return" and "PSID" in comp["note"]
    assert d["outcome"] == "payable"
