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
NUM = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{6,7})(?![\d.,])")
K24 = re.compile(r"24\s*(?:k\b|kt\b|karat|carat|ct\b)", re.I)


def _n(s: str) -> float | None:
    try:
        v = float(s.replace(",", ""))
    except ValueError:
        return None
    return v if LO <= v <= HI else None


def tola_price(html: str, text: str) -> float | None:
    """The 24-karat price per tola: a table row or line that names 24 karat and tola, else the first
    tola-sized number after the first mention of 24 karat."""
    for table in BeautifulSoup(html or "", "lxml").find_all("table"):
        trs = [" ".join(c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])) for tr in table.find_all("tr")]
        head = trs[0] if trs else ""
        for line in trs:
            if K24.search(line) and re.search(r"tola", line + " " + head, re.I):
                # the tola column comes first in these tables (tola, 10 grams, gram)
                for m in NUM.finditer(line):
                    if (v := _n(m.group(1))):
                        return v
    for line in text.splitlines():
        if K24.search(line) and re.search(r"tola", line, re.I):
            for m in NUM.finditer(line):
                if (v := _n(m.group(1))):
                    return v
    k = K24.search(text)
    if k:
        window = text[k.start(): k.start() + 600]
        if re.search(r"tola", window, re.I):
            for m in NUM.finditer(window):
                if (v := _n(m.group(1))):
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
