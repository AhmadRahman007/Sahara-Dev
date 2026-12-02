"""
Overnight queue: train several seeds one after another.

    python planner/scripts/run_seeds.py --tag v3 --steps 4000000    (seeds 0-4)

Seeds that already finished (last.zip exists) are skipped, so after a crash or shutdown just run it again;
a seed that was cut off halfway is restarted from scratch in a fresh folder. Progress: planner/results/queue_log_<tag>.txt.
"""
import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="v2")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--steps", type=int, default=3_000_000)
    a = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)
    log_path = RESULTS / f"queue_log_{a.tag}.txt"

    def log(msg):
        line = f"{datetime.now():%Y-%m-%d %H:%M} {msg}"
        print(line, flush=True)
        with open(log_path, "a") as f:
            f.write(line + "\n")

    for s in a.seeds:
        run = RESULTS / f"run_{a.tag}_s{s}"
        if (run / "last.zip").exists():
            log(f"seed {s} already finished, skipping")
            continue
        if run.exists():                                   # cut off halfway: keep it for the record, start fresh
            dest = run.with_name(run.name + f"_interrupted_{datetime.now():%Y%m%d%H%M}")
            shutil.move(str(run), str(dest))
            log(f"seed {s}: unfinished run moved to {dest.name}")
        log(f"seed {s}: started")
        code = subprocess.call([sys.executable, str(ROOT / "scripts" / "train.py"), "--seed", str(s), "--tag", a.tag,
                                "--steps", str(a.steps)])
        if code != 0:
            log(f"seed {s}: FAILED with exit code {code}; stopping")
            return
        best = max(c["diff"] for c in json.loads((run / "curve.json").read_text()))
        log(f"seed {s}: finished, best validation gain Rs {best:,.0f}")
    log(f"all seeds done. Next, once, with Claude: python planner/scripts/score_test.py --tag {a.tag} --test-seed0 4000000")


if __name__ == "__main__":
    main()
