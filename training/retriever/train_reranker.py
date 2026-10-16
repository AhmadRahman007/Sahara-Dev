"""
Stage 2: fine-tune the reranker (a cross-encoder) to fix the search model's mistakes.

    python train_reranker.py --retriever models/sahara-bge-base --out models/sahara-reranker

The fine-tuned search model (stage 1) finds its top --candidates chunks for every training question. The
reranker reads the question and each chunk TOGETHER and learns to score the right one 1 and the wrong ones 0:
    positive   the right chunk (always included, even if the search model missed it)
    negatives  up to --negatives of the search model's top candidates that are not right answers
               (never a duplicate of the right chunk or another chunk of the same section)
Loss: binary cross-entropy. After every epoch, validation questions are re-ranked over the search model's own
candidates (as in the app) and the epoch with the best MRR@10 is kept.

In the app: search model -> top 20 of 6,078 chunks -> reranker re-scores those 20 -> top 5 shown.
Writes <out>/ (the model) and <out>/training_log.json.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import time
from pathlib import Path

import numpy as np

from common import DATA, doc_text, load_corpus, model_prompts, read_jsonl, section_key


def retrieve(model, q_prompt: str, questions: list[str], doc_emb: np.ndarray, k: int, batch: int) -> list[list[int]]:
    q = model.encode([q_prompt + x for x in questions], batch_size=batch, normalize_embeddings=True,
                     convert_to_numpy=True, show_progress_bar=True)
    out = []
    for i in range(0, len(q), 512):
        s = q[i:i + 512] @ doc_emb.T
        out.extend(np.argsort(-s, axis=1)[:, :k].tolist())
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--retriever", default="models/sahara-bge-base", help="the fine-tuned search model (stage 1)")
    ap.add_argument("--base", default="BAAI/bge-reranker-base")
    ap.add_argument("--out", default="models/sahara-reranker")
    ap.add_argument("--candidates", type=int, default=20, help="chunks the search model hands to the reranker")
    ap.add_argument("--negatives", type=int, default=7, help="wrong chunks per question")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--warmup", type=float, default=0.1)
    ap.add_argument("--max-len", type=int, default=384)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-train", type=int, help="use only this many training questions (quick tests)")
    ap.add_argument("--train-file", default="train.jsonl", help="training questions, in data/ (v2: train_all_v2.jsonl)")
    ap.add_argument("--no-val", action="store_true",
                    help="production run: train every epoch with no validation (the training file already holds the "
                         "validation questions); score the result with evaluate.py on the hand-written test")
    args = ap.parse_args()

    import torch
    from datasets import Dataset
    from sentence_transformers import SentenceTransformer
    from sentence_transformers.cross_encoder import CrossEncoder, CrossEncoderTrainer, CrossEncoderTrainingArguments
    from sentence_transformers.cross_encoder.evaluation import CrossEncoderRerankingEvaluator
    from sentence_transformers.cross_encoder.losses import BinaryCrossEntropyLoss

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    cuda = torch.cuda.is_available()
    batch = 128 if cuda else 32
    print(f"GPU: {torch.cuda.get_device_name(0) if cuda else 'none (CPU: only for tests, it is slow)'}")

    corpus = load_corpus()
    ids = [c["id"] for c in corpus]
    texts = [doc_text(c) for c in corpus]
    section = [section_key(c["meta"], c["id"]) for c in corpus]
    pos_of = {cid: i for i, cid in enumerate(ids)}
    train = read_jsonl(DATA / args.train_file)
    val = [] if args.no_val else read_jsonl(DATA / "val.jsonl")
    if args.max_train:
        random.shuffle(train)
        train = train[:args.max_train]
    print(f"{len(train)} training questions, {len(val)} validation questions")

    # 1. the search model's candidates
    retriever = SentenceTransformer(args.retriever)
    q_prompt, d_prompt = model_prompts(retriever, args.retriever)
    doc_emb = retriever.encode([d_prompt + t for t in texts], batch_size=batch, normalize_embeddings=True,
                               convert_to_numpy=True, show_progress_bar=True)
    train_top = retrieve(retriever, q_prompt, [r["question"] for r in train], doc_emb, args.candidates, batch)
    val_top = retrieve(retriever, q_prompt, [r["question"] for r in val], doc_emb, args.candidates, batch) if val else []
    del retriever
    if cuda:
        torch.cuda.empty_cache()

    def wrong(r: dict, cand: list[int]) -> list[int]:
        gold = set(r["gold_chunks"])
        gold_secs = {section[pos_of[g]] for g in gold if g in pos_of and section[pos_of[g]]}
        return [i for i in cand if ids[i] not in gold and not (section[i] and section[i] in gold_secs)]

    found = sum(1 for r, cand in zip(train, train_top) if set(r["gold_chunks"]) & {ids[i] for i in cand})
    print(f"the search model has the right chunk in its top {args.candidates} for {found / len(train):.1%} "
          "of training questions")

    # 2. training pairs: (question, chunk, 1 or 0)
    q_col, d_col, y_col = [], [], []
    for r, cand in zip(train, train_top):
        q_col.append(r["question"]); d_col.append(texts[pos_of[r["chunk_id"]]]); y_col.append(1.0)
        for i in wrong(r, cand)[:args.negatives]:                    # the search model's hardest mistakes
            q_col.append(r["question"]); d_col.append(texts[i]); y_col.append(0.0)
    dataset = Dataset.from_dict({"query": q_col, "document": d_col, "label": y_col}).shuffle(seed=args.seed)
    print(dataset, f"positives {int(sum(y_col))}, negatives {len(y_col) - int(sum(y_col))}")

    # validation: re-rank the search model's own candidates (what the app will do)
    samples = []
    for r, cand in zip(val, val_top):
        gold = set(r["gold_chunks"])
        samples.append({"query": r["question"], "positive": [texts[pos_of[g]] for g in gold if g in pos_of],
                        "documents": [texts[i] for i in cand]})
    evaluator = CrossEncoderRerankingEvaluator(samples=samples, at_k=10, always_rerank_positives=False,
                                               name="val", batch_size=64, write_csv=False) if val else None

    model = CrossEncoder(args.base, num_labels=1, max_length=args.max_len)
    t0 = time.time()
    before = evaluator(model) if evaluator else {}
    if before:
        print("validation BEFORE training (search model order vs reranked): " +
          ", ".join(f"{k} {v:.3f}" for k, v in before.items() if "mrr" in k or "ndcg" in k))

    out = Path(args.out)
    targs = CrossEncoderTrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch,
        learning_rate=args.lr,
        warmup_steps=args.warmup,          # a float = share of the steps (Transformers v5)
        weight_decay=0.01,
        fp16=cuda,
        eval_strategy="epoch" if val else "no",
        save_strategy="epoch" if val else "no",         # production run: no checkpoints (nothing to choose from)
        save_total_limit=1,
        load_best_model_at_end=bool(val),
        metric_for_best_model="eval_val_mrr@10" if val else None,
        greater_is_better=True,
        logging_steps=20,
        report_to="none",
        seed=args.seed,
    )
    pos_weight = torch.tensor(float(args.negatives))   # balance 1 right : up to N wrong
    trainer = CrossEncoderTrainer(model=model, args=targs, train_dataset=dataset,
                                  loss=BinaryCrossEntropyLoss(model, pos_weight=pos_weight), evaluator=evaluator)
    trainer.train()

    after = evaluator(model) if evaluator else {}
    if after:
        print("validation AFTER training: " + ", ".join(f"{k} {v:.3f}" for k, v in after.items()
                                                     if "mrr" in k or "ndcg" in k))
    model.save(str(out))
    log = {"base": args.base, "retriever": args.retriever, "settings": vars(args), "train_questions": len(train),
           "pairs": len(y_col), "retriever_found_in_top": round(found / len(train), 4),
           "minutes": round((time.time() - t0) / 60, 1), "gpu": torch.cuda.get_device_name(0) if cuda else None,
           "val_before": {k: round(v, 4) for k, v in before.items()},
           "val_after": {k: round(v, 4) for k, v in after.items()},
           "history": trainer.state.log_history}
    (out / "training_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    shutil.rmtree(out / "checkpoints", ignore_errors=True)
    print(f"saved {out}  ({log['minutes']} min)")


if __name__ == "__main__":
    main()
