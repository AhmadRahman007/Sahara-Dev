"""
Scores SAHARA's document reader on real documents, the way the app reads them.

    python eval_real.py data/test_real.jsonl            (the reader server must be running on localhost:8001)
    python eval_real.py data/test_real.jsonl --url http://localhost:8001 --out results/real

Input: one line per document, {"id", "doc_type", "kind", "text", "gold": {FIELD: value or null}} (the format the
app's Real-document test page downloads). null = the field is not on the document; a field left out isn't scored.

What happens to each document (same as the app):
  1. M1a (document type) runs on the text, here in Python from frontend/public/models/m1a_doctype.json.
  2. The text goes to the reader server (M1b); only the fields of the predicted type are kept.

Reported
  type_accuracy                      M1a picked the right kind of document
  as the app shows it                fields kept for the predicted type (a wrong type loses its fields)
  if the user corrects the type      fields kept for the right type (the app lets the user fix the type)
  readable fields only               leaves out fields whose value didn't survive the OCR (no reader could get them)
  per kind (pdf / image / photo), per document type, per field, with 95% bootstrap ranges, and every mistake.

Real documents are for testing only: never train or tune on them.
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
from pathlib import Path

from gen.registry import FIELDS
from score import digits, loose, score
from train_doctype import predict_exported

HERE = Path(__file__).resolve().parent
M1A = HERE.parents[1] / "frontend/public/models/m1a_doctype.json"
TEXT_LABELS = {"ISSUER", "BUYER", "PERIOD", "DATE", "SECTION", "TAX_YEAR"}


def read_fields(url: str, text: str) -> dict:
    req = urllib.request.Request(f"{url}/fields", data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return {k: v["value"] for k, v in json.load(r)["fields"].items()}


def readable(row: dict) -> dict:
    """The gold with fields whose value isn't anywhere in the OCR text removed."""
    t = row["text"]
    keep = {}
    for k, v in row["gold"].items():
        if v in (None, ""):
            keep[k] = v
            continue
        vals = v if isinstance(v, list) else [v]
        ok = [x for x in vals if (loose(x) in loose(t) if k in TEXT_LABELS else digits(x) in re.sub(r"[^0-9]", "", t))]
        if ok:
            keep[k] = ok
    return {**row, "gold": keep}


def pct(x):
    return "  -  " if x is None else f"{x * 100:5.1f}%"


def line(name: str, s: dict) -> str:
    ci = s.get("ci95", {})
    a = ci.get("amount_fields_correct")
    rng = f"  (95% range {a[0] * 100:.0f}-{a[1] * 100:.0f}%)" if a else ""
    return (f"  {name:<34} amounts {pct(s['amount_fields_correct'])}{rng}   all fields {pct(s['all_fields_correct'])}"
            f"   strict {pct(s['all_fields_correct_strict'])}   invented {pct(s['invented_values'])}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--url", default="http://localhost:8001")
    ap.add_argument("--out", default=str(HERE / "results/real"))
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(args.data, encoding="utf-8") if l.strip()]
    m1a = json.load(open(M1A, encoding="utf-8"))
    try:
        health = json.load(urllib.request.urlopen(f"{args.url}/health", timeout=10))
    except Exception:
        raise SystemExit(f"The reader server isn't answering at {args.url}. Start it first (services/extract/README.md).")
    print(f"Reader model: {health.get('model')}   documents: {len(rows)}\n")

    as_app, corrected, types = {}, {}, []
    for row in rows:
        p = predict_exported(m1a, row["text"])
        guess = m1a["classes"][max(range(len(p)), key=p.__getitem__)]
        types.append((row["id"], row["doc_type"], guess, max(p)))
        got = read_fields(args.url, row["text"])
        as_app[row["id"]] = {k: v for k, v in got.items() if k in FIELDS.get(guess, {})}
        corrected[row["id"]] = {k: v for k, v in got.items() if k in FIELDS.get(row["doc_type"], {})}

    right = sum(t == g for _, t, g, _ in types)
    print(f"Document type: {right}/{len(types)} right ({right / len(types) * 100:.0f}%)")
    for i, t, g, c in types:
        if t != g:
            print(f"    {i}: is {t}, read as {g} ({c * 100:.0f}%)")

    with_fields = [r for r in rows if r["gold"]]
    seen = [readable(r) for r in with_fields]
    lost = sum(len([v for v in r["gold"].values() if v]) for r in with_fields) - sum(len([v for v in r["gold"].values() if v]) for r in seen)
    total = sum(len([v for v in r["gold"].values() if v]) for r in with_fields)
    print(f"\nFields on the documents: {total}; destroyed by the OCR (no reader could get them): {lost}\n")

    results = {
        "type_accuracy": right / len(types),
        "as_app": score(with_fields, as_app, ci=True),
        "type_corrected": score(with_fields, corrected, ci=True),
        "readable_only": score(seen, corrected, ci=True),
    }
    print("Fields")
    print(line("as the app shows it", results["as_app"]))
    print(line("if the user corrects the type", results["type_corrected"]))
    print(line("readable fields only", results["readable_only"]))

    print("\nBy kind (type corrected)")
    for kind in sorted({r.get("kind", "?") for r in with_fields}):
        part = [r for r in with_fields if r.get("kind", "?") == kind]
        results[f"kind_{kind}"] = s = score(part, corrected, ci=True)
        print(line(f"{kind} ({len(part)} docs)", s))

    print("\nBy document type (all fields, type corrected)")
    for k, v in results["type_corrected"]["per_document_type"].items():
        print(f"  {k:<34} {pct(v)}")
    print("\nBy field (type corrected)")
    for k, v in results["type_corrected"]["per_field"].items():
        print(f"  {k:<34} {pct(v)}")

    print("\nMistakes (type corrected)")
    from score import same
    for r in with_fields:
        got = corrected[r["id"]]
        for k, v in r["gold"].items():
            g = got.get(k, "")
            if v in (None, ""):
                if g:
                    print(f"  {r['id']:<40} {k:<11} invented {g!r}")
            elif not any(same(k, g, x) for x in (v if isinstance(v, list) else [v])):
                note = "" if k in readable(r)["gold"] else "   (not readable in the OCR text)"
                print(f"  {r['id']:<40} {k:<11} want {v!r:<28} got {g!r}{note}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps(results, indent=2))
    with open(out / "predictions.jsonl", "w", encoding="utf-8") as f:
        for i, t, g, c in types:
            f.write(json.dumps({"id": i, "doc_type": t, "predicted_type": g, "type_confidence": round(c, 4),
                                "fields": corrected[i]}, ensure_ascii=False) + "\n")
    print(f"\nSaved {out / 'scores.json'} and predictions.jsonl")


if __name__ == "__main__":
    main()
