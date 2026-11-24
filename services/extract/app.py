"""
SAHARA document reader service: reads the fields from a document's text.

    pip install -r requirements.txt
    M1B_MODEL_DIR=../../training/documents/models/m1b uvicorn app:app --port 8001

POST /fields {"text": "..."}  ->  {"fields": {"GROSS": {"value": "2,450,000", "confidence": 0.99, "start": .., "end": ..}, ...},
                                   "spans": [...], "ms": 41}
GET  /health                  ->  {"ok": true, "model": "..."}

Privacy: only the text the browser extracted is sent (never the file). The text is used for this one request and
then dropped: it is not stored, cached or logged (the request log is switched off below, and errors are reported
without the text).
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from reader import Reader

MODEL_DIR = Path(os.environ.get("M1B_MODEL_DIR", Path(__file__).resolve().parents[2] / "training/documents/models/m1b"))
ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
MAX_CHARS = 200_000

logging.getLogger("uvicorn.access").disabled = True  # no request log: nothing about documents is written anywhere

app = FastAPI(title="SAHARA document reader", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])

reader: Reader | None = None


@app.on_event("startup")
def load() -> None:
    global reader
    reader = Reader(MODEL_DIR)


class FieldsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)


@app.post("/fields")
def fields(req: FieldsRequest) -> dict:
    if reader is None:
        raise HTTPException(503, "The reader is still loading.")
    t = time.perf_counter()
    try:
        out = reader.read(req.text)
    except Exception as e:  # report the kind of error, never the document
        raise HTTPException(500, f"Could not read the fields ({type(e).__name__}).") from None
    out["ms"] = round((time.perf_counter() - t) * 1000)
    return out


@app.get("/health")
def health() -> dict:
    return {"ok": reader is not None, "model": MODEL_DIR.name}
