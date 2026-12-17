"""Read-only HTTP API over sahara.db for the chatbot backend. Deterministic; no LLM; never writes to the database.

  GET  /version                      which build is serving (last build_run, git sha, db sha256, tax years)
  GET  /retrieve?q=...&k=5&tax_year=  lookup.retrieve_law_sections (exact -> concept -> BM25), plus each hit's FA amendments,
                                     each marked in_force or future for the tax year asked
  GET  /glossary?q=...               the signed glossary terms in a question, with their English (for translation)
  GET  /provision/{prov_id}          full text, status, pages, footnotes and amendments of one provision
  GET  /slabs?tax_year=&taxpayer=    the signed slab rows (salaried = clause (2), other = clause (1))
  POST /calculate                    tax on taxable income from the slab rows, plus the clause (1) proviso and
                                     the s.4AB surcharge as the law in sahara.db states them

Run (from DRAG/sqlite_build/):
  pip install -r requirements.txt
  python kb_api.py                   # http://127.0.0.1:8000/docs
  python kb_api.py --db D:/path/sahara.db --port 8000
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

import db
import lookup as L

DB_PATH = Path(os.environ.get("SAHARA_DB", db.DEFAULT_DB))

SLAB_TABLE = {"salaried": "ITO/sch1/pI/divI/cl2", "other": "ITO/sch1/pI/divI/cl1"}

# s.4AB surcharge, as the law in sahara.db states it. Each rule names its source so the answer can cite it.
# tests/test_kb_api.py checks these sources are still in the database, so a rebuild cannot silently change them.
SURCHARGE_THRESHOLD = 10_000_000           # "where the taxable income exceeds rupees ten million"
SURCHARGE = {
    # (tax_year, taxpayer): (rate_percent, source)
    (2026, "salaried"): (9.0, "ITO/s4AB proviso (salary: nine percent)"),
    (2026, "other"): (10.0, "ITO/s4AB (individual and AOP: ten percent)"),
    (2027, "salaried"): (0.0, "ITO/s4AB proviso as substituted by FA2026/s5/2/b (salary: no surcharge)"),
    (2027, "other"): (10.0, "ITO/s4AB (individual and AOP: ten percent; not changed by FA 2026)"),
}
PROFESSIONAL_FIRM_ROW, PROFESSIONAL_FIRM_RATE = 6, 40.0   # clause (1) proviso: 45% in row 6 becomes 40%

app = FastAPI(title="SAHARA KB API", version="1",
              description="Read-only access to the deterministic SAHARA knowledge base (sahara.db).")


@contextmanager
def ro_conn():
    """A fresh read-only connection per request: safe across threads, and no request can modify the database."""
    if not DB_PATH.exists():
        raise HTTPException(503, f"database not found: {DB_PATH}")
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()


_sha_cache: dict[tuple, str] = {}


def db_sha256() -> str:
    st = DB_PATH.stat()
    key = (str(DB_PATH), st.st_size, st.st_mtime)
    if key not in _sha_cache:
        h = hashlib.sha256()
        with DB_PATH.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _sha_cache.clear()
        _sha_cache[key] = h.hexdigest()
    return _sha_cache[key]


def tax_years(conn) -> list[int]:
    return [r[0] for r in conn.execute("SELECT DISTINCT tax_year FROM slab ORDER BY tax_year")]


def latest_tax_year(conn) -> int:
    years = tax_years(conn)
    if not years:
        raise HTTPException(503, "no slab rows in the database")
    return years[-1]


def amendment_status(effective_tax_year: int | None, effective_from: str | None, tax_year: int) -> str:
    """in_force or future for the tax year asked (tax year N runs 1 July N-1 to 30 June N).
    Finance Act items carry an effective tax year. SRO amendments carry only a date: they are in force for every
    tax year that has not ended before that date (an SRO of 8 Jan 2026 applies in TY2026, from that date, and after).
    With neither, the status is unknown: never silently 'future', which would push an in-force change down."""
    if effective_tax_year is not None:
        return "in_force" if effective_tax_year <= tax_year else "future"
    if effective_from:
        return "in_force" if effective_from[:10] <= f"{tax_year}-06-30" else "future"
    return "unknown"


def amendments_for(conn, prov_id: str, tax_year: int) -> list[dict]:
    """FA and SRO amendments attached to this provision or its sub-provisions. They are attached, not merged:
    in_force means the amendment applies in the tax year asked, future means it applies later. Order: in force first
    (it changes the text the reader is about to see), then unknown, then future."""
    rows = conn.execute(
        "SELECT amend_id, target_prov_id, action, old_words, new_text, effective_tax_year, effective_from, "
        "needs_verification FROM amendment WHERE resolution = 'resolved' AND (target_prov_id = ? OR target_prov_id LIKE ?) "
        "ORDER BY COALESCE(effective_tax_year, 0), effective_from, amend_id", (prov_id, prov_id + "/%")).fetchall()
    out = []
    for a in rows:
        out.append({"amend_id": a[0], "target": a[1], "action": a[2], "old_words": a[3], "new_text": a[4],
                    "effective_tax_year": a[5], "effective_from": a[6],
                    "status_for_tax_year": amendment_status(a[5], a[6], tax_year), "needs_verification": bool(a[7])})
    order = {"in_force": 0, "unknown": 1, "future": 2}
    return sorted(out, key=lambda x: order[x["status_for_tax_year"]])


# ------------------------------------------------------------------ endpoints
@app.get("/version")
def version():
    with ro_conn() as conn:
        last = conn.execute("SELECT run_id, stage, finished_at, git_sha, status FROM build_run "
                            "ORDER BY run_id DESC LIMIT 1").fetchone()
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("provision", "amendment", "slab", "concept", "sro", "wht_rate")}
        return {
            "db_path": str(DB_PATH), "db_sha256": db_sha256(),
            "last_build_run": dict(zip(("run_id", "stage", "finished_at", "git_sha", "status"), last)) if last else None,
            "tax_years": tax_years(conn), "counts": counts,
            "dense": dense_info(conn),
            "glossary": glossary_info(conn),
        }


def glossary_info(conn) -> dict:
    """The Urdu glossary in use (05_load_glossary.py): rows, whether any are unchecked, and the CSV's hash."""
    try:
        meta = dict(conn.execute("SELECT key, value FROM glossary_meta").fetchall())
    except sqlite3.OperationalError:
        meta = {}
    return {"rows": int(meta["rows"]) if meta else 0, "provisional": meta.get("provisional") == "1",
            "csv_sha256": meta.get("csv_sha256")}


def dense_info(conn) -> dict:
    """Meaning-based search: on (default; SAHARA_DENSE=0 switches it off) and usable, and which vectors are in use.
    fresh is False when the vectors were built from older text (they are then ignored: rerun 05_build_dense.py)."""
    try:
        import dense as D
        st = D.status(conn)
    except ImportError:
        return {"enabled": False, "present": None, "fresh": None, "model": None, "pieces": None,
                "passages_sha256": None}
    return {"enabled": D.enabled_by_default() and st["fresh"], **st}


@app.get("/retrieve")
def search_tax_law(q: str = Query(..., min_length=2), k: int = Query(5, ge=1, le=20), tax_year: int | None = None):
    with ro_conn() as conn:
        ty = tax_year or latest_tax_year(conn)
        hits = L.retrieve_law_sections(conn, q, k)
        return {
            "query": q, "tax_year": ty,
            # False: no exact reference and no specific signed concept matched (weak terms do not count); the
            # question may be outside what Sahara covers, so the answer step should hedge instead of citing these
            "grounded": L.grounded(hits, conn, q),
            "hits": [{
                "prov_id": h.prov_id, "heading": h.heading, "kind": h.kind,
                "pages": [h.start_page, h.end_page], "needs_verification": bool(h.needs_verification),
                "via": h.via, "score": h.score, "snippet": h.snippet,
                "amendments": amendments_for(conn, h.prov_id, ty),
            } for h in hits],
        }


@app.get("/glossary")
def glossary(q: str = Query(..., min_length=1, max_length=800)):
    """The signed Urdu / Roman Urdu glossary terms in a question, with their English (lookup.render_english). Vakil
    gives these to the model that translates an Urdu question into English, so the tax terms the search relies on
    (zakat, wealth statement, ATL ...) are translated the way Laiba signed them, not paraphrased."""
    with ro_conn() as conn:
        rendering, found = L.render_english(conn, q)
        return {"query": q, "english": rendering, "terms": [{"term": t, "english": e} for t, e in found]}


@app.get("/provision/{prov_id:path}")
def provision(prov_id: str, tax_year: int | None = None):
    with ro_conn() as conn:
        r = conn.execute("SELECT prov_id, doc_id, parent_id, kind, number, heading, text, status, start_page, "
                         "end_page, needs_verification, verification_note FROM provision WHERE prov_id = ?",
                         (prov_id,)).fetchone()
        if not r:
            raise HTTPException(404, f"no provision {prov_id}")
        ty = tax_year or latest_tax_year(conn)
        footnotes = conn.execute("SELECT marker, action, by_instrument, text FROM footnote WHERE prov_id = ? "
                                 "ORDER BY pdf_page, CAST(marker AS INTEGER)", (prov_id,)).fetchall()
        children = [c[0] for c in conn.execute("SELECT prov_id FROM provision WHERE parent_id = ? ORDER BY sort_key",
                                               (prov_id,))]
        keys = ("prov_id", "doc_id", "parent_id", "kind", "number", "heading", "text", "status", "start_page",
                "end_page", "needs_verification", "verification_note")
        out = dict(zip(keys, r))
        out["needs_verification"] = bool(out["needs_verification"])
        out["tax_year"] = ty
        out["children"] = children
        out["footnotes"] = [dict(zip(("marker", "action", "by_instrument", "text"), f)) for f in footnotes]
        out["amendments"] = amendments_for(conn, prov_id, ty)
        return out


def slab_rows(conn, tax_year: int, taxpayer: str) -> list[dict]:
    rows = conn.execute(
        "SELECT row_no, lower_excl, upper_incl, fixed_amount, rate_percent, amend_id, doc_id, pdf_page, "
        "entered_by, verified_by FROM slab WHERE tax_year = ? AND schedule_path = ? ORDER BY row_no",
        (tax_year, SLAB_TABLE[taxpayer])).fetchall()
    keys = ("row_no", "lower_excl", "upper_incl", "fixed_amount", "rate_percent", "amend_id", "doc_id",
            "pdf_page", "entered_by", "verified_by")
    return [dict(zip(keys, r)) for r in rows]


@app.get("/slabs")
def slabs(tax_year: int, taxpayer: Literal["salaried", "other"]):
    with ro_conn() as conn:
        rows = slab_rows(conn, tax_year, taxpayer)
        if not rows:
            raise HTTPException(404, f"no slab rows for tax year {tax_year} ({taxpayer}); "
                                     f"available: {tax_years(conn)}")
        return {"tax_year": tax_year, "taxpayer": taxpayer, "schedule_path": SLAB_TABLE[taxpayer], "rows": rows}


class CalcIn(BaseModel):
    tax_year: int
    taxable_income: float = Field(..., ge=0)
    taxpayer: Literal["salaried", "other"] = Field(
        ..., description="salaried = a salaried individual taxed under clause (2); other = individuals and AOPs "
                         "under clause (1). Deciding who counts as salaried is the caller's job.")
    professional_firm_aop: bool = Field(
        False, description="AOP that is a professional firm barred from incorporating (clause (1) proviso)")


def compute(rows: list[dict], income: float, tax_year: int, taxpayer: str, professional_firm_aop: bool) -> dict:
    """Pure arithmetic, no database: kept separate so it is easy to test and to explain."""
    if professional_firm_aop and taxpayer != "other":
        raise ValueError("the professional-firm proviso applies to clause (1) only (taxpayer='other')")
    # the bracket is the last row whose lower limit the income exceeds; income of 0 falls in row 1
    row = rows[0]
    for r in rows:
        if income > r["lower_excl"]:
            row = r
    rate, rules = row["rate_percent"], []
    if professional_firm_aop and row["row_no"] == PROFESSIONAL_FIRM_ROW:
        rate = PROFESSIONAL_FIRM_RATE
        rules.append("clause (1) proviso: professional-firm AOP pays 40% instead of 45% in row 6")
    tax = row["fixed_amount"] + (income - row["lower_excl"]) * rate / 100
    s_rate, s_source = SURCHARGE.get((tax_year, taxpayer), (None, None))
    if s_rate is None:
        raise ValueError(f"surcharge rule not entered for tax year {tax_year}")
    surcharge = tax * s_rate / 100 if income > SURCHARGE_THRESHOLD else 0.0
    if income > SURCHARGE_THRESHOLD:
        rules.append(f"s.4AB surcharge {s_rate:g}% of income tax: {s_source}")
    return {
        "tax_year": tax_year, "taxpayer": taxpayer, "taxable_income": income,
        "slab_row": row["row_no"], "rate_percent": rate, "fixed_amount": row["fixed_amount"],
        "lower_excl": row["lower_excl"], "income_tax": round(tax, 2),
        "surcharge_rate_percent": s_rate if income > SURCHARGE_THRESHOLD else 0.0,
        "surcharge": round(surcharge, 2), "total": round(tax + surcharge, 2), "rules_applied": rules,
        "sources": {"slab": f"{row.get('doc_id')} pdf p.{row.get('pdf_page')}"
                            + (f", {row['amend_id']}" if row.get("amend_id") else ""),
                    "verified_by": row.get("verified_by")},
    }


@app.post("/calculate")
def calculate(body: CalcIn):
    with ro_conn() as conn:
        rows = slab_rows(conn, body.tax_year, body.taxpayer)
    if not rows:
        raise HTTPException(404, f"no slab rows for tax year {body.tax_year} ({body.taxpayer})")
    try:
        return compute(rows, body.taxable_income, body.tax_year, body.taxpayer, body.professional_firm_aop)
    except ValueError as e:
        raise HTTPException(422, str(e))


def main() -> None:
    global DB_PATH
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    DB_PATH = Path(a.db)
    warm_up()
    import uvicorn
    uvicorn.run(app, host=a.host, port=a.port)


def warm_up() -> None:
    """Load the meaning-based search model before serving, so the first question is not slow (loading torch and
    the model, or downloading it the first time, takes longer than the app waits). Failures are left to the
    first real question, which reports them as before."""
    if not DB_PATH.exists():
        return
    import time
    t0 = time.time()
    print("kb_api: loading the search model...", flush=True)
    try:
        with ro_conn() as conn:
            L.retrieve_law_sections(conn, "salary tax", 3)
        print(f"kb_api: ready ({time.time() - t0:.0f}s)", flush=True)
    except Exception as e:  # noqa: BLE001 (start anyway; /retrieve shows the real error)
        print(f"kb_api: warm-up failed ({type(e).__name__}: {e}); starting anyway", flush=True)


if __name__ == "__main__":
    main()