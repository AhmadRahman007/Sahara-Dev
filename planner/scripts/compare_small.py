"""
Baselines vs the exact optimum on small, fully known cases (3 tax years, decisions every 3 months, coarse amounts).

Regret of a policy = (exact - policy) / (exact - do_nothing): the share of the best possible improvement over
doing nothing that the policy misses. Cases where nothing beats doing nothing (gap < Rs 1,000) are reported but
left out of the regret average. This definition was fixed before any PPO run.

    python planner/scripts/compare_small.py [n_cases] [first_seed]
"""
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sahara_planner.baselines import BASELINES, run_policy  # noqa: E402
from sahara_planner.exact import solve  # noqa: E402
from sahara_planner.sim import PlannerEnv, random_profile  # noqa: E402

QUIET = dict(raise_sd=0.0, business_noise=0.0, shock_prob=0.0, share_vol=0.0, plot_vol=0.0)
H = 36


def env():
    return PlannerEnv(horizon=H, decide_every=3, coarse=True)


def main(n=100, first=10_000):
    rows, t0 = [], time.time()
    for seed in range(first, first + n):
        p = replace(random_profile(np.random.default_rng(seed), H), **QUIET)
        best, _, e = solve(env(), p, seed=seed)
        row = dict(seed=seed, kind=p.kind, exact=best, exact_shortfall=e.totals["shortfall_months"])
        for k, f in BASELINES.items():
            r = run_policy(env(), f, seed, p)
            row[k], row[k + "_shortfall"] = r["reward"], r["shortfall_months"]
        rows.append(row)
    out = Path(__file__).resolve().parents[1] / "results" / "baselines_vs_exact.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=1))
    gap = np.array([r["exact"] - r["do_nothing"] for r in rows])
    use = gap >= 1000
    print(f"{n} cases in {time.time() - t0:.0f}s; {use.sum()} where the optimum beats doing nothing by Rs 1,000+")
    print(f"{'policy':14s} {'mean gain vs nothing':>21s} {'mean regret':>12s} {'median':>8s} {'p90':>8s} {'shortfall mo':>13s}")
    for k in ["exact", *BASELINES]:
        v = np.array([r[k] for r in rows])
        gain = v - np.array([r["do_nothing"] for r in rows])
        reg = (np.array([r["exact"] for r in rows]) - v)[use] / gap[use]
        sf = np.mean([r[(k + "_shortfall") if k != "exact" else "exact_shortfall"] for r in rows])
        print(f"{k:14s} {gain.mean():>21,.0f} {reg.mean():>11.1%} {np.median(reg):>8.1%} {np.percentile(reg, 90):>8.1%} {sf:>13.2f}")


if __name__ == "__main__":
    main(*[int(a) for a in sys.argv[1:]])
