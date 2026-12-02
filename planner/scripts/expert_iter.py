"""
Expert iteration (the AlphaZero recipe without the board game): make the planner learn from a teacher stronger
than itself, then let the improved planner make an even stronger teacher, and repeat.

Why: the v3 runs were warm-started by copying the rule of thumb (98.6% match), so PPO started as the rule and ended
level with it (test: +1,855 [-3,099, 6,802] vs rule+look+check). On the small cases, where the policy was instead
started from the exact optimum, it beat the rule by about Rs 30k per case. The teacher sets the ceiling.

Each round:
  1. teacher = the look-ahead search + cash check, with the CURRENT student playing the imagined future months
     (lookahead.py). The search tries every one-decision change each month and keeps the best in expectation, so
     it is stronger than the student it uses.
  2. play the teacher on fresh training profiles and record (input, allowed actions, teacher's action, return)
  3. the student copies all teacher data so far (DAgger-style: older rounds kept), plus its value head on returns
  4. score on validation seeds: student alone (one network call per month, milliseconds) and student + look-ahead,
     both against rule + look-ahead + check, the strongest baseline on the v3 test
Optional PPO fine-tuning at the end (--ppo-steps).

Seeds: training profiles 300,000+ (below the 900,000 validation seeds and the 1,000,000+ test seeds).
Test set for these models: 5,000,000+ (fresh; 1M, 2M and 4M are spent). Score once, after all rounds:
    python planner/scripts/score_test.py --tag exit --seeds 0 --test-seed0 5000000

Run on the laptop (all cores; about 30-40 minutes a round with the defaults on 12 cores):
    python planner/scripts/expert_iter.py --seed 0
Results: planner/results/run_exit_s0/ (log.txt, curve.json, round1.zip ..., best.zip)
Stop any time with Ctrl+C: every finished round is already saved. Rerunning continues from the last saved round.
"""
import argparse
import json
import os
import pickle
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_W = {}


# ---------------------------------------------------------------------------------------------- workers
def _init(student_path):
    import torch as th
    th.set_num_threads(1)
    from sahara_planner.train import load_model
    _W["model"] = load_model(student_path) if student_path else None


def _policy(name):
    from sahara_planner.baselines import BASELINES
    from sahara_planner.lookahead import with_lookahead
    from sahara_planner.shield import shielded
    from sahara_planner.train import as_policy
    base = as_policy(_W["model"]) if name.startswith("student") else BASELINES["rule_of_thumb"]
    if name.endswith("+look"):
        return shielded(with_lookahead(base, rollout_policy=shielded(base)))
    return base


def _demo(seed):
    """One training episode played by the teacher; the student's inputs and the teacher's choices."""
    from sahara_planner.sim import PlannerEnv
    from sahara_planner.train import GAMMA, TRAIN_ENV
    teacher = _policy("student+look")
    env = PlannerEnv(**TRAIN_ENV)
    obs, _ = env.reset(seed=seed)
    O, M, A, R, done = [], [], [], [], False
    while not done:
        mask = env.action_masks()
        a = teacher(env)
        O.append(obs); M.append(mask); A.append(a)
        obs, r, done, _, _ = env.step(a)
        R.append(r)
    g, G = 0.0, []
    for r in reversed(R):
        g = r + GAMMA * g
        G.append(g)
    return O, M, A, G[::-1]


def _score(task):
    from sahara_planner.baselines import run_policy
    from sahara_planner.sim import PlannerEnv
    name, seed = task
    return name, seed, run_policy(PlannerEnv(), _policy(name), seed)


# ---------------------------------------------------------------------------------------------- main
def main():
    import numpy as np
    import torch as th

    from sahara_planner.train import behaviour_clone, lr_schedule, new_model, paired_ci, timer

    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--start", default=None, help="student to start from (default: results/run_v3_s<seed>/best.zip)")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--demos", type=int, default=1200, help="teacher episodes per round")
    ap.add_argument("--val", type=int, default=240, help="validation profiles (900,000+)")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--ppo-steps", type=int, default=0, help="optional PPO fine-tuning after the last round")
    ap.add_argument("--procs", type=int, default=os.cpu_count())
    ap.add_argument("--tag", default="exit")
    a = ap.parse_args()
    th.set_num_threads(1)

    out = ROOT / "results" / f"run_{a.tag}_s{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    log_f = open(out / "log.txt", "a")
    t = timer()

    def log(*x):
        print(*x, flush=True)
        print(*x, file=log_f, flush=True)

    curve_f, data_f = out / "curve.json", out / "teacher_data.pkl"
    curve = json.loads(curve_f.read_text()) if curve_f.exists() else []
    done_rounds = len([c for c in curve if c["round"] > 0])
    student = out / f"round{done_rounds}.zip" if done_rounds else Path(a.start or ROOT / "results" / f"run_v3_s{a.seed}" / "best.zip")
    log(f"seed {a.seed}: start from {student}, rounds {done_rounds + 1}..{a.rounds}, {a.demos} demos a round, "
        f"{a.val} validation profiles, {a.procs} processes")

    model = new_model(n_envs=1, seed=a.seed, lr=lr_schedule())
    from sahara_planner.train import load_model
    model.policy.load_state_dict(load_model(student).policy.state_dict())
    model.save(out / "round0.zip")
    val = list(range(900_000, 900_000 + a.val))

    # the baseline to beat, scored once
    base_f = out / "baseline_val.json"
    if base_f.exists():
        base = json.loads(base_f.read_text())
    else:
        with Pool(a.procs, initializer=_init, initargs=(None,)) as pool:
            res = sorted(pool.imap_unordered(_score, [("rule+look", s) for s in val], chunksize=2), key=lambda r: r[1])
        base = [r[2] for r in res]
        base_f.write_text(json.dumps(base))
        log(f"rule + look-ahead + check on validation: reward {np.mean([x['reward'] for x in base]):,.0f}, "
            f"short mo {np.mean([x['shortfall_months'] for x in base]):.2f} ({t()})")

    def score(path, r):
        with Pool(a.procs, initializer=_init, initargs=(str(path),)) as pool:
            tasks = [(n, s) for n in ("student+look", "student") for s in val]
            res = list(pool.imap_unordered(_score, tasks, chunksize=2))
        row = {"round": r}
        for n in ("student", "student+look"):
            mine = [x[2] for x in sorted((x for x in res if x[0] == n), key=lambda x: x[1])]
            d, lo, hi = paired_ci([x["reward"] for x in mine], [x["reward"] for x in base])
            row[n] = dict(diff=d, lo=lo, hi=hi, short=float(np.mean([x["shortfall_months"] for x in mine])),
                          tax=float(np.mean([x["tax"] for x in mine])))
            log(f"  [round {r}] {n:13s} vs rule+look+check: {d:>9,.0f} [{lo:>9,.0f}, {hi:>9,.0f}]  "
                f"short mo {row[n]['short']:.2f} vs {np.mean([x['shortfall_months'] for x in base]):.2f}")
        return row

    if not curve:
        curve.append(score(out / "round0.zip", 0))
        curve_f.write_text(json.dumps(curve, indent=1))
        log(f"round 0 scored ({t()})")

    data = pickle.loads(data_f.read_bytes()) if data_f.exists() else ([], [], [], [])
    for r in range(done_rounds + 1, a.rounds + 1):
        seeds = list(range(300_000 + a.seed * 20_000 + r * 2_000, 300_000 + a.seed * 20_000 + r * 2_000 + a.demos))
        assert a.demos <= 2_000 and seeds[-1] < 900_000
        with Pool(a.procs, initializer=_init, initargs=(str(out / f"round{r - 1}.zip"),)) as pool:
            for i, (O, M, A, G) in enumerate(pool.imap_unordered(_demo, seeds, chunksize=2)):
                for k, x in enumerate((O, M, A, G)):
                    data[k].extend(x)
                if (i + 1) % 200 == 0:
                    log(f"  round {r}: {i + 1}/{a.demos} teacher episodes ({t()})")
        data_f.write_bytes(pickle.dumps(data))
        arrays = (np.array(data[0], np.float32), np.array(data[1], bool), np.array(data[2], np.int64),
                  np.array(data[3], np.float32))
        log(f"round {r}: copying the teacher, {len(arrays[0]):,} decisions from all rounds so far ({t()})")
        behaviour_clone(model, arrays, epochs=a.epochs, lr=3e-4, log=log)
        model.save(out / f"round{r}.zip")
        curve.append(score(out / f"round{r}.zip", r))
        curve_f.write_text(json.dumps(curve, indent=1))
        log(f"round {r} done ({t()})")

    if a.ppo_steps:
        from sahara_planner.train import TRAIN_ENV  # noqa: F401  (new_model uses it)
        ft = new_model(n_envs=min(6, a.procs), seed=a.seed, lr=lr_schedule(3e-5, 3e-6), parallel=True)
        ft.policy.load_state_dict(model.policy.state_dict())
        ft.learn(a.ppo_steps)
        ft.save(out / "ppo_ft.zip")
        curve.append({**score(out / "ppo_ft.zip", a.rounds + 1), "ppo_finetune": a.ppo_steps})
        curve_f.write_text(json.dumps(curve, indent=1))

    # best = the student ALONE that does best (the fast one); its look-ahead score is in the log beside it
    best = max(curve, key=lambda c: c["student"]["diff"])
    src = out / ("ppo_ft.zip" if best.get("ppo_finetune") else f"round{best['round']}.zip")
    (out / "best.zip").write_bytes(src.read_bytes())
    log(f"best: {src.name}, student alone vs rule+look+check {best['student']['diff']:,.0f} "
        f"[{best['student']['lo']:,.0f}, {best['student']['hi']:,.0f}]; with look-ahead "
        f"{best['student+look']['diff']:,.0f}. Next, once: python planner/scripts/score_test.py --tag {a.tag} "
        f"--seeds {a.seed} --test-seed0 5000000  ({t()})")


if __name__ == "__main__":   # needed on Windows for the worker processes
    main()
