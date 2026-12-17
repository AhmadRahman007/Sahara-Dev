"""Meaning-based search (dense.py) and its place in lookup.retrieve_law_sections(dense=True). A small stand-in encoder replaces the
real model, so these run without downloading anything; what the model actually finds is measured by
05_eval_retrieval.py --dense, not here."""

import csv
import importlib.util
import re
import shutil
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import dense as D  # noqa: E402
import lookup as L  # noqa: E402

REAL_DB = BUILD / "sahara.db"
needs_db = pytest.mark.skipif(not REAL_DB.exists(), reason="sahara.db not built on this machine")


def fake_encoder(dim: int = 256, synonyms: dict[str, str] | None = None):
    """Bag of words hashed into `dim` buckets, normalised. `synonyms` maps a word to another before hashing, so a
    test can stand in for "the model knows this Urdu word means that English word"."""
    syn = synonyms or {}

    def encode(texts):
        out = np.zeros((len(texts), dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"\w+", t.lower()):
                if w in ("query", "passage"):
                    continue
                w = syn.get(w, w)
                out[i, int.from_bytes(w.encode("utf-8"), "little") % dim] += 1.0
            n = np.linalg.norm(out[i])
            if n:
                out[i] /= n
        return out
    return encode


def test_family_chunks_labels_and_rrf():
    assert D.family("ITO/s13/ss7") == "ITO/s13" and D.family("ITR/s80B") == "ITR/s80B"
    assert D.family("ITO/sch1/pI/divI/cl1") == "ITO/sch1/pI/divI/cl1"
    assert D.family("SRO/879(I)/2026") == "SRO/879(I)/2026"
    words = " ".join(f"w{i}" for i in range(400))
    parts = D.chunks(words, 180, 40)
    assert [len(p.split()) for p in parts] == [180, 180, 120] and parts[1].split()[0] == "w140"
    assert D.chunks("") == [] and D.chunks("a b", 180, 40) == ["a b"]
    assert D.unit_label("ITO2001", "ITO/s116") == "Income Tax Ordinance 2001, section 116"
    assert D.unit_label("RULES2002", "ITR/s80B") == "Income Tax Rules 2002, rule 80B"
    assert D.rrf([["a", "b", "c"], ["c", "a"]]) == ["a", "c", "b"]
    assert D.rrf([["x"], []]) == ["x"]


def test_search_scores_a_provision_by_its_best_piece():
    enc = fake_encoder()
    texts = ["passage: zakat deduction allowance", "passage: wealth statement assets spouse",
             "passage: something else entirely", "passage: assets spouse gold jewellery"]
    idx = D.DenseIndex(["ITO/s60", "ITO/s116/ss1", "ITO/s1", "ITO/s116/ss2"], enc(texts), "fake", enc)
    found = idx.search("gold jewellery of spouse")
    assert found[0][0] == "ITO/s116" and len({f for f, _ in found}) == len(found)
    assert idx.search("   ") == []


def test_csls_demotes_a_piece_that_resembles_everything():
    """Three pieces about distinct topics, a hub piece equally close to all of them, and a question halfway between
    one topic and the hub: plain cosine prefers the hub, CSLS prefers the real topic."""
    v = np.eye(4, dtype=np.float32)
    hub = (v[0] + v[1] + v[2]) / np.sqrt(3)
    a = np.array([1, 0, 0, 0.0], dtype=np.float32)
    mat = np.stack([a, v[1], v[2], hub]).astype(np.float32)
    q = (0.55 * a + 0.45 * hub)
    q = (q / np.linalg.norm(q)).astype(np.float32)
    idx = D.DenseIndex(["ITO/s1", "ITO/s2", "ITO/s3", "ITO/sch2/pIV"], mat, "fake", lambda texts: np.stack([q]))
    plain = idx.search("x", mode="plain")[0][0]
    csls = idx.search("x", mode="csls")[0][0]
    assert csls == "ITO/s1" and idx.hubness()[3] == max(idx.hubness())
    assert plain in ("ITO/s1", "ITO/sch2/pIV")
    with pytest.raises(ValueError):
        idx.search("x", mode="nonsense")


@needs_db
def test_passages_cover_only_law_in_force():
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    items = D.passages(conn)
    ids = {p for p, _, _ in items}
    omitted = {r[0] for r in conn.execute("SELECT prov_id FROM provision WHERE status = 'omitted'")}
    assert ids and not (ids & omitted)
    assert {"ITO/s116", "ITO/s60", "ITR/s80B", "ITO/sch1/pI/divI"} <= ids
    assert not any(p.startswith("SRO/") for p in ids)          # garbled OCR: kept out of meaning-based search
    assert all(t.startswith("passage: ") for _, _, t in items)
    assert D.passages_sha256(items) == D.passages_sha256(D.passages(conn))       # same database, same passages


@pytest.fixture()
def conn_with_index(monkeypatch, tmp_path):
    """A copy of sahara.db without the Urdu glossary: these tests are about the meaning-based search alone, and a
    loaded glossary (سونا -> gold) would give the keyword search words to match."""
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, copy)
    conn = sqlite3.connect(copy)
    with conn:
        conn.execute("DROP TABLE IF EXISTS glossary")
        conn.execute("DROP TABLE IF EXISTS glossary_meta")
    enc = fake_encoder(synonyms={"سونا": "wealth", "بیوی": "statement", "زکوٰۃ": "zakat"})
    pick = ["ITO/s116", "ITO/s60", "ITO/s12", "ITO/s18"]
    texts = [f"passage: {conn.execute('SELECT heading FROM provision WHERE prov_id=?', (p,)).fetchone()[0]}" for p in pick]
    index = D.DenseIndex(pick, enc(texts), "fake", enc)
    monkeypatch.setattr(D, "index_for", lambda c: index)
    return conn


def test_urdu_question_with_no_shared_words_finds_provisions_only_with_dense(conn_with_index):
    q = "کیا مجھے اپنی بیوی کا سونا بھی بتانا ہوگا؟"
    assert L.retrieve_law_sections(conn_with_index, q, dense=False) == []
    hits = L.retrieve_law_sections(conn_with_index, q, dense=True)
    assert hits and hits[0].prov_id == "ITO/s116" and hits[0].via == "dense"


def test_exact_and_concept_hits_never_move(conn_with_index):
    for q in ["section 149", "is my bonus taxable", "tax deducted by employer"]:
        before = L.retrieve_law_sections(conn_with_index, q, dense=False)
        after = L.retrieve_law_sections(conn_with_index, q, dense=True)
        lead = [h for h in before if h.via in ("exact", "concept")]
        assert [h.prov_id for h in after[:len(lead)]] == [h.prov_id for h in lead], q


def test_without_vectors_dense_behaves_like_today(monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    monkeypatch.setattr(D, "index_for", lambda c: None)
    for q in ["withholding tax on payments to a supplier", "what counts as business income"]:
        assert [h.prov_id for h in L.retrieve_law_sections(conn, q, dense=True)] == [h.prov_id for h in L.retrieve_law_sections(conn, q)]


def test_gate_questions_still_pass_when_dense_adds_nothing(monkeypatch):
    """With an index that finds nothing, the merged fill-up must keep every signed question in the top 3."""
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)

    class Empty:
        def search(self, q, k=30, mode="plain"):
            return []
    monkeypatch.setattr(D, "index_for", lambda c: Empty())
    covers = lambda h, w: h == w or h.startswith(w + "/")
    for f in sorted((BUILD / "checks").glob("retrieval_questions_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if not (r.get("checked_by") or "").strip():          # unsigned: the gate reports it; not a result yet
                continue
            ids = [h.prov_id for h in L.retrieve_law_sections(conn, r["question"], dense=True)[:3]]
            for w in [w.strip() for w in r["expect"].split(";") if w.strip()]:
                assert any(covers(h, w) for h in ids), (r["question"], w, ids)


def test_build_stage_writes_vectors_and_meta(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, copy)
    monkeypatch.setattr(D, "sentence_transformer_encoder", lambda model, device=None: fake_encoder(512))
    spec = importlib.util.spec_from_file_location("build05", BUILD / "05_build_dense.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "argv", ["05_build_dense.py", "--db", str(copy), "--model", "fake-model"])
    assert mod.main() == 0
    conn = sqlite3.connect(copy)
    meta = dict(conn.execute("SELECT key, value FROM dense_meta"))
    n = conn.execute("SELECT count(*) FROM dense_chunk").fetchone()[0]
    assert meta["model"] == "fake-model" and meta["dim"] == "512" and int(meta["pieces"]) == n > 0
    idx = D.DenseIndex.load(conn, fake_encoder(512))
    assert idx.mat.shape == (n, 512) and "ITO/s116" in [p for p, _ in idx.search("wealth statement", 5)]
    # the newest run (the copied database may hold older ones, e.g. a run that crashed before this fix)
    assert conn.execute("SELECT status FROM build_run WHERE stage = '05_build_dense' "
                        "ORDER BY run_id DESC LIMIT 1").fetchone()[0] == "passed"


def test_build_stage_marks_a_crashed_run_failed(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, copy)

    def no_model(model, device=None):
        raise OSError("couldn't connect to 'https://huggingface.co'")
    monkeypatch.setattr(D, "sentence_transformer_encoder", no_model)
    spec = importlib.util.spec_from_file_location("build05b", BUILD / "05_build_dense.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "argv", ["05_build_dense.py", "--db", str(copy)])
    with pytest.raises(OSError):
        mod.main()
    conn = sqlite3.connect(copy)
    assert conn.execute("SELECT status FROM build_run WHERE stage = '05_build_dense' "
                        "ORDER BY run_id DESC LIMIT 1").fetchone()[0] == "failed"


# --- on by default (2026-12-02) ---------------------------------------------------------------------------------

def test_dense_is_on_by_default_and_sahara_dense_0_switches_it_off(conn_with_index, monkeypatch):
    q = "کیا مجھے اپنی بیوی کا سونا بھی بتانا ہوگا؟"
    monkeypatch.delenv("SAHARA_DENSE", raising=False)
    assert D.enabled_by_default()
    hits = L.retrieve_law_sections(conn_with_index, q)
    assert hits and hits[0].prov_id == "ITO/s116" and hits[0].via == "dense"
    monkeypatch.setenv("SAHARA_DENSE", "0")
    assert not D.enabled_by_default() and L.retrieve_law_sections(conn_with_index, q) == []


def test_a_model_that_cannot_load_falls_back_to_bm25(monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)

    class Broken:
        def search(self, q, k=30, mode="plain"):
            raise OSError("couldn't connect to 'https://huggingface.co'")
    monkeypatch.setattr(D, "index_for", lambda c: Broken())
    monkeypatch.setattr(L, "_DENSE_BROKEN", False)
    q = "withholding tax on payments to a supplier"
    want = [h.prov_id for h in L.retrieve_law_sections(conn, q, dense=False)]
    assert [h.prov_id for h in L.retrieve_law_sections(conn, q, dense=True)] == want      # no exception, same as BM25
    assert L._DENSE_BROKEN                                                  # and not retried per question
    assert [h.prov_id for h in L.retrieve_law_sections(conn, q, dense=True)] == want


def test_vectors_from_older_text_are_ignored(tmp_path, monkeypatch):
    if not REAL_DB.exists():
        pytest.skip("sahara.db not built on this machine")
    copy = tmp_path / "sahara.db"
    shutil.copy(REAL_DB, copy)
    monkeypatch.setattr(D, "sentence_transformer_encoder", lambda model, device=None: fake_encoder(64))
    spec = importlib.util.spec_from_file_location("build05c", BUILD / "05_build_dense.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "argv", ["05_build_dense.py", "--db", str(copy), "--model", "fake-model"])
    assert mod.main() == 0
    conn = sqlite3.connect(copy)
    monkeypatch.setattr(D, "_INDEX", {})
    st = D.status(conn)
    assert st["present"] and st["fresh"] and D.index_for(conn) is not None
    with conn:                                    # a rebuild changed the law text, 05_build_dense.py not rerun
        conn.execute("UPDATE provision SET text = text || ' amended' WHERE prov_id = 'ITO/s116'")
    monkeypatch.setattr(D, "_INDEX", {})
    st = D.status(conn)
    assert st["present"] and not st["fresh"] and D.index_for(conn) is None
