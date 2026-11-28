import copy
import json
import unittest
from dataclasses import asdict, replace

from nisaab.decisions import posting_fingerprint, resolve_decisions
from nisaab.ledger import Transaction


class CategoryReviews(unittest.TestCase):
    def setUp(self):
        self.t = Transaction("p-1", "acc-A", "2026-08-10", "RAAST ادائیگی", 0, "500.20", "800.20")
        self.decision = dict(category="gift_received", evidence_id="deed-line-2",
                             expected_posting=posting_fingerprint(self.t))

    def test_digest_is_stable_across_json_and_numeric_representations(self):
        row = json.loads(json.dumps(asdict(self.t))) | dict(debit="0.00", credit="500.200", balance="800.2")
        self.assertEqual(posting_fingerprint(Transaction(**row)), self.decision["expected_posting"])
        self.assertRegex(posting_fingerprint(self.t), r"^[a-f0-9]{64}$")

    def test_digest_covers_each_field_and_distinguishes_missing_from_zero_balance(self):
        for change in [dict(id="p-2"), dict(account_id="other"), dict(date="2026-08-11"),
                       dict(narration="RAAST"), dict(credit=500.19),dict(credit=0, debit=500.20),
                       dict(balance=None)]:
            with self.subTest(change=change):
                self.assertNotEqual(posting_fingerprint(replace(self.t, **change)), self.decision["expected_posting"])
        self.assertNotEqual(posting_fingerprint(replace(self.t,balance=None)), posting_fingerprint(replace(self.t,balance=0)))

    def test_merge_keeps_legacy_and_evidence_without_mutating_inputs(self):
        other = replace(self.t,id="p-2")
        ctx = dict(unrelated={"key":"keep"}, category_decisions={self.t.id:self.decision},
                   category_overrides={"p-2":"salary"})
        snapshot = copy.deepcopy(ctx)
        result = resolve_decisions([self.t,other],ctx)
        self.assertEqual(result["category_overrides"],{"p-1":"gift_received","p-2":"salary"})
        self.assertEqual(result["category_decisions"]["p-1"],self.decision)
        self.assertEqual(resolve_decisions([self.t,other], result), result)
        result["category_decisions"]["p-1"]["evidence_id"] = "another"
        self.assertEqual(ctx,snapshot)

    def test_stale_posting_rejected_even_if_legacy_override_agrees(self):
        ctx = dict(category_overrides={"p-1":"gift_received"}, category_decisions={"p-1":self.decision})
        with self.assertRaisesRegex(ValueError,"does not match"):
            resolve_decisions([replace(self.t,credit=501)],ctx)

    def test_decision_checks_direction_category_and_evidence(self):
        for change in [dict(category="utility_bill"),dict(category="invented"),dict(evidence_id="   "),
                       dict(evidence_id=None),dict(expected_posting=None),dict(category="own_transfer")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                resolve_decisions([self.t], {"category_decisions":{"p-1":self.decision | change}})
        with self.assertRaisesRegex(ValueError,"conflicting"):
            resolve_decisions([self.t],dict(category_overrides={"p-1":"salary"},category_decisions={"p-1":self.decision}))

    def test_posting_ids_and_object_shapes(self):
        for ctx in [dict(category_decisions=None), dict(category_overrides=[]), dict(category_decisions={"p-1":None}),
                    dict(category_decisions={"p-X":self.decision}), dict(category_overrides={"p-X":"salary"})]:
            with self.subTest(ctx=ctx), self.assertRaises(ValueError):
                resolve_decisions([self.t],ctx)
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            resolve_decisions([self.t,self.t],{})

    def test_legacy_own_transfer_override_remains_compatible(self):
        context = resolve_decisions([self.t],{"category_overrides":{self.t.id:"own_transfer"}})
        self.assertEqual(context["category_overrides"],{"p-1":"own_transfer"})
        self.assertEqual(context["category_decisions"],{})
