"""Plan-level search: replays are exact, plans stay legal, and the search never makes a plan worse."""
from dataclasses import replace
from datetime import date

from sahara_planner.baselines import BASELINES, run_policy
from sahara_planner.search import improve_plan_by_search, record, replay
from sahara_planner.sim import Asset, PlannerEnv, Profile


def quiet(p: Profile) -> Profile:
    return replace(p, raise_sd=0.0, shock_prob=0.0, business_noise=0.0, share_vol=0.0, plot_vol=0.0)


def tight_profile() -> Profile:
    # the "tight cash" case from manual testing on 3 Dec 2026: shares two months short of the next holding band
    return quiet(Profile(kind="salaried", income=3_000_000, cash=150_000, monthly_expense=200_000, start_month=5,
                         donation_total=250_000, donation_deadline=11, zakat_amount=40_000, zakat_due=11, zakat_early=2,
                         shares=Asset(date(2024, 2, 1), 600_000, 1_000_000), expenses=[(13, 900_000)],
                         raise_mean=0.08))


def test_replay_reproduces_the_policy_exactly():
    p = tight_profile()
    f, plan = record(BASELINES["rule_of_thumb"])
    r = run_policy(PlannerEnv(), f, 0, p)
    score, used, _ = replay(p, plan, 0)
    assert abs(score - r["reward"]) < 1e-6
    assert used == plan


def test_replay_pulls_illegal_actions_back_to_allowed_ones():
    p = tight_profile()
    n = 60 - p.start_month
    greedy_everything = [[3, 2, 1, 1, 0]] * n      # max VPS, all donation, Zakat and a sale every month
    score, used, env = replay(p, greedy_everything, 0)   # would raise inside env.step if anything were illegal
    assert len(used) == n
    assert sum(a[3] for a in used) <= 1                  # shares sold at most once
    assert sum(a[2] for a in used) == len(env.zakat_paid)


def test_search_never_makes_a_plan_worse_and_finds_the_holding_band():
    p = tight_profile()
    f, plan = record(BASELINES["rule_of_thumb"])
    start = run_policy(PlannerEnv(), f, 0, p)["reward"]
    best, new_plan, env = improve_plan_by_search(p, plan, 0, budget_s=60, max_tries=600)
    assert best >= start
    again, _, _ = replay(p, new_plan, 0)
    assert abs(again - best) < 1e-6                      # the returned plan really scores what was reported
    assert env.totals["shortfall_months"] == 0


def test_do_nothing_is_improved_by_search():
    p = tight_profile()
    f, plan = record(BASELINES["do_nothing"])
    start = run_policy(PlannerEnv(), f, 0, p)["reward"]
    best, _, _ = improve_plan_by_search(p, plan, 0, budget_s=60, max_tries=400)
    assert best > start + 10_000                         # pension and sale timing alone are worth far more
