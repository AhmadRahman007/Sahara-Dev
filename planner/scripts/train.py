"""
Train one PPO planner (one seed). Run on the laptop, one seed at a time:

    python planner/scripts/train.py --seed 0 --tag v2
    python planner/scripts/train.py --seed 1 --tag v2      ... up to 4
(or all five overnight: python planner/scripts/run_seeds.py --tag v2)

Steps: copy the rule of thumb (behaviour cloning), then MaskablePPO with 6 simulators in parallel and a learning rate
that falls from 1e-4 to 1e-5. Every 250k steps it scores 500 validation seeds (900,000+) against the rule and keeps
the best checkpoint as best.zip. The test seeds (1,000,000+) are never touched here: scripts/score_test.py does that,
once, after all seeds are trained. About 2-3 hours per seed on 6 cores.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import numpy as np
    import torch as th

    from sahara_planner.baselines import rule_of_thumb
    from sahara_planner.train import (as_policy, behaviour_clone, collect_demos, evaluate, lr_schedule, new_model,
                                      paired_ci, timer)

    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--tag", default="v2", help="run name; v1 = the 26 Nov runs that could see shocks coming")
    ap.add_argument("--steps", type=int, default=3_000_000)
    ap.add_argument("--envs", type=int, default=6)
    ap.add_argument("--demos", type=int, default=3000)
    ap.add_argument("--every", type=int, default=250_000)
    ap.add_argument("--val", type=int, default=500)
    a = ap.parse_args()
    th.set_num_threads(1)

    out = ROOT / "results" / f"run_{a.tag}_s{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    log_f = open(out / "log.txt", "a")
    t = timer()

    def log(*x):
        print(*x, flush=True)
        print(*x, file=log_f, flush=True)

    log(f"seed {a.seed}: {a.demos} demos, {a.steps:,} PPO steps, {a.envs} envs")
    demos = collect_demos(rule_of_thumb, a.demos, seed0=a.seed * 100_000)
    model = new_model(n_envs=a.envs, seed=a.seed, lr=lr_schedule(), parallel=a.envs > 1)
    behaviour_clone(model, demos, epochs=20, log=log)
    log(f"bc done ({t()})")

    val = range(900_000, 900_000 + a.val)
    curve, best = [], -np.inf

    def check(tag):
        nonlocal best
        r = evaluate({"ppo": as_policy(model), "rule": rule_of_thumb}, val)
        d, lo, hi = paired_ci([x["reward"] for x in r["ppo"]], [x["reward"] for x in r["rule"]])
        sf = [np.mean([x["shortfall_months"] for x in r[k]]) for k in ("ppo", "rule")]
        tax = np.mean([x["tax"] for x in r["ppo"]]) - np.mean([x["tax"] for x in r["rule"]])
        curve.append(dict(tag=tag, diff=d, lo=lo, hi=hi, tax_diff=tax, ppo_short=sf[0], rule_short=sf[1]))
        (out / "curve.json").write_text(json.dumps(curve, indent=1))
        mark = ""
        if d > best:
            best = d
            model.save(out / "best.zip")
            mark = "  <- best so far, saved"
        log(f"[{tag}] PPO - rule: {d:,.0f} [{lo:,.0f}, {hi:,.0f}], tax {tax:,.0f}, "
            f"shortfall months {sf[0]:.2f} vs {sf[1]:.2f} ({t()}){mark}")

    check("after bc")
    done = 0
    while done < a.steps:
        n = min(a.every, a.steps - done)
        model.learn(n, reset_num_timesteps=False)
        done += n
        check(f"ppo {done:,}")
    model.save(out / "last.zip")
    log(f"finished ({t()}). best validation gain {best:,.0f}")


if __name__ == "__main__":   # needed on Windows for the parallel simulators
    main()
