"""
Exact optimum on small, fully known cases, for validation only (never used to answer a user).

A case is "quiet": no income noise, no shocks, no price volatility, so the future is known and the best fixed plan
is the true optimum. The search runs month by month over every valid joint action of a cut-down env
(PlannerEnv(horizon=24 or 36, decide_every=3, coarse=True)) and keeps only states that are not dominated.

Dominance (why pruning keeps the optimum): two states in the same month with the same discrete situation
(this year's VPS, Zakat, donation and sales so far, Zakat years paid, donation left, assets still held) differ
only in cash, VPS balance, filing settlements still to come and reward so far. More of any of these is never
worse for the rest of the plan: more cash earns more, lowers penalties and only widens the masks; a larger VPS
balance only earns more; a larger settlement is more cash later. So a state that is no better in all four and
worse in one can be dropped without losing the best plan.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np

from .sim import NVEC, PlannerEnv


@dataclass
class Node:
    env: PlannerEnv
    reward: float              # rupees so far
    actions: tuple


def _key(e: PlannerEnv):
    y = e.y
    sold = tuple(None if y[w] is None else y[w].sold for w in ("shares", "plot"))
    return (e.m, round(y["vps"], 2), round(y["zakat"], 2), round(y["donation"], 2), sold,
            frozenset(e.zakat_paid), round(e.donation_left, 2), e.share_held, e.plot_held,
            tuple(mo for mo, _ in e.pending))


def _vec(n: Node):
    e = n.env
    return np.array([e.cash, e.vps_locked, *[v for _, v in e.pending], n.reward])


def _pareto(nodes: list[Node], tol=1e-6) -> list[Node]:
    vecs = [_vec(n) for n in nodes]
    order = sorted(range(len(nodes)), key=lambda i: -vecs[i][-1])
    kept: list[int] = []
    for i in order:
        if not any(np.all(vecs[j] >= vecs[i] - tol) for j in kept):
            kept.append(i)
    return [nodes[i] for i in kept]


def solve(env: PlannerEnv, profile, seed=0, max_states=200_000):
    """Returns (best reward in rupees, action list, final env). env must be a cut-down quiet env."""
    env.reset(seed=seed, options={"profile": profile})
    frontier = [Node(env, 0.0, ())]
    while True:
        groups: dict = {}
        finished = []
        for n in frontier:
            parts = np.split(n.env.action_masks(), np.cumsum(NVEC)[:-1])
            for a in itertools.product(*[np.flatnonzero(p) for p in parts]):
                c = n.env.clone()
                _, r, done, _, _ = c.step(list(a))
                child = Node(c, n.reward + r * c.scale, n.actions + (tuple(int(x) for x in a),))
                (finished if done else groups.setdefault(_key(c), [])).append(child)
        if finished:
            best = max(finished, key=lambda n: n.reward)
            return best.reward, list(best.actions), best.env
        frontier = [n for g in groups.values() for n in _pareto(g)]
        if len(frontier) > max_states:
            raise RuntimeError(f"search too large ({len(frontier)} states at month {frontier[0].env.m}); cut the case down")


QUIET = dict(raise_sd=0.0, business_noise=0.0, shock_prob=0.0, share_vol=0.0, plot_vol=0.0)
SMALL_ENV = dict(horizon=36, decide_every=3, coarse=True)


def quiet_profile(rng, horizon=36):
    """A random profile with nothing random left in its future: the setting where the exact optimum is known."""
    from dataclasses import replace

    from .sim import random_profile
    return replace(random_profile(rng, horizon), **QUIET)
