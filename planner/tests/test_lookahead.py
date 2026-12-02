"""Look-ahead: never invalid, never peeks at the real random future, and leaves the real env untouched."""
import numpy as np
import pytest

from sahara_planner.baselines import BASELINES, run_policy
from sahara_planner.lookahead import expected_copy, with_lookahead
from sahara_planner.sim import PlannerEnv


def test_expected_copy_hides_the_real_future_and_does_not_touch_the_env():
    env = PlannerEnv()
    env.reset(seed=3)
    for _ in range(4):
        env.step(BASELINES["rule_of_thumb"](env))
    before = (env.outflow.copy(), env.month_income.copy(), env.share_path.copy(), env.cash, len(env.ledger))
    c = expected_copy(env)
    a, b = PlannerEnv(), PlannerEnv()                      # change the REAL future: the copy must not change
    m = env.m
    env2 = env.clone(); env2.outflow = env.outflow.copy(); env2.outflow[m + 1:] += 9e6
    c2 = expected_copy(env2)
    assert np.array_equal(c.outflow[m + 1:], c2.outflow[m + 1:])
    assert np.array_equal(env.outflow, before[0]) and np.array_equal(env.month_income, before[1])
    assert env.cash == before[3] and len(env.ledger) == before[4]


@pytest.mark.parametrize("seed", range(3))
def test_lookahead_valid_and_not_worse_than_rule_in_a_known_world(seed):
    """In a world with no randomness the expected copy IS the future, so look-ahead can only help."""
    from dataclasses import replace
    from sahara_planner.sim import random_profile
    p = replace(random_profile(np.random.default_rng(seed)), raise_sd=0.0, business_noise=0.0, shock_prob=0.0,
                share_vol=0.0, plot_vol=0.0)
    rule = BASELINES["rule_of_thumb"]
    plain = run_policy(PlannerEnv(horizon=24), rule, seed, p)["reward"]
    look = run_policy(PlannerEnv(horizon=24), with_lookahead(rule), seed, p)["reward"]
    assert look >= plain - 1e-3
