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

from .base import Fetcher, Refused, ScrapeError, slug, wp_media

NAME = "banks"

INCLUDE = re.compile(r"sav|munafa|deposit|certificate|term|tdr|account|amdan|aamdan|bachat|plus|rozana|scheme|saver",
                     re.I)
EXCLUDE = re.compile(
    r"foreign|fcy|usd|\$|gbp|eur|dollar|pound|euro|yuan|riyal|dirham|\bsar\b|\baed\b|roshan|non[- ]?resident|nrp|"
    r"financial institution|\bfis?\b|pse|plc|public sector|business|karobari|current|corporate|"
    r"refinanc|financing|sbp|institution|margin|wallet|remittance|employer|treasur|call|pool|weightage|"
    r"non\s*[-–]?\s*mdr|exceeding|above\s*(?:pkr|rs\.?)?\s*\d|over\s*rs\.?\s*500|\b(?:50|100|250|500)\s*m\b|"
    r"textile|facility|discontinued|notice period|green banking|sukuk|tier i\b|finance\b|\bsme\b|non[- ]?individual|"
    r"\b\d{2,3}(?:\.\d+)?\s*m\s+\d|existing accounts|remunerative checking", re.I)  # balance tiers from Rs 10 million: see _big_tier
PCT = re.compile(r"(?<![\d.])(\d{1,2}\.\d{1,4})\s*%")
TENURE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*[- ]?\s*(months?|mths?|years?|yrs?|days?)\b", re.I)
SECTION_SKIP = re.compile(r"foreign|fcy|\busd\b|\bgbp\b|\beuro?\b|non\s*[-–]?\s*mdr|exceeding|financial institution|"
                          r"public sector|non[- ]?resident|^(?:\w+\s+)?institutional\b|corporate customers", re.I)
TIER = re.compile(r"^(?:up\s*to|upto|over|above|rs\.?|from|for\s+\d|\d|first|second|third|coii|\(|-|less than|"
                  r"all tiers|pkr\s*\d|for (?:monthly |daily )?(?:average )?(?:deposit )?balances?)", re.I)
GENERIC = {"account", "accounts", "deposit", "deposits", "term deposits", "savings", "products", "deposit accounts",
           "local currency accounts"}
JOIN_NEXT = re.compile(r"^(?:\(|account\b|deposits?\b|receipt\b|certificate\b|scheme\b|plan\b|maturity option|"
                       r"monthly profit|senior citizen)", re.I)
HEADER_NOT = re.compile(r"profit\s+rates?|^(?:profit\s+)?rates?\b|per annum|^profit\b|rate sheet|^effective|^tenor\b|"
                        r"^(?:negotiated|all rates|minimum investment|please|profits on|note\b)|"
                        r"^deposit tiers|^[\w\s/-]{0,25}profit\s+(?:payment|payout|distribution|calculation)", re.I)
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "twelve": 12}
EFFECTIVE = re.compile(r"(?:w\.?\s?e\.?\s?f\.?|with effect from|effective(?: date)?(?: from)?)\s*:?\s*"
                       r"(\d{1,2}(?:st|nd|rd|th)?[- ./]?\s*[A-Za-z]{3,9}\.?,?[- ]\s*\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|"
                       r"\d{1,2}[-./]\d{1,2}[-./]\d{4})", re.I)
TENOR_ONLY = re.compile(r"^(?:for\s+)?(?:\d{1,2}\s*to\s*\d{1,2}\s*days|\d{1,2}(?:\.\d)?\s*[- ]?\s*(?:days?|months?|mths?|years?|yrs?)|"
                        r"first year|second year|third year)\b", re.I)
FREQ_ONLY = re.compile(r"^(?:-|monthly|quarterly|half[- ]yearly|semi[- ]annual(?:ly)?|yearly|annually|six[- ]monthly|"
                       r"maturity|at maturity|\(?p\.?\s?a\.?\)?)?$", re.I)
URDU = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]+")
MONTH_COL = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- ](\d{2,4})\b")
_MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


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


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _recent_months(d: date, n: int = 3) -> list[tuple[int, int]]:
    """(year, month) for this month and the n-1 before it, newest first: a new sheet may not be up yet."""
    out, y, m = [], d.year, d.month
    for _ in range(n):
        out.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def _monthly(fmt: str, n: int = 3):
    """URL pattern with {Month} (June), {Mon} (Jun), {mm} (06) and {yyyy} filled in for recent months."""
    return lambda d: [fmt.format(Month=MONTHS[m - 1], Mon=MONTHS[m - 1][:3], mm=f"{m:02d}", yyyy=y)
                      for y, m in _recent_months(d, n)]


BANKS = [
    # column: which percentage on a product line is the one an individual saver gets today
    #   "last"  - sheets with (previous, current) or (simple, effective) columns
    #   "first" - Bank AL Habib: (balance up to Rs 10 million, above Rs 10 million)
    #   "month" - monthly history tables: the newest month, worked out from the header's month order
    dict(key="hbl", provider="HBL", shariah=0, column="last",
         patterns=_quarter_hbl,
         direct=["https://www.hbl.com/assets/documents/Indicative_and_Annualized_Rates_on_Deposits_w.e_.f_._01_.07.2026_to_30_.09.2026_-_Rate_Sheet_.pdf"]),
    dict(key="meezan", provider="Meezan Bank", shariah=1, column="month",
         # its sheet prints the Aamdan Certificate tenors ("5.5 Yrs") before the product's own label
         rename=[(r"^(?:.*\()?(\d+(?:\.\d)?) Yrs( - Senior)?\)?$", r"Meezan Aamdan Certificate (MAC) \1 years\2")],
         patterns=lambda d: [f"https://www.meezanbank.com/wp-content/themes/mbl/downloads/historical-profit-rates/HistPR-{d.year}.pdf",
                             f"https://www.meezanbank.com/wp-content/themes/mbl/downloads/historical-profit-rates/HistPR-{d.year - 1}.pdf"],
         direct=[]),
    dict(key="bahl", provider="Bank AL Habib", shariah=0, column="first",
         patterns=None, direct=["https://www.bankalhabib.com/files/documents/deposit-rate-sheet.pdf"]),
    dict(key="habibmetro", provider="HabibMetro", shariah=0, column="last",
         wp=("https://www.habibmetro.com", "Profit Rate Sheet"),
         patterns=lambda d: [f"https://www.habibmetro.com/habibmetro/{d.year}/{d.month:02d}/Profit-Rate-Sheet-Website-01.{d.month:02d}.{d.year}.pdf"],
         direct=["https://www.habibmetro.com/habibmetro/2026/09/Profit-Rate-Sheet-Website-01.09.2026.pdf"]),
    dict(key="abl_islamic", provider="Allied Bank (Islamic)", shariah=1, column="month",
         wp=("https://www.abl.com", "Profit Rates for Islamic Banking"),
         patterns=None,
         direct=["https://www.abl.com/wp-content/uploads/2026/11/10-Profit-Rates-for-Islamic-Banking-October-2026.pdf"]),
    # month history tables, newest month last ("Jan 01,2026-Jan 31,2026 ... Effective from Nov 01,2026")
    # (individual, non-individual) on savings; (simple, effective) on maturity certificates: the first figure
    dict(key="ubl", provider="UBL", shariah=0, column="first",
         # maturity certificates pay the effective annualised rate (UBL's note 3): the second figure there
         header_columns=[(r"COD\) at Maturity Option", "last")],
         rename=[(r"^Certificate of Deposit \(COD\) at Maturity Option", "UBL Certificate of Deposit, profit at maturity"),
                 (r"^Certificate of Deposit \(COD\) at Monthly Profit", "UBL Certificate of Deposit, monthly profit")],
         patterns=_monthly("https://www.ubldigital.com/portals/0/Pdf/Projected-Rate-Sheet-{Month}-{yyyy}.pdf"),
         direct=["https://www.ubldigital.com/portals/0/Pdf/Projected-Rate-Sheet-July-2026.pdf"]),
    # savings: three periods, the newest last; term deposits: (simple, effective) for the earlier period, then
    # for the current one: the last figure is today's effective rate
    dict(key="mcb", provider="MCB Bank", shariah=0, column="last", payouts="maturity_monthly",
         sections=[(r"^Products \(PKR Term Deposits\) Range Rs\. 100,000", "MCB Term Deposit (Rs 100,000 to 499,999)", None),
                   (r"^Products \(PKR Term Deposits\) Range Rs\. 500,000", "MCB Term Deposit (Rs 500,000 and above)", None),
                   (r"FOREIGN CURRENCY ACCOUNTS", None, None)],
         patterns=_monthly("https://www.mcb.com.pk/assets/documents/14-Provisional-Rates-A4-{Mon}.pdf"),
         direct=["https://www.mcb.com.pk/assets/documents/14-Provisional-Rates-A4-Nov.pdf"]),
    # "Profit Rate (Half Yearly)  Effective Annual Rate": the first figure is the stated rate
    dict(key="nbp", provider="National Bank (NBP)", shariah=0, column="first",
         # profit paid only at maturity: the effective annual rate (second figure) is the honest comparison
         sections=[(r"^NBP Plus Term Deposit Certificate", "NBP Plus Term Deposit Certificate (profit at maturity)", 1)],
         index=("https://nbp.com.pk/IndicativeProfitRates/index.aspx", r"indicative.*profit.*rates.*\.pdf"),
         patterns=None,
         direct=["https://nbp.com.pk/IndicativeProfitRates/files%5CIndicative-Profit-Rates-W.e.f%2001-08-2026.pdf"]),
    # two tables side by side on each page (read as halves); savings: (individuals, non-individuals);
    # term deposits: (monthly, maturity), smallest balance tier on the left
    dict(key="alfalah", provider="Bank Alfalah", shariah=0, column="first", split_columns=True,
         sections=[(r"^Alfalah Term Deposits$", "Alfalah Term Deposit (profit at maturity)", "last"),
                   (r"^Alfa Term Deposits \(Digital\)", "Alfa Digital Term Deposit, app only (profit at maturity)", "last"),
                   (r"^Alfalah Floating Term Deposits", None, None)],
         index=("https://bankalfalah.com/personal-banking/rate-sheet/", r"deposit(?:%20| )rate(?:%20| )sheet"),
         patterns=None,
         direct=["https://prodbaf.blob.core.windows.net/data/BAFL%20-%20Deposit%20Rate%20Sheet%20-%203rd%20November%202026.pdf"]),
    # a grid: one column per term (1 month ... 5 years), one row per payout; first block = smallest balances
    dict(key="js", provider="JS Bank", shariah=0, column="first", grid="JS Term Deposit",
         sections=[(r"^For Institutional/Corporate Customers", None, None),
                   (r"^For Individual Customers", "JS Savings Accounts (PLS, Asaan, Her, digital)", None)],
         wp=("https://www.jsbl.com", "LCY Rack Rates"),
         patterns=None,
         direct=["https://www.jsbl.com/wp-content/uploads/2023/01/LCY-Rack-Rates-01-Sep-26.pdf"]),
    # a web page with tables; term deposits list (monthly, quarterly, six-monthly, yearly, at maturity)
    dict(key="soneri", provider="Soneri Bank", shariah=0, column="first",
         sections=[(r"^Term Deposits\s*[–-]", "Soneri Term Deposit (profit at maturity)", "last"),
                   (r"^Soneri Sarmaya Account", None, None)],
         patterns=None, direct=["https://soneribank.com/personal/news-update/rate-sheets/pak-rupee"]),
    dict(key="bok", provider="Bank of Khyber", shariah=0, column="last",
         # Khyber Friendly Deposit: a 5-year deposit whose rate steps up each year
         rename=[(r"^(5 Years Khyber Friendly Deposit Scheme \(KFD\) for [^()]+) \((\d+) Year\)$", r"\1 (rate in year \2)")],
         patterns=_monthly("https://www.bok.com.pk/sites/default/files/downloads/pdf/"
                           "Profit%20Rates%20%28{Month}%20{yyyy}%29.pdf", n=6),
         direct=["https://www.bok.com.pk/sites/default/files/downloads/pdf/Profit%20Rates%20%28May%202026%29.pdf"]),
    # two-year history, newest month first (month and year are on separate lines, so the order is fixed here)
    dict(key="bahl_islamic", provider="Bank AL Habib (Islamic)", shariah=1, column="first",
         patterns=_monthly("https://islamic.bankalhabib.com/files/download/documents/Historical_Profit_Rates_{Month}_{yyyy}.pdf"),
         direct=["https://islamic.bankalhabib.com/files/download/documents/Historical_Profit_Rates_July_2026.pdf"]),
]

GRID_TENOR = re.compile(r"(?:up\s*to\s*)?\d{1,2}\s*(?:months?|mths?|years?|yrs?|days?)\b", re.I)
GRID_FREQ = re.compile(r"maturity|monthly|quarterly|semi[- ]?annual|half[- ]?year|six[- ]?month|annual|yearly", re.I)
GRID_KEEP = ("maturity", "monthly")  # one row for profit at maturity and one for monthly profit per term


def sheet_text(content: bytes, html: str, text: str, bank: dict) -> str:
    if bank.get("split_columns") and content[:4] == b"%PDF":
        from .base import pdf_halves
        return pdf_halves(content)
    return html_lines(html) if html else text


def html_lines(html: str) -> str:
    """A web page's tables as text lines: one line per table row, with bare numbers marked as percentages
    (rate tables on web pages often print 10.00 under a "% p.a." header)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    out = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        cells = [c for c in cells if not re.fullmatch(r"(?:profit\s+)?rates?\s*\(?%\s*p\.?\s*a\.?\)?", c, re.I)]
        cells = [f"{c}%" if re.fullmatch(r"\d{1,2}\.\d{1,2}", c) else c for c in cells if c]
        if cells:
            out.append(" ".join(cells))
    return "\n".join(out)


def _month_order(lines: list[str]) -> str | None:
    """'newest_first' or 'newest_last' from a header like 'Oct-26 Sep-26 ...' or 'Jan-26 Feb-26 ... Nov-26'."""
    for line in lines:
        ms = MONTH_COL.findall(line)
        if len(ms) >= 3:
            def key(m):
                y = int(m[1]) % 100
                return y * 12 + _MON[m[0][:3].title()]
            return "newest_first" if key(ms[0]) > key(ms[-1]) else "newest_last"
    return None


def _clean(name: str) -> str:
    name = URDU.sub(" ", name).replace("—", " ").replace("’", "'")
    # a serial number in front of a product ("1 PLS Savings Account", "3- Asaan Saving Account"), not a term ("3 Months")
    name = re.sub(r"^\s*\d{1,2}(?:\s*[-.)]\s*|\s+)(?!(?:days?|months?|mths?|years?|yrs?|to|mn|m|million|k|lacs?|lakhs?|bn)\b)(?=[A-Za-z])", "", name, flags=re.I)
    name = re.sub(r"^\s*\d{1,2}\s+(?=\d{1,2}\s*(?:to\s*\d{1,2}\s*)?(?:days?|months?|mths?|years?|yrs?)\b)", "", name, flags=re.I)  # MCB "1 1 Month"
    name = re.sub(r"\b(" + "|".join(WORD_NUM) + r")\s+(months?|years?)\b",
                  lambda m: f"{WORD_NUM[m.group(1).lower()]} {m.group(2)}", name, flags=re.I)
    name = re.sub(r"\bYear\s+(\d{1,2})\b(?!\s*(?:years?|months?))", r"\1 Year", name, flags=re.I)  # NBP/BOK "Year 3"
    # payout words are dropped when they are a column label ("... Monthly 10.00%"), kept inside a name ("Monthly Munafa")
    freq = (r"(?:Monthly|Quarterly|Half[- ]Yearly|Six[- ]Monthly|Semi[- ]Annual(?:ly)?|Annually|Yearly|At Maturity|Maturity|"
            r"Monthly Basis)")
    name = re.sub(rf"(?:^|\s){freq}(?=\s*(?:$|[|:•–-]|{freq}\b))", " ", name, flags=re.I)
    name = re.sub(r"\(?\s*profit\s+(?:frequency|payment)\b[^)]*\)?", " ", name, flags=re.I)  # "(Profit Frequency - Monthly)"
    name = re.sub(r"\s*\([^()]{30,}\)", " ", name)  # long explanations in brackets
    name = re.sub(r"\(\s*p\.?\s?a\.?\s*\)", " ", name, flags=re.I)
    name = re.sub(r"\(\s*\)|[|:•–*]+", " ", name)
    name = re.sub(r"\s+Rate$", "", re.sub(r"\s+", " ", name).strip(" -"))
    return name


def _amounts(s: str) -> list[float]:
    """Rupee amounts in a label: 10,000,000 / 10 Mn / 10 million / 2.5 Million / 500K."""
    out = []
    for m in re.finditer(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(mn|million|m\b|k\b|bn|billion)?", s, re.I):
        v = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        v *= {"mn": 1e6, "million": 1e6, "m": 1e6, "k": 1e3, "bn": 1e9, "billion": 1e9}.get(unit, 1)
        if v >= 1000:
            out.append(v)
    return out


def _big_tier(label: str) -> bool:
    """A balance tier that starts at Rs 10 million or more (individuals up to Rs 10 million get the minimum rate)."""
    a = _amounts(label)
    return bool(a) and min(a) >= 10e6 and not re.search(r"up\s*to|upto|less than|below|till", label, re.I)


def _tier_label(label: str) -> str:
    label = re.sub(r"for (?:monthly |daily )?(?:average )?(?:deposit )?balances?\s*", "balance ", label, flags=re.I)
    label = re.sub(r"(?:rs\.?|pkr)?\s*(\d{2,3}(?:,\d{3}){2,})(?:/-)?",  # 10,000,000 and up, as "Rs 10 million"
                   lambda m: f" Rs {float(m.group(1).replace(',', '')) / 1e6:g} million", label, flags=re.I)
    return re.sub(r"\s+", " ", label.replace("upto", "up to").replace("Upto", "Up to")).strip()


def _short(header: str) -> str:
    """'A Account / B Account / C Account /' -> 'A Account' (one name per product row)."""
    if "/" in header and len(header) > 55:
        return header.split("/")[0].strip()
    return header


def effective_date(text: str) -> str | None:
    from .base import parse_date
    m = EFFECTIVE.search(text)
    if not m:
        return None
    raw = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", m.group(1))
    return parse_date(raw)


def _pick(vals: list[float], column) -> float:
    if isinstance(column, int):
        return vals[column] if len(vals) > column else vals[-1]
    return vals[0] if column == "first" else vals[-1]


def parse_sheet(text: str, bank: dict, url: str) -> list[dict]:
    out, seen = [], set()
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.splitlines()]
    base_column = bank.get("column", "last")
    if base_column == "month":
        base_column = "first" if _month_order(lines) == "newest_first" else "last"
    as_of = effective_date(text)
    sections = [(re.compile(rx, re.I), name, col) for rx, name, col in bank.get("sections", [])]
    header_columns = [(re.compile(rx, re.I), col) for rx, col in bank.get("header_columns", [])]
    header, tenor, skip, grid, column, header_i = None, None, False, None, base_column, -9

    def emit(name: str, rate: float):
        for rx, repl in bank.get("rename", []):
            name = re.sub(rx, repl, name)
        if not name or len(name) > 120 or not INCLUDE.search(name) or EXCLUDE.search(name) or _big_tier(name):
            return
        if not (3 <= rate <= 20) or name.lower() in seen:
            return
        seen.add(name.lower())
        out.append(_row(bank, name, rate, url, as_of))

    for i, line in enumerate(lines):
        if line == "<<column>>":
            header, tenor, skip, grid, column = None, None, False, None, base_column
            continue
        vals = [float(v) for v in PCT.findall(line)]
        if not vals:
            hit = next(((n, c) for rx, n, c in sections if rx.search(line)), None)
            if hit:
                # a heading this bank's settings name: start that product (or switch rows off when name is None)
                header, tenor, grid, header_i = hit[0], None, None, i
                skip = hit[0] is None
                column = hit[1] or base_column
                continue
        if bank.get("grid") and not vals:
            tenors = GRID_TENOR.findall(line)
            if len(tenors) >= 3:
                grid = [re.sub(r"\s+", " ", t).strip() for t in tenors]
                continue
        if grid and vals and not skip:
            label = re.sub(r"\s+", " ", URDU.sub(" ", line[: PCT.search(line).start()])).strip()
            if GRID_FREQ.search(label) and len(label) < 45:
                kept = next((k for k in GRID_KEEP if k in label.lower()), None)
                # rows list fewer figures when a payout does not apply to short terms: right-align them
                for t, v in zip(grid[len(grid) - len(vals):], vals) if kept and len(vals) <= len(grid) else ():
                    emit(f"{bank['grid']} {t} ({'profit at maturity' if kept == 'maturity' else 'monthly profit'})", v)
                continue
        if not vals:
            # a section header (product name) or a tenor label above a block of rates; a section for foreign
            # currency, institutions or balances above Rs 10 million switches rows off until the next section
            core = _clean(line)
            if line.startswith("*"):
                continue  # a footnote
            joins = core and header and not skip and i == header_i + 1 and len(header) + len(core) < 120 and (
                JOIN_NEXT.match(core) or re.search(r"(?:\b(?:at|of|for|and|term)|[&/])$", header, re.I))
            if core.lower() in GENERIC and not joins:
                skip = False  # a page title like "LOCAL CURRENCY ACCOUNTS" ends a foreign-currency section
                continue
            if TENOR_ONLY.match(core) and len(core) < 25:
                tenor = core
            elif core and header and not skip and i == header_i + 1 and header.endswith("/"):
                header_i = i  # more names in an "A / B / C /" list that runs onto this line: the first name is used
            elif joins:
                header, header_i = f"{header} {core}", i  # a product name printed over two lines
            elif core and len(core) <= 120 and SECTION_SKIP.search(core):
                skip, header, tenor = True, None, None
            elif core and len(core) <= 90 and INCLUDE.search(core) and core.lower() not in GENERIC \
                    and not HEADER_NOT.search(core):
                header, tenor, skip, header_i, column = core, None, False, i, base_column
            continue
        if skip or any(re.search(r"exceeding", nxt, re.I) and not PCT.search(nxt) for nxt in lines[i + 1:i + 3]) \
                or re.match(r"^\(?\s*non\s*[-–]?\s*mdr\s*\)?$", lines[i + 1] if i + 1 < len(lines) else "", re.I):
            continue  # e.g. HabibMetro's "... exceeding PKR 10 Mn" note on the line after the rate
        raw_before = URDU.sub(" ", line[: PCT.search(line).start()])
        if column == "first" and re.search(r"(?:^|\s)[-–—]\s*$", raw_before):
            continue  # the first column (individuals) is empty for this row: "... - 8.00%"
        before = _clean(raw_before)
        rate = _pick(vals, next((c for rx, c in header_columns if header and rx.search(header)), column))
        tm = TENOR_ONLY.match(before)
        tenor_label = bool(tm) and (not before[tm.end():].strip() or FREQ_ONLY.match(before[tm.end():].strip()))
        if (tm and not tenor_label and not header) or (tm and not tenor_label and INCLUDE.search(before[tm.end():])):
            emit(before, rate)  # "3 Months TDR 6.25%": the term is part of the product's own name
        elif tenor_label or (TIER.match(before) and header):
            if not header:
                continue
            # "1 Year 10.75%" or "Up to Rs. 250,000/- 10.00%" under a product header
            label = before if not FREQ_ONLY.match(before) else (tenor or "")
            if _big_tier(label):
                continue
            label = _tier_label(label) if not tenor_label else label
            emit(f"{_short(header)} ({label})" if label else _short(header), rate)
        elif header and (FREQ_ONLY.match(before) or (tenor and before.lower() == header.lower())):
            # a payout row in a term block; some sheets repeat the product name on one of these rows
            freq = re.search(r"maturity|monthly|quarterly|semi|half|six|yearly|annual", raw_before, re.I)
            f = freq.group(0).lower() if freq else None
            if f and tenor and bank.get("payouts") == "maturity_monthly" and f not in ("maturity", "monthly"):
                continue  # a bank that lists every payout for every term: keep maturity and monthly only
            how = {"maturity": "profit at maturity", "monthly": "monthly profit", "quarterly": "quarterly profit",
                   "yearly": "yearly profit", "annual": "yearly profit"}.get(f, "half-yearly profit") if f else None
            label = ", ".join(x for x in (tenor, how if tenor else None) if x)
            emit(f"{_short(header)} ({label})" if label else _short(header), rate)
        else:
            # a product on one line ("PLS Savings Account 10.00%"): it also heads any tier lines that follow
            bad = EXCLUDE.search(before) or HEADER_NOT.search(before) or _big_tier(before)
            header, tenor, header_i = (None if bad else before), None, i
            emit(_short(before), rate)
    return out


def _row(bank: dict, name: str, rate: float, url: str, as_of: str | None = None) -> dict:
    t = TENURE.search(name)
    tenure = None
    if t:
        n = float(t.group(1))
        unit = t.group(2).lower()
        tenure = max(1, int(round(n * (12 if unit.startswith("y") else (1 / 30 if unit.startswith("d") else 1)))))
    elif re.search(r"first year|second year|third year", name, re.I):
        tenure = 12
    is_term = bool(tenure) or bool(re.search(r"term|certificate|tdr|fixed deposit|deposit scheme|munafa scheme",
                                             name, re.I))
    return dict(
        id=f"bank_{bank['key']}:{slug(name)}", provider=bank["provider"], name=name,
        category="bank_term" if is_term else "bank_savings", shariah=bank["shariah"],
        rate=rate, rate_kind="expected" if bank["shariah"] else "fixed",
        tenure_months=tenure if is_term else 0,
        payout=None, tax_key="bank_profit",
        notes=("Islamic (Mudarabah) rate declared for the latest month; it changes monthly."
               if bank["shariah"] else "Indicative rate from the bank's published sheet")
              + (" (balance up to Rs 10 million)." if bank["key"] == "bahl" else "."),
        source_url=url, as_of=as_of)


def candidates(fetcher: Fetcher, bank: dict) -> list[str]:
    urls = []
    if bank.get("wp"):
        try:
            site, q = bank["wp"]
            urls += [m["url"] for m in wp_media(fetcher, site, search=q, per_page=10)
                     if m["url"].lower().endswith(".pdf")][:2]
        except ScrapeError:
            pass
    if bank.get("index"):
        page, rx = bank["index"]
        try:
            links = fetcher.get(page).links
            urls += [u for u, t in links if re.search(rx, u, re.I) or (re.search(rx, t, re.I) and ".pdf" in u.lower())][:2]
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
            rows = parse_sheet(sheet_text(f.content, f.html, f.text, bank), bank, url)
            if len(rows) >= 2:
                return rows
            errs.append(f"{url}: only {len(rows)} products read")
        except Refused as e:
            raise Refused(f"{bank['provider']}: {e}") from e
        except ScrapeError as e:
            errs.append(str(e))
    raise ScrapeError(f"{bank['provider']}: " + " | ".join(errs[-3:]))


def scrape(fetcher: Fetcher) -> dict:
    out, errors, keep, untouched = [], [], [], []
    for bank in BANKS:
        try:
            out += scrape_bank(fetcher, bank)
        except Refused as e:
            # the bank blocks scripts: its rows (perhaps imported by hand from its sheet) stay as they are
            errors.append(f"{e} (skipped; its rows are kept as they are; you can import its sheet by hand)")
            untouched.append(bank["key"])
        except ScrapeError as e:
            errors.append(str(e) + " (its earlier rows are kept, marked old)")
            keep.append(bank["key"])
    if not out:
        if untouched and not keep:
            raise Refused("; ".join(errors))
        raise ScrapeError("no bank sheet could be read; " + "; ".join(errors))
    return {"options": out, "errors": errors, "keep_prefixes": [f"bank_{k}:" for k in keep],
            "untouched_prefixes": [f"bank_{k}:" for k in untouched]}


def from_file(key: str, path: str) -> dict:
    """One bank's rate sheet saved by hand (PDF or web page), for banks that block scripts (HBL).
    Only that bank's rows change; every other bank is left as it is."""
    from pathlib import Path
    from .base import pdf_text
    bank = next((b for b in BANKS if b["key"] == key), None)
    if not bank:
        raise ScrapeError(f"unknown bank '{key}'; known: {', '.join(b['key'] for b in BANKS)}")
    content = Path(path).read_bytes()
    if content[:4] == b"%PDF":
        text = sheet_text(content, "", pdf_text(content), bank)
    else:
        raw = content.decode("utf-8", "replace")
        text = html_lines(raw) if "<t" in raw.lower() else raw  # a saved page, or plain text copied from the sheet
    url = (bank.get("direct") or [""])[0] or "imported file"
    rows = parse_sheet(text, bank, url)
    if len(rows) < 2:
        raise ScrapeError(f"{bank['provider']}: only {len(rows)} products read from {Path(path).name}; "
                          f"is it the bank's PKR deposit rate sheet?")
    for r in rows:
        r["notes"] = r["notes"] + " Imported by hand from the bank's sheet."
    return {"options": rows, "errors": [],
            "untouched_prefixes": [f"bank_{b['key']}:" for b in BANKS if b["key"] != key]}