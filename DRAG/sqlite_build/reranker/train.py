"""Reranker step R2b: fine-tune the small cross-encoder on reranker/data (from build_data.py). Local only.

Usage (from DRAG/sqlite_build/, venv active, HF_HUB_OFFLINE=1 is fine: the base model is already cached):
  python reranker/train.py                     # GPU if available, else CPU
  python reranker/train.py --epochs 1          # quicker first try
Writes reranker/models/<name>/ (model + model_card.json). reranker/models/ is not committed (.gitignore).

Model selection uses ONLY the dev set built from the knowledge base. The 51 signed questions are never looked at
here; reranker/baseline.py --model <dir> tests the result against them afterwards, as the gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "reranker"))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from datasets import Dataset  # noqa: E402
from sentence_transformers.cross_encoder import (  # noqa: E402
    CrossEncoder, CrossEncoderTrainer, CrossEncoderTrainingArguments)
from sentence_transformers.cross_encoder.evaluation import CrossEncoderRerankingEvaluator  # noqa: E402
from sentence_transformers.cross_encoder.losses import BinaryCrossEntropyLoss  # noqa: E402

import rerank as R  # noqa: E402

SEED = 13


def read_jsonl(p: Path) -> list[dict]:
    with p.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(HERE / "reranker" / "data"))
    ap.add_argument("--out", default=None, help="default: reranker/models/minilm-<date>")
    ap.add_argument("--base", default=R.MODEL_NAME)
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch", type=int, default=32)
    a = ap.parse_args()

    random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
    cuda = torch.cuda.is_available()
    data = Path(a.data)
    out = Path(a.out or HERE / "reranker" / "models" / f"minilm-{datetime.now():%Y%m%d-%H%M}")

    train_rows = read_jsonl(data / "train.jsonl")
    dev_rows = read_jsonl(data / "dev.jsonl")
    train_ds = Dataset.from_dict({
        "query": [r["query"] for r in train_rows],
        "passage": [r["passage"] for r in train_rows],
        "label": [float(r["label"]) for r in train_rows],
    }).shuffle(seed=SEED)
    evaluator = CrossEncoderRerankingEvaluator(
        samples=[{"query": r["query"], "positive": r["positive"], "documents": r["documents"]} for r in dev_rows],
        at_k=10, always_rerank_positives=False, name="dev", batch_size=64)

    model = CrossEncoder(a.base, num_labels=1, max_length=R.MAX_LENGTH, device="cuda" if cuda else "cpu")
    n_pos = sum(r["label"] for r in train_rows)
    loss = BinaryCrossEntropyLoss(model, pos_weight=torch.tensor((len(train_rows) - n_pos) / max(1, n_pos)))

    before = evaluator(model)
    print("dev before training:", json.dumps({k: round(v, 4) for k, v in before.items()}))

    args = CrossEncoderTrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=a.epochs, per_device_train_batch_size=a.batch, learning_rate=a.lr,
        warmup_ratio=0.1, seed=SEED, fp16=cuda,
        eval_strategy="steps", eval_steps=100, save_strategy="steps", save_steps=100, save_total_limit=1,
        load_best_model_at_end=True, metric_for_best_model="eval_dev_ndcg@10", greater_is_better=True,
        logging_steps=50, report_to="none", dataloader_num_workers=0,
    )
    t0 = time.time()
    CrossEncoderTrainer(model=model, args=args, train_dataset=train_ds, loss=loss, evaluator=evaluator).train()
    minutes = (time.time() - t0) / 60
    after = evaluator(model)
    print("dev after training:", json.dumps({k: round(v, 4) for k, v in after.items()}))

    model.save_pretrained(str(out / "model"))
    card = {
        "name": out.name, "base_model": a.base, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "train_sha256": hashlib.sha256((data / "train.jsonl").read_bytes()).hexdigest(),
        "data_report": json.loads((data / "report.json").read_text(encoding="utf-8")),
        "settings": {"epochs": a.epochs, "lr": a.lr, "batch": a.batch, "max_length": R.MAX_LENGTH,
                     "passage_words": R.PASSAGE_WORDS, "seed": SEED, "fp16": cuda},
        "device": torch.cuda.get_device_name(0) if cuda else "cpu", "train_minutes": round(minutes, 1),
        "dev_before": before, "dev_after": after,
        "gate": "not yet run: python reranker/baseline.py --model " + str(out / "model"),
    }
    (out / "model_card.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    print(f"saved {out / 'model'}  ({minutes:.1f} min)")
    print(f"next: python reranker/baseline.py --device cuda --model \"{out / 'model'}\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
