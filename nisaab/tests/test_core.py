import unittest
from dataclasses import asdict
from nisaab.ledger import Transaction,CategorisedTransaction
from nisaab.reconcile import reconcile_bank_statements_with_wealth
from nisaab.transfers import match
from nisaab.synth import person
from nisaab.classifier import encode,keyword

def tx(i,d=0,c=0,acc='A',n='FT SELF',day=1):
    return Transaction(i,acc,f'2026-07-{day:02}',n,d,c)

def snapshot(bank=1000,cash=0,asset=0,loan=0):
    return dict(banks={'A':bank},cash=cash,assets={'items':asset},liabilities={'loans':loan})

class Core(unittest.TestCase):
    def test_json_schema(self):
        t=tx('1',1)
        self.assertEqual(Transaction(**asdict(t)),t)
        for d,c in [(0,0),(1,1),(-1,0),(.001,0)]:
            with self.assertRaises(ValueError): tx('2',d,c)
    def test_match_fee_date(self):
        a=tx('d',125)
        b=tx('c',c=100,acc='B',day=3)
        self.assertEqual(match([a,b]),[('d','c')])
        self.assertEqual(match([a,tx('c',c=100,acc='B',day=5)]),[])
    def test_global_assignment(self):
        rows=[tx('d1',100),tx('d2',150),tx('c1',c=150,acc='B'),tx('c2',c=100,acc='B')]
        self.assertEqual(set(match(rows)),{('d1','c2'),('d2','c1')})
    def test_known_gap(self):
        rows=[CategorisedTransaction(tx('s',c=500),'salary',1),CategorisedTransaction(tx('a',200),'asset_purchase',1),
              CategorisedTransaction(tx('w',100),'cash_withdrawal',1)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(1200,60,200))
        self.assertEqual((r.closing_expected,r.closing_actual,r.gap),(1500,1460,-40))
    def test_loan_and_sale(self):
        rows=[CategorisedTransaction(tx('l',c=600),'loan_received',1),CategorisedTransaction(tx('s',c=300),'asset_sale_proceeds',1)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(asset=200),snapshot(1900,loan=600),{'s':200})
        self.assertEqual((r.closing_expected,r.gap),(1300,0))
    def test_transfer_fee(self):
        rows=[CategorisedTransaction(tx('d',125),'own_transfer',1,'c'),CategorisedTransaction(tx('c',c=100,acc='B'),'own_transfer',1,'d')]
        self.assertEqual(reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(975)).gap,0)
    def test_provisional_sale(self):
        self.assertTrue(reconcile_bank_statements_with_wealth([CategorisedTransaction(tx('s',c=15),'asset_sale_proceeds',1)],snapshot(),snapshot()).review)
    def test_generator(self):
        p=person('test',9000)
        self.assertEqual(p,person('test',9000))
        self.assertTrue(all('BK ALF' in t.narration for t in p.rows))
        self.assertTrue(all('BK ALF' not in t.narration for t in person('train',1000).rows))
        self.assertEqual(len({t.id for t in p.rows}),len(p.rows))
    def test_features(self):
        t=tx('a',5,n='WHT')
        self.assertEqual(keyword(t),'tax_paid')
        ch,num=encode([t])
        self.assertEqual((ch.shape,num.shape),((1,96),(1,5)))

class AccountingSafeguards(unittest.TestCase):
    def test_generic_same_day_rails_do_not_establish_ownership(self):
        from nisaab.transfers import match_own_account_transfers
        rows=[tx('d',1000,n='RAAST'),tx('c',c=1000,acc='B',n='IBFT')]
        pairs,review=match_own_account_transfers(rows)
        self.assertEqual(pairs,[])
        self.assertTrue(review)

    def test_equal_candidates_are_withheld_regardless_of_order(self):
        rows=[tx('d',100),tx('x',c=100,acc='B'),tx('y',c=100,acc='C')]
        self.assertEqual(match(rows),[])
        self.assertEqual(match(list(reversed(rows))),[])

    def test_conflicting_reference_and_reversal(self):
        for credit in ('RAAST OWN REF222222','RAAST REVERSAL REF111111'):
            self.assertEqual(match([tx('d',100,n='RAAST OWN REF111111'),
                                    tx('c',c=100,acc='B',n=credit)]),[])

    def test_strings_and_invalid_amounts(self):
        from nisaab.ledger import paisa
        self.assertEqual(tx('x','12.34','0').cash,-1234)
        for value in ('12.001','abc',float('inf'),True,{},'nan'):
            with self.assertRaises(ValueError): paisa(value)

    def test_manual_mismatched_transfer_rejected(self):
        rows=[CategorisedTransaction(tx('d',200),'own_transfer',1,'c'),
              CategorisedTransaction(tx('c',c=100,acc='B'),'own_transfer',1,'d')]
        with self.assertRaises(ValueError):
            reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot())

    def test_loan_repayment_split_into_principal_and_markup(self):
        rows=[CategorisedTransaction(tx('installment',100),'loan_given_or_repaid',1)]
        split={'installment':[{'kind':'capital','amount':80,'evidence_id':'schedule-1'},
                              {'kind':'expense','amount':20,'evidence_id':'schedule-1'}]}
        r=reconcile_bank_statements_with_wealth(rows,snapshot(1000,loan=500),snapshot(900,loan=420),posting_allocations=split)
        self.assertEqual((r.closing_expected,r.gap),(480,0))
        self.assertEqual(r.outflows_by_category,{'documented_expense':20})
        self.assertEqual(r.lines[-1]['evidence_ids'],['schedule-1'])
        split['installment'][0]['amount']=70
        with self.assertRaises(ValueError):
            reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(),posting_allocations=split)

    def test_loss_on_disposal_and_missing_cost(self):
        rows=[CategorisedTransaction(tx('s',c=80),'asset_sale_proceeds',1)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(asset=100),snapshot(1080),{'s':100})
        self.assertEqual(r.gap,0)
        self.assertEqual(r.outflows_by_category,{'asset_sale_proceeds':20})
        for costs in ({'s':-3},{'absent':10}):
            with self.assertRaises(ValueError):
                reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(),costs)

    def test_offbook_cash_and_asset_gift(self):
        entries=[{'id':'spend','evidence_id':'receipt','kind':'cash_expense','date':'2027-06-30','amount':25},
                 {'id':'donor','evidence_id':'deed','kind':'noncash_gift_received','date':'2026-07-01','amount':200}]
        r=reconcile_bank_statements_with_wealth([],snapshot(cash=50),snapshot(cash=25,asset=200),off_statement_entries=entries)
        self.assertEqual((r.closing_expected,r.gap),(1225,0))
        self.assertEqual(r.lines[-1]['entry_ids'],['donor'])
        with self.assertRaises(ValueError):
            reconcile_bank_statements_with_wealth([],snapshot(),snapshot(),off_statement_entries=[entries[0],entries[0]])
        with self.assertRaises(ValueError):
            reconcile_bank_statements_with_wealth([],snapshot(),snapshot(),off_statement_entries=[entries[0]|{'date':'2026-06-30'}])

    def test_profit_and_gross_collections_cannot_both_count(self):
        rows=[CategorisedTransaction(tx('b',c=25),'business_receipt',1)]
        entries=[{'id':'e','evidence_id':'accounts','kind':'business_profit','date':'2027-06-30','amount':5}]
        with self.assertRaises(ValueError):
            reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(),off_statement_entries=entries)
        r=reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(1005),posting_allocations={'b':[{'kind':'capital','amount':25,'evidence_id':'books'}]},off_statement_entries=entries)
        self.assertEqual(r.gap,0)

    def test_unknown_purpose_requires_review_even_if_balanced(self):
        rows=[CategorisedTransaction(tx('misc',c=400),'other_in',.8)]
        r=reconcile_bank_statements_with_wealth(rows,snapshot(),snapshot(1400))
        self.assertEqual(r.to_dict()['arithmetic_status'],'balanced')
        self.assertTrue(r.to_dict()['review_required'])
        self.assertEqual(r.review_items[0]['transaction_ids'],['misc'])
