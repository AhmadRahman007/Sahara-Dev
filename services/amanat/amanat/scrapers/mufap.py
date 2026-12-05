"""MUFAP (Mutual Funds Association of Pakistan): daily fund performance summary.

Reads every open-end fund and VPS sub-fund with its category and trailing returns.
The table is read with pandas.read_html and columns are found by header words, so
re-ordered or renamed columns still work. Category comes from a Category column, or
from the category heading rows MUFAP puts between groups."""
from __future__ import annotations

import io
import math
import re

import pandas as pd

from .base import Fetcher, ScrapeError, parse_date, slug

URLS = [
    "https://www.mufap.com.pk/Industry/IndustryStatDaily?tab=1",
    "https://www.mufap.com.pk/nav_returns_performance.php?tab=01",
    "https://old.mufap.com.pk/nav_returns_performance.php?tab=01",
]
NAME = "mufap"


def map_category(cat: str) -> tuple[str, int, str]:
    """MUFAP category text -> (our category, shariah flag, tax key)."""
    c = cat.lower()
    shariah = int("shariah" in c or "islamic" in c)
    if "pension" in c or "vps" in c or "vpf" in c:
        if "money market" in c:
            return "vps_money_market", shariah, "vps"
        if "debt" in c:
            return "vps_debt", shariah, "vps"
        if "equity" in c:
            return "vps_equity", shariah, "vps"
        return "vps_other", shariah, "vps"
    if "exchange traded" in c or re.search(r"\betf\b", c):
        return "etf", shariah, "mf_equity"
    if "money market" in c:
        return "mf_money_market", shariah, "mf_debt"
    if "fixed rate" in c or "fixed return" in c:
        return "mf_fixed_return", shariah, "mf_debt"
    if "income" in c or "debt" in c or "sovereign" in c:
        return "mf_income", shariah, "mf_debt"
    if "equity" in c or "index" in c or "stock" in c:
        return "mf_equity", shariah, "mf_equity"
    if "balanced" in c or "asset allocation" in c:
        return "mf_balanced", shariah, "mf_mixed"
    return "mf_other", shariah, "mf_mixed"


def _num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return None if (isinstance(x, float) and math.isnan(x)) else float(x)
    s = str(x).strip().replace(",", "")
    if s in ("", "-", "N/A", "n/a", "nan"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()%").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _find(cols, *words, exclude=()):
    for i, c in enumerate(cols):
        if all(w in c for w in words) and not any(e in c for e in exclude):
            return i
    return None


def parse_html(html: str, url: str) -> list[dict]:
    try:
        tables = pd.read_html(io.StringIO(html))
    except ValueError as e:
        raise ScrapeError(f"{url}: no tables") from e
    out: list[dict] = []
    for t in tables:
        if isinstance(t.columns, pd.MultiIndex):
            t.columns = [" ".join(str(p) for p in col if "Unnamed" not in str(p)) for col in t.columns]
        cols = [re.sub(r"\s+", " ", str(c)).strip().lower() for c in t.columns]
        i_name = _find(cols, "fund", exclude=("category", "amc", "type"))
        i_365 = _find(cols, "365")
        if i_name is None or i_365 is None:
            continue
        i_cat = _find(cols, "category") or _find(cols, "sector")
        i_amc = _find(cols, "amc")
        i_date = _find(cols, "validity") or _find(cols, "date", exclude=("inception",))
        i_ytd = _find(cols, "ytd")
        i_30 = _find(cols, "30")
        i_nav = _find(cols, "nav")
        current_cat = None
        for row in t.itertuples(index=False):
            cells = list(row)
            name = str(cells[i_name]).strip()
            others = [c for j, c in enumerate(cells) if j != i_name and str(c).strip() not in ("", "nan")]
            # heading row: one text cell spanning the row (pandas repeats it), no numbers
            if name and name != "nan" and all(_num(c) is None for c in cells) and (
                    not others or all(str(c).strip() == name for c in others)):
                current_cat = name
                continue
            if not name or name == "nan" or name.lower().startswith("fund name"):
                continue
            cat = str(cells[i_cat]).strip() if i_cat is not None else current_cat
            if not cat or cat == "nan":
                continue
            r365 = _num(cells[i_365])
            if r365 is None or not (-90 <= r365 <= 300):
                continue
            category, shariah, tax_key = map_category(cat)
            ytd = _num(cells[i_ytd]) if i_ytd is not None else None
            r30 = _num(cells[i_30]) if i_30 is not None else None
            as_of = parse_date(str(cells[i_date])) if i_date is not None else None
            notes = ", ".join(x for x in [
                f"MUFAP category: {cat}",
                f"YTD {ytd:g}%" if ytd is not None else "",
                f"last 30 days {r30:g}%" if r30 is not None else "",
                f"NAV {_num(cells[i_nav]):g}" if i_nav is not None and _num(cells[i_nav]) is not None else "",
            ] if x)
            amc = str(cells[i_amc]).strip() if i_amc is not None else ""
            out.append(dict(
                id=f"mufap:{slug(name)}", provider=amc if amc and amc != "nan" else "Asset management company",
                name=name, category=category, shariah=shariah, rate=round(r365, 2),
                rate_kind="trailing_1y", tenure_months=0 if not category.startswith("vps") else None,
                payout="reinvested / on redemption", tax_key=tax_key, notes=notes,
                source_url=url, as_of=as_of))
    # same fund can appear twice (two tabs); keep first
    seen, uniq = set(), []
    for r in out:
        if r["id"] not in seen:
            seen.add(r["id"])
            uniq.append(r)
    return uniq


def medians(rows: list[dict], url: str) -> list[dict]:
    """Category medians, so the planner compares like with like instead of quoting
    the single best fund."""
    import statistics
    groups: dict[str, list[float]] = {}
    for r in rows:
        groups.setdefault(r["category"], []).append(r["rate"])
    as_of = max((r["as_of"] for r in rows if r.get("as_of")), default=None)
    out = []
    for cat, vals in groups.items():
        if len(vals) < 3:
            continue
        out.append(dict(id=f"mufap:median_{cat}", key=f"median_{cat}",
                        label=f"Median 1-year return, {cat.replace('_', ' ')} ({len(vals)} funds)",
                        value=round(statistics.median(vals), 2), unit="%", source_url=url, as_of=as_of))
    return out


def scrape(fetcher: Fetcher) -> dict:
    errors = []
    for url in URLS:
        try:
            f = fetcher.get(url)
            rows = parse_html(f.html or f.text, url)
            if len(rows) < 30:
                raise ScrapeError(f"{url}: only {len(rows)} funds parsed")
            if not any(r["category"] == "mf_money_market" for r in rows):
                raise ScrapeError(f"{url}: no money market funds found")
            return {"options": rows, "benchmarks": medians(rows, url), "errors": errors}
        except ScrapeError as e:
            errors.append(str(e))
    raise ScrapeError("; ".join(errors))


def from_file(path: str) -> dict:
    """MUFAP refuses automated requests, so its table can be imported from a file you saved in your own browser:
    open https://www.mufap.com.pk/Industry/IndustryStatDaily?tab=1, then Ctrl+S ("Webpage, HTML only"), or use an
    Excel/CSV export if the page offers one. Then: python refresh.py --mufap-file <that file>"""
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        raise ScrapeError(f"{path}: file not found")
    suffix = p.suffix.lower()
    if suffix in (".html", ".htm", ".mhtml"):
        html = p.read_text(encoding="utf-8", errors="replace")
    elif suffix in (".xlsx", ".xls"):
        html = "".join(df.to_html(index=False) for df in pd.read_excel(p, sheet_name=None).values())
    elif suffix == ".csv":
        html = pd.read_csv(p).to_html(index=False)
    else:
        raise ScrapeError(f"{path}: use a saved .html page or an .xlsx/.csv export")
    rows = parse_html(html, URLS[0])
    if len(rows) < 30:
        raise ScrapeError(f"{path}: only {len(rows)} funds found; save the performance summary page (tab=1)")
    for r in rows:
        r["notes"] = (r.get("notes") or "") + f"; imported from a saved copy ({p.name})"
    return {"options": rows, "benchmarks": medians(rows, URLS[0]), "errors": []}
