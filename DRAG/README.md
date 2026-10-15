# DRAG: SAHARA's tax-law library and its search

```
DRAG/
├── library/               THE LAW LIBRARY: everything about the law, in one place
│   ├── chroma_db/         the search database: 6,078 law chunks with their embeddings and tags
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
│   ├── retriever.py       hybrid search: vectors + keywords, source boosts, recent-law slots, pinned tables
│   └── test_retriever.py
├── pipelines/             THE SCRIPTS THAT BUILT THE LIBRARY (run once; the app never runs them)
│   ├── PIPELINE.txt       every stage, what it reads and writes, how to run it  <- start here
│   ├── ordinance/  rules/  finance_act/  wht_card/  sros/    one pipeline per source
│   └── shared/            tagging, merging and loading, used by all sources
└── models/                the trained search models (not in git; copied from Google Drive)
```

## How the app uses it

`backend/law.py` → `search/retriever.py` → `library/chroma_db`. That is the only connection: the father agent
uses it to answer law questions, and John Days to attach the law to his findings. The database is found at
`DRAG/library/chroma_db` by default; `CHROMA_PATH` in `backend/.env` overrides it.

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
