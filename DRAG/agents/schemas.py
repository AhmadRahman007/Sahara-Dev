"""
schemas.py  (put in DRAG/agents/)

The API contract between the Next.js frontend and the Python agents.
Share this file with your partner: the TypeScript types must mirror it exactly.
Never put employee name or employee ID in here. Only what the agents need.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Profile(BaseModel):
    filer_types: list[Literal["salaried", "business", "freelancer"]] = Field(default_factory=lambda: ["salaried"])
    tax_year: int | None = None                      # None = current tax year
    entity_type: str | None = None                   # individual, AOP, company, ...
    filer_status: Literal["filer", "non_filer"] | None = None


class SalaryContext(BaseModel):
    amount: float | None = Field(default=None, ge=0)
    basis: Literal["gross", "net"] = "gross"         # tax needs GROSS; net pay is after deductions
    period: Literal["monthly", "annual"] = "monthly"
    month: str | None = None                         # e.g. "July 2026"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    profile: Profile = Field(default_factory=Profile)
    salary_context: SalaryContext | None = None
    business_income_annual: float = Field(default=0, ge=0)   # taxable business/freelance profit per year (not turnover)
    other_income_annual: float = Field(default=0, ge=0)      # any other taxable income per year
    history: list[Turn] = Field(default_factory=list)


class Citation(BaseModel):
    index: int                                       # the [n] the answer used
    chunk_id: str
    section_id: str | None = None
    section_title: str | None = None
    source_document: str | None = None
    page_range: str | None = None
    needs_verification: bool = False
    cited: bool = True                               # False = closest match shown for reference, not used in the answer


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    calculations: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    agent_used: str
