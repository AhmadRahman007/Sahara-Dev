"""Amanat uses the SAME settings as the rest of SAHARA, from frontend/.env.local:

    SAHARA_LLM_PROVIDER / SAHARA_LLM_API_KEY / SAHARA_LLM_MODEL / SAHARA_LLM_BASE_URL / SAHARA_LLM_REASONING
        the language model Vakil uses (today: Gemini through its OpenAI-compatible endpoint)
    SAHARA_KB_URL
        Laiba's law knowledge base (kb_api.py, default http://127.0.0.1:8010): Amanat uses its /calculate for the
        TY2027 salaried slabs and /retrieve to check tax sections. Read-only.

Variables already set in the environment win over the file (same rule as services/nisaab/reader_env.py)."""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTEND_ENV = HERE.parents[2] / "frontend" / ".env.local"
KEYS = ("SAHARA_LLM_PROVIDER", "SAHARA_LLM_API_KEY", "SAHARA_LLM_MODEL", "SAHARA_LLM_BASE_URL",
        "SAHARA_LLM_REASONING", "SAHARA_KB_URL")


def _read(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load() -> str:
    """Copy the shared settings into the environment (env wins). Returns where they came from."""
    fe = _read(FRONTEND_ENV)
    used = False
    for k in KEYS:
        if not os.environ.get(k) and fe.get(k):
            os.environ[k] = fe[k]
            used = True
    return "frontend/.env.local" if used else ("environment" if os.environ.get("SAHARA_LLM_API_KEY") else "")


def llm() -> dict | None:
    """Same rules as frontend/lib/llm.ts llmConfig()."""
    provider = os.environ.get("SAHARA_LLM_PROVIDER", "").strip().lower()
    key = os.environ.get("SAHARA_LLM_API_KEY", "").strip()
    if not key or provider not in ("anthropic", "openai"):
        return None
    model = os.environ.get("SAHARA_LLM_MODEL", "").strip() or ("claude-sonnet-5-5" if provider == "anthropic" else "")
    if not model:
        return None
    base = os.environ.get("SAHARA_LLM_BASE_URL", "").strip() or (
        "https://api.anthropic.com" if provider == "anthropic" else "https://api.openai.com/v1")
    return dict(provider=provider, key=key, model=model, base_url=base.rstrip("/"),
                reasoning=os.environ.get("SAHARA_LLM_REASONING", "minimal").strip() or "minimal")


def kb_url() -> str:
    return os.environ.get("SAHARA_KB_URL", "http://127.0.0.1:8010").rstrip("/")
