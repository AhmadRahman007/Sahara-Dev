"""
The father agent: takes in every message from the user and decides where it goes.

    POST /message
        │
        ▼
    FatherAgent.handle(body)
        ├─ kind = "wealth" ──► Nisaab, the wealth statement advisor (advisor.py)
        ├─ kind = "vakil"  ──► Vakil, the tax-law assistant (vakil.py)
        ├─ kind = "form" (the board was submitted) ──► tax-Calculations: check → confirm → calculate
        └─ kind = "chat": Sahara, the filing conversation; the brain reads the message (brains.py)
              ├─ "answer"  ──► record the yes / no answer(s), ask the next question (intake.py)
              │                 └─ all answered ──► open the board
              ├─ "law"     ──► about the question on screen ("what is an arrear?"): DRAG law search with that
              │                 question as context, answered here, then back to the question;
              │                 any other law question while the questions are asked: sent to Vakil
              │                 (a link that opens Vakil with the question); on the board: answered here
              ├─ "chat"    ──► a short reply, then back to the question on screen
              └─ "unclear" ──► ask again

The brain only reads messages. It never calculates and never chooses a tax rule: every number comes
from tax-Calculations, and only a complete form the user has confirmed reaches the calculator.

The conversation state travels with every message (the frontend keeps it in the browser), so the
backend stores nothing about the user.
"""
from __future__ import annotations

import re
from typing import Any, Literal, Optional, Protocol

from pydantic import ValidationError

from brains import Brain, Context, RuleBrain
from form import TaxForm, check, run          # tax-Calculations
from intake import gate_handoff, next_question, open_questions, record, script

Route = Literal["intake", "law", "chat", "board", "confirm", "calculator", "handoff", "wealth", "vakil"]


class LawSearch(Protocol):
    def search(self, question: str) -> dict: ...


# A law question that points at the question on screen ("is se kya farq parega?", "does this include my wife's
# gold?"): the search and the answer model then get that question too, or they'd only see "is se kya farq parega".
REFERS = re.compile(r"\b(it|this|that|these|those|ye|yeh|wo|woh|is ?se|us ?se|isse|usse|ussy|ussay|iss|uss|iska|iski|"
                    r"iske|uska|uski|uske|isko|usko|farq|faraq|fark|farak|difference|matter|affect|asar|zaroori)\b",
                    re.I)


def about_the_question(text: str, turn_question: Optional[str], pending: Optional[dict]) -> bool:
    """Is this law question about the question on screen?"""
    if not pending:
        return False
    if turn_question and turn_question.strip() != text.strip():
        return True                                    # "what do you mean?": the router asked about the question
    return bool(REFERS.search(text))


VAKIL_REDIRECT = ("That's a general tax-law question, so it isn't part of your filing. Ask Vakil, SAHARA's tax-law "
                  "assistant: he answers it with the sections of the law, and your filing stays right here."
                  "\n\nNow, back to your return:")


def _response(route: Route, reply: str, state: dict, **extra: Any) -> dict:
    out = {"route": route, "reply": reply, "question": None, "state": state,
           "law": None, "board": None, "result": None, "handoff_reason": None, "wealth": None, "vakil": None}
    out.update(extra)
    return out


class FatherAgent:
    def __init__(self, brain: Optional[Brain] = None, law: Optional[LawSearch] = None):
        self.brain: Brain = brain or RuleBrain()
        if law is None:
            from law import DragLawSearch
            law = DragLawSearch()
        self.law: LawSearch = law
        from advisor import Nisaab
        from vakil import Vakil
        self.nisaab = Nisaab(self.brain, law)         # the wealth statement advisor (kind = "wealth")
        self.vakil = Vakil(self.brain, law)           # the tax-law assistant (kind = "vakil")

    # ------------------------------------------------------------------------------------------
    def handle(self, body: dict) -> dict:
        if body.get("kind") == "wealth":               # Nisaab has his own conversation
            out = self.nisaab.handle(body, dict(body.get("state") or {}))
            return _response("wealth", out["reply"], out["state"], wealth=out["wealth"])
        if body.get("kind") == "vakil":                # Vakil has his own conversation
            out = self.vakil.handle(body.get("text") or "", dict(body.get("state") or {}))
            return _response("vakil", out["reply"], out["state"], law=out["law"])
        state = dict(body.get("state") or {})
        state.setdefault("phase", "questions")
        state.setdefault("form", {"gates": {}, "answers": {}})

        if state["phase"] == "done":
            return _response("handoff", "This return can't be prepared here. Please consult a tax adviser.",
                             state, handoff_reason=state.get("handoff_reason"))

        if body.get("kind") == "form":
            return self._board_submitted(body.get("form") or {}, state)

        text = (body.get("text") or "").strip()
        pending = next_question(state["form"]) if state["phase"] == "questions" else None

        if not text:                                   # start, or resume after a reload
            if state["phase"] == "questions" and pending is None:
                return self._open_board(state)
            if state["phase"] == "questions":
                return _response("intake", "Assalam o Alaikum! I'm Sahara, your filing assistant. I'll help you "
                                           "file your tax return for 2026. First, a few quick yes / no questions.",
                                 state, question=pending)
            return _response("board", "Welcome back. Your board is below.", state,
                             board=self._board_payload(state))

        ctx = Context(phase=state["phase"], pending=pending,
                      open_questions=open_questions(state["form"]) if state["phase"] == "questions" else {})
        turn = self.brain.route(text, ctx)

        if turn.kind == "law":
            if about_the_question(text, turn.law_question, pending):
                return self._law(turn.law_question or text, state, pending, user_text=text, on_screen=pending)
            if pending:                                # not about this filing's questions: Vakil's job
                return _response("chat", VAKIL_REDIRECT, state, question=pending, vakil={"question": text})
            return self._law(turn.law_question or text, state, pending)
        if turn.kind == "chat":
            return _response("chat", (turn.reply or "") + self._back_to(state, pending), state, question=pending)
        if turn.kind == "answer" and state["phase"] == "questions":
            return self._answers(turn.answers, state)
        if state["phase"] == "calculated":
            return _response("chat", "Your tax is calculated. You can change anything on the board and check "
                                     "again, or ask me about the tax law.", state)
        if state["phase"] != "questions":
            return _response("chat", "Fill in the board and press Check when you're ready. You can also ask "
                                     "me anything about the tax law.", state)
        return _response("intake", "Sorry, I didn't catch that. Please answer yes or no, or ask me a question.",
                         state, question=pending)

    # ------------------------------------------------------------------------------------------
    @staticmethod
    def _back_to(state: dict, pending: Optional[dict]) -> str:
        if pending:
            return "\n\nNow, back to your return:"
        if state["phase"] in ("board", "confirm"):
            return "\n\nWhen you're ready, carry on with your board."
        return ""

    def _law(self, question: str, state: dict, pending: Optional[dict], user_text: Optional[str] = None,
             on_screen: Optional[dict] = None) -> dict:
        """question: what to search for. With on_screen (the user asked about the question on screen), the search
        also gets that question's words, and the answer model gets it as context with the user's own message."""
        context = on_screen["text"] if on_screen else None
        query = f"{context} {question}" if context and question == user_text else question
        found = self.law.search(query)           # the orchestrator picks the law agent (law.py, orchestrator.py)
        citations = found.get("citations") or []
        agent = (found.get("agent") or {}).get("name")
        answer = found.get("answer") if not citations else \
            self.brain.answer_law(user_text or question, citations, agent, context)
        if not answer:
            answer = ("Here are the sections of the law that deal with this." if citations else
                      found.get("answer") or "I couldn't find that in the tax law I have.")
        if citations and found.get("note"):
            answer += "\n\n" + found["note"]
        public = {**found, "answer": answer,
                  "citations": [{k: v for k, v in c.items() if k != "text"} for c in citations]}
        return _response("law", answer + self._back_to(state, pending), state, law=public, question=pending)

    def _answers(self, answers: dict[str, bool], state: dict) -> dict:
        form = state["form"]
        order = [f"{s}.{k}" for s, k, _ in script({**form, "answers": {**form.get("answers", {}),
                                                                       "filed_last_year": True}})]
        recorded = 0
        for qid in sorted(answers, key=lambda q: order.index(q) if q in order else len(order)):
            recorded += record(form, qid, answers[qid])
            reason = gate_handoff(form)
            if reason:
                state["phase"], state["handoff_reason"] = "done", reason
                return _response("handoff", reason, state, handoff_reason=reason)
        nq = next_question(form)
        if nq is None:
            return self._open_board(state)
        return _response("intake", "Got it." if recorded <= 1 else f"Got it, that answers {recorded} questions.",
                         state, question=nq)

    # ------------------------------------------------------------------------------------------
    @staticmethod
    def _board_payload(state: dict, form_data: Optional[dict] = None, errors: Optional[list] = None) -> dict:
        base = {"gates": state["form"].get("gates", {}), "answers": state["form"].get("answers", {})}
        form = TaxForm.model_validate(base)
        c = check(form)
        return {"answers": base["answers"], "form": form_data,
                "missing": [{"field": i.field, "message": i.message} for i in c.missing + c.wealth_missing],
                "errors": errors or [], "warnings": []}

    def _open_board(self, state: dict) -> dict:
        state["phase"] = "board"
        return _response("board", "That's all the questions, thank you. Now let's fill in your board: upload "
                                  "the documents listed and complete the fields. Everything stays in your "
                                  "browser until you press Check.", state, board=self._board_payload(state))

    def _board_submitted(self, form_data: dict, state: dict) -> dict:
        """Check the board with the form layer and calculate when it is complete and confirmed."""
        if state["phase"] == "questions":
            return _response("intake", "Please answer the questions first.", state,
                             question=next_question(state["form"]))
        # The yes / no answers from the chat always win over anything the board sends.
        merged = {**form_data, "gates": {**form_data.get("gates", {}), **state["form"].get("gates", {})},
                  "answers": {**form_data.get("answers", {}), **state["form"].get("answers", {})}}
        try:
            form = TaxForm.model_validate(merged)
        except ValidationError as e:
            errors = [{"field": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()]
            payload = self._board_payload(state, form_data, errors)
            payload["missing"] = []
            return _response("board", "Some entries aren't valid. Please fix them.", state, board=payload)

        result = run(form)
        status = result["status"]
        if status == "handoff":
            state["phase"], state["handoff_reason"] = "done", result["handoff_reason"]
            return _response("handoff", result["handoff_reason"], state, handoff_reason=result["handoff_reason"],
                             result=result)
        # The wealth statement is part of the return: the summary is only shown once it is filled in too.
        if status in ("incomplete", "invalid") or result["wealth_missing"]:
            n = len(result["missing"]) + len(result["wealth_missing"]) + len(result["errors"])
            return _response("board", f"Almost there: {n} thing{'s' if n != 1 else ''} still need{'' if n != 1 else 's'} "
                                      "your attention. They're marked on the board.", state,
                             board={"answers": state["form"].get("answers", {}), "form": form_data,
                                    "missing": result["missing"] + result["wealth_missing"],
                                    "errors": result["errors"], "warnings": result["warnings"]},
                             result=result)
        if status == "needs_confirmation":
            state["phase"] = "confirm"
            return _response("confirm", "Everything is filled in. Please check this summary carefully. If it's "
                                        "right, confirm and I'll calculate your tax.", state, result=result)
        state["phase"] = "calculated"
        outcome = result["tax"]["outcome"]
        balance = abs(result["tax"]["balance"])
        reply = (f"You overpaid Rs {balance:,.0f} in tax this year. It shows as a refund in your return, but FBR "
                 "doesn't pay it automatically: you can apply for it in IRIS within three years (s.170)."
                 if outcome == "refund" else
                 f"You need to pay Rs {balance:,.0f} before you file your return." if outcome == "payable" else
                 "Nothing to pay: the tax already deducted covers your tax for the year.")
        if result.get("draft"):
            reply += " Below it is your IRIS filing draft: what to enter on each IRIS screen and the documents to keep."
        return _response("calculator", reply, state, result=result)
