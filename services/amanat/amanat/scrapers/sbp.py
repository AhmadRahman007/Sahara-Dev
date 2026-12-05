"""State Bank of Pakistan: policy rate and corridor (required), plus KIBOR, T-bill
yields and inflation when the snapshot shows them (best effort).

Source: SBP's "key financial and economic indicators" snapshot (Ecodata/sir.pdf), the
same box that appears on sbp.org.pk's home page."""
from __future__ import annotations

import re

from .base import Fetcher, ScrapeError, check_rate, parse_date

URLS = ["https://www.sbp.org.pk/Ecodata/sir.pdf", "https://www.sbp.org.pk/"]
NAME = "sbp"

NUM = r"([\d]{1,2}(?:\.\d{1,4})?)"
REQUIRED = {
    "policy_rate": ("SBP policy rate", rf"Policy\s*Rate\s*:?\s*{NUM}\s*%"),
}
OPTIONAL = {
    "repo_ceiling": ("SBP overnight reverse repo (ceiling)", rf"\(Ceiling\)\s*Rate\s*:?\s*{NUM}\s*%|Ceiling\)?\s*Rate\s*:?\s*{NUM}\s*%"),
    "repo_floor": ("SBP overnight repo (floor)", rf"\(Floor\)\s*Rate\s*:?\s*{NUM}\s*%|Floor\)?\s*Rate\s*:?\s*{NUM}\s*%"),
    "kibor_3m": ("KIBOR 3-month (offer)", rf"3[\s-]*M(?:onth)?s?\.?\s*KIBOR[^\d%]{{0,40}}{NUM}\s*%?"),
    "kibor_6m": ("KIBOR 6-month (offer)", rf"6[\s-]*M(?:onth)?s?\.?\s*KIBOR[^\d%]{{0,40}}{NUM}\s*%?"),
    "kibor_12m": ("KIBOR 12-month (offer)", rf"12[\s-]*M(?:onth)?s?\.?\s*KIBOR[^\d%]{{0,40}}{NUM}\s*%?"),
    "tbill_3m": ("T-bill 3-month cut-off yield", rf"3[\s-]*M(?:onth)?s?\.?\s*(?:MTB|T-?Bills?)[^\d%]{{0,40}}{NUM}\s*%?"),
    "tbill_6m": ("T-bill 6-month cut-off yield", rf"6[\s-]*M(?:onth)?s?\.?\s*(?:MTB|T-?Bills?)[^\d%]{{0,40}}{NUM}\s*%?"),
    "tbill_12m": ("T-bill 12-month cut-off yield", rf"12[\s-]*M(?:onth)?s?\.?\s*(?:MTB|T-?Bills?)[^\d%]{{0,40}}{NUM}\s*%?"),
    "cpi_yoy": ("CPI inflation, year on year", rf"(?:CPI|Inflation)[^\n%]{{0,40}}?\(?Y\s*o\s*Y\)?[^\d%]{{0,20}}{NUM}\s*%"),
}


def _first(m):
    return next(g for g in m.groups() if g is not None)


def parse(text: str, url: str) -> list[dict]:
    flat = re.sub(r"\s+", " ", text)
    as_of = None
    m = re.search(r"(?:as\s+on|as\s+of|updated\s+on)\s*:?\s*([A-Za-z0-9 ,/.-]{6,20})", flat, re.I)
    if m:
        as_of = parse_date(m.group(1))
    out = []
    for key, (label, rx) in {**REQUIRED, **OPTIONAL}.items():
        m = re.search(rx, flat, re.I)
        if not m:
            if key in REQUIRED:
                raise ScrapeError(f"{url}: {label} not found")
            continue
        v = float(_first(m))
        try:
            check_rate(v, 0.5, 40, label)
        except ScrapeError:
            if key in REQUIRED:
                raise
            continue
        out.append(dict(id=f"sbp:{key}", key=key, label=label, value=v, unit="% p.a.",
                        source_url=url, as_of=as_of))
    return out


def scrape(fetcher: Fetcher) -> dict:
    errors = []
    for url in URLS:
        try:
            f = fetcher.get(url)
            return {"benchmarks": parse(f.text, url), "errors": errors}
        except ScrapeError as e:
            errors.append(str(e))
    raise ScrapeError("; ".join(errors))
