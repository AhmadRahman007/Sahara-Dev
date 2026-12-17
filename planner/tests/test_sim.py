"""
Checks on the simulation environment. Expected figures in the hand cases are worked out from the rules
(docs/rules_sheet.md), not taken from the code. Tax figures are recomputed independently with the calculator.
"""
from datetime import date

import numpy as np
import pytest

from sahara_planner.calculator import calculate_yearly_tax, load_rules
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
        assert calculate_yearly_tax(y["input"], rules).total_tax == y["result"].total_tax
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


def pv_reward(env):
    """The reward recomputed independently from the ledger and the closed years (today's rupees)."""
    p, r = env.p, env.p.market_rate
    d = lambda m: (1 + r) ** -(m - p.start_month)
    total = 0.0
    for y in env.years:
        close = 12 * (y["tax_year"] - 2027) + 11
        total -= y["result"].total_tax * d(close + 3)
        if y["input"].plot is not None:
            sold = y["input"].plot.sold
            ms = (sold.year - 2026) * 12 + sold.month - 7
            total -= y["result"].advance_tax_on_plot_sale * (d(ms) - d(close + 3))
    for row in env.ledger:
        m = row["m"]
        total -= row["donation"] * (d(m) - d(p.donation_deadline))
        if row["zakat"]:
            total -= row["zakat"] * (d(m) - d(row["zakat_due"]))
        total -= (row["penalty"] + r * max(-row["cash_after"], 0)) * d(m + 1)
    return total - env.totals["sale_tax_end"] * d(env.H + 2)


@pytest.mark.parametrize("seed", range(30))
def test_paired_paths_and_reward_recomputed(seed):
    """Policies on the same seed see the same world, and the reward matches an independent recomputation."""
    first = None
    for policy in (first_valid, last_valid, random_policy(100 + seed)):
        env = PlannerEnv()
        total, info = run(env, policy, seed=seed)
        assert info["reward"] == pytest.approx(total, abs=0.05)
        assert info["reward"] == pytest.approx(pv_reward(env), abs=0.05)
        world = (env.month_income.copy(), env.share_path.copy(), env.plot_path.copy(), env.outflow.copy())
        if first is None:
            first = world
        else:
            assert all(np.array_equal(a, b) for a, b in zip(world, first))


def test_price_luck_does_not_reach_the_reward():
    """A plot held more than 6 years is taxed at 0%: selling it now or never must give the same reward, on any
    price path, because only tax, timing and shortfalls count."""
    p = Profile("salaried", 3e6, cash=2e6, monthly_expense=100_000, plot=Asset(date(2016, 1, 1), 5e6, 9e6))
    for seed in range(5):
        out = []
        for sell_at in (0, None):
            env = PlannerEnv()
            env.reset(seed=seed, options={"profile": p})
            done = False
            while not done:
                _, _, done, _, info = env.step([0, 0, 0, 0, 1 if env.m == sell_at else 0])
            out.append(info["reward"])
        # only difference: the 2.75% advance tax is out of pocket until filing (time cost)
        adv_cost = 0.0275 * 9e6 * (1 - (1 + p.market_rate) ** -14)
        assert out[0] == pytest.approx(out[1] - adv_cost, abs=1)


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


@pytest.mark.parametrize("seed", range(10))
def test_shaping_changes_only_what_the_agent_sees(seed):
    """With gamma = 1 the shaped rewards sum to the unshaped total minus phi at the start; info["reward"] and every
    decision outcome are identical with and without shaping."""
    plain, shaped = PlannerEnv(), PlannerEnv(shaping=True, gamma=1.0)
    t_plain, i_plain = run(plain, random_policy(seed), seed=seed)
    shaped.reset(seed=seed)
    phi0 = shaped._potential()
    t_shaped, i_shaped = run(shaped, random_policy(seed), seed=seed)
    assert i_shaped["reward"] == pytest.approx(i_plain["reward"]) == pytest.approx(t_plain, abs=0.05)
    assert t_shaped == pytest.approx(t_plain - phi0, abs=0.5)
    assert plain.ledger == shaped.ledger


def test_shaping_credits_vps_in_the_month_it_is_paid():
    p = Profile("salaried", 3_200_000, cash=1_000_000, monthly_expense=100_000, **QUIET)
    env = PlannerEnv(shaping=True, gamma=1.0)
    env.reset(seed=0, options={"profile": p})
    _, r, *_ = env.step([3, 0, 0, 0, 0])
    assert r * env.scale == pytest.approx(63_200, abs=1)       # the full-year credit, seen in July


@pytest.mark.parametrize("seed", range(10))
def test_no_peeking_at_future_shocks_or_profit(seed):
    """What the agent and the rule see now must not change if a FUTURE shock or profit changes."""
    from sahara_planner.baselines import rule_of_thumb
    a, b = PlannerEnv(), PlannerEnv()
    a.reset(seed=seed)
    b.reset(seed=seed)
    for _ in range(5):
        a.step(first_valid(a)); b.step(first_valid(b))
    m = b.m
    b.outflow[m + 1: m + 4] += 5_000_000                       # a huge surprise bill next month
    b.month_income[m + 1: m + 4] *= 0.1                        # and a terrible business quarter
    assert np.array_equal(a._obs(), b._obs())
    assert rule_of_thumb(a) == rule_of_thumb(b)
    assert np.array_equal(a.action_masks(), b.action_masks())


def test_v3_inputs_sale_tax_and_vps_value():
    """Plot bought 1 Mar 2021, gain 3m. In July 2026 it is held 5y4m: 2.5% now -> 75,000; by the end of the
    plan it is held over 6 years -> 0. Salary 3.2m: filling the 640,000 VPS room is worth 316,000/3.2m x 640,000."""
    p = Profile("salaried", 3_200_000, cash=0, monthly_expense=0,
                plot=Asset(date(2021, 3, 1), 5_000_000, 8_000_000), **QUIET)
    env = PlannerEnv()
    obs, _ = env.reset(seed=0, options={"profile": p})
    extra = obs[37:] * env.scale
    assert extra[2] == pytest.approx(75_000) and extra[3] == pytest.approx(0)
    assert extra[4] == pytest.approx(63_200, abs=1)
    assert obs[42] == 1.0 and obs[43] == pytest.approx(1.0)


def test_old_models_still_get_their_37_inputs():
    a = PlannerEnv()
    obs, _ = a.reset(seed=1)
    assert obs.shape == (44,)
