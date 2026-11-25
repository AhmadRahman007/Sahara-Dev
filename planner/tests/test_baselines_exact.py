"""
Baselines and the exact solver. Hand cases are worked out from the rules, not from the code.
"""
import itertools
from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from sahara_planner.baselines import BASELINES, run_policy
from sahara_planner.exact import solve
from sahara_planner.sim import NVEC, Asset, PlannerEnv, Profile, random_profile

QUIET = dict(market_rate=0.0, raise_mean=0.0, raise_sd=0.0, business_noise=0.0, shock_prob=0.0,
             share_vol=0.0, plot_vol=0.0, share_drift=0.0, plot_drift=0.0)
SMALL = dict(decide_every=3, coarse=True)


def small_env(h):
    return PlannerEnv(horizon=h, **SMALL)


def test_hand_three_year_case():
    """Salary 3.2m flat for 3 years, plenty of cash. Shares bought 1 Jan 2024 (cost 1m, worth 2m), donation 200k.
    Best plan, by hand:
      - full VPS every year: 640,000; credit 316,000 / 3,200,000 x 640,000 = 63,200; tax 252,800 a year
      - donation credit 316,000 / 3,200,000 x 200,000 = 19,750, whichever year it is paid in
      - shares: held more than 5 years from 1 Jan 2029 -> 2.5%, the lowest reachable by 30 Jun 2029: 25,000
    Total = 3 x 252,800 - 19,750 + 25,000 = 763,650.  Doing nothing: 3 x 316,000 - 19,750 + 25,000 = 953,250
    (donation forced at its deadline; held shares are taxed as if sold on the last day)."""
    p = Profile("salaried", 3_200_000, cash=5_000_000, monthly_expense=100_000,
                donation_total=200_000, donation_deadline=30,
                shares=Asset(date(2024, 1, 1), 1_000_000, 2_000_000), **QUIET)
    best, acts, e = solve(small_env(36), p)
    assert best == pytest.approx(-763_650, abs=1)
    assert e.totals["penalty"] == 0
    assert run_policy(small_env(36), BASELINES["do_nothing"], 0, p)["reward"] == pytest.approx(-953_250, abs=1)
    sale_month = [i for i, a in enumerate(acts) if a[3] == 1]
    assert sale_month == [] or sale_month[0] >= 30            # never sold before Jan 2029 (rate still 5%)


def test_hand_infeasible_case():
    """Salary 1.2m: tax 6,000, net (1,200,000 - 6,000) / 12 = 99,500 a month, all spent; no cash; a 500,000 bill
    lands in month 2. Nothing can avoid the shortfall: on each of the 35 month-ends from August to the end of the
    plan it costs 5% x 500,000 = 25,000 plus the fixed 10% x 100,000 = 10,000, so 35 x 35,000 = 1,225,000,
    plus tax 3 x 6,000. Best = -1,243,000, which is exactly doing nothing."""
    p = Profile("salaried", 1_200_000, cash=0, monthly_expense=99_500, expenses=[(2, 500_000)], **QUIET)
    best, acts, e = solve(small_env(36), p)
    assert best == pytest.approx(-1_243_000, abs=1)
    assert e.totals["shortfall_months"] == 35
    assert all(a == (0, 0, 0, 0, 0) for a in acts)


def _brute(env, profile):
    """Every action sequence, no pruning (tiny cases only)."""
    env.reset(seed=0, options={"profile": profile})
    best = [-np.inf]

    def go(e, total):
        parts = np.split(e.action_masks(), np.cumsum(NVEC)[:-1])
        for a in itertools.product(*[np.flatnonzero(x) for x in parts]):
            c = e.clone()
            _, r, done, _, _ = c.step(list(a))
            t = total + r * c.scale
            if done:
                best[0] = max(best[0], t)
            else:
                go(c, t)
    go(env, 0.0)
    return best[0]


@pytest.mark.parametrize("seed", [0, 3, 4, 6])
def test_pruning_keeps_the_optimum(seed):
    p = replace(random_profile(np.random.default_rng(seed), 12), start_month=0,
                **dict(raise_sd=0.0, business_noise=0.0, shock_prob=0.0, share_vol=0.0, plot_vol=0.0))
    env = PlannerEnv(horizon=12, decide_every=6, coarse=True)
    best, _, _ = solve(env, p)
    assert best == pytest.approx(_brute(PlannerEnv(horizon=12, decide_every=6, coarse=True), p), abs=1e-3)


@pytest.mark.parametrize("seed", range(8))
def test_exact_is_never_beaten_by_a_baseline(seed):
    p = replace(random_profile(np.random.default_rng(seed), 24),
                **dict(raise_sd=0.0, business_noise=0.0, shock_prob=0.0, share_vol=0.0, plot_vol=0.0))
    best, _, _ = solve(small_env(24), p, seed=seed)
    for name, f in BASELINES.items():
        assert run_policy(small_env(24), f, seed, p)["reward"] <= best + 1e-3, name


@pytest.mark.parametrize("seed", range(20))
def test_baselines_always_choose_valid_actions(seed):
    env = PlannerEnv()
    for f in BASELINES.values():
        run_policy(env, f, seed)                               # env.step raises on a masked action


def test_rule_of_thumb_keeps_a_buffer_before_a_known_bill():
    """Audit: two identical people, one with a 1.5m school fee in month 4. The rule must not lock VPS money
    in July that the fee then needs."""
    base = Profile("salaried", 3_000_000, cash=1_000_000, monthly_expense=150_000, **QUIET)
    fee = replace(base, expenses=[(4, 1_500_000)])
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": base})
    a_base = BASELINES["rule_of_thumb"](env)
    env.reset(seed=0, options={"profile": fee})
    a_fee = BASELINES["rule_of_thumb"](env)
    assert a_base[0] > 0 and a_fee[0] == 0


def test_run_policy_summary_fields():
    r = run_policy(PlannerEnv(), BASELINES["rule_of_thumb"], 0)
    assert set(r) == {"reward", "tax", "penalty", "shortfall_months", "end_cash", "wealth"}
    assert r["tax"] > 0 and r["penalty"] >= 0
