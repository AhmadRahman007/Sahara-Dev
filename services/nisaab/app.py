"""
SAHARA Nisaab service: wealth reconciliation from bank statements (the nisaab/ package behind an HTTP API).

    pip install -r requirements.txt
    uvicorn app:app --port 8003

AI suggestions use SAHARA's reader on Modal. Its URL and password are read from frontend/.env.local
(SAHARA_READER_URL, SAHARA_READER_TOKEN), the same ones Sahara uses; see reader_env.py.

GET  /health
POST /import-csv  {"csv": "<file text>", "mapping": {...}, "account_id": "HBL", "opening": "10000", "closing": "58000"}
                  -> one statement in Nisaab's format (see nisaab/api_contract.md)
POST /analyse     {"statements": [...], "opening_wealth": {...}, "documents": [...]}
                  -> ledger, review_queue, reconciliation, withholding, risk, gap_explanations, bank_coverage, period

Privacy: statements are used for one request and dropped; nothing is stored or logged. Without NISAAB_AI_URL nothing
leaves this machine; with it, postings the keyword rules cannot settle are sent (narration, direction, amount only)
to SAHARA's own reader server.
"""
from __future__ import annotations

import io
import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nisaab"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reader_env  # noqa: E402

AI_FROM = reader_env.load()
from nisaab import analyse_wealth_statement  # noqa: E402
from nisaab.ai_suggest import remote_suggester  # noqa: E402
from nisaab.import_csv import import_statement  # noqa: E402

ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
logging.getLogger("uvicorn.access").disabled = True  # no request log: nothing about statements is written anywhere

app = FastAPI(title="SAHARA Nisaab", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])


@app.get("/health")
def health() -> dict:
    return {"ok": True, "ai_suggestions": remote_suggester() is not None, "ai_settings_from": AI_FROM or None}


class CsvRequest(BaseModel):
    csv: str = Field(..., min_length=1, max_length=5_000_000)
    mapping: dict
    account_id: str = Field(..., min_length=1, max_length=40)
    opening: str
    closing: str


@app.post("/import-csv")
def import_csv(req: CsvRequest) -> dict:
    try:
        return import_statement(io.StringIO(req.csv), req.mapping, req.account_id, req.opening, req.closing)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, f"Could not read this CSV: {e}") from None


class AnalyseRequest(BaseModel):
    statements: list[dict]
    opening_wealth: dict
    documents: list[dict] = []
    # The AI's answers from the first run, sent back by the page on every re-run while the user decides: the
    # reader on Modal is asked once per set of statements, not once per click. None = ask it.
    ai_suggestions: dict | None = None


@app.post("/analyse")
def analyse_bank_statements(req: AnalyseRequest) -> dict:
    if req.ai_suggestions is not None:
        known = req.ai_suggestions
        suggester = lambda rows: {t.id: known[t.id] for t in rows if t.id in known}  # noqa: E731
        used = dict(known)
    else:
        remote = remote_suggester()
        used = {}

        def suggester(rows):
            answers = remote(rows) if remote else {}
            used.update(answers)
            return answers
    try:
        result = analyse_wealth_statement(req.statements, req.opening_wealth, req.documents, suggester=suggester)
    except (ValueError, KeyError, TypeError) as e:  # Nisaab's validation messages are about the input, not secrets
        raise HTTPException(422, str(e)) from None
    result["ai_suggestions"] = used
    return result
