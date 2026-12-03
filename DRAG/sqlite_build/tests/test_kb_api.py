"""kb_api.py: arithmetic on synthetic rows (runs anywhere), then end-to-end checks against the real sahara.db
(skipped when the database has not been built on this machine)."""

import csv
import hashlib
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import kb_api  # noqa: E402

# clause (1) as printed on pdf p.491 (TY2026 and TY2027)
CL1 = [
    {"row_no": 1, "lower_excl": 0, "upper_incl": 600_000, "fixed_amount": 0, "rate_percent": 0.0},
    {"row_no": 2, "lower_excl": 600_000, "upper_incl": 1_200_000, "fixed_amount": 0, "rate_percent": 15.0},
    {"row_no": 3, "lower_excl": 1_200_000, "upper_incl": 1_600_000, "fixed_amount": 90_000, "rate_percent": 20.0},
    {"row_no": 4, "lower_excl": 1_600_000, "upper_incl": 3_200_000, "fixed_amount": 170_000, "rate_percent": 30.0},
    {"row_no": 5, "lower_excl": 3_200_000, "upper_incl": 5_600_000, "fixed_amount": 650_000, "rate_percent": 40.0},
    {"row_no": 6, "lower_excl": 5_600_000, "upper_incl": None, "fixed_amount": 1_610_000, "rate_percent": 45.0},
]


@pytest.mark.parametrize("income, row, tax", [
    (0, 1, 0), (600_000, 1, 0), (600_001, 2, 0.15), (1_200_000, 2, 90_000),
    (2_000_000, 4, 290_000), (5_600_000, 5, 1_610_000), (6_600_000, 6, 2_060_000),
])
def test_brackets_and_continuity(income, row, tax):
    r = kb_api.compute(CL1, income, 2027, "other", False)
    assert r["slab_row"] == row
    assert r["income_tax"] == pytest.approx(tax)


def test_professional_firm_proviso_only_changes_row_6():
    assert kb_api.compute(CL1, 6_600_000, 2027, "other", True)["income_tax"] == 2_010_000
    assert kb_api.compute(CL1, 5_000_000, 2027, "other", True)["income_tax"] == \
        kb_api.compute(CL1, 5_000_000, 2027, "other", False)["income_tax"]
    with pytest.raises(ValueError):
        kb_api.compute(CL1, 6_600_000, 2027, "salaried", True)


def test_surcharge_rules():
    r = kb_api.compute(CL1, 12_000_000, 2027, "other", False)
    assert (r["income_tax"], r["surcharge"], r["total"]) == (4_490_000, 449_000, 4_939_000)
    assert kb_api.compute(CL1, 10_000_000, 2027, "other", False)["surcharge"] == 0     # must EXCEED ten million
    assert kb_api.compute(CL1, 12_000_000, 2027, "salaried", False)["surcharge"] == 0  # FA 2026: no surcharge
    assert kb_api.compute(CL1, 12_000_000, 2026, "salaried", False)["surcharge"] == pytest.approx(4_490_000 * 0.09)
    with pytest.raises(ValueError):
        kb_api.compute(CL1, 12_000_000, 2030, "other", False)


# ------------------------------------------------------------------ against the real database
REAL_DB = BUILD / "sahara.db"
needs_db = pytest.mark.skipif(not REAL_DB.exists(), reason="sahara.db not built on this machine")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    kb_api.DB_PATH = REAL_DB
    return TestClient(kb_api.app)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@needs_db
def test_surcharge_sources_still_in_law(client):
    s4ab = client.get("/provision/ITO/s4AB").json()
    for words in ("ten percent", "nine percent", "rupees ten million"):
        assert words in s4ab["text"]
    fa = {a["amend_id"]: a for a in s4ab["amendments"]}
    assert "no surcharge" in fa["FA2026/s5/2/b"]["new_text"] and fa["FA2026/s5/2/b"]["effective_tax_year"] == 2027
    assert "40%" in client.get("/provision/ITO/sch1/pI/divI/cl1").json()["text"]   # the proviso


@needs_db
def test_api_matches_signed_slabs_and_retrieval(client):
    before = sha(REAL_DB)
    for ty in (2026, 2027):
        rows = client.get("/slabs", params={"tax_year": ty, "taxpayer": "other"}).json()["rows"]
        assert [(r["lower_excl"], r["fixed_amount"], r["rate_percent"]) for r in rows] == \
            [(r["lower_excl"], r["fixed_amount"], r["rate_percent"]) for r in CL1]
        for taxpayer in ("salaried", "other"):     # continuity: each row's fixed amount = tax at its lower limit
            rows = client.get("/slabs", params={"tax_year": ty, "taxpayer": taxpayer}).json()["rows"]
            for prev, cur in zip(rows, rows[1:]):
                assert cur["lower_excl"] == prev["upper_incl"]
                assert cur["fixed_amount"] == pytest.approx(
                    prev["fixed_amount"] + (prev["upper_incl"] - prev["lower_excl"]) * prev["rate_percent"] / 100)
    # every signed retrieval question (the 51, plus the shared-phrase checks): expected provisions in the top 3
    for qfile in sorted((BUILD / "checks").glob("retrieval_questions_*.csv")):   # salaried, business, shared, ...
        with qfile.open(newline="", encoding="utf-8") as f:
            for q in csv.DictReader(f):
                if not (q.get("checked_by") or "").strip():      # unsigned: the gate reports it; not a result yet
                    continue
                ids = [h["prov_id"] for h in client.get("/retrieve", params={"q": q["question"], "k": 5}).json()["hits"]]
                for want in [w.strip() for w in q["expect"].split(";") if w.strip()]:
                    assert any(i == want or i.startswith(want + "/") for i in ids[:3]), (q["question"], ids)
    assert sha(REAL_DB) == before    # read-only: nothing above wrote to the database


@needs_db
def test_version_and_errors(client):
    v = client.get("/version").json()
    assert v["tax_years"] == [2026, 2027] and v["last_build_run"]["run_id"] >= 100
    assert client.get("/provision/ITO/s99999").status_code == 404
    assert client.get("/slabs", params={"tax_year": 2031, "taxpayer": "other"}).status_code == 404
    r = client.post("/calculate", json={"tax_year": 2027, "taxable_income": 2_000_000, "taxpayer": "other"})
    assert r.json()["total"] == 290_000


# ------------------------------------------------------------------ recency: newer sources must not be pushed down
def test_amendment_status_rules():
    st = kb_api.amendment_status
    assert st(2027, None, 2026) == "future" and st(2027, None, 2027) == "in_force"
    assert st(None, "2026-01-08", 2026) == "in_force"      # SRO inside TY2026 (Jul 2025 - Jun 2026)
    assert st(None, "2026-01-08", 2027) == "in_force"
    assert st(None, "2026-07-01", 2026) == "future"        # dated after TY2026 ended
    assert st(None, None, 2027) == "unknown"               # never silently 'future'


@needs_db
def test_in_force_amendments_come_first(client):
    # SRO 17 of 2026 (dated 8 Jan 2026) changes rule 81B: in force for TY2027, not 'future'
    a = client.get("/provision/ITR/s81B", params={"tax_year": 2027}).json()["amendments"]
    assert [x["status_for_tax_year"] for x in a if x["amend_id"].startswith("SRO17_2026")] == ["in_force"]
    # FA 2026 salaried slabs (clause (2)): future for TY2026, in force for TY2027
    for ty, want in ((2026, "future"), (2027, "in_force")):
        a = client.get("/provision/ITO/sch1/pI/divI/cl2", params={"tax_year": ty}).json()["amendments"]
        assert {x["status_for_tax_year"] for x in a if x["amend_id"] == "FA2026/s5/44/a/i"} == {want}
    # on every retrieval hit and every provision with amendments, in-force ones are listed before future ones
    import sqlite3
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    targets = {r[0].split("/ss")[0] for r in conn.execute("SELECT target_prov_id FROM amendment WHERE resolution = 'resolved'")}
    rank = {"in_force": 0, "unknown": 1, "future": 2}
    for ty in (2026, 2027):
        for t in sorted(targets):
            got = [rank[x["status_for_tax_year"]] for x in kb_api.amendments_for(conn, t, ty)]
            assert got == sorted(got), (t, ty)


@needs_db
def test_candidate_pool_holds_only_law_in_force():
    """The pool a reranker may reorder: only in-force provisions. Omitted SROs (163, 332, 545, 546) and Finance Act
    text are never candidates; FA and SRO changes travel attached to their provision instead."""
    import sqlite3
    import lookup as L
    conn = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    status = dict(conn.execute("SELECT prov_id, status FROM provision"))
    for q in ("tax deducted on payment for supplies", "salary tax slabs 2027", "sro 163", "withholding tax on rent",
              "is my bonus taxable", "surcharge for salaried individuals"):
        assert all(status[h.prov_id] == "in_force" for h in L.candidates(conn, q, 30)), q

@needs_db
def test_slab_rows_cite_the_page_that_holds_the_table(client):
    """slab.pdf_page is the page with the table, not the page where the clause starts (fixed 2026-11-28)."""
    want = {(2026, "other"): 491, (2027, "other"): 491, (2026, "salaried"): 493, (2027, "salaried"): 54}
    for (ty, taxpayer), page in want.items():
        rows = client.get("/slabs", params={"tax_year": ty, "taxpayer": taxpayer}).json()["rows"]
        assert {r["pdf_page"] for r in rows} == {page}, (ty, taxpayer)
    r = client.post("/calculate", json={"tax_year": 2027, "taxable_income": 2_000_000, "taxpayer": "other"}).json()
    assert r["sources"]["slab"] == "ITO2001 pdf p.491"

# ------------------------------------------------------------------ glossary terms for Vakil's translation
def test_glossary_endpoint_returns_signed_terms_in_question_order(tmp_path):
    import sqlite3
    from fastapi.testclient import TestClient
    p = tmp_path / "g.db"
    conn = sqlite3.connect(p)
    conn.execute("CREATE TABLE glossary (term TEXT, english TEXT)")
    conn.executemany("INSERT INTO glossary VALUES (?, ?)",
                     [(kb_api.L.normalize("زکوٰۃ"), "zakat"), ("ویلتھ اسٹیٹمنٹ", "wealth statement"), ("tankhwah", "salary")])
    conn.commit()
    conn.close()
    old = kb_api.DB_PATH
    kb_api.DB_PATH = p
    try:
        c = TestClient(kb_api.app)
        r = c.get("/glossary", params={"q": "کیا ویلتھ اسٹیٹمنٹ میں زکوٰۃ لکھنی ہے"}).json()
        assert [t["english"] for t in r["terms"]] == ["wealth statement", "zakat"]
        assert c.get("/glossary", params={"q": "meri tankhwah par tax"}).json()["terms"] == [
            {"term": "tankhwah", "english": "salary"}]
        assert c.get("/glossary", params={"q": "how is salary taxed"}).json()["terms"] == []
    finally:
        kb_api.DB_PATH = old
