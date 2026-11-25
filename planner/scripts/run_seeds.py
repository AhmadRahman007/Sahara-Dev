"""
Overnight queue: wait for seed 0 to finish, then train seeds 1-4 one after another, but only if seed 0 passed the
go/no-go rule fixed on 26 Nov 2026 before its result was known:

    continue only if seed 0's best validation gain over the rule of thumb is above Rs 0

Start it in a second PowerShell window while seed 0 is still training:

    python planner/scripts/run_seeds.py

The decision and each run's outcome are written to planner/results/queue_log.txt.
"""
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
LOG = RESULTS / "queue_log.txt"


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def best_gain(seed):
    curve = json.loads((RESULTS / f"run_s{seed}" / "curve.json").read_text())
    return max(c["diff"] for c in curve)


def main(first=1, last=4):
    RESULTS.mkdir(exist_ok=True)
    done0 = RESULTS / "run_s0" / "last.zip"
    log("waiting for seed 0 to finish ...")
    while not done0.exists():
        time.sleep(60)
    time.sleep(30)                         # let seed 0 finish writing its files
    g = best_gain(0)
    if g <= 0:
        log(f"STOP: seed 0 best validation gain is Rs {g:,.0f} (not above 0). Seeds 1-4 not started.")
        return
    log(f"GO: seed 0 best validation gain is Rs {g:,.0f}. Training seeds {first}-{last}.")
    for s in range(first, last + 1):
        if (RESULTS / f"run_s{s}" / "last.zip").exists():
            log(f"seed {s} already finished, skipping")
            continue
        log(f"seed {s}: started")
        code = subprocess.call([sys.executable, str(ROOT / "scripts" / "train.py"), "--seed", str(s)])
        if code != 0:
            log(f"seed {s}: FAILED with exit code {code}; stopping the queue")
            return
        log(f"seed {s}: finished, best validation gain Rs {best_gain(s):,.0f}")
    log("all seeds done. Next: python planner/scripts/score_test.py 0 1 2 3 4 (only once, together with Claude)")


if __name__ == "__main__":
    main()
