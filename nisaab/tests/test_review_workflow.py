from copy import deepcopy
from pathlib import Path
import unittest

import joblib
import numpy as np

from nisaab import analyse_wealth_statement
from nisaab.advisor import reviewer_options
from nisaab.classifier import directed, linear_probabilities, linear_text
from nisaab.categories import CATEGORIES
from nisaab.ledger import Transaction


class ReviewWorkflow(unittest.TestCase):
    def test_portable_advisor_matches_trained_pipeline(self):
        rows = [Transaction(str(i), 'A', '2026-10-11', text, dr, cr) for i, (text,dr,cr) in enumerate([
            ('transfer', 0, 50), ('wire to vendor', 100, 0), ('سود', 0, 2), ('cash withdrawal fee', 13, 0)])]
        models = Path(__file__).resolve().parents[1] / 'models'
        fitted = joblib.load(models / 'linear.joblib')
        options = reviewer_options(rows, models / 'advisor.npz')
        probs = directed(rows, linear_probabilities(fitted,rows))
        logits = fitted.decision_function([linear_text(t) for t in rows])
        for i, offered in enumerate(options):
            expected = [CATEGORIES[n] for n in np.argsort(-probs[i],kind='stable')[:2]]
            self.assertEqual([o['category'] for o in offered], expected)
            for opt in offered:
                idx = list(fitted.classes_).index(opt['category'])
                self.assertAlmostEqual(opt['logit'], float(logits[i,idx]), places=8)

    def test_decision_updates_one_posting_and_rejects_revised_bank_record(self):
        snapshot = dict(cash=0,assets={},liabilities={})
        transactions = [dict(id=k,date='2026-07-03',narration='BANK FT',debit=0,credit=50) for k in ('one','two')]
        fake_ai = lambda rows: {t.id: dict(category='salary', alternative='business_receipt', confidence=.5) for t in rows}
        args = dict(statements=[dict(account_id='A',opening_balance=0,closing_balance=100,transactions=transactions)],
                    opening_wealth=dict(opening=snapshot,closing=snapshot),documents=[],suggester=fake_ai)
        result = analyse_wealth_statement(**args)
        queue = result['review_queue']
        self.assertEqual((queue['group_count'],queue['posting_count']),(1,2))
        first = queue['groups'][0]['postings'][0]
        self.assertEqual(len(first['review_options']), 2)
        self.assertEqual(result['ledger'][0]['category'], 'other_in')
        args['opening_wealth']['context'] = dict(category_decisions={'one':dict(category='salary',evidence_id='payslip-1',
                                                        expected_posting=first['posting_fingerprint'])})
        confirmed = analyse_wealth_statement(**args)
        self.assertEqual(confirmed['review_queue']['posting_count'], 1)
        self.assertEqual(confirmed['ledger'][0]['evidence_id'], 'payslip-1')
        self.assertEqual(confirmed['ledger'][0]['category'], 'salary')
        stale = deepcopy(args)
        stale['statements'][0]['transactions'][0]['credit'] = 60
        with self.assertRaisesRegex(ValueError, 'expected_posting'):
            analyse_wealth_statement(**stale)
