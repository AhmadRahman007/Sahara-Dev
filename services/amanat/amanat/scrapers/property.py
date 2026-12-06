"""Housing-scheme status lists from development authorities.

CDA (Islamabad): an HTML page of illegal / unauthorised schemes grouped by zone.
RDA (Rawalpindi): its housing-societies page is a JavaScript app; it is read only if
Playwright is installed (pip install playwright; playwright install chromium).
LDA (Lahore): its illegal-schemes portal is also a JavaScript app (lda.gop.pk/illegal-schemes); the page
is the list of illegal schemes, so rows are read as "illegal" even without a heading. Read the same way as RDA.

Amanat only reports what the authority's own list says. It never declares a scheme
legal or illegal on its own."""
from __future__ import annotations

import os
import re

from bs4 import BeautifulSoup

from .base import Fetcher, ScrapeError, slug

NAME = "property"

CDA_URLS = ["https://cda.gov.pk/illegal-housing-schemes", "https://cda.gov.pk/housingSocieties"]
RDA_URL = "https://rda.gop.pk/housing-societies-2/"
LDA_URL = os.environ.get("AMANAT_LDA_URL", "https://lda.gop.pk/illegal-schemes")

ZONE = re.compile(r"\bzone\s*[-:]?\s*(\d|i{1,3}|iv|v)\b", re.I)
SKIP = re.compile(r"^(home|about|contact|tenders?|careers?|faqs?|gallery|procurement|news|downloads?|"
                  r"housing schemes?|private housing schemes|illegal private housing schemes)$", re.I)


def split_name_location(item: str) -> tuple[str, str | None]:
    item = re.sub(r"^\s*\d+[.)]\s*", "", item).strip(" .;")
    if "," in item:
        name, loc = item.split(",", 1)
        return name.strip(), loc.strip() or None
    return item, None


def parse_zone_list(html: str, url: str, authority: str, city: str, status: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    main = soup.find("main") or soup.find("article") or soup.body or soup
    for t in main(["nav", "header", "footer", "script", "style"]):
        t.decompose()
    out, zone = [], None
    for el in main.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "p", "li", "td"]):
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        zm = ZONE.search(txt)
        if el.name != "li" and el.name != "td" and zm and len(txt) < 60:
            zone = f"Zone {zm.group(1).upper()}"
            continue
        if el.name not in ("li", "td") or zone is None:
            continue
        if len(txt) > 140 or SKIP.match(txt) or txt.isdigit():
            continue
        name, loc = split_name_location(txt)
        if len(name) < 3:
            continue
        out.append(dict(id=f"{authority.lower()}:{slug(name + ' ' + (loc or ''))}", authority=authority, city=city,
                        kind="housing", name=name, location=", ".join(x for x in [loc, zone] if x),
                        status=status, source_url=url))
    seen, uniq = set(), []
    for r in out:
        if r["id"] not in seen:
            seen.add(r["id"])
            uniq.append(r)
    return uniq


def _rendered_html(url: str) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise ScrapeError("page needs JavaScript; install playwright to read it") from e
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.goto(url, wait_until="networkidle", timeout=60000)
        html = page.content()
        b.close()
    return html


def parse_generic(html: str, url: str, authority: str, city: str, default_status: str | None = None) -> list[dict]:
    """Tables or lists under headings that say approved / illegal / unapproved. default_status is for a page
    that is itself one list (LDA's illegal-schemes page)."""
    soup = BeautifulSoup(html, "lxml")
    out, status = [], default_status
    for el in soup.find_all(["h1", "h2", "h3", "h4", "h5", "strong", "li", "tr"]):
        txt = el.get_text(" ", strip=True)
        low = txt.lower()
        if el.name not in ("li", "tr"):
            if re.search(r"illegal|unapproved|un-?authori[sz]ed|fake", low):
                status = "illegal"
            elif re.search(r"\bapproved\b|legal", low):
                status = "approved"
            continue
        if status is None or len(txt) > 160:
            continue
        cells = [c.get_text(" ", strip=True) for c in el.find_all(["td", "th"])] or [txt]
        cells = [c for c in cells if c and not c.isdigit()]
        if not cells or re.match(r"(sr|s\.?\s*no|name)", cells[0], re.I):
            continue
        name = cells[0]
        loc = cells[1] if len(cells) > 1 and not re.search(r"illegal|approved", cells[1], re.I) else None
        out.append(dict(id=f"{authority.lower()}:{slug(name + ' ' + (loc or ''))}", authority=authority, city=city,
                        kind="housing", name=name, location=loc, status=status, source_url=url))
    return out


def scrape(fetcher: Fetcher) -> dict:
    out, errors = [], []
    # CDA
    cda = []
    for url in CDA_URLS:
        try:
            f = fetcher.get(url)
            cda = parse_zone_list(f.html, url, "CDA", "Islamabad", "illegal")
            if len(cda) >= 20:
                break
            errors.append(f"{url}: only {len(cda)} schemes read")
        except ScrapeError as e:
            errors.append(str(e))
    out += cda if len(cda) >= 20 else []
    # RDA (JavaScript page)
    try:
        rda = parse_generic(_rendered_html(RDA_URL), RDA_URL, "RDA", "Rawalpindi")
        if len(rda) >= 10:
            out += rda
        else:
            errors.append(f"RDA: only {len(rda)} schemes read")
    except Exception as e:  # playwright raises its own error types
        errors.append(f"RDA: {e}")
    # LDA (JavaScript page: the plain HTML is tried first in case the site starts serving the list directly)
    if LDA_URL:
        lda = []
        try:
            lda = parse_generic(fetcher.get(LDA_URL).html, LDA_URL, "LDA", "Lahore", "illegal")
            if len(lda) < 10:
                lda = parse_generic(_rendered_html(LDA_URL), LDA_URL, "LDA", "Lahore", "illegal")
        except Exception as e:  # ScrapeError, or playwright's own error types
            errors.append(f"LDA: {e}")
        if len(lda) >= 10:
            out += lda
        elif lda:
            errors.append(f"LDA: only {len(lda)} schemes read")
    if not out:
        raise ScrapeError("; ".join(errors))
    return {"schemes": out, "errors": errors}
