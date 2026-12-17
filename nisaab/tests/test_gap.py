import unittest

from nisaab.explain_gap import check_bank_account_coverage, evaluate, explain_wealth_gap
from nisaab.ledger import CategorisedTransaction
from nisaab.reconcile import reconcile_bank_statements_with_wealth
from tests.test_core import snapshot, tx


def withdrawal(tid, amt):
    return CategorisedTransaction(tx(tid, amt), "cash_withdrawal", 1)


def receipt(tid, amt, eid):
    return dict(kind="cash_spent", transaction_id=tid, amount=amt, evidence_id=eid)


class Gap(unittest.TestCase):
    def test_receipted_partial_not_computed_from_residual(self):
        rows = [withdrawal("w", 100)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(900, 60))
        unverified = explain_wealth_gap(rows, rec, {})
        self.assertEqual(unverified["alternatives"], [])
        self.assertEqual(unverified["arithmetic_status"], "unresolved")
        self.assertIsNone(unverified["documentation"][0]["effect"])
        proposed = explain_wealth_gap(rows, rec, {"gap_evidence": [receipt("w", 17.31, "g1")]})
        self.assertEqual(proposed["alternatives"][0]["remaining_gap"], -22.69)
        self.assertEqual(proposed["alternatives"][0]["items"][0]["effect"], -17.31)
        self.assertEqual(rec.gap, -40)

    def test_existing_gift_and_remit(self):
        rows = [CategorisedTransaction(tx("g", c=250, n="REMIT"), "other_in", .4)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(1250))
        out = explain_wealth_gap(rows, rec, {"individual_credit_ids": ["g"]})
        notes = {item["kind"]: item["effect"] for item in out["documentation"]}
        self.assertEqual((notes["gift"], notes["remittance"]), (0, 0))
        self.assertEqual(out["alternatives"], [])

    def test_three_distinct_confirmable_alternatives(self):
        rows = [withdrawal(str(i), 100 + i) for i in range(3)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(900))
        evidence = [receipt(str(i), 99 - i, f"r-{i}") for i in range(3)]
        opts = explain_wealth_gap(rows, rec, {"gap_evidence": evidence})["alternatives"]
        self.assertEqual([x["remaining_gap"] for x in opts], [-1, -2, -3])
        self.assertEqual(len({a["items"][0]["evidence_id"] for a in opts}), 3)

    def test_two_distinct_receipts_cannot_exceed_withdrawal(self):
        rows = [withdrawal("w", 100)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(880))
        out = explain_wealth_gap(rows, rec, {"gap_evidence": [receipt("w", a, str(a)) for a in (30, 60, 85)]})
        self.assertEqual(out["alternatives"][0]["remaining_gap"], -30)

    def test_duplicate_evidence_blocked_and_overspend_ignored(self):
        rows = [withdrawal("w", 100), withdrawal("b", 80)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(920))
        evidence = [receipt("w", 100, "same"), receipt("b", 80, "same"), receipt("w", 101, "wrong")]
        out = explain_wealth_gap(rows, rec, {"gap_evidence": evidence})
        self.assertEqual(len(out["evidence_issues"]), 3)
        self.assertEqual(out["alternatives"], [])

    def test_declared_assets_excluded_and_omission_evidence_required(self):
        rows = [CategorisedTransaction(tx("a", 100), "asset_purchase", 1)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(900))
        doc = dict(kind="missing_closing_asset", amount=100, evidence_id="i", transaction_id="a")
        out = explain_wealth_gap(rows, rec, {"gap_evidence": [doc]})
        self.assertEqual(out["evidence_issues"][0]["reason"], "inventory_omission_confirmation_required")
        doc["inventory_omission_confirmed"] = True
        out = explain_wealth_gap(rows, rec, {"gap_evidence": [doc]})
        self.assertEqual(out["alternatives"][0]["remaining_gap"], 0)
        ctx = {"gap_evidence": [doc], "acquisitions": [{"funding_ids": ["a"]}]}
        self.assertEqual(explain_wealth_gap(rows, rec, ctx)["alternatives"], [])

    def test_balances_dont_cancel_missing_history(self):
        rows = [withdrawal("w", 100)]
        coverage = check_bank_account_coverage(rows, {"A": 1000, "B": 1000}, {"A": 880, "B": 1020})
        self.assertEqual([c["unexplained_bank_movement"] for c in coverage], [-20, 20])
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(980))
        out = explain_wealth_gap(rows, rec, {"account_coverage": coverage, "gap_evidence": [receipt("w", 20, "r")]})
        self.assertEqual(out["arithmetic_status"], "bank_evidence_incomplete")
        self.assertEqual(out["alternatives"], [])

    def test_manifest_and_intermediate_balances_can_block_even_if_endpoints_agree(self):
        found = check_bank_account_coverage([], {"A": 1, "B": 2}, {"A": 1, "B": 2},
                                 incomplete_accounts=["A"], running_discrepancies={"B": ["t"]})
        self.assertEqual([f["reasons"][0] for f in found], ["incomplete_statement", "running_balance_mismatch"])

    def test_incompatible_loan_and_missing_external(self):
        row = CategorisedTransaction(tx("q", c=100, n="IBFT"), "other_in", .4)
        rec = reconcile_bank_statements_with_wealth([row], snapshot(), snapshot())
        evidence = [dict(kind="loan", amount=100, evidence_id="l", transaction_id="q")]
        ctx = dict(gap_evidence=evidence, individual_credit_ids=["q"])
        out = explain_wealth_gap([row], rec, ctx)
        self.assertEqual(out["alternatives"], [])
        self.assertIn("missing_account", [n["kind"] for n in out["documentation"]])
        evidence[0]["liability_already_declared"] = True
        self.assertEqual(explain_wealth_gap([row], rec, ctx)["alternatives"][0]["remaining_gap"], 0)

    def test_confirmed_split_has_no_hypotheses(self):
        rows = [withdrawal("w", 100)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(950))
        out = explain_wealth_gap(rows, rec, {"gap_evidence": [receipt("w", 50, "r")], "posting_allocations": {"w": [{}]}})
        self.assertEqual(out["documentation"], [])
        self.assertEqual(out["alternatives"], [])

    def test_search_reports_pruning_and_refuses_duplicate_refs(self):
        rows = [withdrawal("w", 100)]
        rec = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(950))
        self.assertTrue(explain_wealth_gap(rows, rec, {"gap_evidence": [receipt("w", 50, "r")]}, width=1)["search_truncated"])
        with self.assertRaises(ValueError):
            explain_wealth_gap(rows, rec, {}, width=0)

    def test_benchmark_controls(self):
        metrics = evaluate(19000, 32)
        self.assertEqual(metrics["balanced_control"]["abstention_rate"], 1)
        self.assertEqual(metrics["unrelated_gap"]["abstention_rate"], 1)
        self.assertEqual(metrics["cash_without_receipt"]["abstention_rate"], 1)
        self.assertEqual(metrics["missing_bank_statement"]["abstention_rate"], 1)
