"""
retriever.py  (DRAG/search/)

Retrieval layer for the Sahara RAG agents.

Pipeline:
  1. Vector search: Ollama nomic-embed-text over Chroma (over-fetch, then rerank)
  2. Keyword search (BM25, built in memory from the same chunks) on the user's own words.
     Vectors blur exact legal terms; keywords catch them. The top keyword hits get reserved slots.
  3. Recent-law search restricted to finance_act / sro, with reserved slots (floor on relevance)
  4. Rerank: similarity + keyword bonus + source authority + applicability - junk penalty
  5. Pinned chunks for known-critical tables, triggered by the USER'S words only
  6. Collapse split_from pieces; return top_k with scoring details and needs_verification

CLI:
  python retriever.py inspect
  python retriever.py ids ordinance "ordinance:61"
  python retriever.py query "question" --income has_salary_income --entity individual --text
"""
from __future__ import annotations

import argparse
import ast
import heapq
import logging
import math
import os
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

import requests

from audience import allowed      # who each chunk of law is for (the pipelines' tags)

log = logging.getLogger("sahara.retriever")

# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
DRAG_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = DRAG_DIR / "models"                                  # SAHARA's trained models (not in git)
SAHARA_CHROMA_PATH = str(DRAG_DIR / "library" / "chroma_db_sahara")  # built by build_index.py with sahara-bge-base
NOMIC_CHROMA_PATH = str(DRAG_DIR / "library" / "chroma_db")          # the original (nomic-embed-text via Ollama)
# The database built with SAHARA's own model is used when it exists; otherwise the original one.
DEFAULT_CHROMA_PATH = SAHARA_CHROMA_PATH if Path(SAHARA_CHROMA_PATH).exists() else NOMIC_CHROMA_PATH
CHROMA_PATH = os.environ.get("CHROMA_PATH") or DEFAULT_CHROMA_PATH
if not Path(CHROMA_PATH).exists() and Path(DEFAULT_CHROMA_PATH).exists():
    # e.g. an old CHROMA_PATH in backend/.env that points at the database's former location
    log.warning("CHROMA_PATH %s not found; using %s", CHROMA_PATH, DEFAULT_CHROMA_PATH)
    CHROMA_PATH = DEFAULT_CHROMA_PATH
COLLECTION = "tax_chunks"
OLLAMA_URL = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
QUERY_PREFIX = ""          # must match how load_chroma.py embedded documents

# Second stage: SAHARA's trained reranker re-scores the best RERANK_CANDIDATES chunks (with the sahara database).
# SAHARA_RERANK=0 in the environment switches it off.
RERANK_CANDIDATES = 20
RERANK_ON = os.environ.get("SAHARA_RERANK", "1").strip().lower() not in ("0", "false", "no", "off")
# With SAHARA's model the search runs as it was measured (model -> top candidates -> reranker): no keyword mixing,
# source boosts or reserved slots, which were tuned for nomic-embed-text. SAHARA_HYBRID=1 turns them back on.
SAHARA_HYBRID = os.environ.get("SAHARA_HYBRID", "0").strip().lower() in ("1", "true", "yes", "on")

OVERFETCH = 40
TOP_K = 8

# Keyword (BM25) search
HYBRID = True
LEX_FETCH = 30
LEX_WEIGHT = 0.8           # added to the score: weight * (bm25 / best bm25)
LEX_QUOTA = 2              # top keyword hits guaranteed a slot...
LEX_MIN_NORM = 0.4         # ...if at least this fraction of the best keyword score

# Recent-law reservation
AMEND_SOURCES = ["finance_act", "sro"]
AMEND_FETCH = 10
AMEND_QUOTA = 3
AMEND_MIN_SIM = 0.30

SOURCE_BOOST: list[tuple[str, float]] = [
    ("finance_act", 0.30),
    ("sro", 0.20),
    ("rules", 0.08),
    ("wht", 0.05),
    ("ordinance", 0.00),
]

APPLIES_MATCH = 0.05
INCOME_MISMATCH = 0.04
ENTITY_MISMATCH = 0.06
UNKNOWN_SOURCE_PENALTY = 0.15
PIN_BONUS = 0.50

# (keywords in the USER'S question, exact chunk ids to pin). Keep keywords narrow: a pin
# that fires on an unrelated question puts a misleading source in front of the model.
# The slab pin (finance_act:5(44)(a):66) was removed: that chunk is the Finance Act 2026 table, which applies from
# tax year 2027, while SAHARA answers and calculates for tax year 2026 (tax-Calculations/tables.py). Pinning it put
# next year's slabs at the top of every slab question.
PINNED_RULES: list[tuple[list[str], list[str]]] = []


def auto_pins(question: str) -> list[str]:
    q = question.lower()
    out: list[str] = []
    for keywords, ids in PINNED_RULES:
        if any(k in q for k in keywords):
            out.extend(i for i in ids if i not in out)
    return out


# ----------------------------------------------------------------------------
# Keyword index (BM25)
# ----------------------------------------------------------------------------
_STOP = {
    "the", "of", "a", "an", "and", "or", "to", "in", "for", "on", "by", "is", "are", "be", "do", "does",
    "i", "my", "me", "you", "your", "we", "it", "this", "that", "with", "as", "at", "from", "if", "any",
    "which", "shall", "such", "has", "have", "can", "how", "what", "get", "there", "their", "than", "then",
}


def _tokens(text: str) -> list[str]:
    out = []
    for t in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if t in _STOP or len(t) < 2:
            continue
        if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]                       # crude plural stemming: donations -> donation
        out.append(t)
    return out


class LexicalIndex:
    K1, B = 1.5, 0.75

    def __init__(self, ids: list[str], docs: list[str]):
        self.ids = ids
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.lengths: list[int] = []
        for i, d in enumerate(docs):
            toks = _tokens(d)
            self.lengths.append(len(toks))
            for t, tf in Counter(toks).items():
                self.postings[t].append((i, tf))
        self.n = len(ids)
        self.avgdl = (sum(self.lengths) / self.n) if self.n else 1.0

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        scores: dict[int, float] = defaultdict(float)
        for t in set(_tokens(query)):
            plist = self.postings.get(t)
            if not plist:
                continue
            idf = math.log(1 + (self.n - len(plist) + 0.5) / (len(plist) + 0.5))
            for i, tf in plist:
                norm = tf + self.K1 * (1 - self.B + self.B * self.lengths[i] / self.avgdl)
                scores[i] += idf * tf * (self.K1 + 1) / norm
        top = heapq.nlargest(k, scores.items(), key=lambda kv: kv[1])
        return [(self.ids[i], s) for i, s in top]


# ----------------------------------------------------------------------------
# Data classes
# ----------------------------------------------------------------------------
@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    metadata: dict
    score: float
    similarity: float
    raw_rank: int | None
    boosts: dict = field(default_factory=dict)
    lex_rank: int | None = None
    pinned: bool = False
    reserved: bool = False
    reserved_by: str = ""        # "recent_law" or "keyword"
    needs_verification: bool = False
    merged_pieces: int = 1
    rerank_score: float | None = None

    @property
    def citation(self) -> dict:
        m = self.metadata
        return {
            "chunk_id": self.chunk_id,
            "section_id": m.get("section_id"),
            "source_document": m.get("source_document"),
            "page_range": m.get("page_range"),
        }


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk]
    filter_relaxed: bool = False
    missing_pins: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in {"true", "1", "yes", "y"}


def _source_boost(chunk_id: str, meta: dict) -> float:
    for haystack in (str(meta.get("source_type", "")), chunk_id, str(meta.get("source_document", ""))):
        h = haystack.lower()
        for key, boost in SOURCE_BOOST:
            if key in h:
                return boost
    return 0.0


def _parse_applies_when(meta: Mapping) -> dict:
    raw = meta.get("applies_when")
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        v = ast.literal_eval(raw)
        return v if isinstance(v, dict) else {}
    except (ValueError, SyntaxError):
        return {}


def _applicability(meta: dict, income_types: list[str] | None, entity_type: str | None) -> float:
    aw = _parse_applies_when(meta)
    inc = aw.get("income_types") or []
    ent = aw.get("entity_types") or []
    adj = 0.0
    if income_types and inc:
        adj += APPLIES_MATCH if set(inc) & set(income_types) else -INCOME_MISMATCH
    if entity_type and ent:
        adj += APPLIES_MATCH if (entity_type in ent or "any" in ent) else -ENTITY_MISMATCH
    return adj


def _chunk_order(chunk_id: str) -> int:
    m = re.search(r":(\d+)$", chunk_id)
    return int(m.group(1)) if m else 0


def embed(text: str) -> list[float]:
    r = requests.post(
        f"{OLLAMA_URL}/api/embed",
        json={"model": EMBED_MODEL, "input": QUERY_PREFIX + text},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["embeddings"][0]


def chunk_text(text: str, meta: Mapping | None) -> str:
    """A chunk as SAHARA's models saw it in training: its text plus its section heading."""
    title = (meta or {}).get("resolved_title") or ""
    return f"{text or ''} {title}".strip()


_loaded: dict[str, Any] = {}


def _distinct(chunks: list) -> list:
    """Drop chunks whose text repeats one already in the list. The database holds some identical chunks under
    different ids; showing the same text twice wastes a source."""
    seen, out = set(), []
    for c in chunks:
        key = re.sub(r"\W+", "", (c.text or "").lower())[:600]
        if key and key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def _model_path(name: str) -> Path:
    p = Path(name)
    return p if p.is_absolute() or p.exists() else MODELS_DIR / name


def load_encoder(name: str):
    """SAHARA's search model (sentence-transformers), loaded once. Returns (model, query prefix)."""
    if name not in _loaded:
        from sentence_transformers import SentenceTransformer   # only needed with the sahara database
        path = _model_path(name)
        if not path.exists():
            raise FileNotFoundError(f"search model {path} not found (copy the trained models into DRAG/models)")
        model = SentenceTransformer(str(path), device=None)
        prompt = (getattr(model, "prompts", None) or {}).get("query") or ""
        _loaded[name] = (model, prompt)
        log.info("search model loaded: %s", path)
    return _loaded[name]


def load_reranker(name: str = "sahara-reranker"):
    """SAHARA's reranker (cross-encoder), loaded once; None if it isn't there."""
    key = "rerank:" + name
    if key not in _loaded:
        path = _model_path(name)
        if not path.exists():
            log.warning("reranker %s not found: results are not re-ranked", path)
            _loaded[key] = None
        else:
            from sentence_transformers.cross_encoder import CrossEncoder
            _loaded[key] = CrossEncoder(str(path))
            log.info("reranker loaded: %s", path)
    return _loaded[key]


def _build_where(regime_types: list[str] | None, source_types: list[str] | None) -> dict | None:
    conds = []
    if regime_types:
        conds.append({"regime_type": {"$in": regime_types}})
    if source_types:
        conds.append({"source_type": {"$in": source_types}})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"$and": conds}


# ----------------------------------------------------------------------------
# Retriever
# ----------------------------------------------------------------------------
class Retriever:
    def __init__(self, chroma_path: str = CHROMA_PATH, collection: str = COLLECTION, col=None):
        if col is not None:                    # injected collection (tests)
            self.col = col
        else:
            import chromadb                    # lazy: unit tests don't need it
            self.col = chromadb.PersistentClient(path=chroma_path).get_collection(collection)
        self._lex: LexicalIndex | None = None
        self._lex_failed = False
        # The database records the model that embedded it (build_index.py). Questions must be embedded
        # with the same model: SAHARA's own model if recorded, otherwise nomic-embed-text through Ollama.
        info = getattr(self.col, "metadata", None) or {}
        self.embed_model: str | None = info.get("embed_model") if isinstance(info, Mapping) else None
        # ... and the reranker trained with it (recorded since version 2; older databases: sahara-reranker)
        recorded = info.get("rerank_model") if isinstance(info, Mapping) else None
        self.reranker_name: str | None = (os.environ.get("SAHARA_RERANK_MODEL") or recorded or "sahara-reranker") \
            if (self.embed_model and RERANK_ON) else None

    def embed_query(self, text: str) -> list[float]:
        if not self.embed_model:
            return embed(text)                                    # Ollama (module function, patchable in tests)
        model, prompt = load_encoder(os.environ.get("SAHARA_EMBED_MODEL") or self.embed_model)
        return model.encode([prompt + text], normalize_embeddings=True, convert_to_numpy=True)[0].tolist()

    def _lexical(self) -> LexicalIndex | None:
        if not HYBRID or self._lex_failed:
            return None
        if self._lex is None:
            try:
                got = self.col.get(include=["documents", "metadatas"])
                texts = [f"{d or ''} {(m or {}).get('resolved_title') or ''}"      # the heading carries the topic
                         for d, m in zip(got["documents"] or [], got["metadatas"] or [])]
                self._lex = LexicalIndex(got["ids"], texts)
                log.info("keyword index built over %d chunks", self._lex.n)
            except Exception as e:             # never let the keyword layer break retrieval
                log.warning("keyword index unavailable, using vector search only: %s", e)
                self._lex_failed = True
                return None
        return self._lex

    def _resolve_pin(self, pin_id: str) -> list[tuple[str, str, dict]]:
        variants = [pin_id] + ([pin_id.split(":", 1)[1]] if ":" in pin_id else [])
        for v in variants:
            got = self.col.get(ids=[v], include=["documents", "metadatas"])
            if got["ids"]:
                docs, metas = got["documents"] or [""], got["metadatas"] or [None]
                return [(got["ids"][0], docs[0], dict(metas[0] or {}))]
        for v in variants:
            got = self.col.get(where={"section_id": v}, include=["documents", "metadatas"])
            if got["ids"]:
                rows = [(i, d, dict(m or {})) for i, d, m in zip(got["ids"], got["documents"] or [],
                                                                 got["metadatas"] or [])]
                return sorted(rows, key=lambda r: _chunk_order(r[0]))
        return []

    def retrieve(
        self,
        query: str,
        income_types: list[str] | None = None,
        entity_type: str | None = None,
        regime_types: list[str] | None = None,
        source_types: list[str] | None = None,
        top_k: int = TOP_K,
        pin_ids: list[str] | None = None,
        auto_pin: bool = True,
        question: str | None = None,    # the user's own words: used for pin triggers and keyword search
        agent: str | None = None,       # "salaried" / "business" / "freelancer": hide law that is for others (audience.py)
    ) -> RetrievalResult:
        user_text = question or query
        hybrid = not self.embed_model or SAHARA_HYBRID     # keyword mixing and boosts only for the old model
        emb = self.embed_query(query)
        where = _build_where(regime_types, source_types)
        relaxed = False
        inc: Any = ["documents", "metadatas", "distances"]     # Chroma's Include list

        res = self.col.query(query_embeddings=[emb], n_results=OVERFETCH, where=where, include=inc)
        if where and not res["ids"][0]:
            relaxed = True
            res = self.col.query(query_embeddings=[emb], n_results=OVERFETCH, include=inc)

        ids, docs, metas, dists = (res["ids"][0], (res["documents"] or [[]])[0],
                                   (res["metadatas"] or [[]])[0], (res["distances"] or [[]])[0])
        lo, hi = (min(dists), max(dists)) if dists else (0.0, 1.0)
        span = (hi - lo) or 1.0

        def make(cid, doc, meta, d, rank) -> RetrievedChunk:
            meta = meta or {}
            sim = min(1.0, max(0.0, (hi - d) / span))
            boosts = {
                "source": _source_boost(cid, meta),
                "applicability": _applicability(meta, income_types, entity_type),
                "unknown_source": -UNKNOWN_SOURCE_PENALTY if not meta.get("source_document") else 0.0,
            } if hybrid else {}
            return RetrievedChunk(
                chunk_id=cid, text=doc, metadata=meta, score=sim + sum(boosts.values()),
                similarity=sim, raw_rank=rank, boosts=boosts,
                needs_verification=_truthy(meta.get("needs_verification")),
            )

        cands: dict[str, RetrievedChunk] = {}
        for rank, (cid, doc, meta, d) in enumerate(zip(ids, docs, metas, dists)):
            cands[cid] = make(cid, doc, meta, d, rank)

        # Keyword search on the user's own words (skipped when a hard metadata filter is in force)
        lex_hits: list[tuple[str, float]] = []
        lex = self._lexical() if (where is None and hybrid) else None
        if lex is not None:
            raw = lex.search(user_text, LEX_FETCH)
            if raw:
                best = raw[0][1] or 1.0
                lex_hits = [(cid, s / best) for cid, s in raw]
                absent = [cid for cid, _ in lex_hits if cid not in cands]
                if absent:
                    got = self.col.get(ids=absent, include=["documents", "metadatas"])
                    for cid, doc, meta in zip(got["ids"], got["documents"] or [], got["metadatas"] or []):
                        cands[cid] = make(cid, doc, meta, hi, None)        # no vector rank: similarity 0
                for rank, (cid, norm) in enumerate(lex_hits):
                    c = cands.get(cid)
                    if c is not None:
                        bonus = LEX_WEIGHT * norm
                        c.lex_rank = rank
                        c.boosts["lexical"] = bonus
                        c.score += bonus

        # Recent-law candidates (searched within finance_act / sro only)
        amend: list[tuple[float, str]] = []
        for src in (AMEND_SOURCES if hybrid else []):
            a = self.col.query(query_embeddings=[emb], n_results=AMEND_FETCH,
                               where={"source_type": src}, include=inc)
            for cid, doc, meta, d in zip(a["ids"][0], (a["documents"] or [[]])[0],
                                         (a["metadatas"] or [[]])[0], (a["distances"] or [[]])[0]):
                if not (meta or {}).get("source_document"):
                    continue
                if cid not in cands:
                    cands[cid] = make(cid, doc, meta, d, None)
                amend.append((d, cid))
        amend.sort()

        # Pinned chunks, triggered by the user's words only
        wanted_pins = list(pin_ids or [])
        if auto_pin:
            wanted_pins += [p for p in auto_pins(user_text) if p not in wanted_pins]
        missing: list[str] = []
        pinned_chunks: list[RetrievedChunk] = []
        for pin in wanted_pins:
            found = self._resolve_pin(pin)
            if not found:
                missing.append(pin)
                continue
            found_ids = [f[0] for f in found]
            for cid in found_ids:
                cands.pop(cid, None)
            meta = dict(found[0][2])
            meta["merged_ids"] = found_ids
            sb = _source_boost(found_ids[0], meta)
            pinned_chunks.append(RetrievedChunk(
                chunk_id=found_ids[0], text="\n".join(f[1] for f in found), metadata=meta,
                score=1.0 + sb + PIN_BONUS, similarity=1.0, raw_rank=None,
                boosts={"source": sb, "pin": PIN_BONUS}, pinned=True,
                needs_verification=any(_truthy(f[2].get("needs_verification")) for f in found),
                merged_pieces=len(found),
            ))

        ranked = _distinct(self._collapse_splits(sorted(cands.values(), key=lambda c: c.score, reverse=True)))
        if agent:
            ranked = [c for c in ranked if allowed(c.metadata, agent)]
        by_id = {c.chunk_id: c for c in ranked}

        recent_ids = [cid for _, cid in amend
                      if cid in by_id and by_id[cid].similarity >= AMEND_MIN_SIM][:AMEND_QUOTA]
        keyword_ids: list[str] = []
        for cid, norm in lex_hits:
            c = by_id.get(cid)
            if c and norm >= LEX_MIN_NORM and c.metadata.get("source_document"):
                keyword_ids.append(cid)
            if len(keyword_ids) >= LEX_QUOTA:
                break

        final = list(pinned_chunks)
        taken = {c.chunk_id for c in final}
        for label, group in (("recent_law", recent_ids), ("keyword", keyword_ids)):
            for cid in group:
                if cid in by_id and cid not in taken:
                    by_id[cid].reserved = True
                    by_id[cid].reserved_by = label
                    final.append(by_id[cid])
                    taken.add(cid)
        for c in ranked:
            if len(final) >= top_k:
                break
            if c.chunk_id not in taken:
                final.append(c)
                taken.add(c.chunk_id)

        final.sort(key=lambda c: c.score, reverse=True)
        reranker = load_reranker(self.reranker_name) if self.reranker_name else None
        if reranker is not None:
            final = self._rerank(reranker, user_text, pinned_chunks, ranked, top_k)
        return RetrievalResult(chunks=final, filter_relaxed=relaxed, missing_pins=missing)

    @staticmethod
    def _rerank(reranker, question: str, pinned: list[RetrievedChunk], ranked: list[RetrievedChunk],
                top_k: int) -> list[RetrievedChunk]:
        """SAHARA's reranker reads the question with each of the best candidates and orders them.
        Pinned chunks (critical tables asked for by name) stay on top."""
        pinned_ids = {c.chunk_id for c in pinned}
        pool = _distinct([c for c in ranked if c.chunk_id not in pinned_ids])[:RERANK_CANDIDATES]
        if not pool:
            return pinned[:top_k]
        scores = reranker.predict([(question, chunk_text(c.text, c.metadata)) for c in pool],
                                  batch_size=32, show_progress_bar=False)
        for c, s in zip(pool, scores):
            c.rerank_score = float(s)
            c.boosts["rerank"] = float(s)
        pool.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else float("-inf"), reverse=True)
        return (pinned + pool)[:top_k]

    @staticmethod
    def _collapse_splits(ranked: list[RetrievedChunk]) -> list[RetrievedChunk]:
        seen: dict[str, RetrievedChunk] = {}
        out: list[RetrievedChunk] = []
        for c in ranked:
            origin = c.metadata.get("split_from")
            if not origin:
                out.append(c)
            elif origin in seen:
                seen[origin].merged_pieces += 1
            else:
                seen[origin] = c
                out.append(c)
        return out


# ----------------------------------------------------------------------------
# Citation labels (used by backend/law.py; moved here from the old agents/base_agent.py)
# ----------------------------------------------------------------------------
def section_label(md: dict) -> tuple[str | None, str | None]:
    """Best human-readable (section, title) for a chunk. Many Ordinance chunks only carry a
    subsection label like "(1)", which is not worth showing, so it is dropped."""
    resolved = md.get("resolved_section")
    if resolved:
        return str(resolved), md.get("resolved_title") or None
    sec = md.get("section_id")
    if sec and str(sec).upper() != "UNKNOWN" and str(sec)[0].isdigit():
        return str(sec), None
    return None, None


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def _cmd_inspect(r: Retriever) -> None:
    got = r.col.get(include=["metadatas"])
    metas = got["metadatas"] or []
    print(f"{len(metas)} documents in '{COLLECTION}'\n")
    for key in ("source_type", "source_document", "regime_type", "priority", "needs_verification"):
        c = Counter(str(m.get(key)) for m in metas)
        print(f"== {key} ({len(c)} distinct)")
        for val, n in c.most_common(25):
            print(f"   {n:5d}  {val[:100]}")
        print()
    parsed = [_parse_applies_when(m) for m in metas]
    print(f"== applies_when sub-keys: {dict(Counter(k for p in parsed for k in p))}\n")
    for sub in ("income_types", "entity_types", "filer_status", "asset_types", "conditions"):
        c = Counter(str(v) for p in parsed for v in (p.get(sub) or []))
        print(f"== applies_when.{sub} ({len(c)} distinct)")
        for val, n in c.most_common(20):
            print(f"   {n:5d}  {val}")
        print()


def _cmd_ids(r: Retriever, args) -> None:
    got = r.col.get(where={"source_type": args.source}, include=["metadatas"])
    n = 0
    for cid, m in zip(got["ids"], got["metadatas"] or []):
        sec = str(m.get("section_id"))
        if not args.grep or args.grep in cid or args.grep in sec:
            print(f"{cid}  |  section_id={sec}  |  section_number={m.get('section_number')}")
            n += 1
    print(f"\n{n} match(es)")


def _cmd_query(r: Retriever, args) -> None:
    res = r.retrieve(args.question, income_types=args.income, entity_type=args.entity,
                     top_k=args.top, question=args.question)
    if res.filter_relaxed:
        print("[note] metadata filter matched nothing, retried without it")
    for p in res.missing_pins:
        print(f"[warn] pinned id not found (as chunk_id or section_id): {p}")
    print("flags: P=pinned, R=reserved recent-law slot, K=reserved keyword slot, V=needs_verification")
    print(f"{'#':>2} {'score':>6} {'vec':>4} {'kw':>4}  {'flg':4}  chunk_id / source")
    for i, c in enumerate(res.chunks, 1):
        vec = "-" if c.raw_rank is None else str(c.raw_rank + 1)
        kw = "-" if c.lex_rank is None else str(c.lex_rank + 1)
        flags = ("P" if c.pinned else "") + ("R" if c.reserved_by == "recent_law" else "") \
            + ("K" if c.reserved_by == "keyword" else "") + ("V" if c.needs_verification else "")
        extra = f"  (x{c.merged_pieces} pieces)" if c.merged_pieces > 1 else ""
        print(f"{i:>2} {c.score:6.3f} {vec:>4} {kw:>4}  {flags:4}  {c.chunk_id}  [{c.metadata.get('source_document')}]{extra}")
        if args.text:
            print("      " + c.text[:400].replace("\n", " ") + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inspect")
    i = sub.add_parser("ids")
    i.add_argument("source", help="source_type, e.g. finance_act, ordinance")
    i.add_argument("grep", nargs="?", help="substring to match in chunk_id or section_id")
    q = sub.add_parser("query")
    q.add_argument("question")
    q.add_argument("--income", action="append", help="e.g. has_salary_income (repeatable)")
    q.add_argument("--entity", help="individual, company, AOP, trust, sole_proprietor")
    q.add_argument("--top", type=int, default=TOP_K)
    q.add_argument("--text", action="store_true")
    args = ap.parse_args()

    r = Retriever()
    if args.cmd == "inspect":
        _cmd_inspect(r)
    elif args.cmd == "ids":
        _cmd_ids(r, args)
    else:
        _cmd_query(r, args)


if __name__ == "__main__":
    main()
