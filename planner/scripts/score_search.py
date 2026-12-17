"""
Score the planner + plan-level search on a fresh test set, once (#5, 3 Dec 2026).

    python planner/scripts/score_search.py                 # 200 profiles, seeds 6,000,000+, all CPU cores
    python planner/scripts/score_search.py --n 20          # a quick check

Test set: seeds 6,000,000+ (never used before: 1m, 2m and 4m were spent on v1-v3, 5m was set aside for expert
iteration). Profiles come from the same generator as training (sim.random_profile), planned the way the app plans:
on the expected version of the profile (no random raises, price moves or surprise bills), because that is what the
search optimises and what a user sees.

Policies, each run on exactly the same profiles (paired):
    do_nothing
    rule_of_thumb      rule + look-ahead + cash check (the strongest baseline in score_test.py)
    rule+search        the same, then the plan-level search
    ppo                PPO v3 seed 2 + look-ahead + cash check (the deployed planner before the search)
    ppo+search         the same, then the plan-level search  <- what the app now uses
Search budget: a fixed number of plans tried (--tries), not time, so the result is the same on any machine.

The two questions, with paired bootstrap 95% CIs:
    ppo+search vs rule_of_thumb   does SAHARA's planner beat a sensible simple strategy?
    ppo+search vs rule+search     does the trained planner help, or would the search alone do as well?
Results: planner/results/search_test.json and .txt.
"""
import argparse
import json
import os
import sys
import time
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_MODEL = {}


def _init(path):
    import torch as th
    th.set_num_threads(1)
    from sahara_planner.train import load_model
    _MODEL["m"] = load_model(path)


def expected_profile(seed):
    """The test profile for this seed, with its randomness switched off (as the app plans)."""
    from sahara_planner.sim import PlannerEnv
    env = PlannerEnv()
    env.reset(seed=seed)
    return replace(env.p, raise_sd=0.0, shock_prob=0.0, business_noise=0.0, share_vol=0.0, plot_vol=0.0)


def _run(task):
    from sahara_planner.baselines import BASELINES, run_policy
    from sahara_planner.lookahead import with_lookahead
    from sahara_planner.search import improve_plan_by_search, record
    from sahara_planner.shield import shielded
    from sahara_planner.sim import PlannerEnv
    from sahara_planner.train import as_policy
    seed, tries = task
    p = expected_profile(seed)
    full = lambda pol: shielded(with_lookahead(pol, rollout_policy=shielded(pol)))
    out = {}

    def summary(env):
        t = env.totals
        return dict(reward=t["reward"], tax=t["tax"] + t["sale_tax_end"], shortfall_months=t["shortfall_months"])

    env = PlannerEnv()
    run_policy(env, BASELINES["do_nothing"], seed, p)
    out["do_nothing"] = summary(env)
    for name, pol in (("rule_of_thumb", full(BASELINES["rule_of_thumb"])), ("ppo", full(as_policy(_MODEL["m"])))):
        f, plan = record(pol)
        env = PlannerEnv()
        run_policy(env, f, seed, p)
        out[name] = summary(env)
        st = {}
        t0 = time.time()
        _, _, e = improve_plan_by_search(p, plan, seed, budget_s=1e9, max_tries=tries, stats=st)
        out[f"{'rule' if name == 'rule_of_thumb' else 'ppo'}+search"] = {**summary(e), "tried": st["tried"],
                                                                        "accepted": st["accepted"],
                                                                        "seconds": round(time.time() - t0, 1)}
    return seed, out


def main():
    import numpy as np

    from sahara_planner.train import paired_ci

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--test-seed0", type=int, default=6_000_000)
    ap.add_argument("--tries", type=int, default=1500)
    ap.add_argument("--procs", type=int, default=os.cpu_count())
    ap.add_argument("--model", default=str(ROOT / "results" / "run_v3_s2" / "best.zip"))
    a = ap.parse_args()

    seeds = list(range(a.test_seed0, a.test_seed0 + a.n))
    t0 = time.time()
    res = {}
    with Pool(a.procs, initializer=_init, initargs=(a.model,)) as pool:
        for i, (seed, out) in enumerate(pool.imap_unordered(_run, [(s, a.tries) for s in seeds]), 1):
            res[seed] = out
            if i % 10 == 0 or i == a.n:
                print(f"{i}/{a.n} profiles, {time.time() - t0:.0f}s", flush=True)

    names = ["do_nothing", "rule_of_thumb", "rule+search", "ppo", "ppo+search"]
    col = lambda k, f: [res[s][k][f] for s in seeds]
    lines = [f"Fresh test set: {a.n} profiles, seeds {seeds[0]:,}+, expected versions; search budget {a.tries} plans",
             f"{'policy':14s} {'objective':>12s} {'tax':>11s} {'short mo':>8s}"]
    for k in names:
        lines.append(f"{k:14s} {np.mean(col(k, 'reward')):>12,.0f} {np.mean(col(k, 'tax')):>11,.0f} "
                     f"{np.mean(col(k, 'shortfall_months')):>8.2f}")
    lines.append("")
    pairs = [("ppo+search", "rule_of_thumb"), ("ppo+search", "rule+search"), ("ppo+search", "ppo"),
             ("rule+search", "rule_of_thumb"), ("ppo", "rule_of_thumb")]
    report = {"n": a.n, "seed0": a.test_seed0, "tries": a.tries, "means": {}, "pairs": {}}
    for k in names:
        report["means"][k] = {f: float(np.mean(col(k, f))) for f in ("reward", "tax", "shortfall_months")}
    lines.append("Paired differences in the objective (Rs per profile, higher is better), 95% bootstrap CI:")
    for x, y in pairs:
        d, lo, hi = paired_ci(col(x, "reward"), col(y, "reward"))
        wins = sum(1 for s in seeds if res[s][x]["reward"] > res[s][y]["reward"] + 1)
        losses = sum(1 for s in seeds if res[s][x]["reward"] < res[s][y]["reward"] - 1)
        report["pairs"][f"{x} vs {y}"] = dict(mean=float(d), lo=float(lo), hi=float(hi), wins=wins, losses=losses)
        lines.append(f"  {x:12s} vs {y:14s} {d:>10,.0f}  [{lo:>9,.0f}, {hi:>9,.0f}]   better on {wins}, worse on {losses}")
    print("\n".join(lines))
    (ROOT / "results" / "search_test.txt").write_text("\n".join(lines) + "\n")
    (ROOT / "results" / "search_test.json").write_text(json.dumps({**report, "per_profile": {str(k): v for k, v in res.items()}}, indent=1))


if __name__ == "__main__":
    main()
