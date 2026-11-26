"""
Safety check ("shield") around any policy. Settings (look 12 months ahead, keep 2 months of living costs spare)
were chosen on training seeds 0-99 only, comparing 12 settings around greedy, and frozen on 26 Nov 2026 before
any test set was scored with the shield.

Before a month's action is carried out, it forecasts cash for the next 12 months using only what a person can know:
expected income minus withholding, living costs, known bills, Zakat and donation payments that will be forced in
that window, and filing settlements already due. Random shocks are not in the forecast.

If the lowest forecast cash would fall below 2 months of living costs, it cuts the voluntary payments the policy proposed, in this order,
until the forecast is no longer below zero or nothing voluntary is left:
    1. VPS: step down to the next smaller allowed amount, down to nothing
    2. an early donation instalment (not one forced by the deadline)
    3. an early Zakat payment (not one due this month)
Sales are never changed. It only ever picks options the masks allow, so it cannot create an invalid action.
"""
from __future__ import annotations

import numpy as np

from .sim import DONATION_LEVELS, NVEC, VPS_LEVELS

WINDOW = 12
BUFFER_MONTHS = 2.0


def _parts(env):
    return np.split(env.action_masks(), np.cumsum(NVEC)[:-1])


def lowest_forecast_cash(env, action, window=WINDOW, buffer_months=BUFFER_MONTHS) -> float:
    """Lowest cash over this month (after the action) and the next `window` months, from expected values only,
    minus the buffer. Below 0 means the action would eat into the safety margin."""
    m, p = env.m, env.p
    spend = VPS_LEVELS[action[0]] * env._vps_room() + DONATION_LEVELS[action[1]] * env.donation_left
    zakat_paid_now = None
    if action[2] == 1:
        zakat_paid_now = min(env._zakat_open())
        spend += p.zakat_amount
    cash = env.cash - spend
    donation_left = env.donation_left * (1 - DONATION_LEVELS[action[1]])
    low = cash
    for k in range(m + 1, min(m + 1 + window, env.H)):
        cash += env.expected_income(k) - env._withholding(k // 12) - env.expected_outflow(k)
        cash += sum(v for mo, v in env.pending if mo == k)
        if any(d == k and d not in env.zakat_paid and d != zakat_paid_now for d in env.zakat_dues):
            cash -= p.zakat_amount
        if donation_left > 0 and k == p.donation_deadline:
            cash -= donation_left
            donation_left = 0.0
        low = min(low, cash)
    return low - buffer_months * p.monthly_expense


def shielded(policy, window=WINDOW, buffer_months=BUFFER_MONTHS, stats: dict | None = None):
    """Wrap a policy. stats (optional) counts months checked and months where the shield changed the action."""

    def f(env):
        a = list(policy(env))
        if stats is not None:
            stats["months"] = stats.get("months", 0) + 1
        v, d, z, _, _ = _parts(env)
        changed = False
        while lowest_forecast_cash(env, a, window, buffer_months) < 0:
            if a[0] > 0:
                a[0] = max(i for i in range(a[0]) if v[i])
            elif a[1] > 0 and d[0]:
                a[1] = 0
            elif a[2] == 1 and z[0]:
                a[2] = 0
            else:
                break
            changed = True
        if changed and stats is not None:
            stats["changed"] = stats.get("changed", 0) + 1
        return a

    return f
