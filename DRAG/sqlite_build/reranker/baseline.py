"""Reranker step R1: before any training, how do today's retrieval and the untrained reranker do on the 51 signed
retrieval questions? Read-only. Trains nothing.

Usage (from DRAG/sqlite_build/, venv active):
  python reranker/baseline.py                  # CPU
  python reranker/baseline.py --device cuda    # the Quadro GPU, if torch has CUDA (see the message)
Writes reports/reranker_baseline.json and prints a table.

Systems compared (exact-reference questions skip the reranker in every system, as in the design):
  today        lookup.retrieve (what passes 51/51)
  alpha=0.3 / 0.5 / 0.7   fused: alpha * reranker + (1 - alpha) * today's candidate order
  reranker     the untrained reranker alone (alpha = 1)
A question passes when every expected provision is in the top 3 (a sub-provision counts for its parent),
the same rule as 03_check_retrieval.py.
NOTE: alpha is only explored here. The final alpha must be chosen on a dev set, not on these 51 questions.
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "reranker"))

import db  # noqa: E402
import lookup as L  # noqa: E402
import rerank as R  # noqa: E402

ALPHAS = [0.3, 0.5, 0.7, 1.0]


def covers(hit_id: str, want: str) -> bool:
    return hit_id == want or hit_id.startswith(want + "/")


def judge(ids: list[str], expect: list[str]) -> tuple[bool, float]:
    """(all expected in top 3, reciprocal rank of the first expected within top 10)"""
    ok = all(any(covers(i, w) for i in ids[:3]) for w in expect)
    rr = next((1 / (n + 1) for n, i in enumerate(ids[:10]) if any(covers(i, w) for w in expect)), 0.0)
    return ok, rr


def load_questions() -> list[dict]:
    qs = []
    for scope in ("salaried", "business"):
        with (HERE / "checks" / f"retrieval_questions_{scope}.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                qs.append({"scope": scope, "question": r["question"], "route": r["route"],
                           "expect": [w.strip() for w in r["expect"].split(";") if w.strip()]})
    return qs


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--k", type=int, default=30)
    ap.add_argument("--model", default=None, help="a trained model folder (reranker/models/<name>/model); default: the untrained base model")
    a = ap.parse_args()

    from sentence_transformers import CrossEncoder
    model = CrossEncoder(a.model or R.MODEL_NAME, device=a.device, max_length=R.MAX_LENGTH)
    if a.device == "cuda":
        model.model.half()               # half precision on the GPU: about twice as fast, same ranking
    conn = sqlite3.connect(f"file:{Path(a.db).as_posix()}?mode=ro", uri=True)
    model.predict([("warm up", "warm up")])

    systems = ["today"] + [f"alpha={x}" for x in ALPHAS]
    res = {s: [] for s in systems}
    times, recall = [], []
    for q in load_questions():
        today = [h.prov_id for h in L.retrieve(conn, q["question"], 5)]
        res["today"].append(judge(today, q["expect"]))
        if L.exact(conn, q["question"]):              # exact references never reach the reranker
            for x in ALPHAS:
                res[f"alpha={x}"].append(judge(today, q["expect"]))
            continue
        cands = L.candidates(conn, q["question"], a.k)
        t0 = time.perf_counter()
        scores = list(model.predict([(q["question"], R.passage(conn, h.prov_id)) for h in cands]))
        times.append((time.perf_counter() - t0) * 1000)
        for x in ALPHAS:
            fused = R.fuse(scores, x)
            ids = [h.prov_id for h, _ in sorted(zip(cands, fused), key=lambda p: -p[1])]
            res[f"alpha={x}"].append(judge(ids, q["expect"]))
        recall.append(all(any(covers(h.prov_id, w) for h in cands) for w in q["expect"]))

    qs = load_questions()
    out = {"model": a.model or R.MODEL_NAME, "device": a.device, "k": a.k, "questions": len(qs), "systems": {}, "latency_ms": {}}
    print(f"{'system':12s} {'top3':>6s} {'MRR':>6s}  breaks (passes today, fails here)")
    for s in systems:
        top3 = sum(ok for ok, _ in res[s])
        mrr = sum(rr for _, rr in res[s]) / len(res[s])
        breaks = [qs[i]["question"] for i, ((ok_t, _), (ok, _)) in enumerate(zip(res["today"], res[s]))
                  if ok_t and not ok]
        fixes = [qs[i]["question"] for i, ((ok_t, _), (ok, _)) in enumerate(zip(res["today"], res[s]))
                 if ok and not ok_t]
        out["systems"][s] = {"top3": top3, "mrr": round(mrr, 3), "breaks": breaks, "fixes": fixes}
        print(f"{s:12s} {top3:3d}/{len(qs)} {mrr:6.3f}  {len(breaks)}")
    out["candidate_recall"] = f"{sum(recall)}/{len(recall)}"
    print(f"candidate recall (expected provision anywhere in the pool): {out['candidate_recall']}")
    if times:
        out["latency_ms"] = {"mean": round(statistics.mean(times)), "p95": round(sorted(times)[int(len(times) * .95)]),
                             "max": round(max(times)), "queries_reranked": len(times)}
        print(f"latency per reranked query: mean {out['latency_ms']['mean']} ms, p95 {out['latency_ms']['p95']} ms "
              f"({len(times)} of {len(qs)} questions reranked; the rest are exact references)")
    # the known weak case, which is not one of the 51
    sup = "tax deducted on payment for supplies"
    cands = L.candidates(conn, sup, a.k)
    scores = list(model.predict([(sup, R.passage(conn, h.prov_id)) for h in cands]))
    out["supplies_query"] = {f"alpha={x}": [h.prov_id for h, _ in sorted(zip(cands, R.fuse(scores, x)),
                                                                        key=lambda p: -p[1])][:3] for x in ALPHAS}
    print("supplies query top 3:", json.dumps(out["supplies_query"]))
    (HERE / "reports").mkdir(exist_ok=True)
    (HERE / "reports" / ("reranker_baseline.json" if not a.model else f"reranker_gate_{Path(a.model).parent.name}.json")).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("written reports/reranker_baseline.json  (paste the table and the breaks list from it)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
