"""
SAHARA tax service: the planner's tested TY2027 calculator (planner/sahara_planner/calculator.py) behind an HTTP API.
Sahara uses it for the draft return; Vakil's "Plan my taxes" will be added here later.

    pip install -r requirements.txt
    uvicorn app:app --port 8002

GET  /health
POST /tax  {"tax_year": 2027, "kind": "salaried"|"business", "income": 2200000, "zakat": 0, "vps": 0, "donation": 0}
           -> taxable income, tax before credits, credits, total tax, and every line with its section of law.
              Anything outside what the calculator supports comes back as 422 with the reason.
Nothing is stored or logged.
"""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "planner"))
from sahara_planner.calculator import Unsupported, YearInput, compute_year, load_rules  # noqa: E402

ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
logging.getLogger("uvicorn.access").disabled = True

app = FastAPI(title="SAHARA tax", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])


@app.get("/health")
def health() -> dict:
    return {"ok": True, "rules": load_rules(2027)["law"]}


class TaxRequest(BaseModel):
    tax_year: int = 2027
    kind: str
    income: float = Field(..., ge=0, le=1e11)
    zakat: float = Field(0, ge=0)
    vps: float = Field(0, ge=0)
    donation: float = Field(0, ge=0)


@app.post("/tax")
def tax(req: TaxRequest) -> dict:
    try:
        r = compute_year(YearInput(tax_year=req.tax_year, kind=req.kind, income=req.income, zakat=req.zakat,
                                   vps=req.vps, donation=req.donation))
    except Unsupported as e:
        raise HTTPException(422, str(e)) from None
    out = asdict(r)
    out["rules_note"] = load_rules(req.tax_year)["status"]
    return out
