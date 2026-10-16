"""
Train the orchestrator's classifier (which law agent answers a question) and score it.

    python build_data.py && python test_handwritten.py && python train_orchestrator.py
    -> backend/models/sahara-orchestrator.json, results/orchestrator.json

Same model as the father agent's router (training/router): TF-IDF over backend/classifier.py's features (words,
word pairs, character 2-5-grams), multinomial logistic regression with balanced class weights, C chosen on
validation by macro-F1, then refit on train + validation and checked against scikit-learn before saving.

Scored on the hand-labelled test set against two keyword baselines:
  old DRAG orchestrator   the keyword lists of the original DRAG/agents/orchestrator.py (no match -> general)
  weak-label keywords     the keyword rules used to label the training data (labels.py)
"""
from __future__ import annotations

import collections
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(HERE.parent / "router"))
from classifier import TextClassifier, features  # noqa: E402
from labels import LABELS, from_words  # noqa: E402
from train_router import export, fit, scores  # noqa: E402

DATA = HERE / "data"
RESULTS = HERE / "results"
OUT = ROOT / "backend" / "models" / "sahara-orchestrator.json"
C_GRID = [1.0, 3.0, 10.0, 30.0, 100.0]

# the original DRAG orchestrator's routing rules (DRAG/agents/legacy/orchestrator.py), as the baseline
OLD_KEYWORDS = {
    "salaried": ["salary", "salaried", "payslip", "pay slip", "employer", "employee", "bonus", "provident"],
    "business": ["business", "shop", "retailer", "company", "partnership", "aop", "turnover",
                 "sole proprietor", "firm", "trader", "wholesale", "manufactur"],
    "freelancer": ["freelanc", "upwork", "fiverr", "foreign client", "remote client",
                   "export of services", "consultan", "contractor", "gig"],
}


def old_orchestrator(q: str) -> str:
    t = q.lower()
    hits = {k: sum(1 for w in ws if w in t) for k, ws in OLD_KEYWORDS.items()}
    best = [k for k in OLD_KEYWORDS if hits[k]]
    return max(best, key=lambda k: (hits[k], -list(OLD_KEYWORDS).index(k))) if best else "general"


def weak_keywords(q: str) -> str:
    hits = from_words(q)
    return next(iter(hits)) if len(hits) == 1 else "general"


def top(p: dict[str, float]) -> str:
    return max(p, key=lambda k: p[k])


def read(name: str) -> list[dict]:
    return [json.loads(l) for l in (DATA / name).open(encoding="utf-8")]


def main() -> None:
    from sklearn.metrics import classification_report
    train, val, test = read("train.jsonl"), read("val.jsonl"), read("test_handwritten.jsonl")
    xt, yt = [r["text"] for r in train], [r["label"] for r in train]
    xv, yv = [r["text"] for r in val], [r["label"] for r in val]
    print(f"train {len(train)}, validation {len(val)}, hand-labelled test {len(test)}")
    t0 = time.time()
    grid = []
    for C in C_GRID:
        vec, clf = fit(xt, yt, features, C)
        s = scores(yv, clf.predict(vec.transform(xv)), LABELS)
        grid.append({"C": C, **s})
        print(f"  C={C:<5} validation accuracy {s['accuracy']:.3f}  macro-F1 {s['macro_f1']:.3f}")
    best = max(grid, key=lambda g: (g["macro_f1"], -g["C"]))
    print(f"chosen C={best['C']}")

    vec, clf = fit(xt + xv, yt + yv, features, best["C"])
    meta = {"trained": time.strftime("%Y-%m-%d %H:%M"), "C": best["C"], "train_examples": len(xt) + len(xv)}
    tmp = OUT.with_suffix(".tmp.json")
    export(vec, clf, tmp, meta, LABELS)
    mine = TextClassifier(tmp)
    texts = xv + [r["text"] for r in test]
    ref = clf.predict_proba(vec.transform(texts))
    order = [list(clf.classes_).index(l) for l in LABELS]
    worst = max(abs(mine.proba(t)[l] - row[o]) for t, row in zip(texts, ref) for l, o in zip(LABELS, order))
    if worst > 1e-4:
        tmp.unlink()
        raise SystemExit(f"exported model differs from scikit-learn ({worst:.1e}): not saved")
    tmp.replace(OUT)
    print(f"saved {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB); plain-Python vs scikit-learn: "
          f"largest difference {worst:.1e}; {time.time() - t0:.0f}s")

    gold = [r["label"] for r in test]
    systems = {
        "old DRAG orchestrator (keywords)": [old_orchestrator(r["text"]) for r in test],
        "weak-label keywords": [weak_keywords(r["text"]) for r in test],
        "SAHARA orchestrator (trained)": [top(mine.proba(r["text"])) for r in test],
    }
    print(f"\nhand-labelled test ({len(test)} questions):\n")
    print(f"| {'system':34s} | accuracy | macro-F1 |")
    print(f"|{'-' * 36}|----------|----------|")
    report = {"meta": meta, "grid": grid, "chosen": best, "test": {}}
    for name, pred in systems.items():
        s = scores(gold, pred, LABELS)
        report["test"][name] = s
        print(f"| {name:34s} |  {s['accuracy']:.3f}   |  {s['macro_f1']:.3f}   |")
    pred = systems["SAHARA orchestrator (trained)"]
    print("\n" + classification_report(gold, pred, labels=LABELS, digits=3, zero_division=0))
    mistakes = [f"  {r['text']!r}: want {g}, got {p}" for r, g, p in zip(test, gold, pred) if g != p]
    print(f"mistakes ({len(mistakes)}):\n" + "\n".join(mistakes))
    report["mistakes"] = mistakes
    report["confusion"] = {f"{g}->{p}": n for (g, p), n in collections.Counter(zip(gold, pred)).items() if g != p}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "orchestrator.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
