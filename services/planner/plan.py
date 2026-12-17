"""
Vakil "Plan my taxes": run the trained PPO planner on one person's profile and return the plan.

The plan is made on expected values (no random shocks, no price noise, raise = its mean), so the same profile
always gives the same plan. Every tax year is closed by the tested calculator, so every rupee of tax in the
answer comes from the calculator, not from the model. The model only chooses *when* to act.

Policy: PPO v3 seed 2 (chosen by its validation score, before the test set was scored), with the look-ahead and
the cash safety check. Its whole plan is then refined by the plan-level search (planner/sahara_planner/search.py),
which keeps a change only if the plan's objective improves. The same profile is also run with "do nothing" so the
user sees what the plan is worth. The rule of thumb is a baseline in the evaluation only, not part of the app.
Test-set result of the planner alone (500 profiles, 5 seeds), vs the rule +look+check: +1,855 rupees per profile,
95% CI [-3,099, 6,802], i.e. not better than the rule on average. Planner + search: planner/scripts/score_search.py.
"""
from __future__ import annotations

import os
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

PLANNER = Path(__file__).resolve().parents[2] / "planner"
sys.path.insert(0, str(PLANNER))

from sahara_planner.baselines import BASELINES, run_policy  # noqa: E402
from sahara_planner.lookahead import with_lookahead  # noqa: E402
from sahara_planner.shield import shielded  # noqa: E402
from sahara_planner.sim import HORIZON, START_YEAR, Asset, PlannerEnv, Profile, month_date  # noqa: E402

MODEL_PATH = Path(os.environ.get("PLANNER_MODEL", PLANNER / "results" / "run_v3_s2" / "best.zip"))
MODEL_NAME = "PPO v3, seed 2 (validation-selected), with look-ahead and cash check, then plan-level search"
SEARCH_SECONDS = float(os.environ.get("PLANNER_SEARCH_SECONDS", "10"))
_model = None


def model():
    global _model
    if _model is None:
        from sahara_planner.train import load_model
        _model = load_model(MODEL_PATH)
    return _model


def month_index(d: date) -> int:
    """0 = July 2026. Clamped to the plan's 60 months."""
    return max(0, min(HORIZON - 1, (d.year - START_YEAR) * 12 + d.month - 7))


def full(policy):
    return shielded(with_lookahead(policy, rollout_policy=shielded(policy)))


def ppo_policy():
    from sahara_planner.train import as_policy
    return full(as_policy(model()))


def _num(x) -> float:
    return round(float(x), 0)


def build_profile(req: dict, today: date | None = None) -> Profile:
    start = month_index(today or date.today())
    if start > 11:
        raise ValueError("the plan starts in tax year 2027 (July 2026 to June 2027)")

    def asset(a):
        if not a:
            return None
        return Asset(acquired=date.fromisoformat(a["acquired"]), cost=float(a["cost"]), value=float(a["value"]),
                     sell_by=month_index(date.fromisoformat(a["sell_by"])) if a.get("sell_by") else None)

    def mi(s):
        return max(start, month_index(date.fromisoformat(s)))

    return Profile(
        kind=req["kind"], income=float(req["income"]), cash=float(req["cash"]),
        monthly_expense=float(req["monthly_expense"]), start_month=start,
        vps_so_far=float(req.get("vps_so_far") or 0),
        donation_total=float(req.get("donation_total") or 0),
        donation_deadline=mi(req["donation_deadline"]) if req.get("donation_total") else 0,
        zakat_amount=float(req.get("zakat_amount") or 0),
        zakat_due=mi(req["zakat_due"]) if req.get("zakat_amount") else 0,
        zakat_early=int(req.get("zakat_early_months") or 0),
        shares=asset(req.get("shares")), plot=asset(req.get("plot")),
        expenses=[(mi(e["date"]), float(e["amount"])) for e in req.get("expenses") or []],
        atl=bool(req.get("atl", True)),
        raise_mean=float(req.get("raise_percent", 10)) / 100,
        # expected values only: same profile -> same plan
        raise_sd=0.0, shock_prob=0.0, business_noise=0.0, share_vol=0.0, plot_vol=0.0,
    )


def _year(y: dict) -> dict:
    r = asdict(y["result"])
    return {"tax_year": y["tax_year"], "projected": y["projected"], "withheld": _num(y["withheld"]),
            "settlement_at_filing": _num(y["settlement"]),
            **{k: (_num(v) if isinstance(v, float) else v) for k, v in r.items() if k != "lines"},
            "lines": r["lines"]}


def _actions(ledger: list[dict]) -> list[dict]:
    out = []
    for x in ledger:
        acts = []
        if x["vps"] >= 1:
            acts.append({"what": "vps", "amount": _num(x["vps"]),
                         "why": "pension contribution: tax credit under s.63, up to 20% of taxable income"})
        if x["donation"] >= 1:
            acts.append({"what": "donation", "amount": _num(x["donation"]),
                         "why": "donation to an approved recipient: tax credit under s.61, up to 30% of taxable income"})
        if x["zakat"] >= 1:
            acts.append({"what": "zakat", "amount": _num(x["zakat"]),
                         "why": "Zakat paid under the Zakat and Ushr Ordinance is deducted from income (s.60)"})
        for s in x["sold"]:
            acts.append({"what": f"sell_{s}", "amount": None,
                         "why": "sale timed for the holding period (capital gains rate falls with each full year held)"})
        if acts:
            out.append({"month": x["date"][:7], "tax_year": x["tax_year"], "actions": acts,
                        "cash_after": _num(x["cash_after"])})
    return out


def _summary(r: dict) -> dict:
    return {"tax": _num(r["tax"]), "shortfall_months": int(r["shortfall_months"]), "end_wealth": _num(r["wealth"]),
            "score": _num(r["reward"])}


def build_five_year_tax_plan(req: dict, today: date | None = None, budget_s: float | None = None) -> dict:
    """The trained planner proposes the plan, then the plan-level search improves it (planner/sahara_planner/search.py).
    Both run on the same simulator and calculator; the search keeps a change only if the plan gets better."""
    from sahara_planner.search import improve_plan_by_search, record
    p = build_profile(req, today)
    policy, proposed = record(ppo_policy())
    run_policy(PlannerEnv(), policy, 0, p)
    stats: dict = {}
    _, _, env = improve_plan_by_search(p, proposed, 0, budget_s=SEARCH_SECONDS if budget_s is None else budget_s, stats=stats)
    t = env.totals
    r = {"reward": t["reward"], "tax": t["tax"] + t["sale_tax_end"], "shortfall_months": t["shortfall_months"],
         "wealth": env._info()["wealth"]}
    nothing = _summary(run_policy(PlannerEnv(), BASELINES["do_nothing"], 0, p))
    return {
        "model": MODEL_NAME,
        "starts": month_date(p.start_month).strftime("%Y-%m"),
        "ends": month_date(HORIZON - 1).strftime("%Y-%m"),
        "plan": _actions(env.ledger),
        "years": [_year(y) for y in env.years],
        "totals": _summary(r),
        "compare": {"do_nothing": nothing},
        "saving_vs_doing_nothing": _num(nothing["tax"] - r["tax"]),
        "search": stats,
        "left_out": list(env.unsupported),
        "notes": [
            "Tax year 2027 uses the Finance Act 2026 rules; later years assume the law does not change.",
            "Planned on expected income and prices, with no surprise expenses. Re-plan when anything changes.",
            "Every tax figure comes from the calculator; the planner and the search only decide when to act.",
        ],
    }
