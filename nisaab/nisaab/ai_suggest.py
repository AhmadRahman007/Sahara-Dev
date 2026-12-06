"""Category suggestions for postings the keyword rules could not settle, from SAHARA's own Qwen3-VL server.

Replaces the character CNN (version 0.3), which scored below the keyword rules on every real-statement set
(83.6% vs 98.2% on the public regression set, 67.1% vs 97.2% on the external exhibits; see RESULTS.md).

The server is services/reader_vlm (POST /classify). Its URL and token come from the environment:
    NISAAB_AI_URL    e.g. https://<you>--sahara-reader-reader-web.us-east.modal.run
    NISAAB_AI_TOKEN  the reader's READER_TOKEN
Without them, or if the server cannot be reached, no suggestions are made and those postings go to review.
Only the narration, direction and amount of each posting are sent; no names, account numbers or balances.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Callable

from .categories import INFLOWS, OUTFLOWS
from .ledger import Transaction

# What each category means, sent with every request so the model and the rules share one definition.
DESCRIPTIONS = {
    "salary": "salary or wages paid by an employer",
    "business_receipt": "money received from customers for goods or services (shop, trade, invoice payments)",
    "bank_profit": "profit or interest paid by the bank on this account",
    "dividend": "dividend or mutual fund payout",
    "asset_sale_proceeds": "money from selling an asset such as a plot, car or shares",
    "gift_received": "a gift received from a person",
    "loan_received": "a loan received",
    "foreign_remittance": "money sent from abroad (home remittance, inward remittance)",
    "refund": "a refund, reversal or chargeback of an earlier payment",
    "other_in": "money in whose purpose is unclear",
    "household_expense": "personal or household spending: groceries, shopping, rent, school fees, card purchases",
    "utility_bill": "electricity, gas, water, phone or internet bill",
    "tax_paid": "income tax or withholding tax deducted or paid (WHT, advance tax)",
    "zakat": "zakat deducted or paid",
    "donation": "a donation to a charity",
    "asset_purchase": "buying an asset such as a plot, car or gold",
    "gift_given": "a gift given to a person",
    "loan_given_or_repaid": "a loan given to someone, or a loan repayment",
    "investment": "investment: pension fund (VPS), mutual fund, shares (PSX/NCCPL), savings certificates",
    "cash_withdrawal": "cash withdrawn (ATM or counter)",
    "other_out": "bank charges and fees, or money out whose purpose is unclear",
    "own_transfer": "a transfer between the account holder's own accounts",
}

Suggester = Callable[[list[Transaction]], dict]


def _request(url: str, token: str, items: list[dict], timeout: int) -> list[dict]:
    body = {"items": items,
            "categories": {"in": {c: DESCRIPTIONS[c] for c in (*INFLOWS, "own_transfer")},
                           "out": {c: DESCRIPTIONS[c] for c in (*OUTFLOWS, "own_transfer")}}}
    req = urllib.request.Request(url.rstrip("/") + "/classify", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r).get("results", [])


def _say(why: str) -> None:
    """One line on the service's console when the AI gives nothing (no posting data in it)."""
    print("Nisaab AI suggestions:", why, file=sys.stderr, flush=True)


def remote_suggester(url: str | None = None, token: str | None = None, batch: int = 40,
                     timeout: int = 150) -> Suggester | None:
    """A function rows -> {id: {category, alternative, confidence}}, or None when no server is configured."""
    url = url or os.environ.get("NISAAB_AI_URL")
    token = token or os.environ.get("NISAAB_AI_TOKEN")
    if not url or not token:
        return None

    def suggest(rows: list[Transaction]) -> dict:
        # The same words in the same direction get one question and one answer: a monthly "Bill Payment Foodpanda"
        # is asked about once, so every month gets the same suggestion (and the server does less work).
        groups: dict[tuple, list[Transaction]] = {}
        for t in rows:
            groups.setdefault((" ".join(t.narration.upper().split()), bool(t.credit)), []).append(t)
        firsts = [g[0] for g in groups.values()]
        answers: dict = {}
        for i in range(0, len(firsts), batch):
            part = firsts[i:i + batch]
            items = [{"id": t.id, "narration": t.narration, "direction": "in" if t.credit else "out",
                      "amount": float(t.credit or t.debit)} for t in part]
            results = []
            for attempt in range(2):  # one quick retry: a refused or dropped connection often works the second time
                try:
                    results = _request(url, token, items, timeout)
                    break
                except TimeoutError:  # the server took too long (cold start): don't wait a second time
                    _say(f"no answer within {timeout} s (the reader on Modal may still be starting): press Balance again")
                    break
                except Exception as e:  # unreachable server: those postings simply go to review
                    _say(f"could not reach the reader: {type(e).__name__}: {getattr(e, 'code', '') or e}"[:200])
                    results = []
            for r in results:
                answers[str(r.get("id"))] = r
        out: dict = {}
        for group in groups.values():
            r = answers.get(group[0].id)
            if r:
                for t in group:
                    out[t.id] = {**r, "id": t.id}
        return out

    return suggest


def checked(t: Transaction, raw: dict | None) -> dict | None:
    """Keep a suggestion only if its categories exist and fit the posting's direction."""
    if not raw:
        return None
    allowed = (*(INFLOWS if t.credit else OUTFLOWS), "own_transfer")
    category, alternative = raw.get("category"), raw.get("alternative")
    if category not in allowed:
        return None
    try:
        confidence = min(max(float(raw.get("confidence", 0)), 0.0), 1.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return {"category": category, "alternative": alternative if alternative in allowed else None,
            "confidence": confidence}
