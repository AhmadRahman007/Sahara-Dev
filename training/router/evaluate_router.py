"""
Score the father agent's router on the hand-written test set: SAHARA's classifier vs the old keyword rules.

    python evaluate_router.py            # -> results/router_eval.json, and a table + every mistake printed

Two levels:
  classifier   the trained model's own prediction (8 kinds) for each message: accuracy, macro-F1, per kind
  router       what the father agent then DOES with the message (ClassifierRouter vs RuleBrain), with the question
               on screen as context:
                   answer      records the right yes / no for EVERY question the message answers
                   law         searches the law (a tax question, or "what do you mean?" about the question)
                   chat        replies (greeting, thanks, off topic)
                   unclear     asks again
               "wrong answer recorded" is the costly mistake (a wrong gate answer ends the session);
               "asked again" when the message was an answer is the safe one.
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tax-Calculations"))
from brains import Context, RuleBrain  # noqa: E402
from classifier import ClassifierRouter, MODEL_PATH  # noqa: E402
from intake import script  # noqa: E402

DATA = HERE / "data"
RESULTS = HERE / "results"
LABELS = ["yes", "no", "law", "clarify", "greeting", "thanks", "unclear", "offtopic"]
EXPECTED_ACTION = {"yes": "answer", "no": "answer", "law": "law", "clarify": "law", "greeting": "chat",
                   "thanks": "chat", "offtopic": "chat", "unclear": "unclear"}


def context(pending: str) -> Context:
    """The question on screen and every question still open after it (as in the app, mid-interview)."""
    form = {"gates": {}, "answers": {"filed_last_year": True}}
    steps = [f"{s}.{k}" for s, k, _ in script(form)]
    texts = {f"{s}.{k}": q for s, k, q in script(form)}
    after = steps[steps.index(pending):]
    return Context("questions", {"id": pending, "text": texts[pending]}, {q: texts[q] for q in after})


def judge(row: dict, turn) -> str:
    """ok | wrong_answer (recorded a wrong / unwanted answer) | asked_again | wrong_route"""
    want = EXPECTED_ACTION[row["label"]]
    if turn.kind == "answer":
        if want != "answer":
            return "wrong_answer"
        exp = row["answers"]
        if any(exp.get(q) is not v for q, v in turn.answers.items()):
            return "wrong_answer"                    # a wrong value, or a question the message didn't answer
        return "ok" if turn.answers == exp else "partial"   # right, but missed an extra answer
    if want == "answer":
        return "asked_again" if turn.kind == "unclear" else "wrong_route"
    return "ok" if turn.kind == want else "wrong_route"


SETS = {
    "test_handwritten_2": "set 2: written after set 1 was used to find weak spots, never used for any change "
                          "(THE clean score)",
    "test_handwritten": "set 1: used to find the router's weak spots (optimistic: fixes were checked on it)",
}


def main() -> None:
    out = {}
    for name, title in SETS.items():
        if (DATA / f"{name}.jsonl").exists():
            print("\n" + "=" * 100 + f"\n{name}: {title}\n" + "=" * 100)
            out[name] = evaluate(name)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "router_eval.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("\nsaved results/router_eval.json")


def evaluate(name: str) -> dict:
    from sklearn.metrics import classification_report, f1_score
    rows = [json.loads(l) for l in (DATA / f"{name}.jsonl").open(encoding="utf-8")]
    train_texts = {json.loads(l)["text"].lower().strip(" .!?")
                   for name in ("train.jsonl", "val.jsonl") for l in (DATA / name).open(encoding="utf-8")}
    router, rules = ClassifierRouter(MODEL_PATH), RuleBrain()

    preds = []
    for r in rows:
        p = router.model.proba(r["text"])
        preds.append(max(p, key=lambda k: p[k]))
    gold = [r["label"] for r in rows]
    acc = sum(a == b for a, b in zip(preds, gold)) / len(rows)
    f1 = f1_score(gold, preds, average="macro", labels=LABELS, zero_division=0)
    print(f"\nCLASSIFIER on {len(rows)} hand-written messages: accuracy {acc:.3f}, macro-F1 {f1:.3f}")
    unseen = [i for i, r in enumerate(rows) if r["text"].lower().strip(" .!?") not in train_texts]
    acc_unseen = sum(preds[i] == gold[i] for i in unseen) / max(1, len(unseen))
    print(f"  on the {len(unseen)} messages whose exact text is not in the training data: accuracy {acc_unseen:.3f}")
    print(classification_report(gold, preds, labels=LABELS, zero_division=0, digits=3))

    report = {"n": len(rows), "classifier": {"accuracy": round(acc, 4), "macro_f1": round(f1, 4),
                                             "unseen_n": len(unseen), "unseen_accuracy": round(acc_unseen, 4)},
              "router": {}}
    mistakes = collections.defaultdict(list)
    for who, brain in (("rules", rules), ("sahara_router", router)):
        verdicts = collections.Counter()
        by_label = collections.defaultdict(collections.Counter)
        for r in rows:
            turn = brain.route(r["text"], context(r["pending"]))
            v = judge(r, turn)
            verdicts[v] += 1
            by_label[r["label"]][v] += 1
            if v != "ok":
                mistakes[who].append(f"  [{v}] {r['text']!r} (on screen: {r['pending']}, want {r['label']} "
                                      f"{r['answers'] or ''}) -> {turn.kind} {turn.answers or ''}")
        report["router"][who] = {"correct": round(verdicts["ok"] / len(rows), 4), **dict(verdicts),
                                  "by_label": {k: dict(v) for k, v in by_label.items()}}

    print(f"ROUTER: what the father agent does with each message ({len(rows)} messages)\n")
    print(f"| {'':28s} | {'keyword rules':>13s} | {'SAHARA router':>13s} |")
    print(f"|{'-' * 30}|{'-' * 15}|{'-' * 15}|")
    for key, label in (("ok", "correct"), ("wrong_answer", "WRONG answer recorded"), ("partial", "right, but missed one"),
                       ("asked_again", "answer, but asked again"), ("wrong_route", "wrong route")):
        a, b = report["router"]["rules"].get(key, 0), report["router"]["sahara_router"].get(key, 0)
        print(f"| {label:28s} | {a:>5d} ({a / len(rows):5.1%}) | {b:>5d} ({b / len(rows):5.1%}) |")
    print("\nper kind, correct (rules -> router):")
    for lab in LABELS:
        n = sum(1 for r in rows if r["label"] == lab)
        a = report["router"]["rules"]["by_label"].get(lab, {}).get("ok", 0)
        b = report["router"]["sahara_router"]["by_label"].get(lab, {}).get("ok", 0)
        print(f"  {lab:9s} {n:3d} messages: {a:3d} -> {b:3d}")
    for who in ("sahara_router", "rules"):
        print(f"\n{who} mistakes ({len(mistakes[who])}):")
        print("\n".join(mistakes[who][:12 if who == "rules" else None]) or "  none")
        if who == "rules" and len(mistakes[who]) > 12:
            print(f"  ... {len(mistakes[who]) - 12} more in results/router_eval.json")
    report["mistakes"] = {k: v for k, v in mistakes.items()}
    return report


if __name__ == "__main__":
    main()
