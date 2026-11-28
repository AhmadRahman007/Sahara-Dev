"""Convert a single owner's bank-exported CSV to the native statement input."""
from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re
from typing import TextIO

from .ledger import paisa


def amount(text: str, *, blank_zero: bool = False) -> int:
    value = text.strip()
    if not value and blank_zero:
        return 0
    # Recognize either western or South Asian comma grouping, never a decimal comma.
    pattern = r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?"
    if re.fullmatch(pattern, value) is None:
        raise ValueError("expected a PKR amount with at most two decimal places")
    try:
        return paisa(Decimal(value.replace(",", "")))
    except InvalidOperation as exc:
        raise ValueError("invalid number") from exc


def import_statement(source: TextIO, mapping: dict, account_id: str, opening: str, closing: str) -> dict:
    """No inferred column order, currency, date convention, direction or balances."""
    if not isinstance(account_id, str) or not account_id.strip():
        raise ValueError("account_id must be a non-empty local alias")
    columns = mapping["columns"]
    allowed = {"date", "narration", "debit", "credit", "amount", "balance", "id"}
    if set(columns) - allowed or not {"date", "narration"} <= columns.keys():
        raise ValueError("unsupported or missing CSV column mapping")
    signed = "amount" in columns
    if (signed and ({"debit", "credit"} & columns.keys())) or (not signed and not {"debit", "credit"} <= columns.keys()):
        raise ValueError("map either a signed amount or both debit and credit")
    if len(set(columns.values())) != len(columns):
        raise ValueError("assign each CSV header to one field")
    date_format = mapping["date_format"]
    if not all(token in date_format for token in ("%Y", "%d")) or not any(t in date_format for t in ("%m", "%b", "%B")):
        raise ValueError("date_format must identify the day, month, and four-digit year")
    convention = mapping.get("positive_means")
    if signed and convention not in ("credit", "debit"):
        raise ValueError("positive_means is required for a signed amount")
    order = mapping.get("order", "oldest_first")
    if order not in ("oldest_first", "newest_first"):
        raise ValueError("unrecognized statement ordering")
    reader = csv.DictReader(source, delimiter=mapping.get("delimiter", ","), strict=True)
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)) or not set(columns.values()) <= set(headers):
        raise ValueError("duplicate or missing bank-export headers")
    transactions, ids, occurrences = [], set(), {}
    for raw in reader:
        try:
            if None in raw or any(raw.get(col) is None for col in columns.values()):
                raise ValueError("row has the wrong number of columns")
            row = {key: raw[col].strip() for key, col in columns.items()}
            date = datetime.strptime(row["date"], date_format).date().isoformat()
            if signed:
                net = amount(row["amount"]) * (1 if convention == "credit" else -1)
                debit, credit = max(0, -net), max(0, net)
            else:
                debit, credit = (amount(row[k], blank_zero=True) for k in ("debit", "credit"))
            if min(debit, credit) < 0 or (debit > 0) == (credit > 0):
                raise ValueError("expected exactly one positive debit or credit")
            balance = amount(row["balance"]) if row.get("balance") else None
            if not row["narration"]:
                raise ValueError("transaction narration is empty")
            # Repeated identical payments are distinct postings. Never collapse by amount/date alone.
            if "id" in columns and not row["id"]:
                raise ValueError("the mapped posting ID is empty")
            if "id" in columns:
                ident = account_id + ":" + row["id"]
            else:
                content = json.dumps([account_id, date, row["narration"], debit, credit, balance])
                digest = sha256(content.encode()).hexdigest()[:20]
                occurrences[digest] = occurrences.get(digest, 0) + 1
                ident = f"{account_id}:{digest}:{occurrences[digest]}"
            if ident in ids:
                raise ValueError("repeated bank posting ID")
            ids.add(ident)
            transactions.append(dict(id=ident, date=date, narration=row["narration"], debit=debit/100,
                                     credit=credit/100, balance=None if balance is None else balance/100))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if order == "newest_first":
        transactions.reverse()
    if any(left["date"] > right["date"] for left, right in zip(transactions, transactions[1:])):
        raise ValueError("rows disagree with declared posting order")
    return dict(account_id=account_id, opening_balance=amount(opening)/100,
                closing_balance=amount(closing)/100, transactions=transactions)
