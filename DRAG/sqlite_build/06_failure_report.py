"""Failure report and regression guard for the retriever (diagnose before fixing).

For every question of the given measurement files: the expected sections, what came back, the rank of each expected
section within the first DEEP results, pass/fail at k (all-of), and a suggested bucket for each miss:
  A  an expected section is nowhere in the first DEEP: no concept row or trigger phrase (coverage gap)
  B  every expected section is within DEEP but not all within k: ranking problem
  C  an expected section is not in the database at all: retrieval cannot fix it (report it, no workaround)
  D  label wrong or ambiguous: a human decision; the tool never assigns it, the review column is for Laiba
OUT_OF_SCOPE rows pass only when grounded is false. The report also gives, for answerable rows, grounded against
whether retrieval found everything (the 2x2), and per-topic pass rates at k and at 3.

Regression guard for the gate (checks/retrieval_questions_*.csv):
  python 06_failure_report.py --snapshot reports/06_gate_before.json     # before a change
  python 06_failure_report.py --compare  reports/06_gate_before.json     # after: every gate question that got worse

Usage (from DRAG/sqlite_build/, production setup = dense on, the default):
  python 06_failure_report.py                                   # every checks/dev_english*.csv, signed rows only
  python 06_failure_report.py --allow-unchecked                 # include rows nobody has signed yet (provisional)
Writes reports/06_failure_report.{txt,json} (or --out), with the commit hash and the setup.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path

import db
import lookup as L

K = 5
DEEP = 50


def covers(hit_id: str, want: str) -> bool:
    return hit_id == want or hit_id.startswith(want + "/") or want.startswith(hit_id + "/")


def rank_of(ids: list[str], want: str) -> int | None:
    for i, h in enumerate(ids, start=1):
        if covers(h, want):
            return i
    return None


def bucket(want: list[str], ranks: dict[str, int | None], known: set[str], k: int) -> str | None:
    if any(w not in known for w in want):
        return "C"
    if all(r is not None and r <= k for r in ranks.values()):
        return None
    if all(r is not None for r in ranks.values()):
        return "B"
    return "A"


def commit_hash() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=db.HERE).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def gate_questions(checks: Path) -> list[dict]:
    out = []
    for f in sorted(checks.glob("retrieval_questions_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            out.append({"file": f.name, "question": r["question"].strip(),
                        "expect": [w.strip() for w in r["expect"].split(";") if w.strip()]})
    return out


def snapshot(conn, checks: Path, dense) -> dict:
    snap = {}
    for g in gate_questions(checks):
        ids = [h.prov_id for h in L.retrieve_law_sections(conn, g["question"], k=DEEP, dense=dense)]
        snap[g["question"]] = {"top5": ids[:5], "ranks": {w: rank_of(ids, w) for w in g["expect"]}}
    return snap


def compare(before: dict, now: dict) -> list[str]:
    worse = []
    for q, b in before.items():
        n = now.get(q)
        if n is None:
            continue
        for w, rb in b["ranks"].items():
            rn = n["ranks"].get(w)
            if rb is not None and (rn is None or rn > rb):
                worse.append(f"WORSE  {q!r}: {w} rank {rb} -> {rn}")
    return worse


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--csv", action="append", help="measurement file(s); default checks/dev_english.csv")
    ap.add_argument("--k", type=int, default=K)
    ap.add_argument("--allow-unchecked", action="store_true", help="include unsigned rows (marked provisional)")
    on = ap.add_mutually_exclusive_group()
    on.add_argument("--dense", dest="dense", action="store_const", const=True, default=None)
    on.add_argument("--no-dense", dest="dense", action="store_const", const=False)
    ap.add_argument("--snapshot", help="write the gate's top-5 and expected ranks to this file, then stop")
    ap.add_argument("--compare", help="compare the gate with this snapshot and list every question that got worse")
    ap.add_argument("--out", default=str(db.HERE / "reports" / "06_failure_report"))
    args = ap.parse_args()
    conn = db.connect(args.db)
    checks = db.HERE / "checks"
    dense_on = args.dense if args.dense is not None else os.environ.get("SAHARA_DENSE", "1").strip() != "0"
    setup = f"commit {commit_hash()}, dense {'on' if dense_on else 'off'}, k={args.k}"

    if args.snapshot:
        snap = snapshot(conn, checks, args.dense)
        Path(args.snapshot).parent.mkdir(parents=True, exist_ok=True)
        Path(args.snapshot).write_text(json.dumps({"setup": setup, "gate": snap}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
        print(f"snapshot of {len(snap)} gate questions ({setup}) -> {args.snapshot}")
        return 0
    if args.compare:
        before = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        worse = compare(before["gate"], snapshot(conn, checks, args.dense))
        print(f"before: {before['setup']}\nnow:    {setup}")
        print("\n".join(worse) if worse else "no gate question got worse")
        return 1 if worse else 0

    files = [Path(f) for f in args.csv] if args.csv else sorted(checks.glob("dev_english*.csv"))
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    results = []
    for f in files:
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            signed = bool((r.get("checked_by") or "").strip())
            if not signed and not args.allow_unchecked:
                continue
            q = r["question"].strip()
            want = [w.strip() for w in r["expect"].split(";") if w.strip()]
            hits = L.retrieve_law_sections(conn, q, k=DEEP, dense=args.dense)
            ids = [h.prov_id for h in hits]
            grounded = L.grounded(hits, conn, q)
            row = {"id": r["id"], "question": q, "expect": want, "topic": (r.get("topic") or "").strip() or "-",
                   "signed": signed, "grounded": grounded,
                   "top5": [f"{h.prov_id} ({h.via})" for h in hits[:5]]}
            if want == ["OUT_OF_SCOPE"]:
                row.update(passed=not grounded, bucket=None if not grounded else "grounded on unanswerable",
                           ranks={}, passed3=not grounded)
            else:
                ranks = {w: rank_of(ids, w) for w in want}
                row.update(ranks=ranks, passed=all(v is not None and v <= args.k for v in ranks.values()),
                           passed3=all(v is not None and v <= 3 for v in ranks.values()),
                           bucket=bucket(want, ranks, known, args.k))
            results.append(row)

    answerable = [r for r in results if r["expect"] != ["OUT_OF_SCOPE"]]
    unanswerable = [r for r in results if r["expect"] == ["OUT_OF_SCOPE"]]
    by_topic = defaultdict(list)
    for r in answerable:
        by_topic[r["topic"]].append(r)
    lines = [f"Failure report: {', '.join(f.name for f in files)}; {setup}"
             + ("; includes UNSIGNED rows (provisional)" if args.allow_unchecked else ""), ""]
    lines.append(f"{'topic':16} {'n':>3} {f'pass@{args.k}':>8} {'pass@3':>7}")
    for t, rs in sorted(by_topic.items()):
        lines.append(f"{t:16} {len(rs):>3} {sum(r['passed'] for r in rs):>4}/{len(rs):<3} "
                     f"{sum(r['passed3'] for r in rs):>3}/{len(rs):<3}")
    lines.append(f"{'all answerable':16} {len(answerable):>3} {sum(r['passed'] for r in answerable):>4}/{len(answerable):<3} "
                 f"{sum(r['passed3'] for r in answerable):>3}/{len(answerable):<3}")
    if unanswerable:
        lines.append(f"{'unanswerable':16} {len(unanswerable):>3} {sum(r['passed'] for r in unanswerable):>4}/"
                     f"{len(unanswerable):<3} (pass = not grounded)")
    g = {(f, gr): 0 for f in (True, False) for gr in (True, False)}
    for r in answerable:
        g[(r["passed"], r["grounded"])] += 1
    lines += ["", f"grounded vs retrieval (answerable, k={args.k}):",
              f"  found, grounded {g[(True, True)]}   found, not grounded {g[(True, False)]} (false alarm)",
              f"  missed, grounded {g[(False, True)]} (confident miss)   missed, not grounded {g[(False, False)]} (correct hedge)",
              f"  unanswerable grounded (misses): {sum(r['grounded'] for r in unanswerable)} of {len(unanswerable)}"]
    buckets = defaultdict(list)
    for r in results:
        if r["bucket"]:
            buckets[r["bucket"]].append(r["id"])
    lines += ["", "suggested buckets (D is for a human): " +
              "; ".join(f"{b}: {', '.join(v)}" for b, v in sorted(buckets.items())) if buckets else "", ""]
    for r in results:
        if r["passed"]:
            continue
        lines.append(f"MISS {r['id']} [{r['topic']}] {r['question']}{'' if r['signed'] else '  [unsigned]'}")
        lines.append(f"     bucket {r['bucket']}; grounded {r['grounded']}; expect {';'.join(r['expect'])}; "
                     f"ranks {r['ranks']}")
        lines.append(f"     top 5: {', '.join(r['top5'])}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"setup": setup, "results": results, "grounded_2x2":
                                                    {f"{k_[0]}/{k_[1]}": v for k_, v in g.items()}},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
