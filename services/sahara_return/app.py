"""
SAHARA return service: the TY2026 tax form, calculator, wealth check and IRIS plan builder (tax-Calculations/)
behind an HTTP API, for Sahara's filing page. TY2026 (1 July 2025 - 30 June 2026) is the return IRIS files now.

    pip install -r requirements.txt
    uvicorn app:app --port 8004

GET  /health
POST /run  {"form": <TaxForm>}  ->  everything tax-Calculations' process_tax_return(form) returns:
       status: "handoff" | "invalid" | "incomplete" | "needs_confirmation" | "calculated"
       missing / wealth_missing / errors / warnings: [{field, message}] (field paths match the form)
       summary: the plain-language lines the user confirms
       tax, wealth, draft: once calculated
     plus, once calculated, "iris_plan": the sahara-iris-autofill/1 plan the IRIS extension fills from.
     A form that doesn't fit the contract (a negative amount, an unknown field) comes back as status "invalid".
Nothing is stored or logged.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tax-Calculations"))
from form import TaxForm, process_tax_return  # noqa: E402
from iris_autofill import build_iris_autofill_plan  # noqa: E402

ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
logging.getLogger("uvicorn.access").disabled = True

app = FastAPI(title="SAHARA return", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])


class RunIn(BaseModel):
    form: dict


@app.get("/health")
def health() -> dict:
    return {"ok": True, "tax_year": 2026}


@app.post("/run")
def check_and_calculate_return(body: RunIn) -> dict:
    try:
        form = TaxForm.model_validate(body.form)
    except ValidationError as e:
        errors = [{"field": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()]
        return {"status": "invalid", "missing": [], "wealth_missing": [], "errors": errors, "warnings": [],
                "handoff_reason": None, "summary": [], "tax": None, "wealth": None, "draft": None}
    result = process_tax_return(form)
    if result["status"] == "calculated":
        result["iris_plan"] = build_iris_autofill_plan(form, result)
    return result
