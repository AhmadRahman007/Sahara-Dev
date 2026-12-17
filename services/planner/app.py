"""
SAHARA tax service: the planner's tested TY2027 calculator (planner/sahara_planner/calculator.py) behind an HTTP API.
Sahara uses it for the draft return; Vakil's "Plan my taxes" uses /plan (the trained PPO planner, plan.py).

    pip install -r requirements.txt
    uvicorn app:app --port 8002

GET  /health
POST /tax  {"tax_year": 2027, "kind": "salaried"|"business", "income": 2200000, "zakat": 0, "vps": 0, "donation": 0}
           -> taxable income, tax before credits, credits, total tax, and every line with its section of law.
              Anything outside what the calculator supports comes back as 422 with the reason.
POST /plan  a person's profile -> month-by-month plan to June 2031 from the PPO planner, each year's tax from the
            calculator, and the same profile under "do nothing" and the rule of thumb (see plan.py). ~15 s.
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
from sahara_planner.calculator import Unsupported, YearInput, calculate_yearly_tax, load_rules  # noqa: E402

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
        r = calculate_yearly_tax(YearInput(tax_year=req.tax_year, kind=req.kind, income=req.income, zakat=req.zakat,
                                   vps=req.vps, donation=req.donation))
    except Unsupported as e:
        raise HTTPException(422, str(e)) from None
    out = asdict(r)
    out["rules_note"] = load_rules(req.tax_year)["status"]
    return out


class AssetIn(BaseModel):
    acquired: str                      # yyyy-mm-dd
    cost: float = Field(..., ge=0)
    value: float = Field(..., ge=0)
    sell_by: str | None = None


class ExpenseIn(BaseModel):
    date: str
    amount: float = Field(..., gt=0)


class PlanRequest(BaseModel):
    kind: str
    income: float = Field(..., gt=0, le=1e9)
    cash: float = Field(0, ge=0)
    monthly_expense: float = Field(..., ge=0)
    raise_percent: float = Field(10, ge=-50, le=100)
    vps_so_far: float = Field(0, ge=0)
    donation_total: float = Field(0, ge=0)
    donation_deadline: str | None = None
    zakat_amount: float = Field(0, ge=0)
    zakat_due: str | None = None
    zakat_early_months: int = Field(0, ge=0, le=11)
    shares: AssetIn | None = None
    plot: AssetIn | None = None
    expenses: list[ExpenseIn] = []
    atl: bool = True


@app.post("/plan")
def create_five_year_plan(req: PlanRequest) -> dict:
    from plan import build_five_year_tax_plan
    if req.kind not in ("salaried", "business"):
        raise HTTPException(422, "only salaried people and business owners are supported")
    if req.donation_total and not req.donation_deadline:
        raise HTTPException(422, "a donation needs the date by which it must be paid")
    if req.zakat_amount and not req.zakat_due:
        raise HTTPException(422, "Zakat needs its due date")
    try:
        return build_five_year_tax_plan(req.model_dump())
    except (Unsupported, ValueError) as e:
        raise HTTPException(422, str(e)) from None
