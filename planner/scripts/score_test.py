"""
Score trained seeds on a frozen test set, once. Reports every seed and every variant. Runs on all CPU cores.

    python planner/scripts/score_test.py --tag v3 --test-seed0 4000000

Test sets (500 seeds each, same distribution as training):
    1,000,000+  used 26 Nov for v1 (could see shocks coming); spent
    2,000,000+  used 26 Nov for v2; spent
    4,000,000+  fresh, for v3 (28 Nov)
Variants: plain, + safety check (shield), + look-ahead + check (look-ahead rollouts also use the check).
Baselines get the same help: rule and greedy with the check, and the rule with look-ahead + check. So a PPO gain
means PPO itself beats the best of six baselines, not just that the look-ahead helps.
Pass bars (fixed before training): zero invalid actions; no more shortfall months than the strongest baseline;
at least Rs 5,000 per profile better than it (shown on the mean and, stricter, on the 95% CI lower bound).
"""
import argparse
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_MODELS = {}


def _init(paths):
    import torch as th
    th.set_num_threads(1)
    from sahara_planner.train import load_model
    for s, path in paths.items():
        _MODELS[s] = load_model(path)


def _policy(name, stats):
    from sahara_planner.baselines import BASELINES
    from sahara_planner.lookahead import with_lookahead
    from sahara_planner.shield import shielded
    from sahara_planner.train import as_policy
    base, _, extra = name.partition("+")
    if base.startswith("ppo_s"):
        p = as_policy(_MODELS[int(base[5:])])
    else:
        p = BASELINES[base]
    if extra == "shield":
        return shielded(p, stats=stats)
    if extra == "look+shield":
        return shielded(with_lookahead(p, stats=stats, rollout_policy=shielded(p)))
    return p


def _run(task):
    from sahara_planner.baselines import run_policy
    from sahara_planner.sim import PlannerEnv
    name, seed = task
    stats = {}
    r = run_policy(PlannerEnv(), _policy(name, stats), seed)   # an invalid action raises
    r["changed"], r["months"] = stats.get("changed", 0), stats.get("months", 0)
    return name, seed, r


def main():
    import numpy as np

    from sahara_planner.train import paired_ci

    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="v3", help="v3 is the main result (declared 28 Nov); v2 is reported beside it")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--test-seed0", type=int, default=4_000_000)
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--procs", type=int, default=os.cpu_count())
    ap.add_argument("--no-look", action="store_true", help="skip the slow look-ahead variants")
    a = ap.parse_args()

    base = ["do_nothing", "greedy", "rule_of_thumb", "rule_of_thumb+shield", "greedy+shield"]
    if not a.no_look:
        base.append("rule_of_thumb+look+shield")
    variants = ["", "+shield"] + ([] if a.no_look else ["+look+shield"])
    ppo = [f"ppo_s{s}{v}" for s in a.seeds for v in variants]
    paths = {s: ROOT / "results" / (f"run_{a.tag}_s{s}" if a.tag != "v1" else f"run_s{s}") / "best.zip" for s in a.seeds}
    test = list(range(a.test_seed0, a.test_seed0 + a.n))
    tasks = [(k, s) for k in base + ppo for s in test]
    tasks.sort(key=lambda t: "look" not in t[0])              # slow ones first, for better load balance
    t0 = time.time()
    res = {k: {} for k in base + ppo}
    with Pool(a.procs, initializer=_init, initargs=(paths,)) as pool:
        for i, (name, seed, r) in enumerate(pool.imap_unordered(_run, tasks, chunksize=4)):
            res[name][seed] = r
            if (i + 1) % 500 == 0:
                print(f"  {i + 1:,}/{len(tasks):,} episodes ({time.time() - t0:,.0f}s)", flush=True)
    res = {k: [v[s] for s in test] for k, v in res.items()}

    mean = {k: np.mean([x["reward"] for x in v]) for k, v in res.items()}
    short = {k: np.mean([x["shortfall_months"] for x in v]) for k, v in res.items()}
    tax = {k: np.mean([x["tax"] for x in v]) for k, v in res.items()}
    best = max(base, key=lambda k: mean[k])
    L = [f"tag {a.tag}, test seeds {a.test_seed0:,}+ (n={a.n}); strongest baseline: {best}", ""]
    for k in base + ppo:
        line = f"{k:28s} reward {mean[k]:>12,.0f}  tax {tax[k]:>11,.0f}  short mo {short[k]:.2f}"
        if k in ppo:
            d, lo, hi = paired_ci([x["reward"] for x in res[k]], [x["reward"] for x in res[best]])
            line += (f"  vs best: {d:>8,.0f} [{lo:>8,.0f}, {hi:>8,.0f}]  gain>=5k: mean {'PASS' if d >= 5000 else 'FAIL'}"
                     f", CI {'PASS' if lo >= 5000 else 'FAIL'};  shortfalls {'PASS' if short[k] <= short[best] else 'FAIL'}")
        L.append(line)
    L.append("")
    for v in variants:
        g = [paired_ci([x["reward"] for x in res[f"ppo_s{s}{v}"]], [x["reward"] for x in res[best]])[0] for s in a.seeds]
        sf = [short[f"ppo_s{s}{v}"] for s in a.seeds]
        sd = lambda x: np.std(x, ddof=1) if len(x) > 1 else 0.0
        L.append(f"PPO{v or ' (plain)'} vs {best}, {len(g)} seeds: gain {np.mean(g):,.0f} +- {sd(g):,.0f}; "
                 f"shortfall months {np.mean(sf):.2f} +- {sd(sf):.2f} (mean +- SD)")
    if not a.no_look:
        d, lo, hi = paired_ci(np.mean([[x["reward"] for x in res[f"ppo_s{s}+look+shield"]] for s in a.seeds], axis=0),
                              [x["reward"] for x in res["rule_of_thumb+look+shield"]])
        L.append(f"Does PPO matter under look-ahead? mean over seeds of PPO+look+shield - rule+look+shield: "
                 f"{d:,.0f} [{lo:,.0f}, {hi:,.0f}]")
    L.append(f"time {time.time() - t0:,.0f}s on {a.procs} processes")
    text = "\n".join(L)
    print(text)
    (ROOT / "results" / f"test_scores_{a.tag}_{a.test_seed0}.txt").write_text(text)
    (ROOT / "results" / f"test_scores_{a.tag}_{a.test_seed0}.json").write_text(json.dumps(res))


if __name__ == "__main__":   # needed on Windows for the worker processes
    main()
