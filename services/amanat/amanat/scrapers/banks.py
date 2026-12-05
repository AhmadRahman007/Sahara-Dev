"""Bank deposit rate sheets (PKR savings accounts and term deposits).

Banks publish rate sheets as PDFs whose names change monthly or quarterly. For each
bank we try, in order: a WordPress media search (sites built on WordPress), URL patterns
for the current period, then the last known URL. The sheet is read line by line: a line
naming a PKR savings/term product with a percentage on it becomes one row. The last
percentage on the line is taken, because sheets put the current (or effective) rate
last (HBL: simple then effective; HabibMetro: previous then current; Meezan: months in
order). Foreign-currency, business and institutional products are skipped.

Each bank is parsed separately; one bank failing does not stop the others."""
from __future__ import annotations

import re
from datetime import date

from .base import Fetcher, ScrapeError, slug, wp_media

NAME = "banks"

INCLUDE = re.compile(r"sav|munafa|deposit|certificate|term|tdr|account|amdani|aamdan|bachat|plus|rozana", re.I)
EXCLUDE = re.compile(
    r"foreign|fcy|usd|\$|gbp|eur|dollar|pound|euro|yuan|riyal|dirham|roshan|non[- ]?resident|nrp|"
    r"financial institution|\bfis?\b|pse|plc|public sector|business|karobari|current|corporate|"
    r"refinanc|financing|sbp|institution|margin|wallet|remittance|employer|treasur|call|pool|weightage|"
    r"\b(?:50|100)\s*m\b|million|asaan digital account \(fcy\)", re.I)
PCT = re.compile(r"(?<![\d.])(\d{1,2}\.\d{1,2})\s*%")
TENURE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*[- ]?\s*(months?|mths?|m\b|years?|yrs?|y\b)", re.I)


def _quarter_hbl(d: date) -> list[str]:
    q = (d.month - 1) // 3
    starts = [(1, 1, 3, 31), (4, 1, 6, 30), (7, 1, 9, 30), (10, 1, 12, 31)]
    urls = []
    for k in (q, q - 1):
        y = d.year if k >= 0 else d.year - 1
        m1, d1, m2, d2 = starts[k % 4]
        urls.append("https://www.hbl.com/assets/documents/Indicative_and_Annualized_Rates_on_Deposits_w.e_.f_."
                    f"_{d1:02d}_.{m1:02d}.{y}_to_{d2:02d}_.{m2:02d}.{y}_-_Rate_Sheet_.pdf")
    return urls


BANKS = [
    dict(key="hbl", provider="HBL", shariah=0,
         patterns=_quarter_hbl,
         direct=["https://www.hbl.com/assets/documents/Indicative_and_Annualized_Rates_on_Deposits_w.e_.f_._01_.07.2026_to_30_.09.2026_-_Rate_Sheet_.pdf"]),
    dict(key="meezan", provider="Meezan Bank", shariah=1,
         patterns=lambda d: [f"https://www.meezanbank.com/wp-content/themes/mbl/downloads/historical-profit-rates/HistPR-{d.year}.pdf",
                             f"https://www.meezanbank.com/wp-content/themes/mbl/downloads/historical-profit-rates/HistPR-{d.year - 1}.pdf"],
         direct=[]),
    dict(key="bahl", provider="Bank AL Habib", shariah=0,
         patterns=None, direct=["https://www.bankalhabib.com/files/documents/deposit-rate-sheet.pdf"]),
    dict(key="habibmetro", provider="HabibMetro", shariah=0,
         wp=("https://www.habibmetro.com", "Profit Rate Sheet"),
         patterns=lambda d: [f"https://www.habibmetro.com/habibmetro/{d.year}/{d.month:02d}/Profit-Rate-Sheet-Website-01.{d.month:02d}.{d.year}.pdf"],
         direct=["https://www.habibmetro.com/habibmetro/2026/09/Profit-Rate-Sheet-Website-01.09.2026.pdf"]),
    dict(key="abl_islamic", provider="Allied Bank (Islamic)", shariah=1,
         wp=("https://www.abl.com", "Profit Rates for Islamic Banking"),
         patterns=None,
         direct=["https://www.abl.com/wp-content/uploads/2026/11/10-Profit-Rates-for-Islamic-Banking-October-2026.pdf"]),
]


def parse_sheet(text: str, bank: dict, url: str) -> list[dict]:
    out, seen = [], set()
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    for i, line in enumerate(lines):
        vals = [float(v) for v in PCT.findall(line)]
        if not vals:
            continue
        first = PCT.search(line).start()
        name = line[:first]
        name = re.sub(r"\b(Monthly|Quarterly|Half Yearly|Six[- ]Monthly|Annually|Yearly|At Maturity|Maturity)\b.*$", "", name, flags=re.I)
        name = re.sub(r"[|:•\-–]+\s*$", "", name).strip()
        if len(name) < 4 and i > 0:  # rate on its own line: use the previous line as the name
            name = lines[i - 1]
        if not name or len(name) > 90 or not INCLUDE.search(name) or EXCLUDE.search(name):
            continue
        rate = vals[-1]
        if not (3 <= rate <= 20):
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        t = TENURE.search(name)
        tenure = None
        if t:
            n = float(t.group(1))
            tenure = int(round(n * (12 if t.group(2).lower().startswith("y") else 1)))
        is_term = bool(tenure) or bool(re.search(r"term|certificate|tdr|fixed deposit", name, re.I))
        out.append(dict(
            id=f"bank_{bank['key']}:{slug(name)}", provider=bank["provider"], name=name,
            category="bank_term" if is_term else "bank_savings", shariah=bank["shariah"],
            rate=rate, rate_kind="expected" if bank["shariah"] else "fixed",
            tenure_months=tenure if is_term else 0,
            payout=None, tax_key="bank_profit",
            notes="Islamic (Mudarabah) rates are declared after each month and can change."
                  if bank["shariah"] else "Indicative rate from the bank's published sheet.",
            source_url=url, as_of=None))
    return out


def candidates(fetcher: Fetcher, bank: dict) -> list[str]:
    urls = []
    if bank.get("wp"):
        try:
            site, q = bank["wp"]
            urls += [m["url"] for m in wp_media(fetcher, site, search=q, per_page=10)
                     if m["url"].lower().endswith(".pdf")][:2]
        except ScrapeError:
            pass
    if bank.get("patterns"):
        urls += bank["patterns"](date.today())
    urls += bank.get("direct", [])
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def scrape_bank(fetcher: Fetcher, bank: dict) -> list[dict]:
    errs = []
    for url in candidates(fetcher, bank):
        try:
            f = fetcher.get(url)
            rows = parse_sheet(f.text, bank, url)
            if len(rows) >= 2:
                return rows
            errs.append(f"{url}: only {len(rows)} products read")
        except ScrapeError as e:
            errs.append(str(e))
    raise ScrapeError(f"{bank['provider']}: " + " | ".join(errs[-3:]))


def scrape(fetcher: Fetcher) -> dict:
    out, errors = [], []
    for bank in BANKS:
        try:
            out += scrape_bank(fetcher, bank)
        except ScrapeError as e:
            errors.append(str(e))
    if not out:
        raise ScrapeError("no bank sheet could be read; " + "; ".join(errors))
    return {"options": out, "errors": errors}
