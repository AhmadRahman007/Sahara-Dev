"""
How well does a search system find the right law for a question?

Runs every test question through a search system and checks whether the right chunk (chunk level) or
the right section (section level) comes back in the top k.

Systems:
    bm25          keyword search only (no model). Runs anywhere.
    vector        DRAG's vector search only: nomic-embed-text through Ollama over the stored embeddings.
    drag          DRAG exactly as the app uses it today: vectors + keywords + reranking + pins
                  (DRAG/agents/retriever.py). Needs Ollama running with nomic-embed-text.
    st:<model>    a sentence-transformers model (a Hugging Face name or a folder, e.g. the fine-tuned one):
                  embeds the whole corpus with it and searches by cosine similarity.

Metrics (higher is better):
    Recall@k   share of questions with a right answer in the top k (k = 1, 3, 5, 10). The app shows 5.
    MRR@10     average of 1 / rank of the first right answer (0 if not in the top 10).

Usage:
    python evaluate.py --system drag                      # the baseline: SAHARA as it is today
    python evaluate.py --system bm25
    python evaluate.py --system st:BAAI/bge-small-en-v1.5
    python evaluate.py --system st:models/sahara-bge-small --name finetuned
    python evaluate.py --compare                          # one table of every saved result

Results go to results/<name>.json (summary + every question's top 10).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

from common import DATA, ROOT, load_corpus, open_collection, read_jsonl, section_key

RESULTS = Path(__file__).resolve().parent / "results"
KS = (1, 3, 5, 10)
TOP = 10
TEST_SETS = {"handwritten": DATA / "test_handwritten.jsonl", "synthetic": DATA / "test_synthetic.jsonl"}

sys.path.insert(0, str(ROOT / "DRAG" / "agents"))


# ------------------------------------------------------------------------------------------------
# Search systems: each is a function question -> [(chunk_id, metadata)] best first
# ------------------------------------------------------------------------------------------------
def doc_text(c: dict) -> str:
    """What a chunk looks like to a search system: its text plus its section heading, as in DRAG's keyword index."""
    title = c["meta"].get("resolved_title") or ""
    return f"{c['text']} {title}".strip()


def bm25_system(corpus: list[dict]):
    from retriever import LexicalIndex
    idx = LexicalIndex([c["id"] for c in corpus], [doc_text(c) for c in corpus])
    meta = {c["id"]: c["meta"] for c in corpus}
    return lambda q: [(cid, meta[cid]) for cid, _ in idx.search(q, TOP)]


def vector_system():
    from retriever import embed
    col = open_collection()

    def search(q):
        res = col.query(query_embeddings=[embed(q)], n_results=TOP, include=["metadatas"])
        return list(zip(res["ids"][0], (res["metadatas"] or [[]])[0]))
    return search


def drag_system():
    from retriever import Retriever
    r = Retriever(col=open_collection())

    def search(q):
        out = r.retrieve(q, top_k=TOP, question=q)
        return [(c.chunk_id, c.metadata) for c in out.chunks]
    return search


def st_system(model_name: str, corpus: list[dict], batch_size: int = 64):
    import numpy as np
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_name, trust_remote_code=True)
    q_prompt, d_prompt = prompts_for(model_name)
    t = time.time()
    docs = model.encode([d_prompt + doc_text(c) for c in corpus], batch_size=batch_size, normalize_embeddings=True,
                        show_progress_bar=True, convert_to_numpy=True)
    print(f"embedded {len(corpus)} chunks in {time.time() - t:.0f}s")
    ids = [c["id"] for c in corpus]
    meta = [c["meta"] for c in corpus]

    def search(q):
        v = model.encode([q_prompt + q], normalize_embeddings=True, convert_to_numpy=True)[0]
        scores = docs @ v
        top = np.argsort(-scores)[:TOP]
        return [(ids[i], meta[i]) for i in top]
    return search


def prompts_for(model_name: str) -> tuple[str, str]:
    """Some models expect a prefix on queries / documents."""
    name = model_name.lower()
    if "nomic" in name:
        return "search_query: ", "search_document: "
    if "bge" in name and "fine" not in name and "sahara" not in name:
        return "Represent this sentence for searching relevant passages: ", ""
    if "e5" in name:
        return "query: ", "passage: "
    return "", ""


# ------------------------------------------------------------------------------------------------
# Scoring
# ------------------------------------------------------------------------------------------------
def first_hit(ranked: list[str], gold: set) -> int | None:
    for i, x in enumerate(ranked, start=1):
        if x in gold:
            return i
    return None


def score(questions: list[dict], search) -> dict:
    per_q = []
    t = time.time()
    for q in questions:
        hits = search(q["question"])[:TOP]
        chunk_ids = [cid for cid, _ in hits]
        sections = [section_key(m or {}, cid) for cid, m in hits]
        rc = first_hit(chunk_ids, set(q["gold_chunks"]))
        rs = first_hit(sections, set(q.get("gold_sections") or [])) if q.get("gold_sections") else None
        per_q.append({"qid": q["qid"], "topic": q.get("topic"), "question": q["question"], "chunk_rank": rc,
                      "section_rank": rs, "has_sections": bool(q.get("gold_sections")), "top": chunk_ids})
    seconds = time.time() - t

    def summarise(rows: list[dict]) -> dict:
        out = {"n": len(rows)}
        for level, key in (("chunk", "chunk_rank"), ("section", "section_rank")):
            rr = rows if level == "chunk" else [r for r in rows if r["has_sections"]]
            if not rr:
                continue
            for k in KS:
                out[f"{level}_recall@{k}"] = round(sum(1 for r in rr if r[key] and r[key] <= k) / len(rr), 4)
            out[f"{level}_mrr@10"] = round(sum(1 / r[key] for r in rr if r[key]) / len(rr), 4)
        return out

    by_topic = defaultdict(list)
    for r in per_q:
        by_topic[r["topic"]].append(r)
    return {"overall": summarise(per_q), "by_topic": {t: summarise(rows) for t, rows in sorted(by_topic.items())},
            "seconds_per_question": round(seconds / max(len(questions), 1), 3), "questions": per_q}


# ------------------------------------------------------------------------------------------------
def table(names: list[str]) -> str:
    cols = ["chunk_recall@1", "chunk_recall@5", "chunk_recall@10", "chunk_mrr@10", "section_recall@5", "section_mrr@10"]
    lines = []
    for test in TEST_SETS:
        rows = []
        for n in names:
            p = RESULTS / f"{n}.json"
            if not p.exists():
                continue
            r = json.loads(p.read_text())
            if test in r["tests"]:
                rows.append((n, r["system"], r["tests"][test]["overall"]))
        if not rows:
            continue
        lines.append(f"\n### {test} test set ({rows[0][2]['n']} questions)\n")
        lines.append("| name | system | " + " | ".join(cols) + " |")
        lines.append("|---" * (len(cols) + 2) + "|")
        for n, system, o in rows:
            lines.append(f"| {n} | {system} | " + " | ".join(f"{o.get(c, 0):.3f}" for c in cols) + " |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system", help="bm25 | vector | drag | st:<model name or folder>")
    ap.add_argument("--name", help="name for the saved result (default: from the system)")
    ap.add_argument("--tests", default="handwritten,synthetic", help="which test sets to run (if present)")
    ap.add_argument("--compare", action="store_true", help="print a table of all saved results")
    args = ap.parse_args()

    if args.compare:
        print(table(sorted(p.stem for p in RESULTS.glob("*.json"))))
        return
    if not args.system:
        ap.error("--system is required (or --compare)")

    corpus = load_corpus()
    s = args.system
    if s == "bm25":
        search = bm25_system(corpus)
    elif s == "vector":
        search = vector_system()
    elif s == "drag":
        search = drag_system()
    elif s.startswith("st:"):
        search = st_system(s[3:], corpus)
    else:
        ap.error(f"unknown system {s}")

    name = args.name or s.replace("st:", "").replace("/", "_")
    report = {"name": name, "system": s, "date": time.strftime("%Y-%m-%d %H:%M"), "tests": {}}
    for test in args.tests.split(","):
        path = TEST_SETS.get(test)
        if not path or not path.exists():
            continue
        questions = read_jsonl(path)
        print(f"{test}: {len(questions)} questions ...")
        report["tests"][test] = score(questions, search)
        o = report["tests"][test]["overall"]
        print("  " + "  ".join(f"{k}={v}" for k, v in o.items()))
    if not report["tests"]:
        raise SystemExit("no test set found in data/ (run build_handwritten_test.py first)")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"saved results/{name}.json")
    print(table([name]))


if __name__ == "__main__":
    main()
