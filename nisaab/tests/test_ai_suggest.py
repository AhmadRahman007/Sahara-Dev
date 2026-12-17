"""Version 0.4 classification: keyword rules first, then an AI suggestion (stubbed here; no network)."""
import unittest

from nisaab import analyse_wealth_statement
from nisaab.ai_suggest import checked, remote_suggester
from nisaab.classifier import AI_AUTO_ACCEPT, choose_transaction_category
from tests.test_core import tx


def ai(category, confidence=.95, alternative=None):
    return dict(category=category, alternative=alternative, confidence=confidence)


class Decide(unittest.TestCase):
    def test_keyword_evidence_wins_without_ai(self):
        d = choose_transaction_category(tx('a', 100, n='ATM WDL 1LINK'), None)
        self.assertEqual((d['category'], d['source'], d['review_required']), ('cash_withdrawal', 'rule', False))

    def test_confident_ai_is_applied(self):
        t = tx('a', 2500, n='PAYPRO SCHOOL FEE CITY SCHOOL')
        d = choose_transaction_category(t, checked(t, ai('household_expense', AI_AUTO_ACCEPT)))
        self.assertEqual((d['category'], d['source'], d['review_required']), ('household_expense', 'ai', False))

    def test_unsure_ai_goes_to_review_with_both_options(self):
        t = tx('a', 2500, n='IBFT TO M ASLAM')
        d = choose_transaction_category(t, checked(t, ai('household_expense', .6, 'gift_given')))
        self.assertTrue(d['review_required'])
        self.assertEqual([o['category'] for o in d['review_options']], ['household_expense', 'gift_given'])
        self.assertEqual(d['category'], 'other_out')  # nothing is applied before the user decides

    def test_consequential_categories_always_need_confirmation(self):
        t = tx('a', 500000, n='IBFT TO SELF MEEZAN')
        d = choose_transaction_category(t, checked(t, ai('asset_purchase', .99)))
        self.assertTrue(d['review_required'])

    def test_vague_other_is_never_auto_applied(self):
        t = tx('a', 700, n='POS 4411')
        self.assertTrue(choose_transaction_category(t, checked(t, ai('other_out', .99)))['review_required'])

    def test_wrong_direction_or_unknown_category_is_ignored(self):
        t = tx('a', 700, n='SOMETHING')  # money out
        self.assertIsNone(checked(t, ai('salary')))
        self.assertIsNone(checked(t, ai('lottery')))

    def test_no_ai_means_review(self):
        d = choose_transaction_category(tx('a', 700, n='SOMETHING'), None)
        self.assertTrue(d['review_required'])
        self.assertIn('no AI suggestion', d['reason'])


class Wiring(unittest.TestCase):
    def test_no_server_configured(self):
        import os
        old = {k: os.environ.pop(k, None) for k in ('NISAAB_AI_URL', 'NISAAB_AI_TOKEN')}
        try:
            self.assertIsNone(remote_suggester())
        finally:
            os.environ.update({k: v for k, v in old.items() if v is not None})

    def test_only_unsettled_postings_are_sent(self):
        sent = []
        def fake(rows):
            sent.extend(t.id for t in rows)
            return {}
        snapshot = dict(cash=0, assets={}, liabilities={})
        transactions = [dict(id='atm', date='2026-07-03', narration='ATM WDL 1LINK', debit=100, credit=0),
                        dict(id='odd', date='2026-07-04', narration='PAYPRO 99821', debit=50, credit=0)]
        analyse_wealth_statement(statements=[dict(account_id='A', opening_balance=1000, closing_balance=850, transactions=transactions)],
                opening_wealth=dict(opening=dict(snapshot, cash=0), closing=dict(snapshot, cash=100)), documents=[],
                suggester=fake)
        self.assertEqual(sent, ['odd'])

    def test_unreachable_server_degrades_to_review(self):
        s = remote_suggester(url='http://127.0.0.1:9', token='x', timeout=2)
        t = tx('a', 700, n='SOMETHING')
        self.assertEqual(s([t]), {})


if __name__ == '__main__':
    unittest.main()


class AutoLink(unittest.TestCase):
    def _run(self, debit_amount, asset_value, category='investment'):
        from nisaab.decisions import posting_fingerprint
        from nisaab.ledger import Transaction
        txs = [dict(id='sal', date='2026-07-01', narration='SALARY CR', debit=0, credit=100000),
               dict(id='vps', date='2026-07-05', narration='MCB VPS PENSION FUND', debit=debit_amount, credit=0)]
        st = [dict(account_id='A', opening_balance=0, closing_balance=100000 - debit_amount, transactions=txs)]
        row = Transaction('vps', 'A', '2026-07-05', 'MCB VPS PENSION FUND', debit_amount, 0)
        ctx = {'category_decisions': {'vps': dict(category=category, evidence_id='e1', expected_posting=posting_fingerprint(row))}}
        w = dict(opening=dict(cash=0, assets={}, liabilities={}),
                 closing=dict(cash=0, assets={'VPS': asset_value}, liabilities={}), context=ctx)
        return analyse_wealth_statement(st, w, [], suggester=lambda rows: {})

    def test_exact_single_payment_is_linked(self):
        r = self._run(50000, 50000)
        self.assertNotIn('asset_funding', [f['check'] for f in r['risk']['findings']])

    def test_different_amount_is_not_linked(self):
        r = self._run(40000, 50000)
        self.assertIn('asset_funding', [f['check'] for f in r['risk']['findings']])
