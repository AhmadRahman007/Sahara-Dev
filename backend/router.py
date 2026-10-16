"""
The father agent's router: decides what each chat message is. No LLM is used here.

    route(text, ctx) -> Turn
        "answer"   the yes / no answer to the question on screen
        "law"      a question about tax law       -> DRAG search, then the answer model writes the answer
        "chat"     small talk (greeting, thanks)  -> a short reply
        "unclear"  can't tell                      -> ask again

TODAY: the keyword rules (brains.RuleBrain), English and Roman Urdu ("haan", "nahi", "ji").

SLOT FOR SAHARA'S TRAINED CLASSIFIER: when it is trained, put it in DRAG/models/sahara-router and return it from
make_router() below. It only needs a `name` and `route(text, ctx) -> Turn` (see brains.Turn and brains.Context).
Nothing else in the backend changes: the father agent (agent.py) calls brain.route(), and the brain calls this.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from brains import Context, RuleBrain, Turn

CLASSIFIER_PATH = Path(__file__).resolve().parent.parent / "DRAG" / "models" / "sahara-router"


class Router(Protocol):
    name: str

    def route(self, text: str, ctx: Context) -> Turn: ...


def make_router() -> Router:
    # ---- the trained classifier goes here --------------------------------------------------------------
    # if CLASSIFIER_PATH.exists():
    #     from classifier import ClassifierRouter      # to be written with the classifier
    #     return ClassifierRouter(CLASSIFIER_PATH, fallback=RuleBrain())
    # ------------------------------------------------------------------------------------------------------
    return RuleBrain()
