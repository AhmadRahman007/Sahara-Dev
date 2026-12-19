"""Run with:  python -m pytest -q"""
# pyright: reportArgumentType=false
from decimal import Decimal

import pytest

from calculator import (Arrear, Employer, HandOff, Property, Receipt, TaxCase, Vehicle, calculate_income_tax,
                        single, calculate_slab_tax, slab_tax_for_year)


def golden(**changes):
    base = dict(gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
                zakat_deducted=9_500, employer_tax=272_400, other_tax_paid=45_000)
    base.update(changes)
    return calculate_income_tax(single(**base))


# --- Golden person -----------------------------------------------------------
def test_golden_person():
    r = golden()
    assert r.exempt_medical == 180_000
    assert r.taxable_income == 2_870_500
    assert r.total_tax == 270_215
    assert r.tax_paid == 317_400
    assert r.outcome == "refund" and r.balance == -47_185


def test_golden_without_advance_tax():
    r = golden(other_tax_paid=0)
    assert r.outcome == "refund" and r.balance == -2_185


# --- Medical allowance ---------------------------------------------------------
def test_medical_capped_at_10pct_of_basic():
    r = golden(medical_allowance=250_000)          # only 180,000 is tax-free
    assert r.exempt_medical == 180_000
    assert r.taxable_income == 2_870_500


def test_no_medical_allowance():
    r = golden(medical_allowance=0)
    assert r.taxable_income == 3_050_500


# --- Slab boundaries --------------------------------------------------------
@pytest.mark.parametrize("income, tax", [
    (0, 0), (600_000, 0), (900_000, 3_000), (1_200_000, 6_000), (1_700_000, 61_000),
    (2_200_000, 116_000), (3_200_000, 346_000), (3_650_000, 481_000),
    (4_100_000, 616_000), (6_000_000, 1_281_000), (10_000_000, 2_681_000),
])
def test_slabs(income, tax):
    assert calculate_slab_tax(Decimal(income))[0] == tax


def test_one_rupee_over_threshold():
    assert calculate_slab_tax(Decimal(600_001))[0] == Decimal("0.01")


# --- Surcharge ---------------------------------------------------------------
def test_no_surcharge_at_exactly_10m():
    r = calculate_income_tax(single(gross_salary=10_000_000, basic_salary=10_000_000))
    assert r.surcharge == 0 and r.total_tax == 2_681_000


def test_surcharge_above_10m():
    r = calculate_income_tax(single(gross_salary=12_000_000, basic_salary=12_000_000))
    assert r.slab_tax == 3_381_000
    assert r.surcharge == 304_290
    assert r.total_tax == 3_685_290


# --- Outcomes ----------------------------------------------------------------
def test_payable():
    r = golden(employer_tax=200_000, other_tax_paid=0)
    assert r.outcome == "payable" and r.balance == 70_215


def test_nil():
    r = golden(employer_tax=270_215, other_tax_paid=0)
    assert r.outcome == "nil" and r.balance == 0


def test_below_threshold_gets_full_refund():
    r = calculate_income_tax(single(gross_salary=640_000, basic_salary=400_000,
                         medical_allowance=40_000, other_tax_paid=1_500))
    assert r.taxable_income == 600_000 and r.total_tax == 0
    assert r.outcome == "refund" and r.balance == -1_500


# --- Bad input ---------------------------------------------------------------
def test_negative_rejected():
    with pytest.raises(ValueError):
        golden(employer_tax=-1)


def test_basic_above_gross_rejected():
    with pytest.raises(ValueError):
        golden(basic_salary=4_000_000)


# --- More than one employer ----------------------------------------------------
def job_change(**b_changes):
    b = dict(gross_salary=1_500_000, basic_salary=900_000, medical_allowance=90_000,
             tax_deducted=100_000, label="Employer B")
    b.update(b_changes)
    return TaxCase(employers=[
        Employer(1_300_000, 700_000, 70_000, 20_000, label="Employer A"),   # includes 100,000 leave encashment
        Employer(**b),
    ])


def test_job_change_combines_salaries():
    r = calculate_income_tax(job_change())
    assert r.gross_salary == 2_800_000
    assert r.exempt_medical == 160_000
    assert r.taxable_income == 2_640_000
    assert r.total_tax == 217_200
    assert r.employer_tax == 120_000


def test_job_change_tax_payable_with_note():
    r = calculate_income_tax(job_change())
    assert r.outcome == "payable" and r.balance == 97_200
    assert any("higher slab" in n for n in r.notes)


def test_job_change_combined_income_crosses_slab():
    # Each job alone sits in a lower slab; combined lands in the 23% slab
    a, b = calculate_income_tax(job_change()).employers
    assert calculate_slab_tax(a.salary_income)[0] < 116_000 and calculate_slab_tax(b.salary_income)[0] < 116_000
    assert calculate_income_tax(job_change()).taxable_income > 2_200_000


def test_medical_cap_is_per_employer():
    # Employer B pays more medical than 10% of its basic: only 90,000 of it is exempt
    r = calculate_income_tax(job_change(medical_allowance=150_000))
    assert r.employers[1].exempt_medical == 90_000
    assert r.exempt_medical == 160_000


def test_job_change_with_enough_tax_deducted_gets_refund():
    r = calculate_income_tax(job_change(tax_deducted=250_000))
    assert r.outcome == "refund" and r.balance == -52_800
    assert r.notes == []


def test_two_employers_same_as_one_when_totals_match():
    # Same totals split across two employers give the same tax as one employer
    two = calculate_income_tax(TaxCase(employers=[Employer(1_530_000, 900_000, 90_000, 136_200),
                                       Employer(1_530_000, 900_000, 90_000, 136_200)],
                            zakat_deducted=9_500, other_tax_paid=45_000))
    one = golden()
    assert two.taxable_income == one.taxable_income and two.total_tax == one.total_tax
    assert two.balance == one.balance


def test_no_employers_rejected():
    with pytest.raises(ValueError):
        TaxCase(employers=[])


# --- Tax credits: donations (s.61) and voluntary pension (s.63) ----------------
def credits_case(**changes):
    base = dict(gross_salary=2_400_000, basic_salary=1_500_000, medical_allowance=150_000,
                employer_tax=125_000, zakat_deducted=25_000)
    base.update(changes)
    return calculate_income_tax(single(**base))


def test_donation_and_vps_credits():
    r = credits_case(donations=100_000, vps_contribution=200_000)
    assert r.taxable_income == 2_225_000
    assert r.tax_before_credits == 121_750
    assert r.donation_credit == 5_472          # 121,750 / 2,225,000 x 100,000 = 5,471.91
    assert r.vps_credit == 10_944              # 121,750 / 2,225,000 x 200,000 = 10,943.82
    assert r.total_tax == 105_334
    assert r.outcome == "refund" and r.balance == -19_666


def test_credits_do_not_change_taxable_income_or_slab():
    without = credits_case()
    with_credits = credits_case(donations=100_000)
    assert with_credits.taxable_income == without.taxable_income
    assert with_credits.slab_tax == without.slab_tax


def test_donation_capped_at_30pct():
    r = credits_case(donations=1_000_000)       # cap = 30% x 2,225,000 = 667,500
    assert r.donation_credit == 36_525           # 121,750 / 2,225,000 x 667,500
    assert any("donations counts" in n for n in r.notes)


def test_donation_to_associate_capped_at_15pct():
    r = credits_case(donations_to_associate=500_000)   # cap = 15% = 333,750
    assert r.donation_credit == 18_263                  # 121,750 / 2,225,000 x 333,750 = 18,262.5


def test_associate_and_other_donations_share_the_30pct_cap():
    r = credits_case(donations=500_000, donations_to_associate=500_000)   # 500,000 + 333,750 > 667,500
    assert r.donation_credit == 36_525


def test_vps_capped_at_20pct():
    r = credits_case(vps_contribution=1_000_000)        # cap = 20% = 445,000
    assert r.vps_credit == 24_350                       # 121,750 / 2,225,000 x 445,000


def test_no_credit_when_no_tax():
    r = calculate_income_tax(single(gross_salary=600_000, basic_salary=400_000, donations=50_000,
                         vps_contribution=50_000))
    assert r.donation_credit == 0 and r.vps_credit == 0 and r.total_tax == 0


def test_credit_uses_slab_tax_not_surcharge():
    r = calculate_income_tax(single(gross_salary=12_000_000, basic_salary=12_000_000, donations=1_200_000))
    # 3,381,000 / 12,000,000 x 1,200,000 = 338,100 (surcharge left out of A)
    assert r.donation_credit == 338_100
    assert r.total_tax == 3_685_290 - 338_100


def test_golden_person_unchanged_by_credit_code():
    r = golden()
    assert r.donation_credit == 0 and r.vps_credit == 0
    assert r.total_tax == 270_215 and r.balance == -47_185



# --- Rent (Income from Property) -------------------------------------------------
def test_rent_added_to_taxable_income_after_deductions():
    r = golden(rent_received=600_000, rent_property_tax=12_000)
    assert r.property_income == 468_000                 # 600,000 - 120,000 repairs - 12,000 property tax
    assert r.taxable_income == 3_338_500
    assert r.total_tax == 387_550                       # rent pushes the person into the 30% slab


def test_rent_admin_costs_capped_at_4pct():
    r = golden(rent_received=500_000, rent_admin_costs=50_000)    # cap 20,000
    assert r.property_income == 500_000 - 100_000 - 20_000


def test_tenant_tax_counts_as_paid():
    without = golden(rent_received=600_000)
    with_wht = golden(rent_received=600_000, rent_tax_deducted=30_000)
    assert with_wht.tax_paid - without.tax_paid == 30_000
    assert with_wht.balance == without.balance - 30_000


def test_rent_loss_not_below_zero():
    r = golden(rent_received=100_000, rent_loan_profit=200_000)
    assert r.property_income == 0
    assert any("more than the rent" in n for n in r.notes)


# --- 75% salary rule -----------------------------------------------------------------
def test_hand_off_when_salary_exactly_75pct():
    # salary income 1,500,000; rent income 500,000 -> salary is exactly 75% of 2,000,000
    with pytest.raises(HandOff, match="75%"):
        calculate_income_tax(single(gross_salary=1_500_000, basic_salary=1_000_000, rent_received=625_000))


def test_salaried_just_above_75pct():
    r = calculate_income_tax(single(gross_salary=1_500_000, basic_salary=1_000_000, rent_received=624_000))
    assert r.property_income == 499_200
    assert r.taxable_income == 1_999_200


# --- Final-tax income (bank profit, savings certificates, dividends) -----------------
def test_bank_profit_kept_out_of_taxable_income():
    r = golden(bank_profit=80_000, bank_profit_tax_deducted=16_000)
    assert r.taxable_income == 2_870_500               # unchanged
    assert r.final_tax_total == 16_000
    assert r.balance == -47_185                        # fully deducted at source: no change to refund


def test_final_tax_rates():
    r = golden(bank_profit=100_000, savings_certificate_profit=100_000, dividends=100_000)
    taxes = {f.label: f.tax for f in r.final_taxes}
    assert taxes == {"Bank profit": 20_000, "Savings certificates profit": 15_000, "Dividends": 15_000}


def test_under_deducted_final_tax_is_payable():
    r = golden(dividends=100_000, dividend_tax_deducted=10_000)       # 15,000 due
    assert r.final_taxes[0].shortfall == 5_000
    assert r.balance == -47_185 + 5_000


def test_over_deducted_final_tax_not_refunded():
    r = golden(bank_profit=100_000, bank_profit_tax_deducted=40_000)  # 20,000 due
    assert r.final_taxes[0].tax == 40_000
    assert r.balance == -47_185
    assert any("Active Taxpayers List" in n for n in r.notes)


def test_mutual_fund_dividend_rate_override():
    r = golden(dividends=100_000, dividend_rate=25, dividend_tax_deducted=25_000)
    assert r.final_taxes[0].tax == 25_000 and r.final_taxes[0].shortfall == 0


def test_final_income_does_not_change_credits():
    # credits use tax and taxable income only; bank profit must not dilute them
    a = credits_case(donations=100_000)
    b = credits_case(donations=100_000, bank_profit=500_000, bank_profit_tax_deducted=100_000)
    assert a.donation_credit == b.donation_credit


def test_hand_off_profit_on_debt_above_5m():
    with pytest.raises(HandOff, match="5 million"):
        golden(bank_profit=5_000_001)


def test_everything_together():
    r = golden(rent_received=600_000, rent_property_tax=12_000,
               bank_profit=80_000, bank_profit_tax_deducted=16_000,
               dividends=50_000, dividend_tax_deducted=7_500)
    assert r.total_tax == 387_550 + 23_500
    assert r.tax_paid == 272_400 + 45_000 + 23_500
    assert r.outcome == "payable" and r.balance == 70_150


# --- Medical allowance when employer also reimburses medical bills ------------------
def test_medical_allowance_taxable_when_employer_reimburses():
    r = calculate_income_tax(TaxCase(employers=[Employer(3_060_000, 1_800_000, 180_000, 272_400,
                                              medical_reimbursed=True)],
                          zakat_deducted=9_500, other_tax_paid=45_000))
    assert r.exempt_medical == 0
    assert r.taxable_income == 3_050_500


# --- Tax on bills ------------------------------------------------------------------
def test_phone_and_internet_tax_counts_as_paid():
    r = golden(telecom_tax_paid=6_000)
    assert r.tax_paid == 317_400 + 6_000
    assert r.balance == -47_185 - 6_000


def test_electricity_split_minimum_and_adjustable():
    # 40,000 bill, 3,000 tax: tax on the 10,000 above 30,000 (750) is adjustable, 2,250 is minimum tax
    r = golden(electricity_bills=[(40_000, 3_000)])
    assert r.electricity_tax_adjustable == 750
    assert r.electricity_minimum_tax == 2_250


def test_electricity_bill_under_30k_all_minimum_tax():
    r = golden(electricity_bills=[(26_000, 1_950)])
    assert r.electricity_minimum_tax == 1_950 and r.electricity_tax_adjustable == 0


def test_electricity_counts_as_paid_when_tax_is_higher():
    # Golden person's tax is far above the minimum, so all electricity tax reduces the balance
    r = golden(electricity_bills=[(40_000, 3_000)] * 12)
    assert r.balance == -47_185 - 36_000


def test_electricity_minimum_tax_is_never_refunded():
    r = calculate_income_tax(single(gross_salary=1_000_000, basic_salary=600_000, medical_allowance=60_000,
                         employer_tax=3_000, telecom_tax_paid=6_000,
                         electricity_bills=[(40_000, 3_000)] * 4 + [(26_000, 1_950)] * 2))
    assert r.slab_tax == 3_400
    assert r.electricity_minimum_tax == 12_900 and r.electricity_tax_adjustable == 3_000
    assert r.total_tax == 12_900                  # raised to the minimum tax
    assert r.outcome == "refund" and r.balance == -12_000   # adjustable 3,000 + phone 6,000 + employer 3,000
    assert any("Active Taxpayers List" in n for n in r.notes)


def test_electricity_below_threshold_person():
    # No slab tax at all: the minimum-tax part still stays as tax, only the adjustable part comes back
    r = calculate_income_tax(single(gross_salary=500_000, basic_salary=300_000,
                         electricity_bills=[(40_000, 3_000)]))
    assert r.total_tax == 2_250 and r.balance == -750


def test_bad_electricity_input_rejected():
    with pytest.raises(ValueError):
        golden(electricity_bills=[(10_000, 20_000)])



# --- Assets: vehicles and property -------------------------------------------------
def plain(**changes):
    """Golden person without the 45,000 lump: assets supply the advance tax instead."""
    return golden(other_tax_paid=0, **changes)


def test_golden_advance_tax_as_plot_purchase():
    r = plain(properties=[Property("bought", "plot", cost=3_000_000, advance_tax_236k=45_000)])
    assert r.asset_tax_adjustable == 45_000
    assert r.balance == -47_185                 # identical to the golden person


def test_owned_assets_without_tax_change_nothing():
    r = plain(vehicles=[Vehicle("owned", cost=1_800_000)], properties=[Property("owned", cost=5_000_000)])
    assert r.balance == -2_185


def test_car_bought_231b_and_token_tax_adjustable():
    r = plain(vehicles=[Vehicle("bought", cost=4_500_000, advance_tax_231b=90_000, token_tax_234=5_000)])
    assert r.asset_tax_adjustable == 95_000
    assert r.balance == -2_185 - 95_000


def test_car_sold_no_tax_effect_and_no_capital_gain_note():
    r = plain(vehicles=[Vehicle("sold", cost=1_500_000, sale_price=1_700_000)])
    assert r.balance == -2_185
    assert not any("capital gain" in n for n in r.notes)


def test_property_sold_236c_adjustable_with_capital_gain_note():
    r = plain(properties=[Property("sold", cost=4_000_000, sale_price=6_000_000, advance_tax_236c=270_000)])
    assert r.asset_tax_adjustable == 270_000 and r.asset_minimum_tax == 0
    assert r.balance == -2_185 - 270_000
    assert any("capital gain" in n for n in r.notes)


def test_property_bought_and_sold_same_year_236c_is_minimum_tax():
    # Low earner: the 236C becomes a floor on tax and is not refunded
    r = calculate_income_tax(single(gross_salary=900_000, basic_salary=600_000, employer_tax=3_000,
                         properties=[Property("sold", cost=4_000_000, sale_price=4_500_000,
                                              advance_tax_236c=200_000, bought_this_year=True)]))
    assert r.slab_tax == 3_000
    assert r.asset_minimum_tax == 200_000
    # Bought after 1 July 2024, so the gain of 500,000 is taxed at 15% (s.37(1A)) as its own block, on top
    assert r.total_tax == 200_000 + 75_000
    assert r.balance == 275_000 - 203_000


def test_same_year_236c_counts_fully_when_tax_is_higher():
    r = plain(properties=[Property("sold", advance_tax_236c=100_000, bought_this_year=True)])
    assert r.asset_minimum_tax == 100_000
    assert r.total_tax == 270_215
    assert r.balance == -2_185 - 100_000


def test_minimum_taxes_add_up():
    # Electricity minimum tax and same-year 236C together set the floor
    r = calculate_income_tax(single(gross_salary=500_000, basic_salary=300_000,
                         electricity_bills=[(26_000, 1_950)],
                         properties=[Property("sold", advance_tax_236c=10_000, bought_this_year=True)]))
    assert r.total_tax == 11_950 and r.balance == 0


def test_bad_asset_state_rejected():
    with pytest.raises(ValueError):
        Vehicle("leased")
    with pytest.raises(ValueError):
        Property("rented")



# --- School fees (s.60D) -------------------------------------------------------------
def low_earner(**changes):
    base = dict(gross_salary=1_300_000, basic_salary=800_000, medical_allowance=80_000, employer_tax=10_000)
    base.update(changes)
    return calculate_income_tax(single(**base))


def test_school_fee_allowance_5pct_of_fees():
    r = low_earner(school_fees_paid=600_000, children=2)       # 5% = 30,000 < 25% income, < 120,000
    assert r.school_fee_allowance == 30_000
    assert r.taxable_income == 1_220_000 - 30_000


def test_school_fee_allowance_capped_per_child():
    r = low_earner(school_fees_paid=3_000_000, children=1)     # 5% = 150,000 -> cap 60,000
    assert r.school_fee_allowance == 60_000


def test_no_school_fee_allowance_at_or_above_1_5m():
    r = golden(school_fees_paid=600_000, children=2)
    assert r.school_fee_allowance == 0 and r.taxable_income == 2_870_500
    assert any("1.5 million" in n for n in r.notes)


def test_school_fee_needs_children():
    assert low_earner(school_fees_paid=600_000).school_fee_allowance == 0


# --- Home-loan markup credit (s.63A) ---------------------------------------------------
def test_home_loan_credit_average_rate():
    r = golden(home_loan_markup=300_000)
    # 270,215 / 2,870,500 x 300,000 = 28,240.55
    assert r.home_loan_credit == 28_241
    assert r.total_tax == 270_215 - 28_241


def test_home_loan_credit_capped_at_30pct():
    r = golden(home_loan_markup=2_000_000)                     # cap 861,150
    assert r.home_loan_credit == 81_065                        # 270,215 / 2,870,500 x 861,150 = 81,064.5


# --- Gifts and loans as income (s.39) ----------------------------------------------------
def test_gift_from_relative_through_bank_not_income():
    r = golden(receipts=[Receipt("gift", 500_000)])
    assert r.other_sources_income == 0 and r.total_tax == 270_215


def test_gift_from_non_relative_is_income():
    r = golden(receipts=[Receipt("gift", 200_000, from_relative=False)])
    assert r.other_sources_income == 200_000
    assert r.taxable_income == 3_070_500


def test_cash_gift_from_relative_is_income():
    r = golden(receipts=[Receipt("gift", 200_000, through_bank=False)])
    assert r.other_sources_income == 200_000


def test_loan_from_person_without_ntn_is_income():
    r = golden(receipts=[Receipt("loan", 300_000, giver_has_ntn=False)])
    assert r.other_sources_income == 300_000


def test_bank_loan_through_bank_not_income():
    r = golden(receipts=[Receipt("loan", 1_000_000)])
    assert r.other_sources_income == 0


def test_taxable_gift_counts_in_75pct_test():
    with pytest.raises(HandOff):
        calculate_income_tax(single(gross_salary=1_500_000, basic_salary=1_000_000,
                         receipts=[Receipt("gift", 500_000, from_relative=False)]))


# --- Arrears (s.12(7)) ---------------------------------------------------------------------
def test_prior_year_tables():
    assert slab_tax_for_year(Decimal(900_000), 2025) == 15_000
    assert slab_tax_for_year(Decimal(1_300_000), 2025) == 45_000
    assert slab_tax_for_year(Decimal(3_000_000), 2024) == 300_000      # 165,000 + 22.5% x 600,000
    assert slab_tax_for_year(Decimal(13_000_000), 2023) == 3_305_000   # 2,955,000 + 35% x 1,000,000


def test_arrears_election_used_when_it_saves_tax():
    r = calculate_income_tax(single(gross_salary=3_060_000, basic_salary=1_800_000, medical_allowance=180_000,
                         employer_tax=272_400,
                         arrears=[Arrear(2025, 400_000, that_year_taxable_income=900_000)]))
    assert r.arrears_elected
    assert r.arrears_tax == 30_000
    assert r.total_tax == 180_400 + 30_000
    assert r.balance == -62_000
    assert r.salary_income == 2_880_000          # full salary still reported
    assert any("s.12(8)" in n for n in r.notes)


def test_arrears_election_skipped_when_it_does_not_help():
    # Earlier year was already in a high bracket: electing would cost more
    r = calculate_income_tax(single(gross_salary=1_000_000, basic_salary=600_000,
                         arrears=[Arrear(2025, 200_000, that_year_taxable_income=5_000_000)]))
    assert not r.arrears_elected
    assert r.total_tax == 4_000                  # 1% of (1,000,000 - 600,000): arrears taxed this year
    assert any("would not lower" in n for n in r.notes)


def test_arrears_unsupported_year_hands_off():
    with pytest.raises(HandOff):
        golden(arrears=[Arrear(2019, 100_000, 1_000_000)])


def test_arrears_more_than_salary_rejected():
    with pytest.raises(ValueError):
        golden(arrears=[Arrear(2025, 5_000_000, 1_000_000)])


def test_shares_sold_are_a_separate_block_settled_by_the_tax_deducted():
    base = single(1_800_000, 1_000_000, 100_000, employer_tax=50_000)
    r0 = calculate_income_tax(base)
    with_shares = single(1_800_000, 1_000_000, 100_000, employer_tax=50_000,
                         securities_gain=300_000, securities_tax_deducted=45_000)
    r = calculate_income_tax(with_shares)
    assert r.taxable_income == r0.taxable_income            # not added to the slab income
    assert r.total_tax == r0.total_tax + 45_000
    assert r.tax_paid == r0.tax_paid + 45_000
    assert r.balance == r0.balance                          # settled at source: no extra payable or refund
    line = [f for f in r.final_taxes if f.label.startswith("Capital gain")][0]
    assert (line.amount, line.tax, line.rate) == (300_000, 45_000, 15)


# ── Capital gain on property sold (s.37(1A)) ──
from datetime import date


def _sold(kind, acquired, sold=None, cost=5_000_000, price=9_500_000, **kw):
    return plain(properties=[Property("sold", kind=kind, cost=cost, sale_price=price, label="Plot F-17",
                                      acquired_on=acquired, sold_on=sold, **kw)])


def _gain_line(r):
    return next(f for f in r.final_taxes if f.label.startswith("Property gain"))


def test_property_gain_plot_held_over_6_years_is_zero():
    # Bought March 2019, sold August 2025: more than 6 years, open plot -> 0%
    r = _sold("plot", date(2019, 3, 15))                 # no sale date needed: 0% however late in the year
    line = _gain_line(r)
    assert line.amount == 4_500_000 and line.rate == 0 and line.tax == 0
    assert any("more than 6 years" in s for s in r.steps)


def test_property_gain_bought_after_july_2024_is_15_percent():
    r = _sold("house", date(2024, 9, 1), date(2025, 10, 1))
    line = _gain_line(r)
    assert line.rate == 15 and line.tax == 675_000 and line.shortfall == 675_000
    assert r.total_tax == 270_215 + 675_000


def test_property_gain_rate_by_kind_and_holding():
    # Held 1 to 2 years: plot 12.5%, house 10%, flat 7.5%
    for kind, rate in (("plot", "12.5"), ("house", "10"), ("flat", "7.5")):
        line = _gain_line(_sold(kind, date(2024, 3, 1), date(2025, 8, 1)))
        assert line.rate == Decimal(rate)
    # Flat held 2 to 3 years: 0%; house 7.5%
    assert _gain_line(_sold("flat", date(2023, 1, 1), date(2025, 8, 1))).rate == 0
    assert _gain_line(_sold("house", date(2023, 1, 1), date(2025, 8, 1))).rate == Decimal("7.5")


def test_property_gain_exactly_on_band_edge():
    # Exactly 2 years is still "more than 1 and up to 2"
    assert _gain_line(_sold("plot", date(2023, 8, 1), date(2025, 8, 1))).rate == Decimal("12.5")
    assert _gain_line(_sold("plot", date(2023, 8, 1), date(2025, 8, 2))).rate == Decimal("10")


def test_property_gain_needs_sale_date_only_near_an_edge():
    # Bought 1 Jan 2023: by 1 July 2025 held 2.5 years, by 30 June 2026 3.5 years -> plot rate 10% or 7.5%
    r = _sold("plot", date(2023, 1, 1))
    assert not [f for f in r.final_taxes if f.label.startswith("Property gain")]
    assert any("date you sold it" in n for n in r.notes)
    assert _gain_line(_sold("plot", date(2023, 1, 1), date(2025, 12, 1))).rate == 10
    assert _gain_line(_sold("plot", date(2023, 1, 1), date(2026, 3, 1))).rate == Decimal("7.5")


def test_property_gain_missing_purchase_date_or_loss():
    r = _sold("plot", None)
    assert not r.final_taxes and any("date you bought it is missing" in n for n in r.notes)
    r = _sold("plot", date(2019, 1, 1), price=4_000_000)
    assert not r.final_taxes and any("loss of Rs 1,000,000" in n for n in r.notes)


def test_property_gain_not_on_atl_is_taxed_at_the_slab_average_rate():
    # Division VIII: bought on/after 1 July 2024 and not on the ATL on the date of sale -> Division I rates, not
    # less than 15%. IRIS (live 19 Dec 2026) used the average rate of the slab tax on taxable income + the gain.
    r = _sold("house", date(2024, 9, 1), date(2025, 10, 1), on_atl=False)
    line = _gain_line(r)
    base = r.taxable_income + 4_500_000
    from calculator import calculate_slab_tax, general_slab_tax
    slab = calculate_slab_tax(base)[0] if r.salary_income * 100 > base * 75 else general_slab_tax(base)
    assert line.tax == (4_500_000 * slab / base).quantize(Decimal("1"))
    assert line.rate > 15 and any("not on the Active Taxpayers List" in s for s in r.steps)


def test_property_gain_not_on_atl_is_never_below_15_percent():
    # a small income and a small gain: the slab average is under 15%, so 15% stays
    r = plain(gross_salary=700_000, basic_salary=420_000, medical_allowance=0, employer_tax=0, zakat_deducted=0,
              properties=[Property("sold", kind="plot", cost=1_000_000, sale_price=1_100_000, label="Plot",
                                   acquired_on=date(2024, 9, 1), sold_on=date(2025, 10, 1), on_atl=False)])
    line = _gain_line(r)
    assert line.rate == 15 and line.tax == 15_000


def test_property_gain_not_on_atl_uses_the_general_table_when_salary_is_not_over_75_percent():
    # Live IRIS, 19 Dec 2026: taxable 3,276,000 + gain 1,200,000 = 4,476,000; salary 2,700,000 is 60% of it, so the
    # general table: 650,000 + 40% of 1,276,000 = 1,160,400 (25.92%) -> 311,099 (the salaried table gave 200,429)
    r = plain(gross_salary=3_276_000, basic_salary=1_965_600, medical_allowance=0, employer_tax=0, zakat_deducted=0,
              properties=[Property("sold", kind="plot", cost=4_000_000, sale_price=5_200_000, label="Plot I-14",
                                   acquired_on=date(2024, 9, 12), sold_on=date(2026, 3, 20), on_atl=False)])
    line = _gain_line(r)
    assert line.tax == 311_099 and line.rate == Decimal("25.92")
