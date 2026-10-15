"""
Pack the code and data for Colab into one zip (sahara_retriever.zip, next to this file).

    python make_colab_zip.py

Checks that the training data is there first (run split_synthetic.py before this). Paths inside the zip use
forward slashes, so Colab (Linux) unpacks it correctly; PowerShell's Compress-Archive may not.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEED = ["data/corpus.jsonl", "data/train.jsonl", "data/val.jsonl", "data/test_synthetic.jsonl",
        "data/test_handwritten.jsonl"]
CODE = ["common.py", "evaluate.py", "train_embedder.py", "train_reranker.py", "split_synthetic.py",
        "build_handwritten_test.py", "gen_questions.py"]


def main() -> None:
    missing = [p for p in NEED + CODE if not (HERE / p).exists()]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing) + "\nRun gen_questions.py and split_synthetic.py first.")
    counts = {p: sum(1 for _ in (HERE / p).open(encoding="utf-8")) for p in NEED}
    if counts["data/train.jsonl"] < 1000:
        raise SystemExit(f"Only {counts['data/train.jsonl']} training questions: is the generation finished?")
    out = HERE / "sahara_retriever.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in NEED + CODE:
            z.write(HERE / p, f"retriever/{p}")
        for r in sorted((HERE / "results").glob("*.json")):          # the laptop baseline (drag, vector, bm25)
            z.write(r, f"retriever/results/{r.name}")
    for p, n in counts.items():
        print(f"  {p}: {n}")
    print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB): upload it in the Colab notebook")


if __name__ == "__main__":
    main()
