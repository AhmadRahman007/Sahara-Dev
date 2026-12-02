import hashlib
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
import numpy as np
from nisaab.categories import CATEGORIES,INFLOWS
from nisaab.classifier import directed,evidence,suggest,normalize,fit_policy,lexical_features,linear_text,encode
from nisaab.corpus import canonical_source
from nisaab.ledger import Transaction

def posting(text,credit=0,debit=0):
    return Transaction('p','A','2026-08-11',text,debit,credit)

def scores(cat,mass=.98):
    values=np.full(len(CATEGORIES),(1-mass)/(len(CATEGORIES)-1))
    values[CATEGORIES.index(cat)]=mass
    return values

def policy(text,cutoff=.75):
    return dict(vocabulary=frozenset(lexical_features(text)),min_probability=cutoff)

class Model(unittest.TestCase):
    def test_direction_rejects_impossible_class(self):
        row=posting('FT',debit=100)
        masked=directed([row],scores('salary')[None,:])[0]
        self.assertEqual(masked[:len(INFLOWS)].sum(),0)
        self.assertAlmostEqual(masked.sum(),1)

    def test_confident_generic_credit_is_reviewed(self):
        row=posting('RAAST FT REF655012',credit=50000)
        result=suggest(row,scores('salary'),policy(row.narration))
        self.assertEqual((result['category'],result['review_required']),('other_in',True))

    def test_word_boundaries_and_ownership(self):
        row=posting('SALE OF PLOT',credit=10000)
        self.assertEqual(evidence(row)[0],'asset_sale_proceeds')
        self.assertTrue(suggest(row,scores('asset_sale_proceeds'),policy(row.narration))['review_required'])
        self.assertIsNone(evidence(posting('SALMAN',credit=99))[0])
        row=posting('IBFT SELF',debit=100)
        self.assertTrue(suggest(row,scores('own_transfer'),policy(row.narration))['review_required'])

    def test_fee_vs_withdrawal_and_tax(self):
        for text,category in [('ATM CASH WITHDRAWAL FEE','other_out'),('WHT CASH WITHDRAWAL','tax_paid')]:
            self.assertEqual(evidence(posting(text,debit=45))[0],category)

    def test_reference_normalization(self):
        a=posting('MOB:PLS_profit/REF854332',credit=500)
        b=posting('mob PLS PROFIT REF193877',credit=500)
        self.assertEqual(normalize(a.narration),normalize(b.narration))
        self.assertEqual(linear_text(a),linear_text(b))
        np.testing.assert_array_equal(encode([a])[0],encode([b])[0])

    def test_policy_refuses_insufficient_validation_support(self):
        row=posting('PAYMENTS MERCH',credit=100)
        p=fit_policy([row],[row],['salary'],np.array([scores('salary')]))
        self.assertIsNone(p['min_probability'])

    def test_threshold_uses_validation_and_not_evaluation(self):
        row=posting('PAYMENTS MERCH',credit=100)
        p=fit_policy([row],[row]*40,['salary']*40,np.array([scores('salary')]*40))
        self.assertEqual(p['min_probability'],.60)
        self.assertEqual(p['calibration_evidence'][0]['accepted'],40)

    def test_source_canonicalization(self):
        self.assertEqual(canonical_source('https://www.example.pk/Documents/GUIDE.pdf?view=1#page=5'),
                         canonical_source('https://example.pk/documents/guide.pdf'))
