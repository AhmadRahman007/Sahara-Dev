"""SQLite storage. Each scraper replaces its own rows when it succeeds; when it fails,
its last good rows stay and are marked stale. Nothing is ever silently invented."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS options (
    id TEXT PRIMARY KEY,          -- source:slug
    source TEXT NOT NULL,         -- cdns, mufap, bank_hbl, ...
    provider TEXT NOT NULL,       -- National Savings, HBL, Al Meezan Investments ...
    name TEXT NOT NULL,
    category TEXT NOT NULL,       -- see CATEGORIES
    shariah INTEGER NOT NULL DEFAULT 0,
    rate REAL,                    -- % per year
    rate_kind TEXT,               -- fixed | expected | trailing_1y | annualised_10y
    tenure_months INTEGER,        -- lock-in / maturity; 0 = instant access
    payout TEXT,                  -- monthly | six-monthly | at maturity | reinvested
    min_amount REAL,
    max_amount REAL,
    eligibility TEXT,             -- e.g. "widows, senior citizens 60+, disabled"
    tax_key TEXT,                 -- key into tax.TAX_RULES
    notes TEXT,
    schedule TEXT,                -- JSON: cumulative % after each year (Defence Savings)
    source_url TEXT,
    as_of TEXT,                   -- date the rate applies from / was published
    scraped_at TEXT,
    stale INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS benchmarks (
    id TEXT PRIMARY KEY,          -- source:key
    key TEXT NOT NULL,            -- policy_rate, kibor_6m, tbill_12m, kse100 ...
    label TEXT,
    value REAL,
    unit TEXT,
    source TEXT,
    source_url TEXT,
    as_of TEXT,
    scraped_at TEXT,
    stale INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS schemes (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,         -- cda | rda | lda | secp
    authority TEXT NOT NULL,
    city TEXT,
    kind TEXT NOT NULL,           -- housing | company
    name TEXT NOT NULL,
    location TEXT,
    status TEXT NOT NULL,         -- illegal | approved | unauthorised_activity
    source_url TEXT,
    scraped_at TEXT,
    stale INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rate_changes (
    n INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,        -- options.id or benchmarks.id
    source TEXT NOT NULL,
    provider TEXT,
    name TEXT,
    old_value REAL,
    new_value REAL,
    unit TEXT,
    as_of TEXT,                   -- the new rate's effective date, if the source gives one
    noticed_at TEXT NOT NULL      -- when Amanat's refresh saw the change
);
CREATE TABLE IF NOT EXISTS source_runs (
    source TEXT,
    ran_at TEXT,
    ok INTEGER,
    rows INTEGER,
    message TEXT
);
"""

CATEGORIES = {
    "nss": "National Savings scheme (government-backed)",
    "nss_islamic": "National Savings Sarwa Islamic scheme (government-backed)",
    "bank_savings": "Bank savings account",
    "bank_term": "Bank term deposit / certificate",
    "mf_money_market": "Money market fund",
    "mf_income": "Income fund",
    "mf_fixed_return": "Fixed-return fund plan",
    "mf_equity": "Equity (stock) fund",
    "mf_balanced": "Balanced / asset-allocation fund",
    "mf_other": "Other mutual fund",
    "vps_debt": "Voluntary Pension Scheme - debt sub-fund",
    "vps_money_market": "Voluntary Pension Scheme - money market sub-fund",
    "vps_equity": "Voluntary Pension Scheme - equity sub-fund",
    "vps_other": "Voluntary Pension Scheme - other",
    "etf": "Exchange-traded fund",
}


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _cols(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def replace_source(con, table: str, source: str, rows: list[dict]) -> int:
    """Swap all rows of one source for fresh ones (one transaction)."""
    cols = _cols(con, table)
    ts = now()
    with con:
        con.execute(f"DELETE FROM {table} WHERE source = ?", (source,))
        for r in rows:
            r = {**r, "source": source, "scraped_at": r.get("scraped_at") or ts, "stale": 0}
            keys = [k for k in r if k in cols]
            con.execute(
                f"INSERT OR REPLACE INTO {table} ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
                [r[k] for k in keys],
            )
    return len(rows)


def merge_source(con, table: str, source: str, rows: list[dict], drop_seed: bool = False,
                 keep_prefixes: tuple[str, ...] = (), untouched_prefixes: tuple[str, ...] = ()) -> tuple[int, int]:
    """Fresh rows replace old ones by id; old rows of this source that the scraper did
    not return this time are kept but marked stale (e.g. one bank PDF failed to parse).
    untouched_prefixes: parts not checked this time (a bank that refuses scripts, or the other banks during
    a one-bank file import) keep their rows exactly as they are. Returns (fresh, kept_stale)."""
    cols = _cols(con, table)
    ts = now()
    new_ids = {r["id"] for r in rows}
    field = {"options": "rate", "benchmarks": "value"}.get(table)
    before = {}
    if field:
        before = {r[0]: (r[1], r[2]) for r in con.execute(
            f"SELECT id, {field}, scraped_at FROM {table} WHERE source = ?", (source,))}
    with con:
        for r in rows:
            # record a change only between two live readings (a snapshot row being replaced is not a change)
            old = before.get(r["id"])
            new_val = r.get(field) if field else None
            if old and old[0] is not None and new_val is not None and len(old[1] or "") > 10 \
                    and abs(old[0] - new_val) >= 0.005:
                con.execute("INSERT INTO rate_changes (item_id, source, provider, name, old_value, new_value, unit, "
                            "as_of, noticed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (r["id"], source, r.get("provider"), r.get("name") or r.get("label"), old[0], new_val,
                             r.get("unit") or "% p.a.", r.get("as_of"), ts))
            r = {**r, "source": source, "scraped_at": ts, "stale": 0}
            keys = [k for k in r if k in cols]
            con.execute(
                f"INSERT OR REPLACE INTO {table} ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
                [r[k] for k in keys],
            )
        # List sources (funds, bank products, schemes) identify rows by name, so a snapshot row that no longer
        # matches is a renamed duplicate: drop snapshot rows (date-only scraped_at) once the list is live.
        # Fixed-id sources (National Savings, SBP) keep them, marked stale, because a missing id there means
        # that item failed to parse this time.
        if drop_seed:
            # list sources: a row the source no longer lists (renamed, withdrawn, or from an older parser) is
            # removed, except rows of a part that failed or refused this time (e.g. HBL), kept as stale below
            gone = [r[0] for r in con.execute(f"SELECT id FROM {table} WHERE source = ?", (source,))
                    if r[0] not in new_ids and not r[0].startswith(tuple(keep_prefixes) + tuple(untouched_prefixes))]
            con.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in gone])
        old = [r[0] for r in con.execute(f"SELECT id FROM {table} WHERE source = ?", (source,))]
        stale_ids = [i for i in old if i not in new_ids and not i.startswith(tuple(untouched_prefixes) or ("\0",))]
        con.executemany(f"UPDATE {table} SET stale = 1 WHERE id = ?", [(i,) for i in stale_ids])
    return len(rows), len(stale_ids)


def mark_stale(con, table: str, source: str) -> int:
    with con:
        cur = con.execute(f"UPDATE {table} SET stale = 1 WHERE source = ?", (source,))
    return cur.rowcount


def log_run(con, source: str, ok: bool, rows: int, message: str = "") -> None:
    with con:
        con.execute(
            "INSERT INTO source_runs (source, ran_at, ok, rows, message) VALUES (?,?,?,?,?)",
            (source, now(), int(ok), rows, message[:500]),
        )


def load_seed(con, seed_path: Path) -> None:
    """Load the hand-checked 6 Dec 2026 snapshot for any source that has no rows yet.
    Seed rows are marked stale=1 until a live scrape replaces them, so the UI always
    shows they are a snapshot."""
    seed = json.loads(Path(seed_path).read_text(encoding="utf-8"))
    for table in ("options", "benchmarks", "schemes"):
        by_source: dict[str, list[dict]] = {}
        for r in seed.get(table, []):
            by_source.setdefault(r["source"], []).append(r)
        for source, rows in by_source.items():
            have = con.execute(f"SELECT COUNT(*) FROM {table} WHERE source = ?", (source,)).fetchone()[0]
            if have:
                continue
            replace_source(con, table, source, rows)
            mark_stale(con, table, source)
            with con:
                con.execute(
                    f"UPDATE {table} SET scraped_at = ? WHERE source = ?",
                    (seed.get("snapshot_taken", "2026-12-06"), source),
                )


def rows(con, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params)]


def recent_changes(con, days: int = 30, source: str | None = None, limit: int = 50) -> list[dict]:
    from datetime import datetime, timedelta, timezone
    since = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    sql = "SELECT * FROM rate_changes WHERE noticed_at >= ?"
    params: list = [since]
    if source:
        sql += " AND source = ?"
        params.append(source)
    sql += " ORDER BY noticed_at DESC, n DESC LIMIT ?"
    params.append(limit)
    return rows(con, sql, params)
