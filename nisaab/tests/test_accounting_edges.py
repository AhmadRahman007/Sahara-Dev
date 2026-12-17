import unittest

from nisaab import analyse_wealth_statement
from nisaab.ledger import CategorisedTransaction
from nisaab.reconcile import reconcile_bank_statements_with_wealth
from nisaab.risk import assess_audit_risk
from tests.test_core import snapshot, tx


class AccountingEdges(unittest.TestCase):
    def test_manual_income_and_identical_bank_evidence_cannot_both_count(self):
        row = CategorisedTransaction(tx("d", c=50), "other_in", 1)
        part = dict(kind="income", amount=50, evidence_id="invoice-L1")
        off = dict(id="off", kind="cash_income", date="2026-07-01", amount=50, evidence_id="invoice-L1")
        with self.assertRaisesRegex(ValueError, "bank allocation"):
            reconcile_bank_statements_with_wealth([row], snapshot(), snapshot(1050),
                      posting_allocations={"d": [part]}, off_statement_entries=[off])

    def test_gift_cannot_be_rebooked_as_inheritance_from_same_evidence(self):
        gift = dict(id="gift", kind="noncash_gift_received", date="2026-07-01", amount=75, evidence_id="deed-L1")
        with self.assertRaisesRegex(ValueError, "distinct evidence line"):
            reconcile_bank_statements_with_wealth([], snapshot(), snapshot(), off_statement_entries=[gift, gift | dict(id="inh",kind="inheritance")])

    def test_net_pay_grossup_is_an_equal_pair(self):
        gross = dict(id="gross", kind="payroll_withholding_grossup", amount=13, date="2026-09-30", evidence_id="slip-M1")
        expense = gross | dict(id="expense", kind="payroll_withholding_expense")
        good = reconcile_bank_statements_with_wealth([], snapshot(), snapshot(), off_statement_entries=[gross, expense])
        self.assertEqual(good.gap, 0)
        self.assertEqual(good.inflows_by_category["payroll_withholding_grossup"], 13)
        for off in ([gross], [expense], [gross, expense | {"amount": 5}]):
            with self.assertRaisesRegex(ValueError, "equal income"):
                reconcile_bank_statements_with_wealth([], snapshot(), snapshot(), off_statement_entries=off)

    def test_income_split_is_not_neutralising_turnover_for_profit(self):
        b = CategorisedTransaction(tx("b", c=100), "business_receipt", 1)
        parts = [dict(kind="income", amount=10, evidence_id="1"), dict(kind="capital", amount=90, evidence_id="2")]
        profit = dict(id="accounts", kind="business_profit", amount=10, date="2027-06-30", evidence_id="annual-accounts")
        with self.assertRaisesRegex(ValueError, "gross business"):
            reconcile_bank_statements_with_wealth([b], snapshot(), snapshot(), posting_allocations={"b":parts}, off_statement_entries=[profit])

    def test_asset_payment_cannot_include_its_expense_component(self):
        rows = [CategorisedTransaction(tx("d",100),"asset_purchase",1)]
        ctx = dict(posting_allocations={"d":[dict(kind="capital",amount=60,evidence_id="bill-1"),
                                               dict(kind="expense",amount=40,evidence_id="fee-1")]},
                   acquisitions=[dict(asset_id="car",amount=100,funding_ids=["d"])])
        r = reconcile_bank_statements_with_wealth(rows, snapshot(), snapshot(), posting_allocations=ctx["posting_allocations"])
        flag = next(f for f in assess_audit_risk(rows,r,ctx)["findings"] if f["check"]=="asset_funding")
        self.assertEqual(flag["linked_payment"],60)

    def test_confirmation_retains_evidence_in_real_api(self):
        statements = [dict(account_id="A", opening_balance=1000, closing_balance=900,
                           transactions=[dict(id="d",date="2026-07-01",debit=100,credit=0,narration="transfer")]),
                      dict(account_id="B", opening_balance=0, closing_balance=100,
                           transactions=[dict(id="c",date="2026-07-02",debit=0,credit=100,narration="transfer")])]
        snap = dict(cash=0,assets={},liabilities={})
        wealth = dict(opening=snap,closing=snap,context=dict(confirmed_transfers=[
            dict(debit_id="d",credit_id="c",evidence_id="advice-L1")]))
        result = analyse_wealth_statement(statements,wealth,[])
        self.assertEqual([t["evidence_id"] for t in result["ledger"]], ["advice-L1"]*2)
        wealth['context']['confirmed_transfers'][0]['debit_id']='missing'
        with self.assertRaisesRegex(ValueError,"two available"):
            analyse_wealth_statement(statements,wealth,[])

    def test_undervalued_acquisition_does_not_suppress_the_snapshot_difference(self):
        opening = dict(cash=0,assets={},liabilities={})
        close = dict(cash=0,assets={"car":1000},liabilities={})
        result = analyse_wealth_statement([],dict(opening=opening,closing=close,context=dict(
            acquisitions=[dict(asset_id="car",amount=20,funding_ids=[])])),[])
        self.assertTrue(any("carrying-value increase" in reason for reason in result["reconciliation"]["review"]))
