"""The safety check: never invalid, blocks what a known bill needs, stays out of the way otherwise."""
from dataclasses import replace

import numpy as np
import pytest

from sahara_planner.baselines import BASELINES, run_policy
from sahara_planner.shield import lowest_forecast_cash, shielded
from sahara_planner.sim import PlannerEnv, Profile

QUIET = dict(market_rate=0.0, raise_mean=0.0, raise_sd=0.0, business_noise=0.0, shock_prob=0.0)


@pytest.mark.parametrize("seed", range(30))
def test_shield_never_makes_an_invalid_action(seed):
    rng = np.random.default_rng(seed)
    parts = lambda env: np.split(env.action_masks(), np.cumsum([4, 3, 2, 2, 2])[:-1])
    wild = lambda env: [int(rng.choice(np.flatnonzero(p))) for p in parts(env)]
    run_policy(PlannerEnv(), shielded(wild), seed)            # env.step raises on a masked action


def test_shield_blocks_vps_the_school_fee_needs():
    """Salary 3m (slab tax 276,000), cash 1m, living 150k, a 1.5m fee in October. Greedy puts the full VPS room
    (600k) in July and runs short when the fee lands; the shield must cut it. Without the fee it must not interfere."""
    base = Profile("salaried", 3_000_000, cash=1_000_000, monthly_expense=150_000, **QUIET)
    fee = replace(base, expenses=[(3, 1_500_000)])
    env = PlannerEnv()
    env.reset(seed=0, options={"profile": fee})
    g = BASELINES["greedy"](env)
    assert g[0] == 3 and lowest_forecast_cash(env, g) < 0
    assert shielded(BASELINES["greedy"])(env)[0] < 3
    assert lowest_forecast_cash(env, shielded(BASELINES["greedy"])(env)) >= 0 or shielded(BASELINES["greedy"])(env)[0] == 0
    env.reset(seed=0, options={"profile": base})               # same person without the fee: untouched
    assert shielded(BASELINES["greedy"])(env) == BASELINES["greedy"](env)


def test_shield_cuts_shortfalls_for_greedy():
    st = {}
    plain = [run_policy(PlannerEnv(), BASELINES["greedy"], s)["shortfall_months"] for s in range(40)]
    safe = [run_policy(PlannerEnv(), shielded(BASELINES["greedy"], stats=st), s)["shortfall_months"] for s in range(40)]
    assert np.mean(safe) < 0.5 * np.mean(plain) and st["changed"] > 0


def test_shield_never_touches_sales():
    for seed in range(15):
        env = PlannerEnv()
        env.reset(seed=seed)
        done = False
        while not done:
            a = BASELINES["greedy"](env)
            b = shielded(BASELINES["greedy"])(env)
            assert a[3:] == b[3:]
            _, _, done, _, _ = env.step(b)
