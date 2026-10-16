"""
Train the father agent's message classifier and save it for the app.

    pip install scikit-learn          (training only; the app runs the saved model without it)
    python build_data.py              # data/train.jsonl, data/val.jsonl
    python test_handwritten.py        # data/test_handwritten.jsonl
    python train_router.py            # -> backend/models/sahara-router.json  (+ results/router_training.json)

Model: TF-IDF over the features in backend/classifier.py (word unigrams + bigrams, first / last word, character
2-5-grams inside each word, length and punctuation cues), then multinomial logistic regression with balanced class
weights (law questions outnumber the rest). The regularisation strength C and the feature set are chosen on the
validation set by macro-F1; the chosen model is then refit on train + validation.

Also reported, for the write-up: the same model with word features only and with character features only
(ablation), each scored on validation.

The saved JSON holds the vocabulary, idf and weights. backend/classifier.py computes the probabilities in plain
Python; this script checks they equal scikit-learn's on every validation and test message before saving.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from classifier import ClassifierRouter, TextClassifier, features  # noqa: E402  (the app's own feature function)
from brains import Context  # noqa: E402

DATA = HERE / "data"
RESULTS = HERE / "results"
OUT = ROOT / "backend" / "models" / "sahara-router.json"
LABELS = ["yes", "no", "law", "clarify", "greeting", "thanks", "unclear", "offtopic"]
C_GRID = [1.0, 3.0, 10.0, 30.0, 100.0]
MIN_DF = 2


def read(name: str) -> list[dict]:
    return [json.loads(l) for l in (DATA / name).open(encoding="utf-8")]


def feature_set(kind: str):
    if kind == "all":
        return features
    keep = ("c:",) if kind == "char" else ("w:", "b:", "first:", "last:")
    return lambda text: [f for f in features(text) if f.startswith(keep)]


def fit(texts, labels, analyzer, C):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    vec = TfidfVectorizer(analyzer=analyzer, sublinear_tf=True, smooth_idf=True, norm="l2", min_df=MIN_DF)
    X = vec.fit_transform(texts)
    clf = LogisticRegression(C=C, class_weight="balanced", max_iter=5000)
    clf.fit(X, labels)
    return vec, clf


def scores(y_true, y_pred, labels: list[str] = LABELS) -> dict:
    from sklearn.metrics import accuracy_score, f1_score
    return {"accuracy": round(accuracy_score(y_true, y_pred), 4),
            "macro_f1": round(f1_score(y_true, y_pred, average="macro", labels=labels, zero_division=0), 4)}


def export(vec, clf, path: Path, meta: dict, labels: list[str] = LABELS) -> None:
    order = [list(clf.classes_).index(l) for l in labels]           # the JSON always uses this label order
    coef = clf.coef_[order]
    idf = vec.idf_
    feats = {}
    for f, j in vec.vocabulary_.items():
        w = coef[:, j]
        if np.max(np.abs(w)) < 1e-6:
            continue
        feats[f] = [round(float(idf[j]), 6)] + [round(float(x), 6) for x in w]
    model = {"labels": labels, "intercept": [round(float(x), 6) for x in clf.intercept_[order]],
             "features": feats, "meta": meta}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    train, val = read("train.jsonl"), read("val.jsonl")
    test = read("test_handwritten.jsonl") if (DATA / "test_handwritten.jsonl").exists() else []
    print(f"train {len(train)}, validation {len(val)}, hand-written test {len(test)}")
    xt, yt = [r["text"] for r in train], [r["label"] for r in train]
    xv, yv = [r["text"] for r in val], [r["label"] for r in val]

    t0 = time.time()
    grid = []
    for kind in ("all", "word", "char"):
        for C in C_GRID:
            vec, clf = fit(xt, yt, feature_set(kind), C)
            s = scores(yv, clf.predict(vec.transform(xv)))
            grid.append({"features": kind, "C": C, **s})
            print(f"  {kind:5s} C={C:<5} validation accuracy {s['accuracy']:.3f}  macro-F1 {s['macro_f1']:.3f}")
    best = max((g for g in grid if g["features"] == "all"), key=lambda g: (g["macro_f1"], -g["C"]))
    print(f"chosen: all features, C={best['C']}")

    # The router on the validation messages (phrasings the model never saw: the split keeps each phrase's variants
    # on one side), with the model trained on the training part only. What would the father agent DO?
    vec, clf = fit(xt, yt, features, best["C"])
    tmp = OUT.with_suffix(".val.json")
    export(vec, clf, tmp, {})
    router = ClassifierRouter(tmp)
    tmp.unlink()
    ctx = Context("questions", {"id": "answers.filed_last_year", "text": "Did you file a tax return last year?"},
                  {"answers.filed_last_year": "Did you file a tax return last year?"})
    want = {"yes": "answer", "no": "answer", "law": "law", "clarify": "law", "greeting": "chat", "thanks": "chat",
            "offtopic": "chat", "unclear": "unclear"}
    outcome = {"correct": 0, "wrong_answer": 0, "asked_again": 0, "wrong_route": 0}
    wrong_answers = []
    for text, label in zip(xv, yv):
        turn = router.route(text, ctx)
        if turn.kind == "answer":
            ok = label in ("yes", "no") and turn.answers.get("answers.filed_last_year") is (label == "yes")
            outcome["correct" if ok else "wrong_answer"] += 1
            if not ok:
                wrong_answers.append(f"{text!r} ({label}) -> {turn.answers}")
        elif want[label] == "answer":
            outcome["asked_again" if turn.kind == "unclear" else "wrong_route"] += 1
        else:
            outcome["correct" if turn.kind == want[label] else "wrong_route"] += 1
    print(f"router on {len(xv)} validation messages (model trained without them): " +
          ", ".join(f"{k} {v} ({v / len(xv):.1%})" for k, v in outcome.items()))
    for w in wrong_answers:
        print("  wrong answer recorded:", w)

    # refit on train + validation, then check the plain-Python inference against scikit-learn
    vec, clf = fit(xt + xv, yt + yv, features, best["C"])
    meta = {"trained": time.strftime("%Y-%m-%d %H:%M"), "C": best["C"], "min_df": MIN_DF,
            "train_examples": len(xt) + len(xv), "vocabulary": len(vec.vocabulary_)}
    tmp = OUT.with_suffix(".tmp.json")
    export(vec, clf, tmp, meta)
    mine = TextClassifier(tmp)
    check = xv + [r["text"] for r in test]
    ref = clf.predict_proba(vec.transform(check))
    order = [list(clf.classes_).index(l) for l in LABELS]
    worst, flips = 0.0, 0
    for text, row in zip(check, ref):
        p = mine.proba(text)
        mine_row = [p[l] for l in LABELS]
        worst = max(worst, max(abs(a - row[o]) for a, o in zip(mine_row, order)))
        flips += int(LABELS[int(np.argmax(mine_row))] != clf.classes_[int(np.argmax(row))])
    print(f"plain-Python inference vs scikit-learn on {len(check)} messages: largest difference {worst:.2e}, "
          f"different predictions {flips}")
    if worst > 1e-4 or flips:
        tmp.unlink()
        raise SystemExit("The exported model does not match scikit-learn: not saved.")
    tmp.replace(OUT)
    print(f"saved {OUT.relative_to(ROOT)}  ({OUT.stat().st_size / 1e6:.1f} MB, {len(json.loads(OUT.read_text())['features'])} "
          f"features, {time.time() - t0:.0f}s)")

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "router_training.json").write_text(json.dumps(
        {"meta": meta, "grid": grid, "chosen": best, "parity_max_diff": worst,
         "router_on_validation": outcome, "validation_wrong_answers": wrong_answers}, indent=1), encoding="utf-8")
    print("next: python evaluate_router.py")


if __name__ == "__main__":
    main()
