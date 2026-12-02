"""
Look-ahead at decision time (#4, 28 Nov 2026).

Each month the policy proposes an action. Alternatives are made by changing one decision at a time (every allowed
VPS amount, donation amount, Zakat now/wait, sell/hold for each asset). Each candidate is played out to the end of
the plan in an EXPECTED copy of the world, with the policy itself choosing every later month, and the candidate with
the best result (today's rupees) is taken. Ties keep the policy's own choice.

The expected copy holds only what a person can know today: surprise bills at their average size every month (never
the real ones), business profit at its expected level,
future raises at their mean, asset prices growing at their expected rate. So the look-ahead cannot peek at the real
random future, which stays hidden in the real env.
"""
from __future__ import annotations

import numpy as np

from .sim import NVEC, PlannerEnv


def expected_copy(env: PlannerEnv) -> PlannerEnv:
    c = env.clone()
    m, p = env.m, env.p
    yi = m // 12
    c.year_income = env.year_income.copy()
    for y in range(yi + 1, len(c.year_income)):           # future raises at their mean, not the drawn ones
        c.year_income[y] = c.year_income[y - 1] * np.exp(p.raise_mean + p.raise_sd ** 2 / 2)
    c.month_income = env.month_income.copy()
    c.outflow = env.outflow.copy()
    c.share_path = env.share_path.copy()
    c.plot_path = env.plot_path.copy()
    mean_shock = p.shock_prob * p.shock_months * p.income / 12
    for k in range(m + 1, env.H):
        c.month_income[k] = c.year_income[k // 12] / 12
        c.outflow[k] = env.expected_outflow(k) + mean_shock   # the average surprise bill, never the real one
        c.share_path[k] = env.share_value * (1 + env._growth(p.share_drift)) ** (k - m)
        c.plot_path[k] = env.plot_value * (1 + env._growth(p.plot_drift)) ** (k - m)
    c.shaping = False
    c._rule_cache = env._rule_cache
    return c


def candidates(env, base):
    parts = np.split(env.action_masks(), np.cumsum(NVEC)[:-1])
    out = [tuple(base)]
    for dim, ok in enumerate(parts):
        for choice in np.flatnonzero(ok):
            if choice != base[dim]:
                a = list(base)
                a[dim] = int(choice)
                out.append(tuple(a))
    return out


def play_out(env, first, policy) -> float:
    """Unshaped reward from now to the end of the plan in the expected world."""
    c = expected_copy(env)
    start = c.totals["reward"]
    _, _, done, _, info = c.step(list(first))
    while not done:
        _, _, done, _, info = c.step(policy(c))
    return info["reward"] - start


def with_lookahead(policy, stats: dict | None = None, rollout_policy=None):
    """rollout_policy: what plays the later months in the imagined future (default: the policy itself; pass the
    shielded policy so candidates are judged under the same cash rule the real plan follows)."""
    roll = rollout_policy or policy

    def f(env):
        base = [int(x) for x in policy(env)]
        cands = candidates(env, base)
        if stats is not None:
            stats["months"] = stats.get("months", 0) + 1
        if len(cands) == 1:
            return base
        scores = [play_out(env, a, roll) for a in cands]
        best = int(np.argmax(scores))
        if scores[best] <= scores[0] + 1.0:                 # keep the policy's choice unless clearly better
            return base
        if stats is not None:
            stats["changed"] = stats.get("changed", 0) + 1
        return list(cands[best])
    return f
