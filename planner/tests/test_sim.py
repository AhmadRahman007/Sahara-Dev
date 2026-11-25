"""
Checks on the simulation environment. Expected figures in the hand cases are worked out from the rules
(docs/rules_sheet.md), not taken from the code. Tax figures are recomputed independently with the calculator.
"""
from datetime import date

import numpy as np
import pytest

from sahara_planner.calculator import compute_year, load_rules
from sahara_planner.sim import (HORIZON, NVEC, Asset, PlannerEnv, Profile, month_date, ty_of_month,
                                zakat_due_months)

QUIET = dict(market_rate=0.0, raise_mean=0.0, raise_sd=0.0, business_noise=0.0, shock_prob=0.0,
             share_drift=0.0, share_vol=0.0, plot_drift=0.0, plot_vol=0.0)


def parts(mask):
    return np.split(mask, np.cumsum(NVEC)[:-1])


def run(env, policy, seed=0, profile=None):
    obs, info = env.reset(seed=seed, options={"profile": profile} if profile else None)
    total, done = 0.0, False
    while not done:
        obs, r, done, _, info = env.step(policy(env))
        total += r
    return total * env.scale, info


def first_valid(env):
    return [int(np.flatnonzero(p)[0]) for p in parts(env.action_masks())]


def last_valid(env):
    return [int(np.flatnonzero(p)[-1]) for p in parts(env.action_masks())]


def random_policy(seed):
    rng = np.random.default_rng(seed)
    return lambda env: [int(rng.choice(np.flatnonzero(p))) for p in parts(env.action_masks())]


# ---------------------------------------------------------------- calendar
def test_month_dates():
    assert month_date(0) == date(2026, 7, 31)
    assert month_date(7) == date(2027, 2, 28)
    assert month_date(59) == date(2031, 6, 30)
    assert ty_of_month(0) == 2027 and ty_of_month(11) == 2027 and ty_of_month(12) == 2028 and ty_of_month(59) == 2031


def test_zakat_due_drifts_earlier_and_stops_at_horizon():
    p = Profile("salaried", 3e6, 0, 0, zakat_amount=50_000, zakat_due=5)
    assert zakat_due_months(p) == [5, 17, 29, 40, 52]   # 11 days x 3 years = 33 days: one month earlier from year 4


# ---------------------------------------------------------------- hand cases
def test_hand_case_max_vps_in_july():
    """Salary 3.2m, flat: slab tax 316,000. Max VPS in July = 20% x 3.2m = 640,000.
    Credit = 316,000 / 3,200,000 x 640,000 = 63,200, so year tax = 252,800."""
    p = Profile("salaried", 3_200_000, cash=1_000_000, monthly_expense=100_000, **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    env.step([3, 0, 0, 0, 0])                                   # 100% of the VPS room
    assert env.ledger[0]["vps"] == pytest.approx(640_000)
    for _ in range(11):
        env.step([0, 0, 0, 0, 0])
    y = env.years[0]
    assert y["result"].vps_credit == pytest.approx(63_200)
    assert y["result"].total_tax == pytest.approx(252_800)
    assert y["withheld"] == pytest.approx(316_000)
    assert y["settlement"] == pytest.approx(63_200)              # refund at filing
    assert not y["projected"]


def test_hand_case_cash_ledger_and_refund_timing():
    """Same person, no VPS in year 1. Monthly net = 3.2m/12 - 316,000/12 - 100,000 = 140,333.33.
    After 12 months: 1,000,000 + 12 x 140,333.33 = 2,684,000 (VPS 640,000 out in month 0 -> 2,044,000).
    The 63,200 refund lands in September of the next year (m = 14)."""
    p = Profile("salaried", 3_200_000, cash=1_000_000, monthly_expense=100_000, **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    env.step([3, 0, 0, 0, 0])
    for _ in range(11):
        env.step([0, 0, 0, 0, 0])
    assert env.ledger[11]["cash_after"] == pytest.approx(2_044_000 + 140_333.33, abs=1)  # month 12 flows already in
    env.step([0, 0, 0, 0, 0]); env.step([0, 0, 0, 0, 0])        # months 12, 13 -> cash now includes m=14 flows
    assert env.cash == pytest.approx(2_044_000 + 3 * 140_333.33 + 63_200, abs=1)


def test_hand_case_plot_sale_advance_tax():
    """Open plot bought 1 Mar 2021, cost 5m, worth 8m. Sold 31 Mar 2027: held more than 6 years -> 0%.
    Advance tax 2.75% x 8m = 220,000 leaves cash at the sale and comes back in full at filing
    (salary 2m: slab tax 94,000 is withheld monthly and is exactly the year's tax)."""
    p = Profile("salaried", 2_000_000, cash=0, monthly_expense=0,
                plot=Asset(date(2021, 3, 1), 5_000_000, 8_000_000), **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    before = None
    for m in range(12):
        sell = 1 if m == 8 else 0                                # m = 8 is March 2027
        if sell:
            before = env.cash
        env.step([0, 0, 0, 0, sell])
        if sell:
            assert env.ledger[-1]["sold"] == ["plot"]
    r = env.years[0]["result"]
    assert r.plot_tax == 0 and r.advance_tax_on_plot_sale == pytest.approx(220_000)
    assert env.years[0]["settlement"] == pytest.approx(220_000)
    # next month's net salary: (2,000,000 - slab tax 94,000) / 12 = 158,833.33
    assert env.ledger[8]["cash_after"] == pytest.approx(before + 8_000_000 - 220_000 + 158_833.33, abs=1)


def test_plot_one_month_earlier_costs_tax():
    """The same plot sold 28 Feb 2027 is held more than 5 and up to 6 years: 2.5% x 3m gain = 75,000."""
    p = Profile("salaried", 2_000_000, cash=0, monthly_expense=0,
                plot=Asset(date(2021, 3, 1), 5_000_000, 8_000_000), **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    for m in range(12):
        env.step([0, 0, 0, 0, 1 if m == 7 else 0])
    assert env.years[0]["result"].plot_tax == pytest.approx(75_000)


# ---------------------------------------------------------------- obligations
def test_zakat_forced_on_due_month_and_never_before_window():
    p = Profile("salaried", 3e6, cash=5e6, monthly_expense=0, zakat_amount=60_000, zakat_due=5, zakat_early=2, **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    for m in range(HORIZON):
        z = parts(env.action_masks())[2]
        opens = any(d - 2 <= m <= d for d in env.zakat_dues)
        assert z[1] == opens                                     # can pay only inside the approved window
        if m in env.zakat_dues:
            assert not z[0]                                      # cannot wait past the due month
        env.step(first_valid(env))
    paid = [r["m"] for r in env.ledger if r["zakat"]]
    assert paid == env.zakat_dues


def test_donation_fully_paid_by_deadline():
    p = Profile("business", 4e6, cash=0, monthly_expense=0, donation_total=300_000, donation_deadline=20, **QUIET)
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    for m in range(HORIZON):
        env.step(first_valid(env))                               # always "wait" when allowed
    paid = [(r["m"], r["donation"]) for r in env.ledger if r["donation"]]
    assert paid == [(20, pytest.approx(300_000))]


# ---------------------------------------------------------------- invariants on random profiles
@pytest.mark.parametrize("seed", range(40))
def test_random_episode_invariants(seed):
    env = PlannerEnv()
    total, info = run(env, random_policy(seed), seed=seed)
    # every year's tax recomputes to the same figure from its recorded inputs
    for y in env.years:
        rules = env._rules(y["tax_year"])
        assert compute_year(y["input"], rules).total_tax == y["result"].total_tax
        assert y["projected"] == (y["tax_year"] != 2027)
    assert info["tax"] == pytest.approx(sum(y["result"].total_tax for y in env.years))
    assert len(env.years) == 5
    # obligations met
    assert env.donation_left == pytest.approx(0)
    assert env.zakat_paid == set(env.zakat_dues)
    # VPS stays within the cap worked out before Zakat paid in the year. It can pass the final cap (no credit on the
    # excess, money still in the pension) only when Zakat is paid early into the year after the VPS, or, for a
    # business, when profit comes in below the estimate.
    for y in env.years:
        cap_before_zakat = 0.2 * (y["result"].taxable_income + y["input"].zakat)
        assert y["input"].vps <= (cap_before_zakat + 1 if env.p.kind == "salaried" else 1.3 * cap_before_zakat + 1)


@pytest.mark.parametrize("seed", range(15))
def test_paired_paths_and_reward_accounting(seed):
    """Two policies on the same seed see the same world, and the reward is exactly
    end wealth - penalty minus a term that does not depend on the policy."""
    out = []
    for policy in (first_valid, last_valid, random_policy(100 + seed)):
        env = PlannerEnv()
        total, info = run(env, policy, seed=seed)
        out.append((env.month_income.copy(), env.share_path.copy(), env.outflow.copy(),
                    info["wealth"] - total - info["penalty"]))
    for o in out[1:]:
        assert np.array_equal(o[0], out[0][0]) and np.array_equal(o[1], out[0][1]) and np.array_equal(o[2], out[0][2])
        assert o[3] == pytest.approx(out[0][3], abs=0.05)   # tax is rounded to paisa


def test_masked_action_is_rejected():
    p = Profile("salaried", 3e6, cash=0, monthly_expense=250_000, **QUIET)   # no spare cash for VPS
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": p})
    assert not parts(env.action_masks())[0][3]
    with pytest.raises(ValueError):
        env.step([3, 0, 0, 0, 0])


def test_non_atl_assets_dropped_with_reason():
    p = Profile("salaried", 3e6, cash=0, monthly_expense=0, atl=False,
                shares=Asset(date(2023, 1, 1), 1e6, 2e6), **QUIET)
    env = PlannerEnv()
    _, info = env.reset(seed=0, options={"profile": p})
    assert env.p.shares is None and "Active Taxpayers" in info["unsupported"][0]


def test_deterministic_given_seed():
    a, b = PlannerEnv(), PlannerEnv()
    ra, _ = run(a, random_policy(7), seed=3)
    rb, _ = run(b, random_policy(7), seed=3)
    assert ra == rb and a.ledger == b.ledger


def test_price_path_starts_at_profile_value_for_mid_year_start():
    p = Profile("salaried", 3e6, cash=0, monthly_expense=0, start_month=5,
                shares=Asset(date(2023, 1, 1), 1e6, 2e6))
    env = PlannerEnv()
    env.reset(seed=4, options={"profile": p})
    assert env.share_path[5] == pytest.approx(2e6) and env.share_value == pytest.approx(2e6)


def test_cash_and_assets_earn_the_same_expected_return():
    """With drift = market rate, mean share value after 24 months ~ value x (1 + r)^24 (within noise)."""
    p = Profile("salaried", 3e6, cash=0, monthly_expense=0, shares=Asset(date(2023, 1, 1), 1e6, 1e6))
    env = PlannerEnv(horizon=36)
    vals = []
    for seed in range(3000):
        env.reset(seed=seed, options={"profile": p})
        vals.append(env.share_path[24])
    assert np.mean(vals) == pytest.approx(1e6 * (1 + p.market_rate) ** 24, rel=0.03)
