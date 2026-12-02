"""The return service on the golden form: calculated, with an IRIS plan; and a bad form comes back invalid."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import app

client = TestClient(app)
GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "tax-Calculations" / "golden_form.json").read_text())


def test_golden_form_is_calculated_with_an_iris_plan():
    r = client.post("/run", json={"form": {**GOLDEN, "confirmed": True}}).json()
    assert r["status"] == "calculated", r
    plan = r["iris_plan"]
    assert plan["schema"].startswith("sahara-iris-autofill/")
    assert plan["tax_year"] == 2026
    codes = {c.get("code") for s in plan["steps"] for c in s["cells"]}
    assert "1009" in codes and "64020004" in codes


def test_unconfirmed_form_asks_for_confirmation_first():
    r = client.post("/run", json={"form": {**GOLDEN, "confirmed": False}}).json()
    assert r["status"] == "needs_confirmation"
    assert r["summary"] and "iris_plan" not in r


def test_negative_amount_is_invalid_not_a_crash():
    form = json.loads(json.dumps(GOLDEN))
    form["employers"][0]["tax_deducted"] = -5
    r = client.post("/run", json={"form": form}).json()
    assert r["status"] == "invalid"
    assert any(e["field"].startswith("employers.0.tax_deducted") for e in r["errors"])
