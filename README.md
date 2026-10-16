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
├── backend/            The single API endpoint, POST /message, and the father agent that routes every message
├── tax-Calculations/   The tax engine: form checks, income tax, refund / payable, wealth statement
├── DRAG/               The tax-law library (library/), its search (search/) and the pipelines that built it (pipelines/)
├── training/           SAHARA's trained models: law search + reranker, message router, orchestrator (training/README.md)
├── e2e/                End-to-end tests: four people, real documents, the real chat in a browser
└── pyrightconfig.json  Python type-checker settings for backend, tax-Calculations, e2e and DRAG
```

Each part has one job:

| Part | Job | Uses AI? |
|---|---|---|
| `frontend/` | Screens. Reads documents in the browser; only answers and figures leave the device. | No |
| `backend/` | The father agent: decides what each message is (an answer, a law question, small talk, or the filled board) and sends it to the right place; the orchestrator sends law questions to the salaried, business or freelancer agent. | SAHARA's trained classifiers decide (no LLM); Gemini only writes law answers from the sections found |
| `tax-Calculations/` | Every number: taxable income, slabs, surcharge, credits, tax paid, refund or payable, wealth gap. | Never |
| `DRAG/` | Finds the sections of the law that answer a question. | SAHARA's trained search model and reranker |

## How a filing works

```
Login -> Dashboard -> "File my tax return"          -> Sahara, the filing assistant (the filing chat)
                  -> "Balance my wealth statement" -> Nisaab, the wealth statement advisor
                  -> "Ask about the tax law"       -> Vakil, the tax-law assistant (remembers the conversation)
                                          │  every message
                                          ▼
                     frontend /api/message ──► backend POST /message
                                                  │
                                            father agent (backend/agent.py)
                     answer to a question  ───────┤──► record it, ask the next question
                     question about the question ─┤──► orchestrator picks the law agent ──► DRAG law search
                     on screen ("what is an       │    (SAHARA's search model + reranker), with that question as
                     arrear?")                    │    context ──► Gemini answers from the sections ──► back to it
                     any other tax-law question ──┤──► "Ask Vakil" button: opens Vakil with the question (same
                                                  │    pipeline, plus the conversation's memory); filing stays put
                     small talk ──────────────────┤──► short reply, back to the question
                     all questions answered ──────┤──► the board opens in the chat (documents + fields to fill)
                     "Check my board" ────────────┤──► tax-Calculations checks it; what's missing is marked on the board
                     everything filled in ────────┤──► summary to confirm in the chat
                     "Confirm and calculate" ─────┘──► refund / payable, the wealth statement check, and the
                                                       IRIS filing draft (what to enter on each IRIS screen,
                                                       documents to keep), downloadable
```

The conversation state travels with every message (the frontend keeps it with the conversation in the
browser), so the backend stores nothing about the user.

## frontend/

Next.js (App Router), Supabase for login.

| Path | What it is |
|---|---|
| `app/page.tsx`, `app/auth/`, `app/privacy/` | Landing page, login / signup, privacy policy |
| `app/dashboard/page.tsx` | Dashboard: **File my tax return** (Sahara), **Balance my wealth statement** (Nisaab), **Ask about the tax law** (Vakil) |
| `app/dashboard/vakil/` | Vakil, the tax-law assistant: questions and scenarios answered from the law with sources; follow-ups use the conversation; kept in this browser |
| `app/dashboard/wealth/` | Nisaab: upload all bank statements, explain the highlighted transactions, see the gap and the legal fixes, "Use in my return" |
| `lib/wealth/` | Reading every transaction from a statement and sorting it (`transactions.ts`); Nisaab's workspace in the browser (`store.ts`) |
| `app/dashboard/chat/` | The filing conversation (talks to `/api/message`): question cards, law sources, confirm and result cards |
| `app/dashboard/chat/board/` | The board shown inside the chat: sections from the yes / no answers (`spec.ts`), fields, document reading in the browser (`readDoc.ts`) |
| `app/dashboard/intake/` | The older document checklist pages (replaced by the board in the chat) |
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
| `main.py` | FastAPI app: `POST /message`, `GET /health` (shows which brain is running) |
| `agent.py` | The father agent: every message comes here and is sent to the intake, the law search, the board / calculator, Nisaab or Vakil |
| `vakil.py` | Vakil, the tax-law assistant (`kind = "vakil"`): router → orchestrator → law agent → DRAG → Gemini, with the last few questions and answers as context (follow-ups are searched with the previous question) |
| `advisor.py` | Nisaab, the wealth statement advisor (`kind = "wealth"`): the check from tax-Calculations, the law from DRAG, the explanation from the AI |
| `router.py` | Decides what each chat message is (answer, law question, small talk, unclear): SAHARA's trained classifier, or the keyword rules if its file is missing (`SAHARA_ROUTER=rules` forces them). Never an LLM |
| `orchestrator.py` | **The orchestrator and the three law agents**: a trained classifier (`models/sahara-orchestrator.json`, trained in `training/orchestrator/`) sends each law question to the salaried, business, freelancer or general agent; each searches DRAG showing only the law tagged for its taxpayer, and the answer model writes for that taxpayer |
| `classifier.py` | **SAHARA's trained message classifier** (8 kinds, English + Roman Urdu; trained in `training/router/`, model in `models/sahara-router.json`, runs without scikit-learn), several answers in one message, safety checks before recording an answer |
| `try_router.py` | Type messages in the terminal and see what the router decides, with the classifier's probabilities |
| `brains.py` | `SaharaBrain`: routing by `router.py`, law answers and Nisaab's explanations by Gemini (`GEMINI_API_KEY`; without it the sections are shown). Busy Gemini (503): retries, then backup Gemini models. Strips CNIC, phone, e-mail, IBAN and account numbers before anything goes to Gemini. `RuleBrain`: the keyword rules (fallback and baseline) |
| `ask.py` | Ask a law question from the terminal: `python ask.py "Is my medical allowance taxable?"` |
| `intake.py` | The yes / no questions and their order |
| `law.py` | DRAG law search through the chosen law agent (closest sections with excerpts) |
| `models/` | The router's and the orchestrator's trained models (small JSON files, in git) |
| `test_*.py` | Tests: the conversation, the router, the orchestrator (no database, model download or API key needed) |

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
python -m pytest -q
```

For written law answers, copy `.env.example` to `.env` in `backend/` and put your Gemini key in it:
`GEMINI_API_KEY=...`. Restart the server; `GET /health` then shows `"brain": "sahara-router+gemini"`. Keys never
go in the code or the chat. Gemini never routes messages and never calculates: it only writes the answer from
the law sections DRAG found (and Nisaab's explanations from his check). Gemini's free tier may use what it's
sent to improve Google's products, so test it with made-up figures.

`POST /message` takes `{ "kind": "chat" | "form" | "wealth" | "vakil", "text": "...", "form": {...}, "state": {...} }` and returns
`{ route, reply, question, state, law, board, result, handoff_reason }`, where `route` is one of
`intake`, `law`, `chat`, `board`, `confirm`, `calculator`, `handoff`, `wealth`, `vakil` (a filing-chat reply may carry
`vakil: {question}`: the question to open in Vakil). Nisaab's messages use
`{ "kind": "wealth", "text": "...", "wealth": {accounts, assets, liabilities, totals, review, telecom_tax, electricity_tax}, "state": {} }`. Start a conversation with empty text and `state: {}`.

For the law search to work, DRAG needs SAHARA's search models and the database built with them (see DRAG/
below). Without them the conversation still works and law questions reply that the search is unavailable.

## tax-Calculations/

Pure Python, no AI. Every rule is taken from the Income Tax Ordinance as amended up to 31 July 2025.

| File | What it is |
|---|---|
| `tables.py` | TY2026 slabs (and TY2023–2025 for arrears), surcharge, caps and rates, with their sections |
| `calculator.py` | Income tax: employers, exemptions, deductions, credits, other income, advance taxes, arrears, refund / payable, hand-offs |
| `wealth.py` | Wealth statement under the IRIS headings (assets, liabilities, 15 expense heads; the "Donation, Zakat, tax" head is computed, never typed) and the reconciliation: the gap and what to check (never adjusts figures) |
| `wealth_check.py` | Nisaab's arithmetic: the wealth statement worked out from bank statements (money in / out), the gap, likely causes with the law sections, legal ways to pay less tax, and the handover to the return |
| `iris.py` | The IRIS filing draft: the figures for each IRIS screen (salary, property, allowances, credits, final and adjustable taxes, computation, wealth statement, reconciliation), the documents to keep (s.174: six years) and what to enter yourself |
| `form.py` | The form contract: unanswered ≠ zero, required fields, contradictions, warnings, confirm summary, `run()` |
| `golden_form.json` | The reference person as a filled form (refund Rs 47,185; wealth balances at Rs 7,913,500) |
| `examples.py` | Worked examples: `python examples.py` |
| `test_*.py` | 164 tests: `python -m pytest -q` |

## DRAG/

The tax-law library and its search. Details: `DRAG/README.md`; how the library was built: `DRAG/pipelines/PIPELINE.txt`.

| Path | What it is |
|---|---|
| `search/retriever.py` | The law search the app uses (through `backend/law.py`): SAHARA's search model, each law agent's tag filter (`search/audience.py`), SAHARA's reranker, pinned sections |
| `library/chroma_db_sahara/` | The search database built with SAHARA's model (`search/build_index.py`; not in git) |
| `library/chroma_db/` | The original database (6,078 chunks, nomic-embed-text): the source of the chunks, and the baseline |
| `library/processed/` | Everything the pipelines produced: page text, parsed and tagged chunks, tax tables, reports |
| `pipelines/` | The scripts that built the library, one folder per source (ordinance, rules, finance_act, wht_card, sros) plus `shared/` |
| `models/` | The trained search models (not in git; copied from Google Drive) |

To run the law search: copy the trained models into `DRAG/models/` (`sahara-bge-base-v2`, `sahara-reranker-v2`),
then `cd DRAG/search` and `python build_index.py --model sahara-bge-base-v2 --force` (a few minutes, once). The
app then uses `DRAG/library/chroma_db_sahara` automatically.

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
