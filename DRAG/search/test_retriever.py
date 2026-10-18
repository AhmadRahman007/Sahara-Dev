"""Run: python test_retriever.py  (fake Chroma collection and fake embeddings: no Ollama or Chroma needed)"""
import retriever
from retriever import LexicalIndex, Retriever, auto_pins

retriever.embed = lambda text: [0.0]          # no Ollama in tests

PIN_ID = "finance_act:5(44)(a):66"


def _ok(meta, where):
    if not where:
        return True
    if "$and" in where:
        return all(_ok(meta, w) for w in where["$and"])
    (k, v), = where.items()
    if isinstance(v, dict) and "$in" in v:
        return meta.get(k) in v["$in"]
    return meta.get(k) == v


class FakeCol:
    """rows: [(id, text, meta)]; dense_order: ids, best vector match first."""
    def __init__(self, rows, dense_order):
        self.rows = {i: (t, m) for i, t, m in rows}
        self.order = dense_order
        self.metadata: dict = {}                    # a collection's own metadata (the model that built it)

    def query(self, query_embeddings, n_results, where=None, include=None):
        ids = [i for i in self.order if _ok(self.rows[i][1], where)][:n_results]
        return {"ids": [ids], "documents": [[self.rows[i][0] for i in ids]],
                "metadatas": [[self.rows[i][1] for i in ids]],
                "distances": [[0.1 * (k + 1) for k in range(len(ids))]]}

    def get(self, ids=None, where=None, include=None, limit=None):
        sel = [i for i in self.rows if (ids is None or i in ids) and _ok(self.rows[i][1], where)]
        return {"ids": sel, "documents": [self.rows[i][0] for i in sel],
                "metadatas": [self.rows[i][1] for i in sel]}


def ordinance_meta(section):
    return {"source_type": "ordinance", "source_document": "Income Tax Ordinance 2001", "section_id": section}


def corpus():
    rows = [(f"ordinance:{i}:{i}", f"Provision {i} about salary income of a person and tax payable.",
             ordinance_meta(str(i))) for i in range(45)]
    rows.append(("ordinance:61:900",
                 "Charitable donations: a person shall be entitled to a tax credit for donations to an "
                 "approved non-profit organisation.", ordinance_meta("61")))
    rows.append((PIN_ID, "TABLE Where taxable income does not exceed Rs. 600,000 0%",
                 {"source_type": "finance_act", "source_document": "Finance Act 2026", "section_id": "5(44)(a)"}))
    dense = [r[0] for r in rows if r[0] not in ("ordinance:61:900", PIN_ID)] + ["ordinance:61:900", PIN_ID]
    return rows, dense        # donation and pin chunks rank last by vector similarity (outside the top 40)


def test_bm25_finds_keyword_chunk_with_plural_stemming():
    idx = LexicalIndex(["a", "b", "c"], ["salary income tax", "charitable donations credit", "rent of property"])
    assert idx.search("donation credit", 3)[0][0] == "b"


def test_pins_trigger_on_the_users_words_only():
    assert auto_pins("What are the tax slabs?") == []      # the Finance Act 2026 table is TY2027 law: not pinned
    assert auto_pins("Do I get a tax credit for donations?") == []
    assert auto_pins("tax credit rebate exemption salaried individual allowance") == []   # expansion text


def test_expansion_text_does_not_trigger_the_pin():
    rows, dense = corpus()
    r = Retriever(col=FakeCol(rows, dense))
    res = r.retrieve("tax credit salaried individual slab allowance", question="Do I get a tax credit?")
    assert not any(c.pinned for c in res.chunks)


def test_a_requested_pin_is_included_and_first():
    rows, dense = corpus()
    r = Retriever(col=FakeCol(rows, dense))
    res = r.retrieve("What are the tax slabs?", question="What are the tax slabs?", pin_ids=[PIN_ID])
    assert res.chunks[0].pinned and res.chunks[0].chunk_id == PIN_ID and not res.missing_pins


def test_keyword_search_surfaces_chunk_that_vector_search_missed():
    rows, dense = corpus()
    r = Retriever(col=FakeCol(rows, dense))
    res = r.retrieve("tax credit for charitable donations", question="Do I get a tax credit for donations?")
    hit = [c for c in res.chunks if c.chunk_id == "ordinance:61:900"]
    assert hit and hit[0].raw_rank is None and hit[0].lex_rank == 0 and hit[0].reserved_by == "keyword"


def test_section_title_makes_a_chunk_findable_by_keyword():
    rows, dense = corpus()
    rows = [r for r in rows if r[0] != "ordinance:61:900"]
    dense = [d for d in dense if d != "ordinance:61:900"]
    meta = dict(ordinance_meta("(1)"), resolved_title="Charitable donations")
    rows.append(("ordinance:(1):522", "A person shall be entitled to a tax credit in respect of any sum paid.", meta))
    dense.append("ordinance:(1):522")
    r = Retriever(col=FakeCol(rows, dense))
    res = r.retrieve("charitable", question="charitable")
    hit = [c for c in res.chunks if c.chunk_id == "ordinance:(1):522"]
    assert hit and hit[0].lex_rank == 0


def test_hybrid_can_be_switched_off():
    rows, dense = corpus()
    r = Retriever(col=FakeCol(rows, dense))
    retriever.HYBRID = False
    try:
        res = r.retrieve("tax credit for charitable donations", question="donations")
    finally:
        retriever.HYBRID = True
    assert not any(c.chunk_id == "ordinance:61:900" for c in res.chunks)


def test_keyword_layer_failure_falls_back_to_vectors():
    rows, dense = corpus()
    col = FakeCol(rows, dense)
    r = Retriever(col=col)
    original = col.get
    col.get = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")) if k.get("ids") is None and k.get("where") is None else original(*a, **k)
    res = r.retrieve("tax credit", question="tax credit")
    assert res.chunks                                   # still answered from vector search


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok  ", f.__name__)
    print(f"\n{len(fns)} tests passed")


def test_sahara_database_searches_as_measured(monkeypatch):
    """A database built by build_index.py records its model: questions are embedded with it, and only its
    vector matches are candidates (no keyword mixing or source boosts) unless SAHARA_HYBRID is on."""
    rows = [("ordinance:1", "medical allowance exempt", ordinance_meta("139")),
            ("ordinance:2", "plot plot plot plot advance tax plot", {"source_type": "sro", "source_document": "SRO"}),
            ("ordinance:3", "salary of an employee", ordinance_meta("12"))]
    col = FakeCol(rows, dense_order=["ordinance:1", "ordinance:3"])     # the vector search never returns row 2
    col.metadata = {"embed_model": "sahara-bge-base"}

    class FakeModel:
        def encode(self, texts, **kw):
            import numpy as np
            return np.zeros((len(texts), 4))
    monkeypatch.setattr(retriever, "load_encoder", lambda name: (FakeModel(), "query: "))
    monkeypatch.setattr(retriever, "load_reranker", lambda name: None)
    r = Retriever(col=col)
    assert r.embed_model == "sahara-bge-base"
    ids = [c.chunk_id for c in r.retrieve("plot advance tax", top_k=3).chunks]
    assert ids == ["ordinance:1", "ordinance:3"]                    # keyword-only match not mixed in
    monkeypatch.setattr(retriever, "SAHARA_HYBRID", True)
    ids = [c.chunk_id for c in Retriever(col=col).retrieve("plot advance tax", top_k=3).chunks]
    assert "ordinance:2" in ids                                      # with SAHARA_HYBRID the keyword hit is back


def test_reranker_follows_the_database(monkeypatch):
    """The database records the reranker trained with its search model (v2); old databases use sahara-reranker;
    SAHARA_RERANK_MODEL overrides both."""
    monkeypatch.setattr(retriever, "RERANK_ON", True)
    monkeypatch.delenv("SAHARA_RERANK_MODEL", raising=False)
    col = FakeCol([("ordinance:1", "x", ordinance_meta("1"))], dense_order=["ordinance:1"])
    col.metadata = {"embed_model": "sahara-bge-base"}
    assert Retriever(col=col).reranker_name == "sahara-reranker"
    col.metadata = {"embed_model": "sahara-bge-base-v2", "rerank_model": "sahara-reranker-v2"}
    assert Retriever(col=col).reranker_name == "sahara-reranker-v2"
    monkeypatch.setenv("SAHARA_RERANK_MODEL", "other")
    assert Retriever(col=col).reranker_name == "other"
    col.metadata = {}
    assert Retriever(col=col).reranker_name is None              # the old nomic database: no reranker


def test_identical_chunks_are_shown_once():
    rows = [("ordinance:1", "TABLE holding period rates", ordinance_meta("236C")),
            ("ordinance:2", "TABLE  holding period rates", ordinance_meta("236C")),     # same text, other id
            ("ordinance:3", "advance tax on purchase of property", ordinance_meta("236K"))]
    r = Retriever(col=FakeCol(rows, dense_order=["ordinance:1", "ordinance:2", "ordinance:3"]))
    ids = [c.chunk_id for c in r.retrieve("property tax", top_k=3, auto_pin=False).chunks]
    assert "ordinance:2" not in ids and {"ordinance:1", "ordinance:3"} <= set(ids)


def test_agents_only_see_law_for_their_taxpayer():
    """The salaried agent never shows company-only law; the business agent never shows salary-only law."""
    company = {**ordinance_meta("32"), "applies_when": "{'income_types': [], 'entity_types': ['company'], "
                                                       "'filer_status': [], 'asset_types': [], 'conditions': []}"}
    salary = {**ordinance_meta("12"), "applies_when": "{'income_types': ['has_salary_income'], 'entity_types': []}"}
    everyone = ordinance_meta("114")                       # no tags: applies to everyone
    rows = [("ordinance:1", "company accounts", company), ("ordinance:2", "salary income", salary),
            ("ordinance:3", "filing a return", everyone)]
    r = Retriever(col=FakeCol(rows, dense_order=["ordinance:1", "ordinance:2", "ordinance:3"]))
    ids = lambda agent: [c.chunk_id for c in r.retrieve("tax", top_k=3, auto_pin=False, agent=agent).chunks]
    assert set(ids("salaried")) == {"ordinance:2", "ordinance:3"}
    assert set(ids("business")) == {"ordinance:1", "ordinance:3"}
    assert set(ids("freelancer")) == {"ordinance:3"}
    assert set(ids(None)) == {"ordinance:1", "ordinance:2", "ordinance:3"}


def test_tags_with_every_income_type_mean_everyone():
    from audience import allowed
    all_types = ("{'income_types': ['has_salary_income', 'has_rental_income', 'has_business_income', "
                 "'has_capital_gains', 'has_dividend_income'], 'entity_types': ['individual', 'company']}")
    assert all(allowed({"applies_when": all_types}, a) for a in ("salaried", "business", "freelancer"))
    assert allowed({"applies_when": "not a dict"}, "salaried")          # unreadable tags: shown to everyone
