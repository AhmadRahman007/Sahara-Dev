"""Pakistan Stock Exchange: KSE-100 level (required) and 1-year change (best effort).
Used only as context for equity funds; Amanat never picks individual shares."""
from __future__ import annotations

import io
import re
from datetime import datetime, timedelta, timezone

import pandas as pd

from .base import Fetcher, ScrapeError

NAME = "psx"
INDICES_URL = "https://dps.psx.com.pk/indices"
HOME_URL = "https://dps.psx.com.pk/"
EOD_URL = "https://dps.psx.com.pk/timeseries/eod/KSE100"


def _num(s):
    try:
        return float(str(s).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def level_from_html(html: str, text: str) -> float | None:
    try:
        for t in pd.read_html(io.StringIO(html)):
            for row in t.astype(str).itertuples(index=False):
                cells = list(row)
                if any(re.fullmatch(r"KSE\s*-?\s*100", c.strip(), re.I) for c in cells):
                    nums = [_num(c) for c in cells]
                    nums = [n for n in nums if n and n > 1000]
                    if nums:
                        return nums[0]
    except ValueError:
        pass
    m = re.search(r"KSE\s*-?\s*100\s*\n?\s*([\d,]{5,9}\.\d{1,2})", text)
    return _num(m.group(1)) if m else None


def one_year_change(data) -> float | None:
    """data: PSX EOD timeseries JSON {"data": [[unix_ts, close, volume, ...], ...]}"""
    pts = data.get("data") if isinstance(data, dict) else data
    if not pts:
        return None
    pts = sorted((p[0], p[1]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2)
    last_ts, last = pts[-1]
    target = last_ts - 365 * 86400
    past = min(pts, key=lambda p: abs(p[0] - target))
    if abs(past[0] - target) > 15 * 86400 or not past[1]:
        return None
    return round((last / past[1] - 1) * 100, 2)


def scrape(fetcher: Fetcher) -> dict:
    errors, level, url_used = [], None, None
    for url in (INDICES_URL, HOME_URL):
        try:
            f = fetcher.get(url)
            level = level_from_html(f.html, f.text)
            if level:
                url_used = url
                break
            errors.append(f"{url}: KSE-100 not found")
        except ScrapeError as e:
            errors.append(str(e))
    if not level:
        raise ScrapeError("; ".join(errors))
    today = datetime.now(timezone.utc).date().isoformat()
    out = [dict(id="psx:kse100", key="kse100", label="KSE-100 index level", value=level, unit="points",
                source_url=url_used, as_of=today)]
    try:
        chg = one_year_change(fetcher.json(EOD_URL))
        if chg is not None:
            out.append(dict(id="psx:kse100_1y", key="kse100_1y", label="KSE-100 change over the last year",
                            value=chg, unit="%", source_url=EOD_URL, as_of=today))
    except ScrapeError as e:
        errors.append(f"1-year change: {e}")
    return {"benchmarks": out, "errors": errors}
