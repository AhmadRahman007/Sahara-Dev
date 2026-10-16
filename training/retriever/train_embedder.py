"""
Stage 1: fine-tune the law search model (a bi-encoder) on the generated questions.

    python train_embedder.py --base BAAI/bge-base-en-v1.5 --out models/sahara-bge-base
    python train_embedder.py --base BAAI/bge-small-en-v1.5 --out models/sahara-bge-small

Steps:
  1. Hard negatives: the base model searches all 6,078 chunks for every training question; from its top
     --mine-top results, --negatives chunks that are NOT right are kept (never the right chunk, its duplicates, or
     another chunk of the same section, which might also be a right answer).
  2. Training: (question, right chunk, hard negative) with CachedMultipleNegativesRankingLoss (InfoNCE with
     in-batch negatives; GradCache lets a batch of 128 fit on a T4). No duplicate chunks in a batch.
  3. After every epoch the model searches the whole database for each validation question; the epoch with the
     best MRR@10 is kept. The test sets are never used here.
  4. Saved with its query prompt, so evaluation and DRAG prefix questions exactly as in training.

Writes <out>/ (the model) and <out>/training_log.json (settings, data sizes, validation scores before and after).
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np

from common import DATA, doc_text, load_corpus, model_prompts, read_jsonl, section_key


def mine_negatives(model, q_prompt: str, d_prompt: str, rows: list[dict], corpus: list[dict], ids: list[str],
                   doc_emb: np.ndarray, top: int, n_neg: int, batch_size: int) -> list[list[str]]:
    """For each training row: up to n_neg chunk ids the model ranks high that are not right answers."""
    section = {c["id"]: section_key(c["meta"], c["id"]) for c in corpus}
    q_emb = model.encode([q_prompt + r["question"] for r in rows], batch_size=batch_size, normalize_embeddings=True,
                         convert_to_numpy=True, show_progress_bar=True)
    out = []
    for r, scores in zip(rows, chunked_scores(q_emb, doc_emb)):
        gold = set(r["gold_chunks"])
        gold_sections = {s for s in (section.get(g) for g in gold) if s}
        negs = []
        for i in np.argsort(-scores)[:top]:
            cid = ids[i]
            if cid in gold or (section.get(cid) and section[cid] in gold_sections):
                continue
            negs.append(cid)
            if len(negs) == n_neg:
                break
        out.append(negs)
    return out


def chunked_scores(q_emb: np.ndarray, doc_emb: np.ndarray, size: int = 512):
    for i in range(0, len(q_emb), size):
        yield from (q_emb[i:i + size] @ doc_emb.T)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="BAAI/bge-base-en-v1.5")
    ap.add_argument("--out", default="models/sahara-bge-base")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=128, help="questions per training step")
    ap.add_argument("--mini-batch", type=int, default=32, help="pieces the batch is computed in (GPU memory)")
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--warmup", type=float, default=0.1)
    ap.add_argument("--max-len", type=int, default=256)
    ap.add_argument("--negatives", type=int, default=1, help="hard negatives per question (0 = in-batch only)")
    ap.add_argument("--mine-top", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-train", type=int, help="use only this many training questions (quick tests)")
    ap.add_argument("--train-file", default="train.jsonl", help="training questions, in data/ (v2: train_all_v2.jsonl)")
    ap.add_argument("--no-val", action="store_true",
                    help="production run: train every epoch with no validation (the training file already holds the "
                         "validation questions); score the result with evaluate.py on the hand-written test")
    args = ap.parse_args()

    import torch
    from datasets import Dataset
    from sentence_transformers import (SentenceTransformer, SentenceTransformerTrainer,
                                       SentenceTransformerTrainingArguments, losses)
    from sentence_transformers.evaluation import InformationRetrievalEvaluator
    from sentence_transformers.training_args import BatchSamplers

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    cuda = torch.cuda.is_available()
    print(f"GPU: {torch.cuda.get_device_name(0) if cuda else 'none (CPU: only for tests, it is slow)'}")

    corpus = load_corpus()
    by_id = {c["id"]: c for c in corpus}
    ids = [c["id"] for c in corpus]
    texts = {c["id"]: doc_text(c) for c in corpus}
    train = read_jsonl(DATA / args.train_file)
    val = [] if args.no_val else read_jsonl(DATA / "val.jsonl")
    if args.max_train:
        random.shuffle(train)
        train = train[:args.max_train]
    print(f"{len(train)} training questions, {len(val)} validation questions, {len(corpus)} chunks")

    model = SentenceTransformer(args.base, trust_remote_code=True)
    model.max_seq_length = args.max_len
    q_prompt, d_prompt = model_prompts(model, args.base)
    print(f"query prompt: {q_prompt!r}  document prompt: {d_prompt!r}")

    def evaluator(name: str):
        return InformationRetrievalEvaluator(
            queries={f"v{i}": r["question"] for i, r in enumerate(val)},
            corpus={cid: texts[cid] for cid in ids},
            relevant_docs={f"v{i}": set(r["gold_chunks"]) for i, r in enumerate(val)},
            name=name, query_prompt=q_prompt or None, corpus_prompt=d_prompt or None,
            accuracy_at_k=[1, 5, 10], precision_recall_at_k=[1, 5, 10], mrr_at_k=[10], ndcg_at_k=[10],
            batch_size=128 if cuda else 32, show_progress_bar=False, write_csv=False)

    t0 = time.time()
    before = evaluator("val")(model) if val else {}
    if before:
        print("validation BEFORE training: " + ", ".join(f"{k.split('_', 1)[1]} {v:.3f}" for k, v in before.items()
                                                    if "mrr" in k or "recall@" in k))

    # 1. hard negatives
    negs: list[list[str]] = [[] for _ in train]
    if args.negatives:
        print("mining hard negatives with the base model ...")
        doc_emb = model.encode([d_prompt + texts[c] for c in ids], batch_size=128 if cuda else 32,
                               normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=True)
        negs = mine_negatives(model, q_prompt, d_prompt, train, corpus, ids, doc_emb, args.mine_top, args.negatives,
                              128 if cuda else 32)
    columns: dict[str, list[str]] = {"anchor": [r["question"] for r in train],
                                     "positive": [texts[r["chunk_id"]] for r in train]}
    for k in range(args.negatives):
        # a question with fewer negatives than asked repeats its hardest one (a column can't have gaps)
        columns[f"negative_{k + 1}"] = [texts[n[k] if len(n) > k else (n[0] if n else random.choice(ids))]
                                        for n in negs]
    dataset = Dataset.from_dict(columns)
    print(dataset)

    # 2. training
    loss = losses.CachedMultipleNegativesRankingLoss(model, mini_batch_size=args.mini_batch)
    out = Path(args.out)
    targs = SentenceTransformerTrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch,
        learning_rate=args.lr,
        warmup_steps=args.warmup,            # a float = share of the steps (Transformers v5)
        weight_decay=0.01,
        fp16=cuda,
        batch_sampler=BatchSamplers.NO_DUPLICATES,
        prompts={"anchor": q_prompt, "positive": d_prompt, **{f"negative_{k + 1}": d_prompt
                                                               for k in range(args.negatives)}},
        eval_strategy="epoch" if val else "no",
        save_strategy="epoch" if val else "no",         # production run: no checkpoints (nothing to choose from)
        save_total_limit=1,
        load_best_model_at_end=bool(val),
        metric_for_best_model="eval_val_cosine_mrr@10" if val else None,
        greater_is_better=True,
        logging_steps=10,
        report_to="none",
        seed=args.seed,
    )
    trainer = SentenceTransformerTrainer(model=model, args=targs, train_dataset=dataset, loss=loss,
                                         evaluator=evaluator("val") if val else None)
    trainer.train()

    # 3. the best epoch, scored again, saved with its prompts
    after = evaluator("val")(model) if val else {}
    if after:
        print("validation AFTER training:  " + ", ".join(f"{k.split('_', 1)[1]} {v:.3f}" for k, v in after.items()
                                                    if "mrr" in k or "recall@" in k))
    model.prompts = {"query": q_prompt, "document": d_prompt}
    model.save(str(out))
    log = {"base": args.base, "settings": vars(args), "train_questions": len(train), "val_questions": len(val),
           "corpus_chunks": len(corpus), "minutes": round((time.time() - t0) / 60, 1),
           "gpu": torch.cuda.get_device_name(0) if cuda else None,
           "val_before": {k: round(v, 4) for k, v in before.items()},
           "val_after": {k: round(v, 4) for k, v in after.items()},
           "history": [h for h in trainer.state.log_history]}
    (out / "training_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    import shutil
    shutil.rmtree(out / "checkpoints", ignore_errors=True)
    print(f"saved {out}  ({log['minutes']} min)")


if __name__ == "__main__":
    main()
