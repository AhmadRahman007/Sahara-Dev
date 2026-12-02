from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date as Date
from decimal import Decimal, InvalidOperation
from math import isfinite
from typing import Literal

from .categories import CATEGORIES, INFLOWS, OUTFLOWS


def paisa(value: object) -> int:
    """Parse exact PKR even for decimal strings, keeping JSON output cent-exact."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise ValueError("Use a decimal PKR amount")
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal PKR amount") from exc
    if not amount.is_finite() or abs(amount) > 2**45:
        raise ValueError("Amount exceeds supported finite PKR range")
    # Decimal arithmetic respects ambient precision; use the exact integer ratio.
    numerator, denominator = amount.as_integer_ratio()
    whole, remainder = divmod(numerator * 100, denominator)
    if remainder:
        raise ValueError("Use at most two decimal places for PKR")
    return whole


def identifier(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"Invalid {name}")
    return value


@dataclass(frozen=True)
class Transaction:
    id: str
    account_id: str
    date: str
    narration: str
    debit: float
    credit: float
    balance: float | None = None

    def __post_init__(self) -> None:
        identifier(self.id, "posting ID")
        identifier(self.account_id, "account ID")
        if not isinstance(self.date, str) or Date.fromisoformat(self.date).isoformat() != self.date:
            raise ValueError("Use a YYYY-MM-DD posting date")
        if not isinstance(self.narration, str):
            raise ValueError("Narration must be text; use an empty string for an absent description")
        debit, credit = paisa(self.debit), paisa(self.credit)
        if min(debit, credit) < 0 or bool(debit) == bool(credit):
            raise ValueError("Exactly one of debit and credit must be positive")
        object.__setattr__(self, "debit", debit / 100)
        object.__setattr__(self, "credit", credit / 100)
        if self.balance is not None:
            object.__setattr__(self, "balance", paisa(self.balance) / 100)

    @property
    def cash(self) -> int:
        return paisa(self.credit) - paisa(self.debit)


@dataclass(frozen=True)
class CategorisedTransaction:
    transaction: Transaction
    category: str
    confidence: float
    matched_with: str | None = None
    source: Literal["model", "rule", "user", "ai"] = "model"

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES or self.source not in ("model", "rule", "user", "ai"):
            raise ValueError("Invalid classification")
        if not isinstance(self.confidence, (float, int)) or not isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between zero and one")
        if self.matched_with is not None:
            identifier(self.matched_with, "matched posting ID")
        if self.category in (OUTFLOWS if self.transaction.credit else INFLOWS):
            raise ValueError("Direction conflicts with category")


@dataclass
class Reconciliation:
    opening: float
    inflows_by_category: dict[str, float]
    outflows_by_category: dict[str, float]
    closing_expected: float
    closing_actual: float
    gap: float
    lines: list[dict]
    review: list[str]
    review_items: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        result = asdict(self)
        result["arithmetic_status"] = "balanced" if self.gap == 0 else "unreconciled"
        result["review_required"] = bool(self.review or self.gap)
        return result
