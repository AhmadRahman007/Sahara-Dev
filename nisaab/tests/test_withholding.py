import json
import unittest
from importlib.resources import files
from nisaab.withholding import collect_withholding_tax
from nisaab.ledger import CategorisedTransaction
from tests.test_core import tx


def doc(kind="phone", amount=150, key="x", **updates):
    return dict(id=key,kind=kind,tax_year=2027,tax_withheld=amount,
                evidence_ref="e-"+key,taxpayer_match=True) | updates


class Withholding(unittest.TestCase):
    def test_ordinary_adjustable_sections(self):
        kinds=("salary","phone","vehicle_token","vehicle_registration","cash_withdrawal")
        self.assertEqual(collect_withholding_tax([],[doc(k,10+i,k,facts=dict(on_atl_at_collection=False,daily_total_withdrawals_pkr=80000)) for i,k in enumerate(kinds)])["claimable"],60)

    def test_old_documents_are_provisional(self):
        r=collect_withholding_tax([],[dict(id="p",kind="phone",tax_year=2027,tax_withheld=45)])
        self.assertEqual((r["claimable"],r["provisional_adjustable"]),(0,45))

    def test_wrong_owner_blocks(self):
        self.assertEqual(collect_withholding_tax([],[doc(taxpayer_match=False)])["claimable"],0)

    def test_certificate_fed_and_unclassified(self):
        rows=[CategorisedTransaction(tx(i,v,n=n),"tax_paid",1) for i,v,n in [("1",90,"WHT PROFIT"),("2",20,"FED"),("3",8,"WHT")]]
        docs=[doc("bank_profit",90,"cert",covers_transactions=["1"]),doc("phone",45)]
        r=collect_withholding_tax(rows,docs)
        self.assertEqual((r["claimable"],len(r["deductions"])),(45,3))
        self.assertEqual(len(r["deductions"][0]["sources"]),2)

    def test_outside_year(self):
        self.assertEqual(collect_withholding_tax([],[dict(id="p",tax_year=2026)])["deductions"],[])
        with self.assertRaises(ValueError):
            collect_withholding_tax([],[doc(period_start="2026-06-01",period_end="2026-08-01")])

    def test_deposit_annual_boundary(self):
        for amount,treatment in [(5000000,"final"),(5000000.01,"minimum")]:
            d=doc("bank_profit",facts=dict(on_atl_at_collection=True,ordinary_resident_taxable_deposit=True,annual_profit_complete=True,annual_qualifying_profit_pkr=amount))
            r=collect_withholding_tax([],[d])
            self.assertEqual((r["deductions"][0]["treatment"],r["claimable"]),(treatment,0))
        self.assertEqual(collect_withholding_tax([],[doc("bank_profit")])["deductions"][0]["treatment"],"conditional")

    def test_dividend_excess(self):
        facts=dict(ordinary_taxable_s5_dividend=True,on_atl_at_collection=False,tenth_schedule_doubled=True)
        self.assertEqual(collect_withholding_tax([],[doc("dividend",facts=facts)])["claimable"],0)
        more=dict(filed_before_rule4_assessment=True,documented_tenth_schedule_excess_pkr=75)
        self.assertEqual(collect_withholding_tax([],[doc("dividend",facts=facts|more)])["claimable"],75)
        with self.assertRaises(ValueError):
            collect_withholding_tax([],[doc("dividend",facts=facts|more|{"documented_tenth_schedule_excess_pkr":74})])

    def test_property_year_boundary(self):
        for bought,expected in [("2026-06-30","adjustable"),("2026-07-01","minimum")]:
            d=doc("property_sale",facts=dict(ordinary_resident_seller=True,acquired_on=bought,sold_on="2026-07-01"))
            self.assertEqual(collect_withholding_tax([],[d])["deductions"][0]["treatment"],expected)
        self.assertEqual(collect_withholding_tax([],[doc("property_sale")])["claimable"],0)

    def test_electricity_component_and_annual_minimum(self):
        facts=dict(consumer_class="commercial",annual_bills_complete=True,annual_bill_pkr=450000,monthly_bill_pkr=52000)
        self.assertEqual(collect_withholding_tax([],[doc("electricity",facts=facts)])["claimable"],0)
        self.assertEqual(collect_withholding_tax([],[doc("electricity",facts=facts|{"documented_over_threshold_tax_pkr":41.25})])["claimable"],41.25)
        facts.update(annual_bill_pkr=360000,monthly_bill_pkr=30000)
        self.assertEqual(collect_withholding_tax([],[doc("electricity",facts=facts)])["deductions"][0]["treatment"],"minimum")
        facts.update(consumer_class="domestic",on_atl_at_collection=True)
        self.assertEqual(collect_withholding_tax([],[doc("electricity",facts=facts)])["deductions"][0]["treatment"],"conditional")

    def test_s231ab_conflict(self):
        for facts in [{},dict(on_atl_at_collection=False),dict(daily_total_withdrawals_pkr=80000),dict(on_atl_at_collection=True,daily_total_withdrawals_pkr=80000),dict(on_atl_at_collection=False,daily_total_withdrawals_pkr=50000)]:
            self.assertEqual(collect_withholding_tax([],[doc("cash_withdrawal",facts=facts)])["claimable"],0)

    def test_duplicate_same_line_any_order(self):
        a=doc()
        b=a|{"id":"second","deduction_id":"global"}
        for docs in [[a,a,b],[b,a,a]]:
            self.assertEqual(collect_withholding_tax([],docs)["claimable"],150)
        with self.assertRaises(ValueError):
            collect_withholding_tax([],[a,a|{"tax_withheld":1}])

    def test_overlap(self):
        a=doc(issuer_ref="telco",aggregate=True)
        b=doc(key="y",issuer_ref="telco",period_start="2026-07-01",period_end="2026-07-31")
        self.assertEqual(collect_withholding_tax([],[a,b])["claimable"],0)
        row=CategorisedTransaction(tx("r",100,n="WHT ATM"),"tax_paid",1)
        r=collect_withholding_tax([row],[doc("cash_withdrawal",100,facts=dict(on_atl_at_collection=False,daily_total_withdrawals_pkr=80000))])
        self.assertEqual((r["claimable"],r["provisional_adjustable"]),(100,0))

    def test_reversal(self):
        row=CategorisedTransaction(tx("r",c=10,n="WHT REVERSAL"),"refund",1)
        self.assertEqual(collect_withholding_tax([row],[doc()])["claimable"],0)
        correction=dict(id="rev",tax_year=2027,reverses_deduction_id="x",tax_withheld=10,covers_transactions=["r"])
        self.assertEqual(collect_withholding_tax([row],[doc(),correction])["claimable"],140)
        with self.assertRaises(ValueError):
            collect_withholding_tax([row],[doc(),correction|{"tax_withheld":15}])

    def test_unlinked_source(self):
        self.assertEqual(collect_withholding_tax([],[doc(covers_transactions=["missing"])])["claimable"],0)

    def test_source_per_section(self):
        laws=json.loads(files("nisaab").joinpath("withholding_rules.json").read_text())
        self.assertEqual(sum(r["verified"] for r in laws.values()),9)
        for r in laws.values():
            if r["verified"]:
                self.assertIn("download1.fbr.gov.pk",r["source_url"])
                self.assertTrue(r["legal_reference"])

    def test_mixed_tax_amount_kept_for_evidence(self):
        row=CategorisedTransaction(tx("mix",500,n="WHT AND SALES TAX"),"other_out",1)
        r=collect_withholding_tax([row],[])
        self.assertEqual((r["claimable"],r["deductions"]),(0,[]))
        self.assertEqual(r["evidence_review"][0]["transaction_id"],"mix")

    def test_deduction_date_agrees_with_document_period(self):
        with self.assertRaises(ValueError):
            collect_withholding_tax([],[doc(date="2026-06-29")])
        with self.assertRaises(ValueError):
            collect_withholding_tax([],[doc(date="2027-06-29",period_start="2026-07-01",period_end="2026-07-31")])
