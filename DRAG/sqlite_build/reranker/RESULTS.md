# Reranker experiment — results and limits (28 Nov 2026)

**Decision: the reranker stays off.** Retrieval stays exact lookup → concept table → BM25 (`lookup.retrieve`),
which passes 51/51. The trained reranker passed the no-regression rule but did not beat that pipeline,
and the case that motivated it was fixed more simply in the concept table.

## What was tried

| Item | Value |
|---|---|
| Model | `cross-encoder/ms-marco-MiniLM-L6-v2` (23M parameters), fine-tuned locally; no API calls |
| Candidates it reorders | concept hits + BM25 top 30 (`lookup.candidates`); exact references never reach it |
| Passage it reads | provision id, the two nearest headings (e.g. Part > section), first 160 words; max 256 tokens |
| Final score | `alpha * reranker + (1 - alpha) * today's order`, both scaled 0–1 per question |
| Training data | `reranker/build_data.py`, from sahara.db only: 2,218 queries (466 English concept, 350 Roman Urdu concept templates, 1,402 section headings), 15,427 pairs, hard negatives from the candidate pool, never the same section family |
| Kept out of training | the 51 signed questions, and 16 generated queries that overlapped them by more than 60% of their words |
| Hardware | Quadro T1000 (4 GB), fp16; training 58 min (most of it the dev check every 100 steps) |

## Results

Dev set = 298 generated queries for 65 sections held out of training (10%, fixed seed).

| | Dev MRR@10 | Dev nDCG@10 |
|---|---|---|
| Before training | 0.603 | 0.650 |
| After training | 0.856 | 0.871 |

The 51 signed retrieval questions (30 salaried, 21 business). 45 go through the reranker; 6 are exact references.
Candidate recall was 45/45: the right provision was always somewhere in the pool.

| System | Top-3 | MRR | Breaks (pass today, fail here) |
|---|---|---|---|
| Today (`lookup.retrieve`) | 51/51 | **0.958** | — |
| Untrained, alpha 0.3 | 43/51 | 0.770 | 8 |
| Untrained, alpha 1.0 (model alone) | 34/51 | 0.657 | 17 |
| **Trained, alpha 0.3** | **51/51** | 0.908 | **0** |
| Trained, alpha 0.5 | 50/51 | 0.886 | 1 |
| Trained, alpha 1.0 (model alone) | 46/51 | 0.835 | 5 |

"Tax deducted on payment for supplies" (expected s.153):

| System | Top 3 |
|---|---|
| Today, before the concept fix | s.149, s.168, s.153 |
| Untrained, every alpha | s.153(3) first |
| Trained, every alpha | s.149 first, s.153 second |
| Today, after the concept fix (run 104) | **s.153** |

Latency per reranked question (30 candidates): untrained 1.5 s on CPU, 0.40 s on the GPU; trained 0.66 s on the GPU.
The trained run used fp16 and shorter inputs and should have been faster; the difference is not explained.

## What the numbers show

1. Training worked on its own terms: dev MRR 0.60 → 0.86, and on the 51 questions breaks fell from 8 to 0.
2. It did not beat the hand-built pipeline: MRR 0.958 → 0.908. Nothing left the top 3, but some right answers
   moved from first to second or third. The plan's rule is "beat or match, and a tie keeps the current system".
3. Training taught the model the concept table's mistake. The table mapped "tax deducted" to s.149 and s.168.
   The untrained model put s.153(3) first; after training on concept-table queries, s.149 came first.
   A model trained on the knowledge base can only be as good as the knowledge base.

## What the numbers do not show (read before quoting any of them)

- **The 51 questions are not independent.** The team wrote them, mostly in the concept table's own words, and
  the training queries were generated from the same concept table. Removing 16 near-copies does not remove the
  shared vocabulary (the term "bonus" is in training; "is my bonus taxable" is in the 51). So 51/51 shows that
  nothing broke on questions like the training data. It does not show that the model generalises.
- **The dev set is generated, not asked.** It is template queries over held-out sections. A high dev score
  means the model fits our templates, not real users.
- **Alpha was looked at on the 51.** Four values were compared on the same questions used as the gate. Any alpha
  picked from that table is optimistic. A final alpha must come from a separate dev set.
- **The samples are small.** One question is 2 points of top-3. No significance test was run. One seed, one run:
  there is no estimate of how much a rerun would vary.
- **There is no held-out test set yet.** Questions from someone outside the team are the only fair measure, and
  they have not been collected.
- **The untrained rows used an earlier passage format** (one heading, 220 words). They were not re-run with the
  format the trained model used.
- **These results are from before the concept-table change (run 104).** The training data came from the old
  table. Both the data and the gate would need re-running before any new conclusion.
- **Recency was not tested by this gate.** The gate only checks which provision ids reach the top 3. See below.

## Recency: newer law must never be pushed below older text

The documented failure is a newer source (a Finance Act or SRO change) ending up below the older Ordinance or
Rules text it changes. In this design:

- The pool the reranker reorders holds **only in-force provisions** of the Ordinance, the Rules and in-force SROs.
  Omitted SROs (163, 332, 545, 546) and Finance Act text are never candidates
  (`tests/test_kb_api.py::test_candidate_pool_holds_only_law_in_force`).
- Finance Act and SRO changes are **not ranked**. They are attached to their provision (attached, not merged) and
  returned with it by kb_api, in-force first. Example: FA 2026 (44)(a)(i), the TY2027 salaried slabs, travels
  with clause (2): `future` for TY2026, `in_force` for TY2027 (`test_in_force_amendments_come_first`).
- A recency bug was found and fixed while checking this, in kb_api rather than the reranker. SRO amendments
  have an effective date but no effective tax year, and kb_api had labelled every one of them `future`. SRO 17
  (rule 81B, 8 Jan 2026) and SRO 879 (rule 80B, 20 May 2026) were shown as future and listed after the other
  changes. Now a dated amendment is in force for every tax year that has not ended before its date, and one
  with neither date nor year is `unknown`, never silently `future`.

What remains open, and must be closed before the reranker is ever switched on:

1. **The reranker reads old wording.** Its passage is the Ordinance text before amendments. A question phrased
   in a Finance Act's new words (e.g. "no surcharge for salaried individuals in 2027") is scored against the
   pre-amendment text. Fix: add each in-force amendment's new text for the tax year to the passage.
2. **No ordering test with a model in the loop.** Add a test that runs the reranker with deliberately hostile
   scores and checks the invariants still hold: only in-force provisions, amendments still attached and in-force
   first, and an in-force SRO never ranked below the Rules text it amends when both are returned.
3. **Recency questions in the gate.** Add questions whose answer depends on the newer source
   (TY2027 salaried slabs, the TY2027 surcharge, rule 80B after SRO 879) to the gate set.

## Concept-table change made with this experiment (run 104)

`checks/concepts_salaried.csv`: the salaried term "tax deducted" (→ s.149, s.168) also matched business
questions. It was replaced by salaried-only terms: "tax deducted by employer", "tax deducted from salary" and
"deducted from my salary" (each → s.149, s.168). Results:

- 51/51 still in the top 3 (run 104); 129 tests pass
- "tax deducted on payment for supplies" → s.153 first (via the business term "supplies")
- "tax deducted by employer", "tax deducted from my salary" → s.149, s.168 as before
- the bare phrase "tax deducted" now goes to BM25 (Third Schedule, s.160, s.158); "mera tax kat gaya" fails
  before and after (no Roman Urdu term for it)
- the business term "tax deducted on payments" never matches "payment" (singular): concept matching is literal

## Before the reranker could be switched on

- [ ] Re-run `build_data.py`, `train.py` and the gate on the current concept table
- [ ] Collect 60+ held-out questions written outside the team, labelled by Laiba; report on those
- [ ] Choose alpha on a dev set that is not the gate
- [ ] Close recency items 1–3 above
- [ ] Beat today on held-out top-3 and MRR, with 0 breaks on the 51 and latency at most 0.5 s
- [ ] Wire it into kb_api behind a switch that is off by default

## Reproduce (from DRAG/sqlite_build/, venv active, GPU)

```
python reranker/smoke_test.py                       # one query, untrained
python reranker/baseline.py --device cuda           # untrained, on the 51
python reranker/build_data.py                       # reranker/data/ (not committed)
python reranker/train.py                            # reranker/models/<name>/ (not committed)
python reranker/baseline.py --device cuda --model reranker/models/<name>/model
```
