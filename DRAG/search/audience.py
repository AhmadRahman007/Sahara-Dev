"""
Who a chunk of law is for, read from the tags the DRAG pipelines gave it (metadata "applies_when": income types,
entity types, conditions; see pipelines/shared/tagger_agent.py).

The three law agents (backend/orchestrator.py) search the same library with SAHARA's search model, but each only
sees the sections that can apply to its taxpayer:

    salaried     no company-only law (companies, AOPs, trusts)
    business     no salary-only law
    freelancer   no salary-only law, no company-only law (a freelancer is an individual with business income)
    general      everything

The tags are used to EXCLUDE what clearly belongs to someone else, never to require a tag: about 9 in 10 chunks
carry no income type at all (definitions, procedure, penalties, filing ...) because they apply to everyone, and
they stay visible to every agent. A tag list naming (almost) every type means "applies to everyone" too.

Only the tags that proved reliable are used. Checked against the 60 hand-written questions (the right chunks are
known): hiding company-only law loses none of them. Hiding "business-only" and "turnover" chunks from the salaried
agent as well would lose 3 questions, because the tagger got some wrong (s.7B, profit on a savings account, is
tagged business-only; s.63A, markup on a house loan, carries the turnover condition). Those two tags are not used.
"""
from __future__ import annotations

import ast
from collections.abc import Mapping

AGENTS = ("salaried", "business", "freelancer")
BUSINESS_INCOME = {"has_business_income"}
BUSINESS_SIDE = {"has_business_income", "has_agricultural_income"}
PERSON = {"individual", "sole_proprietor"}
EVERYONE = 5                     # a list with at least this many income types means "any income"


def tags(meta: Mapping | None) -> dict:
    raw = (meta or {}).get("applies_when")
    if isinstance(raw, Mapping):
        return dict(raw)
    if not raw:
        return {}
    try:
        value = ast.literal_eval(raw)          # stored as the string of a Python dict
        return value if isinstance(value, dict) else {}
    except (ValueError, SyntaxError):
        return {}


def facts(meta: Mapping | None) -> dict[str, bool]:
    t = tags(meta)
    inc = set(t.get("income_types") or [])
    ent = set(t.get("entity_types") or [])
    cond = set(t.get("conditions") or [])
    if len(inc) >= EVERYONE:
        inc = set()
    return {
        "company_only": bool(ent) and not (ent & PERSON),
        "business_only": bool(inc) and inc <= BUSINESS_SIDE and bool(inc & BUSINESS_INCOME),
        "salary_only": inc == {"has_salary_income"},
        "turnover": "turnover_exceeds_10M" in cond and "has_salary_income" not in inc,
    }


def allowed(meta: Mapping | None, agent: str | None) -> bool:
    """May this chunk be shown by this agent? (None / "general": always.)"""
    if agent in (None, "", "general"):
        return True
    f = facts(meta)
    if agent == "salaried":
        return not f["company_only"]
    if agent == "business":
        return not f["salary_only"]
    if agent == "freelancer":
        return not (f["salary_only"] or f["company_only"])
    raise ValueError(f"unknown agent {agent!r}")
