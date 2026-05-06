"""
rag_agent.py — RAG pipeline for Income Tax Ordinance 2001
"""

import argparse
import json
import sys
import time
import textwrap
from pathlib import Path

import requests
import chromadb
from sentence_transformers import SentenceTransformer

# ─── CONFIG ────────────────────────────────────────────────────────────────────

OLLAMA_BASE_URL   = "http://203.124.40.57:11434"
GENERATION_MODEL  = "gemma3:12b"
EMBED_MODEL_NAME  = "all-MiniLM-L6-v2"
CHROMA_DB_PATH    = "./chroma_db"
COLLECTION_NAME   = "ito_2001"
DEFAULT_TOP_K     = 7
MAX_RETRIES       = 3
RETRY_DELAY       = 5

# ─── SYSTEM PROMPT ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a precise legal assistant specializing in Pakistan's Income Tax Ordinance 2001.

You will be given retrieved sections from the Ordinance followed by a user question.

Rules:
- Answer ONLY from the provided sections. Do not invent or extrapolate.
- If the retrieved sections do not contain enough information to answer, say so clearly.
- Cite the section_id (e.g. ITO_S2_(1)) when referencing a provision.
- Be concise but complete.
"""

# ─── EMBEDDING MODEL ───────────────────────────────────────────────────────────

_embed_model = None

def get_embed_model():
    global _embed_model
    if _embed_model is None:
        print(f"[embed] Loading {EMBED_MODEL_NAME}...")
        _embed_model = SentenceTransformer(EMBED_MODEL_NAME)
        print("[embed] Ready.")
    return _embed_model


def embed(texts):
    model = get_embed_model()
    return model.encode(texts, show_progress_bar=False).tolist()


# ─── CHROMA ────────────────────────────────────────────────────────────────────

_chroma_client = None
_collection = None

def get_collection():
    global _chroma_client, _collection
    if _collection is None:
        _chroma_client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        _collection = _chroma_client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


# ─── INGEST ────────────────────────────────────────────────────────────────────

def build_document_text(chunk):
    section_title = chunk.get("section_title", "")
    clean_text = chunk.get("original_chunk", {}).get("clean_text", "")
    clause_number = chunk.get("original_chunk", {}).get("clause_number", "")

    parts = []
    if section_title:
        parts.append(f"[{section_title}]")
    if clause_number:
        parts.append(f"Clause {clause_number}:")
    if clean_text:
        parts.append(clean_text)

    return " ".join(parts).strip()


def build_metadata(chunk):
    oc = chunk.get("original_chunk", {})
    rs = chunk.get("related_sections", {})

    return {
        "section_id": chunk.get("section_id", ""),
        "section_title": chunk.get("section_title", ""),
        "clause_number": oc.get("clause_number", ""),
        "amended_by": json.dumps(rs.get("amended_by", [])),
    }


def ingest(data_path):
    path = Path(data_path)
    if not path.exists():
        print("File not found")
        sys.exit(1)

    chunks = json.load(open(path, "r", encoding="utf-8"))

    collection = get_collection()

    if collection.count() > 0:
        print("Already ingested. Delete chroma_db to reset.")
        return

    ids, texts, metadatas = [], [], []

    for i, chunk in enumerate(chunks):
        sid = chunk.get("section_id", f"chunk_{i}")
        text = build_document_text(chunk)

        if not text:
            continue

        ids.append(f"{sid}_{i}")
        texts.append(text)
        metadatas.append(build_metadata(chunk))

    embeddings = embed(texts)

    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=texts,
        metadatas=metadatas,
    )

    print("Ingest complete:", collection.count())


# ─── RETRIEVE ──────────────────────────────────────────────────────────────────

def retrieve(query, top_k):
    collection = get_collection()

    query_embedding = embed([query])[0]

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas"],
    )

    out = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        out.append({
            "section_id": meta["section_id"],
            "section_title": meta["section_title"],
            "text": doc,
        })

    return out


# ─── LLM ───────────────────────────────────────────────────────────────────────

def call_ollama(prompt):
    url = f"{OLLAMA_BASE_URL}/api/chat"

    payload = {
        "model": GENERATION_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }

    for _ in range(MAX_RETRIES):
        try:
            r = requests.post(url, json=payload, timeout=120)
            return r.json()["message"]["content"]
        except Exception:
            time.sleep(RETRY_DELAY)

    return "LLM failed"


# ─── QUERY ─────────────────────────────────────────────────────────────────────

def query(user_question, top_k):
    chunks = retrieve(user_question, top_k)

    context = "\n\n".join([
        f"[{c['section_id']}] {c['section_title']}\n{c['text']}"
        for c in chunks
    ])

    prompt = f"""
Context:
{context}

Question:
{user_question}
"""

    return call_ollama(prompt)


# ─── CHAT ──────────────────────────────────────────────────────────────────────

def chat_loop(top_k):
    while True:
        q = input("You: ")
        if q in ["exit", "quit"]:
            break
        print(query(q, top_k))


# ─── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--ingest", action="store_true")
    parser.add_argument("--data", default="tagged_chunks.json")
    parser.add_argument("--query", type=str)
    parser.add_argument("--chat", action="store_true")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)

    args = parser.parse_args()

    if args.ingest:
        ingest(args.data)

    if args.query:
        print(query(args.query, args.top_k))

    if args.chat:
        chat_loop(args.top_k)


if __name__ == "__main__":
    main()