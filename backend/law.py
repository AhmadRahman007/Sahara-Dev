"""
Law search through DRAG (the tax-law library in ../DRAG: search/ and library/).

    search(question)  ->  {"available", "citations", "agent", "note"}

1. The orchestrator (orchestrator.py) picks the law agent: salaried, business, freelancer or general.
2. DRAG's retriever finds the closest sections with SAHARA's search model and reranker, showing only the law the
   pipelines tagged for that agent's taxpayer (DRAG/search/audience.py).
3. The father agent's brain then writes the answer from these sections for that taxpayer (Gemini when its key is
   set; otherwise the sections are shown as they are).

DRAG needs the law database: DRAG/library/chroma_db_sahara (built by DRAG/search/build_index.py), or the original
DRAG/library/chroma_db with Ollama. If it is missing, search() says the law search is unavailable instead of failing.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("sahara.law")

TOP_K = 5
EXCERPT_CHARS = 400
TEXT_CHARS = 2500          # what the answer model reads per section (never sent to the browser)


def _excerpt(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= EXCERPT_CHARS else t[:EXCERPT_CHARS].rstrip() + " ..."


class DragLawSearch:
    def __init__(self, retriever=None, orchestrator=None):
        self._retriever = retriever          # created on first use, so the server starts without DRAG
        if orchestrator is None:
            from orchestrator import Orchestrator
            orchestrator = Orchestrator()
        self.orchestrator = orchestrator

    def _get(self):
        if self._retriever is None:
            from retriever import Retriever  # DRAG/search/retriever.py
            self._retriever = Retriever()
        return self._retriever

    def warm_up(self) -> None:
        """Open the database and load the search model and reranker (about 10-15 s on a laptop), so the first
        question is answered at full speed. Failures are only logged: search() reports them when asked."""
        try:
            r = self._get()
            r.embed_query("warm up")
            name = getattr(r, "reranker_name", None)
            if name:
                from retriever import load_reranker
                load_reranker(str(name))
            log.info("law search ready: %s + %s", getattr(r, "embed_model", None), getattr(r, "reranker_name", None))
        except Exception as e:
            log.warning("law search not ready: %s", e)

    def search(self, question: str, agent: str | None = None) -> dict:
        """agent: force a law agent ("salaried" ...); by default the orchestrator picks one."""
        from orchestrator import AGENTS
        if agent in AGENTS:
            chosen, confidence = AGENTS[agent], None
        else:
            chosen, confidence = self.orchestrator.pick(question)
        try:
            result = self._get().retrieve(question, top_k=TOP_K, question=question, agent=chosen.audience,
                                          pin_ids=list(chosen.pins) or None)
        except Exception as e:               # database missing, Ollama down, ...
            log.warning("law search unavailable: %s", e)
            return {"available": False, "answer": "The tax-law search isn't available right now.",
                    "citations": []}

        from retriever import section_label  # DRAG/search/retriever.py
        citations = []
        for i, c in enumerate(result.chunks, start=1):
            md = c.metadata or {}
            sec, title = section_label(md)
            page = md.get("page_range") or md.get("resolved_page")
            citations.append({
                "index": i,
                "chunk_id": c.chunk_id,
                "section_id": sec,
                "section_title": title,
                "source_document": md.get("source_document"),
                "page_range": str(page) if page is not None else None,
                "needs_verification": bool(c.needs_verification),
                "excerpt": _excerpt(c.text),
                "text": re.sub(r"\s+", " ", c.text or "").strip()[:TEXT_CHARS],
            })
        return {"available": True, "answer": None, "citations": citations,
                "agent": chosen.public(confidence), "note": chosen.note}
