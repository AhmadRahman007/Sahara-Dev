"""
PPO against the exact optimum, on small cases where the optimum can be computed: 3 tax years, decisions every 3
months, coarse amounts (VPS 0 or full room, donation 0 or all), and a fully known future (no shocks, no noise).

PPO is trained on such cases (seeds 0+), checked on validation seeds 900,000+, and scored ONCE on 100 fresh
cases, seeds 3,000,000+, against the exact optimum.

Regret = (exact - policy) / (exact - do_nothing): the share of the best possible improvement over doing nothing
that a policy misses. Cases where nothing beats doing nothing by Rs 1,000 are left out of the average.
Pass bar (set before training, handoff 25 Nov): regret under 5%.

    python planner/scripts/small_vs_exact.py train --seed 0 [--steps 500000]
    python planner/scripts/small_vs_exact.py score --seeds 0 1 2 3 4
"""
import argparse
import json
import sys
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from sahara_planner.baselines import BASELINES, run_policy  # noqa: E402
from sahara_planner.exact import SMALL_ENV, quiet_profile, solve  # noqa: E402
from sahara_planner.sim import PlannerEnv  # noqa: E402

TRAIN_KW = dict(SMALL_ENV, shaping=True, gamma=0.999, profile_fn=partial(quiet_profile, horizon=36))
EVAL_KW = dict(SMALL_ENV)
VAL = range(900_000, 900_200)
TEST = range(3_000_000, 3_000_100)      # spent on small_v1 (27 Nov); v3exact uses --test-seed0 3100000


def prof(seed):
    return quiet_profile(np.random.default_rng(seed), 36)


def evaluate(policies, seeds):
    return {k: [run_policy(PlannerEnv(**EVAL_KW), f, s, prof(s)) for s in seeds] for k, f in policies.items()}


def train(seed, steps, every, ent=0.003, tag="", teacher="rule", n_demo=2000):
    import torch as th

    from sahara_planner.baselines import rule_of_thumb
    from sahara_planner.train import as_policy, behaviour_clone, lr_schedule, new_model, paired_ci, timer
    th.set_num_threads(1)
    out = ROOT / "results" / f"small{tag}_s{seed}"
    out.mkdir(parents=True, exist_ok=True)
    logf = open(out / "log.txt", "a")
    t = timer()

    def log(*x):
        print(*x, flush=True)
        print(*x, file=logf, flush=True)

    # demos on quiet small cases, rewards as PPO sees them (shaped). teacher "rule": the rule of thumb;
    # teacher "exact" (#2, 28 Nov): the exact optimum's action sequence for that case, replayed.
    env = PlannerEnv(**TRAIN_KW)
    O, M, A, G = [], [], [], []
    for ep in range(n_demo):
        dseed = seed * 100_000 + ep
        plan = None
        if teacher == "exact":
            _, plan, _ = solve(PlannerEnv(**EVAL_KW), prof(dseed), seed=dseed)
        obs, _ = env.reset(seed=dseed, options={"profile": prof(dseed)} if teacher == "exact" else None)
        rs, done, k = [], False, 0
        while not done:
            a = list(plan[k]) if plan is not None else rule_of_thumb(env)
            k += 1
            O.append(obs); M.append(env.action_masks()); A.append(a)
            obs, r, done, _, _ = env.step(a)
            rs.append(r)
        g, back = 0.0, []
        for r in reversed(rs):
            g = r + 0.999 * g
            back.append(g)
        G.extend(reversed(back))
    demos = (np.array(O, np.float32), np.array(M, bool), np.array(A, np.int64), np.array(G, np.float32))
    model = new_model(n_envs=4, seed=seed, env_kw=TRAIN_KW, lr=lr_schedule(), n_steps=576, ent=ent)
    behaviour_clone(model, demos, epochs=20, log=log)
    log(f"seed {seed}: bc done, teacher {teacher}, {n_demo} demos ({t()})")
    best, curve, done_steps = -np.inf, [], 0

    def check(tag):
        nonlocal best
        r = evaluate({"ppo": as_policy(model), "rule": rule_of_thumb}, VAL)
        d, lo, hi = paired_ci([x["reward"] for x in r["ppo"]], [x["reward"] for x in r["rule"]])
        curve.append(dict(tag=tag, diff=d, lo=lo, hi=hi))
        (out / "curve.json").write_text(json.dumps(curve, indent=1))
        mark = ""
        if d > best:
            best, mark = d, "  <- best, saved"
            model.save(out / "best.zip")
        log(f"[{tag}] PPO - rule: {d:,.0f} [{lo:,.0f}, {hi:,.0f}] ({t()}){mark}")

    check("after bc")
    while done_steps < steps:
        n = min(every, steps - done_steps)
        model.learn(n, reset_num_timesteps=False)
        done_steps += n
        check(f"ppo {done_steps:,}")
    model.save(out / "last.zip")


def score(seeds, tag="", test_seed0=3_000_000):
    global TEST
    TEST = range(test_seed0, test_seed0 + 100)
    from sahara_planner.train import as_policy, load_model
    pols = dict(BASELINES)
    for s in seeds:
        pols[f"ppo_s{s}"] = as_policy(load_model(ROOT / "results" / f"small{tag}_s{s}" / "best.zip"))
    rows = []
    for s in TEST:
        p = prof(s)
        best, _, e = solve(PlannerEnv(**EVAL_KW), p, seed=s)
        row = dict(seed=s, exact=best, exact_short=e.totals["shortfall_months"])
        for k, f in pols.items():
            r = run_policy(PlannerEnv(**EVAL_KW), f, s, p)
            row[k], row[k + "_short"] = r["reward"], r["shortfall_months"]
            assert r["reward"] <= best + 1e-3, (k, s, r["reward"], best)   # nothing may beat the optimum
        rows.append(row)
    (ROOT / "results" / f"small_vs_exact{tag}.json").write_text(json.dumps(rows, indent=1))
    ex = np.array([r["exact"] for r in rows])
    gap = ex - np.array([r["do_nothing"] for r in rows])
    use = gap >= 1000
    L = [f"{len(rows)} fresh small cases (seeds {TEST.start:,}+); {use.sum()} where the optimum beats doing nothing by Rs 1,000+",
         f"{'policy':14s} {'mean regret':>12s} {'median':>8s} {'p90':>8s} {'within 5%':>10s} {'Rs below optimum':>17s} {'short mo':>9s}"]
    regs = {}
    for k in ["exact", *pols]:
        v = ex if k == "exact" else np.array([r[k] for r in rows])
        reg = (ex - v)[use] / gap[use]
        regs[k] = reg.mean()
        sh = np.mean([r["exact_short" if k == "exact" else k + "_short"] for r in rows])
        L.append(f"{k:14s} {reg.mean():>11.1%} {np.median(reg):>8.1%} {np.percentile(reg, 90):>8.1%} "
                 f"{np.mean(reg <= 0.05):>10.0%} {np.mean(ex - v):>17,.0f} {sh:>9.2f}")
    p = [regs[f"ppo_s{s}"] for s in seeds]
    L.append(f"\nPPO mean regret over {len(p)} seeds: {np.mean(p):.1%} +- {np.std(p, ddof=1) if len(p) > 1 else 0:.1%} "
             f"(bar: under 5% -> {'PASS' if np.mean(p) < 0.05 else 'FAIL'}); rule of thumb {regs['rule_of_thumb']:.1%}")
    text = "\n".join(L)
    print(text)
    (ROOT / "results" / f"small_vs_exact{tag}.txt").write_text(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["train", "score"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--steps", type=int, default=500_000)
    ap.add_argument("--every", type=int, default=100_000)
    ap.add_argument("--ent", type=float, default=0.003)
    ap.add_argument("--tag", default="")
    ap.add_argument("--teacher", choices=["rule", "exact"], default="rule")
    ap.add_argument("--demos", type=int, default=2000)
    ap.add_argument("--test-seed0", type=int, default=3_000_000)
    a = ap.parse_args()
    train(a.seed, a.steps, a.every, a.ent, a.tag, a.teacher, a.demos) if a.cmd == "train" else score(a.seeds, a.tag, a.test_seed0)
