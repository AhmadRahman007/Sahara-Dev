"""Real wallet statements (NayaPay, Nov 2026): card and retail purchases, zero fees, card payments abroad, own name."""
import unittest

from nisaab.api import _own_name, _categorise_transactions
from nisaab.classifier import evidence
from nisaab.ledger import Transaction


def t(narration, debit=0.0, credit=0.0, i="x"):
    return Transaction(i, "nayapay", "2026-11-10", narration, debit, credit)


class WalletWording(unittest.TestCase):
    def test_card_and_retail_purchases_are_household_spending(self):
        for n in ("POS Paid to CAPRI GAS STATION 104 ISLAMABAD PK Visa xxxx6745",
                  "POS Paid to M.SONS PHARMACY (PAYSA) Islamabad PK Visa xxxx6745",
                  "Retail Payment Paid to ELEGENT HAIR SALOON Raast Service Fee Rs. 0",
                  "Retail Payment Paid to Sharja cash and carry Raast Service Fee Rs. 0"):
            self.assertEqual(evidence(t(n, debit=900))[0], "household_expense", n)

    def test_a_zero_fee_is_not_a_bank_charge_but_a_real_one_still_is(self):
        self.assertIsNone(evidence(t("Raast Out Outgoing fund transfer to Jawad Ahmed Service Charges Rs. 0", debit=270))[0])
        self.assertEqual(evidence(t("ATM charges Rs. 25", debit=25))[0], "other_out")

    def test_card_payment_abroad_keeps_the_fees_and_taxes_note(self):
        cat, why = evidence(t("Online Paid to THE BRITISH COUNCIL +441619577755GB Visa xxxx6745 Fees and Government "
                              "Taxes Rs. 4,241.38", debit=79841.38))
        self.assertEqual(cat, "household_expense")
        self.assertIn("4,241.38", why)
        self.assertIn("tax", why)

    def test_a_real_bundle_is_still_blocked(self):
        self.assertIsNone(evidence(t("Salary + bonus", credit=5000))[0])


class OwnName(unittest.TestCase):
    NAMES = ["Muhammad Ahmed Rehman"]          # as on the CNIC; the statement spells it "Ahmad"

    def test_own_name_matches_spelling_variants_but_not_another_person(self):
        self.assertTrue(_own_name("Raast Out Outgoing fund transfer to Muhammad Ahmad Rehman SadaPay-0961", self.NAMES))
        self.assertTrue(_own_name("Raast In Incoming fund transfer from Muhammad Ahmad Rehman Meezan-4876", self.NAMES))
        self.assertFalse(_own_name("Raast Out Outgoing fund transfer to Muhammad Atiqur Rehman easypaisa", self.NAMES))
        self.assertFalse(_own_name("Bill Payment Paid to 1BILL Consumer Name: Muhammad Ahmad Rahman", self.NAMES))

    def test_own_name_transfers_are_suggested_as_own_accounts_for_the_user_to_confirm(self):
        rows = [t("Raast Out Outgoing fund transfer to Muhammad Ahmad Rehman SadaPay-0961", debit=2000, i="a"),
                t("Raast Out Outgoing fund transfer to Jawad Ahmed easypaisa Bank-5011", debit=250, i="b")]
        asked = []
        ledger, detail, _, _ = _categorise_transactions(rows, {"holder_names": self.NAMES, "category_decisions": {}},
                                         lambda rs: asked.extend(r.id for r in rs) or {})
        by_id = {d["transaction"]["id"]: d for d in detail}
        self.assertEqual(by_id["a"]["suggested_category"], "own_transfer")
        self.assertTrue(by_id["a"]["review_required"])
        self.assertIn("own name", by_id["a"]["reason"])
        self.assertNotEqual(by_id["b"]["suggested_category"], "own_transfer")
        self.assertEqual(asked, ["b"])                 # the AI is not asked about the user's own transfers


if __name__ == "__main__":
    unittest.main()


class OwnNamePairs(unittest.TestCase):
    def test_transfers_in_the_holders_name_pair_across_accounts_without_the_word_self(self):
        from nisaab.transfers import match_own_account_transfers
        out = Transaction("ubl-1", "UBL", "2025-07-02", "RAAST OUT TO SANA IQBAL NAYAPAY 03214567890", 20000, 0)
        into = Transaction("nyp-1", "NayaPay", "2025-07-02", "Raast In Incoming fund transfer from Sana Iqbal UBL-6789", 0, 20000)
        self.assertEqual(match_own_account_transfers([out, into])[0], [])                      # no SELF: not paired
        names = ["Sana Iqbal"]
        pairs, _ = match_own_account_transfers([out, into], lambda n: _own_name(n, names))
        self.assertEqual(pairs, [("ubl-1", "nyp-1")])
