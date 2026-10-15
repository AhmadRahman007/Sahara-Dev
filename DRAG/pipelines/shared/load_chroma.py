"""
Step 7 - Embeds all_tagged_chunks.json (flat, merged output of
merge_tagged_sources.py) via Ollama's nomic-embed-text model and loads
everything into a persistent local Chroma collection.

Design notes:
- Document ID = chunk_id, NOT section_id. section_id collides across
  sources/pages (e.g. multiple "13N" or "(a)" clauses from different
  documents/rules), so it cannot be used as a primary key. chunk_id is
  assumed to be the unique key your tagger/merge pipeline already
  stamps on every chunk. If a chunk has no chunk_id, one is deterministically
  derived from source_type + page_range + a running counter so nothing
  gets silently dropped or overwritten.
- Filterable metadata: applies_when, priority, regime_type,
  needs_verification (plus source_type/section_id/page_range for
  convenience) are stored in Chroma's metadata dict so they can be
  used in `where=` filters at query time.
- Embeddings are computed in batches via Ollama's local HTTP API
  (POST /api/embeddings), not via any Chroma built-in embedding
  function, so nothing here calls out to a paid API.
- Resumable: if a chunk_id already exists in the collection, it's
  upserted (Chroma's `upsert` semantics), so re-running after a
  partial failure is safe and won't duplicate rows.
- Batches embedding + upsert calls (default 64 chunks/batch) instead
  of one-at-a-time, since Chroma and Ollama both have per-call
  overhead that adds up fast over thousands of chunks.

Reads:
    processed/all_tagged_chunks.json

Writes (persistent Chroma store):
    ./chroma_db/                      (persistent client directory)
    collection name: "tax_chunks"

Also writes:
    processed/chroma_load_report.json   (counts, skipped/derived IDs, errors)

Usage:
    python3 load_chroma.py
    python3 load_chroma.py --input processed/all_tagged_chunks.json --persist-dir ./chroma_db --batch-size 64
"""

import argparse
import json
import os
import sys
import time

import requests

try:
    import chromadb
except ImportError:
    print(
        "chromadb is not installed. Run:\n"
        "    pip install chromadb --break-system-packages\n"
        "(or just `pip install chromadb` in your own environment) and re-run this script."
    )
    sys.exit(1)


OLLAMA_EMBED_URL = "http://localhost:11434/api/embeddings"
EMBED_MODEL = "nomic-embed-text"

DEFAULT_INPUT = "processed/all_tagged_chunks.json"
DEFAULT_PERSIST_DIR = "./chroma_db"
DEFAULT_COLLECTION = "tax_chunks"
DEFAULT_BATCH_SIZE = 64

# Metadata fields we want filterable at query time. Anything not in this
# list still gets carried along if present, but these are the ones the
# Build Roadmap's verification queries actually rely on.
FILTERABLE_FIELDS = [
    "applies_when",
    "priority",
    "regime_type",
    "needs_verification",
    "source_type",
    "source_document",
    "section_id",
    "section_number",
    "page_range",
    "definition_term",
]

REQUEST_TIMEOUT_SECONDS = 60


def embed_text(text, retries=3):
    """Call Ollama's local embeddings endpoint for a single string.

    Retries on transient failures (Ollama occasionally chokes on a cold
    model load or a long text); raises after exhausting retries so the
    caller can log the failure rather than silently skip the chunk.
    """
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(
                OLLAMA_EMBED_URL,
                json={"model": EMBED_MODEL, "prompt": text},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            data = resp.json()
            embedding = data.get("embedding")
            if not embedding:
                raise ValueError(f"No 'embedding' field in Ollama response: {data}")
            return embedding
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Embedding failed after {retries} attempts: {last_err}")


def load_chunks(input_path):
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"{input_path} does not contain a top-level JSON array")
    return data


def normalize_metadata(chunk):
    """Build the Chroma metadata dict for one chunk.

    Chroma metadata values must be str/int/float/bool (no None, no
    nested dicts/lists) - anything else is coerced to a string, and
    None values are dropped entirely rather than stored as the string
    "None" (which would otherwise silently break `where={"field": ...}`
    equality filters at query time).
    """
    meta = {}
    for field in FILTERABLE_FIELDS:
        value = chunk.get(field)
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            meta[field] = value
        else:
            # e.g. a list of applies_when tags - flatten to a comma
            # string so it stays filterable-ish via substring search,
            # rather than dropping the info or crashing the upsert.
            meta[field] = ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)
    return meta


def derive_chunk_id(chunk, fallback_counter):
    """Deterministic fallback ID for chunks missing chunk_id.

    Uses source_type + page_range + a running counter (rather than a
    random UUID) so that re-running the script on the same input file
    produces the SAME derived IDs every time - which is what makes the
    upsert-based resumability actually work for chunks that lack a
    proper chunk_id.
    """
    source_type = chunk.get("source_type", "unknown")
    page_range = chunk.get("page_range", "na")
    return f"{source_type}:{page_range}:derived:{fallback_counter}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--persist-dir", default=DEFAULT_PERSIST_DIR)
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument(
        "--report",
        default="processed/chroma_load_report.json",
        help="Where to write the load report (counts/derived-ids/errors).",
    )
    args = parser.parse_args()

    print(f"Loading chunks from {args.input} ...")
    chunks = load_chunks(args.input)
    print(f"  {len(chunks)} chunks found")

    print(f"Opening persistent Chroma client at {args.persist_dir} ...")
    client = chromadb.PersistentClient(path=args.persist_dir)
    collection = client.get_or_create_collection(
        name=args.collection,
        metadata={"hnsw:space": "cosine"},
    )
    print(f"  Collection '{args.collection}' ready (currently {collection.count()} docs)")

    derived_id_count = 0
    embed_errors = []
    missing_text_skipped = []

    batch_ids, batch_embeddings, batch_documents, batch_metadatas = [], [], [], []

    def flush_batch():
        if not batch_ids:
            return
        collection.upsert(
            ids=list(batch_ids),
            embeddings=list(batch_embeddings),
            documents=list(batch_documents),
            metadatas=list(batch_metadatas),
        )
        batch_ids.clear()
        batch_embeddings.clear()
        batch_documents.clear()
        batch_metadatas.clear()

    fallback_counter = 0
    t_start = time.time()

    for i, chunk in enumerate(chunks, 1):
        clean_text = chunk.get("clean_text")
        if not clean_text or not clean_text.strip():
            missing_text_skipped.append(
                {"index": i, "source_type": chunk.get("source_type"), "section_id": chunk.get("section_id")}
            )
            continue

        chunk_id = chunk.get("chunk_id")
        if not chunk_id:
            fallback_counter += 1
            chunk_id = derive_chunk_id(chunk, fallback_counter)
            derived_id_count += 1

        try:
            embedding = embed_text(clean_text)
        except Exception as e:
            embed_errors.append({"chunk_id": chunk_id, "error": str(e)})
            continue

        metadata = normalize_metadata(chunk)

        batch_ids.append(chunk_id)
        batch_embeddings.append(embedding)
        batch_documents.append(clean_text)
        batch_metadatas.append(metadata)

        if len(batch_ids) >= args.batch_size:
            flush_batch()
            elapsed = time.time() - t_start
            print(f"  [{i}/{len(chunks)}] upserted batch - {elapsed:.1f}s elapsed")

    flush_batch()  # final partial batch

    total_elapsed = time.time() - t_start
    final_count = collection.count()

    print(f"\nDone in {total_elapsed:.1f}s")
    print(f"  Collection now has {final_count} documents")
    print(f"  Derived (fallback) chunk_ids used: {derived_id_count}")
    print(f"  Chunks skipped for missing clean_text: {len(missing_text_skipped)}")
    print(f"  Embedding errors: {len(embed_errors)}")

    report = {
        "input_file": args.input,
        "persist_dir": args.persist_dir,
        "collection": args.collection,
        "total_chunks_in_input": len(chunks),
        "final_collection_count": final_count,
        "derived_chunk_id_count": derived_id_count,
        "missing_text_skipped": missing_text_skipped,
        "embed_errors": embed_errors,
        "elapsed_seconds": total_elapsed,
    }
    os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\nReport written to {args.report}")

    if embed_errors:
        print(
            f"\nWARNING: {len(embed_errors)} chunks failed to embed and were NOT "
            f"loaded. Check {args.report} and re-run this script (it's resumable "
            f"via upsert - already-loaded chunks won't be duplicated)."
        )


if __name__ == "__main__":
    main()