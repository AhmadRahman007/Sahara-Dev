# Training: SAHARA's own models

Two models trained for SAHARA, each measured against what the app uses today:

1. **Law search model** (`retriever/`): an embedding model fine-tuned on Pakistani tax law, replacing the
   general-purpose `nomic-embed-text` in DRAG.
2. **Message router** (`router/`): a classifier for the father agent (yes / no / law question / small talk /
   unclear, English and Roman Urdu), replacing the keyword rules.

## Step 1: the baseline (how DRAG searches today)

The test set is `retriever/data/test_handwritten.jsonl`: 60 questions a salaried user would ask (7 in Roman Urdu),
each with the chunks of the law database that answer it. Rebuild it with `python build_handwritten_test.py`
after editing the questions there.

On your laptop, with Ollama running and `nomic-embed-text` pulled:

```bash
git checkout Prototype && git pull
pip install chromadb requests
cd training/retriever
python evaluate.py --system drag      # DRAG exactly as the app runs it: vectors + keywords + reranking
python evaluate.py --system vector    # nomic-embed-text vectors alone
python evaluate.py --system bm25      # keywords alone (no model)
python evaluate.py --compare          # one table of all results
```

Results are saved in `retriever/results/`. Commit and push them so they stay with the code.
The database is opened from a temporary copy, so the files in `DRAG/` are never changed.

**Metrics:** Recall@k is the share of questions with a right chunk (or section) in the top k; the app shows the
top 5. MRR@10 is the average of 1 / rank of the first right answer.

### Baseline so far

| System | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Section Recall@5 |
|---|---|---|---|---|---|
| Keywords only (BM25) | 0.233 | 0.500 | 0.567 | 0.351 | 0.661 |
| nomic-embed-text vectors only | 0.400 | 0.650 | 0.733 | 0.499 | 0.746 |
| **DRAG today (hybrid, as the app runs)** | **0.350** | **0.633** | **0.750** | **0.482** | **0.763** |

## Step 2: training data (questions for every law chunk)

`gen_questions.py` sends the 4,049 useful chunks (no amendment footnotes, fragments, garbled text or duplicates)
to Claude Sonnet 5.5 in batches of 10. For each chunk it writes 2-3 questions a taxpayer would ask: a plain one,
a concrete situation, and one in Roman Urdu when the chunk matters to individuals. Estimated cost: about $5
(it stops at `--budget`, default $7). Only public law text is sent.

Needs `pip install anthropic` and `ANTHROPIC_API_KEY=...` in `backend/.env`.

```bash
cd training/retriever
python gen_questions.py --dry-run        # what it will send, and the cost estimate
python gen_questions.py --trial 20       # trial across all sources: prints the questions + projected full cost
python gen_questions.py                  # everything (resumable: run again to continue or retry)
python split_synthetic.py                # clean + split by section: data/train.jsonl, val.jsonl, test_synthetic.jsonl
python evaluate.py --system drag --name drag   # re-run the baseline: now also on the synthetic test set
```

Free alternative: `--provider gemini --workers 1` (needs `GEMINI_API_KEY`; slower, rate limited).

**Split:** by section, 80 / 10 / 10. Every question about a section lands in the same split, so the synthetic test
set only contains law the model never trained on. Chunks without a section label are grouped with their
neighbours in the database.
