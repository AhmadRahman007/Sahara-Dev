"""Where Nisaab finds SAHARA's reader on Modal (for AI suggestions on postings the keyword rules can't settle).

One place to set it: frontend/.env.local, the same SAHARA_READER_URL and SAHARA_READER_TOKEN Sahara uses.
services/nisaab/reader.env (NISAAB_AI_URL / NISAAB_AI_TOKEN) still works and wins if present.
Variables already set in the environment win over both files.
"""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTEND_ENV = HERE.parents[1] / "frontend" / ".env.local"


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
    """Sets NISAAB_AI_URL / NISAAB_AI_TOKEN if a file has them. Returns where they came from (for the start-up line)."""
    if os.environ.get("NISAAB_AI_URL") and os.environ.get("NISAAB_AI_TOKEN"):
        return "environment"
    own = _read(HERE / "reader.env")
    if own.get("NISAAB_AI_URL") and own.get("NISAAB_AI_TOKEN"):
        os.environ.setdefault("NISAAB_AI_URL", own["NISAAB_AI_URL"])
        os.environ.setdefault("NISAAB_AI_TOKEN", own["NISAAB_AI_TOKEN"])
        return "services/nisaab/reader.env"
    fe = _read(FRONTEND_ENV)
    if fe.get("SAHARA_READER_URL") and fe.get("SAHARA_READER_TOKEN"):
        os.environ.setdefault("NISAAB_AI_URL", fe["SAHARA_READER_URL"])
        os.environ.setdefault("NISAAB_AI_TOKEN", fe["SAHARA_READER_TOKEN"])
        return "frontend/.env.local"
    return ""
