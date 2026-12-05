"""SECP list of companies / entities engaged in unauthorised activities (illegal
deposit taking, Ponzi / MLM schemes). Best effort: the list is a document on SECP's
WordPress site, so we look it up through the media API and the site search API, then
read entity names line by line from the PDF."""
from __future__ import annotations

import re

from .base import Fetcher, ScrapeError, slug, wp_media

NAME = "secp"
SITE = "https://www.secp.gov.pk"
QUERIES = ["unauthorized activities", "unauthorised activities", "illegal deposit"]
ENTITY = re.compile(r"(limited|ltd\.?|\(pvt\.?\)|\(private\)|smc|pvt\.?|company|group|traders?|"
                    r"investments?|enterprises?|associates|international|marketing|\.com|\.pk)", re.I)


def parse_list(text: str, url: str) -> list[dict]:
    out, seen = [], set()
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        line = re.sub(r"^\(?\d{1,4}[.)]?\s+", "", line)  # serial number
        if not (4 <= len(line) <= 120) or not ENTITY.search(line):
            continue
        if re.search(r"securities and exchange|secp|page \d|sr\.? ?no|name of (the )?(company|entity)", line, re.I):
            continue
        key = slug(line)
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(id=f"secp:{key}", authority="SECP", city=None, kind="company", name=line,
                        location=None, status="unauthorised_activity", source_url=url))
    return out


def scrape(fetcher: Fetcher) -> dict:
    urls, errors = [], []
    for q in QUERIES:
        try:
            urls += [m["url"] for m in wp_media(fetcher, SITE, search=q, per_page=10)
                     if m["url"].lower().endswith((".pdf", ".docx"))]
        except ScrapeError as e:
            errors.append(str(e))
        if urls:
            break
    if not urls:
        try:
            hits = fetcher.json(f"{SITE}/wp-json/wp/v2/search", {"search": QUERIES[0], "per_page": 5})
            for h in hits if isinstance(hits, list) else []:
                page = fetcher.get(h.get("url", ""))
                urls += [u for u, _ in page.links if u.lower().endswith(".pdf")]
        except ScrapeError as e:
            errors.append(str(e))
    for url in urls[:3]:
        try:
            rows = parse_list(fetcher.get(url).text, url)
            if len(rows) >= 10:
                return {"schemes": rows, "errors": errors}
            errors.append(f"{url}: only {len(rows)} entities read")
        except ScrapeError as e:
            errors.append(str(e))
    raise ScrapeError("SECP list not found; " + "; ".join(errors[-3:]))
