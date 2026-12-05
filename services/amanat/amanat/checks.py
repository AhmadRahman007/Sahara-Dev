"""Safety checks: housing schemes against authority lists, and an investment offer
against SECP's list and common fraud red flags. Deterministic; no AI."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from . import db

GENERIC = {"housing", "society", "scheme", "schemes", "town", "city", "residencia", "enclave", "valley", "garden",
           "gardens", "homes", "villas", "farms", "farm", "phase", "extension", "the", "of", "and", "cooperative",
           "co", "operative", "employees", "ehs", "chs", "project", "avenue"}


def norm(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def distinctive(s: str) -> set[str]:
    return {w for w in norm(s).split() if w not in GENERIC and len(w) > 1}


def check_scheme(con, name: str, city: str | None = None, limit: int = 6) -> dict:
    q = norm(name)
    if len(q) < 3:
        return {"ok": False, "error": "Give at least part of the scheme's name."}
    sql = "SELECT * FROM schemes WHERE kind = 'housing'"
    params: list = []
    if city:
        sql += " AND lower(city) = lower(?)"
        params.append(city)
    rows = db.rows(con, sql, params)
    qd = distinctive(name)
    scored = []
    for r in rows:
        n = norm(r["name"])
        score = max(fuzz.token_set_ratio(q, n), fuzz.ratio(q, n))
        # require the distinctive words to overlap, so "Bahria Town" does not match "Green Town"
        rd = distinctive(r["name"])
        if qd and rd and not (qd & rd):
            score = min(score, 60)
        if score >= 80:
            scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    matches = [dict(name=r["name"], location=r["location"], authority=r["authority"], city=r["city"],
                    status=r["status"], score=round(s), source_url=r["source_url"],
                    list_date=r["scraped_at"][:10] if r["scraped_at"] else None, snapshot=bool(r["stale"]))
               for s, r in scored[:limit]]
    coverage = db.rows(con, "SELECT authority, city, COUNT(*) n, MAX(scraped_at) at, MIN(stale) fresh0 "
                            "FROM schemes WHERE kind='housing' GROUP BY authority, city")
    notes = []
    if any("extension" in m["name"].lower() for m in matches):
        notes.append("A listed name ending in '(Extension)' means the authority lists that extension area, "
                     "not necessarily the original approved scheme.")
    if not matches:
        notes.append("Not found on the lists Amanat has. That does NOT mean the scheme is approved: lists are "
                     "incomplete and change. Ask the development authority for the scheme's NOC and approved "
                     "layout plan before paying anything.")
    else:
        notes.append("Names can be similar; compare the location too, and confirm with the authority before "
                     "deciding.")
    return {"ok": True, "query": name, "matches": matches,
            "lists_checked": [dict(authority=c["authority"], city=c["city"], schemes=c["n"],
                                   as_of=(c["at"] or "")[:10], snapshot=bool(c["fresh0"])) for c in coverage],
            "authorities_not_loaded": [a for a in ("CDA", "RDA", "LDA")
                                       if a not in {c["authority"] for c in coverage}],
            "notes": notes}


RED_FLAGS = [
    (r"guarant\w*", "Promises a 'guaranteed' return. Real investments (except government schemes) cannot guarantee returns."),
    (r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%\s*(?:(?:per|a|each|/|har)\s*)?(?:month(?:ly)?|mahana)|"
     r"(?:month(?:ly)?|mahana)\s+(?:profit|return|income|munafa)\s+(?:of\s+)?(\d{1,3}(?:\.\d+)?)\s*%",
     "MONTHLY_RATE"),
    (r"double\s+(?:your|the)\s+money|2x|money\s+doubles", "Promises to double money. A common Ponzi pitch."),
    (r"refer(?:ral)?|recruit|downline|team\s+bonus|mlm|network\s+marketing|join\s+\w+\s+people",
     "Pays for bringing in other people (referral / MLM). SECP says referral, pyramid and MLM schemes are unlawful."),
    (r"no\s+risk|risk[- ]free|100\s*%\s*safe", "Claims no risk. Only government-backed savings come close to that."),
    (r"crypto|forex|fx\s+trading|binary\s+option", "Crypto / forex trading schemes offered to the public are a frequent fraud in Pakistan."),
    (r"secp\s+registered|registered\s+with\s+secp|ntn|fbr\s+registered",
     "Says it is registered with SECP/FBR. Company registration does NOT allow a company to take deposits from the public."),
    (r"file|balloting|booking|token\s+money|pre[- ]launch", "Plot 'files' / pre-launch booking: check the scheme's NOC and approved layout plan first."),
    (r"whatsapp|telegram|facebook\s+group|tiktok", "Sold through social-media groups, a common channel for unauthorised schemes."),
]


def check_offer(con, text: str, company: str | None = None) -> dict:
    low = text.lower()
    flags = []
    for rx, msg in RED_FLAGS:
        m = re.search(rx, low)
        if not m:
            continue
        if msg == "MONTHLY_RATE":
            val = next((g for g in m.groups() if g), None)
            if val is not None and float(val) >= 2:
                flags.append(f"Promises {val}% a month (about {round(float(val) * 12)}% a year). Government savings "
                             f"pay about 1% a month; anything far above that is a warning sign.")
            continue
        flags.append(msg)
    secp_hits = []
    if company:
        q = norm(company)
        for r in db.rows(con, "SELECT * FROM schemes WHERE kind = 'company'"):
            s = fuzz.token_set_ratio(q, norm(r["name"]))
            if s >= 85:
                secp_hits.append(dict(name=r["name"], score=round(s), source_url=r["source_url"],
                                      list_date=(r["scraped_at"] or "")[:10], snapshot=bool(r["stale"])))
    secp_loaded = db.rows(con, "SELECT COUNT(*) n FROM schemes WHERE kind='company'")[0]["n"]
    return {"ok": True, "red_flags": flags, "secp_list_matches": secp_hits,
            "secp_list_loaded": bool(secp_loaded),
            "advice": ("Only banks, National Savings, SECP-licensed asset managers (mutual funds / VPS), insurers and "
                       "brokers may take money from the public for investment. Verify any company on SECP's website "
                       "and report scams to scams@secp.gov.pk.")}
