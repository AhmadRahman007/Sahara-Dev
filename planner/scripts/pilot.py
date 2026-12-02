"""
PPO pilot: behaviour cloning from the rule of thumb, then MaskablePPO; full 5-year env with all randomness.

Seeds: demos 0..n_demo-1, PPO training env seeds from 0 (its own stream), validation 900,000+, test 1,000,000+.
The test set is only scored once, at the end.

    python planner/scripts/pilot.py [ppo_steps] [n_demo] [seed]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402

from sahara_planner.baselines import BASELINES, rule_of_thumb  # noqa: E402
from sahara_planner.train import (TEST_SEED0, as_policy, behaviour_clone, collect_demos, evaluate,  # noqa: E402
                                  new_model, paired_ci, summary, timer)

VAL = range(900_000, 900_200)


def main(ppo_steps=1_000_000, n_demo=2000, seed=0):
    t = timer()
    out = ROOT / "results" / f"pilot_s{seed}"
    out.mkdir(parents=True, exist_ok=True)
    log_f = open(out / "log.txt", "w")

    def log(*a):
        print(*a, flush=True)
        print(*a, file=log_f, flush=True)

    log(f"pilot seed {seed}: {n_demo} demo episodes, {ppo_steps:,} PPO steps")
    demos = collect_demos(rule_of_thumb, n_demo, seed0=seed * 100_000)
    log(f"demos: {len(demos[0]):,} steps ({t()})")
    model = new_model(seed=seed)
    behaviour_clone(model, demos, epochs=20, log=log)
    log(f"bc done ({t()})")

    curve = []

    def check(tag):
        r = evaluate({"ppo": as_policy(model), "rule_of_thumb": rule_of_thumb}, VAL)
        d, lo, hi = paired_ci([x["reward"] for x in r["ppo"]], [x["reward"] for x in r["rule_of_thumb"]])
        sf = np.mean([x["shortfall_months"] for x in r["ppo"]]), np.mean([x["shortfall_months"] for x in r["rule_of_thumb"]])
        curve.append(dict(tag=tag, diff=d, lo=lo, hi=hi, ppo_short=sf[0], rule_short=sf[1]))
        log(f"[{tag}] validation, PPO - rule: {d:,.0f} [{lo:,.0f}, {hi:,.0f}]; shortfall months {sf[0]:.2f} vs {sf[1]:.2f} ({t()})")

    check("after bc")
    chunk = 250_000
    done = 0
    while done < ppo_steps:
        model.learn(min(chunk, ppo_steps - done), reset_num_timesteps=False)
        done += min(chunk, ppo_steps - done)
        check(f"ppo {done:,}")
        model.save(out / f"model_{done}.zip")

    log("\nTEST (500 unseen seeds, paired):")
    res = evaluate({"ppo": as_policy(model), **BASELINES}, range(TEST_SEED0, TEST_SEED0 + 500))
    log(summary(res))
    (out / "curve.json").write_text(json.dumps(curve, indent=1))
    (out / "test.json").write_text(json.dumps(res, indent=1))
    log(f"total {t()}")


if __name__ == "__main__":
    main(*[int(a) for a in sys.argv[1:]])
