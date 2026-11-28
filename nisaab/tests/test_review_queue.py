from copy import deepcopy
import unittest

from nisaab.review import review_queue


def row(tid, text="IBFT Ref 01", *, account="A", debit="0.10", credit=0,
        day="2026-09-12", reason="Unidentified purpose", pending=True):
    category = "other_out" if debit else "other_in"
    return {
        "transaction": dict(id=tid, account_id=account, narration=text,
                            date=day, debit=debit, credit=credit),
        "category": category,
        "suggested_category": "household_expense" if debit else "business_receipt",
        "alternative": category,
        "reason": reason,
        "review_required": pending,
    }


class ReviewQueueTests(unittest.TestCase):
    def test_same_description_only_groups_navigation(self):
        rows = [row("b", "   IBFT\t Ref 01", debit="0.10"),
                row("a", "ibft ref 01 ", debit="0.20", reason="Ambiguous transfer")]
        old = deepcopy(rows)
        result = review_queue(rows)
        self.assertEqual(rows, old)
        self.assertEqual(result["group_count"], 1)
        self.assertEqual(result["posting_count"], 2)
        self.assertEqual(result["debit_total"], .30)
        group = result["groups"][0]
        self.assertEqual(group["total_amount"], .30)
        self.assertEqual(group["normalized_narration"], "ibft ref 01")
        self.assertEqual(group["reasons"], ["Ambiguous transfer", "Unidentified purpose"])
        self.assertEqual([(p["transaction_id"], p["amount"], p["reason"]) for p in group["postings"]],
                         [("a", .20, "Ambiguous transfer"), ("b", .10, "Unidentified purpose")])
        self.assertEqual(group["postings"][1]["narration"], rows[0]["transaction"]["narration"])

    def test_ref_punctuation_digits_account_and_direction_remain_distinct(self):
        rows = [row("a"), row("b", "IBFT Ref 1"), row("c", "IBFT Ref-01"),
                row("d", "IBFT Ref01"), row("e", account="a"), row("f", debit=0, credit=10)]
        result = review_queue(rows)
        self.assertEqual(result["group_count"], len(rows))
        self.assertEqual(result["debit_total"], .50)
        self.assertEqual(result["credit_total"], 10)

    def test_confirmed_or_accepted_postings_never_enter_queue(self):
        pending = row("z")
        resolved = row("a", pending=False)
        older = row("b")
        del older["review_required"]
        self.assertEqual(review_queue([resolved, older, pending]), review_queue([pending]))
        self.assertEqual(review_queue([resolved, older]),
                         dict(group_count=0, posting_count=0, debit_total=0, credit_total=0, groups=[]))

    def test_individual_decision_retires_only_its_posting(self):
        rows = [row("a"), row("b")]
        rows[0].update(source="user", review_required=False, reason="User-supplied category")
        out = review_queue(rows)
        self.assertEqual(out["posting_count"], 1)
        self.assertEqual(out["groups"][0]["postings"][0]["transaction_id"], "b")

    def test_stable_order_with_original_dates(self):
        rows = [row("c", day="2026-09-12"), row("b", day="2026-09-11"),
                row("a", day="2026-09-12"), row("q", "ANOTHER REF")]
        out = review_queue(rows)
        self.assertEqual(out, review_queue(rows[::-1]))
        self.assertEqual([p["transaction_id"] for p in out["groups"][1]["postings"]], ["b", "a", "c"])
