"""
Score trained seeds on a frozen test set, once. Reports every seed, with and without the safety check.

    python planner/scripts/score_test.py --tag v2

Test sets (500 seeds each, same distribution as training):
    1,000,000+  used once on 26 Nov for the v1 runs (which could see shocks coming); now spent
    2,000,000+  default; fresh for v2
Baselines include the rule and greedy with the safety check, so PPO must beat the strongest of five.
Pass bars (fixed before training): zero invalid actions; no more shortfall months than the strongest baseline;
at least Rs 5,000 per profile better than it (shown both on the mean and, stricter, on the 95% CI lower bound).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import numpy as np
    from sb3_contrib import MaskablePPO

    from sahara_planner.baselines import BASELINES
    from sahara_planner.shield import shielded
    from sahara_planner.train import as_policy, evaluate, paired_ci

    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="v2")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--test-seed0", type=int, default=2_000_000)
    ap.add_argument("--n", type=int, default=500)
    a = ap.parse_args()

    base = dict(BASELINES)
    base["rule_of_thumb+shield"] = shielded(BASELINES["rule_of_thumb"])
    base["greedy+shield"] = shielded(BASELINES["greedy"])
    ppo, stats = {}, {}
    for s in a.seeds:
        path = ROOT / "results" / (f"run_{a.tag}_s{s}" if a.tag != "v1" else f"run_s{s}") / "best.zip"
        p = as_policy(MaskablePPO.load(path, device="cpu"))
        ppo[f"ppo_s{s}"] = p
        stats[s] = {}
        ppo[f"ppo_s{s}+shield"] = shielded(p, stats=stats[s])
    test = range(a.test_seed0, a.test_seed0 + a.n)
    res = evaluate({**base, **ppo}, test)          # an invalid action raises, so finishing = zero invalid actions

    mean = {k: np.mean([x["reward"] for x in v]) for k, v in res.items()}
    short = {k: np.mean([x["shortfall_months"] for x in v]) for k, v in res.items()}
    tax = {k: np.mean([x["tax"] for x in v]) for k, v in res.items()}
    best = max(base, key=lambda k: mean[k])
    L = [f"tag {a.tag}, test seeds {a.test_seed0:,}+ (n={a.n}); strongest baseline: {best}", ""]
    for k in [*base, *ppo]:
        line = f"{k:22s} reward {mean[k]:>12,.0f}  tax {tax[k]:>11,.0f}  short mo {short[k]:.2f}"
        if k in ppo:
            d, lo, hi = paired_ci([x["reward"] for x in res[k]], [x["reward"] for x in res[best]])
            line += (f"  vs best: {d:>8,.0f} [{lo:>8,.0f}, {hi:>8,.0f}]  gain>=5k: mean {'PASS' if d >= 5000 else 'FAIL'}"
                     f", CI {'PASS' if lo >= 5000 else 'FAIL'};  shortfalls {'PASS' if short[k] <= short[best] else 'FAIL'}")
        L.append(line)
    L.append("")
    for tagname in ("", "+shield"):
        g = [paired_ci([x["reward"] for x in res[f"ppo_s{s}{tagname}"]], [x["reward"] for x in res[best]])[0] for s in a.seeds]
        sf = [short[f"ppo_s{s}{tagname}"] for s in a.seeds]
        L.append(f"PPO{tagname or ' (no shield)'} over {best}, {len(g)} seeds: gain {np.mean(g):,.0f} +- {np.std(g, ddof=1) if len(g) > 1 else 0:,.0f}; "
                 f"shortfall months {np.mean(sf):.2f} +- {np.std(sf, ddof=1) if len(sf) > 1 else 0:.2f} (mean +- SD)")
    L.append("shield changed the action in: " + ", ".join(
        f"s{s} {st.get('changed', 0) / max(st.get('months', 1), 1):.1%} of months" for s, st in stats.items()))
    text = "\n".join(L)
    print(text)
    (ROOT / "results" / f"test_scores_{a.tag}_{a.test_seed0}.txt").write_text(text)
    (ROOT / "results" / f"test_scores_{a.tag}_{a.test_seed0}.json").write_text(json.dumps(res))


if __name__ == "__main__":
    main()
