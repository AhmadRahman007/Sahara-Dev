# SAHARA — AI Tax Assistant for Pakistan

SAHARA is a privacy-first tax assistant for Pakistani salaried taxpayers. It walks the user through their
return in a conversation, reads their documents in the browser, answers tax-law questions from the Income
Tax Ordinance with citations, and calculates the tax, refund or payable, and wealth-statement balance with
deterministic code. Tax year 2026 (1 July 2025 – 30 June 2026).

This is a Final Year Project (FYP). Development is ongoing.

## Folders

```
sahara-tax-ai/
├── frontend/           Next.js app: login, dashboard, the filing chat, document reading (all in the browser)
├── backend/            The single API endpoint, POST /message: runs the filing conversation
├── tax-Calculations/   The tax engine: form checks, income tax, refund / payable, wealth statement
├── DRAG/               The tax-law library and search (Ordinance, Rules, Finance Act, WHT card, SROs)
└── pyrightconfig.json  Python type-checker settings for backend, tax-Calculations and DRAG
```

Each part has one job:

| Part | Job | Uses AI? |
|---|---|---|
| `frontend/` | Screens. Reads documents in the browser; only answers and figures leave the device. | No |
| `backend/` | Decides what each message is: an answer (keep collecting), a question (search the law), or the filled board (check and calculate). | Rules today; Claude API next |
| `tax-Calculations/` | Every number: taxable income, slabs, surcharge, credits, tax paid, refund or payable, wealth gap. | Never |
| `DRAG/` | Finds the sections of the law that answer a question. | Search embeddings only |

## How a filing works

```
Login -> Dashboard -> "Start Filing" -> Chat page
                                          │  every message
                                          ▼
                     frontend /api/message ──► backend POST /message
                                                  │
                     answer to a question  ───────┤──► record it, ask the next question
                     question about tax law ──────┤──► DRAG law search, then back to the pending question
                     all questions answered ──────┤──► open the board (documents + fields to fill)
                     board submitted ─────────────┘──► tax-Calculations: check → confirm → calculate
```

The conversation state travels with every message (the frontend keeps it with the conversation in the
browser), so the backend stores nothing about the user.

## frontend/

Next.js (App Router), Supabase for login.

| Path | What it is |
|---|---|
| `app/page.tsx`, `app/auth/`, `app/privacy/` | Landing page, login / signup, privacy policy |
| `app/dashboard/page.tsx` | Dashboard; **Start Filing** opens the chat |
| `app/dashboard/chat/` | The filing conversation (talks to `/api/message`) |
| `app/dashboard/intake/` | Document checklist pages (reading documents in the browser); to be reworked into the board |
| `app/api/message/route.ts` | Forwards messages to the backend (`BACKEND_API_URL`) |
| `lib/agent/types.ts` | The `/message` contract (keep in step with `backend/`) |
| `lib/chatDB.ts` | Conversations and their state, stored in the browser (IndexedDB) |
| `lib/intake/` | Checklist config, document text reading (PDF text / OCR / spreadsheets) and field parsers |
| `scripts/copy-ocr-assets.mjs` | Copies the OCR engine into `public/` after `npm install` |

```bash
cd frontend
npm install
npm run dev            # http://localhost:3000
```

`.env.local` (not committed):
```
NEXT_PUBLIC_SUPABASE_URL=...
NEXT_PUBLIC_SUPABASE_ANON_KEY=...
BACKEND_API_URL=http://127.0.0.1:8000     # optional, this is the default
```

## backend/

One endpoint for the whole conversation.

| File | What it is |
|---|---|
| `main.py` | FastAPI app: `POST /message`, `GET /health` |
| `conversation.py` | The decision: answer → intake, question → law, all answered → board, board → calculator. `RuleDecider` today; the Claude API plugs in as another decider |
| `law.py` | DRAG law search (closest sections with excerpts) |
| `test_message.py` | Tests (no DRAG or Ollama needed) |

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
python -m pytest -q
```

`POST /message` takes `{ "kind": "chat" | "form", "text": "...", "form": {...}, "state": {...} }` and returns
`{ route, reply, question, state, law, board, result, handoff_reason }`, where `route` is one of
`intake`, `law`, `board`, `confirm`, `calculator`, `handoff`. Start a conversation with empty text and `state: {}`.

For the law search to work, DRAG needs its database and Ollama (see below). Without them the conversation
still works and law questions reply that the search is unavailable.

## tax-Calculations/

Pure Python, no AI. Every rule is taken from the Income Tax Ordinance as amended up to 31 July 2025.

| File | What it is |
|---|---|
| `tables.py` | TY2026 slabs (and TY2023–2025 for arrears), surcharge, caps and rates, with their sections |
| `calculator.py` | Income tax: employers, exemptions, deductions, credits, other income, advance taxes, arrears, refund / payable, hand-offs |
| `wealth.py` | Wealth statement under the IRIS headings (assets, liabilities, 15 expense heads; the "Donation, Zakat, tax" head is computed, never typed) and the reconciliation: the gap and what to check (never adjusts figures) |
| `form.py` | The form contract: unanswered ≠ zero, required fields, contradictions, warnings, confirm summary, `run()` |
| `golden_form.json` | The reference person as a filled form (refund Rs 47,185; wealth balances at Rs 7,913,500) |
| `examples.py` | Worked examples: `python examples.py` |
| `test_*.py` | 147 tests: `python -m pytest -q` |

## DRAG/

The tax-law library. Left as it was, except that the local Ollama chat model was removed from `agents/`
(the Claude API replaces it); Ollama is still used for search embeddings (`nomic-embed-text`).

| Path | What it is |
|---|---|
| `parse_*.py`, `tagger_agent.py`, `merge_tagged_sources.py`, `load_chroma.py`, `tools/` | Pipeline that turns the law PDFs into tagged, searchable chunks |
| `processed/` | The parsed law (pages, tagged chunks, tables, audit reports) |
| `chroma_db_backup_*/` | The search database (6,078 chunks) |
| `agents/retriever.py` | Hybrid search (vectors + keywords), reranking, pinned sections; used by `backend/law.py` |
| `agents/` (other files) | The older question-answering agents and their `/chat` server, now with no built-in model |

To run the law search: install [Ollama](https://ollama.com), `ollama pull nomic-embed-text`, and point
`CHROMA_PATH` at a filled database, e.g. `DRAG/chroma_db_backup_20261009_142106`
(or rebuild `DRAG/chroma_db` with `python load_chroma.py` while Ollama is running).
The parse scripts' optional Gemini step needs `pip install google-genai` and `GEMINI_API_KEY`.

## Knowledge base sources

- Income Tax Ordinance 2001 (consolidated up to 31 July 2025) — the TY2026 law
- Income Tax Rules, 2002
- Finance Act 2026 (amendments that apply from TY2027)
- Withholding Tax Rate Card (Finance Act 2025)
- Selected Income Tax SROs for 2026

## Privacy

Documents are read in the browser; original files are never uploaded or stored. Conversations, figures and
extracted text stay in the browser (IndexedDB). The backend keeps no user data: the conversation state is
sent with each message. Request bodies are never logged, and the API contract has no fields for name or CNIC.

## Disclaimer

SAHARA provides statutory guidance based on published tax law and does not constitute legal or professional
tax advice. Users should verify computations before filing and consult a tax professional for complex situations.
