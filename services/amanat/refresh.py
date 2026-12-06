"""Bring in fresh data from every source.

    python refresh.py                 # all sources
    python refresh.py cdns mufap      # only some
    python refresh.py --save-raw      # also keep raw copies in data/raw/ (for fixing parsers)
    python refresh.py mufap --mufap-file page.html   # MUFAP blocks scripts: import the page saved in your browser
    python refresh.py banks --bank-file hbl=sheet.pdf # same for a bank that blocks scripts (HBL): its saved rate sheet

A source that fails keeps its last good rows, marked stale. The report at the end says
what happened to each source."""
from __future__ import annotations

import argparse
import sys
import traceback

from amanat import DATA, db
from amanat.scrapers import ALL
from amanat.scrapers.base import Fetcher, Refused, ScrapeError


def run(names: list[str] | None = None, save_raw: bool = False, offline_dir=None, con=None, quiet=False,
        mufap_file: str | None = None, bank_file: tuple[str, str] | None = None) -> list[dict]:
    con = con or db.connect()
    db.load_seed(con, DATA / "seed.json")
    fetcher = Fetcher(save_raw=save_raw, offline_dir=offline_dir, delay=0 if offline_dir else 1.0)
    report = []
    for mod in ALL:
        if names and mod.NAME not in names:
            continue
        entry = {"source": mod.NAME, "ok": False, "fresh": 0, "kept_stale": 0, "notes": []}
        try:
            if mod.NAME == "mufap" and mufap_file:
                result = mod.from_file(mufap_file)
            elif mod.NAME == "banks" and bank_file:
                result = mod.from_file(*bank_file)
            else:
                result = mod.scrape(fetcher)
            for table in ("options", "benchmarks", "schemes"):
                if table in result:
                    fresh, kept = db.merge_source(con, table, mod.NAME, result[table],
                                                  drop_seed=mod.NAME in ("mufap", "banks", "property", "secp"),
                                                  keep_prefixes=tuple(result.get("keep_prefixes", ())),
                                                  untouched_prefixes=tuple(result.get("untouched_prefixes", ())))
                    entry["fresh"] += fresh
                    entry["kept_stale"] += kept
            entry["ok"] = True
            entry["notes"] = result.get("errors", [])
            db.log_run(con, mod.NAME, True, entry["fresh"], "; ".join(entry["notes"]))
        except Refused as e:
            # the site refuses scripts: leave what we have (e.g. an import from a saved page) untouched
            last = con.execute("SELECT MAX(scraped_at) FROM options WHERE source = ?", (mod.NAME,)).fetchone()[0]
            entry["skipped"] = True
            entry["notes"] = [f"site refuses automated access; kept existing data (from {str(last)[:16] or 'snapshot'})"
                              + ("; import a saved page with --mufap-file" if mod.NAME == "mufap" else ""), str(e)[:200]]
            db.log_run(con, mod.NAME, False, 0, entry["notes"][0])
        except ScrapeError as e:
            for table in ("options", "benchmarks", "schemes"):
                entry["kept_stale"] += db.mark_stale(con, table, mod.NAME)
            entry["notes"] = [str(e)]
            db.log_run(con, mod.NAME, False, 0, str(e))
        except Exception as e:  # a parser bug must not stop the other sources
            for table in ("options", "benchmarks", "schemes"):
                entry["kept_stale"] += db.mark_stale(con, table, mod.NAME)
            entry["notes"] = [f"parser error: {e.__class__.__name__}: {e}"]
            if not quiet:
                traceback.print_exc()
            db.log_run(con, mod.NAME, False, 0, entry["notes"][0])
        report.append(entry)
        if not quiet:
            mark = "OK  " if entry["ok"] else ("SKIP" if entry.get("skipped") else "FAIL")
            print(f"[{mark}] {mod.NAME:9s} fresh={entry['fresh']:4d}  kept as stale={entry['kept_stale']:4d}")
            for n in entry["notes"]:
                print(f"         - {n}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sources", nargs="*")
    ap.add_argument("--save-raw", action="store_true")
    ap.add_argument("--mufap-file", help="MUFAP performance page saved from your browser (.html) or its .xlsx/.csv")
    ap.add_argument("--bank-file", metavar="BANK=FILE",
                    help="one bank's rate sheet saved from your browser, e.g. hbl=Rate_Sheet.pdf (only that bank changes)")
    args = ap.parse_args()
    bank_file = tuple(args.bank_file.split("=", 1)) if args.bank_file else None
    if args.bank_file and len(bank_file) != 2:
        ap.error("--bank-file needs BANK=FILE, e.g. hbl=Rate_Sheet.pdf")
    rep = run(args.sources or (["banks"] if bank_file else None), save_raw=args.save_raw, mufap_file=args.mufap_file,
              bank_file=bank_file)
    sys.exit(0 if any(r["ok"] for r in rep) else 1)
