"""Novel, hand-designed perturbations. No external evaluation fixtures are used."""
import unittest
import numpy as np

from nisaab.categories import CATEGORIES
from nisaab.classifier import evidence, lexical_features, suggest
from nisaab.ledger import Transaction


class RobustDescriptions(unittest.TestCase):
    def decision(self, text, credit=False, guess='utility_bill'):
        row=Transaction('sample','account','2026-08-14',text,0 if credit else 400,400 if credit else 0)
        raw=np.full(len(CATEGORIES),.001)
        raw[CATEGORIES.index(guess)]=1-((len(CATEGORIES)-1)*.001)
        return suggest(row,raw,dict(vocabulary=lexical_features(text),min_probability=.6))

    def test_unique_single_edit_and_exact_companion_tokens(self):
        for s,category,credit in [
            ('ELECTRICIITY BILL DR','utility_bill',False),
            ('TELEPONE BILL','utility_bill',False),
            ('SALRY CR REF129482','salary',True),
            ('GROCCERIES POS','household_expense',False),
            ('ATM WITHDRWAL','cash_withdrawal',False),
        ]:
            with self.subTest(text=s):
                decision=self.decision(s,credit)
                self.assertFalse(decision['review_required'])
                self.assertEqual((decision['source'],decision['category']),('rule',category))

    def test_mixed_evidence_does_not_yield_to_confident_cnn(self):
        for text in ('ATM WITHDRWAL AND TAX', 'NO TELEPHONE BILL', 'CARD FEE + GST',
                     'ATM WITHDRAWAL FEE WHT','BALANCE REVERSED ELECTRICITY BILL',
                     'TELEPHONE BILL VOIDED','REFUND CASH WDL','TELEPONE BILL MERCHANT ABC',
                     'ATM CASH WITHDRAWAL HOUSE RENT', 'NOT SALRRY CR', 'BANK FEE SALARY'):
            with self.subTest(text=text):
                self.assertTrue(self.decision(text)['review_required'])

    def test_consequential_spelling_stays_provisional(self):
        for text,category in [('PLOT PURCHAASE','asset_purchase'),('MUTUAAL FUND','investment')]:
            decision=self.decision(text)
            self.assertEqual(decision['suggested_category'],category)
            self.assertEqual(decision['category'],'other_out')
            self.assertTrue(decision['review_required'])

    def test_multiple_errors_and_short_abbreviations_do_not_activate_rule(self):
        for s in ('GASS BIL','TELAPHONE BILL','TELEPPHONE BIL','VATX','SALMAN','SALAR','INTEERNET BILL TELEPONE BILL'):
            with self.subTest(text=s):
                t=Transaction('x','acct','2026-10-01',s,1,0)
                self.assertIsNone(evidence(t)[0])

    def test_exact_fee_and_ref_no_remain_recognizable(self):
        for s,category in [('ATM CASH WITHDRAWAL FEE','other_out'),('WHT CASH WITHDRAWAL','tax_paid'),
                           ('TELEPHONE BILL REF NO 22165','utility_bill')]:
            decision=self.decision(s)
            self.assertEqual(decision['category'],category)
            self.assertFalse(decision['review_required'])
