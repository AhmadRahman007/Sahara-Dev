"""
orchestrator.py  (put in DRAG/agents/)

Routes a request to one or more specialist agents and merges their answers.
Routing is plain rules, not an LLM (a 3B model is unreliable at routing):
  1. If the question itself mentions a filer type (keywords), those specialists are used.
  2. Otherwise the filer types declared in the profile are used.
  3. If neither, default to salaried.
At most MAX_AGENTS specialists run, one after another, so latency grows with each one.

Try it without a server (Ollama must be running for search embeddings; no answer model is built in):
  python orchestrator.py "How much tax do I owe?" --types salaried freelancer --salary 150000 --business 800000
"""
from __future__ import annotations

import argparse
import logging
import re

from base_agent import AgentError
from business_agent import BusinessAgent
from freelancer_agent import FreelancerAgent
from salaried_agent import SalariedAgent
from schemas import ChatRequest, ChatResponse, Profile, SalaryContext

log = logging.getLogger("sahara.orchestrator")

AGENT_CLASSES = {"salaried": SalariedAgent, "business": BusinessAgent, "freelancer": FreelancerAgent}
TITLES = {"salaried": "Salary income", "business": "Business income", "freelancer": "Freelance income"}
MAX_AGENTS = 2

# Order matters: it breaks ties when two types have the same number of keyword hits.
TYPE_KEYWORDS = {
    "salaried": ["salary", "salaried", "payslip", "pay slip", "employer", "employee", "bonus", "provident"],
    "business": ["business", "shop", "retailer", "company", "partnership", "aop", "turnover",
                 "sole proprietor", "firm", "trader", "wholesale", "manufactur"],
    "freelancer": ["freelanc", "upwork", "fiverr", "foreign client", "remote client",
                   "export of services", "consultan", "contractor", "gig"],
}


def detect_types(question: str) -> list[str]:
    q = question.lower()
    hits = {t: sum(1 for k in kws if k in q) for t, kws in TYPE_KEYWORDS.items()}
    order = list(TYPE_KEYWORDS)
    return sorted([t for t, h in hits.items() if h], key=lambda t: (-hits[t], order.index(t)))


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out


class Orchestrator:
    def __init__(self, retriever=None, llm=None, max_agents: int = MAX_AGENTS):
        self._retriever = retriever
        self._llm = llm
        self.max_agents = max_agents
        self._agents: dict = {}

    @property
    def retriever(self):
        if self._retriever is None:
            from retriever import Retriever          # lazy: tests never need chromadb
            self._retriever = Retriever()
        return self._retriever

    def warm_up(self) -> None:
        _ = self.retriever                           # opens Chroma now so startup errors are visible

    def _agent(self, name: str):
        if name not in self._agents:
            self._agents[name] = AGENT_CLASSES[name](retriever=self.retriever, llm=self._llm)
        return self._agents[name]

    # -- routing --------------------------------------------------------------
    def route(self, req: ChatRequest) -> tuple[list[str], list[str]]:
        declared = _dedupe([t for t in req.profile.filer_types if t in AGENT_CLASSES])
        mentioned = detect_types(req.question)
        notes: list[str] = []

        if mentioned:
            chosen = mentioned
            for t in mentioned:
                if declared and t not in declared:
                    notes.append(f"Your question is about {t} income, which is not in your profile, "
                                 f"so the {t} specialist was used.")
        elif declared:
            chosen = declared
        else:
            chosen = ["salaried"]
            notes.append("No filer type was provided, so the salaried specialist was used.")

        if len(chosen) > self.max_agents:
            dropped = chosen[self.max_agents:]
            chosen = chosen[:self.max_agents]
            notes.append("Also relevant but not consulted: " + ", ".join(dropped) + ".")
        return chosen, notes

    # -- run + merge ----------------------------------------------------------
    def answer(self, req: ChatRequest) -> ChatResponse:
        names, notes = self.route(req)
        pairs: list[tuple[str, ChatResponse]] = []
        errors: list[tuple[str, AgentError]] = []
        for n in names:
            try:
                pairs.append((n, self._agent(n).answer(req)))
            except AgentError as e:
                log.error("%s agent failed: %s", n, e)
                errors.append((n, e))
        if not pairs:
            raise errors[0][1]
        for n, _ in errors:
            notes.append(f"The {n} specialist could not respond, so this answer does not cover it.")
        return self._merge(pairs, notes)

    @staticmethod
    def _merge(pairs: list[tuple[str, ChatResponse]], notes: list[str]) -> ChatResponse:
        names = [n for n, _ in pairs]
        all_warnings = [w for _, r in pairs for w in r.warnings]

        unique: list[tuple[str, ChatResponse]] = []      # two specialists giving the same answer show it once
        for n, r in pairs:
            if not any(r.answer == u.answer for _, u in unique):
                unique.append((n, r))

        if len(unique) == 1:
            _, r = unique[0]
            r.agent_used = "+".join(names)
            r.warnings = _dedupe(notes + all_warnings)
            return r

        parts, citations, calcs = [], [], []
        seen_calcs: set[tuple] = set()
        for name, r in unique:
            mapping: dict[int, int] = {}
            for c in r.citations:                        # renumber so [n] stays unique across agents
                new = len(citations) + 1
                mapping[c.index] = new
                citations.append(c.model_copy(update={"index": new}))
            text = re.sub(
                r"\[(\d+)\]",
                lambda m: f"[{mapping[int(m.group(1))]}]" if int(m.group(1)) in mapping else "",
                r.answer,
            )
            parts.append(f"{TITLES[name]}:\n{text}")
            for c in r.calculations:
                key = (c.get("label"), c.get("taxable_income"), c.get("annual_tax"))
                if key not in seen_calcs:
                    seen_calcs.add(key)
                    calcs.append(c)
        return ChatResponse(
            answer="\n\n".join(parts), citations=citations, calculations=calcs,
            warnings=_dedupe(notes + all_warnings), agent_used="+".join(names),
        )


def _main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--types", nargs="*", default=["salaried"], choices=list(AGENT_CLASSES))
    ap.add_argument("--entity")
    ap.add_argument("--salary", type=float, help="gross salary amount")
    ap.add_argument("--period", choices=["monthly", "annual"], default="monthly")
    ap.add_argument("--basis", choices=["gross", "net"], default="gross")
    ap.add_argument("--business", type=float, default=0, help="annual business/freelance profit")
    ap.add_argument("--other", type=float, default=0, help="other annual taxable income")
    ap.add_argument("--tax-year", type=int)
    a = ap.parse_args()

    req = ChatRequest(
        question=a.question,
        profile=Profile(filer_types=a.types, tax_year=a.tax_year, entity_type=a.entity),
        salary_context=SalaryContext(amount=a.salary, basis=a.basis, period=a.period)
        if a.salary is not None else None,
        business_income_annual=a.business, other_income_annual=a.other,
    )
    o = Orchestrator()
    print("routing:", o.route(req))
    resp = o.answer(req)
    print("\nANSWER\n" + resp.answer)
    print("\nCITATIONS")
    for c in resp.citations:
        where = ", ".join(x for x in [c.source_document,
                                      (f"section {c.section_id}" + (f" ({c.section_title})" if c.section_title else ""))
                                      if c.section_id else None,
                                      f"pages {c.page_range}" if c.page_range else None] if x)
        print(f"  [{c.index}] {where}{'  (closest match, not used)' if not c.cited else ''}"
              f"{'  (needs verification)' if c.needs_verification else ''}")
    print("\nCALCULATIONS")
    for c in resp.calculations:
        print("  " + c["summary"])
    print("\nWARNINGS")
    for w in resp.warnings:
        print("  - " + w)
    print(f"\nagent_used: {resp.agent_used}")


if __name__ == "__main__":
    _main()
