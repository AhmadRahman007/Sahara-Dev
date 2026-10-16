"""
Vakil: SAHARA's tax-law assistant (kind = "vakil"). A separate chat from the filing (Sahara) and the wealth
statement (Nisaab): ask anything about Pakistani income tax law, including your own scenarios.

    message ─► router (trained classifier): greeting / thanks / off topic get a short reply; anything else is a
               law question
            ─► a follow-up ("and if I'm a non-filer?", "is pe kitna lagega?") is searched together with the
               previous question, so the search knows what it refers to
            ─► orchestrator (trained classifier) picks the law agent: salaried / business / freelancer / general
            ─► DRAG search (SAHARA's search model + reranker, the agent's tag filter)
            ─► Gemini writes the answer from those sections only, with the last few questions and answers of the
               conversation as context ("context-aware"), in the user's language

The conversation travels in `state` like the filing chat's: {"history": [{"q", "a"}, ...]} (the last few turns),
so the backend stores nothing.
"""
from __future__ import annotations

import re
from typing import Any

from brains import Context

HISTORY_TURNS = 4            # questions and answers kept as context
ANSWER_CHARS = 700           # of each earlier answer
GREETING = ("Assalam o Alaikum! I'm Vakil, SAHARA's tax-law assistant. Ask me anything about Pakistani income tax "
            "law, or describe your situation: \"I sold a plot I bought in 2022, how much tax?\", \"YouTube ki earning "
            "pe tax?\". I answer from the Income Tax Ordinance, with the sections I used.")
OFFTOPIC = ("I can only help with Pakistani income tax law. Ask me about salary, property, vehicles, filing, "
            "freelancing, business tax ...")
EMPTY = "Ask me anything about Pakistani income tax law."

# A follow-up leans on the previous question ("and what if ...", "is pe", "uska", "same for a car?").
FOLLOW_UP = re.compile(r"^\s*(and|aur|but|lekin|what if|agar|then|to phir|phir|also|same|ok and|or)\b|"
                       r"\b(it|this|that|these|those|ye|yeh|wo|woh|is ?pe|us ?pe|is ?se|us ?se|iska|iski|iske|uska|"
                       r"uski|uske|isko|usko|instead|in that case|same)\b", re.I)


def is_follow_up(text: str, history: list[dict]) -> bool:
    if not history:
        return False
    return bool(FOLLOW_UP.search(text)) or len(re.findall(r"\w+", text)) <= 4


class Vakil:
    def __init__(self, brain: Any, law: Any):
        self.brain = brain       # routes (trained classifier) and writes (Gemini)
        self.law = law           # DragLawSearch: orchestrator + agents + DRAG

    def handle(self, text: str, state: dict) -> dict:
        history = [h for h in (state.get("history") or []) if isinstance(h, dict) and h.get("q")]
        text = (text or "").strip()
        if not text:
            return {"reply": GREETING, "state": {"history": history}, "law": None}

        turn = self.brain.route(text, Context("vakil", None, {}))
        from classifier import HELP_REPLY
        if turn.kind == "chat" and turn.reply == HELP_REPLY:
            turn = turn.__class__("law", law_question=text)   # "what do you mean?": about the last answer
        if turn.kind == "chat":                     # greeting, thanks, off topic: the router's own reply
            reply = turn.reply or EMPTY
            if "only help with your income tax return" in reply:
                reply = OFFTOPIC
            return {"reply": reply, "state": {"history": history}, "law": None}
        if turn.kind == "unclear" and not re.search(r"[a-z]{3,}", text, re.I):
            return {"reply": EMPTY, "state": {"history": history}, "law": None}

        # everything else is a question about the law
        query = f"{history[-1]['q']} {text}" if is_follow_up(text, history) else text
        found = self.law.search(query)
        citations = found.get("citations") or []
        agent = (found.get("agent") or {}).get("name")
        answer = None
        if citations:
            answer = self.brain.answer_law(text, citations, agent, None, history[-HISTORY_TURNS:])
        if not answer:
            answer = ("Here are the sections of the law that deal with this." if citations else
                      found.get("answer") or "I couldn't find that in the tax law I have.")
        if citations and found.get("note"):
            answer += "\n\n" + found["note"]
        history = (history + [{"q": text, "a": answer[:ANSWER_CHARS]}])[-HISTORY_TURNS:]
        public = {**found, "answer": answer,
                  "citations": [{k: v for k, v in c.items() if k != "text"} for c in citations]}
        return {"reply": answer, "state": {"history": history}, "law": public}

