"""
John Days: the wealth statement advisor.

Reached through the same endpoint as everything else (POST /message, kind = "wealth"); the father
agent hands these messages to him. The browser sends the user's workspace: the bank accounts'
balances, the totals of their sorted transactions, the rows that still need explaining (account
numbers removed), and the other assets and liabilities. Then:

    tax-Calculations/wealth_check.py   does the arithmetic: the gap, what probably causes it, tips
    DRAG law search                    finds the text of the sections each finding relies on
    the brain (Gemini)                 explains it in plain words and answers the user's question;
                                       with no AI key, a plain summary is written by code

John Days never changes a figure to make the statement balance.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import ValidationError

from brains import QUESTION_WORDS, Brain
from wealth_check import Workspace, check          # tax-Calculations

MAX_LAW_LOOKUPS = 3
GREETING = ("Hi, I'm John Days, your wealth statement advisor. Upload the statements of all your bank accounts "
            "for July 2025 to June 2026 (and JazzCash / Easypaisa if you use them). I'll read every transaction "
            "in your browser, sort them, and show you what's needed to make your wealth statement balance.")


def _rules_reply(r: dict, question: str) -> str:
    """A plain summary when no AI model is connected."""
    if r["status"] == "balanced":
        msg = (f"Your wealth statement balances: net assets of Rs {r['declared_closing']:,} on 30 June 2026 are "
               "fully explained by your money in and out. Press \"Use in my return\" and these figures will be "
               "filled in when you file.")
    elif r["status"] == "needs_explaining":
        parts = []
        if r["unexplained_in"]:
            parts.append(f"Rs {r['unexplained_in']:,} came in")
        if r["unexplained_out"]:
            parts.append(f"Rs {r['unexplained_out']:,} went out")
        n = sum(len(f["txn_ids"]) for f in r["findings"] if f["severity"] == "fix")
        msg = (f"{' and '.join(parts) or 'Some money moved'} without an explanation. I've highlighted "
               f"{n} transaction{'s' if n != 1 else ''}: tell me what each one was by choosing what it is in the list.")
    else:
        top = next((f for f in r["findings"] if f["severity"] in ("fix", "check")), None)
        side = "more" if r["gap"] > 0 else "less"
        msg = f"You're Rs {abs(r['gap']):,} off: you'd have {side} than your money explains."
        if top:
            msg += f" Most likely: {top['title'].lower()}. {top['detail']}"
    tips = r.get("tips") or []
    if tips:
        msg += f"\n\nAlso, {len(tips)} way{'s' if len(tips) != 1 else ''} to pay less tax legally are listed below."
    return msg


class JohnDays:
    def __init__(self, brain: Brain, law: Any):
        self.brain = brain
        self.law = law

    def _attach_law(self, r: dict) -> None:
        """Add the law's own words to the most important findings (when DRAG is running)."""
        done = 0
        for f in r["findings"] + r["tips"]:
            if done >= MAX_LAW_LOOKUPS or not f.get("law_query"):
                continue
            found = self.law.search(f["law_query"])
            done += 1
            if not found.get("available"):
                break                                   # DRAG not running: don't try the rest
            f["law"] = [{"section_id": c.get("section_id"), "section_title": c.get("section_title"),
                         "excerpt": c.get("excerpt")} for c in (found.get("citations") or [])[:2]]

    def handle(self, body: dict, state: dict) -> dict:
        text = (body.get("text") or "").strip()
        data = body.get("wealth") or {}
        if not data.get("accounts") and not data.get("assets"):
            return {"route": "wealth", "reply": GREETING, "state": state, "wealth": None}
        try:
            ws = Workspace.model_validate(data)
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
            return {"route": "wealth", "reply": f"Some figures can't be used: {msg}", "state": state, "wealth": None}

        r = check(ws)
        self._attach_law(r)
        facts = {k: r[k] for k in ("status", "opening_net_assets", "inflows", "outflows", "expected_closing",
                                   "declared_closing", "gap", "unexplained_in", "unexplained_out")}
        facts["findings"] = [{k: f[k] for k in ("title", "detail", "amount", "sections")} | {
            "transactions": [{"date": x.date, "amount": int(x.amount), "description": x.description}
                             for x in ws.review if x.id in f["txn_ids"]][:8],
            "law": f.get("law")} for f in r["findings"]]
        facts["tips"] = [{k: t[k] for k in ("title", "detail", "sections")} for t in r["tips"]]
        # "quiet": the page re-checks as the user edits; only a message to John Days uses the AI
        quiet = bool(state.pop("quiet", False)) and not text
        reply: Optional[str] = None if quiet else self.brain.advise(text, facts)
        state = {**state, "wealth_status": r["status"]}
        if reply is None:
            reply = _rules_reply(r, text)
            if text and ("?" in text or text.split()[0].lower() in QUESTION_WORDS):
                reply += self._law_note(text)
        return {"route": "wealth", "reply": reply, "state": state, "wealth": r}

    def _law_note(self, question: str) -> str:
        """Without an AI model: the closest sections of the law to the user's question."""
        found = self.law.search(question)
        cites = (found.get("citations") or [])[:2]
        if not cites:
            return ""
        lines = [f"- **Section {c.get('section_id')}**: {c.get('excerpt')}" for c in cites]
        return "\n\nThe closest parts of the law to your question:\n" + "\n".join(lines)
