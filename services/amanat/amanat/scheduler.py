"""Daily re-check of every automatic source, run inside the Amanat service.

- On startup: refresh any source whose last successful check is older than its interval.
- Every day at AMANAT_REFRESH_HOUR (default 7, the machine's local time): refresh all daily sources, and the
  weekly ones when they are due.
- A source that failed is retried every RETRY_HOURS until it succeeds.
- MUFAP and SECP refuse scripts, so they are not scheduled. MUFAP is imported weekly from a page the user saves;
  freshness() flags it when that import is more than 7 days old.

Switch off with AMANAT_AUTO_REFRESH=0 (the tests do)."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone

from . import db

# source -> days between checks
SCHEDULE = {"cdns": 1, "sbp": 1, "banks": 1, "psx": 1, "gold": 1, "property": 7}
MANUAL = {"mufap": 7}          # imported by hand; remind after this many days
NOT_AVAILABLE = ("secp",)      # refuses scripts; run by hand only

RETRY_HOURS = 3               # a source that failed is tried again after this long (not only next morning)

_lock = threading.Lock()
state: dict = {"running": False, "last_report": None, "last_run_at": None, "next_run_at": None, "trigger": None}


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def last_success(con, source: str) -> datetime | None:
    r = con.execute("SELECT MAX(ran_at) FROM source_runs WHERE source = ? AND ok = 1", (source,)).fetchone()
    return _parse(r[0]) if r else None


def due(con, now: datetime | None = None, daily_run: bool = False) -> list[str]:
    """Sources to refresh now. At the daily run every daily source is refreshed; otherwise only those whose
    last success is older than their interval (with an hour of slack)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for source, days in SCHEDULE.items():
        last = last_success(con, source)
        if daily_run and days == 1:
            out.append(source)
        elif last is None or now - last >= timedelta(days=days) - timedelta(hours=1):
            out.append(source)
    return out


def next_run(now_local: datetime, hour: int) -> datetime:
    target = now_local.replace(hour=hour, minute=0, second=0, microsecond=0)
    return target if now_local < target else target + timedelta(days=1)


def run(names: list[str] | None, trigger: str, mufap_file: str | None = None,
        bank_file: tuple[str, str] | None = None) -> list[dict] | None:
    """Run a refresh unless one is already running. Returns the report, or None if busy."""
    if not _lock.acquire(blocking=False):
        return None
    state.update(running=True, trigger=trigger)
    try:
        import refresh  # the command-line runner in the service folder
        report = refresh.run(names, quiet=True, mufap_file=mufap_file, bank_file=bank_file)
        state.update(last_report=report, last_run_at=db.now())
        return report
    finally:
        state["running"] = False
        _lock.release()


def freshness(con) -> list[dict]:
    """Per source: last successful check, age, whether it is overdue, and its latest rate change."""
    now = datetime.now(timezone.utc)
    out = []
    for source in list(SCHEDULE) + list(MANUAL) + list(NOT_AVAILABLE):
        last = last_success(con, source)
        age_h = round((now - last).total_seconds() / 3600, 1) if last else None
        limit_days = SCHEDULE.get(source) or MANUAL.get(source)
        overdue = limit_days is not None and (age_h is None or age_h > (2 * 24 * limit_days if source in SCHEDULE
                                                                        else 24 * limit_days))
        ch = db.rows(con, "SELECT name, old_value, new_value, unit, as_of, noticed_at FROM rate_changes WHERE source = ? "
                          "ORDER BY noticed_at DESC, n DESC LIMIT 1", (source,))
        out.append(dict(source=source,
                        mode="daily" if SCHEDULE.get(source) == 1 else ("weekly" if source in SCHEDULE else
                                                                         ("weekly import by hand" if source in MANUAL
                                                                          else "not available (refuses scripts)")),
                        last_success=last.isoformat() if last else None, age_hours=age_h, overdue=overdue,
                        last_change=ch[0] if ch else None))
    return out


class Scheduler(threading.Thread):
    def __init__(self, hour: int | None = None, startup_delay: float = 5.0):
        super().__init__(daemon=True, name="amanat-scheduler")
        self.hour = int(os.environ.get("AMANAT_REFRESH_HOUR", 7)) if hour is None else hour
        self.startup_delay = startup_delay
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        if self._stop.wait(self.startup_delay):
            return
        con = db.connect()
        names = due(con)
        con.close()
        if names:
            run(names, "startup")
        while not self._stop.is_set():
            nxt = next_run(datetime.now(), self.hour)
            state["next_run_at"] = nxt.isoformat(timespec="minutes")
            last_try = time.time()
            while not self._stop.is_set() and datetime.now() < nxt:
                self._stop.wait(min(300.0, max(1.0, (nxt - datetime.now()).total_seconds())))
                if time.time() - last_try >= RETRY_HOURS * 3600:
                    last_try = time.time()
                    con = db.connect()
                    names = due(con)
                    con.close()
                    if names:
                        run(names, "retry")
            if self._stop.is_set():
                return
            con = db.connect()
            names = due(con, daily_run=True)
            con.close()
            run(names, f"daily {self.hour:02d}:00")
            time.sleep(1)


def enabled() -> bool:
    return os.environ.get("AMANAT_AUTO_REFRESH", "1") not in ("0", "false", "no")
