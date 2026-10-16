# DRAG: SAHARA's tax-law library and its search

```
DRAG/
├── library/               THE LAW LIBRARY: everything about the law, in one place
│   ├── chroma_db/         the original search database: 6,078 law chunks, embedded with nomic-embed-text
│   ├── chroma_db_sahara/  the same chunks embedded with SAHARA's own model (built by search/build_index.py; not in git)
│   └── processed/         everything the pipelines produced
│       ├── manifest.json        the source documents (versions, dates, file names)
│       ├── pages/               raw text of every page (804 Ordinance, 946 Rules)
│       ├── pages_cleaned/       the same pages after cleaning
│       ├── sources/             raw text of the Finance Act amendments, WHT rate card, First Schedule
│       ├── parsed/              Ordinance and Rules as structured chunks (after LLM parsing)
│       ├── tagged/              Ordinance and Rules with their tags (after LLM tagging)
│       ├── finance_act/         Finance Act 2026: items, parsed, prepared, tagged
│       ├── wht/                 Withholding Tax Rate Card: items, parsed, tagged
│       ├── sros/                the 17 SROs of 2026: chunks, tagged
│       ├── tables/              tax tables as CSV (salaried, non-salaried / AOP, company, super tax, WHT)
│       ├── all_tagged_chunks.json   all sources merged: what was loaded into the database
│       └── *_report.json, *.txt     run reports and page-selection records
├── search/                THE SEARCH THE APP USES
│   ├── retriever.py       hybrid search: vectors + keywords, source boosts, recent-law slots, pinned tables,
│   │                      then SAHARA's reranker
│   ├── build_index.py     builds library/chroma_db_sahara with the trained search model (run once)
│   └── test_retriever.py
├── pipelines/             THE SCRIPTS THAT BUILT THE LIBRARY (run once; the app never runs them)
│   ├── PIPELINE.txt       every stage, what it reads and writes, how to run it  <- start here
│   ├── ordinance/  rules/  finance_act/  wht_card/  sros/    one pipeline per source
│   └── shared/            tagging, merging and loading, used by all sources
└── models/                the trained search models (not in git; copied from Google Drive)
```

## How the app uses it

`backend/law.py` → `search/retriever.py` → the database. That is the only connection: the father agent uses it to
answer law questions, and John Days to attach the law to his findings.

**With SAHARA's own models** (the default once set up, no Ollama):
1. Copy the trained models into `DRAG/models/` (`sahara-bge-base`, `sahara-reranker`; from Google Drive).
2. Build the database once: `cd DRAG/search` then `python build_index.py` (a few minutes) →
   `library/chroma_db_sahara`, which records the model that built it.
3. The search then uses it automatically: questions are embedded with `sahara-bge-base`, the best 20 chunks are
   re-scored by `sahara-reranker`, and the top 5 go to the answer model. `SAHARA_RERANK=0` switches the reranker off.

**Version 2** (trained on all the data, see `training/README.md` step 4): copy `sahara-bge-base-v2` and
`sahara-reranker-v2` into `DRAG/models/`, then `python build_index.py --model sahara-bge-base-v2 --force`. The
database records both models, so the search picks the matching reranker. `python build_index.py --force` goes back
to version 1.

Without `library/chroma_db_sahara`, the original `library/chroma_db` is used (nomic-embed-text through Ollama).
`CHROMA_PATH` in `backend/.env` picks a database explicitly.

```bash
cd DRAG/search
pip install -r requirements.txt
python -m pytest -q                                   # search tests (no database or Ollama needed)
python retriever.py query "Is my medical allowance taxable?" --text   # needs Ollama + nomic-embed-text
```

## How the library was built

See `pipelines/PIPELINE.txt`: PDF → page text → LLM parsing (Qwen 2.5 3B, Gemini fallback) → LLM tagging →
section repair → merge → embedding into Chroma. The PDF-to-text script is not in the repository (its output is);
the file explains exactly what each stage does.

## Removed in the restructure

- `agents/`: the old standalone law chatbot from before the father agent (`/chat` server, orchestrator, salaried /
  business / freelancer agents, a basic slab calculator, Gemini answer model). The app never called it; the father
  agent and `tax-Calculations/` replaced it. It is in git history (commit before the restructure) if ever needed.
  The one function the app used from it, `section_label()`, now lives in `search/retriever.py`.
- `chroma_db_backup_20261009_135835/`: an older copy of the database from the same day; unused.
