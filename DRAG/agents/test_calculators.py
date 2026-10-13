"""Run: python test_calculators.py   (or: pytest test_calculators.py)"""
from dataclasses import replace

from calculators import (
    NONSALARIED_FA2025, SALARIED_FA2026, Slab, compute_slab_tax, individual_tax,
    non_salaried_tax, salaried_tax,
)


def tax(income):
    return compute_slab_tax(income, SALARIED_FA2026)["annual_tax"]


def ns_tax(income):
    return compute_slab_tax(income, NONSALARIED_FA2025)["annual_tax"]


def test_registered_tables_are_internally_consistent():
    assert SALARIED_FA2026.validate() == []
    assert NONSALARIED_FA2025.validate() == []


def test_validation_catches_ocr_error():
    bad = list(SALARIED_FA2026.slabs)
    bad[3] = Slab(2_200_000, 116_001, 20)      # one digit off
    assert replace(SALARIED_FA2026, slabs=tuple(bad)).validate() != []


def test_salaried_zero_band_and_boundary():
    assert tax(0) == 0
    assert tax(600_000) == 0                    # "does not exceed" 600,000
    assert tax(600_001) == 0                    # 1% of Rs. 1 rounds to 0
    assert tax(700_000) == 1_000


def test_salaried_band_edges_are_continuous():
    assert tax(1_200_000) == 6_000
    assert tax(2_200_000) == 116_000
    assert tax(3_200_000) == 316_000
    assert tax(4_100_000) == 541_000
    assert tax(5_600_000) == 976_000
    assert tax(7_000_000) == 1_424_000


def test_salaried_inside_bands():
    assert tax(1_000_000) == 4_000
    assert tax(3_000_000) == 276_000            # 116,000 + 20% of 800,000
    assert tax(8_000_000) == 1_774_000          # 1,424,000 + 35% of 1,000,000


def test_non_salaried_bands():
    assert ns_tax(600_000) == 0
    assert ns_tax(1_000_000) == 60_000          # 15% of 400,000
    assert ns_tax(1_200_000) == 90_000
    assert ns_tax(3_000_000) == 590_000         # 170,000 + 30% of 1,400,000
    assert ns_tax(5_600_000) == 1_610_000
    assert ns_tax(6_000_000) == 1_790_000       # 1,610,000 + 45% of 400,000


def test_result_shape_and_monthly():
    r = salaried_tax(2_400_000, 2027)
    assert r["ok"] and r["annual_tax"] == 156_000   # 116,000 + 20% of 200,000
    assert r["monthly_tax"] == 13_000
    assert r["marginal_rate_pct"] == 20
    assert r["assumptions"] and r["caveats"]
    assert any("20%" in s for s in r["steps"])


def test_year_without_table():
    r = salaried_tax(1_000_000, 2025)           # salaried tables start at TY2026
    assert r["ok"] is False and "2025" in r["warning"]
    assert salaried_tax(1_000_000, 2026)["ok"] is True
    assert non_salaried_tax(1_000_000, 2026)["ok"] is True
    assert non_salaried_tax(1_000_000, 2025)["ok"] is False


def test_individual_picks_table_by_salary_share():
    mostly_salary = individual_tax(1_000_000, 900_000, 2027)    # 90%
    assert mostly_salary["category"] == "salaried" and mostly_salary["annual_tax"] == 4_000
    mixed = individual_tax(1_000_000, 500_000, 2027)            # 50%
    assert mixed["category"] == "non_salaried_aop" and mixed["annual_tax"] == 60_000
    assert "below 75%" in mixed["steps"][0]


def test_individual_exactly_75_percent_is_salaried_when_inclusive():
    r = individual_tax(1_000_000, 750_000, 2027)
    assert r["category"] == "salaried"


def test_individual_unsupported_year_warns():
    r = individual_tax(1_000_000, 1_000_000, 2025)
    assert r["ok"] is False and "warning" in r


def test_negative_income_rejected():
    for fn in (lambda: tax(-1), lambda: individual_tax(-1, 0, 2027)):
        try:
            fn()
        except ValueError:
            continue
        raise AssertionError("expected ValueError")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok  ", f.__name__)
    print(f"\n{len(fns)} tests passed")
