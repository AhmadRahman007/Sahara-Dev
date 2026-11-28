"""
Scores the Qwen3-VL document reader (services/reader_vlm, on Modal) on the real documents, with the same answer
key and scoring as eval_real.py, so the two readers can be compared directly.

    python eval_vlm.py <folder with docs.jsonl and images/> --url https://...modal.run --token <READER_TOKEN>

The folder holds docs.jsonl, one line per document: {id, doc_type, kind, gold} and either
  "images": [page image files in images/]     (the unzipped sahara_ocr_test.zip), or
  "file": "<a .pdf, .jpg or .png in the folder>"  (for new documents; a PDF is sent as page images plus its own
                                                    text layer, exactly as the app will send it)
Real documents are for testing only.
"""
from __future__ import annotations

import argparse
import base64
import json
import time
import urllib.request
from pathlib import Path

from score import same, score

HERE = Path(__file__).resolve().parent


def load(folder: Path, d: dict) -> dict:
    """The request body for one document: page images (base64) and, for a digital PDF, its text layer."""
    if "images" in d:
        return {"images": [base64.b64encode((folder / "images" / p).read_bytes()).decode() for p in d["images"][:3]]}
    f = folder / d["file"]
    if f.suffix.lower() != ".pdf":
        return {"images": [base64.b64encode(f.read_bytes()).decode()]}
    import fitz  # PyMuPDF
    doc = fitz.open(f)
    pages = [doc[i] for i in range(min(3, len(doc)))]
    body = {"images": [base64.b64encode(p.get_pixmap(dpi=180).tobytes("png")).decode() for p in pages]}
    text = "\n".join(p.get_text() for p in pages).strip()
    if len(text) > 50:  # a digital PDF; a scanned one has no usable text layer
        body["text"] = text
    return body


def call(url: str, token: str, body: dict) -> dict:
    req = urllib.request.Request(url.rstrip("/") + "/fields", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def pct(x):
    return "  -  " if x is None else f"{x * 100:5.1f}%"


def line(name: str, s: dict) -> str:
    a = s.get("ci95", {}).get("amount_fields_correct")
    rng = f"  (95% range {a[0] * 100:.0f}-{a[1] * 100:.0f}%)" if a else ""
    return (f"  {name:<30} amounts {pct(s['amount_fields_correct'])}{rng}   all fields {pct(s['all_fields_correct'])}"
            f"   strict {pct(s['all_fields_correct_strict'])}   invented {pct(s['invented_values'])}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--out", default=str(HERE / "results/vlm"))
    args = ap.parse_args()

    folder = Path(args.folder)
    docs = [json.loads(l) for l in open(folder / "docs.jsonl", encoding="utf-8") if l.strip()]
    preds, types, seconds = {}, [], []
    for i, d in enumerate(docs, 1):
        t0 = time.time()
        body = load(folder, d)
        r = call(args.url, args.token, body)
        seconds.append(time.time() - t0)
        if "error" in r:
            raise SystemExit(f"{d['id']}: {r['error']}")
        preds[d["id"]] = {k: v["value"] for k, v in r["fields"].items()}
        types.append((d["id"], d["doc_type"], r["doc_type"], r.get("doc_type_confidence")))
        layer = " +text" if "text" in body else ""
        print(f"  [{i}/{len(docs)}] {d['id']:<40} read as {r['doc_type']:<22} {seconds[-1]:5.1f}s{layer}")
        for k, why in (r.get("dropped") or {}).items():
            print(f"        dropped {k}: {why}")
        if r.get("raw"):
            print(f"        no fields parsed; raw reply: {r['raw'][:300]!r}")

    right = sum(t == g for _, t, g, _ in types)
    print(f"\nDocument type: {right}/{len(types)} right ({right / len(types) * 100:.0f}%)")
    for i, t, g, c in types:
        if t != g:
            print(f"    {i}: is {t}, read as {g}")
    warm = seconds[1:] or seconds
    print(f"Time per document: first {seconds[0]:.0f}s (includes GPU wake-up), then {sum(warm) / len(warm):.1f}s on average")

    with_fields = [d for d in docs if d["gold"]]
    results = {"type_accuracy": right / len(types), "fields": score(with_fields, preds, ci=True)}
    print("\nFields")
    print(line("all documents", results["fields"]))
    print("\nBy kind")
    for kind in sorted({d["kind"] for d in with_fields}):
        part = [d for d in with_fields if d["kind"] == kind]
        results[f"kind_{kind}"] = s = score(part, preds, ci=True)
        print(line(f"{kind} ({len(part)} docs)", s))
    print("\nBy document type (all fields)")
    for k, v in results["fields"]["per_document_type"].items():
        print(f"  {k:<30} {pct(v)}")
    print("\nBy field")
    for k, v in results["fields"]["per_field"].items():
        print(f"  {k:<30} {pct(v)}")
    print("\nMistakes")
    for d in with_fields:
        got = preds[d["id"]]
        for k, v in d["gold"].items():
            g = got.get(k, "")
            if v in (None, ""):
                if g:
                    print(f"  {d['id']:<40} {k:<11} invented {g!r}")
            elif not any(same(k, g, x) for x in (v if isinstance(v, list) else [v])):
                print(f"  {d['id']:<40} {k:<11} want {v!r:<28} got {g!r}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps(results, indent=2))
    with open(out / "predictions.jsonl", "w", encoding="utf-8") as f:
        for i, t, g, c in types:
            f.write(json.dumps({"id": i, "doc_type": t, "predicted_type": g, "fields": preds[i]}, ensure_ascii=False) + "\n")
    print(f"\nSaved {out / 'scores.json'}")
    print("Compare with the old reader on the same documents: amounts 26.9%, all fields 27.6%, type 14/18.")


if __name__ == "__main__":
    main()
