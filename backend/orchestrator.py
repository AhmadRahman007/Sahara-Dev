"""
The orchestrator and its three law agents.

    father agent ──(a law question)──► Orchestrator.pick(question)  ──►  salaried / business / freelancer / general
                                                                            │
                                         DRAG search with SAHARA's model + reranker, showing only the law the
                                         pipelines tagged for that taxpayer (DRAG/search/audience.py)
                                                                            │
                                         the answer model (Gemini) writes the answer for that taxpayer

The orchestrator's classifier is trained (training/orchestrator/, model in models/sahara-orchestrator.json): the
same kind of model as the father agent's router. When it is unsure (below AGENT_MIN), or its file is missing, the
question goes to the general agent (the whole library, written for a salaried person, SAHARA's user).

SAHARA prepares returns for salaried people only (the intake hands business and freelance filers to an adviser),
so the business and freelancer agents answer law questions and add that note.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

log = logging.getLogger("sahara.orchestrator")

MODEL_PATH = Path(__file__).resolve().parent / "models" / "sahara-orchestrator.json"
AGENT_MIN = 0.50            # below this the general agent answers

_RULES = """Answer the question using ONLY the numbered law sections provided. Cite them like [1], [2]. If the \
sections don't answer the question, say so plainly and suggest what to ask instead. Keep it under 120 words. Do \
not calculate anyone's tax; the app's calculator does that. Do not invent sections, rates or thresholds that are \
not in the provided text. Text from the Finance Act 2026 changes the law from tax year 2027 (1 July 2026 onwards), not tax year 2026: if you use it, say so, and never present its rates as this year's."""
_LAW = "Pakistani income tax law (Income Tax Ordinance 2001 as amended up to 31 July 2025, tax year 2026)"


@dataclass(frozen=True)
class LawAgent:
    name: str                     # also the audience filter in DRAG/search/audience.py (None = everything)
    title: str
    audience: Optional[str]
    system: str                   # how the answer model writes for this taxpayer
    note: Optional[str] = None    # added under the answer, by code
    pins: tuple[str, ...] = ()    # sections this agent always brings (chunk ids in the law database)

    def public(self, confidence: Optional[float] = None) -> dict:
        out: dict[str, object] = {"name": self.name, "title": self.title}
        if confidence is not None:
            out["confidence"] = round(confidence, 2)
        return out


AGENTS: dict[str, LawAgent] = {
    "salaried": LawAgent(
        "salaried", "Salaried agent", "salaried",
        f"You are SAHARA's salaried agent, explaining {_LAW} to an employee in plain English: salary, allowances, "
        f"benefits, bonus, employer deductions, credits and the return of a salaried person.\n\n{_RULES}"),
    "business": LawAgent(
        "business", "Business agent", "business",
        f"You are SAHARA's business agent, explaining {_LAW} to a business owner (shopkeeper, trader, sole "
        f"proprietor, AOP or company) in plain English.\n\n{_RULES}",
        note="SAHARA prepares returns for salaried people only. For business income, have a tax adviser file "
             "your return."),
    "freelancer": LawAgent(
        "freelancer", "Freelancer agent", "freelancer",
        f"You are SAHARA's freelancer agent, explaining {_LAW} to a freelancer, IT or services exporter or "
        f"online creator in plain English.\n\n{_RULES}",
        note="SAHARA prepares returns for salaried people only. For freelance income, have a tax adviser file "
             "your return.",
        # Almost every freelancer question turns on s.154A (tax on export proceeds): what it covers and its rates.
        # The search model rarely finds it from words like "Upwork" (few training questions were about freelancing).
        pins=("ordinance:154A(1):1376", "wht_card:WHT_154A_p1_113:113", "wht_card:WHT_154A_p1_114:114")),
    "general": LawAgent(
        "general", "General tax agent", None,
        f"You are SAHARA, explaining {_LAW} to a salaried person in plain English.\n\n{_RULES}"),
}


class Orchestrator:
    """Picks the law agent for a question with SAHARA's trained classifier."""

    def __init__(self, path: Path = MODEL_PATH):
        self.model = None
        if Path(path).exists():
            try:
                from classifier import TextClassifier
                self.model = TextClassifier(path)
            except Exception as e:                    # a damaged file must not stop the app
                log.warning("orchestrator model %s could not be loaded: %s", path, e)
        else:
            log.warning("orchestrator model %s not found: every question goes to the general agent", path)
        self.name = "sahara-orchestrator" if self.model else "general-only"

    def pick(self, question: str) -> tuple[LawAgent, Optional[float]]:
        if self.model is None or not (question or "").strip():
            return AGENTS["general"], None
        p = self.model.proba(question)
        best = max(p, key=lambda k: p[k])
        if best not in AGENTS or p[best] < AGENT_MIN:
            return AGENTS["general"], p.get(best)
        return AGENTS[best], p[best]
