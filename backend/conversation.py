"""
The conversation behind POST /message.

Every message from the user comes here with the conversation `state` the previous reply returned.
This module decides what to do with it:

    question about tax law          -> route "law"         (DRAG search; then re-ask the pending question)
    answer to the pending question  -> route "intake"      (record it, ask the next question)
    all questions answered          -> route "board"       (open the board: documents and fields to fill)
    board submitted (kind = "form") -> route "board" / "confirm" / "calculator"  (tax-Calculations form layer)
    a gate answer out of scope      -> route "handoff"

Today the decision is made by simple rules (`RuleDecider`). The Claude API plugs in tomorrow by
providing another decider with the same `decide()` method, so the routing contract stays the same.
The calculator is never called by the decider: only a complete, confirmed form reaches it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Optional, Protocol

from pydantic import ValidationError

from form import GATES, QUESTIONS, TaxForm, check, run    # tax-Calculations

Route = Literal["intake", "law", "board", "confirm", "calculator", "handoff"]

# ----------------------------------------------------------------------------------------------
# The intake script: gates first, then the 11 base questions (and one follow-up)
# ----------------------------------------------------------------------------------------------
FOLLOW_UPS = {"filed_on_time": "Did you file last year's return on time?"}


def script(form: dict) -> list[tuple[str, str, str]]:
    """(section, key, question text) in the order they are asked, given the answers so far."""
    steps = [("gates", k, q) for k, (q, _, _) in GATES.items()]
    for key, q in QUESTIONS.items():
        steps.append(("answers", key, q))
        if key == "filed_last_year" and form.get("answers", {}).get("filed_last_year") is True:
            steps.append(("answers", "filed_on_time", FOLLOW_UPS["filed_on_time"]))
    return steps


def next_question(form: dict) -> Optional[tuple[str, str, str]]:
    for section, key, text in script(form):
        if form.get(section, {}).get(key) is None:
            return section, key, text
    return None


def gate_handoff(form: dict) -> Optional[str]:
    for key, (_, stop_when, reason) in GATES.items():
        if form.get("gates", {}).get(key) == stop_when:
            return reason
    return None


# ----------------------------------------------------------------------------------------------
# Deciding what a message is (rule-based for now; Claude replaces this)
# ----------------------------------------------------------------------------------------------
@dataclass
class Decision:
    kind: Literal["answer", "question", "unclear"]
    value: Optional[bool] = None       # for "answer": the yes / no


class Decider(Protocol):
    def decide(self, text: str, pending_question: Optional[str]) -> Decision: ...


YES = {"yes", "y", "yeah", "yep", "yup", "sure", "haan", "han", "ha", "ji", "jee", "jii", "correct", "right",
       "true", "affirmative", "ok", "okay"}
NO = {"no", "n", "nope", "nah", "nahi", "nahin", "na", "never", "none", "false", "not"}
QUESTION_WORDS = {"what", "how", "why", "when", "which", "who", "where", "can", "could", "should", "would",
                  "is", "are", "does", "do", "will", "kya", "kaise", "kab", "kyun", "kitna", "kitni"}


class RuleDecider:
    """Yes / no answers are recorded; anything phrased as a question goes to the law search."""

    def decide(self, text: str, pending_question: Optional[str]) -> Decision:
        t = text.strip().lower()
        words = re.findall(r"[a-z']+", t)
        if not words:
            return Decision("unclear")
        if "?" in t or (words[0] in QUESTION_WORDS and len(words) > 3):
            return Decision("question")
        first = words[0]
        has_no = first in NO or t.startswith(("i didn't", "i did not", "i don't", "i do not", "i'm not",
                                               "i am not", "i haven't", "i have not", "i wasn't"))
        has_yes = not has_no and (first in YES or t.startswith(("i did", "i do", "i am", "i have", "i was")))
        if has_yes and not has_no:
            return Decision("answer", True)
        if has_no and not has_yes:
            return Decision("answer", False)
        return Decision("unclear")


# ----------------------------------------------------------------------------------------------
# Law search (DRAG) - injected, so the conversation works and tests run without DRAG running
# ----------------------------------------------------------------------------------------------
class LawSearch(Protocol):
    def search(self, question: str) -> dict: ...


# ----------------------------------------------------------------------------------------------
# Handling one message
# ----------------------------------------------------------------------------------------------
def _ask(form: dict) -> Optional[dict]:
    nq = next_question(form)
    if nq is None:
        return None
    section, key, text = nq
    return {"id": f"{section}.{key}", "text": text, "options": ["yes", "no"]}


def _response(route: Route, reply: str, state: dict, **extra: Any) -> dict:
    out = {"route": route, "reply": reply, "question": None, "state": state,
           "law": None, "board": None, "result": None, "handoff_reason": None}
    out.update(extra)
    return out


def _open_board(state: dict) -> dict:
    state["phase"] = "board"
    form = TaxForm.model_validate({"gates": state["form"].get("gates", {}),
                                   "answers": state["form"].get("answers", {})})
    c = check(form)
    missing = [{"field": i.field, "message": i.message} for i in c.missing + c.wealth_missing]
    return _response("board", "Thanks, that's all the questions. Now add your documents and fill in the "
                              "details on the board. I'll check everything before calculating.",
                     state, board={"form": form.model_dump(mode="json", exclude_none=True),
                                   "missing": missing})


def handle_message(body: dict, decider: Decider, law: LawSearch) -> dict:
    state = dict(body.get("state") or {})
    state.setdefault("phase", "questions")
    state.setdefault("form", {"gates": {}, "answers": {}})

    if body.get("kind") == "form":
        return _handle_board(body.get("form") or {}, state)

    text = (body.get("text") or "").strip()
    pending = _ask(state["form"]) if state["phase"] == "questions" else None

    if state["phase"] == "done":
        return _response("handoff", "This return can't be prepared here. Please consult a tax adviser.",
                         state, handoff_reason=state.get("handoff_reason"))

    if not text:                                    # start (or resume) the conversation
        if pending is None:
            return _open_board(state)
        return _response("intake", "Let's get started. I'll ask a few yes / no questions first.",
                         state, question=pending)

    decision = decider.decide(text, pending["text"] if pending else None)

    if decision.kind == "question" or (state["phase"] == "board" and decision.kind != "answer"):
        found = law.search(text)
        reply = found.get("answer") or ("Here is what the law says." if found.get("citations")
                                         else "I couldn't find that in the tax law I have.")
        if pending:
            reply += " Now, back to your return:"
        return _response("law", reply, state, law=found, question=pending)

    if state["phase"] == "board":
        return _response("board", "Please fill in the board and submit it when you're ready.", state)

    if decision.kind == "unclear" or pending is None:
        return _response("intake", "Please answer yes or no.", state, question=pending)

    section, key = pending["id"].split(".", 1)
    state["form"].setdefault(section, {})[key] = decision.value
    if key == "filed_last_year" and decision.value is False:
        state["form"]["answers"].pop("filed_on_time", None)

    reason = gate_handoff(state["form"])
    if reason:
        state["phase"], state["handoff_reason"] = "done", reason
        return _response("handoff", reason, state, handoff_reason=reason)

    nq = _ask(state["form"])
    if nq is None:
        return _open_board(state)
    return _response("intake", "Got it.", state, question=nq)


def _handle_board(form_data: dict, state: dict) -> dict:
    """The board was submitted: check it with the form layer and calculate when ready."""
    # The yes / no answers from the chat always win over anything the board sends.
    merged = {**form_data, "gates": {**form_data.get("gates", {}), **state["form"].get("gates", {})},
              "answers": {**form_data.get("answers", {}), **state["form"].get("answers", {})}}
    try:
        form = TaxForm.model_validate(merged)
    except ValidationError as e:
        errors = [{"field": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()]
        return _response("board", "Some entries aren't valid. Please fix them.", state,
                         board={"form": form_data, "missing": [], "errors": errors})

    result = run(form)
    status = result["status"]
    if status == "handoff":
        state["phase"], state["handoff_reason"] = "done", result["handoff_reason"]
        return _response("handoff", result["handoff_reason"], state, handoff_reason=result["handoff_reason"],
                         result=result)
    if status in ("incomplete", "invalid"):
        return _response("board", "A few things still need your attention.", state,
                         board={"form": form.model_dump(mode="json", exclude_none=True),
                                "missing": result["missing"] + result["wealth_missing"],
                                "errors": result["errors"]}, result=result)
    if status == "needs_confirmation":
        return _response("confirm", "Please check this summary. If it's right, confirm and I'll calculate.",
                         state, result=result)
    state["phase"] = "calculated"
    outcome = result["tax"]["outcome"]
    balance = abs(result["tax"]["balance"])
    reply = (f"Your refund is Rs {balance:,.0f}." if outcome == "refund" else
             f"You have Rs {balance:,.0f} to pay with your return." if outcome == "payable" else
             "Nothing to pay and no refund.")
    return _response("calculator", reply, state, result=result)
