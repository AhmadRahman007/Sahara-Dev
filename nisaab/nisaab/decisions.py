"""Bind a reviewer's category selection and evidence reference to an exact posting."""
import hashlib
import json
from collections.abc import Sequence

from .ledger import CategorisedTransaction, Transaction, identifier, paisa


def posting_fingerprint(transaction: Transaction) -> str:
    """Return a SHA-256 hex digest of v1 posting fields; monetary units are integer paisas.

    All text, including the narration, is preserved exactly as read from the ledger.
    The fingerprint detects changes and identifies no reviewer or evidence document.
    """
    payload = [
        "nisaab.posting.v1",
        transaction.id,
        transaction.account_id,
        transaction.date,
        transaction.narration,
        paisa(transaction.debit),
        paisa(transaction.credit),
        None if transaction.balance is None else paisa(transaction.balance),
    ]
    canonical = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def resolve_decisions(rows: Sequence[Transaction], context: dict) -> dict:
    """Validate category decisions and merge them into a copy of the legacy override map."""
    indexed = {row.id: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate transaction ID")
    if not isinstance(context, dict):
        raise ValueError("Analysis context must be an object")
    legacy = context.get("category_overrides", {})
    decisions = context.get("category_decisions", {})
    if not isinstance(legacy, dict) or not isinstance(decisions, dict):
        raise ValueError("Category decisions and overrides must be keyed by posting ID")

    merged = dict(legacy)
    validated = {}
    for posting_id, category in legacy.items():
        if posting_id not in indexed:
            raise ValueError("Category override has unknown transaction ID")
        CategorisedTransaction(indexed[posting_id], category, 1, source="user")

    for posting_id, decision in decisions.items():
        if posting_id not in indexed:
            raise ValueError("Category decision has unknown transaction ID")
        if not isinstance(decision, dict):
            raise ValueError("A category decision must be an object")
        row = indexed[posting_id]
        category = decision.get("category")
        if category == "own_transfer":
            raise ValueError("Use confirmed_transfers to document both sides of an own transfer")
        CategorisedTransaction(row, category, 1, source="user")
        evidence = identifier(decision.get("evidence_id"), "category decision evidence ID")
        digest = posting_fingerprint(row)
        if decision.get("expected_posting") != digest:
            raise ValueError(f"{posting_id}: expected_posting does not match the current posting. Review its current details.")
        if posting_id in merged and merged[posting_id] != category:
            raise ValueError(f"{posting_id}: conflicting category decision and legacy override")
        merged[posting_id] = category
        validated[posting_id] = {"category": category, "evidence_id": evidence, "expected_posting": digest}
    return {**context, "category_overrides": merged, "category_decisions": validated}
