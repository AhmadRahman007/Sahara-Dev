"""
Baseline policies the PPO agent must beat. Each takes the env and returns a valid action (5 ints).

The rule of thumb below was written and frozen on 25 Nov 2026, before any baseline or agent was tested.
Do not change it after seeing results; if it must change, add a new rule with a new name.

  do_nothing     no voluntary action; only what is forced (Zakat on its due month, donation at its deadline,
                 a sale on its sell-by month)
  greedy         every deduction as early and as large as the masks allow: full VPS room, whole donation,
                 Zakat as soon as the window opens; assets are held unless a sale is forced
  rule_of_thumb  keep a buffer of 3 months' living costs plus known bills due in the next 6 months;
                 VPS: the largest level that fits in cash above the buffer;
                 donation: pay it all once it fits above the buffer, otherwise at the deadline;
                 Zakat: on the due month;
                 shares / plot: sell once the holding rate is the lowest it can reach before the plan ends
                 (or the sell-by month), or earlier if cash is expected to go negative within 3 months
"""
from __future__ import annotations

from datetime import date

import numpy as np

from .calculator import holding_band
from .sim import DONATION_LEVELS, NVEC, VPS_LEVELS, month_date, ty_of_month


def _parts(env):
    return np.split(env.action_masks(), np.cumsum(NVEC)[:-1])


def _pick(ok, order):
    for i in order:
        if ok[i]:
            return int(i)
    raise RuntimeError("no valid choice")           # masks always leave one


def do_nothing(env):
    return [_pick(ok, range(len(ok))) for ok in _parts(env)]


def greedy(env):
    v, d, z, s, p = _parts(env)
    return [_pick(v, (3, 2, 1, 0)), _pick(d, (2, 1, 0)), _pick(z, (1, 0)), _pick(s, (0, 1)), _pick(p, (0, 1))]


def _lowest_rate_reached(env, which) -> bool:
    """True if no lower holding rate is reachable between now and the last month the asset can be held."""
    a = env.p.shares if which == "shares" else env.p.plot
    block = env._rules(ty_of_month(env.m))["shares" if which == "shares" else "property"]
    if a.acquired >= date.fromisoformat(block["flat"]["acquired_from"]):
        return True
    rates = (block.get("declining") or block.get("declining_open_plot"))["rates_by_completed_band"]
    last = env.H - 1 if a.sell_by is None else min(a.sell_by, env.H - 1)
    return rates[holding_band(a.acquired, month_date(env.m)) - 1] <= rates[holding_band(a.acquired, month_date(last)) - 1]


def rule_of_thumb(env):
    v, d, z, s, p = _parts(env)
    m, P = env.m, env.p
    known6 = float(env.known[m + 1: m + 7].sum())
    spare = env.cash - 3 * P.monthly_expense - known6

    room = env._vps_room()
    vps = next(i for i in (3, 2, 1, 0) if v[i] and (i == 0 or VPS_LEVELS[i] * room <= spare))
    don = 2 if d[2] and (not d[0] or DONATION_LEVELS[2] * env.donation_left <= spare) else _pick(d, (0, 2, 1))
    zak = _pick(z, (0, 1))

    # cash in 3 months without any sale: net income minus planned outflows (withholding approximated)
    # expected only: a person cannot see next month's surprise bill or exact business profit
    net_in = sum(env.expected_income(k) - env._withholding(min(k, env.H - 1) // 12) for k in range(m + 1, m + 4))
    short_soon = env.cash + net_in - sum(env.expected_outflow(k) for k in range(m + 1, m + 4)) < 0
    out = []
    for which, ok in (("shares", s), ("plot", p)):
        want = ok[1] and (_lowest_rate_reached(env, which) or short_soon)
        out.append(_pick(ok, (1, 0) if want else (0, 1)))
    return [vps, don, zak, *out]


BASELINES = {"do_nothing": do_nothing, "greedy": greedy, "rule_of_thumb": rule_of_thumb}


def run_policy(env, policy, seed=0, profile=None):
    """One episode. Returns the summary used everywhere for comparisons (rupees)."""
    env.reset(seed=seed, options={"profile": profile} if profile is not None else None)
    done = False
    while not done:
        _, _, done, _, info = env.step(policy(env))
    return dict(reward=info["reward"],                       # unshaped, rupees
                tax=info["tax"] + info["sale_tax_end"], penalty=info["penalty"],
                shortfall_months=info["shortfall_months"], end_cash=info["cash"], wealth=info["wealth"])
