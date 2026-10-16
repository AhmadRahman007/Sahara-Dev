# Training: SAHARA's own models

Three models trained for SAHARA, each measured against what the app used before:

1. **Law search model** (`retriever/`): an embedding model fine-tuned on Pakistani tax law, replacing the
   general-purpose `nomic-embed-text` in DRAG.
2. **Message router** (`router/`): a classifier for the father agent (yes / no / law question / clarify / greeting /
   thanks / off topic / unclear, English and Roman Urdu), replacing the keyword rules. Trained, in the app, results
   in `router/README.md`: on unseen hand-written messages 88.9% handled correctly vs 44.4% for the rules, with no
   wrong answer recorded (rules: 5.6%).

3. **Orchestrator** (`orchestrator/`): which law agent answers a law question (salaried / business / freelancer /
   general), trained on the law questions with labels from their words and from the pipelines' tags (weak
   supervision). On 84 hand-labelled questions: 86.9% vs 63.1% for the original DRAG orchestrator's keyword rules.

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

Needs `pip install anthropic` and `ANTHROPIC_API_KEY=...` in `backend/.env` (only for generating this data: the app itself uses Gemini and never calls Claude).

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

## Step 3: train in Colab (about 1-1.5 hours on a free T4)

On the laptop, after `split_synthetic.py`:

```bash
cd training/retriever
python make_colab_zip.py          # -> sahara_retriever.zip (code + data + the laptop baseline results)
git add data results && git commit -m "Training data" && git push dev Prototype   # keep the data with the code
```

Then in Colab: File -> Upload notebook -> `training/retriever/colab/train_sahara_models.ipynb`;
Runtime -> Change runtime type -> **T4 GPU**; Runtime -> **Run all**; upload `sahara_retriever.zip` when asked.

The notebook (each step is saved to Google Drive `MyDrive/sahara/`; after a disconnect, Run all again and finished
steps are skipped):

| Step | What | Script |
|---|---|---|
| Baselines | bge-base and bge-small before training, on the same tests | `evaluate.py --system st:...` |
| Stage 1 | fine-tune bge-base (and bge-small): contrastive loss (CachedMultipleNegativesRankingLoss, batch 128) with one mined hard negative per question, 3 epochs, lr 2e-5, best epoch by validation MRR@10 | `train_embedder.py` |
| Stage 2 | fine-tune bge-reranker-base on the search model's top 20: right chunk = 1, its hardest wrong chunks = 0, binary cross-entropy, 2 epochs | `train_reranker.py` |
| Results | one table: BM25, nomic, DRAG today, each model before / after training, search + reranker | `evaluate.py --compare` |
| Download | `sahara_models.zip` (models + results), also kept in Drive | |

Both training scripts write `training_log.json` next to the model: settings, data sizes, validation scores
before and after, the loss curve.

**Tested before use:** every script and the whole notebook were run end to end on small stand-in models
(memorisation checks: search model validation MRR 0.006 -> 0.809, reranker beat the search model's order on the
same candidates), including a full rerun that skipped every finished step.

### Version 1 results (hand-written test, 60 questions, in the app on the laptop)

| System | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Section Recall@5 |
|---|---|---|---|---|---|
| DRAG before (nomic, hybrid) | 0.350 | 0.633 | 0.750 | 0.482 | 0.763 |
| **SAHARA v1 (bge-base fine-tuned + reranker fine-tuned)** | **0.617** | **0.867** | **0.917** | **0.709** | **0.915** |

On the held-out synthetic test (565 questions, sections never trained on): Recall@5 0.885, MRR@10 0.738.

## Step 4: version 2, the production models

Version 1 was the experiment: 20% of the law's sections were held out to prove the training generalises. Of its 8
misses on the hand-written test, 3 were sections held out of training, 2 were Roman Urdu, 1 was a short provision
that never got questions. Version 2 fixes exactly those:

- **more Roman Urdu:** 2 more Roman Urdu questions for each of the 1,229 chunks that matter to individuals
  (`--mode roman_urdu`, about $2);
- **short provisions:** questions for the 433 meaningful chunks under 120 characters that the first run filtered
  out (`--mode short`, about $0.5);
- **all the data:** trained on every question (train + validation + synthetic test, `data/train_all_v2.jsonl`)
  with the settings version 1 chose (3 epochs, 2 for the reranker), so no section of the law is left out.

Version 2 is scored on the hand-written test only (none of its questions are in any training data). It can't be
scored on the synthetic test: it has seen those sections. The v1 files and results are not changed.

```bash
cd training/retriever
python gen_questions.py --mode short --dry-run        # cost estimate (each mode has its own files and budget)
python gen_questions.py --mode short                  # ~5 min, stops at $0.70
python gen_questions.py --mode roman_urdu             # ~15 min, stops at $2.30 (resumable, like the main run)
python split_synthetic.py --v2                        # v1 files unchanged + data/train_all_v2.jsonl
python make_colab_zip.py --v2                         # -> sahara_retriever_v2.zip
git add data && git commit -m "v2 training data" && git push dev Prototype
```

Colab: upload `training/retriever/colab/train_sahara_models_v2.ipynb`, T4 GPU, Run all, upload
`sahara_retriever_v2.zip`. It trains `sahara-bge-base-v2` and `sahara-reranker-v2` on Colab's disk (no checkpoints;
each finished model is copied to Drive), scores them next to v1, and downloads `sahara_models_v2.zip`.

On the laptop: put both folders in `DRAG/models/` (next to v1), then

```bash
cd DRAG/search
python build_index.py --model sahara-bge-base-v2 --force   # the database records sahara-reranker-v2 with it
```

Going back to v1: `python build_index.py --force` (the v1 models stay in `DRAG/models/`).
