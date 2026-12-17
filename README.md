# SAHARA: AI-Powered Tax Consultant for Pakistan

SAHARA helps salaried people in Pakistan file their income tax return, balance their wealth statement, understand the tax law and plan their savings. It reads their documents, calculates the tax with deterministic code, explains the law from the actual text of the Ordinance, and prepares the return for FBR's IRIS portal. A Chrome extension then fills the return in for them.

Final Year Project, BS Artificial Intelligence, COMSATS University Islamabad (2026).
Team: Muhammad Ahmed Rehman, Laiba Amjad. Supervisor: Ms. Zahida Walayat.

> **Status:** complete and evaluated (December 2026). Scope: salaried individuals, tax year 2026. Freelancers and businesses are future work.

---

## Why SAHARA

Filing in Pakistan means working through the Income Tax Ordinance 2001, its Rules, each year's Finance Act and a stream of SROs, then typing everything into IRIS by hand and making the wealth statement reconcile to the rupee. Most salaried people pay someone to do it or don't file at all. SAHARA is built to take a salaried person from their documents to a filled IRIS return, with every figure traceable to a document and every rule traceable to a section of the law.

## The four assistants

| Assistant | What it does |
|---|---|
| **Sahara** (filing) | Asks short yes/no questions, each with a reason and read aloud. Builds an upload board from the answers and reads each document with a vision-language model. The user checks every figure. Calculates the TY2026 tax, refund or payable, checks the wealth statement, then produces the plan the IRIS extension fills from. |
| **Nisaab** (wealth statement) | Reads bank statements (CSV or PDF), matches transfers between the user's own accounts, collects withholding tax evidence, explains gaps and flags audit risks. Once the statement balances, it goes to Sahara automatically. |
| **Vakil** (tax law) | A chat about Pakistani tax law, answered from the knowledge base. The provisions are always shown, with Finance Act 2026 and SRO changes marked. You can ask in English, Urdu or Roman Urdu, by text or voice. Also contains the **5-year tax planner**, a reinforcement-learning model trained from scratch. |
| **Amanat** (savings) | A savings and investment guide. Re-checks National Savings, SBP, bank rate sheets, PSX and the CDA housing-scheme list every day. Explains each option (return, risk, lock-in, Shariah status, tax) and builds a personal plan from income and what the user can spare. Code computes every number; the model only explains. |

**IRIS autofill extension** (`extension/`): a Chrome extension that logs into SAHARA, fetches the approved draft and fills the return on FBR's IRIS portal. It never clicks Save, Submit or Pay; the user reviews and submits. In a live test on IRIS it filled 38 lines for a salaried return, and the capital gain on a sold property matched SAHARA's calculation.

## Architecture

```
Browser (Next.js 16)
  Sahara · Nisaab · Vakil · Amanat pages, on-device voice (Whisper), Supabase login
        |
        +-- Document reader ........ Qwen3-VL-8B on Modal (GPU), reads payslips, certificates, scans
        +-- Sahara return service .. FastAPI, TY2026 tax engine, wealth check, IRIS plan
        +-- Nisaab service ......... FastAPI, bank statement reconciliation
        +-- Planner service ........ FastAPI, TY2027 calculator + PPO policy + look-ahead search
        +-- Amanat service ......... FastAPI, daily scrapers + SQLite rate store
        +-- Law knowledge base ..... FastAPI over SQLite (FTS5/BM25 + concept table + dense search)
        +-- LLM API ................ writes Vakil's and Amanat's answers from the retrieved text only
                                       (Claude by default; any OpenAI-compatible model works)

Chrome extension  <-- approved draft --  Supabase  <-- user approves the draft in Sahara
```

### Design principles

- **The model never decides the law or the numbers.** Tax, wealth and savings figures come from deterministic, unit-tested calculators. The language model only writes a plain-language answer from provisions the knowledge base retrieved, and must cite them. With no model configured, Vakil still works and shows the law itself.
- **Every figure has a source.** Each value on the filing board shows the document it came from, and the user confirms the board before anything is calculated.
- **Knowledge base built without an LLM.** The law is extracted from FBR PDFs with PyMuPDF, parsed with regular expressions and tagged by rules. Every row in the database traces back to a source PDF (SHA-256) and a page.
- **Privacy.** Voice audio never leaves the browser. Personal details are redacted before any text reaches the LLM API. Only the draft the user approves is stored for the extension.

## Highlights

### Law knowledge base (`DRAG/sqlite_build`)
- Sources: Income Tax Ordinance 2001, Income Tax Rules 2002, Finance Act 2026 (amendments attached to their sections, not merged), Withholding Tax Rate Card and an SRO register.
- Retrieval order: exact section reference first, then a hand-curated concept table (English and Roman Urdu), then BM25 to fill up. Dense search is used for Urdu questions.
- Each amendment is marked as in force, future or unknown for the tax year asked about.

### Tax planner (`planner/`): reinforcement learning from scratch
- **Problem:** plan five years of decisions month by month: VPS pension contributions (s.63), Zakat timing (s.60), donation timing (s.61), PSX share sales (s.37A) and open plot sales (s.37(1A)). The goal is to minimise total tax in today's rupees without running out of cash.
- **Environment:** a custom Gymnasium simulator (60 monthly steps) with an exact tax calculator for every year, random income and expense shocks, and a shortfall penalty. The agent sees only expected values, never future shocks.
- **Model:** MaskablePPO (Stable-Baselines3) with separate actor and critic MLPs (44 inputs → 256 → 256 → 13 action logits / 1 value), warm-started by behaviour cloning from a rule-of-thumb policy, trained for 4M steps over 5 seeds.
- **Safety:** a shield cuts optional payments if the 12-month cash forecast drops below two months of living costs. A look-ahead search tries one-change alternatives at each month.
- **Results (500 unseen profiles, each test set used once):**
  - PPO alone beats the hand-written rule by about **Rs 11.5k–13.6k per person**.
  - Look-ahead search adds about **Rs 36.5k**. With look-ahead on both, PPO and the rule are statistically tied (+Rs 1,855, 95% CI [−3,099, 6,802]).
  - On small cases with a computable exact optimum, PPO reaches **95.8%** of the possible gain (rule: 88.8%), with a median regret of 0.5–1.4%.
  - Zero invalid actions.

### Document reading
Qwen3-VL-8B-Instruct, deployed on Modal, reads payslips, salary certificates, bank tax certificates and scans. A label guard drops values labelled as sales tax, GST or excise. An ownership check confirms the document belongs to the user. Plain, text-based bank statement PDFs are parsed directly, without a model.

### Voice
Whisper runs in the browser for English and Urdu. Urdu questions are translated to English for retrieval, and the answer is translated back. Answers can be read aloud in English, Urdu or Roman Urdu.

## Tech stack

**Frontend:** Next.js 16, TypeScript, Supabase (auth + approved drafts), on-device Whisper
**Backend:** Python, FastAPI, SQLite (FTS5), Gymnasium, Stable-Baselines3 / sb3-contrib, PyTorch
**Models:** Qwen3-VL-8B (Modal), MaskablePPO (trained from scratch), Claude API (answer writing)
**Extension:** Chrome Manifest V3

## Repository layout

```
frontend/            Next.js app: dashboard, Sahara (chat), Nisaab (wealth), Vakil, Amanat, voice
services/
  sahara_return/     TY2026 return service and IRIS plan
  nisaab/            Nisaab API
  planner/           Planner API (POST /plan)
  amanat/            Savings guide: scrapers, rate store, plan builder
  reader_vlm/        Document reader deployed on Modal
tax-Calculations/    Deterministic tax engine (form, calculator, tables, wealth)
nisaab/              Reconciliation package (rules, withholding, gap explainer, risk checks)
planner/             RL planner: simulator, calculator, baselines, shield, look-ahead, training, tests
DRAG/sqlite_build/   Law knowledge base build pipeline and read-only API
extension/           IRIS autofill Chrome extension (Manifest V3, v0.4.7)
supabase/            Database schema
start-all.ps1        Starts every local service (Windows)
```

## Running locally

| Part | Port | Start |
|---|---|---|
| Web app | 3000 | `cd frontend && npm install && npm run dev` |
| Law knowledge base | 8010 | `cd DRAG/sqlite_build && python kb_api.py --port 8010` |
| Planner | 8002 | `cd services/planner && uvicorn app:app --port 8002` |
| Nisaab | 8003 | `cd services/nisaab && uvicorn app:app --port 8003` |
| Sahara return service | 8004 | `cd services/sahara_return && uvicorn app:app --port 8004` |
| Amanat | 8005 | `cd services/amanat && uvicorn app:app --port 8005` |

On Windows, `.\start-all.ps1` starts them all.

**Setup notes:**
- Copy `frontend/.env.example` to `frontend/.env.local` and add your Supabase keys and the reader token.
- In the Supabase SQL editor, run each file in `supabase/migrations/` once, in order.
- `FUNCTION_GUIDE.md` lists the major functions and their files.
- For Vakil's written answers, set `SAHARA_LLM_PROVIDER`, `SAHARA_LLM_API_KEY` and `SAHARA_LLM_MODEL` (see `frontend/lib/llm.ts`).
- The law database (`sahara.db`) is not committed. Build it from the FBR PDFs with the stages in `DRAG/sqlite_build/README.md`.

**IRIS extension:** open `chrome://extensions`, turn on Developer mode, click **Load unpacked** and pick the `extension/` folder. On first use the popup asks for the Supabase URL and anon key (or put them in `extension/config.js`). Sign in with your SAHARA account, open IRIS, and the extension fills the return from your approved draft. Review it and submit it yourself.

## Tests

Each part has its own suite: `npm test` in `frontend/`, and `python -m pytest -q` in `tax-Calculations/`, `services/sahara_return/`, `services/reader_vlm/`, `planner/`, `nisaab/` and `DRAG/sqlite_build/tests`. The planner suite alone has over 200 tests, including 40 hand-checked tax calculations.

## Limitations

- Salaried individuals and tax year 2026 only. The planner uses TY2027 rules and assumes later years are unchanged.
- The planner was trained and tested on simulated profiles, not real taxpayers.
- Tax rules were checked against FBR's published texts and summaries, not the official Gazette.
- Bank accounts with IBANs that IRIS's own lookup rejects cannot be filled by the extension.

## Disclaimer

SAHARA gives guidance based on published tax law. It is not legal or professional tax advice and does not cover case law. Users must review every draft before submitting it to FBR.
