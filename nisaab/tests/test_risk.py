import unittest
from nisaab.ledger import CategorisedTransaction
from nisaab.reconcile import reconcile_bank_statements_with_wealth
from nisaab.risk import assess_audit_risk
from tests.test_core import tx,snapshot

class Risk(unittest.TestCase):
    def check(self,code,rows=(),ctx=None,close=1000):
        rec=reconcile_bank_statements_with_wealth(list(rows),snapshot(),snapshot(close))
        r=assess_audit_risk(list(rows),rec,ctx or {})
        self.assertIn(code,[f['check'] for f in r['findings']])
    def test_gap(self): self.check('gap',close=5000)
    def test_deposit(self): self.check('cash_deposit',[CategorisedTransaction(tx('d',c=120000,n='CASH DEP'),'other_in',1)])
    def test_asset(self): self.check('asset_funding',ctx={'acquisitions':[{'asset_id':'car','amount':100}]})
    def test_spending(self): self.check('expenses',[CategorisedTransaction(tx('s',c=10000),'salary',1)])
    def test_opening(self): self.check('opening',ctx={'last_year_closing':10})
    def test_remit(self): self.check('remittance',[CategorisedTransaction(tx('r',c=100),'foreign_remittance',1)])
    def test_round(self):
        rows=[CategorisedTransaction(tx(str(i),c=1000),'other_in',1) for i in range(5)]
        self.check('round_credits',rows,{'individual_credit_ids':[str(i) for i in range(5)]})

class AssetEvidence(unittest.TestCase):
    def test_spending_and_the_loan_that_financed_it_are_not_additive(self):
        rows=[CategorisedTransaction(tx('d',60),'asset_purchase',1),CategorisedTransaction(tx('c',c=60),'loan_received',1)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot())
        findings=assess_audit_risk(rows,r,{'acquisitions':[dict(asset_id='car',amount=100,funding_ids=['d','c'])]})['findings']
        self.assertEqual(findings[0]['check'],'asset_funding')
        self.assertEqual(findings[0]['linked_payment'],60)

    def test_same_outflow_applied_to_two_assets(self):
        rows=[CategorisedTransaction(tx('d',100),'asset_purchase',1)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot())
        acquisitions=[dict(asset_id=i,amount=100,funding_ids=['d']) for i in ('car','bike')]
        findings=assess_audit_risk(rows,r,{'acquisitions':acquisitions})['findings']
        self.assertEqual([f['check'] for f in findings],['asset_funding','asset_funding'])

    def test_one_paisa_still_unreconciled(self):
        rec=reconcile_bank_statements_with_wealth([],snapshot(),snapshot(1000.01))
        self.assertEqual(assess_audit_risk([],rec,{})['findings'][0]['check'],'gap')
        self.assertEqual(rec.to_dict()['arithmetic_status'],'unreconciled')
