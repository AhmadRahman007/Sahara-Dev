"""Stage 2 logic for the Income Tax Ordinance: lines, zones, structure, footnotes and checks.

Pure functions, no database: 02_parse_sections.py feeds them the spans stored by stage 1, and the tests feed
them small synthetic documents. Nothing here guesses silently: every rejected candidate, gap or mismatch is
returned as an Issue.

Pipeline:
  1. build_page_lines   spans -> visual lines. A superscript number becomes a marker token {{fn:N}}.
  2. classify_page      each line -> header | page_number | footnote | body (footnotes = small-font block
                        at the bottom of the page that starts with a marker, or continues one from the
                        previous page).
  3. parse_footnotes    footnote lines -> Footnote(page, marker, text), continuations joined across pages.
  4. parse_structure    body lines -> chapters, parts, sections (longest increasing sequence of candidate
                        headings), subsections, schedules and schedule parts. Every body line gets one owner.
  5. checks             gaps vs omission footnotes, running header vs chapter, footnote reconciliation,
                        brackets, outliers, golden headings, reviewed inventory.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

# ----------------------------------------------------------------------------------------------- basics

TOKEN = re.compile(r"\{\{fn:(\d+)\}\}")
SUPERSCRIPT_FLAG = 1
BOLD_FLAG = 16

ORDINALS = ["FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH", "TENTH",
            "ELEVENTH", "TWELFTH", "THIRTEENTH", "FOURTEENTH", "FIFTEENTH"]

# Structural headings, matched on plain text (marker tokens and square brackets removed).
# "CHAPTER III" (Ordinance) and "CHAPTER - I" (Rules)
CHAPTER_RE = re.compile(r"^CHAPTER\s*[-–—]?\s*([IVXL]+[A-Z]?)\s*$")
PART_RE = re.compile(r"^PART[\s-]+([IVXL]+[A-Z]{0,2})\s*$")
# A schedule heading is a short upper-case line of its own ("THE FIRST SCHEDULE"); running text that mentions
# "the First Schedule" must not match.
SCHEDULE_RE = re.compile(r"^(?:THE\s+)?(" + "|".join(ORDINALS) + r")\s+SCHEDULE\s*(?:\(.*\))?\s*$")
# "Division I", "Division IIA", optionally with its title on the same line. Running text that starts a line with
# "Division II of Part I ..." does not match (the word after the number must start with a capital).
DIVISION_RE = re.compile(r"^(?i:Division)\s+([IVXL]+[A-Z]{0,2})\s*\.?\s*(?:[\[(]?([A-Z][^.]{0,150}?)[\])]?)?\s*$")
SECTION_RE = re.compile(r"^(\d{1,3}[A-Z]{0,3})\.\s*(?=[A-Z“\"‘'(])(.*)$")
# "227D.- Automated impersonal tax regime.-" (p445): a dash right after the number's full stop
SECTION_DASH_RE = re.compile(r"^(\d{1,3}[A-Z]{0,3})\.\s*[-–—]\s*(?=[A-Z“\"‘'(])(.*)$")
# "(4AB) Subject to this Ordinance, a surcharge shall be payable ..." (p34): a section printed like a sub-section,
# with no title; a section only if a footnote on the same page says so ("Section (4AB) inserted by the Finance Act, 2024")
BRACKETED_SECTION_RE = re.compile(r"^\((\d{1,3}[A-Z]{1,3})\)\s+(?=[A-Z])(.*)$")
FOOTNOTE_DECLARES_SECTION = re.compile(r"\bSection\s+\(?(\d{1,3}[A-Z]{1,3})\)?\s+(?:inserted|added|substituted)\b")
# A section title ends with ".—", ". —", ".-", or a dash on its own. The PDF prints the dash as an em dash (—),
# en dash (–), horizontal bar (―) or box-drawing line (─). A hyphen inside a word ("low-cost") is not an end.
# Some titles end with a full stop straight before "(1)" ("... (NADRA). (1) The ...").
DASHES = "—–―─"
TITLE_END = re.compile(r"[.:]\s*[" + DASHES + r"]+|:\s*-+|\.\s*-+(?=\s|\(|\[|\{|$)|\s*[—―─]|\.\s+(?=\(1\)\s)")
SUBSECTION_RE = re.compile(r"^\((\d{1,2}[A-Z]{0,2})\)(?=\s|\S)")
# Running page header, e.g. "Chapter III – Tax on Taxable Income____" or "First Schedule – Part I ____".
HEADER_RE = re.compile(r"^(Chapter\s+([IVXL]+[A-Z]?)\b|(" + "|".join(o.title() for o in ORDINALS) + r")\s+Schedule\b)", re.I)
# Rules: "CHAPTER - II  DETERMINATION OF INCOME ...", "CHAPTER – VIA ...", "PART-IX  FIRST SCHEDULE"
RULES_HEADER_RE = re.compile(r"^(CHAPTER\s*[-–—]\s*([IVXL]+[A-Z]?)\b|PART\s*-\s*([IVXL]+)\s+(" + "|".join(ORDINALS) + r")\s+SCHEDULE\b)")
# Rules: a schedule part announced together with its schedule, "PART-IX OF THE FIRST SCHEDULE"
RULES_SCHEDULE_PART_RE = re.compile(r"^PART\s*-?\s*([IVXL]+[A-Z]?)\s+OF\s+THE\s+(" + "|".join(ORDINALS) + r")\s+SCHEDULE\s*$")
# Rules: "CHAPTER - I", and "Chapter XIIIA" printed in mixed case (p260, added by SRO 1117(I)/2023)
RULES_CHAPTER_RE = re.compile(r"^(?i:CHAPTER)\s*[-–—]?\s*([IVXL]+[A-Z]?)\s*$")
# Rules: the same in mixed case, "Part-III of the First Schedule" (pp.407, 409); accepted only in bold and only
# inside the schedules, so a rule's text mentioning "Part III of the First Schedule" can never end the rules
RULES_SCHEDULE_PART_MIXED_RE = re.compile(r"^Part\s*-?\s*([IVXL]+[A-Z]?)\s+of\s+the\s+(" + "|".join(o.title() for o in ORDINALS)
                                          + r")\s+Schedule\s*$")
# Rules: a part with its title on the same line, "PART-II : INCOME FROM BUSINESS"
RULES_PART_RE = re.compile(r"^PART[\s-]+([IVXL]+[A-Z]{0,2})\s*(?:[:–—-]\s*([A-Z].*))?$")


@dataclass(frozen=True)
class Profile:
    """What differs between documents. The Ordinance profile reproduces the signed stage-2 behaviour exactly."""
    unit: str                    # "section" | "rule": the word footnotes use when they say a provision was omitted
    header_re: re.Pattern
    header_band: float           # running header must end above this fraction of the page height
    part_re: re.Pattern
    schedule_part_re: re.Pattern | None
    front_until_numbered: bool = False   # pages before the first page with an arabic printed number are front
                                         # matter (cover, table of contents): not parsed as law
    header_cluster: bool = False         # the header may be several lines side by side: "FURNISHING OF ... /
                                         # CHAPTER - XI / DOCUMENTS; FORMS ..." (Rules pp.189, 271)
    chapter_re: re.Pattern | None = None  # None: CHAPTER_RE
    untitled_bold_ok: bool = False       # a bold "30. In particular, ..." line with no title is a rule heading
    detached_markers: bool = False       # footnote markers printed apart from their "[": a tiny "1" on its own
                                         # line above "[13J. ..." (p27), or "1 [78K. ..." on one line (p245)


PROFILES = {
    "ITO": Profile("section", HEADER_RE, 0.12, PART_RE, None),
    "ITR": Profile("rule", RULES_HEADER_RE, 0.16, RULES_PART_RE, RULES_SCHEDULE_PART_RE, front_until_numbered=True,
                   header_cluster=True, chapter_re=RULES_CHAPTER_RE, untitled_bold_ok=True, detached_markers=True),
}


def profile_for(prefix: str) -> Profile:
    return PROFILES.get(prefix, PROFILES["ITO"])

NUM = r"[“”\"‘’']?(\d{1,3}[A-Z]{0,3})[“”\"‘’']?"
def _omitted_units_re(unit: str) -> re.Pattern:
    """'Section 17 omitted', 'Sections 184 to 190 omitted' (or 'Rule 7 omitted' for the Rules)."""
    w = unit[0]
    return re.compile(
        r"(?:^|[.;:]\s+|\d\s+|\bEarlier\s+|\bThe\s+)[" + w.upper() + w + r"]" + unit[1:] + r"s?\s+" + NUM
        + r"(?:\s*(to|and|,)\s*" + NUM + r")?" + r"\s*(?:,?\s*(?:were|was|have been|has been)\s+)?omitted")


OMITTED_SECTIONS_RE = _omitted_units_re("section")
OMITTED_RULES_RE = _omitted_units_re("rule")
# Rules: 'Omitted “rule 46” due to substitution ...' (verb first)
OMITTED_RULE_VERB_FIRST_RE = re.compile(r"\bOmitted\s+[“\"]?rules?\s+" + NUM, re.I)
# Rules: 'Part III omitted by SRO 641(I)/2005' (the rule numbers of the omitted Part are not stated)
OMITTED_PART_RE = re.compile(r"\bPart\s*-?\s*([IVXL]+)\s+(?:was\s+|has\s+been\s+)?omitted\b", re.I)
# "“Division VI” omitted by the Finance Act, 2013", "Division VIB Omitted ...", "Division VI and VIA omitted ...",
# "Divisions XXIV and XXV omitted ...", "Divisions VI to VIII omitted ..." (any case)
_DIV = r"[“\"]?([IVXL]+[A-Z]{0,2})\b[”\"]?"
OMITTED_DIVISION_RE = re.compile(r"\bDivisions?\s+" + _DIV + r"((?:\s*(?:,|and|&|to)\s*" + _DIV.replace("(", "(?:", 1) + r")*)"
                                 r"\s+(?:of\s+Part\s*-?\s*[IVXL]+\s+)?(?:was\s+|were\s+|has\s+been\s+|have\s+been\s+)?omitted", re.I)


def omitted_division_numbers(text: str) -> set[int]:
    """Roman numbers of the Divisions a footnote says were omitted ("VI and VIA" -> {6}; "VI to VIII" -> {6, 7, 8})."""
    out = set()
    for m in OMITTED_DIVISION_RE.finditer(text):
        first = division_key(m.group(1).upper())[0]
        out.add(first)
        rest = m.group(2) or ""
        names = re.findall(r"([IVXL]+[A-Z]{0,2})\b", rest.upper())
        for name in names:
            out.add(division_key(name)[0])
        if re.search(r"\bto\b", rest, re.I) and names:
            out |= set(range(first, division_key(names[-1])[0] + 1))
    return out


# "Omitted by the Finance Act, 2014. ... The omitted section 4A read as follows"
OMITTED_READ_RE = re.compile(r"\bThe\s+omitted\s+section\s+[“\"]?(\d{1,3}[A-Z]{0,3})\b", re.I)
OMITTED_READ_RULE_RE = re.compile(r"\bThe\s+omitted\s+rule\s+[“\"]?(\d{1,3}[A-Z]{0,3})\b", re.I)
OMITTED_SUBRULE_RE = re.compile(r"\bSub-?\s?rules?\s+\((\d{1,2}[A-Z]{0,2})\)(?:\s*(?:to|and|,)\s*\((\d{1,2}[A-Z]{0,2})\))?[^.]{0,40}?omitted", re.I)
OMITTED_SUBSECTION_RE = re.compile(r"\bSub-?\s?sections?\s+\((\d{1,2}[A-Z]{0,2})\)(?:\s*(?:to|and|,)\s*\((\d{1,2}[A-Z]{0,2})\))?[^.]{0,40}?omitted", re.I)
ACTION_RE = re.compile(r"\b(inserted|substituted|omitted|added|renumbered|re-numbered)\b", re.I)
BY_RE = re.compile(r"\b(?:by|through|vide)\s+(?:the\s+)?("
                   r"Finance\s*(?:\([^)]*\)\s*)?(?:Supplementary\s*)?(?:Act|Ordinance)\s*,?\s*\d{4}"
                   r"|Tax\s+Laws\s*\([^)]*\)\s*(?:Act|Ordinance)\s*,?\s*\d{4}"
                   r"|S\.?\s*R\.?\s*O\.?\s*No\.?\s*[\w()]+/\d{4}|S\.?\s*R\.?\s*O\.?\s*[\w()]+/\d{4}"
                   r"|Ordinance\s+No\.?\s*[\w]+\s+of\s+\d{4}|Act\s+No\.?\s*[\w]+\s+of\s+\d{4})", re.I)


def plain(text: str) -> str:
    """Text without marker tokens and square brackets, whitespace collapsed: used only for matching."""
    return re.sub(r"\s+", " ", TOKEN.sub("", text).replace("[", " ").replace("]", " ")).strip()


def clean(text: str) -> str:
    """Display text: marker tokens removed, brackets kept as printed."""
    return TOKEN.sub("", text)


def nat_key(label: str) -> tuple[int, str]:
    m = re.fullmatch(r"(\d+)([A-Z]*)", label)
    return (int(m.group(1)), m.group(2)) if m else (10**6, label)


def roman(n: int) -> str:
    out = ""
    for v, r in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + r, n - v
    return out


def roman_to_int(r: str) -> int:
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    r = re.sub(r"[^IVXLC]", "", r.upper())
    total = 0
    for i, c in enumerate(r):
        v = vals[c]
        total += -v if i + 1 < len(r) and vals[r[i + 1]] > v else v
    return total


@dataclass
class Line:
    page: int
    idx: int                       # position on the page, top to bottom
    text: str                      # with {{fn:N}} marker tokens
    y0: float = 0.0
    y1: float = 0.0
    x0: float = 0.0
    size: float | None = None      # dominant font size of the non-superscript text
    bold: bool = False
    zone: str = "body"             # body | header | page_number | footnote
    owner: str | None = None       # prov_id of the provision the line belongs to
    inferred_markers: int = 0      # markers recognised by size and position rather than the superscript flag


@dataclass
class Issue:
    severity: str                  # ERROR | WARN | INFO (scope-dependent ones are upgraded later)
    code: str
    message: str
    page: int | None = None
    object_id: str | None = None
    scoped: bool = False           # True: ERROR inside the salaried scope, WARN outside it


@dataclass
class Footnote:
    page: int
    marker: str
    text: str = ""
    end_page: int | None = None
    prov_id: str | None = None

    @property
    def action(self):
        m = ACTION_RE.search(self.text)
        return m.group(1).lower().replace("re-numbered", "renumbered") if m else None

    @property
    def by_instrument(self):
        m = BY_RE.search(self.text)
        return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


@dataclass
class Provision:
    prov_id: str
    kind: str
    number: str
    sort_key: str
    parent_id: str | None
    heading: str | None
    start_line: int                # index into the global body-line list
    end_line: int = -1
    lines: list = field(default_factory=list)
    status: str = "in_force"
    parse_rule: str = ""

    @property
    def start_page(self):
        return self.lines[0].page if self.lines else None

    @property
    def end_page(self):
        return self.lines[-1].page if self.lines else None

    @property
    def text_marked(self):
        return "\n".join(l.text for l in self.lines)

    @property
    def text(self):
        return clean(self.text_marked)


# ----------------------------------------------------------------------------------------------- 1. lines

def build_page_lines(page: int, spans: list[dict]) -> list[Line]:
    """Group a page's spans into visual lines.

    PyMuPDF can put a label like "(a)" and its text, or a raised footnote marker and the word after it, into
    different blocks. Lines are therefore clustered by vertical overlap: two pieces are on the same visual
    line when they overlap by at least half the height of the smaller one. Superscript pieces never widen a
    line, so a marker cannot pull two lines together.
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for s in spans:
        groups[(s["block_no"], s["line_no"])].append(s)
    pieces = []
    for spans_ in groups.values():
        normal = [s for s in spans_ if not (s["flags"] & SUPERSCRIPT_FLAG)] or spans_
        pieces.append({"spans": spans_, "y0": min(s["y0"] for s in normal), "y1": max(s["y1"] for s in normal),
                       "sup_only": all(s["flags"] & SUPERSCRIPT_FLAG for s in spans_)})
    pieces.sort(key=lambda p: (p["y0"], min(s["x0"] for s in p["spans"])))

    clusters: list[dict] = []
    for p in pieces:
        best, best_ratio = None, 0.0
        for c in clusters[-6:]:
            overlap = min(p["y1"], c["y1"]) - max(p["y0"], c["y0"])
            h = min(p["y1"] - p["y0"], c["y1"] - c["y0"]) or 1.0
            ratio = overlap / h
            if ratio > best_ratio:
                best, best_ratio = c, ratio
        if best is not None and best_ratio >= 0.5:
            best["spans"].extend(p["spans"])
            if not p["sup_only"]:
                best["y0"], best["y1"] = min(best["y0"], p["y0"]), max(best["y1"], p["y1"])
        else:
            clusters.append({"spans": list(p["spans"]), "y0": p["y0"], "y1": p["y1"]})

    lines = []
    for c in sorted(clusters, key=lambda c: c["y0"]):
        spans_ = sorted(c["spans"], key=lambda s: s["x0"])
        text, prev, inferred = "", None, 0
        for k, s in enumerate(spans_):
            t = s["text"]
            if re.fullmatch(r"\s*\d{1,3}\s*", t):
                nxt = spans_[k + 1] if k + 1 < len(spans_) else None
                if s["flags"] & SUPERSCRIPT_FLAG:
                    t = "{{fn:%s}}" % t.strip()
                elif nxt is not None and is_raised_small(s, nxt):
                    # MuPDF only flags superscript relative to earlier text on the line, so a marker that
                    # STARTS a line ("2[ ]", "3[(1A)") comes through unflagged: smaller and raised instead.
                    t = "{{fn:%s}}" % t.strip()
                    inferred += 1
            if prev is not None and text and not text.endswith(" ") and not t.startswith(" "):
                gap = s["x0"] - prev["x1"]
                if gap > 0.15 * max(prev["size"], 1.0) and not t.startswith("{{fn:") and not text.endswith("]") or (
                        t.startswith("{{fn:") and gap > 0.5 * max(prev["size"], 1.0)):
                    text += " "
            text += t
            prev = s
        normal = [s for s in spans_ if not (s["flags"] & SUPERSCRIPT_FLAG)]
        weights = Counter()
        for s in normal:
            weights[round(s["size"], 1)] += len(s["text"].strip())
        size = weights.most_common(1)[0][0] if weights else None
        first = next((s for s in spans_ if s["text"].strip() and not (s["flags"] & SUPERSCRIPT_FLAG)), None)
        lines.append(Line(page=page, idx=len(lines), text=text.rstrip(), y0=c["y0"], y1=c["y1"],
                          x0=min(s["x0"] for s in spans_), size=size,
                          bold=bool(first and first["flags"] & BOLD_FLAG), inferred_markers=inferred))
    return lines


def is_raised_small(s: dict, nxt: dict) -> bool:
    """A bare number directly before the next text, at least 8% smaller and with its bottom 1pt higher."""
    return (nxt["x0"] - s["x1"] < 2.0 and s["size"] <= 0.92 * nxt["size"] and s["y1"] <= nxt["y1"] - 1.0
            and nxt["text"].strip() != "")


def body_font_size(all_lines: list[Line]) -> float | None:
    weights = Counter()
    for l in all_lines:
        if l.size:
            weights[l.size] += len(clean(l.text).strip())
    return weights.most_common(1)[0][0] if weights else None


# ----------------------------------------------------------------------------------------------- 2. zones

# A body marker sits on the square bracket of the text it marks ("{{fn:1}}[...]"); a footnote number does not.
# Do NOT require a space after the number: a superscript number usually touches the first word of its footnote,
# so PyMuPDF gives "{{fn:1}}Inserted by ..." (requiring the space broke hundreds of pages in run 4).
FOOTNOTE_START = re.compile(r"^\s*(?:\{\{fn:(\d+)\}\}(?!\s*\[)|(\d{1,2})(?=\s*$|\s+[\[A-Z“\"‘'(]))")


def classify_page(lines: list[Line], height: float, printed_page: str | None, body_size: float | None,
                  prev_page_had_footnotes: bool, profile: Profile | None = None) -> tuple[str | None, tuple[str, str]]:
    """Mark header, page_number and footnote lines in place.
    Returns the running-header text (if any) and the footnote-zone verdict (see find_footnote_zone)."""
    header_text = None
    content = [l for l in lines if l.text.strip()]
    # printed page number: the line that is exactly that number, at the very bottom or top
    profile = profile or PROFILES["ITO"]
    if printed_page:
        found = False
        for l in reversed(content):
            if plain(l.text) == printed_page and (l.y0 >= height * 0.85 or l.y1 <= height * 0.15):
                l.zone, found = "page_number", True
                break
        # Rules footer: "Income Tax Rules, 2002   38" — the bottom-most line, ending in the printed number
        if not found and content:
            last = content[-1]
            if last.y0 >= height * 0.80 and re.search(r"\s" + re.escape(printed_page) + r"$", plain(last.text)):
                last.zone = "page_number"
    # running header: first line in the top band that looks like "Chapter III – ..." / "First Schedule – ..."
    is_header = lambda l: (l.y1 <= height * profile.header_band and profile.header_re.match(plain(l.text))
                           and re.search(r"[–—_-]", l.text))
    if profile.header_cluster:
        # any line of the top band may carry "CHAPTER - XI"; the lines beside it (same few points) are its title
        top = [l for l in content if l.zone == "body" and l.y1 <= height * profile.header_band]
        hit = next((l for l in top if is_header(l)), None)
        if hit:
            group = [l for l in top if hit.y0 - 10 <= l.y0 <= hit.y1 + 10]
            for l in group:
                l.zone = "header"
            header_text = " ".join([plain(hit.text)] + [plain(l.text) for l in group if l is not hit])
    else:
        for l in content:
            if l.zone != "body":
                continue
            if is_header(l):
                l.zone, header_text = "header", plain(l.text)
            break
    if profile.detached_markers and body_size:
        reattach_markers([l for l in lines if l.zone == "body"], body_size)
    # footnotes (see find_footnote_zone)
    zone_verdict = ("none", "")
    if body_size:
        zone, verdict, detail = find_footnote_zone([l for l in lines if l.zone == "body"], body_size, prev_page_had_footnotes)
        for l in zone:
            l.zone = "footnote"
        zone_verdict = (verdict, detail)
    return header_text, zone_verdict


DETACHED_MARKER_INLINE = re.compile(r"^\s*(\d{1,2})\s+\[(?=\s*\d{1,3}[A-Z]{0,3}\.\s)")


def reattach_markers(body: list[Line], body_size: float) -> None:
    """Rules: give a footnote marker printed apart from its bracket back to the text it marks.
    - a line that is only a number, in type at least 3pt smaller than the body, directly above a line that opens
      with "[": the number is that line's marker (p27: "1" in 6.1pt above "[13J. Exchange of information.-");
      without this the footnote-zone method B takes the lone "1" for footnote number 1 and files the rule as a footnote
    - "1 [78K. Record keeping ..." (p245): a number, a space and "[" before a rule number on the same line."""
    rows = [l for l in body if l.text.strip()]
    for a, b in zip(rows, rows[1:]):
        t = a.text.strip()
        if re.fullmatch(r"\d{1,2}", t) and a.size is not None and a.size <= body_size - 3.0 \
                and b.text.lstrip().startswith("[") and 0 < b.y0 - a.y0 < 15:
            b.text = "{{fn:" + t + "}}" + b.text.lstrip()
            a.text = ""
            b.inferred_markers += 1
    for l in rows:
        m = DETACHED_MARKER_INLINE.match(l.text)
        if m:
            l.text = "{{fn:" + m.group(1) + "}}" + l.text[m.end(1):].lstrip()
            l.inferred_markers += 1


def zone_small_run(rows: list[Line], body_size: float, prev_page_had_footnotes: bool, minor_ok: bool = False) -> list[Line]:
    """Method A (runs 1-3): the run of footnote-size lines at the bottom of the page that starts with a footnote
    number, or continues the previous page's footnote. Fails when the block ends in a body-size line.
    minor_ok: also let lines of at most three characters (a closing ” or ]”) belong to the run."""
    small_size = lambda l: l.size is not None and l.size <= body_size - 0.75
    small = (lambda l: small_size(l) or len(plain(l.text)) <= 3) if minor_ok else small_size
    k = len(rows)
    while k > 0 and small(rows[k - 1]):
        k -= 1
    tail = rows[k:]
    if not tail:
        return []
    starts = [i for i, l in enumerate(tail) if FOOTNOTE_START.match(l.text)]
    if starts and (starts[0] == 0 or (prev_page_had_footnotes and k > 0)):
        return tail
    if starts:
        return tail[starts[0]:]
    if prev_page_had_footnotes and k > 0:
        return tail
    return []


def zone_from_footnote_one(rows: list[Line], body_size: float, prev_page_had_footnotes: bool) -> tuple[list[Line], int | None, bool]:
    """Method B (run 4): from footnote number 1 (footnote-size type, below body text) to the bottom of the page,
    whatever the font, plus the footnote-size run just above it that continues the previous page's footnote.
    Returns the zone, the index of footnote 1 in rows, and whether footnote 1 was accepted below a body made only
    of empty-bracket placeholders ("1[ ] 2[ ]"; group A pages)."""
    small = lambda l: l.size is not None and l.size <= body_size - 0.75
    minor = lambda l: len(plain(l.text)) <= 3
    start, seen_body, placeholders_only = None, False, True
    for i, l in enumerate(rows):
        m = FOOTNOTE_START.match(l.text)
        # footnote 1 below body text; or (group A pages) below a body that is only empty-bracket placeholders
        # such as "1[ ] 2[ ]" for omitted provisions, with the rest of the page footnotes quoting the old text
        if m and (m.group(1) or m.group(2)) == "1" and (seen_body or (placeholders_only and i > 0)):
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            if small(l) or (nxt is not None and small(nxt)):
                start = i
                break
        if not small(l) and not minor(l):
            seen_body = True
        if plain(l.text) != "":
            placeholders_only = False
    end = start if start is not None else len(rows)
    zone = rows[start:] if start is not None else []
    via_placeholders = start is not None and not seen_body
    if prev_page_had_footnotes:
        k = end
        while k > 0 and (small(rows[k - 1]) or minor(rows[k - 1])):
            k -= 1
        if k > 0 and any(small(r) for r in rows[k:end]):
            zone = rows[k:end] + zone
    return zone, start, via_placeholders


def find_footnote_zone(body: list[Line], body_size: float, prev_page_had_footnotes: bool) -> tuple[list[Line], str, str]:
    """Both methods; returns (zone, verdict, detail). verdict:
      agree     A and B give the same lines
      extended  B = A plus lines ABOVE A's block, all at or below footnote 1: the block contains body-size lines
                (a quoted table row, the closing ]”) that cut method A short. B is used.
      only_B    A found nothing and B found a block starting at footnote 1: same cause, the block ENDS in a
                body-size line. B is used.
      disagree  anything else. Method A (the run-3 result) is used and the page is reported.
    """
    rows = [l for l in body if l.text.strip()]
    a = zone_small_run(rows, body_size, prev_page_had_footnotes)
    b, start, via_placeholders = zone_from_footnote_one(rows, body_size, prev_page_had_footnotes)
    # compare only lines that carry text: a line that is empty once markers and brackets are removed (a blank
    # line, "[ ]", a lone marker) cannot make the two methods disagree about where footnote text is
    has_text = lambda l: plain(l.text) != ""
    ida, idb = {id(l) for l in a if has_text(l)}, {id(l) for l in b if has_text(l)}
    all_a, all_b = {id(l) for l in a}, {id(l) for l in b}
    blank_diff = len({id(l) for l in a + b if not has_text(l)} & (all_a ^ all_b))
    note = f"; {blank_diff} line(s) without text differ" if blank_diff else ""
    if via_placeholders:
        note += "; footnote 1 accepted below a body of empty-bracket placeholders only"
    if ida == idb:
        return a, "agree", note.lstrip("; ")
    pos = {id(l): i for i, l in enumerate(rows)}
    if start is not None and ida < idb:
        extra = [l for l in b if id(l) not in ida and has_text(l)]
        first_a = min((pos[id(l)] for l in a if has_text(l)), default=len(rows))
        if all(start <= pos[id(l)] < first_a for l in extra):
            if not ida:
                return b, "only_B", f"block from footnote 1 ({len(b)} lines) ends in a body-size line{note}"
            return b, "extended", f"{len(extra)} line(s) above the small-font run belong to footnote block from footnote 1{note}"
    # p498: the page ends with the closing ” of an old table quoted from the page before, printed in body size;
    # method A stops on that one character. If A allowed such lines and then equals B, that is the only difference.
    a2 = zone_small_run(rows, body_size, prev_page_had_footnotes, minor_ok=True)
    if {id(l) for l in a2 if has_text(l)} == idb and idb:
        return b, "extended", (f"method A stopped at a body-size line of at most 3 characters (a closing ” or ]”); "
                               f"with that line allowed it equals method B ({len(idb)} text lines){note}")
    only_a = [plain(l.text)[:50] for l in a if id(l) not in idb and has_text(l)]
    only_b = [plain(l.text)[:50] for l in b if id(l) not in ida and has_text(l)]
    # lines the methods disagree on, all above footnote 1 (or on a page with no footnote 1), on a page whose
    # previous page had footnotes: the disagreement is only about how much continued footnote text there is
    differing = [pos[id(l)] for l in a + b if has_text(l) and ((id(l) in ida) != (id(l) in idb))]
    # the page's own footnotes begin at its first footnote number found by either method
    numbered = [pos[id(l)] for l in a + b if FOOTNOTE_START.match(l.text)]
    boundary = min(numbered) if numbered else len(rows)
    if prev_page_had_footnotes and differing and all(p < boundary for p in differing):
        return a, "disagree_continuation", (f"only the text continued from the previous page's footnote differs; method A "
                                            f"{len(ida)} text lines, method B {len(idb)}; only in A: {only_a[:2]}; "
                                            f"only in B: {only_b[:2]}{note}")
    return a, "disagree", (f"method A {len(ida)} text lines, method B {len(idb)} text lines; only in A: {only_a[:2]}; "
                           f"only in B: {only_b[:2]}{note}")


# ----------------------------------------------------------------------------------------------- 3. footnotes

FOOTNOTE_MARGIN_TOLERANCE = 4.0   # points: a real footnote number sits at the left edge of the footnote block
# a footnote whose number the strict rule misses: indented ("            4 Sub-paragraph (ii) substituted by the Finance
# Act, 2025", ITO p525) or with a stray bracket ("2[ Division XIV substituted through finance Act, 2019", ITO p547).
# Accepted only as the NEXT number of the page, only if the page's body carries that marker, and only if the line
# itself says what a footnote says: "... substituted / inserted / omitted / added by|through ... Finance ..."
FOOTNOTE_START_LOOSE = re.compile(r"^\s*(?:\{\{fn:(\d+)\}\}|(\d{1,2}))\s*\[?\s*(?=\S)")
FOOTNOTE_WORDING = re.compile(r"\b(?:substituted|inserted|omitted|added)\s+(?:by|through|vide)\b.{0,30}?\bfinance\b", re.I)


def parse_footnotes(lines_by_page: dict[int, list[Line]]) -> tuple[list[Footnote], list[Issue], dict]:
    """Footnote-zone lines -> footnotes.

    Footnote numbers restart at 1 on every page and run 1, 2, 3 ... A line opens a new footnote only if
      - it starts with the NEXT number in that sequence (a skip of one or two is allowed, with a WARN), and
      - its number sits at the left edge of the page's footnote block (within FOOTNOTE_MARGIN_TOLERANCE).
    Everything else is text of the footnote above it. This matters because many footnotes quote the OLD text
    they replaced, including old slab tables with their own row numbers ("1.", "2.") and the old text's own
    footnote markers: those stay inside the footnote as history and never open footnotes of their own.
    Lines before footnote 1 continue the last footnote of the previous page.
    """
    notes: list[Footnote] = []
    issues: list[Issue] = []
    stats = Counter()
    last: Footnote | None = None
    for page in sorted(lines_by_page):
        zone = [l for l in lines_by_page[page] if l.zone == "footnote" and l.text.strip()]
        if not zone:
            continue
        body_marks = {int(x) for l in lines_by_page[page] if l.zone == "body" for x in TOKEN.findall(l.text)}
        # the column of the footnote numbers: the left-most line that LOOKS like a footnote start
        # (quoted table rows are indented further right; wrapped text can sit further left, so it is not used)
        starts = [l.x0 for l in zone if FOOTNOTE_START.match(l.text)]
        margin = min(starts) if starts else None
        expected, current, rejected_here = 1, None, 0
        for l in zone:
            m = FOOTNOTE_START.match(l.text)
            n = int(m.group(1) or m.group(2)) if m else None
            at_margin = margin is not None and abs(l.x0 - margin) <= FOOTNOTE_MARGIN_TOLERANCE
            if n is None or not at_margin:
                lm = FOOTNOTE_START_LOOSE.match(l.text)
                ln = int(lm.group(1) or lm.group(2)) if lm else None
                if ln == expected and ln in body_marks and FOOTNOTE_WORDING.search(l.text[lm.end():][:120]):
                    issues.append(Issue("INFO", "footnote_start_recovered",
                                        f"footnote {ln} accepted although {'indented' if n is not None else 'printed with a bracket'}: "
                                        f"{plain(l.text)[:70]!r}", page, object_id=f"p{page}/fn{ln}"))
                    m, n, at_margin = lm, ln, True
                    stats["footnote_starts_recovered"] += 1
            if n is not None and at_margin and expected <= n <= expected + 2:
                if n > expected:
                    issues.append(Issue("WARN", "footnote_number_skipped",
                                        f"footnote {n} follows footnote {expected - 1}; footnote(s) {list(range(expected, n))} not found",
                                        page, object_id=f"p{page}/fn{expected}", scoped=True))
                current = Footnote(page=page, marker=str(n), text=clean(l.text[m.end():]).strip())
                notes.append(current)
                last, expected = current, n + 1
                stats["footnote_starts_accepted"] += 1
                continue
            if n is not None:
                rejected_here += 1
                stats["footnote_start_candidates_kept_as_text"] += 1
            elif re.match(r"^\s*\{\{fn:\d+\}\}\s*\[", l.text):
                # the quoted old text's own marker ("{{fn:4}}[(4) ..."): text of this footnote, never a footnote
                # number (until run 3 these were counted under footnote_numbers_kept_as_text)
                stats["quoted_marker_lines_in_footnotes"] += 1
            target = current or last
            if target is None:
                issues.append(Issue("WARN", "orphan_footnote_text", f"footnote-zone text with no footnote: {l.text[:80]!r}", page))
                continue
            target.text = (target.text + "\n" + clean(l.text).strip()).strip()
            if current is None:
                target.end_page = page
                stats["footnote_continuation_lines"] += 1
        if rejected_here:
            issues.append(Issue("INFO", "footnote_numbers_kept_as_text",
                                f"{rejected_here} numbered line(s) in the footnote block were out of sequence or indented "
                                f"(quoted tables or quoted old text) and kept inside the footnote above them", page))
    for n in notes:
        if not n.text:
            issues.append(Issue("WARN", "empty_footnote", f"footnote {n.marker} has no text", n.page, object_id=f"p{n.page}/fn{n.marker}"))
    return notes, issues, dict(stats)


# ----------------------------------------------------------------------------------------------- 4. structure

@dataclass
class Candidate:
    line_no: int
    label: str
    title: str
    bold: bool
    title_lines: int


RULES_LOOSE_TITLE = re.compile(r"^([A-Z][^.:]{2,120}?)(?:\.\s*[-−–—]|:\s+[A-Z])")


def section_candidates(body: list[Line], start: int, end: int, untitled_bold_ok: bool = False,
                       weak: list | None = None, declared: dict | None = None) -> tuple[list[Candidate], list[Issue]]:
    """Lines in body[start:end] that look like 'N. Title.—'. A title may wrap onto two more lines.
    declared: {pdf_page: {labels}} of sections a footnote on that page says were inserted (for '(4AB) Subject to ...')."""
    cands, issues = [], []
    for i in range(start, end):
        p = plain(body[i].text)
        if untitled_bold_ok:
            # Rules: "[19D]. Application ..." (bracket closed before the full stop) reads "19D . Application"
            p = re.sub(r"^(\d{1,3}[A-Z]{0,3}) \.", r"\1.", p)
        if declared and (b := BRACKETED_SECTION_RE.match(p)) and b.group(1) in declared.get(body[i].page, ()):
            cands.append(Candidate(i, b.group(1), "", body[i].bold, 1))
            issues.append(Issue("INFO", "section_declared_by_footnote",
                                f"'({b.group(1)}) {b.group(2)[:50]}' is section {b.group(1)}: a footnote on this page says "
                                f"it was inserted", body[i].page, object_id=f"s{b.group(1)}"))
            continue
        m = SECTION_RE.match(p) or SECTION_DASH_RE.match(p)
        if not m:
            continue
        label, rest = m.group(1), m.group(2)
        joined, used = rest, 1
        t = TITLE_END.search(joined)
        while not t and used < 3 and i + used < end:
            joined += " " + plain(body[i + used].text)
            used += 1
            t = TITLE_END.search(joined)
        if not t and untitled_bold_ok and body[i].bold:
            # Rules: some rules have no title ("30. In particular, and without prejudice ..."); a bold numbered line
            # is still a heading candidate. The longest-increasing-sequence choice keeps stray numbered lines out.
            # a title the strict TITLE_END does not see: ".− " (minus sign), ".-The" (no space), "Received: The"
            loose = RULES_LOOSE_TITLE.match(rest)
            title = loose.group(1).strip() if loose else ""
            cands.append(Candidate(i, label, title, True, 1))
            issues.append(Issue("INFO", "untitled_heading_candidate",
                                f"'{p[:70]}': bold, numbered, " + (f"title '{title}'" if title else "no title"), body[i].page))
            continue
        if not t and weak is not None:
            weak.append(Candidate(i, label, "", False, 1))     # used only to fill a gap (see parse_structure)
        if not t:
            issues.append(Issue("INFO", "heading_shape_no_title_end",
                                f"'{p[:70]}' looks like a heading but no title end ('.—') within 3 lines", body[i].page))
            continue
        title = joined[:t.start()].strip().rstrip(".")
        if not title or len(title) > 200:
            issues.append(Issue("INFO", "heading_shape_bad_title", f"'{p[:70]}': title length {len(title)}", body[i].page))
            continue
        cands.append(Candidate(i, label, title, body[i].bold, used))
    return cands, issues


def division_key(label: str) -> tuple[int, str]:
    """IIA -> (2, 'A'), IVA -> (4, 'A'), VIIIC -> (8, 'C')."""
    m = re.match(r"([IVXL]+)(.*)", label)
    return (roman_to_int(m.group(1)), m.group(2)) if m else (10**6, label)


def best_increasing(cands: list[Candidate], key=nat_key) -> list[Candidate]:
    """Longest strictly increasing run of section numbers (bold headings count double).

    A stray line such as a numbered table row can only be accepted if it does not break the order of the
    real headings around it; anything not chosen is reported as a rejected candidate.
    """
    n = len(cands)
    if not n:
        return []
    w = [2 if c.bold else 1 for c in cands]
    best = w[:]
    prev = [-1] * n
    keys = [key(c.label) for c in cands]
    for i in range(n):
        for j in range(i):
            if keys[j] < keys[i] and best[j] + w[i] > best[i]:
                best[i], prev[i] = best[j] + w[i], j
    i = max(range(n), key=lambda k: best[k])
    out = []
    while i != -1:
        out.append(cands[i])
        i = prev[i]
    return out[::-1]


@dataclass
class ParseResult:
    provisions: list[Provision]
    body: list[Line]
    issues: list[Issue]
    rejected: list[Candidate]
    header_by_page: dict[int, str]


def _upper_title(body: list[Line], i: int, end: int, max_lines: int = 3, part_re: re.Pattern = PART_RE) -> tuple[str, int]:
    """Title lines right after a CHAPTER/PART heading: upper-case lines that are not headings themselves."""
    parts, used = [], 0
    while used < max_lines and i + 1 + used < end:
        t = plain(body[i + 1 + used].text)
        if (not t or CHAPTER_RE.match(t) or PART_RE.match(t) or part_re.match(t) or SECTION_RE.match(t) or SCHEDULE_RE.match(t)
                or RULES_SCHEDULE_PART_RE.match(t)):
            break
        letters = [c for c in t if c.isalpha()]
        if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.8:
            break
        parts.append(t)
        used += 1
    return " ".join(parts), used


def parse_structure(lines_by_page: dict[int, list[Line]], doc: str = "ITO", notes: list[Footnote] | None = None) -> ParseResult:
    body = [l for p in sorted(lines_by_page) for l in lines_by_page[p] if l.zone == "body" and l.text.strip()]
    issues: list[Issue] = []
    provs: list[Provision] = []
    prof = profile_for(doc)
    part_re = prof.part_re
    sp_re = prof.schedule_part_re
    chapter_re = prof.chapter_re or CHAPTER_RE

    def is_schedule_start(t: str) -> bool:
        return bool(SCHEDULE_RE.match(t) or (sp_re and sp_re.match(t)))

    # where the sections end: the first schedule heading
    sched_start = next((i for i, l in enumerate(body) if is_schedule_start(plain(l.text))), len(body))

    # ---- chapters and parts in the sections region
    heads = []  # (line_no, kind, number, title)
    for i in range(sched_start):
        p = plain(body[i].text)
        if m := chapter_re.match(p):
            title, _ = _upper_title(body, i, sched_start, part_re=part_re)
            nxt = plain(body[i + 1].text) if i + 1 < sched_start else ""
            if not title and not p.isupper() and body[i + 1].bold and nxt and len(nxt) < 100 and not SECTION_RE.match(nxt):
                title = nxt          # "Chapter XIIIA" / "Record of Beneficial Owners": a mixed-case title
            heads.append((i, "chapter", m.group(1), title))
        elif m := part_re.match(p):
            same_line = m.group(2) if m.re.groups >= 2 else None
            title = same_line.strip() if same_line else _upper_title(body, i, sched_start, part_re=part_re)[0]
            heads.append((i, "part", m.group(1), title))

    # ---- sections
    weak: list[Candidate] = [] if prof.untitled_bold_ok else None
    declared: dict[int, set[str]] = defaultdict(set)
    for f in notes:
        for m in FOOTNOTE_DECLARES_SECTION.finditer(f.text):
            declared[f.page].add(m.group(1))
    cands, cand_issues = section_candidates(body, 0, sched_start, prof.untitled_bold_ok, weak, declared)
    issues += cand_issues
    chosen = best_increasing(cands)
    chosen_ids = {id(c) for c in chosen}
    rejected = [c for c in cands if id(c) not in chosen_ids]
    # Rules: a plain (not bold) "6. For the purpose of this part, ..." is a rule only if it fills a gap exactly:
    # its number is missing between the two accepted headings around it, it sits at their left margin, and the
    # numbers it adds keep increasing (pdf p16: rules 6 and 7 of Part I, Salary)
    if weak:
        filled = []
        for a, b in zip(chosen, chosen[1:]):
            want = missing_between(a.label, b.label)
            margin = min(body[a.line_no].x0, body[b.line_no].x0) + 2.0
            last = a.label
            for w in weak:
                if a.line_no < w.line_no < b.line_no and w.label in want and body[w.line_no].x0 <= margin \
                        and nat_key(w.label) > nat_key(last):
                    filled.append(w)
                    last = w.label
                    issues.append(Issue("INFO", "untitled_rule_fills_gap",
                                        f"'{plain(body[w.line_no].text)[:70]}' accepted as rule {w.label} (between {a.label} and {b.label})",
                                        body[w.line_no].page, object_id=f"s{w.label}"))
        chosen = sorted(chosen + filled, key=lambda c: c.line_no)

    # ---- schedules and their parts
    sched_heads = []
    div_cands: dict[int, list[Candidate]] = defaultdict(list)   # per schedule part (keyed by its line number)
    current_part = None
    current_sched = None
    for i in range(sched_start, len(body)):
        p = plain(body[i].text)
        if m := SCHEDULE_RE.match(p):
            current_sched = str(ORDINALS.index(m.group(1).upper()) + 1)
            sched_heads.append((i, "schedule", current_sched, p))
            current_part = None
        elif sp_re and ((m := sp_re.match(p)) or (body[i].bold and (m := RULES_SCHEDULE_PART_MIXED_RE.match(p)))):
            # "PART-IX OF THE FIRST SCHEDULE": opens the schedule if it is not open yet, then the part
            number = str(ORDINALS.index(m.group(2).upper()) + 1)
            if number != current_sched:
                current_sched = number
                sched_heads.append((i, "schedule", number, f"THE {m.group(2).upper()} SCHEDULE"))
            title, _ = _upper_title(body, i, len(body))
            sched_heads.append((i, "schedule_part", m.group(1), title))
            current_part = i
        elif m := PART_RE.match(p):
            title, _ = _upper_title(body, i, len(body))
            sched_heads.append((i, "schedule_part", m.group(1), title))
            current_part = i
        elif (m := DIVISION_RE.match(p)) and current_part is not None:
            title = m.group(2) or ""
            if not title and i + 1 < len(body):
                nxt = plain(body[i + 1].text)
                if nxt and not nxt.startswith("(") and len(nxt) < 150 and not DIVISION_RE.match(nxt) and not PART_RE.match(nxt):
                    title = nxt.strip("[] ")
            div_cands[current_part].append(Candidate(i, m.group(1), title, body[i].bold, 1))
    for part_line, cands_ in div_cands.items():
        chosen_divs = best_increasing(cands_, key=division_key)
        ids = {id(c) for c in chosen_divs}
        for c in cands_:
            if id(c) in ids:
                sched_heads.append((c.line_no, "division", c.label, c.title))
            else:
                issues.append(Issue("WARN", "division_candidate_rejected",
                                    f"'{plain(body[c.line_no].text)[:70]}' looks like Division {c.label} but breaks the order",
                                    body[c.line_no].page, object_id=f"div{c.label}", scoped=True))
        omitted_divs = defaultdict(set)          # roman number -> pages of footnotes saying it was omitted
        for f in notes or []:
            for n_ in omitted_division_numbers(f.text):
                omitted_divs[n_].add(f.page)
        pairs = [(None, chosen_divs[0])] if chosen_divs else []
        pairs += list(zip(chosen_divs, chosen_divs[1:]))
        for a, b in pairs:
            na = division_key(a.label)[0] if a else 0
            nb = division_key(b.label)[0]
            page_a = body[a.line_no].page if a else body[b.line_no].page
            page_b = body[b.line_no].page
            for missing in range(na + 1, nb):
                near = [p for p in omitted_divs.get(missing, ()) if page_a - 1 <= p <= page_b + 1]
                label = f"Division {roman(missing)}"
                where = f"between Division {a.label} and Division {b.label}" if a else f"before Division {b.label}"
                if near:
                    issues.append(Issue("INFO", "division_gap_explained", f"{label} missing {where}; footnote on p{near[0]} says it was omitted",
                                        page_b, object_id=f"div{roman(missing)}"))
                else:
                    issues.append(Issue("WARN", "division_gap", f"{label} missing {where} and no nearby footnote says it was omitted",
                                        page_b, object_id=f"div{roman(missing)}", scoped=True))

    # ---- one ordered list of boundaries; each provision runs until the next boundary of its level or above
    events = [(i, k, n, t) for i, k, n, t in heads]
    events += [(c.line_no, "section", c.label, c.title) for c in chosen]
    events += sched_heads
    events.sort(key=lambda e: e[0])

    first = events[0][0] if events else len(body)
    if first > 0:
        provs.append(Provision(f"{doc}/front", "front_matter", "", "000", None, "Front matter and preamble", 0, parse_rule="before_first_heading"))
    chapter = part = schedule = sched_part = None
    seen_ids = Counter()

    def make(prov_id, kind, number, sort_key, parent, heading, line_no, rule):
        seen_ids[prov_id] += 1
        if seen_ids[prov_id] > 1:
            issues.append(Issue("ERROR", "duplicate_id", f"{prov_id} found {seen_ids[prov_id]} times",
                                body[line_no].page, object_id=prov_id, scoped=True))
            prov_id = f"{prov_id}~{seen_ids[prov_id]}"
        pr = Provision(prov_id, kind, number, sort_key, parent, heading, line_no, parse_rule=rule)
        provs.append(pr)
        return pr

    for i, kind, number, title in events:
        if kind == "chapter":
            chapter = make(f"{doc}/ch{number}", "chapter", number, f"ch{roman_to_int(number):03d}", None, title, i, "CHAPTER_RE")
            part = None
        elif kind == "part":
            parent = chapter.prov_id if chapter else None
            part = make(f"{parent or doc}/p{number}", "part", number, f"p{roman_to_int(number):03d}{number}", parent, title, i, "PART_RE")
        elif kind == "section":
            parent = (part or chapter).prov_id if (part or chapter) else None
            n, suf = nat_key(number)
            make(f"{doc}/s{number}", "section", number, f"{n:04d}{suf}", parent, title, i,
                           "SECTION_RE+bold" if body[i].bold else "SECTION_RE")
        elif kind == "schedule":
            schedule = make(f"{doc}/sch{number}", "schedule", number, f"sch{int(number):02d}", None, title, i, "SCHEDULE_RE")
            sched_part = None
        elif kind == "division":
            parent = (sched_part or schedule).prov_id if (sched_part or schedule) else None
            n, suf = division_key(number)
            make(f"{parent or doc}/div{number}", "division", number, f"div{n:03d}{suf}", parent, title, i, "DIVISION_RE")
        elif kind == "schedule_part":
            parent = schedule.prov_id if schedule else None
            sched_part = make(f"{parent or doc}/p{number}", "schedule_part", number, f"p{roman_to_int(number):03d}{number}", parent, title, i, "PART_RE")

    # ---- line ownership: each body line belongs to the last structural provision that starts at or before it
    starts = sorted((p.start_line, k, p) for k, p in enumerate(provs))
    k = 0
    current = None
    for i, l in enumerate(body):
        while k < len(starts) and starts[k][0] <= i:
            current = starts[k][2]
            k += 1
        if current is None:
            issues.append(Issue("ERROR", "unowned_line", f"body line with no provision: {l.text[:60]!r}", l.page, scoped=True))
            continue
        l.owner = current.prov_id
        current.lines.append(l)
    for p in provs:
        p.end_line = p.start_line + len(p.lines) - 1 if p.lines else p.start_line

    # ---- subsections inside each section
    # footnotes attached to each section (by the marker's line), to explain omitted subsections
    attach_footnotes(notes or [], body)
    omitted_by_sec: dict[str, set] = defaultdict(set)
    for f in notes or []:
        for m in (OMITTED_SUBRULE_RE if prof.unit == "rule" else OMITTED_SUBSECTION_RE).finditer(f.text):
            a, b = m.group(1), m.group(2)
            labels = {a}
            if b and a.isdigit() and b.isdigit():
                labels = {str(x) for x in range(int(a), int(b) + 1)}
            elif b:
                labels.add(b)
            omitted_by_sec[f.prov_id] |= labels
    subs = []
    for p in [p for p in provs if p.kind == "section"]:
        subs += split_subsections(p, issues, omitted_by_sec.get(p.prov_id))
    for p in [p for p in provs if p.kind == "division"]:
        subs += split_subsections(p, issues, omitted_by_sec.get(p.prov_id), kind="clause", tag="cl")
    provs += subs

    return ParseResult(provs, body, issues, rejected, {})


def split_subsections(sec: Provision, issues: list[Issue], omitted_subs: set[str] | None = None,
                      kind: str = "subsection", tag: str = "ss") -> list[Provision]:
    """Subsections '(1)', '(1A)', '(2)' at the start of a line, or '(1)' right after the section title.

    A '(n)' that is not the next number in order is treated as text that happens to start a line (e.g. a
    wrapped "... sub-section\n(1) of section 149"), and reported as INFO.
    """
    out: list[Provision] = []
    prev_key = None
    for j, l in enumerate(sec.lines):
        p = plain(l.text)
        label = None
        if j == 0:
            t = TITLE_END.search(p)
            if t and (m := SUBSECTION_RE.match(p[t.end():].strip())):
                label = m.group(1)
        elif m := SUBSECTION_RE.match(p):
            label = m.group(1)
        if not label:
            continue
        key = nat_key(label)
        ok = (prev_key is None and key[0] in (1, 2)) or (prev_key is not None and key > prev_key and key[0] <= prev_key[0] + 2)
        if not ok:
            issues.append(Issue("INFO", "subsection_candidate_rejected",
                                f"{sec.prov_id}: '({label})' at line start does not follow the order; kept as text", l.page,
                                object_id=sec.prov_id))
            continue
        missing = None
        if prev_key is not None and key[0] == prev_key[0] + 2 and not key[1]:
            missing = str(prev_key[0] + 1)
        elif prev_key is None and key[0] == 2:
            missing = "1"
        if missing is not None:
            if omitted_subs and missing in omitted_subs:
                issues.append(Issue("INFO", "subsection_gap_explained",
                                    f"{sec.prov_id}: ({missing}) absent; a footnote of this section says it was omitted", l.page,
                                    object_id=f"{sec.prov_id}/ss{missing}"))
            else:
                issues.append(Issue("WARN", "subsection_gap",
                                    f"{sec.prov_id}: ({missing}) not found before ({label}) and no footnote of the section says it was omitted",
                                    l.page, object_id=f"{sec.prov_id}/ss{missing}"))
        prev_key = key
        n, suf = key
        out.append(Provision(f"{sec.prov_id}/{tag}{label}", kind, label, f"{n:03d}{suf}", sec.prov_id, None,
                             sec.start_line + j, lines=[], parse_rule="SUBSECTION_RE"))
    # each subsection runs to the next one; lines stay owned by the section (the subsections are a finer view)
    for a, b in zip(out, out[1:] + [None]):
        j0 = a.start_line - sec.start_line
        j1 = (b.start_line - sec.start_line) if b else len(sec.lines)
        a.lines = sec.lines[j0:j1]
        a.end_line = a.start_line + len(a.lines) - 1
    return out


# ----------------------------------------------------------------------------------------------- 5. checks

def omitted_sections(notes: list[Footnote], unit: str = "section") -> dict[str, list[Footnote]]:
    """Section numbers a footnote says were omitted: 'Section 17 omitted', 'Sections 184 to 190 omitted'
    (unit='rule': 'Rule 7 omitted', 'Rules 13 to 15 omitted')."""
    units_re, read_re = (OMITTED_RULES_RE, OMITTED_READ_RULE_RE) if unit == "rule" else (OMITTED_SECTIONS_RE, OMITTED_READ_RE)
    out: dict[str, list[Footnote]] = defaultdict(list)
    for f in notes:
        for m in units_re.finditer(f.text):
            a, joiner, b = m.group(1), m.group(2), m.group(3)
            labels = [a]
            if b and joiner and joiner.lower() == "to" and a.isdigit() and b.isdigit():
                labels = [str(x) for x in range(int(a), int(b) + 1)]
            elif b:
                labels = [a, b]
            for lab in labels:
                out[lab].append(f)
        for m in (OMITTED_RULE_VERB_FIRST_RE.finditer(f.text) if unit == "rule" else ()):
            if f not in out[m.group(1)]:
                out[m.group(1)].append(f)
        for m in read_re.finditer(f.text):
            if f not in out[m.group(1)]:
                out[m.group(1)].append(f)
    return out


def missing_between(a: str, b: str) -> list[str]:
    """Numbers that would sit between two consecutive accepted sections: integer gaps, and single-letter
    gaps under the same number (59A -> 59C misses 59B). Multi-letter suffixes are not inferred."""
    (na, sa), (nb, sb) = nat_key(a), nat_key(b)
    if nb > na:
        return [str(x) for x in range(na + 1, nb)]
    if nb == na and len(sa) <= 1 and len(sb) == 1:
        lo = ord(sa) + 1 if sa else ord("A")
        return [f"{na}{chr(c)}" for c in range(lo, ord(sb))]
    return []


def check_gaps(provs: list[Provision], notes: list[Footnote], unit: str = "section") -> list[Issue]:
    omitted = omitted_sections(notes, unit)
    secs = [p for p in provs if p.kind == "section" and "~" not in p.prov_id]
    issues = []
    explained = 0
    for a, b in zip(secs, secs[1:]):
        for lab in missing_between(a.number, b.number):
            near = [f for f in omitted.get(lab, []) if a.start_page - 1 <= f.page <= (b.start_page or f.page) + 1]
            if near:
                explained += 1
            elif unit == "rule" and (parts := [f for f in notes if OMITTED_PART_RE.search(f.text)
                                               and a.start_page - 1 <= f.page <= (b.start_page or f.page)]):
                issues.append(Issue("INFO", "gap_explained_by_omitted_part",
                                    f"s.{lab} missing between s.{a.number} and s.{b.number}; footnote on p{parts[0].page} says "
                                    f"'{OMITTED_PART_RE.search(parts[0].text).group(0)}' (the rule numbers are not stated: check by hand)",
                                    b.start_page, object_id=f"s{lab}"))
            elif omitted.get(lab):
                issues.append(Issue("WARN", "gap_explained_elsewhere",
                                    f"s.{lab} missing between s.{a.number} and s.{b.number}; omission footnote found on page(s) "
                                    f"{sorted({f.page for f in omitted[lab]})}, not nearby", b.start_page, object_id=f"s{lab}"))
            else:
                issues.append(Issue("ERROR", "section_gap",
                                    f"s.{lab} missing between s.{a.number} (p{a.start_page}) and s.{b.number} (p{b.start_page}); "
                                    f"no footnote says it was omitted", b.start_page, object_id=f"s{lab}", scoped=True))
    present = {p.number for p in secs}
    for lab, fs in omitted.items():
        if lab in present:
            issues.append(Issue("INFO", "omitted_but_present",
                                f"a footnote says s.{lab} was omitted, but a heading s.{lab} exists (re-inserted later?)",
                                fs[0].page, object_id=f"s{lab}"))
    issues.append(Issue("INFO", "gaps_explained", f"{explained} missing section numbers explained by omission footnotes"))
    return issues


def check_running_header(provs: list[Provision], header_by_page: dict[int, str]) -> list[Issue]:
    """The page header ('Chapter III – ...') is printed independently of the body headings: they must agree."""
    issues = []
    chapter_of = {p.prov_id: p for p in provs if p.kind == "chapter"}
    chapter_start_pages = {p.start_page for p in chapter_of.values()}
    checked = mismatched = 0
    for p in provs:
        if p.kind != "section":
            continue
        ch = p.parent_id
        while ch and ch not in chapter_of:
            ch = next((q.parent_id for q in provs if q.prov_id == ch), None)
        if not ch:
            continue
        expected = chapter_of[ch].number
        for page in sorted({l.page for l in p.lines}):
            h = header_by_page.get(page)
            m = re.match(r"Chapter\s*[-–—]?\s*([IVXL]+[A-Z]?)\b", h or "", re.I)
            if not m:
                continue
            checked += 1
            if m.group(1).upper() != expected and page not in chapter_start_pages:
                mismatched += 1
                issues.append(Issue("ERROR", "header_chapter_mismatch",
                                    f"{p.prov_id} is under CHAPTER {expected} in the body, but page header says '{h[:40]}'",
                                    page, object_id=p.prov_id, scoped=True))
    # Rules: a page whose header says "PART-IX  FIRST SCHEDULE" must hold schedule text in the body, not a rule
    by_id = {p.prov_id: p for p in provs}

    def schedule_of(p):
        while p is not None and p.kind != "schedule":
            p = by_id.get(p.parent_id) if p.parent_id else None
        return p

    owners_by_page = defaultdict(set)
    for p in provs:
        for l in p.lines:
            owners_by_page[l.page].add(p.prov_id)
    sched_checked = 0
    for page, h in sorted(header_by_page.items()):
        m = re.match(r"PART\s*-\s*([IVXL]+)\s+(" + "|".join(ORDINALS) + r")\s+SCHEDULE\b", h or "")
        if not m:
            continue
        sched_checked += 1
        want = str(ORDINALS.index(m.group(2)) + 1)
        got = {schedule_of(by_id[o]).number if schedule_of(by_id[o]) else None for o in owners_by_page.get(page, ())}
        if got and want not in got:
            issues.append(Issue("ERROR", "header_schedule_mismatch",
                                f"page header says '{h[:40]}', but the body text belongs to {sorted(owners_by_page[page])[:3]}",
                                page, object_id=f"p{page}", scoped=True))
    issues.append(Issue("INFO", "header_pages_checked", f"{checked} section-pages checked against the running header, {mismatched} mismatched"
                        + (f"; {sched_checked} schedule pages checked" if sched_checked else "")))
    return issues


TOC_MAX_UNLISTED = 0.05   # at most 5% of parsed rules may be missing from the contents for it to confirm gaps


def toc_numbers(front_lines: list[Line]) -> set[str]:
    """Rule numbers listed in the printed table of contents (front-matter lines shaped 'N. Title ... page')."""
    out = set()
    for l in front_lines:
        m = SECTION_RE.match(plain(l.text))
        if m:
            out.add(m.group(1))
    return out


def check_toc(provs: list[Provision], front_lines: list[Line], gap_issues: list[Issue]) -> list[Issue]:
    """The printed table of contents is a second, independent list of the rules (the Ordinance has none).
    Rules listed there but not parsed, and parsed rules not listed, are reported; a rule-number gap that the
    contents also skips is confirmed by it (section_gap -> INFO gap_matches_toc, changed in place)."""
    toc = toc_numbers(front_lines)
    if not toc:
        return []
    parsed = {p.number for p in provs if p.kind == "section" and "~" not in p.prov_id}
    reliable = len(parsed - toc) <= TOC_MAX_UNLISTED * len(parsed)
    if not reliable:
        # Rules 2002 (run 32): the contents is an OCR text layer; most entries lost their rule numbers
        # ("Short title and commencement 1") or have them misread ("138." for 13B, "278" for 27B), so per-rule
        # differences would be noise. One WARN says so; gaps are not confirmed by it.
        return [Issue("WARN", "toc_compared",
                      f"{len(toc)} numbered entries read from the table of contents, {len(parsed)} rules parsed, "
                      f"{len(parsed - toc)} parsed rules not found in it: the contents was not read completely, so it is not "
                      f"used (no per-rule comparison, no gap confirmed by it)")]
    issues = []
    for n in sorted(toc - parsed, key=nat_key):
        issues.append(Issue("WARN", "toc_rule_not_parsed", f"rule {n} is in the table of contents but was not parsed",
                            object_id=f"s{n}", scoped=True))
    for n in sorted(parsed - toc, key=nat_key):
        page = next((p.start_page for p in provs if p.kind == "section" and p.number == n), None)
        issues.append(Issue("WARN", "rule_not_in_toc", f"rule {n} was parsed but is not in the table of contents",
                            page, object_id=f"s{n}", scoped=True))
    # reached only when the contents was read completely (see above): it may confirm a gap
    confirmed = 0
    for g in gap_issues:
        if g.code == "section_gap" and g.object_id and g.object_id[1:] not in toc:
            g.severity, g.code, g.scoped, confirmed = "INFO", "gap_matches_toc", False, confirmed + 1
            g.message += "; the table of contents does not list it either"
    issues.append(Issue("INFO", "toc_compared", f"{len(toc)} rules in the table of contents, {len(parsed)} parsed; "
                        f"{len(toc - parsed)} only in the contents, {len(parsed - toc)} only parsed; "
                        f"{confirmed} rule-number gaps confirmed by the contents"))
    return issues


def check_parts(provs: list[Provision]) -> list[Issue]:
    issues = []
    by_parent = defaultdict(list)
    for p in provs:
        if p.kind in ("part", "schedule_part") and "~" not in p.prov_id:
            by_parent[p.parent_id].append(p)
    for parent, parts in by_parent.items():
        nums = [roman_to_int(p.number) for p in parts if re.fullmatch(r"[IVXL]+", p.number)]
        for a, b in zip(nums, nums[1:]):
            if b != a + 1 and b > a:
                issues.append(Issue("WARN", "part_gap", f"{parent}: PART {a} is followed by PART {b}", None, object_id=parent))
    scheds = [int(p.number) for p in provs if p.kind == "schedule" and "~" not in p.prov_id]
    for a, b in zip(scheds, scheds[1:]):
        if b != a + 1:
            issues.append(Issue("WARN", "schedule_gap", f"schedule {a} is followed by schedule {b}"))
    return issues


def check_footnotes(body: list[Line], notes: list[Footnote], pages: list[int]) -> tuple[list[Issue], dict]:
    """Every marker in the body text of a page has a footnote with that number on the same page, and back."""
    body_markers: dict[int, Counter] = defaultdict(Counter)
    for l in body:
        for m in TOKEN.finditer(l.text):
            body_markers[l.page][m.group(1)] += 1
    note_markers: dict[int, set] = defaultdict(set)
    for f in notes:
        note_markers[f.page].add(f.marker)
    issues = []
    matched = missing_note = missing_marker = 0
    # a marker whose footnote did not fit on its page: printed at the top of the next page's footnotes with the same
    # number, where no marker cites it (ITO p321 -> p322: "resident person 1[ ] 2[ ]", footnotes 1 and 2 on p322)
    carried: dict[int, set] = defaultdict(set)      # page -> numbers whose footnote is on the next page
    for page in pages:
        nxt = page + 1
        for mk in note_markers.get(nxt, set()) - set(body_markers.get(nxt, {})):
            cited = body_markers[page].get(mk, 0)
            own = 1 if mk in note_markers.get(page, set()) else 0
            if cited > own:
                carried[page].add(mk)
                issues.append(Issue("INFO", "footnote_on_next_page", f"marker {mk} has its footnote {mk} at the top of the "
                                    f"next page (p{nxt})", page, object_id=f"p{page}/fn{mk}"))
    for page in pages:
        bm, nm = set(body_markers[page]), note_markers[page]
        bm -= carried.get(page, set()) - nm          # a repeated marker whose first footnote is on this page keeps it
        nm = nm - carried.get(page - 1, set())
        matched += len(bm & nm) + len(carried.get(page, set()) - note_markers[page])
        for mk in sorted(bm - nm, key=int):
            missing_note += 1
            issues.append(Issue("ERROR", "marker_without_footnote", f"marker {mk} in the text has no footnote {mk} on the page",
                                page, object_id=f"p{page}/fn{mk}", scoped=True))
        for mk in sorted(nm - bm, key=int):
            missing_marker += 1
            issues.append(Issue("ERROR", "footnote_without_marker", f"footnote {mk} has no marker {mk} in the page text",
                                page, object_id=f"p{page}/fn{mk}", scoped=True))
        for mk, n in body_markers[page].items():
            if n > 1:
                # one footnote cited from two places is normal in the PDF; a missing footnote is already an ERROR above
                sev = "INFO" if mk in nm else "WARN"
                issues.append(Issue(sev, "marker_repeated", f"marker {mk} appears {n} times in the page text"
                                    + (" (its footnote exists)" if mk in nm else ""), page, object_id=f"p{page}/fn{mk}"))
    return issues, {"markers_matched": matched, "markers_without_footnote": missing_note, "footnotes_without_marker": missing_marker}


def attach_footnotes(notes: list[Footnote], body: list[Line]) -> None:
    """A footnote belongs to the provision whose line carries its marker on that page."""
    owner = {}
    for l in body:
        for m in TOKEN.finditer(l.text):
            owner.setdefault((l.page, m.group(1)), l.owner)
    for f in notes:
        f.prov_id = owner.get((f.page, f.marker))


# A footnote that quotes replaced law introduces it with "... substituted ... read as follows". That sentence is
# never law text, so finding it in a provision means a footnote block was read as body.
SUPERSEDED_INTRO = re.compile(r"\b(substituted|omitted|deleted|earlier|previous|old)\b[^.]{0,120}?\bread\s+as\s+(follows|under)\b", re.I)
AMENDMENT_NOTE = re.compile(r"\b(substituted|omitted|inserted|added)\s+(by|through|vide)\s+(the\s+)?(Finance|Tax\s+Laws|S\.?\s*R\.?\s*O)", re.I)
STRUCTURAL = ("front_matter", "chapter", "part", "section", "schedule", "schedule_part", "division")


# A footnote quotes old law between “ and ”: “Table … ”, “Division VII … ”, often closed by ” or ]” on a line of
# its own. The Ordinance's own text marks inserted law with [ ], not with quotation marks around a table.
QUOTE_OPENS_BLOCK = re.compile(r"^[\[\s]*[“\"]\s*(?:Table|Division|S\.\s?No|S\s?#)\b", re.I)
QUOTE_CLOSES_ALONE = re.compile(r"^[\]\s]*[”\"][\]\s;:.,]*$")


def check_superseded(provs: list[Provision], notes: list[Footnote]) -> list[Issue]:
    """Always ERROR (whatever the scope): old law quoted in a footnote must never be part of a provision."""
    issues = []
    for p in provs:
        if p.kind not in STRUCTURAL:
            continue
        for l in p.lines:
            t = plain(l.text)
            raw = clean(l.text).strip()
            if SUPERSEDED_INTRO.search(t):
                issues.append(Issue("ERROR", "superseded_text_in_body",
                                    f"{p.prov_id}: footnote-style text in the law body: '{t[:90]}'", l.page, object_id=p.prov_id))
            elif QUOTE_OPENS_BLOCK.match(raw) or QUOTE_CLOSES_ALONE.match(raw):
                issues.append(Issue("ERROR", "quoted_text_in_body",
                                    f"{p.prov_id}: a quoted block (old law quoted in a footnote) opens or closes in the law body: "
                                    f"'{raw[:80]}'", l.page, object_id=p.prov_id))
            elif AMENDMENT_NOTE.search(t):
                issues.append(Issue("WARN", "amendment_note_in_body",
                                    f"{p.prov_id}: line reads like an amendment note: '{t[:90]}'", l.page, object_id=p.prov_id))
    for f in notes:
        tail = re.split(r"\bread\s+as\s+(?:follows|under)\b", f.text, flags=re.I)
        if len(tail) > 1 and len(plain(tail[-1]).strip(" :;—–-.")) < 10:
            issues.append(Issue("ERROR", "quoted_text_missing",
                                f"footnote {f.marker} introduces old text ('read as follows') but none follows it: the quoted text "
                                f"was not read into the footnote", f.page, object_id=f"p{f.page}/fn{f.marker}"))
    return issues


def check_brackets(provs: list[Provision]) -> list[Issue]:
    issues = []
    for p in provs:
        if p.kind != "section":
            continue
        t = p.text
        o, c = t.count("["), t.count("]")
        if o != c:
            issues.append(Issue("WARN", "brackets_unbalanced", f"{p.prov_id}: {o} '[' vs {c} ']'", p.start_page, object_id=p.prov_id))
    return issues


def check_outliers(provs: list[Provision]) -> list[Issue]:
    secs = [p for p in provs if p.kind == "section"]
    if len(secs) < 5:
        return []
    lens = sorted(len(p.text) for p in secs)
    median = lens[len(lens) // 2]
    issues = []
    for p in secs:
        if len(p.text) > 8 * median:
            issues.append(Issue("WARN", "section_very_long", f"{p.prov_id}: {len(p.text)} chars (median {median}); a heading inside it may have been missed",
                                p.start_page, object_id=p.prov_id))
        if len(p.text) < 40:
            issues.append(Issue("WARN", "section_very_short", f"{p.prov_id}: {len(p.text)} chars", p.start_page, object_id=p.prov_id))
    return issues


def check_rejected(rejected: list[Candidate], body: list[Line], provs: list[Provision] | None = None) -> list[Issue]:
    """A heading-shaped line that was not accepted is either a stray line or a missed heading: always shown.
    When the same line starts a parsed sub-section with that label (ITO s.181 '(1A) Every online marketplace ...',
    footnoted 'Section (1A) inserted'), it is explained: INFO."""
    starts = {id(p.lines[0]): p for p in provs or [] if p.kind == "subsection" and p.lines}
    out = []
    for c in rejected:
        line = body[c.line_no]
        sub = starts.get(id(line))
        if sub is not None and sub.number.strip("()") == c.label:
            out.append(Issue("INFO", "rejected_candidate_is_subsection",
                             f"'{plain(line.text)[:60]}' is sub-section {sub.prov_id}, not s.{c.label}", line.page,
                             object_id=sub.prov_id))
            continue
        out.append(Issue("ERROR", "rejected_heading_candidate",
                         f"'{plain(line.text)[:80]}' looks like s.{c.label} but breaks the section order",
                         line.page, object_id=f"s{c.label}", scoped=True))
    return out


def normalise_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def check_expected(provs: list[Provision], rows: list[dict], code: str, what: str) -> list[Issue]:
    """Compare parsed sections with a hand-checked list (prov_id, heading)."""
    by_id = {p.prov_id: p for p in provs}
    issues = []
    for r in rows:
        p = by_id.get(r["prov_id"])
        if p is None:
            issues.append(Issue("ERROR", f"{code}_missing", f"{what}: {r['prov_id']} ('{r['heading']}') not found",
                                object_id=r["prov_id"]))
        elif normalise_title(r["heading"]) not in normalise_title(p.heading or ""):
            issues.append(Issue("ERROR", f"{code}_heading", f"{what}: {r['prov_id']} heading is '{p.heading}', expected '{r['heading']}'",
                                p.start_page, object_id=r["prov_id"]))
    return issues


def check_inventory(provs: list[Provision], rows: list[dict]) -> list[Issue]:
    """Reviewed inventory: the parsed section list must equal it exactly (both directions)."""
    issues = check_expected(provs, rows, "inventory", "inventory")
    listed = {r["prov_id"] for r in rows}
    for p in provs:
        if p.kind == "section" and p.prov_id not in listed:
            issues.append(Issue("ERROR", "inventory_extra", f"{p.prov_id} ('{p.heading}') parsed but not in the reviewed inventory",
                                p.start_page, object_id=p.prov_id))
    return issues
