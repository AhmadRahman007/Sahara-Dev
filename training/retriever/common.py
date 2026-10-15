"""
Shared helpers for the retriever training and evaluation.

    load_corpus()      every chunk in the DRAG law database (id, text, metadata)
    section_key(meta)  the law section a chunk belongs to, e.g. "ordinance:149", "wht:231B"
    open_collection()  the Chroma collection, opened from a temporary COPY so the database file in
                       the repo is never modified (Chroma rewrites its sqlite file when it opens it)

The database is DRAG/chroma_db_backup_20261009_142106 unless CHROMA_PATH is set.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
DEFAULT_CHROMA = ROOT / "DRAG" / "chroma_db_backup_20261009_142106"
COLLECTION = "tax_chunks"


def chroma_path() -> Path:
    return Path(os.environ.get("CHROMA_PATH") or DEFAULT_CHROMA)


_copies: dict[str, str] = {}


def safe_copy(path: Path) -> str:
    """A throwaway copy of the database folder (deleted when the program ends)."""
    key = str(path.resolve())
    if key not in _copies:
        tmp = tempfile.mkdtemp(prefix="sahara_chroma_")
        shutil.copytree(path, tmp, dirs_exist_ok=True)
        atexit.register(shutil.rmtree, tmp, ignore_errors=True)
        _copies[key] = tmp
    return _copies[key]


def open_collection(path: Path | None = None):
    import chromadb
    return chromadb.PersistentClient(path=safe_copy(path or chroma_path())).get_collection(COLLECTION)


def load_corpus(path: Path | None = None) -> list[dict]:
    """[{id, text, meta}] for every chunk, in database order. Cached in data/corpus.jsonl."""
    cache = DATA / "corpus.jsonl"
    if cache.exists() and path is None:
        return [json.loads(line) for line in cache.open(encoding="utf-8")]
    got = open_collection(path).get(include=["documents", "metadatas"])
    rows = [{"id": i, "text": d or "", "meta": dict(m or {})}
            for i, d, m in zip(got["ids"], got["documents"] or [], got["metadatas"] or [])]
    if path is None:
        DATA.mkdir(parents=True, exist_ok=True)
        with cache.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def section_key(meta: dict, chunk_id: str = "") -> str | None:
    """The section a chunk belongs to, or None when it can't be told reliably
    (many Ordinance chunks only carry a sub-section label such as "(3)")."""
    st = meta.get("source_type") or chunk_id.split(":", 1)[0]
    if st == "ordinance":
        sec = meta.get("resolved_section")
        if not sec:
            m = re.match(r"^(\d+[A-Z]*)", str(meta.get("section_id") or ""))
            sec = m.group(1) if m else None
        return f"ordinance:{sec}" if sec else None
    if st == "wht_card":
        m = re.match(r"^WHT_(\d+[A-Z]*)", str(meta.get("section_id") or ""))
        return f"wht:{m.group(1)}" if m else None
    if st in ("finance_act", "sro"):
        sid = meta.get("section_id")
        return f"{st}:{sid}" if sid and str(sid).upper() != "UNKNOWN" else None
    return None                      # rules: section ids are clause labels only


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
