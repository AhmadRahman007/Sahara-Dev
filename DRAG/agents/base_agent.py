"""
base_agent.py  (put in DRAG/agents/)

Shared pipeline for every specialist agent.

Two paths:
  A. Calculation questions ("how much tax do I pay?") are answered by CODE: the lead sentence and
     the step-by-step working come straight from the calculator, cited to the slab table. No model
     call, so the numbers cannot be garbled and the answer is instant.
  B. Everything else (and "why / explain" questions) goes retrieve -> prompt -> model. The model
     only explains the law from the retrieved sources. If it cites nothing it is asked once more,
     and if it still cites nothing the answer is withheld.

The model is passed in as `llm` (a function: list of chat messages -> reply text). There is no
built-in model: the local Ollama chat model was removed. Until a model is plugged in, path B returns
the closest law sections it found, without a written answer. (Ollama is still used by retriever.py
for search embeddings.)
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Callable

from schemas import ChatRequest, ChatResponse, Citation

log = logging.getLogger("sahara.agent")

LLM_MODEL: str | None = None      # name of the plugged-in model, shown by /health; none yet

TOP_K = 6
MAX_CHARS_PER_CHUNK = 1800
MAX_CONTEXT_CHARS = 7000
HISTORY_TURNS = 4

NO_INFO_ANSWER = (
    "I could not find relevant material in the loaded tax law for this question. "
    "Please rephrase it, or consult a tax professional."
)
NO_MODEL_ANSWER = (
    "No answer model is connected yet, so here are the sections of the law that look most relevant "
    "to your question."
)
NO_SUPPORT_ANSWER = (
    "I could not find a reliable answer to this in the loaded tax law. The sections listed are the "
    "closest matches, but they may not answer your question. Please rephrase it, or consult a tax professional."
)

BASE_RULES = """You are Sahara, an assistant that explains Pakistan income tax law to taxpayers.
Rules:
1. Answer ONLY from the numbered SOURCES and the VERIFIED CALCULATIONS provided. If they do not contain the answer, say you could not find it in the loaded law and suggest consulting a tax professional. Never say the law does not provide something just because the sources do not mention it.
2. Never do arithmetic yourself, and do not restate the working of a calculation: it is shown to the user separately.
3. Cite sources inline as [1], [2] using the source numbers. Never invent a citation.
4. Later law overrides earlier law: the Finance Act 2026 and SROs take precedence over the Ordinance and Rules when they conflict.
5. Be concise and use plain language. You are not a lawyer or a licensed tax advisor."""

RETRY_NUDGE = (
    "Your answer did not cite any source. Rewrite it, putting the source number in brackets, like [1], "
    "after each fact taken from the SOURCES. If the SOURCES do not answer the question, say you could not "
    "find it in the loaded law. Do not claim the law lacks something just because the sources do not mention it."
)


class AgentError(RuntimeError):
    pass


def current_tax_year(today: date | None = None) -> int:
    """Pakistan tax year runs July to June and is named for the year it ends (Oct 2026 -> 2027)."""
    today = today or date.today()
    return today.year + 1 if today.month >= 7 else today.year


def _clean(text: str, limit: int) -> str:
    t = re.sub(r"[ \t]+", " ", text or "")
    t = re.sub(r"\n\s*\n+", "\n", t).strip()
    return t if len(t) <= limit else t[:limit].rstrip() + " ..."


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out


def section_label(md: dict) -> tuple[str | None, str | None]:
    """Best human-readable (section, title) for a chunk. Many Ordinance chunks only carry a
    subsection label like "(1)", which is not worth showing, so it is dropped."""
    resolved = md.get("resolved_section")
    if resolved:
        return str(resolved), md.get("resolved_title") or None
    sec = md.get("section_id")
    if sec and str(sec).upper() != "UNKNOWN" and str(sec)[0].isdigit():
        return str(sec), None
    return None, None


class BaseAgent:
    name = "base"
    income_types: list[str] = []
    entity_type: str | None = None
    system_prompt = ""                                   # appended to BASE_RULES
    # (keywords in the question, text appended to the retrieval query)
    expansions: list[tuple[list[str], str]] = []
    calc_keywords: list[str] = []                        # question words that trigger calculators
    # question words that mean "explain the law", which sends a calculation question through the model
    explain_keywords = ["why", "explain", "what is", "what are", "what does", "rule", "law", "section",
                        "how is", "how does", "how are", "meaning", "difference", "apply", "eligible",
                        "can i", "should i", "allowed", "exempt"]

    def __init__(self, retriever=None, llm: Callable[[list[dict]], str] | None = None):
        if retriever is None:
            from retriever import Retriever              # lazy: keeps tests free of chromadb
            retriever = Retriever()
        self.retriever = retriever
        self.llm = llm                                   # None until a model is plugged in

    # -- hooks ----------------------------------------------------------------
    def build_query(self, question: str) -> str:
        q = question.lower()
        extra = [text for kws, text in self.expansions if any(k in q for k in kws)]
        return " ".join([question, *extra])

    def entity_for(self, req: ChatRequest) -> str | None:
        return self.entity_type

    def wants_calculation(self, question: str) -> bool:
        q = question.lower()
        return any(k in q for k in self.calc_keywords)

    def wants_explanation(self, question: str) -> bool:
        q = question.lower()
        return any(k in q for k in self.explain_keywords)

    def run_calculators(self, req: ChatRequest, tax_year: int) -> tuple[list[dict], list[str]]:
        """Return (calculations, warnings). Override in subclasses."""
        return [], []

    # -- prompt ---------------------------------------------------------------
    @staticmethod
    def build_context(chunks) -> tuple[str, list]:
        blocks, used, total = [], [], 0
        for c in chunks:
            m = c.metadata or {}
            label = [m.get("source_document") or "Unknown source"]
            sec, title = section_label(m)
            if sec:
                label.append(f"section {sec}" + (f" ({title})" if title else ""))
            if m.get("page_range"):
                label.append(f"pages {m['page_range']}")
            elif m.get("resolved_page"):
                label.append(f"page {m['resolved_page']}")
            body = _clean(c.text, MAX_CHARS_PER_CHUNK)
            block = f"[{len(used) + 1}] {', '.join(label)}\n{body}"
            if used and total + len(block) > MAX_CONTEXT_CHARS:
                break
            blocks.append(block)
            used.append(c)
            total += len(block)
        return "\n\n".join(blocks), used

    @staticmethod
    def format_calcs(calcs: list[dict]) -> str:
        if not calcs:
            return "None."
        out = []
        for c in calcs:
            lines = [f"- {c.get('label', 'Calculation')}: {c.get('summary', '')}"]
            lines += [f"    {s}" for s in c.get("steps", [])]
            out.append("\n".join(lines))
        return "\n".join(out)

    def build_messages(self, req: ChatRequest, tax_year: int, context: str, calcs: list[dict]) -> list[dict]:
        p = req.profile
        taxpayer = ", ".join(filter(None, [
            "/".join(p.filer_types),
            p.entity_type,
            p.filer_status,
        ])) or "not specified"
        instructions = (
            "INSTRUCTIONS: Answer in at most 6 sentences. Put the source number in brackets, like [1], after "
            "every fact taken from a source. If the SOURCES do not answer the question, say you could not find "
            "it; never say the law does not provide something just because the sources do not mention it."
        )
        if calcs:
            instructions += " The calculation above is shown to the user separately: do not restate or recompute it."
        final_user = (
            f"TAX YEAR: {tax_year}\n"
            f"TAXPAYER: {taxpayer}\n\n"
            f"VERIFIED CALCULATIONS:\n{self.format_calcs(calcs)}\n\n"
            f"SOURCES:\n{context or 'None.'}\n\n"
            f"QUESTION: {req.question}\n\n"
            f"{instructions}"
        )
        system = BASE_RULES + ("\n\n" + self.system_prompt if self.system_prompt else "")
        history = [{"role": t.role, "content": t.content} for t in req.history[-HISTORY_TURNS:]]
        return [{"role": "system", "content": system}, *history, {"role": "user", "content": final_user}]

    # -- citations ------------------------------------------------------------
    @staticmethod
    def _citation(c, index: int, cited: bool = True) -> Citation:
        md = c.metadata or {}
        pr = md.get("page_range") or md.get("resolved_page")
        sec, title = section_label(md)
        return Citation(
            index=index,
            chunk_id=c.chunk_id,
            section_id=sec,
            section_title=title,
            source_document=md.get("source_document"),
            page_range=str(pr) if pr is not None else None,
            needs_verification=bool(c.needs_verification),
            cited=cited,
        )

    @classmethod
    def extract_citations(cls, text: str, used: list) -> list[Citation]:
        out, seen = [], set()
        for m in re.finditer(r"\[(\d+)\]", text):
            idx = int(m.group(1))
            if idx in seen or not (1 <= idx <= len(used)):
                continue
            seen.add(idx)
            out.append(cls._citation(used[idx - 1], idx))
        return out

    # -- answering ------------------------------------------------------------
    def _calculation_answer(self, calcs: list[dict], warnings: list[str]) -> ChatResponse:
        calc = calcs[0]
        src = calc.get("source") or {}
        citation = Citation(
            index=1,
            chunk_id=src.get("chunk_id") or src.get("table_file") or "calculator",
            section_id=src.get("section_id"),
            source_document=src.get("source_document"),
            needs_verification=bool(calc.get("needs_verification")),
        )
        return ChatResponse(
            answer=calc.get("lead") or calc.get("summary", ""),
            citations=[citation], calculations=calcs,
            warnings=_dedupe(warnings), agent_used=self.name,
        )

    def answer(self, req: ChatRequest) -> ChatResponse:
        tax_year = req.profile.tax_year or current_tax_year()

        calcs, warnings = self.run_calculators(req, tax_year)
        for c in calcs:
            warnings += c.get("assumptions", []) + c.get("caveats", [])

        # Path A: plain calculation question, answered by code with no model in the loop.
        if calcs and not self.wants_explanation(req.question):
            return self._calculation_answer(calcs, warnings)

        # Path B: retrieval + model.
        result = self.retriever.retrieve(
            self.build_query(req.question),
            income_types=self.income_types or None,
            entity_type=self.entity_for(req),
            top_k=TOP_K,
            question=req.question,
        )
        for pin in getattr(result, "missing_pins", []):
            log.warning("pinned reference not found in the knowledge base: %s", pin)

        if not result.chunks and not calcs:
            return ChatResponse(answer=NO_INFO_ANSWER, warnings=_dedupe(warnings), agent_used=self.name)

        context, used = self.build_context(result.chunks)
        if self.llm is None:                    # no model: show the closest sections, no written answer
            consulted = [self._citation(c, i + 1, cited=False) for i, c in enumerate(used[:3])]
            return ChatResponse(answer=NO_MODEL_ANSWER, citations=consulted, calculations=calcs,
                                warnings=_dedupe(warnings), agent_used=self.name)
        messages = self.build_messages(req, tax_year, context, calcs)
        text = self.llm(messages)
        citations = self.extract_citations(text, used)

        if not citations:                       # one retry before giving up
            retry = self.llm([*messages, {"role": "assistant", "content": text},
                              {"role": "user", "content": RETRY_NUDGE}])
            retry_citations = self.extract_citations(retry, used)
            if retry_citations:
                text, citations = retry, retry_citations

        if not citations and not calcs:         # uncited, unsupported: withhold rather than guess
            consulted = [self._citation(c, i + 1, cited=False) for i, c in enumerate(used[:3])]
            warnings.append("The model's draft answer cited no source, so it was withheld. The sections "
                            "listed are the closest matches found and may not answer your question.")
            return ChatResponse(answer=NO_SUPPORT_ANSWER, citations=consulted,
                                warnings=_dedupe(warnings), agent_used=self.name)

        valid = {c.index for c in citations}
        text = re.sub(r"\s?\[(\d+)\]", lambda m: m.group(0) if int(m.group(1)) in valid else "", text)

        if not citations:
            warnings.append("This explanation does not cite a specific source. Treat it with extra care.")
        if any(c.needs_verification for c in used):
            warnings.append("Some sources used are flagged as needing verification (for example the Withholding Tax Card).")

        return ChatResponse(
            answer=text, citations=citations, calculations=calcs,
            warnings=_dedupe(warnings), agent_used=self.name,
        )
