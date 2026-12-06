"""Gold price in Pakistan: 24-karat per tola, as announced by the Sarafa (jewellers') associations.

Gold has no profit rate, so it is stored as benchmarks (price per tola and per 10 grams), not as an option.
Amanat mentions gold for the long term and inflation protection only; it is never put in a plan's buckets.
Price changes between days are kept by the change log like any other benchmark.

Sources, in order: gold.pk (Karachi Saraf Jewellers Association), then UrduPoint's gold rate page
(Sarafa associations). The two can differ by a few thousand rupees a tola; the source used is shown."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import Fetcher, ScrapeError, today

NAME = "gold"
SOURCES = [
    ("https://gold.pk/", "Karachi Saraf Jewellers Association, via gold.pk"),
    ("https://www.urdupoint.com/business/gold-rates-in-pakistan.html", "Sarafa associations, via UrduPoint"),
]
TOLA_GRAMS = 11.6638
LO, HI = 100_000, 3_000_000  # sane range for a tola of 24-karat gold in rupees
NUM = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{6,7})(?:\.\d{1,2})?(?!\d|,\d)")
OTHER_KARAT = re.compile(r"\b(?:2[0-3]|1\d)\s*(?:k\b|kt\b|karat|carat)", re.I)
K24 = re.compile(r"24\s*(?:k\b|kt\b|karat|carat|ct\b)", re.I)


def _n(s: str) -> float | None:
    try:
        v = float(s.replace(",", ""))
    except ValueError:
        return None
    return v if LO <= v <= HI else None


def _after_24k(line: str) -> float | None:
    """The first tola-sized figure after "24 karat" on this line, before any other karat is named
    ("1 tola ... for 24 karat is Rs. 408800, 22 Karat ... Rs. 374731")."""
    for k in K24.finditer(line):
        rest = line[k.end():]
        stop = OTHER_KARAT.search(rest)
        for m in NUM.finditer(rest[: stop.start()] if stop else rest):
            if (v := _n(m.group(1))):
                return v
    return None


def tola_price(html: str, text: str) -> float | None:
    """The 24-karat price per tola. Only a figure tied to a 24-karat label is taken; a page that names
    several karats in one sentence is read up to the next karat, never beyond."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) and len(lines[i + 1]) < 20 else ""  # "(1 Tola)" on its own line
        if K24.search(line) and re.search(r"tola", line + " " + nxt, re.I):
            if (v := _after_24k(line)):
                return v
            # gold.pk prints the figure on the line above its label: "Rs. 408800.00" / "24 Karat Gold Rate (1 Tola)"
            prev = [m for m in NUM.finditer(lines[i - 1])] if i else []
            if len(prev) == 1 and not OTHER_KARAT.search(lines[i - 1]) and (v := _n(prev[0].group(1))):
                return v
    for table in BeautifulSoup(html or "", "lxml").find_all("table"):
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        head = rows[0] if rows else []
        col = next((j for j, c in enumerate(head) if K24.search(c)), None)
        for n, r in enumerate(rows):
            line = " ".join(r)
            if n and col is not None and len(r) > col and re.search(r"tola", r[0], re.I):
                m = NUM.search(r[col])       # karats across, a "per tola" row down
                if m and (v := _n(m.group(1))):
                    return v
            if K24.search(line) and re.search(r"tola", line + " " + " ".join(head), re.I):
                if (v := _after_24k(line)):  # karats down, the tola column first
                    return v
    return None


def scrape(fetcher: Fetcher) -> dict:
    errors = []
    for url, who in SOURCES:
        try:
            f = fetcher.get(url)
        except ScrapeError as e:
            errors.append(str(e))
            continue
        tola = tola_price(f.html, f.text)
        if not tola:
            errors.append(f"{url}: 24-karat tola price not found")
            continue
        d = today()
        rows = [
            dict(id="gold:tola_24k", key="gold_tola_24k", label=f"Gold 24 karat per tola ({who})",
                 value=tola, unit="Rs", source_url=url, as_of=d),
            dict(id="gold:10g_24k", key="gold_10g_24k", label=f"Gold 24 karat per 10 grams ({who})",
                 value=round(tola * 10 / TOLA_GRAMS), unit="Rs", source_url=url, as_of=d),
        ]
        return {"benchmarks": rows, "errors": errors}
    raise ScrapeError("; ".join(errors))
