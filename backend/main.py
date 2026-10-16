"""
SAHARA backend: ONE endpoint for the whole filing conversation.

    POST /message   every message from the user, plus the conversation state
    GET  /health    is the server up

Run (from this folder):
    pip install -r requirements.txt
    uvicorn main:app --host 127.0.0.1 --port 8000

Every message goes to the father agent (agent.py), which decides where it goes: the intake questions,
the DRAG law search, or the board and the calculator. What a message is gets decided by router.py (SAHARA's
trained classifier, classifier.py; never an LLM). Law answers are written by Gemini (GEMINI_API_KEY in
backend/.env) from the sections found by DRAG with SAHARA's trained search model and reranker.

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
for p in (ROOT / "tax-Calculations", ROOT / "DRAG" / "search"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi import FastAPI                                     # noqa: E402
from fastapi.middleware.cors import CORSMiddleware              # noqa: E402
from pydantic import BaseModel, Field                           # noqa: E402

from agent import FatherAgent, LawSearch                        # noqa: E402
from brains import Brain, load_env, make_brain                  # noqa: E402

load_env(Path(__file__).resolve().parent / ".env")              # GEMINI_API_KEY (law answers), optional others


class MessageIn(BaseModel):
    kind: Literal["chat", "form", "wealth", "vakil"] = "chat"
    text: str = Field(default="", max_length=2000)      # what the user typed (kind = "chat")
    form: Optional[dict[str, Any]] = None                # the board, filled in (kind = "form")
    wealth: Optional[dict[str, Any]] = None              # Nisaab's workspace (kind = "wealth")
    state: dict[str, Any] = Field(default_factory=dict)  # returned by the previous reply; {} to start


class MessageOut(BaseModel):
    route: Literal["intake", "law", "chat", "board", "confirm", "calculator", "handoff", "wealth", "vakil"]
    reply: str
    question: Optional[dict[str, Any]] = None
    state: dict[str, Any]
    law: Optional[dict[str, Any]] = None
    board: Optional[dict[str, Any]] = None
    result: Optional[dict[str, Any]] = None
    handoff_reason: Optional[str] = None
    wealth: Optional[dict[str, Any]] = None              # Nisaab's check: gap, findings, tips, handover
    vakil: Optional[dict[str, Any]] = None               # filing chat: {"question"} to ask Vakil instead


def create_app(brain: Optional[Brain] = None, law: Optional[LawSearch] = None, warm_up: bool = False) -> FastAPI:
    """warm_up: load the law search and its models in the background now, so the first law question doesn't
    wait for them (the server itself starts at once)."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # runs when the server starts (uvicorn), not when the app object is merely created (tests)
        if warm_up and hasattr(app.state.agent.law, "warm_up"):
            import threading
            threading.Thread(target=app.state.agent.law.warm_up, daemon=True).start()
        yield

    app = FastAPI(title="SAHARA backend", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.environ.get("SAHARA_ALLOWED_ORIGINS",
                                     "http://localhost:3000,http://127.0.0.1:3000").split(","),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.state.agent = FatherAgent(brain or make_brain(), law)

    @app.get("/health")
    def health():
        return {"status": "ok", "brain": app.state.agent.brain.name}

    @app.post("/message", response_model=MessageOut)
    def message(body: MessageIn):
        return app.state.agent.handle(body.model_dump())

    return app


app = create_app(warm_up=True)
