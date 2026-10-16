"""
Build the law search database with SAHARA's own search model (run once, after copying the models).

    cd DRAG/search
    python build_index.py                  # DRAG/models/sahara-bge-base -> DRAG/library/chroma_db_sahara
    python build_index.py --model sahara-bge-base-v2 --force      # version 2 (reranker: sahara-reranker-v2)

Reads every chunk (text + tags) from the original database, DRAG/library/chroma_db (opened from a temporary copy,
so it is never changed), embeds it with the trained model exactly as in training (chunk text + section heading),
and writes a new Chroma database, DRAG/library/chroma_db_sahara. The new database records which model built it,
so the search (retriever.py) embeds questions with that same model, and uses the trained reranker on top.
Once it exists, the search uses it automatically; Ollama is no longer needed.

Takes a few minutes on a laptop CPU (6,078 chunks). Run it again after retraining the model (--force replaces it).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from retriever import (COLLECTION, MODELS_DIR, NOMIC_CHROMA_PATH, SAHARA_CHROMA_PATH,  # noqa: E402
                       chunk_text)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="sahara-bge-base", help="folder name in DRAG/models (or a path)")
    ap.add_argument("--reranker", help="reranker folder in DRAG/models that goes with this model (default: "
                                       "sahara-reranker, or sahara-reranker-v2 for a -v2 search model)")
    ap.add_argument("--source", default=NOMIC_CHROMA_PATH, help="database to copy the chunks from")
    ap.add_argument("--out", default=SAHARA_CHROMA_PATH)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--force", action="store_true", help="replace an existing database at --out")
    args = ap.parse_args()

    import chromadb
    from sentence_transformers import SentenceTransformer

    model_path = Path(args.model) if Path(args.model).exists() else MODELS_DIR / args.model
    if not model_path.exists():
        raise SystemExit(f"Model not found: {model_path}\nCopy the trained models into DRAG/models first.")
    reranker = args.reranker or ("sahara-reranker-v2" if model_path.name.endswith("-v2") else "sahara-reranker")
    if not (MODELS_DIR / reranker).exists():
        print(f"NOTE: {MODELS_DIR / reranker} not found: the search will run without a reranker until it is there.")
    out = Path(args.out)
    if out.exists():
        if not args.force:
            raise SystemExit(f"{out} already exists. Use --force to rebuild it.")
        shutil.rmtree(out)

    # 1. the chunks, from a throwaway copy of the original database (Chroma rewrites files it opens)
    tmp = tempfile.mkdtemp(prefix="sahara_src_")
    try:
        shutil.copytree(args.source, tmp, dirs_exist_ok=True)
        src = chromadb.PersistentClient(path=tmp).get_collection(COLLECTION)
        got = src.get(include=["documents", "metadatas"])
        ids, docs, metas = got["ids"], got["documents"] or [], got["metadatas"] or []
        del src
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(ids)} chunks read from {args.source}")

    # 2. embed them with the trained model, the way it was trained (text + section heading, no document prefix)
    model = SentenceTransformer(str(model_path))
    doc_prompt = (getattr(model, "prompts", None) or {}).get("document") or ""
    t = time.time()
    vectors = model.encode([doc_prompt + chunk_text(d, m) for d, m in zip(docs, metas)], batch_size=args.batch,
                           normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=True)
    print(f"embedded in {time.time() - t:.0f}s with {model_path.name} ({vectors.shape[1]} numbers per chunk)")

    # 3. the new database: cosine distance, and the name of the model that built it
    client = chromadb.PersistentClient(path=str(out))
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine", "embed_model": model_path.name,
                                                         "rerank_model": reranker,
                                                         "built": time.strftime("%Y-%m-%d %H:%M")})
    step = 1000
    for i in range(0, len(ids), step):
        col.add(ids=ids[i:i + step], embeddings=vectors[i:i + step].tolist(), documents=docs[i:i + step],
                metadatas=metas[i:i + step])
    assert col.count() == len(ids), (col.count(), len(ids))
    print(f"wrote {col.count()} chunks to {out}  (search model {model_path.name}, reranker {reranker})")

    # 4. a quick check: a question should find its law
    from retriever import Retriever
    r = Retriever(chroma_path=str(out))
    top = r.retrieve("Is my medical allowance taxable?", top_k=3, question="Is my medical allowance taxable?")
    print("check: 'Is my medical allowance taxable?' ->")
    for c in top.chunks:
        m = c.metadata
        print(f"   {m.get('resolved_section') or m.get('section_id')}  {(m.get('resolved_title') or '')[:40]}  "
              f"| {c.text[:70]!r}")
    print("Done. The search now uses this database automatically (restart the backend).")


if __name__ == "__main__":
    main()
