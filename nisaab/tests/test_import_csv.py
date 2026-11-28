from io import StringIO
import unittest
from nisaab.import_csv import import_statement


class BankCSV(unittest.TestCase):
    def setUp(self):
        self.mapping = dict(columns=dict(date="Day", narration="Text", amount="Amount"), date_format="%d/%m/%Y", positive_means="credit")
    def parse(self, data):
        return import_statement(StringIO("Day,Text,Amount\n"+data), self.mapping, "A", "0", "0")
    def test_masked_account_and_repeated_rows(self):
        row='02/08/2026,SHOP,"-1,23,456.50"\n'
        result=self.parse(row*2)["transactions"]
        self.assertEqual([t["debit"] for t in result],[123456.5,123456.5])
        self.assertNotEqual(result[0]["id"],result[1]["id"])
        self.assertEqual(result,self.parse(row*2)["transactions"])
    def test_no_silent_guessing(self):
        self.mapping.pop("positive_means")
        with self.assertRaisesRegex(ValueError,"positive_means"): self.parse("")
    def test_refuse_overprecision_and_bad_grouping(self):
        for value in ("inf","12.001","3,33"):
            with self.assertRaisesRegex(ValueError,"line 2"): self.parse(f'02/08/2026,SHOP,"{value}"\n')
    def test_order_and_debit_credit(self):
        mapping=dict(columns=dict(date='date',narration='n',debit='d',credit='c',id='id'),date_format='%Y-%m-%d',order='newest_first')
        src="date,n,d,c,id\n2026-07-04,ATM,20,,b\n2026-07-02,SAL,,100,a\n"
        rows=import_statement(StringIO(src),mapping,'A','0','80')['transactions']
        self.assertEqual([r['id'] for r in rows],['A:a','A:b'])
    def test_duplicate_headers_or_reference(self):
        with self.assertRaises(ValueError): self.parse("02/08/2026,SHOP,20,unexpected\n")
