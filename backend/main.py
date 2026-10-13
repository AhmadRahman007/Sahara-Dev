"""
SAHARA backend: ONE endpoint for the whole filing conversation.

    POST /message   every message from the user, plus the conversation state
    GET  /health    is the server up

Run (from this folder):
    pip install -r requirements.txt
    uvicorn main:app --host 127.0.0.1 --port 8000

It uses the two engines next to it, unchanged:
    ../tax-Calculations   form checks and the tax calculator
    ../DRAG               tax-law search (see law.py for what it needs to run)

Request bodies are never logged: they contain the user's figures.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Literal, Optional

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "tax-Calculations", ROOT / "DRAG" / "agents"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi import FastAPI                                     # noqa: E402
from fastapi.middleware.cors import CORSMiddleware              # noqa: E402
from pydantic import BaseModel, Field                           # noqa: E402

from conversation import Decider, LawSearch, RuleDecider, handle_message   # noqa: E402
from law import DragLawSearch                                   # noqa: E402


class MessageIn(BaseModel):
    kind: Literal["chat", "form"] = "chat"
    text: str = Field(default="", max_length=2000)      # what the user typed (kind = "chat")
    form: Optional[dict[str, Any]] = None                # the board, filled in (kind = "form")
    state: dict[str, Any] = Field(default_factory=dict)  # returned by the previous reply; {} to start


class MessageOut(BaseModel):
    route: Literal["intake", "law", "board", "confirm", "calculator", "handoff"]
    reply: str
    question: Optional[dict[str, Any]] = None
    state: dict[str, Any]
    law: Optional[dict[str, Any]] = None
    board: Optional[dict[str, Any]] = None
    result: Optional[dict[str, Any]] = None
    handoff_reason: Optional[str] = None


def create_app(decider: Optional[Decider] = None, law: Optional[LawSearch] = None) -> FastAPI:
    app = FastAPI(title="SAHARA backend")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.environ.get("SAHARA_ALLOWED_ORIGINS",
                                     "http://localhost:3000,http://127.0.0.1:3000").split(","),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.state.decider = decider or RuleDecider()
    app.state.law = law or DragLawSearch()

    @app.get("/health")
    def health():
        return {"status": "ok", "decider": type(app.state.decider).__name__}

    @app.post("/message", response_model=MessageOut)
    def message(body: MessageIn):
        return handle_message(body.model_dump(), app.state.decider, app.state.law)

    return app


app = create_app()
