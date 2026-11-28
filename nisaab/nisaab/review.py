"""Group pending category decisions for display. Each decision belongs to one posting."""
from collections import defaultdict

from .ledger import paisa


def review_queue(ledger_detail: list[dict]) -> dict:
    """Build navigation groups from classified ledger output, without applying decisions.

    Groups preserve the account alias, debit/credit direction, punctuation and all
    digits. The only narration normalizations are lowercase and collapsed whitespace.
    All amounts are positive PKR. Debit and credit totals are kept separately.
    """
    grouped = defaultdict(list)
    totals = {"debit": 0, "credit": 0}
    for detail in ledger_detail:
        if detail.get("review_required") is not True:
            continue
        tx = detail["transaction"]
        direction = "debit" if paisa(tx["debit"]) else "credit"
        amount = paisa(tx[direction])
        description = " ".join(tx["narration"].split()).lower()
        key = (tx["account_id"], direction, description)
        grouped[key].append((amount, {
            "transaction_id": tx["id"],
            "date": tx["date"],
            "narration": tx["narration"],
            "amount": amount / 100,
            "reason": detail["reason"],
            "category": detail["category"],
            "suggested_category": detail.get("suggested_category"),
            "alternative": detail.get("alternative"),
            "review_options": detail.get("review_options", []),
            "posting_fingerprint": detail.get("posting_fingerprint"),
        }))
        totals[direction] += amount

    groups = []
    for (account, direction, description), items in sorted(grouped.items()):
        postings = sorted((p for _, p in items), key=lambda p: (p["date"], p["transaction_id"]))
        groups.append({
            "account_id": account,
            "direction": direction,
            "normalized_narration": description,
            "posting_count": len(postings),
            "total_amount": sum(amount for amount, _ in items) / 100,
            "reasons": sorted({p["reason"] for p in postings}),
            "postings": postings,
        })
    return {
        "group_count": len(groups),
        "posting_count": sum(g["posting_count"] for g in groups),
        "debit_total": totals["debit"] / 100,
        "credit_total": totals["credit"] / 100,
        "groups": groups,
    }
