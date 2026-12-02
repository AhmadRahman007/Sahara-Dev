"""Shared helpers for every build stage: open the database, record runs and issues, apply waivers."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "schema.sql"
WAIVERS = HERE / "waivers.csv"
DEFAULT_DB = HERE / "sahara.db"


def utf8_console() -> None:
    """Windows consoles default to a legacy code page; law text has “ ” — ’ and would crash print()."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def scope_ids(checks_dir: Path | str, prefix: str | None = None) -> list[str]:
    """Every prov_id of every scope file (checks/scope_salaried.csv, checks/scope_business.csv, ...), in file order,
    without repeats; only those starting with prefix + '/' when a prefix is given. The zero-errors bar applies to all."""
    out: dict[str, None] = {}
    for f in sorted(Path(checks_dir).glob("scope_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            pid = (r.get("prov_id") or "").strip()
            if pid and (prefix is None or pid.startswith(prefix + "/")):
                out[pid] = None
    return list(out)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    """Open the database, create any missing tables and stop at once if SQLite has no FTS5."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp._fts5_check USING fts5(x)")
        conn.execute("DROP TABLE temp._fts5_check")
    except sqlite3.OperationalError as exc:
        sys.exit(f"This Python's SQLite ({sqlite3.sqlite_version}) has no FTS5: {exc}")
    migrate(conn)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    load_waivers(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    """Stage 1 created the stage 2 tables with an older layout (never filled). Drop them so the current
    schema can create them again. Refuses if they hold data, so nothing is ever lost silently."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(provision)")}
    if cols and "start_line" not in cols:
        for table in ("provision", "footnote"):
            n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if n:
                sys.exit(f"Old-layout table {table} has {n} rows; delete sahara.db and rebuild from stage 1.")
        conn.executescript("DROP TABLE IF EXISTS provision_fts; DROP TABLE IF EXISTS footnote; DROP TABLE IF EXISTS provision;")
        conn.commit()
        return
    # needs_verification (added after run 12): add the columns in place, keeping every row
    for table in ("provision", "footnote"):
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if cols and "needs_verification" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN needs_verification INTEGER NOT NULL DEFAULT 0")
            conn.execute(f"ALTER TABLE {table} ADD COLUMN verification_note TEXT")
    # amendment.needs_verification (stage 3b)
    acols = {r[1] for r in conn.execute("PRAGMA table_info(amendment)")}
    if acols and "needs_verification" not in acols:
        conn.execute("ALTER TABLE amendment ADD COLUMN needs_verification INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE amendment ADD COLUMN verification_note TEXT")
    # wht_rate.amend_id (stage 4e, after run 82)
    wcols = {r[1] for r in conn.execute("PRAGMA table_info(wht_rate)")}
    if wcols and "amend_id" not in wcols:
        conn.execute("ALTER TABLE wht_rate ADD COLUMN amend_id TEXT REFERENCES amendment(amend_id)")
    # zone 'front' (cover and table of contents, added for the Rules): rebuild the line table with the new
    # CHECK, copying every row (SQLite cannot change a CHECK constraint in place)
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'line'").fetchone()
    if sql and "'front'" not in sql[0]:
        conn.execute("ALTER TABLE line RENAME TO line_old")
        create = re.search(r"CREATE TABLE IF NOT EXISTS line \(.*?\n\);", SCHEMA.read_text(encoding="utf-8"), re.S).group(0)
        conn.execute(create)
        conn.execute("INSERT INTO line SELECT * FROM line_old")
        conn.execute("DROP TABLE line_old")
    conn.commit()


def load_waivers(conn: sqlite3.Connection) -> int:
    """Replace the waiver table with waivers.csv (columns: code,doc_id,object_id,reason,approved_by)."""
    conn.execute("DELETE FROM waiver")
    if not WAIVERS.exists():
        conn.commit()
        return 0
    with WAIVERS.open(encoding="utf-8-sig", newline="") as fh:
        rows = [
            (r["code"].strip(), r["doc_id"].strip(), r["object_id"].strip(), r["reason"].strip(), r["approved_by"].strip())
            for r in csv.DictReader(fh)
            if r.get("code", "").strip()
        ]
    conn.executemany("INSERT INTO waiver VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)


def git_sha() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def start_run(conn: sqlite3.Connection, stage: str, args: dict) -> int:
    cur = conn.execute(
        "INSERT INTO build_run (stage, started_at, git_sha, python_version, args_json, status) VALUES (?, ?, ?, ?, ?, 'running')",
        (stage, utc_now(), git_sha(), sys.version.split()[0], json.dumps(args, sort_keys=True, default=str)),
    )
    conn.commit()
    return cur.lastrowid


def add_issue(conn, run_id, stage, severity, code, message, doc_id=None, pdf_page=None, object_id=None) -> None:
    conn.execute(
        "INSERT INTO build_issue (run_id, stage, severity, code, doc_id, pdf_page, object_id, message) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, stage, severity, code, doc_id, pdf_page, object_id, message),
    )


def unwaived_errors(conn: sqlite3.Connection, run_id: int) -> list[tuple]:
    """ERROR issues of this run with no waiver. A waiver matches on code, doc_id and object_id, or on code,
    doc_id and pdf_page for an issue that has no object_id."""
    return conn.execute(
        """
        SELECT i.code, i.doc_id, i.pdf_page, i.object_id, i.message
        FROM build_issue i
        WHERE i.run_id = ? AND i.severity = 'ERROR'
          AND NOT EXISTS (
              SELECT 1 FROM waiver w
              WHERE w.code = i.code AND w.doc_id = COALESCE(i.doc_id, '')
                AND w.object_id = COALESCE(i.object_id, CAST(i.pdf_page AS TEXT), '')
          )
        ORDER BY i.issue_id
        """,
        (run_id,),
    ).fetchall()


def finish_run(conn: sqlite3.Connection, run_id: int, status: str, summary: dict) -> None:
    conn.execute(
        "UPDATE build_run SET finished_at = ?, status = ?, summary_json = ? WHERE run_id = ?",
        (utc_now(), status, json.dumps(summary, sort_keys=True), run_id),
    )
    conn.commit()
