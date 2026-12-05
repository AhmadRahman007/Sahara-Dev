"""National Savings (CDNS), savings.gov.pk.

CDNS publishes each scheme's rate history as a PDF or Word file uploaded to its
WordPress site (e.g. wp-content/uploads/2026/08/SITA-180726.pdf). Each file is a table
of effective periods; the current period's row says "Till date". We list the newest
uploads through the WordPress media API, pick the newest file per scheme code, and read
the percentages on the "Till date" row (or, failing that, the row with the latest date).
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from urllib.parse import urlparse

from .base import Fetcher, Refused, ScrapeError, check_rate, parse_date, wp_media

SITE = "https://savings.gov.pk"
NAME = "cdns"
PROVIDER = "National Savings (CDNS)"

# labels = one row per percentage on the current line, in column order
SCHEMES = [
    dict(code="DSC", name="Defence Savings Certificate", kind="cumulative", tenure=120,
         payout="at maturity (profit compounds)", min_amount=500, tax="nss_profit",
         eligibility="Any Pakistani"),
    dict(code="SSC", name="Special Savings Certificate", kind="profits", tenure=36,
         payout="six-monthly", min_amount=500, tax="nss_profit", eligibility="Any Pakistani"),
    dict(code="RIC", name="Regular Income Certificate", kind="single", tenure=60,
         payout="monthly", min_amount=50000, tax="nss_profit", eligibility="Any Pakistani"),
    dict(code="BSC", name="Behbood Savings Certificate", kind="single", tenure=120,
         payout="monthly", min_amount=5000, max_amount=7_500_000, tax="nss_bsc_pba",
         eligibility="Widows, senior citizens (60+), and persons with disabilities"),
    dict(code="PBA", name="Pensioners' Benefit Account", kind="single", tenure=120,
         payout="monthly", min_amount=10000, tax="nss_bsc_pba",
         eligibility="Retired government / armed forces / semi-government pensioners"),
    dict(code="SFWA", name="Shuhada Family Welfare Account", kind="single", tenure=120,
         payout="monthly", tax="nss_sfwa", eligibility="Families of shuhada (martyrs)"),
    dict(code="STSC", name="Short Term Savings Certificate", kind="tenures", payout="at maturity",
         labels=[("3 months", 3), ("6 months", 6), ("1 year", 12)], min_amount=10000, tax="nss_profit",
         eligibility="Any Pakistani"),
    dict(code="SA", name="National Savings Account", kind="single", tenure=0,
         payout="credited yearly on 30 June (lowest monthly balance)", min_amount=100, tax="nss_profit",
         eligibility="Any Pakistani"),
    dict(code="SISA", name="Sarwa Islamic Savings Account", kind="single", tenure=0, shariah=True,
         payout="monthly", min_amount=10000, tax="nss_profit", eligibility="Any Pakistani"),
    dict(code="SITA", name="Sarwa Islamic Term Account", kind="tenures", shariah=True,
         labels=[("1 year", 12), ("3 years", 36), ("5 years", 60)],
         payout="1y: at maturity, 3y: six-monthly, 5y: monthly", min_amount=10000, tax="nss_profit",
         eligibility="Any Pakistani"),
]

DATE = re.compile(r"\b\d{1,2}[/.-](?:\d{1,2}|[A-Za-z]{3})[/.-]\d{2,4}\b")
PCT_ANY = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,4})?)\s*%")


def _code_in(filename: str, code: str) -> bool:
    return re.search(rf"(?<![A-Z]){code}(?![A-Z])", filename.upper()) is not None


def current_row(text: str) -> tuple[str | None, list[float], str]:
    """Return (effective_from, [percentages], rest_of_row) for the current period of a CDNS rate table.
    The current row is the LAST "Till Date" in the file (a heading can also say "till Date"). Some files put the
    rates on the line above it (STSC), so if the row itself has none, the nearest line above with rates is used."""
    flat = re.sub(r"[ \t]+", " ", text)
    low = flat.lower()
    idx = low.rfind("till date")
    if idx == -1:
        idx = low.rfind("onward")
    if idx != -1:
        line_start = flat.rfind("\n", 0, idx) + 1
        before = DATE.findall(flat[max(line_start - 1, idx - 40):idx])
        eff = parse_date(before[-1]) if before else None
        after = flat[idx + len("till date"):]
        nxt = DATE.search(after)
        window = after[: nxt.start()] if nxt else after[:400]
        line_end = window.find("\n")
        row = window if line_end == -1 else window[:line_end]
        vals = [float(v) for v in PCT_ANY.findall(row)]
        if vals:
            return eff, vals, row
        # rates on the line(s) above the "Till Date" line
        prev = flat[:line_start].rstrip("\n").split("\n")
        for line in reversed(prev[-3:]):
            v = [float(x) for x in PCT_ANY.findall(line)]
            if v:
                return eff, v, line
        vals = [float(v) for v in PCT_ANY.findall(window)]
        if vals:
            return eff, vals, window
    # fallback: latest "from" date in the document
    best = None
    for m in DATE.finditer(flat):
        d = parse_date(m.group())
        if d and (best is None or d > best[0]):
            best = (d, m.end())
    if not best:
        return None, [], ""
    after = flat[best[1]:]
    nxt = DATE.search(after, 12)
    window = after[: nxt.start()] if nxt else after[:400]
    return best[0], [float(v) for v in PCT_ANY.findall(window)], window


def rows_for(scheme: dict, eff: str | None, vals: list[float], url: str, row: str = "") -> list[dict]:
    base = dict(provider=PROVIDER, category="nss_islamic" if scheme.get("shariah") else "nss",
                shariah=int(bool(scheme.get("shariah"))), payout=scheme["payout"],
                min_amount=scheme.get("min_amount"), max_amount=scheme.get("max_amount"),
                eligibility=scheme.get("eligibility"), tax_key=scheme["tax"], source_url=url,
                as_of=eff, rate_kind="expected" if scheme.get("shariah") else "fixed")
    code, kind = scheme["code"], scheme["kind"]
    if kind == "single":
        r = check_rate(vals[0], 3, 30, f"{code} rate")
        return [dict(base, id=f"cdns:{code.lower()}", name=scheme["name"], rate=r,
                     tenure_months=scheme["tenure"])]
    if kind == "tenures":
        labels = scheme["labels"]
        if len(vals) < len(labels):
            raise ScrapeError(f"{code}: expected {len(labels)} rates, got {vals}")
        out = []
        for (label, months), v in zip(labels, vals[: len(labels)]):
            out.append(dict(base, id=f"cdns:{code.lower()}-{months}m", name=f"{scheme['name']} ({label})",
                            rate=check_rate(v, 3, 30, f"{code} {label}"), tenure_months=months))
        return out
    if kind == "profits":  # SSC: profit 1..5 then the final profit
        ps = [check_rate(v, 3, 30, "SSC profit") for v in vals[:6]]
        if not ps:
            raise ScrapeError("SSC: no profits")
        avg = round(sum(ps) / len(ps), 2) if len(ps) == 6 else ps[0]
        note = (f"Six-monthly profits at {ps[0]}% for payments 1-5 and {ps[-1]}% for the last one; "
                f"{avg}% is the average over 3 years.") if len(ps) == 6 else None
        return [dict(base, id="cdns:ssc", name=scheme["name"], rate=avg, tenure_months=36, notes=note)]
    if kind == "cumulative":
        import json
        # current CDNS layout: "21-Oct-26 Till Date 11.94% 110,000 121,000 ... 315,000" = the rate, then what
        # Rs 100,000 is worth after each year
        amounts = [float(x.replace(",", "")) for x in re.findall(r"\b\d{3},\d{3}\b", row)]
        if len(amounts) >= 5 and vals:
            rate = check_rate(vals[0], 3, 30, "DSC rate")
            cum = [round(a / 1000 - 100, 2) for a in amounts]  # % gain on Rs 100,000
        else:  # older layout: cumulative % after year 1..10
            cum = [v for v in vals if 5 <= v <= 400]
            if len(cum) < 5:
                raise ScrapeError(f"DSC: expected yearly values, got {vals}")
            rate = None
        years, last = len(cum), cum[-1]
        annual = round(((1 + last / 100) ** (1 / years) - 1) * 100, 2)
        note = (f"Profit compounds: Rs 100,000 becomes Rs {100000 * (1 + last / 100):,.0f} after {years} years "
                f"(about {annual}% a year if held to maturity"
                + (f"; CDNS quotes {rate}%" if rate else "") + f"). Encashing early pays less "
                f"(after 1 year: {cum[0]:g}%).")
        return [dict(base, id="cdns:dsc", name=scheme["name"], rate=rate or annual,
                     rate_kind="fixed" if rate else "annualised_10y",
                     tenure_months=years * 12, notes=note, schedule=json.dumps(cum))]
    raise ScrapeError(f"unknown kind {kind}")


PAGE_WORDS = re.compile(r"defen[cs]e|special|regular|behbood|bahbood|pension|shuhada|short[- ]?term|savings?[- ]account|"
                        r"sarwa|islamic|profit|rate|scheme|certificate", re.I)
UPLOAD_DATE = re.compile(r"/uploads/(\d{4})/(\d{2})/")


def _crawl_docs(fetcher: Fetcher, max_pages: int = 30) -> list[dict]:
    """Ordinary public pages: start at the home page, open same-site pages about schemes or rates, and collect the
    rate files they link to. Newest first, by the upload folder (wp-content/uploads/YYYY/MM/)."""
    home = fetcher.get(SITE + "/")
    host = urlparse(SITE).netloc
    seen_pages, docs = {SITE + "/"}, {}

    def collect(page):
        for url, text in page.links:
            u = url.split("#")[0]
            if urlparse(u).netloc.endswith(host) and u.lower().split("?")[0].endswith((".pdf", ".docx")):
                m = UPLOAD_DATE.search(u)
                docs.setdefault(u, {"url": u, "title": text, "date": f"{m.group(1)}-{m.group(2)}-01" if m else ""})

    collect(home)
    queue = [u.split("#")[0] for u, t in home.links
             if urlparse(u).netloc.endswith(host) and (PAGE_WORDS.search(u) or PAGE_WORDS.search(t or ""))
             and not u.lower().split("?")[0].endswith((".pdf", ".docx", ".jpg", ".png"))]
    for u in queue:
        if len(seen_pages) >= max_pages or u in seen_pages:
            continue
        seen_pages.add(u)
        try:
            collect(fetcher.get(u))
        except ScrapeError:
            continue
    return sorted(docs.values(), key=lambda d: d["date"], reverse=True)


INDEX_URL = SITE + "/latest-profit-rates/"
CODES = ("DSC", "BSC", "RIC", "SSC", "STSC", "SA", "PBA", "SSA", "SFWA", "SISA", "SITA")


def index_links(html: str) -> dict[str, str]:
    """The "Latest Profit Rates" page labels each scheme (DSC, BSC, ... SITA) and then links its rate file
    ("Click to Download"). Take the first file link after each label, skipping the "Compound Rates" extras."""
    from bs4 import BeautifulSoup, NavigableString, Tag
    soup = BeautifulSoup(html, "lxml")
    out, cur = {}, None
    for el in soup.descendants:
        if isinstance(el, NavigableString):
            t = el.strip()
            if t in CODES:
                cur = t
        elif isinstance(el, Tag) and el.name == "a" and el.get("href") and cur:
            href = el["href"]
            text = el.get_text(" ", strip=True).lower()
            if href.lower().split("?")[0].endswith((".pdf", ".docx")) and "compound" not in text and cur not in out:
                out[cur] = href if href.startswith("http") else SITE + href
    return out


def scrape(fetcher: Fetcher) -> dict:
    notes = []
    try:
        page = fetcher.get(INDEX_URL)
        links = index_links(page.html)
        if len(links) >= 6:
            return _from_links(fetcher, links, INDEX_URL)
        notes.append(f"latest-profit-rates page: only {len(links)} links")
    except ScrapeError as e:
        notes.append(f"latest-profit-rates page: {e}")
    try:
        media = wp_media(fetcher, SITE, per_page=100)
        docs = [m for m in media if m["url"].lower().split("?")[0].endswith((".pdf", ".docx"))]
    except Refused:
        notes.append("file API closed; read the public pages instead")
        docs = _crawl_docs(fetcher)
    if not docs:
        raise ScrapeError("no rate documents in CDNS media list")
    links = {}
    for sch in SCHEMES:
        match = next((d for d in docs if _code_in(PurePosixPath(d["url"]).name, sch["code"])), None)
        if match:
            links[sch["code"]] = match["url"]
    return _from_links(fetcher, links, None, notes)


def _from_links(fetcher: Fetcher, links: dict[str, str], index_url: str | None, notes: list | None = None) -> dict:
    out, errors, cache = [], list(notes or []), {}
    for sch in SCHEMES:
        url = links.get(sch["code"])
        if not url:
            errors.append(f"{sch['code']}: no file")
            continue
        try:
            if url not in cache:
                cache[url] = fetcher.get(url).text
            eff, vals, row = current_row(cache[url])
            if not vals:
                raise ScrapeError("no current row")
            m = UPLOAD_DATE.search(url)
            out.extend(rows_for(sch, eff or (f"{m.group(1)}-{m.group(2)}-01" if m else None), vals, url, row))
        except ScrapeError as e:
            errors.append(f"{sch['code']}: {e}")
    if len(out) < 5:
        raise ScrapeError("too few schemes parsed; " + "; ".join(errors))
    return {"options": out, "errors": errors}
