"""Reranker step R0: does a small off-the-shelf cross-encoder run on this laptop, and what does it do with our
known weak query? Read-only; trains nothing; changes nothing.

Usage (from DRAG/sqlite_build/, venv active):
  python reranker/smoke_test.py
  python reranker/smoke_test.py --q "is my bonus taxable"

Candidates = concept hits + BM25 top 30 (the pool a reranker would reorder).
Each candidate is scored on its heading plus the first 220 words of its text (one passage; MaxP comes later).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import db  # noqa: E402
import lookup as L  # noqa: E402

MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"


def candidates(conn, q: str, k: int = 30) -> list[L.Hit]:
    out, seen = [], set()
    for h in L.concept(conn, q) + L.bm25(conn, q, k):
        if h.prov_id not in seen:
            seen.add(h.prov_id)
            out.append(h)
    return out


def passage(conn, prov_id: str) -> str:
    head, text = conn.execute("SELECT COALESCE(heading, ''), text FROM provision WHERE prov_id = ?",
                              (prov_id,)).fetchone()
    return f"{prov_id} {head}. {' '.join(text.split()[:220])}"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", default="tax deducted on payment for supplies")
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    a = ap.parse_args()

    t0 = time.perf_counter()
    from sentence_transformers import CrossEncoder
    model = CrossEncoder(MODEL, device="cpu")
    load_s = time.perf_counter() - t0

    conn = sqlite3.connect(f"file:{Path(a.db).as_posix()}?mode=ro", uri=True)
    cands = candidates(conn, a.q)
    pairs = [(a.q, passage(conn, h.prov_id)) for h in cands]
    t1 = time.perf_counter()
    scores = model.predict(pairs)
    score_ms = (time.perf_counter() - t1) * 1000

    today = [h.prov_id for h in L.retrieve(conn, a.q, 5)][:3]
    reranked = sorted(zip(cands, scores), key=lambda x: -x[1])
    print(f"query: {a.q}")
    print(f"today's top 3 (lookup.retrieve): {today}")
    print(f"candidates: {len(cands)} (concept {sum(h.via == 'concept' for h in cands)}, rest BM25)")
    print("zero-shot reranker top 5:")
    for h, s in reranked[:5]:
        print(f"  {s:7.3f}  {h.prov_id:22s} {h.via:8s} {h.heading or ''}")
    print(f"model load {load_s:.1f} s; scoring {len(pairs)} candidates {score_ms:.0f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
