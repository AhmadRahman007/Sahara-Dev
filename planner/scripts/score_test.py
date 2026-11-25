"""
Score the trained seeds on the frozen test set, once, after training. Reports every seed.

    python planner/scripts/score_test.py 0 1 2 3 4

Test set: 500 unseen seeds from the training distribution (1,000,000+). The shifted set and the hand-written profiles
come later. Pass bars (fixed before training): zero invalid actions; no more shortfall months than the best
baseline; at least Rs 5,000 per profile better than the best baseline.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(seeds):
    import numpy as np
    from sb3_contrib import MaskablePPO

    from sahara_planner.baselines import BASELINES
    from sahara_planner.train import TEST_SEED0, as_policy, evaluate, paired_ci

    test = range(TEST_SEED0, TEST_SEED0 + 500)
    pols = dict(BASELINES)
    for s in seeds:
        pols[f"ppo_s{s}"] = as_policy(MaskablePPO.load(ROOT / "results" / f"run_s{s}" / "best.zip", device="cpu"))
    res = evaluate(pols, test)   # an invalid action raises, so finishing means zero invalid actions
    mean = {k: np.mean([x["reward"] for x in v]) for k, v in res.items()}
    best_base = max(BASELINES, key=lambda k: mean[k])
    lines = [f"strongest baseline: {best_base}", ""]
    gains = []
    for k in pols:
        sf = np.mean([x["shortfall_months"] for x in res[k]])
        tax = np.mean([x["tax"] for x in res[k]])
        line = f"{k:14s} reward {mean[k]:>12,.0f}  tax {tax:>11,.0f}  shortfall months {sf:.2f}"
        if k.startswith("ppo"):
            d, lo, hi = paired_ci([x["reward"] for x in res[k]], [x["reward"] for x in res[best_base]])
            gains.append(d)
            ok_sf = sf <= np.mean([x["shortfall_months"] for x in res[best_base]])
            line += f"  vs {best_base}: {d:,.0f} [{lo:,.0f}, {hi:,.0f}]  bars: gain>=5k {'PASS' if d >= 5000 else 'FAIL'}, shortfalls {'PASS' if ok_sf else 'FAIL'}"
        lines.append(line)
    if gains:
        lines.append(f"\nPPO gain over {best_base} across {len(gains)} seeds: {np.mean(gains):,.0f} +- {np.std(gains, ddof=1 if len(gains) > 1 else 0):,.0f} (mean +- SD)")
    text = "\n".join(lines)
    print(text)
    (ROOT / "results" / "test_scores.txt").write_text(text)
    (ROOT / "results" / "test_scores.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]])
