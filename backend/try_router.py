"""
Type messages and see what the father agent's router decides (for testing and demos).

    cd backend
    python try_router.py                       # the question on screen: "Did you file a tax return last year?"
    python try_router.py answers.vehicles      # another question on screen (ids: gates.resident ... answers.other_assets)

Prints the classifier's top kinds with their probabilities, the decision (answer / law / chat / unclear), the
answers it would record, and why (e.g. "unsure words", "question form").
"""
from __future__ import annotations

import sys

import main                       # noqa: F401  (import paths for tax-Calculations)
from brains import Context, RuleBrain
from classifier import MODEL_PATH, ClassifierRouter
from intake import script


def run(pending_id: str) -> None:
    form = {"gates": {}, "answers": {"filed_last_year": True}}
    steps = {f"{s}.{k}": q for s, k, q in script(form)}
    if pending_id not in steps:
        raise SystemExit("unknown question id; choose one of:\n  " + "\n  ".join(steps))
    ids = list(steps)
    open_ids = {q: steps[q] for q in ids[ids.index(pending_id):]}
    ctx = Context("questions", {"id": pending_id, "text": steps[pending_id]}, open_ids)
    router, rules = ClassifierRouter(MODEL_PATH), RuleBrain()
    print(f"on screen: {steps[pending_id]}   (type a message, empty line to quit)")
    while True:
        try:
            text = input("\nyou> ").strip()
        except EOFError:
            break
        if not text:
            break
        p = router.model.proba(text)
        top = sorted(p.items(), key=lambda kv: -kv[1])[:3]
        turn = router.route(text, ctx)
        print("  classifier: " + ", ".join(f"{k} {v:.2f}" for k, v in top))
        print(f"  decision:   {turn.kind}" + (f" {turn.answers}" if turn.answers else "") +
              (f"  law search: {turn.law_question!r}" if turn.law_question else "") +
              (f"  reply: {turn.reply!r}" if turn.reply else "") +
              (f"   ({router.last.get('by')})" if router.last.get("by") else ""))
        r = rules.route(text, ctx)
        print(f"  old rules:  {r.kind}" + (f" {r.answers}" if r.answers else ""))


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "answers.filed_last_year")
