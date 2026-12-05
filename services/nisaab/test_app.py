"""The Nisaab service asks SAHARA's AI once per set of statements: the page sends the first answers back on every
re-run while the user confirms postings (4 Dec 2026: 30+ clicks each asked Modal again and the runs queued up).
Run: cd services/nisaab && python -m pytest -q test_app.py"""
from fastapi.testclient import TestClient

import app as svc

STATEMENT = {"account_id": "HBL", "opening_balance": 10000, "closing_balance": 3000, "transactions": [
    {"id": "t1", "date": "2025-07-26", "narration": "Bill Payment Foodpanda", "debit": 7000, "credit": 0, "balance": 3000}]}
BODY = {"statements": [STATEMENT], "documents": [], "opening_wealth": {
    "tax_year": 2026, "taxpayer_type": "salaried", "closing_date": "2026-06-30",
    "opening": {"cash": 0, "assets": {}, "liabilities": {}}, "closing": {"cash": 0, "assets": {}, "liabilities": {}}}}


def test_ai_is_asked_once_and_its_answers_reused(monkeypatch):
    calls = []

    def remote(rows):
        calls.append([t.id for t in rows])
        return {t.id: {"category": "household_expense", "alternative": "other_out", "confidence": 0.8} for t in rows}

    monkeypatch.setattr(svc, "remote_suggester", lambda: remote)
    c = TestClient(svc.app)
    first = c.post("/analyse", json=BODY).json()
    assert calls == [["t1"]]
    assert first["ai_suggestions"]["t1"]["category"] == "household_expense"
    again = c.post("/analyse", json={**BODY, "ai_suggestions": first["ai_suggestions"]}).json()
    assert calls == [["t1"]], "the second run must not ask the AI again"
    assert again["ledger"][0]["suggested_category"] == first["ledger"][0]["suggested_category"]


def test_without_an_ai_server_nothing_is_suggested(monkeypatch):
    monkeypatch.setattr(svc, "remote_suggester", lambda: None)
    r = TestClient(svc.app).post("/analyse", json=BODY).json()
    assert r["ai_suggestions"] == {}
    assert r["review_queue"]["posting_count"] == 1
