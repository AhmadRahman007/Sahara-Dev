"""
The father agent's router: decides what each chat message is. No LLM is used here.

    route(text, ctx) -> Turn
        "answer"   the yes / no answer(s): to the question on screen, and to other open questions it names
        "law"      a question about tax law (or "what do you mean?")  -> DRAG search, then the answer model
        "chat"     greeting, thanks, off topic                        -> a short reply
        "unclear"  not sure what it is                                -> ask again

SAHARA's trained classifier (classifier.py, model in backend/models/sahara-router.json, trained in
training/router/) when its file is there; the keyword rules (brains.RuleBrain) otherwise, or with SAHARA_ROUTER=rules
in backend/.env. The classifier itself falls back to the rules when it is unsure.
"""
from __future__ import annotations

import logging
import os
from typing import Protocol

from brains import Context, RuleBrain, Turn
from classifier import MODEL_PATH, load_router

log = logging.getLogger("sahara.router")


class Router(Protocol):
    name: str

    def route(self, text: str, ctx: Context) -> Turn: ...


def make_router() -> Router:
    if os.environ.get("SAHARA_ROUTER", "").strip().lower() == "rules":
        return RuleBrain()
    router = load_router(MODEL_PATH)
    if router is None:
        log.warning("router model %s not found: using the keyword rules", MODEL_PATH)
        return RuleBrain()
    return router
