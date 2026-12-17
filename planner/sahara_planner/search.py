"""
Plan-level search on top of the trained planner (#5, 3 Dec 2026).

The PPO planner (with its look-ahead and cash check) proposes a whole 60-month plan. This search then improves the
plan as a whole: it tries small changes that span months (hold a sale a few months longer, move a pension payment
within its tax year, pay Zakat or the donation in a different month), replays each changed plan through the same
simulator and calculator, and keeps a change only if the plan's objective gets better. It repeats until no change
helps or the time budget runs out.

Why it is needed: the look-ahead changes one month at a time while the policy plays every later month, so it cannot
see a plan-level improvement such as "do not sell in December; sell in February, after the next holding band".
Search over whole plans can.

Everything stays legal: every replayed month goes through the simulator's action masks (a change that is no longer
allowed is pulled back to the nearest allowed choice), forced actions still happen, and every rupee is priced by the
calculator. The objective is the simulator's unshaped reward, the same number every policy is compared on:
tax, the time cost of paying early, and the penalty for running short of cash, in today's rupees.

The search plans on the profile as given (expected incomes and prices, which is what the app plans with). It never
sees a random future the user could not know.
"""
from __future__ import annotations

import time

import numpy as np

from .sim import NVEC, VPS_LEVELS, DONATION_LEVELS, PlannerEnv

Plan = list  # list of [vps, donation, zakat, sell_shares, sell_plot] per month, from the profile's start month


def record(policy):
    """Wrap a policy so the actions it takes are kept: returns (wrapped policy, list that fills as it runs)."""
    taken: Plan = []

    def f(env):
        a = [int(x) for x in policy(env)]
        taken.append(a)
        return a
    return f, taken


def _coerce(env: PlannerEnv, a) -> list[int]:
    """The nearest allowed action this month. Amount levels drop to the highest allowed one at or below the choice;
    forced actions (Zakat on its due month, the donation on its deadline, a sale on its sell-by month) are taken."""
    parts = np.split(env.action_masks(), np.cumsum(NVEC)[:-1])
    out = []
    for dim, (choice, ok) in enumerate(zip(a, parts)):
        choice = int(choice)
        if ok[choice]:
            out.append(choice)
            continue
        allowed = np.flatnonzero(ok)
        below = [c for c in allowed if c <= choice]
        out.append(int(max(below)) if below and dim < 2 else int(allowed[0]))
    return out


def replay(profile, plan: Plan, seed: int = 0, env_kw: dict | None = None):
    """Play a plan; returns (objective, the plan as actually allowed, the finished env)."""
    env = PlannerEnv(**(env_kw or {}))
    env.reset(seed=seed, options={"profile": profile})
    done, i, used = False, 0, []
    info = {}
    while not done:
        a = _coerce(env, plan[i] if i < len(plan) else [0, 0, 0, 0, 0])
        used.append(a)
        _, _, done, _, info = env.step(a)
        i += 1
    return info["reward"], used, env


def _ty(i: int, start: int) -> int:
    return (start + i) // 12


def _moves(plan: Plan, start: int):
    """Changed copies of the plan, each one small change. Indices are months from the profile's start."""
    n = len(plan)

    def with_(changes):
        p = [list(a) for a in plan]
        for i, dim, v in changes:
            if 0 <= i < n:
                p[i][dim] = v
        return p

    # 1. sales: move the sale month, hold to the end, or sell in a month it is not sold yet
    for dim in (3, 4):
        sold = [i for i in range(n) if plan[i][dim] == 1]
        if sold:
            s = sold[0]
            for d in (1, 2, 3, 4, 6, 9, 12, -1, -2, -3, -6, -12):
                yield with_([(s, dim, 0), (s + d, dim, 1)])
            yield with_([(s, dim, 0)])
        else:
            for t in range(0, n, 3):
                yield with_([(t, dim, 1)])

    # 2. Zakat: pay a few months earlier or later (the masks keep it inside the allowed window)
    for i in [i for i in range(n) if plan[i][2] == 1]:
        for d in (-1, -2, -3, 1, 2):
            yield with_([(i, 2, 0), (i + d, 2, 1)])

    # 3. donation: move an instalment, or change how much of what is left it pays
    for i in [i for i in range(n) if plan[i][1] > 0]:
        for d in (-1, -2, -3, -6, 1, 2, 3):
            yield with_([(i, 1, 0), (i + d, 1, plan[i][1])])
        for lvl in range(1, len(DONATION_LEVELS)):
            if lvl != plan[i][1]:
                yield with_([(i, 1, lvl)])

    # 4. pension (VPS): change a payment's size, drop it, or move it within its tax year; add one where there is none
    paid = [i for i in range(n) if plan[i][0] > 0]
    for i in paid:
        for lvl in range(len(VPS_LEVELS)):
            if lvl != plan[i][0]:
                yield with_([(i, 0, lvl)])
        for j in range(n):
            if j != i and _ty(j, start) == _ty(i, start) and abs(j - i) <= 6:
                yield with_([(i, 0, 0), (j, 0, plan[i][0])])
    years = sorted({_ty(i, start) for i in range(n)})
    for y in years:
        months = [i for i in range(n) if _ty(i, start) == y]
        if not any(plan[i][0] > 0 for i in months):
            for i in (months[0], months[len(months) // 2], months[-1]):
                for lvl in range(1, len(VPS_LEVELS)):
                    yield with_([(i, 0, lvl)])


def improve_plan_by_search(profile, plan: Plan, seed: int = 0, budget_s: float = 8.0, min_gain: float = 1.0,
            env_kw: dict | None = None, stats: dict | None = None, max_tries: int | None = None):
    """Hill climbing over whole plans: take the first change that improves the objective by at least `min_gain`
    rupees, then look again from the new plan, until no change helps or the budget runs out. `max_tries` caps the
    number of plans tried (the evaluation uses it instead of time, so results do not depend on the machine).
    Returns (objective, plan, finished env). The result is never worse than the plan it started from."""
    t0 = time.time()
    best, plan, env = replay(profile, plan, seed, env_kw)
    start = profile.start_month
    tried = accepted = 0
    improved = True
    out_of_budget = lambda: time.time() - t0 >= budget_s or (max_tries is not None and tried >= max_tries)
    while improved and not out_of_budget():
        improved = False
        for cand in _moves(plan, start):
            if out_of_budget():
                break
            tried += 1
            score, used, e = replay(profile, cand, seed, env_kw)
            if score > best + min_gain:
                best, plan, env, improved = score, used, e, True
                accepted += 1
                break
    if stats is not None:
        stats.update(tried=tried, accepted=accepted, seconds=round(time.time() - t0, 2),
                     finished=not improved)
    return best, plan, env
