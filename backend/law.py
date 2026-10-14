"""
Law search through DRAG (the tax-law library in ../DRAG).

Uses DRAG's retriever to find the sections of the law closest to the user's question and returns
them as citations with a short excerpt. The father agent's brain writes the answer from these
sections (Claude when an API key is set; otherwise the sections are shown as they are).

DRAG needs:
  - the law database: set CHROMA_PATH to a filled chroma_db folder
    (e.g. DRAG/chroma_db_backup_20261009_142106 until DRAG/chroma_db is rebuilt)
  - Ollama running with the nomic-embed-text model (search embeddings)
If either is missing, search() says the law search is unavailable instead of failing the request.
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
    def __init__(self, retriever=None):
        self._retriever = retriever          # created on first use, so the server starts without DRAG

    def _get(self):
        if self._retriever is None:
            from retriever import Retriever  # DRAG/agents/retriever.py
            self._retriever = Retriever()
        return self._retriever

    def search(self, question: str) -> dict:
        try:
            result = self._get().retrieve(question, top_k=TOP_K, question=question)
        except Exception as e:               # database missing, Ollama down, ...
            log.warning("law search unavailable: %s", e)
            return {"available": False, "answer": "The tax-law search isn't available right now.",
                    "citations": []}

        from base_agent import section_label  # DRAG/agents/base_agent.py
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
        return {"available": True, "answer": None, "citations": citations}
