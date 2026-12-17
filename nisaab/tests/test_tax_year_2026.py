"""Nisaab also balances TY2026 (1 July 2025 - 30 June 2026), the year IRIS currently files."""
import copy
import json
import re
import unittest
from pathlib import Path

from nisaab import analyse_wealth_statement


def _shift_year(obj, years=-1):
    """Every ISO date in the example moved back one year (2026-07-15 -> 2025-07-15)."""
    text = json.dumps(obj)
    text = re.sub(r'"(\d{4})-(\d{2})-(\d{2})"', lambda m: f'"{int(m[1]) + years}-{m[2]}-{m[3]}"', text)
    return json.loads(text)


class TaxYear2026(unittest.TestCase):
    def setUp(self):
        self.ty2027 = json.loads((Path(__file__).resolve().parents[1] / "examples/input.json").read_text())
        self.ty2026 = _shift_year(self.ty2027)
        self.ty2026["opening_wealth"]["tax_year"] = 2026
        for doc in self.ty2026["documents"]:
            if "tax_year" in doc:
                doc["tax_year"] = 2026

    def test_same_reconciliation_one_year_earlier(self):
        a = analyse_wealth_statement(**copy.deepcopy(self.ty2027))
        b = analyse_wealth_statement(**copy.deepcopy(self.ty2026))
        self.assertEqual(b["period"]["tax_year"], 2026)
        self.assertEqual(b["period"]["start"], "2025-07-01")
        self.assertEqual(a["reconciliation"], b["reconciliation"])

    def test_ty2026_rejects_a_ty2027_posting(self):
        args = copy.deepcopy(self.ty2026)
        args["statements"][0]["transactions"][-1]["date"] = "2026-07-02"
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            analyse_wealth_statement(**args)

    def test_unsupported_year(self):
        args = copy.deepcopy(self.ty2026)
        args["opening_wealth"]["tax_year"] = 2025
        with self.assertRaisesRegex(ValueError, "covers tax years"):
            analyse_wealth_statement(**args)

    def test_default_is_still_ty2027(self):
        args = copy.deepcopy(self.ty2027)
        args["opening_wealth"].pop("tax_year", None)
        self.assertEqual(analyse_wealth_statement(**args)["period"]["tax_year"], 2027)


if __name__ == "__main__":
    unittest.main()
