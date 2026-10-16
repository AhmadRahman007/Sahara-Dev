"""
Ask SAHARA a law question from the terminal: the same path as a law question in the chat.

    cd backend
    python ask.py "Is my medical allowance taxable?"
    python ask.py "plot khareedne pe kitna advance tax lagta hai"

DRAG finds the law (SAHARA's search model + reranker, when DRAG/library/chroma_db_sahara exists), then the answer
model writes the answer only from those sections (Gemini with GEMINI_API_KEY in backend/.env). Prints which models
were used, the time taken, the answer and the sources.
"""
from __future__ import annotations

import sys
import time

import main                       # loads backend/.env and the import paths for DRAG and tax-Calculations
from brains import make_brain
from law import DragLawSearch


def ask(question: str) -> None:
    brain = make_brain()
    law = DragLawSearch()
    t = time.time()
    found = law.search(question)
    t_search = time.time() - t
    r = law._retriever
    if r is not None:
        print(f"search: {getattr(r, 'embed_model', None) or 'nomic-embed-text (Ollama)'}"
              f" + reranker: {getattr(r, 'reranker_name', None) or 'none'}   ({t_search:.1f}s)")
    if not found.get("available"):
        print(found.get("answer"))
        return
    cites = found["citations"]
    t = time.time()
    agent = found.get("agent") or {}
    print(f"agent: {agent.get('title', '?')}" + (f" ({agent['confidence']:.0%} sure)" if agent.get("confidence") else ""))
    answer = brain.answer_law(question, cites, agent.get("name"))
    print(f"answer model: {brain.name}" + (f"   ({time.time() - t:.1f}s)" if answer else "   (no answer model: sources only)"))
    print("\n" + (answer or "Here are the sections of the law that deal with this.") + "\n")
    for c in cites:
        print(f"  [{c['index']}] Section {c.get('section_id') or '?'}"
              f"{' - ' + c['section_title'] if c.get('section_title') else ''} ({c.get('source_document')})")
        print(f"      {(c.get('excerpt') or '')[:150]}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit('usage: python ask.py "your question"')
    ask(" ".join(sys.argv[1:]))
