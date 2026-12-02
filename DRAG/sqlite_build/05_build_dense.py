"""Stage 5: vectors for meaning-based search (dense.py). Run after the database is built; rerun after any rebuild.

Reads   provision (in force: sections, schedule parts / divisions / clauses, SROs)
Writes  dense_chunk (one float32 vector per passage piece), dense_meta (model, dimensions, settings, passage hash,
        piece count, build time), build_run
The model is downloaded once by sentence-transformers into its own cache (from Hugging Face) and then runs
locally; the law text is never sent anywhere. Same model + same database = same passages (passages_sha256).

Usage (from DRAG/sqlite_build/, venv active):
  python 05_build_dense.py                   # MODEL_NAME on the GPU if there is one
  python 05_build_dense.py --device cpu
  python 05_build_dense.py --model intfloat/multilingual-e5-base
"""

from __future__ import annotations

import argparse
import sys
import time

import numpy as np

import db
import dense as D

STAGE = "05_build_dense"


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--model", default=D.MODEL_NAME)
    ap.add_argument("--device", default=None, help="cuda / cpu (default: the GPU if there is one)")
    ap.add_argument("--words", type=int, default=D.CHUNK_WORDS)
    ap.add_argument("--overlap", type=int, default=D.OVERLAP)
    args = ap.parse_args()
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))

    items = D.passages(conn, args.words, args.overlap)
    sha = D.passages_sha256(items)
    print(f"{len(items)} passage pieces from {len({p for p, _, _ in items})} provisions; passages sha256 {sha[:12]}")
    t0 = time.time()
    try:
        encode = D.sentence_transformer_encoder(args.model, args.device)
        vecs = encode([t for _, _, t in items])
    except Exception as e:                       # e.g. the model is not downloaded and the Hub is unreachable
        db.finish_run(conn, run_id, "failed", {"error": f"{type(e).__name__}: {e}"[:500]})
        raise
    if vecs.shape[0] != len(items) or not np.all(np.isfinite(vecs)):
        db.finish_run(conn, run_id, "failed", {"error": "bad vectors"})
        print("05_build_dense: the model returned bad vectors", file=sys.stderr)
        return 1
    secs = time.time() - t0

    conn.executescript(D.SCHEMA)
    with conn:
        conn.execute("DELETE FROM dense_chunk")
        conn.execute("DELETE FROM dense_meta")
        conn.executemany("INSERT INTO dense_chunk (prov_id, chunk_no, vec) VALUES (?, ?, ?)",
                         [(p, i, v.astype(np.float32).tobytes()) for (p, i, _), v in zip(items, vecs)])
        meta = {"model": args.model, "dim": str(vecs.shape[1]), "chunk_words": str(args.words),
                "overlap": str(args.overlap), "pieces": str(len(items)), "passages_sha256": sha,
                "built_at": db.utc_now(), "build_run": str(run_id)}
        conn.executemany("INSERT INTO dense_meta (key, value) VALUES (?, ?)", meta.items())
    summary = {"pieces": len(items), "dim": int(vecs.shape[1]), "model": args.model, "seconds": round(secs, 1)}
    db.finish_run(conn, run_id, "passed", summary)
    print(f"05_build_dense: {len(items)} vectors of {vecs.shape[1]} dimensions with {args.model} in {secs:.0f} s")
    print("Measure:  python 05_eval_retrieval.py --split dev --dense    (and without --dense to compare)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
