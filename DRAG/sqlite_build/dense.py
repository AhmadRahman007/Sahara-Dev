"""Meaning-based search (dense retrieval) over the law in force, for questions that share no words with the law:
Urdu script, mixed Urdu and English, everyday wording ("my wife's gold" -> s.116 wealth statement).

How it works
  passages(conn)   every in-force section, schedule part / division / clause of the Ordinance and the Rules, cut into pieces of
                   CHUNK_WORDS words (OVERLAP words shared between neighbours). Each piece starts with where it is:
                   "passage: Income Tax Ordinance 2001, section 116. CHAPTER X > Wealth statement. <words>".
  05_build_dense.py encodes the pieces once with MODEL_NAME and stores the vectors in sahara.db (dense_chunk,
                   dense_meta: model, settings and a hash of every passage, so a build always says what it used).
  DenseIndex.search(question) encodes "query: <question>" and scores each provision by its best piece.
                   mode="csls" lowers each piece by how alike it is to its HUB_K nearest pieces (cross-domain
                   similarity local scaling): pieces that resemble everything, such as long repetitive schedules,
                   stop winning every question.
  SROs are not embedded: their text is OCR and largely garbled ("Government ofPrkislaI Revenu€ Divhion"), and such
  pieces came out on top for unrelated Urdu questions (2026-12-02 dev run). They stay reachable by exact reference
  and BM25, and their amendments travel with the provisions they change.
  rrf(...)         merges rankings (reciprocal rank fusion, k=60): lookup.retrieve_law_sections uses it to merge BM25 and this.
The model runs only where the database is read (the server or Laiba's laptop); nothing is sent anywhere.
Deterministic given the model and the stored vectors.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import sys
from collections.abc import Callable

import numpy as np

MODEL_NAME = "intfloat/multilingual-e5-small"      # MIT licence; 384 dimensions; reads Urdu and English
CHUNK_WORDS = 180
OVERLAP = 40
UNIT_KINDS = ("section", "schedule_part", "division", "clause")
HUB_K = 10
DOC_LABEL = {"ITO2001": "Income Tax Ordinance 2001", "RULES2002": "Income Tax Rules 2002"}

Encoder = Callable[[list[str]], np.ndarray]


def family(prov_id: str) -> str:
    """The unit a hit is counted as: ITO/s13/ss7 -> ITO/s13; schedule items and SROs stay as they are."""
    parts = prov_id.split("/")
    if len(parts) >= 2 and re.fullmatch(r"s\d+[A-Z]*", parts[1]):
        return "/".join(parts[:2])
    return prov_id


def unit_label(doc_id: str, prov_id: str) -> str:
    m = re.fullmatch(r"(ITO|ITR)/s(\d+[A-Z]*)", prov_id)
    if m:
        return f"{DOC_LABEL.get(doc_id, doc_id)}, {'section' if m.group(1) == 'ITO' else 'rule'} {m.group(2)}"
    if doc_id.startswith("SRO"):
        return f"SRO {prov_id.split('/', 1)[-1]}"
    return DOC_LABEL.get(doc_id, doc_id)


def chunks(text: str, words: int = CHUNK_WORDS, overlap: int = OVERLAP) -> list[str]:
    w = text.split()
    if not w:
        return []
    step = max(1, words - overlap)
    out = []
    for start in range(0, len(w), step):
        out.append(" ".join(w[start:start + words]))
        if start + words >= len(w):
            break
    return out


def heading_chain(conn: sqlite3.Connection, prov_id: str, levels: int = 2) -> str:
    found, pid = [], prov_id
    while pid and len(found) < levels:
        row = conn.execute("SELECT heading, parent_id FROM provision WHERE prov_id = ?", (pid,)).fetchone()
        if not row:
            break
        if row[0] and row[0].strip():
            found.append(row[0].strip())
        pid = row[1]
    return " > ".join(reversed(found))


def units(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """(prov_id, doc_id, text) of every provision that is embedded, in a fixed order."""
    marks = ",".join("?" * len(UNIT_KINDS))
    return conn.execute(
        f"SELECT prov_id, doc_id, coalesce(text, '') FROM provision "
        f"WHERE status = 'in_force' AND kind IN ({marks}) AND doc_id IN ('ITO2001', 'RULES2002') "
        f"ORDER BY doc_id, sort_key, prov_id",
        UNIT_KINDS).fetchall()


def passages(conn: sqlite3.Connection, words: int = CHUNK_WORDS, overlap: int = OVERLAP) -> list[tuple[str, int, str]]:
    out = []
    for prov_id, doc_id, text in units(conn):
        head = f"{unit_label(doc_id, prov_id)}. {heading_chain(conn, prov_id)}."
        for i, piece in enumerate(chunks(text, words, overlap) or [""]):
            out.append((prov_id, i, f"passage: {head} {piece}".strip()))
    return out


def passages_sha256(items: list[tuple[str, int, str]]) -> str:
    h = hashlib.sha256()
    for prov_id, i, text in items:
        h.update(f"{prov_id}\t{i}\t{text}\n".encode("utf-8"))
    return h.hexdigest()


def rrf(rankings: list[list[str]], k: int = 60) -> list[str]:
    """Reciprocal rank fusion: score = sum over rankings of 1 / (k + rank). Ties keep the first ranking's order."""
    score: dict[str, float] = {}
    first: dict[str, tuple[int, int]] = {}
    for r_i, ranking in enumerate(rankings):
        for rank, item in enumerate(ranking, start=1):
            score[item] = score.get(item, 0.0) + 1.0 / (k + rank)
            first.setdefault(item, (r_i, rank))
    return sorted(score, key=lambda x: (-score[x], first[x]))


def sentence_transformer_encoder(model_name: str = MODEL_NAME, device: str | None = None) -> Encoder:
    from sentence_transformers import SentenceTransformer   # only where the model is actually used
    model = SentenceTransformer(model_name, device=device)

    def encode(texts: list[str]) -> np.ndarray:
        return np.asarray(model.encode(texts, batch_size=64, normalize_embeddings=True, convert_to_numpy=True),
                          dtype=np.float32)
    return encode


SCHEMA = """
CREATE TABLE IF NOT EXISTS dense_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dense_chunk (
    prov_id  TEXT NOT NULL,
    chunk_no INTEGER NOT NULL,
    vec      BLOB NOT NULL,              -- float32, normalised
    PRIMARY KEY (prov_id, chunk_no)
);
"""


class DenseIndex:
    def __init__(self, ids: list[str], mat: np.ndarray, model: str, encode: Encoder | None = None):
        self.ids, self.mat, self.model = ids, mat, model
        self._encode = encode
        self._hub: np.ndarray | None = None

    def hubness(self) -> np.ndarray:
        """For each piece, the mean similarity to its HUB_K nearest other pieces (computed once, from the stored
        vectors). High for pieces that resemble many others."""
        if self._hub is None:
            n, k = len(self.ids), min(HUB_K, max(1, len(self.ids) - 1))
            hub = np.zeros(n, dtype=np.float32)
            for start in range(0, n, 512):
                sims = self.mat[start:start + 512] @ self.mat.T
                for i in range(sims.shape[0]):
                    sims[i, start + i] = -np.inf                       # not itself
                top = np.partition(sims, -k, axis=1)[:, -k:]
                hub[start:start + sims.shape[0]] = top.mean(axis=1)
            self._hub = hub
        return self._hub

    @classmethod
    def load(cls, conn: sqlite3.Connection, encode: Encoder | None = None) -> DenseIndex | None:
        """None when the database has no dense vectors (05_build_dense.py not run): callers fall back to BM25."""
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not {"dense_meta", "dense_chunk"} <= have:
            return None
        meta = dict(conn.execute("SELECT key, value FROM dense_meta").fetchall())
        rows = conn.execute("SELECT prov_id, vec FROM dense_chunk ORDER BY rowid").fetchall()
        if not rows:
            return None
        dim = int(meta["dim"])
        mat = np.frombuffer(b"".join(r[1] for r in rows), dtype=np.float32).reshape(len(rows), dim)
        return cls([r[0] for r in rows], mat, meta["model"], encode)

    def encode_query(self, question: str) -> np.ndarray:
        if self._encode is None:
            self._encode = sentence_transformer_encoder(self.model)
        return self._encode([f"query: {question.strip()}"])[0]

    def search(self, question: str, k: int = 30, mode: str = "plain") -> list[tuple[str, float]]:
        """Provisions by their best-matching piece, best first (family level: a rule's pieces count for the rule).
        mode "plain": cosine similarity; "csls": 2 * cosine - hubness of the piece."""
        if not question.strip():
            return []
        scores = self.mat @ self.encode_query(question)
        if mode == "csls":
            scores = 2 * scores - self.hubness()
        elif mode != "plain":
            raise ValueError(f"unknown dense mode {mode!r}")
        best: dict[str, float] = {}
        for pid, s in zip(self.ids, scores.tolist()):
            f = family(pid)
            if s > best.get(f, -1e9):
                best[f] = s
        return sorted(best.items(), key=lambda kv: -kv[1])[:k]


def enabled_by_default() -> bool:
    """On unless SAHARA_DENSE=0. On by default since 2026-12-02, after the test split confirmed the dev result
    (Urdu script 0/18 -> 7/18 in the top 3) and the 65-question gate passed with it."""
    return os.environ.get("SAHARA_DENSE", "1").strip() != "0"


def status(conn: sqlite3.Connection) -> dict:
    """What the database holds. fresh: the stored passage hash equals the passages of the law as it is now, so a
    rebuild of the provisions without rerunning 05_build_dense.py is noticed (vectors from the old text are never used)."""
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    meta = dict(conn.execute("SELECT key, value FROM dense_meta").fetchall()) if "dense_meta" in have else {}
    if not meta:
        return {"present": False, "fresh": False, "model": None, "pieces": None, "passages_sha256": None}
    words, overlap = int(meta.get("chunk_words", CHUNK_WORDS)), int(meta.get("overlap", OVERLAP))
    fresh = passages_sha256(passages(conn, words, overlap)) == meta.get("passages_sha256")
    return {"present": True, "fresh": fresh, "model": meta.get("model"), "pieces": meta.get("pieces"),
            "passages_sha256": meta.get("passages_sha256")}


_INDEX: dict[str, DenseIndex | None] = {}


def index_for(conn: sqlite3.Connection) -> DenseIndex | None:
    """One loaded index per database file (the query model is loaded on first search). None when there are no
    vectors, or when they were built from text that has since changed: callers then use BM25 alone."""
    path = conn.execute("PRAGMA database_list").fetchone()[2] or ":memory:"
    if path not in _INDEX:
        st = status(conn)
        if st["present"] and not st["fresh"]:
            print("dense: the vectors were built from older text; using BM25 only. Rerun 05_build_dense.py.",
                  file=sys.stderr)
        _INDEX[path] = DenseIndex.load(conn) if st["fresh"] else None
    return _INDEX[path]
