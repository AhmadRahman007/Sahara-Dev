"""Fixes from the full test with a made-up salaried person (4 Dec 2026): a dividend "net of WHT", tax sections named
in bank narrations, the run's own tax year on deductions, a user's confirmation counting as identified, a cash deposit
of one's own cash, sold assets with their cost, and the AI asked once per distinct narration."""
import unittest
from unittest import mock

from nisaab import analyse_wealth_statement
from nisaab import ai_suggest
from nisaab.classifier import evidence
from nisaab.ledger import Transaction
from nisaab.withholding import _bank_kind


def tx(i, day, narration, debit=0, credit=0, account="A"):
    return {"id": i, "date": day, "narration": narration, "debit": debit, "credit": credit}


def statement(rows, opening=1_000_000, account="A"):
    bal = opening
    out = []
    for r in rows:
        bal += r["credit"] - r["debit"]
        out.append({**r, "balance": bal})
    return {"account_id": account, "opening_balance": opening, "closing_balance": bal, "transactions": out}


def wealth(opening, closing, context=None):
    return {"tax_year": 2026, "taxpayer_type": "salaried", "closing_date": "2026-06-30",
            "opening": opening, "closing": closing, "context": context or {}}


NONE = {"cash": 0, "assets": {}, "liabilities": {}}


class NetOfTax(unittest.TestCase):
    def test_dividend_net_of_wht_is_a_dividend(self):
        t = Transaction("d", "A", "2025-11-15", "DIVIDEND ENGRO FERTILIZERS NET OF WHT U/S 150", 0, 42500)
        self.assertEqual(evidence(t)[0], "dividend")

    def test_profit_net_of_tax_is_bank_profit(self):
        t = Transaction("p", "A", "2025-11-28", "PROFIT PAID NET OF TAX", 0, 9000)
        self.assertEqual(evidence(t)[0], "bank_profit")

    def test_plain_tax_and_dividend_together_still_need_a_person(self):
        t = Transaction("x", "A", "2025-11-15", "DIVIDEND WHT ADJUSTMENT", 0, 500)
        self.assertIsNone(evidence(t)[0])

    def test_net_of_tax_credit_is_not_a_tax_reversal(self):
        s = statement([tx("a", "2025-08-01", "FBR CPR PAYMENT ADVANCE TAX 236C PSID 102938475610", debit=427500),
                       tx("b", "2025-11-15", "DIVIDEND ENGRO NET OF WHT U/S 150", credit=42500)])
        w = analyse_wealth_statement([s], wealth({"cash": 0, "assets": {"Plot": 6_000_000}, "liabilities": {}},
                                {"cash": 0, "assets": {"Plot": 6_000_000}, "liabilities": {}}), [],
                    suggester=lambda rows: {})["withholding"]
        d = [e for e in w["deductions"] if e["deduction_id"] == "bank:a"][0]
        self.assertEqual(d["issues"], [])


class SectionsInNarrations(unittest.TestCase):
    def test_sections(self):
        self.assertEqual(_bank_kind("FBR CPR PAYMENT ADVANCE TAX 236C PSID 1"), "property_sale")
        self.assertEqual(_bank_kind("EXCISE ISLAMABAD REGISTRATION ADVANCE TAX 231B ICT-AB-123"), "vehicle_registration")
        self.assertEqual(_bank_kind("EXCISE TOKEN TAX ICT-AB-123 INCOME TAX 234"), "vehicle_token")
        self.assertEqual(_bank_kind("WHT U/S 151 ON PROFIT"), "bank_profit")
        self.assertIsNone(_bank_kind("EXCISE TOKEN FEE"))

    def test_deductions_carry_the_runs_tax_year(self):
        s = statement([tx("a", "2025-08-01", "FBR CPR PAYMENT ADVANCE TAX 236C", debit=427500)])
        w = analyse_wealth_statement([s], wealth({"cash": 0, "assets": {"Plot": 6_000_000}, "liabilities": {}},
                                {"cash": 0, "assets": {"Plot": 6_000_000}, "liabilities": {}}), [],
                    suggester=lambda rows: {})["withholding"]
        d = w["deductions"][0]
        self.assertEqual((d["section"], d["tax_year"]), ("236C", 2026))


class UserConfirmations(unittest.TestCase):
    def setUp(self):
        self.s = statement([tx("car", "2025-09-12", "IBFT FROM USMAN KHAN", credit=2_450_000),
                            tx("dep", "2026-04-02", "CASH DEP BRANCH F-10 SELF", credit=200000),
                            tx("fee", "2026-04-12", "SMS ALERT CHARGES", debit=1200)])

    def run_with(self, context, opening, closing):
        r = analyse_wealth_statement([self.s], wealth(opening, closing, {}), [], suggester=lambda rows: {})
        fp = {e["transaction"]["id"]: e["posting_fingerprint"] for e in r["ledger"]}
        cats = {"fee": "other_out", "dep": "other_in", "car": "asset_sale_proceeds"}
        decisions = {k: {"category": v, "evidence_id": "e-" + k, "expected_posting": fp[k]} for k, v in cats.items()}
        return analyse_wealth_statement([self.s], wealth(opening, closing, {"category_decisions": decisions, **context}), [],
                       suggester=lambda rows: {})

    def test_everything_confirmed_balances_with_sale_cost_and_own_cash(self):
        opening = {"cash": 300_000, "assets": {"Car Corolla 2018": 3_200_000}, "liabilities": {}}
        # 1,000,000 bank + 300,000 cash + car 3,200,000 = 4,500,000. The car is sold at a loss of 750,000,
        # 200,000 of the cash goes into the bank, 1,200 of fees: 3,748,800 at the end.
        closing = {"cash": 100_000, "assets": {}, "liabilities": {}}
        r = self.run_with({"sale_costs": {"car": 3_200_000},
                           "posting_allocations": {"dep": [{"amount": 200000, "evidence_id": "own-cash", "kind": "capital"}]}},
                          opening, closing)
        rec = r["reconciliation"]
        self.assertEqual(rec["gap"], 0)
        self.assertNotIn("The wealth effect of unidentified receipts or payments is provisional. Supply their purpose "
                         "and supporting evidence.", rec["review"])
        self.assertFalse([f for f in r["risk"]["findings"] if "Cash deposit" in f["reason"]])

    def test_without_the_sale_cost_the_gain_counts_as_zero(self):
        opening = {"cash": 300_000, "assets": {"Car Corolla 2018": 3_200_000}, "liabilities": {}}
        closing = {"cash": 100_000, "assets": {}, "liabilities": {}}
        r = self.run_with({"posting_allocations": {"dep": [{"amount": 200000, "evidence_id": "own-cash", "kind": "capital"}]}},
                          opening, closing)
        self.assertEqual(r["reconciliation"]["gap"], -750_000)


class AskOncePerNarration(unittest.TestCase):
    def test_same_narration_sent_once_and_answer_shared(self):
        rows = [Transaction(f"f{i}", "A", f"2025-{7 + i:02d}-26", "Bill Payment Foodpanda", 7000 + i, 0) for i in range(4)]
        rows.append(Transaction("k", "A", "2025-07-27", "Raast Payment to Ahmed Kiryana", 5800, 0))
        sent = []

        def fake(url, token, items, timeout):
            sent.append([i["narration"] for i in items])
            return [{"id": i["id"], "category": "household_expense", "confidence": 0.88} for i in items]

        with mock.patch.object(ai_suggest, "_request", fake):
            out = ai_suggest.remote_suggester("http://x", "t")(rows)
        self.assertEqual(sorted(sent[0]), ["Bill Payment Foodpanda", "Raast Payment to Ahmed Kiryana"])
        self.assertEqual(set(out), {"f0", "f1", "f2", "f3", "k"})
        self.assertEqual({out[f"f{i}"]["id"] for i in range(4)}, {"f0", "f1", "f2", "f3"})

    def test_a_failed_batch_is_tried_again(self):
        rows = [Transaction("a", "A", "2025-07-01", "Mobile Load Jazz", 1000, 0)]
        calls = []

        def flaky(url, token, items, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise ConnectionResetError("dropped")
            return [{"id": "a", "category": "utility_bill", "confidence": 0.9}]

        with mock.patch.object(ai_suggest, "_request", flaky):
            out = ai_suggest.remote_suggester("http://x", "t")(rows)
        self.assertEqual(len(calls), 2)
        self.assertEqual(out["a"]["category"], "utility_bill")


class NoSecondWaitAfterATimeout(unittest.TestCase):
    def test_timeout_is_not_retried(self):
        calls = []

        def slow(url, token, items, timeout):
            calls.append(timeout)
            raise TimeoutError("cold start")

        rows = [Transaction("a", "A", "2025-07-01", "Mobile Load Jazz", 1000, 0)]
        with mock.patch.object(ai_suggest, "_request", slow):
            out = ai_suggest.remote_suggester("http://x", "t")(rows)
        self.assertEqual(out, {})
        self.assertEqual(calls, [150], "one wait of at most 150 s, then the postings go to review")


if __name__ == "__main__":
    unittest.main()
