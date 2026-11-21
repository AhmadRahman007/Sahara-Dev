"""Run with:  python -m pytest -q test_iris_autofill.py

Checks the autofill plan against the real IRIS 2.0 screens captured on 21 Nov 2026 (extension/fixtures):
every row code and every picker item the plan uses must exist on those screens.
"""
import copy
import json
import re
from pathlib import Path

import pytest

from form import TaxForm, run
from iris_autofill import autofill_plan, EXPENSE_ITEMS, FINAL_TAX_ITEMS

HERE = Path(__file__).parent
FIXTURES = HERE.parent / "extension" / "fixtures"
GOLDEN = json.loads((HERE / "golden_form.json").read_text())


def plan(changes=None):
    f = copy.deepcopy(GOLDEN)
    for k, v in (changes or {}).items():
        f[k] = v
    form = TaxForm.model_validate(f)
    r = run(form)
    assert r["status"] == "calculated", (r["missing"], r["errors"])
    return autofill_plan(form, r), r


def cells(p, screen_last):
    s = next(s for s in p["steps"] if s["screen"][-1] == screen_last)
    return s["cells"]


def _fixture_text():
    if not FIXTURES.exists():
        pytest.skip("IRIS fixtures not present")
    html = ""
    for f in FIXTURES.glob("iris_*.json"):
        for fr in json.loads(f.read_text())["frames"]:
            html += fr["html"]
    return html


def test_golden_salary_split_keeps_gross():
    p, r = plan()
    c = {(x.get("code"), x["col"]): x["value"] for x in cells(p, "Salary")}
    assert c[("1009", 0)] + c[("1049", 0)] == r["tax"]["gross_salary"]
    assert c[("1049", 2)] == r["tax"]["exempt_medical"]


def test_golden_tax_deducted_and_expectations():
    p, r = plan()
    c = {(x["code"], x["col"]): x["value"] for x in cells(p, "Tax Deductions")}
    assert c[("64020004", 1)] == r["tax"]["employer_tax"]
    assert p["expect"]["balance"] == r["tax"]["balance"]
    assert p["sources"] == ["Income from Salary"]


def test_no_zero_cells_and_never_submit():
    p, _ = plan()
    assert all(c["value"] for s in p["steps"] for c in s["cells"])
    assert any("Submit is always your decision" in m for m in p["manual"])


def test_every_code_exists_on_captured_iris_screens():
    html = _fixture_text()
    p, _ = plan()
    codes = {c["code"] for s in p["steps"] for c in s["cells"] if "code" in c}
    for code in codes:
        assert f'id="{code}"' in html, code


def test_every_picker_item_exists_on_captured_iris_screens():
    html = re.sub(r"\s+", " ", _fixture_text()).replace("&amp;", "&")
    p, _ = plan()
    items = {i for s in p["steps"] if s.get("add") for i in s["add"]["items"]}
    items |= set(EXPENSE_ITEMS.values()) | set(FINAL_TAX_ITEMS.values())
    for item in items:
        assert item in html, item
