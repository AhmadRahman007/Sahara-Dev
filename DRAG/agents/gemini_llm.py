"""
gemini_llm.py  (put in DRAG/agents/)

Google Gemini as the answer model for the DRAG agents.

The agents take their model as `llm`: a function from a list of chat messages
({"role": "system" | "user" | "assistant", "content": str}) to the reply text (see base_agent.py).
This file only provides that function; nothing else in the agents changes.

    from gemini_llm import make_gemini_llm
    llm = make_gemini_llm()            # None when GEMINI_API_KEY is not set
    Orchestrator(llm=llm)

Needs:  pip install google-genai, and GEMINI_API_KEY in the environment (or in backend/.env).
Model:  GEMINI_MODEL (default gemini-2.5-flash).

Privacy: the agents send the user's question and the retrieved law text. CNIC, phone, e-mail, IBAN
and long account numbers are removed from the messages before they are sent. On Gemini's free
tier, Google may use what it is sent to improve its products.
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Optional

DEFAULT_MODEL = "gemini-2.5-flash"

_REDACTIONS = [
    (re.compile(r"\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b", re.I), "[IBAN]"),
    (re.compile(r"\b\d{5}-?\d{7}-?\d\b"), "[CNIC]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"(?:\+92|0092|\b0)3\d{2}[\s-]?\d{7}\b"), "[PHONE]"),
    (re.compile(r"\b\d{10,}\b"), "[NUMBER]"),
]


def redact(text: str) -> str:
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def to_gemini(messages: list[dict]) -> tuple[str, list[dict]]:
    """Chat messages -> (system instruction, Gemini contents). Gemini calls the assistant 'model'."""
    system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system")
    contents = [{"role": "model" if m.get("role") == "assistant" else "user",
                 "parts": [{"text": redact(m.get("content", ""))}]}
                for m in messages if m.get("role") != "system"]
    return system, contents


def _key_from_backend_env() -> Optional[str]:
    """The same key the SAHARA backend uses (backend/.env), so it is only written down once."""
    from pathlib import Path
    env = Path(__file__).resolve().parents[2] / "backend" / ".env"
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    except OSError:
        pass
    return None


def make_gemini_llm(client: Any = None, model: Optional[str] = None,
                    temperature: float = 0.2) -> Optional[Callable[[list[dict]], str]]:
    """The `llm` function for the agents, or None if no Gemini key is set (agents then run without a model)."""
    if client is None:
        key = os.environ.get("GEMINI_API_KEY") or _key_from_backend_env()
        if not key:
            return None
        from google import genai
        client = genai.Client(api_key=key)
    model_name = model or os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    def llm(messages: list[dict]) -> str:
        from google.genai import types
        system, contents = to_gemini(messages)
        reply = client.models.generate_content(
            model=model_name, contents=contents,
            config=types.GenerateContentConfig(system_instruction=system or None, temperature=temperature),
        )
        return reply.text or ""

    llm.model_name = model_name  # type: ignore[attr-defined]   # shown by /health
    return llm
