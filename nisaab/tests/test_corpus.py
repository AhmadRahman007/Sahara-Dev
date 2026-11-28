import unittest
from nisaab.corpus import partitions, to_rows
from nisaab.eval_real import ROOT


class PublicData(unittest.TestCase):
    def test_all_partitions_load_with_compatible_labels(self):
        data, audit = partitions(ROOT)
        self.assertEqual(audit['public_regression']['rows'], 57)
        self.assertGreaterEqual(audit['external']['rows'], 150)
        self.assertGreaterEqual(len(audit['external']['by_bank']), 4)
        for records in data.values():
            rows, labels = to_rows(records)
            self.assertEqual(len(rows), len(labels))
            self.assertTrue(all(r['source_url'].startswith('https://') for r in records))

    def test_shipped_rule_copies_agree(self):
        self.assertEqual((ROOT / 'withholding_rules.json').read_bytes(),
                         (ROOT / 'nisaab' / 'withholding_rules.json').read_bytes())
