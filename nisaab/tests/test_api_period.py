import json
import unittest
from pathlib import Path

from nisaab import analyse_wealth_statement


class ReportingPeriod(unittest.TestCase):
    def setUp(self):
        self.args = json.loads((Path(__file__).resolve().parents[1] / "examples/input.json").read_text())
        self.args["opening_wealth"]["closing_date"] = "2026-07-31"
        self.args["documents"][0]["date"] = "2026-07-15"

    def test_interim_accepts_an_attributed_deduction_before_close(self):
        result = analyse_wealth_statement(**self.args)
        self.assertTrue(result["period"]["interim"])
        self.assertEqual(result["withholding"]["claimable"], 150)

    def test_undated_and_future_certificates(self):
        doc = self.args["documents"][0]
        del doc["date"]
        with self.assertRaisesRegex(ValueError, "Interim withholding"):
            analyse_wealth_statement(**self.args)
        doc["period_start"], doc["period_end"] = "2026-07-01", "2026-08-01"
        with self.assertRaisesRegex(ValueError, "Interim withholding"):
            analyse_wealth_statement(**self.args)

    def test_interim_prevents_claim_using_future_annual_totals(self):
        self.args["documents"][0]["facts"] = {"annual_profit_complete": True}
        with self.assertRaisesRegex(ValueError, "Full-year"):
            analyse_wealth_statement(**self.args)

    def test_incomplete_bank_suppresses_arithmetic_guess(self):
        self.args["statements"][0]["complete"] = False
        r = analyse_wealth_statement(**self.args)
        self.assertEqual(r["gap_explanations"]["arithmetic_status"], "bank_evidence_incomplete")
        self.assertEqual(r["gap_explanations"]["alternatives"], [])
        self.assertEqual(next(f["severity"] for f in r["risk"]["findings"] if f["check"] == "gap"), "medium")

    def test_usd_statement_is_rejected(self):
        self.args["statements"][0]["currency"] = "USD"
        with self.assertRaisesRegex(ValueError, "PKR"):
            analyse_wealth_statement(**self.args)

    def test_posting_beyond_cutoff(self):
        self.args["statements"][0]["transactions"][-1]["date"] = "2026-08-01"
        with self.assertRaisesRegex(ValueError, "reporting date"):
            analyse_wealth_statement(**self.args)
