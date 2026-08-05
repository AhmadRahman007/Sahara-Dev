# SAHARA — AI Tax Assistant for Pakistan

SAHARA is a privacy-first, AI-powered tax assistant built for Pakistani taxpayers. It reads a user's payslip or income documents, validates the extracted data with the user, grounds its answers in the Income Tax Ordinance 2001 and related tax law via a RAG pipeline, and (in progress) computes tax liability and helps draft an FBR filing — all with documents and chat history stored locally on the user's device rather than on a server.

This is a Final Year Project (FYP). Development is ongoing — see [Status](#status) below for what's built vs. in progress vs. planned.

---

## Why SAHARA

Filing taxes in Pakistan means navigating the Income Tax Ordinance 2001, its Rules, annual Finance Act amendments, and a stream of SROs — spread across multiple documents that rarely get consolidated in one place for an individual taxpayer. SAHARA's goal is to take a photo of a payslip and turn it into a clear, ordinance-grounded answer about what's owed, what can be deducted, and how to file — without sending sensitive salary or CNIC data to a third-party server.

---

## Architecture at a glance

- **Frontend:** Next.js (App Router), Supabase for auth
- **Client-side storage:** IndexedDB — documents, structured data, and chat history stay on-device
- **OCR:** Tesseract.js, running in-browser
- **Chat/LLM:** Ollama, self-hosted
- **Knowledge base / RAG pipeline:** Python (`DRAG/`) — Parser Agent → Tagger Agent → embeddings → vector store, built from the Income Tax Ordinance 2001, Income Tax Rules 2002, the current Finance Act, the current Withholding Tax Rate Card, and selected Income Tax SROs

```
sahara-tax-ai/
├── docs/                  Project documentation (SRS, SDS, scope doc, pitch deck)
├── DRAG/                  RAG pipeline (Python) — parser/tagger agents, knowledge base build
└── sahara-frontend/       Next.js frontend
    ├── lib/               Supabase client, IndexedDB helpers (docs + chat)
    └── app/
        ├── auth/          Login / signup
        └── dashboard/
            ├── chat/      Chatbot UI
            ├── upload/    OCR upload + processing
            └── documents/ Editable OCR validation form
```

---

## Status

**Built:**
- User authentication, session handling, protected routes (Supabase)
- Responsive landing, auth, and dashboard pages
- Document upload with Tesseract.js OCR — currently extracts name, ID, salary, pay period
- Human-in-the-loop validation form for correcting OCR output
- IndexedDB storage for documents, structured data, and chat history
- Ollama-powered chatbot with salary context and persistent conversation history
- Parser Agent and Tagger Agent system prompts for converting raw Ordinance/Rules text into structured, tagged legal chunks

**In progress:**
- Knowledge base build: extracting, filtering, parsing, and tagging the Income Tax Ordinance 2001, Income Tax Rules 2002, current Finance Act, current Withholding Tax Rate Card, and selected SROs into a queryable vector store (embeddings via Ollama, ChromaDB for storage/retrieval)
- Wiring retrieval into the chatbot so answers are grounded in tagged legal chunks with section citations, not general LLM knowledge

**Planned:**
- Broader OCR extraction schema (gross/net salary, allowances, deductions on slip, tax withheld, employer, CNIC, dates) and support for PDF/spreadsheet uploads, not just images
- Tax Computation & Optimization Engine — deterministic computation against current slab rates, deduction/exemption/credit identification via the knowledge base, computation reports, and a draft mapped to FBR's filing fields
- Full document/chat history view and encrypted export
- AES-256 encryption for all locally stored documents and chat data
- Guided Filing Assistant walking the user through IRIS using the generated draft
- Chrome extension to auto-populate (not auto-submit) IRIS filing fields from the draft

**Explicitly out of scope for this build:** Urdu bilingual voice/text interface, Whisper voice-to-text, RL-based tax optimization — noted as future work rather than FYP deliverables.

---

## Knowledge base sources

The RAG pipeline is built from five categories of source law ("Tier-1" documents), each versioned and tagged so retrieval can resolve conflicts when multiple sources speak to the same question:

1. Income Tax Ordinance 2001 (latest consolidated version)
2. Income Tax Rules, 2002
3. Current Finance Act (First Schedule — tax slabs)
4. Current-year Withholding Tax Rate Card
5. Selected current Income Tax SROs (draft/not-yet-enacted notifications and administratively narrow orders are excluded by design)

Each source is parsed page-by-page (Ordinance/Rules) or as structured tables (Finance Act slabs, Withholding Card) or as single chunks (SROs), then tagged with applicability metadata — entity type, income type, filer status, province, and effective dates — before being embedded and loaded into the vector store.

---

## Getting started

### Frontend
```bash
cd sahara-frontend
npm install
npm run dev
```
Requires a `.env.local` with Supabase project keys (see `.env.local` in the repo for expected variable names — not committed).

### RAG pipeline
```bash
cd DRAG
pip install -r requirements.txt
```
Requires a local Ollama instance running (`ollama serve`) with the embedding and chat models pulled. See `DRAG/README.md` (if present) for the current pipeline run order.

---

## Privacy

Documents, extracted structured data, and chat history are stored client-side in IndexedDB, not on a remote server. Tax law knowledge base content is public legal text (Ordinance, Rules, Finance Act, SROs) and contains no user data.

---

## Project documentation

See `docs/` for the full Software Requirements Specification, Scope Document, and pitch materials.

---

## Disclaimer

SAHARA provides statutory guidance based on published tax law and does not constitute legal or professional tax advice. It does not incorporate case law or tribunal/court interpretations. Users should verify computations and filing drafts before submission, and consult a tax professional for complex situations.
