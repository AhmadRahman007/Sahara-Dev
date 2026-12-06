"""Shared fetching and text helpers.

Parsers work on page *text* with keyword anchors instead of CSS selectors, because
these sites change layout often and many publish PDFs or Word files. Every scraper
checks its own output (sane ranges, minimum rows) and raises if it looks wrong, so a
broken parser marks the source stale instead of writing bad numbers."""
from __future__ import annotations

import io
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .. import RAW_DIR

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 AmanatBot/1.0 (FYP research)")
TIMEOUT = 30

# Several .gov.pk sites send an incomplete certificate chain. The operating system's certificate store (Windows,
# macOS) fills in the missing intermediate certificate; Python's bundled list cannot. truststore makes requests use
# the OS store, so certificates are still fully verified. If it is not installed, requests' default is used.
try:
    import truststore
    truststore.inject_into_ssl()
    TLS = "system certificate store"
except ImportError:
    TLS = "certifi bundle"

PCT = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,4})?)\s*%")


class ScrapeError(Exception):
    pass


class Refused(ScrapeError):
    """The site refuses automated access (401/403/429). Amanat does not work around this; the source's existing rows
    are left as they are (e.g. a MUFAP table imported from a browser-saved page)."""


@dataclass
class Fetched:
    url: str
    content: bytes
    content_type: str
    text: str = ""
    html: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)  # (absolute url, link text)


class Fetcher:
    """requests.Session with polite delay, optional raw-copy saving, and an
    offline mode that reads from a fixtures folder (used by the tests)."""

    def __init__(self, save_raw: bool = False, offline_dir: Path | None = None, delay: float = 1.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        self.save_raw = save_raw
        self.offline_dir = Path(offline_dir) if offline_dir else None
        self.delay = delay
        self._last = 0.0

    @staticmethod
    def _slug(url: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]+", "_", url.split("://", 1)[-1])[:180]

    def get(self, url: str, params: dict | None = None) -> Fetched:
        if self.offline_dir is not None:
            key = self._slug(url + (("?" + "&".join(f"{k}={v}" for k, v in params.items())) if params else ""))
            path = self.offline_dir / key
            if not path.exists():
                raise ScrapeError(f"offline: no fixture {key}")
            content = path.read_bytes()
            ctype = _guess_type(url, content)
            return _decode(url, content, ctype)
        wait = self.delay - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            r = self.s.get(url, params=params, timeout=TIMEOUT)
        except requests.exceptions.SSLError as e:
            raise ScrapeError(f"{url.split('?')[0]}: certificate problem ({TLS}): {str(e)[:160]}") from e
        except requests.RequestException as e:
            reason = "blocked by proxy" if "ProxyError" in e.__class__.__name__ else e.__class__.__name__
            raise ScrapeError(f"{url.split('?')[0]}: could not connect ({reason})") from e
        finally:
            self._last = time.time()
        if r.status_code in (401, 403, 429):
            raise Refused(f"{url.split('?')[0]}: HTTP {r.status_code}, the site refuses automated access "
                              f"(use a downloaded file instead, see README)")
        if r.status_code >= 400:
            raise ScrapeError(f"{url.split('?')[0]}: HTTP {r.status_code}")
        ctype = r.headers.get("content-type", "") or _guess_type(url, r.content)
        if self.save_raw:
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            (RAW_DIR / self._slug(r.url)).write_bytes(r.content)
        if is_block_page(url, r.content):
            raise Refused(f"{url.split('?')[0]}: bot-protection page instead of the file, the site refuses "
                          f"automated access")
        return _decode(r.url, r.content, ctype)

    def json(self, url: str, params: dict | None = None):
        f = self.get(url, params)
        import json as _json
        try:
            return _json.loads(f.content.decode("utf-8", "replace"))
        except ValueError as e:
            raise ScrapeError(f"{url}: not JSON") from e


def is_block_page(url: str, content: bytes) -> bool:
    """A file URL that returned an HTML bot-protection page (Incapsula, Cloudflare, captcha) instead of the file."""
    if not url.lower().split("?")[0].endswith((".pdf", ".docx", ".xlsx")) or content.startswith((b"%PDF", b"PK")):
        return False
    head = content[:4000].lower()
    return any(k in head for k in (b"incapsula", b"captcha", b"cf-chl", b"challenge-platform", b"_cf_chl"))


def _guess_type(url: str, content: bytes) -> str:
    u = url.lower().split("?")[0]
    if content[:4] == b"%PDF" or u.endswith(".pdf"):
        return "application/pdf"
    if content[:2] == b"PK" or u.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if content[:1] in (b"{", b"["):
        return "application/json"
    return "text/html"


def _decode(url: str, content: bytes, ctype: str) -> Fetched:
    f = Fetched(url=url, content=content, content_type=ctype)
    ct = ctype.lower()
    if "pdf" in ct or content[:4] == b"%PDF":
        f.text = pdf_text(content)
    elif "word" in ct or "officedocument" in ct or content[:2] == b"PK":
        f.text = docx_text(content)
    elif "json" in ct:
        f.text = content.decode("utf-8", "replace")
    else:
        html = content.decode("utf-8", "replace")
        f.html = html
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "noscript"]):
            t.decompose()
        f.text = soup.get_text("\n", strip=True)
        f.links = [(urljoin(url, a["href"]), a.get_text(" ", strip=True)) for a in soup.find_all("a", href=True)]
    return f


def pdf_text(content: bytes) -> str:
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            out.append(page.extract_text() or "")
    return "\n".join(out)


def pdf_halves(content: bytes) -> str:
    """Text of a PDF whose pages print two tables side by side (Bank Alfalah): each page's left half, then its
    right half, separated by a marker line so the reader does not carry a heading across."""
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            w, h = page.width, page.height
            for box in ((0, 0, w / 2, h), (w / 2, 0, w, h)):
                out.append(page.crop(box).extract_text() or "")
                out.append("<<column>>")
    return "\n".join(out)


def docx_text(content: bytes) -> str:
    import docx  # python-docx
    d = docx.Document(io.BytesIO(content))
    lines = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            cells = []
            for c in row.cells:
                t = c.text.strip()
                if t and (not cells or cells[-1] != t):  # merged cells repeat
                    cells.append(t)
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def percents(s: str) -> list[float]:
    return [float(x) for x in PCT.findall(s)]


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(s: str) -> str | None:
    """Return ISO date from common Pakistani formats, or None."""
    s = s.strip()
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)  # dd/mm/yyyy
    if m:
        d, mo, y = map(int, m.groups())
        y = y + 2000 if y < 100 else y
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})[\s-]([A-Za-z]{3})[a-z]*[\s-](\d{2})(?!\d)", s)  # 21-Oct-26 (CDNS)
    if m and m.group(2)[:3].lower() in _MONTHS:
        try:
            return date(2000 + int(m.group(3)), _MONTHS[m.group(2)[:3].lower()], int(m.group(1))).isoformat()
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?[\s-]*([A-Za-z]{3,9})[,\s-]*(\d{4})", s)  # 18 Nov 2026
    if m and m.group(2)[:3].lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2)[:3].lower()], int(m.group(1))).isoformat()
        except ValueError:
            return None
    m = re.search(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", s)  # Nov 18, 2026
    if m and m.group(1)[:3].lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()
        except ValueError:
            return None
    return None


def today() -> str:
    return datetime.now().date().isoformat()


def check_rate(value: float, lo: float = 0.0, hi: float = 40.0, what: str = "rate") -> float:
    if value is None or not (lo <= value <= hi):
        raise ScrapeError(f"{what} {value!r} outside sane range {lo}-{hi}")
    return value


def wp_media(fetcher: Fetcher, site: str, search: str | None = None, per_page: int = 100) -> list[dict]:
    """WordPress sites (savings.gov.pk, abl.com, meezanbank.com, secp.gov.pk) expose
    uploaded files at /wp-json/wp/v2/media. Newest first."""
    params = {"per_page": per_page, "orderby": "date", "order": "desc"}
    if search:
        params["search"] = search
    data = fetcher.json(urljoin(site, "/wp-json/wp/v2/media"), params)
    if not isinstance(data, list):
        raise ScrapeError(f"{site}: unexpected media API response")
    return [{"url": d.get("source_url", ""), "title": (d.get("title") or {}).get("rendered", ""),
             "date": (d.get("date") or "")[:10], "mime": d.get("mime_type", "")} for d in data]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:80]
