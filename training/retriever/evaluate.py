"""
How well does a search system find the right law for a question?

Runs every test question through a search system and checks whether the right chunk (chunk level) or
the right section (section level) comes back in the top k.

Systems:
    bm25          keyword search only (no model). Runs anywhere.
    vector        DRAG's vector search only: nomic-embed-text through Ollama over the stored embeddings.
    drag          DRAG exactly as the app uses it today: vectors + keywords + reranking + pins
                  (DRAG/search/retriever.py). Needs Ollama running with nomic-embed-text.
    st:<model>    a sentence-transformers model (a Hugging Face name or a folder, e.g. the fine-tuned one):
                  embeds the whole corpus with it and searches by cosine similarity.
    rerank:<search model>,<reranker>
                  two stages, as the app will run: the search model's top 20, re-scored by the reranker.

Metrics (higher is better):
    Recall@k   share of questions with a right answer in the top k (k = 1, 3, 5, 10). The app shows 5.
    MRR@10     average of 1 / rank of the first right answer (0 if not in the top 10).

Usage:
    python evaluate.py --system drag                      # the baseline: SAHARA as it is today
    python evaluate.py --system bm25
    python evaluate.py --system st:BAAI/bge-small-en-v1.5
    python evaluate.py --system st:models/sahara-bge-small --name finetuned
    python evaluate.py --system rerank:models/sahara-bge-base,models/sahara-reranker --name base+reranker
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

from common import DATA, ROOT, doc_text, load_corpus, model_prompts, open_collection, read_jsonl, section_key

RESULTS = Path(__file__).resolve().parent / "results"
KS = (1, 3, 5, 10)
TOP = 10
TEST_SETS = {"handwritten": DATA / "test_handwritten.jsonl", "synthetic": DATA / "test_synthetic.jsonl"}

sys.path.insert(0, str(ROOT / "DRAG" / "search"))


# ------------------------------------------------------------------------------------------------
# Search systems: each is a function question -> [(chunk_id, metadata)] best first
# ------------------------------------------------------------------------------------------------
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


def drag_system(agent: str | None = None):
    from retriever import Retriever
    r = Retriever(col=open_collection())

    def search(q):
        out = r.retrieve(q, top_k=TOP, question=q, agent=agent)
        return [(c.chunk_id, c.metadata) for c in out.chunks]
    return search


def st_system(model_name: str, corpus: list[dict], batch_size: int = 64, top: int = TOP):
    import numpy as np
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_name, trust_remote_code=True)
    q_prompt, d_prompt = model_prompts(model, model_name)
    t = time.time()
    docs = model.encode([d_prompt + doc_text(c) for c in corpus], batch_size=batch_size, normalize_embeddings=True,
                        show_progress_bar=True, convert_to_numpy=True)
    print(f"embedded {len(corpus)} chunks in {time.time() - t:.0f}s")
    ids = [c["id"] for c in corpus]
    meta = [c["meta"] for c in corpus]

    def search(q):
        v = model.encode([q_prompt + q], normalize_embeddings=True, convert_to_numpy=True)[0]
        scores = docs @ v
        best = np.argsort(-scores)[:top]
        return [(ids[i], meta[i]) for i in best]
    return search


RERANK_CANDIDATES = 20


def rerank_system(spec: str, corpus: list[dict]):
    from sentence_transformers.cross_encoder import CrossEncoder
    search_name, reranker_name = spec.split(",", 1)
    first = st_system(search_name, corpus, top=RERANK_CANDIDATES)
    reranker = CrossEncoder(reranker_name)
    text = {c["id"]: doc_text(c) for c in corpus}

    def search(q):
        cands = first(q)
        scores = reranker.predict([(q, text[cid]) for cid, _ in cands], batch_size=32, show_progress_bar=False)
        order = sorted(range(len(cands)), key=lambda i: -float(scores[i]))
        return [cands[i] for i in order][:TOP]
    return search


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
ORDER = ["bm25", "vector", "drag", "bge_small_untrained", "bge_small_finetuned", "bge_base_untrained",
         "bge_base_finetuned", "base_finetuned+reranker_untrained", "base_finetuned+reranker_finetuned",
         "sahara_app", "v2_base", "v2_base+v2_reranker"]


def short(system: str) -> str:
    """Model folders shown by their last name: st:/content/drive/.../sahara-bge-base -> st:sahara-bge-base."""
    head, _, rest = system.partition(":")
    if not rest:
        return system
    return head + ":" + ",".join(x.rstrip("/").split("/")[-1] if "/" in x and not x.startswith("BAAI/") else x
                                 for x in rest.split(","))


def read_result(p: Path) -> dict:
    """A saved result (UTF-8; files written on Windows before this fix are in its default cp1252)."""
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        return json.loads(p.read_text(encoding="cp1252"))


def table(names: list[str]) -> str:
    cols = ["chunk_recall@1", "chunk_recall@5", "chunk_recall@10", "chunk_mrr@10", "section_recall@5", "section_mrr@10"]
    lines = []
    for test in TEST_SETS:
        rows = []
        for n in names:
            p = RESULTS / f"{n}.json"
            if not p.exists():
                continue
            r = read_result(p)
            if test in r["tests"]:
                rows.append((n, r["system"], r["tests"][test]["overall"]))
        if not rows:
            continue
        lines.append(f"\n### {test} test set ({rows[0][2]['n']} questions)\n")
        lines.append("| name | system | " + " | ".join(cols) + " |")
        lines.append("|---" * (len(cols) + 2) + "|")
        rows.sort(key=lambda r: (ORDER.index(r[0]) if r[0] in ORDER else len(ORDER), r[0]))
        for n, system, o in rows:
            lines.append(f"| {n} | {short(system)} | " + " | ".join(f"{o.get(c, 0):.3f}" for c in cols) + " |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system", help="bm25 | vector | drag | st:<model> | rerank:<search model>,<reranker>")
    ap.add_argument("--name", help="name for the saved result (default: from the system)")
    ap.add_argument("--tests", default="handwritten,synthetic", help="which test sets to run (if present)")
    ap.add_argument("--compare", action="store_true", help="print a table of all saved results")
    ap.add_argument("--agent", choices=["salaried", "business", "freelancer"],
                    help="with --system drag: search as this law agent (hides law tagged for other taxpayers)")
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
        search = drag_system(args.agent)
    elif s.startswith("st:"):
        search = st_system(s[3:], corpus)
    elif s.startswith("rerank:"):
        search = rerank_system(s[7:], corpus)
    else:
        ap.error(f"unknown system {s}")

    name = args.name or s.replace("st:", "").replace("rerank:", "rerank_").replace("/", "_").replace(",", "+")
    report = {"name": name, "system": s + (f" agent={args.agent}" if args.agent else ""), "date": time.strftime("%Y-%m-%d %H:%M"), "tests": {}}
    for test in args.tests.split(","):
        path = TEST_SETS.get(test)
        if not path or not path.exists():
            continue
        questions = read_jsonl(path)
        print(f"{test}: {len(questions)} questions ...")
        report["tests"][test] = score(questions, search)
        o = report["tests"][test]["overall"]
        print("  " + "  ".join(f"{k}={v}" for k, v in o.items()))
    import platform
    report["machine"] = platform.platform()
    if not report["tests"]:
        raise SystemExit("no test set found in data/ (run build_handwritten_test.py first)")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"saved results/{name}.json")
    print(table([name]))


if __name__ == "__main__":
    main()
