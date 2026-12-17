"""
Release tests for the TY2027 calculator. Each expected figure was worked out by hand from the rules
(see docs/rules_sheet.md), not produced by the code. Nothing is trained until these all pass.
"""
from datetime import date

import pytest

from sahara_planner.calculator import (AssetSale, Unsupported, YearInput, calculate_yearly_tax, holding_band,
                                       load_rules, calculate_slab_tax)
from fractions import Fraction

R = load_rules(2027)


def tax(**kw):
    return calculate_yearly_tax(YearInput(tax_year=2027, **kw), R).total_tax


# 1-12: slabs --------------------------------------------------------------------------------------
@pytest.mark.parametrize("fid,salary,expected", [
    (1, 600_000, 0),
    (2, 1_200_000, 6_000),
    (3, 2_200_000, 116_000),
    (4, 3_200_000, 316_000),
    (5, 4_100_000, 541_000),
    (6, 5_600_000, 976_000),
    (7, 7_000_000, 1_424_000),
    (8, 10_000_000, 2_474_000),
])
def test_salaried_slabs(fid, salary, expected):
    assert tax(kind="salaried", income=salary) == expected


@pytest.mark.parametrize("fid,profit,expected", [
    (9, 1_200_000, 90_000),
    (10, 1_600_000, 170_000),
    (11, 3_200_000, 650_000),
    (12, 6_000_000, 1_790_000),
])
def test_business_slabs(fid, profit, expected):
    assert tax(kind="business", income=profit) == expected


# 13-17: credits and Zakat ---------------------------------------------------------------------------
def test_13_vps_within_cap():
    assert tax(kind="salaried", income=2_200_000, vps=220_000) == 104_400


def test_14_vps_capped_at_20_percent():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 2_200_000, vps=500_000), R)
    assert r.vps_credit == 23_200 and r.total_tax == 92_800


def test_15_donation_capped_at_30_percent():
    assert tax(kind="salaried", income=2_200_000, donation=700_000) == 81_200


def test_16_both_credits_use_pre_credit_tax():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 2_200_000, vps=440_000, donation=440_000), R)
    assert r.vps_credit == 23_200 and r.donation_credit == 23_200 and r.total_tax == 69_600


def test_17_zakat_reduces_taxable_income():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 2_200_000, zakat=100_000), R)
    assert r.taxable_income == 2_100_000 and r.total_tax == 105_000


# 18-20: shares ----------------------------------------------------------------------------------------
def shares(acq, sold, gain=200_000):
    return AssetSale(acquired=acq, sold=sold, gain=gain)


def test_18_shares_exactly_four_years():
    assert tax(kind="salaried", income=1_200_000, shares=shares(date(2023, 3, 1), date(2027, 3, 1))) == 21_000


def test_19_shares_more_than_four_years():
    assert tax(kind="salaried", income=1_200_000, shares=shares(date(2023, 3, 1), date(2027, 3, 2))) == 16_000


def test_20_shares_bought_after_july_2024_flat_rate():
    assert tax(kind="salaried", income=1_200_000, shares=shares(date(2025, 8, 1), date(2027, 3, 2))) == 36_000


# 21-24: plot and Zakat timing -------------------------------------------------------------------------
def plot(sold):
    return AssetSale(acquired=date(2021, 3, 1), sold=sold, gain=1_000_000, consideration=5_000_000, kind="open_plot")


def test_21_plot_exactly_six_years():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 0, plot=plot(date(2027, 3, 1))), R)
    assert r.plot_tax == 25_000 and r.advance_tax_on_plot_sale == 137_500
    assert r.payable_at_filing == -112_500          # s.236C(2): adjustable, the excess is refundable


def test_21b_advance_tax_adjusts_against_salary_tax_too():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 2_200_000, plot=plot(date(2027, 3, 1))), R)
    assert r.total_tax == 141_000 and r.payable_at_filing == 3_500


def test_22_plot_more_than_six_years():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 0, plot=plot(date(2027, 3, 2))), R)
    assert r.plot_tax == 0 and r.advance_tax_on_plot_sale == 137_500


def test_23_zakat_timing_has_no_two_year_benefit_when_income_is_flat():
    # projected years reuse the TY2027 rules (unchanged-law assumption)
    paid_now = tax(kind="salaried", income=2_200_000, zakat=100_000) + tax(kind="salaried", income=2_200_000)
    paid_later = tax(kind="salaried", income=2_200_000) + tax(kind="salaried", income=2_200_000, zakat=100_000)
    assert paid_now == paid_later == 221_000


def test_24_zakat_in_the_valid_year():
    assert tax(kind="salaried", income=2_200_000, zakat=100_000) == 105_000


# boundaries -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["salaried", "business"])
def test_slab_edges_are_continuous(kind):
    rows = R["slabs"][kind]["rows"]
    for (lo, base, rate), nxt in zip(rows, rows[1:] + [None]):
        assert calculate_slab_tax(Fraction(lo), rows) == base                       # exactly on the edge
        assert calculate_slab_tax(Fraction(lo + 1), rows) == base + Fraction(str(rate))  # one rupee above
        if nxt:                                                          # the table's bases agree with its rates
            assert base + Fraction(str(rate)) * (nxt[0] - lo) == nxt[1]


def test_zero_income():
    assert tax(kind="salaried", income=0) == 0


def test_credits_never_make_tax_negative():
    r = calculate_yearly_tax(YearInput(2027, "salaried", 700_000, vps=140_000, donation=210_000), R)
    assert r.total_tax >= 0 and r.vps_credit + r.donation_credit <= r.tax_before_credits


def test_holding_bands():
    a = date(2023, 3, 1)
    assert holding_band(a, date(2024, 3, 1)) == 1
    assert holding_band(a, date(2024, 3, 2)) == 2
    assert holding_band(a, date(2029, 3, 1)) == 6
    assert holding_band(a, date(2029, 3, 2)) == 7
    assert holding_band(date(2024, 2, 29), date(2025, 2, 28)) == 1  # leap day


# things the planner must refuse --------------------------------------------------------------------
@pytest.mark.parametrize("why,kw", [
    ("no rules for TY2026", dict(tax_year=2026, kind="salaried", income=3_200_000)),
    ("freelancer", dict(tax_year=2027, kind="freelancer", income=1_000_000)),
    ("business above 10m", dict(tax_year=2027, kind="business", income=10_000_001)),
    ("non-ATL seller", dict(tax_year=2027, kind="salaried", income=1_000_000,
                            shares=AssetSale(date(2023, 1, 1), date(2027, 1, 1), 1000, atl=False))),
    ("shares bought before July 2022", dict(tax_year=2027, kind="salaried", income=1_000_000,
                                            shares=AssetSale(date(2021, 1, 1), date(2027, 1, 1), 1000))),
    ("loss", dict(tax_year=2027, kind="salaried", income=1_000_000,
                  shares=AssetSale(date(2023, 1, 1), date(2027, 1, 1), -1000))),
    ("sale in another year", dict(tax_year=2027, kind="salaried", income=1_000_000,
                                  shares=AssetSale(date(2023, 1, 1), date(2027, 7, 1), 1000))),
    ("constructed property", dict(tax_year=2027, kind="salaried", income=1_000_000,
                                  plot=AssetSale(date(2020, 1, 1), date(2027, 1, 1), 1000, 5000, kind="house"))),
    ("plot bought and sold in the same year", dict(tax_year=2027, kind="salaried", income=1_000_000,
                  plot=AssetSale(date(2026, 8, 1), date(2027, 3, 1), 1000, 5000, kind="open_plot"))),
    ("negative VPS", dict(tax_year=2027, kind="salaried", income=1_000_000, vps=-1)),
])
def test_unsupported(why, kw):
    ty = kw.pop("tax_year")
    with pytest.raises(Unsupported):
        calculate_yearly_tax(YearInput(tax_year=ty, **kw))
