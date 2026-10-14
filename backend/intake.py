"""
The intake script: the yes / no questions asked before the board opens.

Gates first (a "wrong" answer hands the user off), then the 11 base questions, with one follow-up
("filed on time?") only when the user filed last year. The questions themselves live in
tax-Calculations/form.py (GATES, QUESTIONS) so the form checks and the chat never disagree.
"""
from __future__ import annotations

from typing import Optional

from form import GATES, QUESTIONS    # tax-Calculations

FOLLOW_UPS = {"filed_on_time": "Did you file last year's return on time?"}


def script(form: dict) -> list[tuple[str, str, str]]:
    """(section, key, question text) in the order they are asked, given the answers so far."""
    steps = [("gates", k, q) for k, (q, _, _) in GATES.items()]
    for key, q in QUESTIONS.items():
        steps.append(("answers", key, q))
        if key == "filed_last_year" and form.get("answers", {}).get("filed_last_year") is True:
            steps.append(("answers", "filed_on_time", FOLLOW_UPS["filed_on_time"]))
    return steps


def open_questions(form: dict) -> dict[str, str]:
    """Every question not answered yet, in order: {"answers.vehicles": "Do you own ...?"}."""
    return {f"{s}.{k}": q for s, k, q in script(form) if form.get(s, {}).get(k) is None}


def next_question(form: dict) -> Optional[dict]:
    """The next question to ask, as sent to the frontend; None when all are answered.
    `step` / `total` drive the progress bar ("Question 5 of 16")."""
    steps = script(form)
    for i, (section, key, text) in enumerate(steps):
        if form.get(section, {}).get(key) is None:
            return {"id": f"{section}.{key}", "text": text, "options": ["yes", "no"],
                    "step": i + 1, "total": len(steps)}
    return None


def record(form: dict, qid: str, value: bool) -> bool:
    """Store one yes / no answer. Returns False for an id that isn't an open question."""
    if qid not in open_questions(form):
        return False
    section, key = qid.split(".", 1)
    form.setdefault(section, {})[key] = value
    if qid == "answers.filed_last_year" and value is False:
        form["answers"].pop("filed_on_time", None)
    return True


def gate_handoff(form: dict) -> Optional[str]:
    for key, (_, stop_when, reason) in GATES.items():
        if form.get("gates", {}).get(key) == stop_when:
            return reason
    return None
