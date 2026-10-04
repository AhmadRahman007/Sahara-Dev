# SAHARA— AI Tax Assistant for Pakistan

SAHARA is a privacy-first, AI-powered tax assistant built for Pakistani taxpayers. It reads a user's payslip or income documents, validates the extracted data with the user, grounds its answers in the Income Tax Ordinance 2001 and related tax law via a RAG pipeline, computes a slab-tax estimate with deterministic code, and (in progress) helps draft an FBR filing. Documents and chat history are stored locally on the user's device rather than on a server.

This is a Final Year Project (FYP). Development is ongoing. See [Status](#status) for what is built, in progress, and planned.

## Why SAHARA

Filing taxes in Pakistan means navigating the Income Tax Ordinance 2001, its Rules, annual Finance Act amendments, and a stream of SROs, spread across multiple documents that rarely get consolidated in one place for an individual taxpayer. SAHARA's goal is to take a photo of a payslip and turn it into a clear, law-grounded answer about what is owed, what can be deducted, and how to file, without sending sensitive salary or CNIC data to a third-party server.

## Architecture at a glance

- **Frontend:** Next.js (App Router), Supabase for auth
- **Client-side storage:** IndexedDB. Documents, structured data, and chat history stay on-device
- **OCR:** Tesseract.js, running in-browser
- **LLM and embeddings:** Ollama, self-hosted (chat model configurable, default `qwen2.5:3b`; embeddings `nomic-embed-text`)
- **Knowledge base:** Python pipeline (`DRAG/`) that parses, tags, embeds and loads the tax law into ChromaDB
- **Agent service:** Python FastAPI service (`DRAG/agents/`) that routes each question to a specialist agent, retrieves law, computes tax, and returns a cited answer

```
Next.js chat UI  ->  /api/chat  ->  FastAPI agent service (127.0.0.1:8000)
                                      |
                                      +-- Orchestrator (rule-based routing)
                                      |     +-- Salaried agent
                                      |     +-- Freelancer agent
                                      |     +-- Business agent
                                      |
                                      +-- Calculators  (deterministic slab tax)
                                      +-- Retriever    (vector + keyword search over ChromaDB)
                                      +-- Ollama       (explains the law from retrieved sources)
```

```
sahara-tax-ai/
├── docs/                  Project documentation (SRS, SDS, scope doc, pitch deck)
├── DRAG/
│   ├── agents/            Agent service: orchestrator, specialist agents, retriever,
│   │                      calculators, API server, tests
│   ├── parse_*.py         Page extraction and parsing (Ordinance, Rules, Finance Act, WHT card)
│   ├── tagger_agent.py    Applicability tagging
│   ├── merge_tagged_sources.py, load_chroma.py    Merge and embed into ChromaDB
│   ├── tools/             Finance Act / WHT preparation helpers
│   ├── source_docs2026-08/   Source PDFs (not part of the build output)
│   ├── processed/         Parsed and tagged output, audit reports, slab tables (CSV)
│   └── chroma_db/         Generated vector store (not committed)
└── sahara-frontend/       Next.js frontend
    ├── lib/               Supabase client, IndexedDB helpers (docs + chat)
    └── app/
        ├── auth/          Login / signup
        └── dashboard/
            ├── chat/      Chatbot UI
            ├── upload/    OCR upload + processing
            └── documents/ Editable OCR validation form
```

## How the agent service works

**Routing.** The orchestrator uses plain rules, not an LLM, because small local models are unreliable at routing. Filer-type keywords in the question come first (for example "freelance", "my shop", "my salary"), then the filer types in the user's profile, then a salaried default. At most two specialists run per question. If two give the same answer it is shown once, otherwise the sections are merged with renumbered citations.

**Two answer paths.**

1. **Calculation questions** ("How much tax do I pay?") are answered by code. The calculator produces the figure and the step-by-step working, and cites the slab table it used. No language model is involved, so the numbers cannot be garbled.
2. **Law questions** go through retrieval, then the model. The model only explains the law from numbered sources and must cite them. An answer that cites nothing is retried once and withheld if it still cites nothing, in which case the closest matching sections are returned instead.

**Calculators.** Slab tables are loaded from the First Schedule data and checked on startup: each row's fixed amount must equal the tax accumulated through the previous rows, which catches OCR digit errors. An individual is taxed on the salaried table when salary is at least 75% of total taxable income, and on the non-salaried individual/AOP table otherwise. The tax year follows the Pakistani July to June convention (October 2026 falls in tax year 2027).

**Retrieval.** Vector search over ChromaDB is combined with an in-memory keyword (BM25) search on the user's own words, because legal questions often depend on exact terms. Reranking prefers recent law (Finance Act, then SROs, then Rules, then the Ordinance), reserves slots for the best recent-law and keyword matches, pins known-critical tables, collapses split chunks, and carries `needs_verification` through to the response.

**Guardrails.** Every response includes `warnings`: calculation assumptions, things the calculator does not model, and sources flagged for verification. Salary on file must be gross, not net. If only net pay is available, no tax estimate is produced.

### Agent service files (`DRAG/agents/`)

| File | Purpose |
|---|---|
| `server.py` | FastAPI service (`/chat`, `/health`), bound to localhost |
| `orchestrator.py` | Routing and merging of specialist answers |
| `base_agent.py` | Shared pipeline: calculate, retrieve, prompt, cite |
| `salaried_agent.py`, `freelancer_agent.py`, `business_agent.py` | Specialists with their own prompts and retrieval wording |
| `income_calc.py` | Combines salary, business and other income into one tax estimate |
| `calculators.py` | Validated slab tables and tax arithmetic |
| `retriever.py` | Hybrid retrieval, reranking and pinned lookups. Also a CLI for inspecting results |
| `schemas.py` | The request/response contract with the frontend |
| `test_*.py` | Unit tests (run without Ollama or ChromaDB) |

## Status

**Built:**

- User authentication, session handling, protected routes (Supabase)
- Responsive landing, auth, and dashboard pages
- Document upload with Tesseract.js OCR, currently extracting name, ID, salary, pay period
- Human-in-the-loop validation form for correcting OCR output
- IndexedDB storage for documents, structured data, and chat history
- Knowledge base: Ordinance, Rules, Finance Act amendments, Withholding Tax Card and SROs parsed, tagged, embedded and loaded into ChromaDB (6,078 chunks), with load and retrieval audit reports
- Agent service: orchestrator, salaried, freelancer and business specialists, hybrid retriever, deterministic slab-tax calculators, local API, and unit tests

**In progress:**

- Connecting the chat UI to the agent service so answers show citations, warnings, and the step-by-step calculation
- End-to-end evaluation against a set of reference questions with answers checked against the law
- Capturing gross salary at upload (tax must be computed on gross, and OCR currently reads net pay)
- Retrieval quality on topics beyond slabs, such as credits and deductions

**Planned:**

- Broader OCR extraction schema (gross/net salary, allowances, deductions on slip, tax withheld, employer, CNIC, dates) and support for PDF/spreadsheet uploads, not just images
- Tax computation extensions: surcharge, credits, rebates, deductions, company rates, special regimes (for example small shopkeepers, export of services), computation reports, and a draft mapped to FBR's filing fields
- Full document/chat history view and encrypted export
- AES-256 encryption for all locally stored documents and chat data
- Guided Filing Assistant walking the user through IRIS using the generated draft
- Chrome extension to auto-populate (not auto-submit) IRIS filing fields from the draft

Explicitly out of scope for this build: Urdu bilingual voice/text interface, Whisper voice-to-text, RL-based tax optimization. These are noted as future work rather than FYP deliverables.

### Known limitations

- **Tax estimates are slab tax only.** Surcharge, credits, rebates and deductions are not applied. Estimates are not available for companies or trusts.
- **Tax year coverage.** The salaried table loaded is the Finance Act 2026 table, treated as applying from tax year 2027 (pending confirmation against the Act's commencement clause). Salaried estimates for earlier years are not loaded. The non-salaried table (Finance Act 2025) applies from tax year 2026.
- **Small local models.** The default chat model is small, so explanations of the law can be weak. Calculation answers do not depend on it.
- **Source quality.** Some scanned SRO tables are heavily OCR-garbled and are down-ranked in retrieval. Two draft SRO notifications were found in the vector store and are scheduled for removal.

## Knowledge base sources

The pipeline is built from five categories of source law, each tagged so retrieval can resolve conflicts when sources speak to the same question:

- Income Tax Ordinance 2001 (consolidated up to 31 July 2025)
- Income Tax Rules, 2002 (up to 24 November 2023)
- Finance Act 2026 (income tax amendments, including the First Schedule slabs)
- Withholding Tax Rate Card, tax year 2026
- Selected Income Tax SROs for 2026. Draft or proposed notifications are not intended to be part of the knowledge base

The Ordinance and Rules are parsed page by page, the Finance Act and Withholding Card as structured items, and SROs as single chunks. Each chunk is tagged with applicability metadata (entity type, income type, filer status, province, priority, whether it needs verification) before being embedded with `nomic-embed-text` and loaded into ChromaDB.

## Getting started

### Frontend

```bash
cd sahara-frontend
npm install
npm run dev
```

Requires a `.env.local` with Supabase project keys (see the file in the repo for expected variable names, not committed).

### Agent service

Requires [Ollama](https://ollama.com) running locally.

```bash
ollama pull qwen2.5:3b
ollama pull nomic-embed-text

cd DRAG/agents
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8000
```

Check `http://127.0.0.1:8000/health`, and try requests at `http://127.0.0.1:8000/docs`.

The service needs the vector store at `DRAG/chroma_db/`. It is not committed, so build it once from the tagged chunks:

```bash
cd DRAG
python load_chroma.py
```

Optional environment variables: `SAHARA_LLM` (chat model, for example `qwen2.5:7b`), `OLLAMA_URL`, `CHROMA_PATH`, `SAHARA_PORT`.

### Try it from the command line

```bash
cd DRAG/agents
python orchestrator.py "How much tax do I pay on my salary?" --salary 200000
python orchestrator.py "How much tax do I owe?" --types salaried freelancer --salary 150000 --business 800000
python retriever.py query "tax credit for charitable donations" --text
python -m pytest -q
```

## API

`POST /chat` takes a question plus only the figures the agents need:

```json
{
  "question": "How much tax do I pay on my salary?",
  "profile": { "filer_types": ["salaried"], "tax_year": 2027 },
  "salary_context": { "amount": 200000, "basis": "gross", "period": "monthly" },
  "business_income_annual": 0,
  "other_income_annual": 0,
  "history": []
}
```

The response contains `answer`, `citations` (with a `cited` flag, false for closest matches shown for reference), `calculations` (including the step-by-step working), `warnings` and `agent_used`. The full contract is in `DRAG/agents/schemas.py`. Invalid input returns 422, and an unreachable model returns 503.

## Privacy

Documents, extracted structured data, and chat history are stored client-side in IndexedDB, not on a remote server. The agent service runs on the user's own machine, listens on localhost only, and does not log request bodies. By design the request contract has no fields for name, employee ID or CNIC: only salary and income figures are sent. The tax law knowledge base is public legal text (Ordinance, Rules, Finance Act, SROs) and contains no user data.

## Project documentation

See `docs/` for the full Software Requirements Specification, Scope Document, and pitch materials.

## Disclaimer

SAHARA provides statutory guidance based on published tax law and does not constitute legal or professional tax advice. It does not incorporate case law or tribunal/court interpretations. Tax estimates are simplified and may omit credits, deductions and special regimes. Users should verify computations and filing drafts before submission, and consult a tax professional for complex situations.
