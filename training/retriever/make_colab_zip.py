"""
Pack the code and data for Colab into one zip (sahara_retriever.zip, next to this file).

    python make_colab_zip.py          # v1: the experiment (train / val / test split)
    python make_colab_zip.py --v2     # v2: the production models -> sahara_retriever_v2.zip (adds train_all_v2.jsonl)

Checks that the training data is there first (run split_synthetic.py before this). Paths inside the zip use
forward slashes, so Colab (Linux) unpacks it correctly; PowerShell's Compress-Archive may not.
"""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEED = ["data/corpus.jsonl", "data/train.jsonl", "data/val.jsonl", "data/test_synthetic.jsonl",
        "data/test_handwritten.jsonl"]
CODE = ["common.py", "evaluate.py", "train_embedder.py", "train_reranker.py", "split_synthetic.py",
        "build_handwritten_test.py", "gen_questions.py"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v2", action="store_true", help="the production zip, with data/train_all_v2.jsonl")
    args = ap.parse_args()
    need = NEED + (["data/train_all_v2.jsonl"] if args.v2 else [])
    missing = [p for p in need + CODE if not (HERE / p).exists()]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing) + "\nRun gen_questions.py and split_synthetic.py first"
                       + (" (with --v2)." if args.v2 else "."))
    counts = {p: sum(1 for _ in (HERE / p).open(encoding="utf-8")) for p in need}
    if counts["data/train.jsonl"] < 1000:
        raise SystemExit(f"Only {counts['data/train.jsonl']} training questions: is the generation finished?")
    if args.v2:
        if counts["data/train_all_v2.jsonl"] <= sum(counts[f"data/{f}.jsonl"] for f in ("train", "val", "test_synthetic")):
            print("NOTE: train_all_v2.jsonl has no extra questions: were the --mode roman_urdu / short runs done, "
                  "and split_synthetic.py --v2 run after them?")
    out = HERE / ("sahara_retriever_v2.zip" if args.v2 else "sahara_retriever.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in need + CODE:
            z.write(HERE / p, f"retriever/{p}")
        for r in sorted((HERE / "results").glob("*.json")):          # the laptop baseline (drag, vector, bm25)
            z.write(r, f"retriever/results/{r.name}")
    for p, n in counts.items():
        print(f"  {p}: {n}")
    print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB): upload it in the Colab notebook")


if __name__ == "__main__":
    main()
