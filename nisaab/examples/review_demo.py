"""A synthetic local example of confirming one ambiguous credit against a payslip."""
from copy import deepcopy
import json

from nisaab import analyse_wealth_statement


def main():
    snapshot = {"cash": 0, "assets": {}, "liabilities": {}}
    txs = [
        {"id": "credit-1", "date": "2026-07-06", "narration": "ONLINE FT", "credit": 34000, "debit": 0},
        {"id": "credit-2", "date": "2026-07-09", "narration": "ONLINE FT", "credit": 3200, "debit": 0},
    ]
    request = {
        "statements": [{"account_id": "A", "opening_balance": 0, "closing_balance": 37200, "transactions": txs}],
        "opening_wealth": {"opening": snapshot, "closing": snapshot, "closing_date": "2026-07-31"},
        "documents": [],
    }
    before = analyse_wealth_statement(**request)
    pending = before["review_queue"]["groups"][0]["postings"]
    item = next(p for p in pending if p["transaction_id"] == "credit-1")
    # The example assumes the filer has just checked the July payslip for this posting.
    checked = deepcopy(request)
    checked["opening_wealth"]["context"] = {"category_decisions": {"credit-1": {
        "category": "salary", "evidence_id": "july-payslip", "expected_posting": item["posting_fingerprint"],
    }}}
    after = analyse_wealth_statement(**checked)
    print(json.dumps({"pending_before": before["review_queue"]["posting_count"],
                      "confirmed": after["ledger"][0],
                      "pending_after": after["review_queue"]["posting_count"]}, indent=2))


if __name__ == "__main__":
    main()
