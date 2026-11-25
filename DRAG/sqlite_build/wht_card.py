"""Read FBR's Withholding Income Tax Rate Card from its spans (positions), not from flowing text.

The card is a six-column table: Section | Ancillary Information-A | -B | ATL Rates | Non-ATL Rates | Reference for Rates.
Columns are found from the header spans' x positions on each page. A new table row starts where the Reference column
starts a new reference ("Division...", "Section...", "Part-II...", "C.1 ..."): every rate row of the card cites one.
The Section column is read as its own stream: a line starting with a section number opens a section, other lines
continue its title (titles run over several rows, e.g. "151B. Certain payments by life insurance companies ...").
Lines above the first row start of a page continue the last row of the previous page. "ENDNOTES" ends the table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HEADERS = {"Section": "section", "Ancillary Information-A": "info_a", "Ancillary Information-B": "info_b",
           "ATL Rates": "atl", "Non-ATL Rates": "non_atl", "Reference for Rates": "reference"}
REF_START = re.compile(r"^(Division|Section\s|Part-|C\.\s?1\b)")
SECTION_START = re.compile(r"^(\d{2,3}[A-Z]{0,2}(?:\([A-Z0-9]+\))?)\.?(?:\s+(.*))?$")
TOP_MARGIN = 120.0          # below the column headers (y 98-107)
BOTTOM = 530.0              # the disclaimer starts at y 533
SLOP = 1.5                  # spans of one table line differ by < 1 point in y0


@dataclass
class Row:
    pdf_page: int
    y0: float
    cells: dict[str, list[tuple[int, float, float, str]]] = field(default_factory=dict)  # col -> (page, y, x, text)
    section: str = ""
    section_title: str = ""
    endnotes: list[int] = field(default_factory=list)   # superscript endnote marks in the row
    inherited: str = ""                                  # set when Information A/B were taken from the row above

    def text(self, col: str) -> str:
        parts = sorted(self.cells.get(col, []))
        return re.sub(r"\s+", " ", " ".join(t for *_, t in parts)).strip()


def column_edges(spans: list[dict]) -> list[tuple[float, str]]:
    """Left edge of each column on a page: halfway between the previous header's end and this header's start,
    lowered to the left-most body span that clearly belongs to the column (body text starts left of its header)."""
    heads = sorted((s["x0"], HEADERS[s["text"].strip()]) for s in spans if s["text"].strip() in HEADERS and s["y0"] < TOP_MARGIN)
    if [c for _, c in heads] != list(HEADERS.values()):
        raise ValueError(f"column headers not found in order: {heads}")
    # body text starts a few points left of its header (e.g. info_a body 117.8 vs header 120.8; ATL 439.9 vs 463.9):
    # put each boundary in the gap just left of the header, at 85% of the way from the previous header
    edges = [(0.0, heads[0][1])]
    for (px, _), (x, col) in zip(heads, heads[1:]):
        edges.append((px + 0.85 * (x - px) - 20.0, col))
    return edges


def column_of(x0: float, edges: list[tuple[float, str]]) -> str:
    col = edges[0][1]
    for edge, name in edges:
        if x0 >= edge:
            col = name
    return col


def parse(spans: list[dict]) -> tuple[list[Row], list[tuple[int, int, str]], list[str]]:
    """Spans (dicts with pdf_page, x0, y0, text, size, flags) -> rows, endnotes [(no, page, text)], problems."""
    rows: list[Row] = []
    problems: list[str] = []
    endnotes: list[tuple[int, int, str]] = []
    sections: list[tuple[int, float, str, list[str]]] = []      # (page, y, number, title lines)
    in_endnotes = False
    for page in sorted({s["pdf_page"] for s in spans}):
        ps = [s for s in spans if s["pdf_page"] == page]
        try:
            edges = column_edges(ps)
        except ValueError as exc:
            problems.append(f"p{page}: {exc}")
            continue
        body = sorted((s for s in ps if TOP_MARGIN <= s["y0"] < BOTTOM and s["text"].strip()), key=lambda s: (s["y0"], s["x0"]))
        if in_endnotes:
            body_end = body
            body = []
        else:
            cut = next((s["y0"] for s in body if s["text"].strip() == "ENDNOTES"), None)
            body_end = [s for s in body if cut is not None and s["y0"] > cut]
            body = [s for s in body if cut is None or s["y0"] < cut]
            in_endnotes = cut is not None
        if body_end:
            endnotes.extend(read_endnotes(page, body_end))
        starts = sorted({round(s["y0"], 1) for s in body if column_of(s["x0"], edges) == "reference" and REF_START.match(s["text"].strip())})
        merged: list[float] = []
        for y in starts:
            if not merged or y - merged[-1] > SLOP:
                merged.append(y)
        page_rows = [Row(page, y) for y in merged]
        for s in body:
            col = column_of(s["x0"], edges)
            t = s["text"].strip()
            if s.get("flags", 0) & 1 and t.isdigit():          # superscript endnote mark (1, 2, 3 in the card)
                owner = next((r for r in reversed(page_rows) if s["y0"] >= r.y0 - SLOP), rows[-1] if rows else None)
                if owner is not None:
                    owner.endnotes.append(int(t))
                continue
            if col == "section":
                m = SECTION_START.match(t)
                if m:
                    sections.append((page, s["y0"], m.group(1), [m.group(2) or ""]))
                elif sections:
                    sections[-1][3].append(t)
                else:
                    problems.append(f"p{page} y{s['y0']}: section text before any section: {t!r}")
                continue
            owner = None
            for r in page_rows:
                if s["y0"] >= r.y0 - SLOP:
                    owner = r
            if owner is None:
                owner = rows[-1] if rows else None
                if owner is None:
                    problems.append(f"p{page} y{s['y0']}: text before the first row: {t!r}")
                    continue
            owner.cells.setdefault(col, []).append((page, s["y0"], s["x0"], t))
        rows.extend(page_rows)
    merge_sub_rows(rows)
    # each row belongs to the last section opened at or above its start (sections run on across pages)
    for r in rows:
        sec = None
        for sp, sy, num, title in sections:
            if (sp, sy) <= (r.pdf_page, r.y0 + SLOP):
                sec = (num, " ".join(x for x in title if x).strip())
        if sec is None:
            problems.append(f"p{r.pdf_page} y{r.y0}: row before any section")
        else:
            r.section, r.section_title = sec
    return rows, endnotes, problems


def merge_sub_rows(rows: list[Row]) -> None:
    """A row with no Information-A and no ATL rate (e.g. 151B '15.00% (for Non-Resident Person)') is a sub-row of
    the row above: the Information lines inside it are the end of the row above's cell (a multi-line cell crosses
    the sub-row's start), and the sub-row has the same Information A/B as the row above."""
    for prev, r in zip(rows, rows[1:]):
        if r.cells.get("info_a") or r.cells.get("atl") or not r.cells.get("non_atl"):
            continue
        for col in ("info_a", "info_b"):
            prev.cells.setdefault(col, []).extend(r.cells.pop(col, []))
        r.inherited = "info_a, info_b from the row above (sub-row with a Non-ATL rate only)"


def read_endnotes(page: int, spans: list[dict]) -> list[tuple[int, int, str]]:
    """Endnotes start with a small superscript number at the left margin; the following lines continue it."""
    notes: list[tuple[int, int, str]] = []
    for s in sorted(spans, key=lambda s: (s["y0"], s["x0"])):
        t = s["text"].strip()
        if s["size"] < 8 and t.isdigit() and s["x0"] < 45:
            notes.append((int(t), page, ""))
        elif notes:
            no, pg, text = notes[-1]
            notes[-1] = (no, pg, (text + " " + t).strip())
    return notes


# ------------------------------------------------------------------------------------------- cell values

AMOUNT = r"(\d{1,3}(?:,\d{3})+|\d+)"


def money(s: str) -> int:
    return int(s.replace(",", ""))


def bracket(info: str) -> tuple[int | None, int | None]:
    """'Where taxable income exceeds Rs. 600,000 but does not exceed Rs. 1,200,000' -> (600000, 1200000)."""
    lo = re.search(r"exceeds Rs\.?\s*" + AMOUNT, info)
    hi = re.search(r"does not exceed Rs\.?\s*" + AMOUNT, info)
    return (money(lo.group(1)) if lo else (0 if hi else None)), (money(hi.group(1)) if hi else None)


def rate(cell: str) -> tuple[float | None, int | None, int | None]:
    """A rate cell -> (percent, fixed amount, amount it applies over). None where the cell is not of these forms:
    '1.00%', 'Rs. 0%', 'Nil', '1% of the amount exceeding Rs. 600,000',
    'Rs. 116,000 + 20.00% of the amount exceeding Rs. 2,200,000'."""
    c = re.sub(r"\s+", " ", cell).strip()
    if c in ("Nil", "Rs. 0", "Rs. 0%", "0%"):
        return 0.0, 0, 0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)%", c)
    if m:
        return float(m.group(1)), 0, 0
    m = re.fullmatch(r"(?:Rs\.?\s*" + AMOUNT + r"\s*\+\s*)?(\d+(?:\.\d+)?)% of the amount exceeding Rs\.?\s*" + AMOUNT, c)
    if m:
        return float(m.group(2)), money(m.group(1)) if m.group(1) else 0, money(m.group(3))
    return None, None, None


ROMAN = r"[IVXLl]+[A-Z]{0,3}"    # 'l': the card prints "Division-Xl" for XI (236CB)


def reference_prov_id(ref: str) -> str | None:
    """'Division-IA, Part-III of First Schedule ...' -> ITO/sch1/pIII/divIA; 'Section 231AB' -> ITO/s231AB."""
    m = re.search(r"Division[- ](" + ROMAN + r"),? (?:of )?Part[- ](" + ROMAN + r")\b", ref)
    if m:
        return f"ITO/sch1/p{m.group(2).replace('l', 'I')}/div{m.group(1).replace('l', 'I')}"
    m = re.match(r"Part[- ](" + ROMAN + r") of (?:the )?First Schedule", ref)       # "Part-II of First Schedule" (s.148)
    if m:
        return f"ITO/sch1/p{m.group(1).replace('l', 'I')}"
    m = re.match(r"Section (\d{1,3}[A-Z]{0,3})", ref)
    if m:
        return f"ITO/s{m.group(1)}"
    return None


def section_prov_id(section: str) -> str:
    """'149(IA)' -> ITO/s149 (the bracket is the card's own sub-heading); '151B' -> ITO/s151B."""
    return "ITO/s" + re.match(r"\d{1,3}[A-Z]{0,2}", section).group(0)


def inserted_by(amendments: list[tuple[str, str, str]], prov_id: str) -> str | None:
    """The Finance Act item that inserts prov_id as new text: ITO/s151B <- '151B. Certain payments ...';
    ITO/sch1/pIII/divIC <- 'Division IC ...' inserted into Part III. amendments: (amend_id, target_prov_id, new_text)
    of action 'inserted'."""
    m = re.fullmatch(r"ITO/s(\w+)", prov_id)
    if m:
        pat, part = re.compile(r"^\W*" + re.escape(m.group(1)) + r"\.\s"), None
    else:
        m = re.fullmatch(r"ITO/sch1/p(\w+)/div(\w+)", prov_id)
        if not m:
            return None
        pat, part = re.compile(r"^\W*Division\s+" + re.escape(m.group(2)) + r"\b"), f"ITO/sch1/p{m.group(1)}"
    for amend_id, target, text in amendments:
        if text and pat.match(text) and (part is None or (target or "").startswith(part)):
            return amend_id
    return None
