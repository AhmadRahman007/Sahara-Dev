#!/usr/bin/env python3
"""
repair_ordinance_sections.py  (DRAG/pipelines/ordinance/; run from DRAG/library/)      -- v4.1

Most Ordinance chunks carry only a subsection label like "(1)" as their section_id, so citations
read "section (1)". This script finds each chunk's text inside the page files
(processed/pages/ordinance_page_N.txt), reads the nearest section heading above it
("61. Charitable donations.-"), and records it as NEW metadata fields. Existing fields,
including section_id, are never changed:

    resolved_section   "61", "65A" or "First Schedule"
    resolved_title     "Charitable donations"
    resolved_page      120
    resolved_method    "anchor", "bracketed" or "interpolated"

How a chunk gets a section (strongest evidence first):
  anchor        its text occurs exactly once in the pages
  bracketed     its text repeats, but only one occurrence lies between its two anchored neighbours
                (neighbours = nearest anchored chunks by chunk-id order, at most MAX_WINDOW apart)
  interpolated  too short / not found / still ambiguous, but both anchored neighbours sit under
                the same heading
Chunk-id order is only roughly document order (retried pages were appended later), so it is used
for neighbours and reported as a statistic, never to throw a unique match away.

Old section_id labels are NOT trusted: the old parser sometimes read a footnote marker ("1[", "2[")
as a section number. A label that disagrees with the text match is handled like this:
  - text match is section 2 or a Schedule          -> text match wins (old label is a clause number)
  - old label looks like a footnote artefact       -> text match wins
  - otherwise (plausible real section)             -> chunk left alone

Gap guard (v4):
  A heading whose next integer is missing is NOT automatically rejected.
  Instead we look for the earliest text-match of any chunk whose *old label* looks like the
  missing successor. Everything before that offset is treated as still under the current heading
  (covers both anchors and bracketed/interpolated chunks). If no such old-label evidence exists
  we fall back to a conservative distance from the heading itself. This restores section 61
  (and similar) while still blocking text that might belong to an undetected next section.

Historical / omitted text:
  Blocks that explicitly say "Section N omitted by the Finance Act ..." are flagged
  status="omitted_historical". They stay in the knowledge base but are never used as
  live section headings.

Lettered-gap trust (v4.1):
  When an old label is a real lettered section (4C, 65E, 164A, 236Q …) whose heading
  was never detected, is not a section-2 definition clause, and is not explicitly
  omitted, the old label is trusted and written as resolved_section with method
  "old_label_lettered".

SAFE BY DEFAULT: without --apply nothing is written to Chroma.

  python ../pipelines/ordinance/repair_ordinance_sections.py                         # dry run + report
  python ../pipelines/ordinance/repair_ordinance_sections.py --show "ordinance:(1):522" "ordinance:(2)(2):523"
  python ../pipelines/ordinance/repair_ordinance_sections.py --apply                 # backs up chroma_db, then writes

Idempotent: re-run it after rebuilding the vector store with load_chroma.py.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

BASE = Path(__file__).resolve().parents[2] / "library"   # DRAG/library/ (the law library)
PAGES_DIR = BASE / "processed" / "pages"
CHROMA_PATH = BASE / "chroma_db"
SIDECAR = BASE / "processed" / "ordinance_section_map.json"
REPORT = BASE / "processed" / "ordinance_section_repair_report.json"
COLLECTION = "tax_chunks"

# em/en dash, hyphen, or the mojibake form of the em dash
DASH = r"(?:[\u2014\u2013-]|\u0393\u00c7\u00f6)"
# "61. Charitable donations.-"; the title may wrap onto a second line
SECTION_HEADING = re.compile(
    r"^[ \t]*(?:\d{1,2}\[|\[)?[ \t]*(\d{1,3}[A-Z]{0,3})\.[ \t]*"
    r"((?:\d{1,2}\[)?[A-Z][^\n]{2,200}?(?:\n[ \t]*[^\n]{1,120}?)?)\.[ \t]*" + DASH,
    re.M,
)
SCHEDULE_HEADING = re.compile(
    r"^[ \t]*(?:THE[ \t]+)?(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH)[ \t]+SCHEDULE\b", re.M)
LEADING_SECTION = re.compile(r"^(\d+[A-Z]{0,3})\b")
# Explicit omission language (page 398 style). Do NOT match ordinary "substituted by" footnotes.
OMITTED_RE = re.compile(
    r"(?i)Section\s+(\d+[A-Z]{0,3})\s+omitted\s+by\s+the\s+Finance\s+Act"
    r"|the\s+omitted\s+section\s+(\d+[A-Z]{0,3})"
    r"|Section\s+(\d+[A-Z]{0,3})\s+shall\s+be\s+omitted",
)
MIN_KEY = 30                                             # letters needed to trust a text match
MAX_WINDOW = 60000                                       # max span (letters, about 20 pages) for bracketing
SAFE_FALLBACK_CHARS = 1200                               # ~1–1.5 pages when no old-label bound exists
TRUSTED = {"anchor", "bracketed", "interpolated"}



def _leading_int(text: str) -> int:
    """The number a section label starts with ("100C" -> 100). Labels always start with digits."""
    m = re.match(r"\d+", text)
    if m is None:
        raise ValueError(f"section label without a number: {text!r}")
    return int(m.group())


def _first_int(text: str) -> int:
    """The first number in a file name ("ordinance_page_12" -> 12)."""
    m = re.search(r"(\d+)", text)
    if m is None:
        raise ValueError(f"no number in {text!r}")
    return int(m.group())

def norm(s: str) -> str:
    """Letters only, lowercase, single spaces: robust to footnote marks, brackets and line wraps."""
    return re.sub(r"[^a-z]+", " ", (s or "").lower()).strip()


def clean_title(t: str) -> str:
    """Drop footnote marks like 4[ and ] from a heading title and tidy the spaces."""
    return re.sub(r"\s+", " ", re.sub(r"\d{1,2}\[|\]", "", t)).strip()


@dataclass
class Heading:
    offset: int
    label: str
    title: str
    page: int


def _lis_nondecreasing(vals: list[int]) -> list[int]:
    """Indices of the longest non-decreasing subsequence (drops out-of-order items)."""
    n = len(vals)
    if not n:
        return []
    best, prev = [1] * n, [-1] * n
    for i in range(n):
        for j in range(i):
            if vals[j] <= vals[i] and best[j] + 1 > best[i]:
                best[i], prev[i] = best[j] + 1, j
    k = max(range(n), key=lambda i: best[i])
    out = []
    while k != -1:
        out.append(k)
        k = prev[k]
    return out[::-1]


class Index:
    def __init__(self, pages: list[tuple[int, str]]):
        self.raw_pages = pages
        combined = ""
        self.page_starts: list[int] = []
        self.page_nos: list[int] = []
        cands: list[Heading] = []
        sched: list[Heading] = []
        self.omitted_labels: set[str] = set()
        for pno, raw in pages:
            start = len(combined)
            self.page_starts.append(start)
            self.page_nos.append(pno)
            for m in SECTION_HEADING.finditer(raw):
                title = clean_title(m.group(2))
                cands.append(Heading(start + len(norm(raw[:m.start()])), m.group(1), title, pno))
            for m in SCHEDULE_HEADING.finditer(raw):
                sched.append(Heading(start + len(norm(raw[:m.start()])), f"{m.group(1).title()} Schedule", "", pno))
            # Collect explicitly omitted section numbers (historical quotes, not live law)
            for m in OMITTED_RE.finditer(raw):
                for g in m.groups():
                    if g:
                        self.omitted_labels.add(g)
            combined += norm(raw) + " "
        self.combined = combined

        cands.sort(key=lambda h: h.offset)
        keep = _lis_nondecreasing([_leading_int(h.label) for h in cands])
        sections: list[Heading] = []
        for i in keep:
            if sections and cands[i].label == sections[-1].label:
                continue
            sections.append(cands[i])
        self.sections = sections

        # sections whose next integer heading is missing
        self.gap_after: set[str] = set()
        self.gap_next_expected: dict[str, int] = {}   # label -> the integer that is missing after it
        for a, b in zip(sections, sections[1:]):
            na = _leading_int(a.label)
            nb = _leading_int(b.label)
            if nb - na > 1:
                self.gap_after.add(a.label)
                self.gap_next_expected[a.label] = na + 1

        last = sections[-1].offset if sections else 0
        seen: set[str] = set()
        schedules = []
        for h in sorted(sched, key=lambda h: h.offset):
            if h.offset > last and h.label not in seen:
                seen.add(h.label)
                schedules.append(h)
        self.headings = sorted(sections + schedules, key=lambda h: h.offset)
        self.offsets = [h.offset for h in self.headings]
        self.title_by_label: dict[str, str] = {}
        for h in sections:
            self.title_by_label.setdefault(h.label, h.title)

    def heading_at(self, offset: int) -> Heading | None:
        i = bisect.bisect_right(self.offsets, offset) - 1
        return self.headings[i] if i >= 0 else None

    def page_for(self, offset: int) -> int:
        return self.page_nos[max(0, bisect.bisect_right(self.page_starts, offset) - 1)]

    def occurrences(self, text: str, limit: int = 50) -> list[int] | None:
        """None = too short to trust. [] = not found. Otherwise offsets of the text in the pages."""
        k = norm(text)
        if len(k) < MIN_KEY:
            return None
        for n in sorted({min(80, len(k)), min(50, len(k)), MIN_KEY}, reverse=True):
            key, found, pos = k[:n], [], 0
            while len(found) < limit:
                pos = self.combined.find(key, pos)
                if pos == -1:
                    break
                found.append(pos)
                pos += 1
            if found:
                return found
        return []


def leading_section(section_id) -> str | None:
    m = LEADING_SECTION.match(str(section_id or ""))
    return m.group(1) if m else None


def is_schedule_or_definitions(label: str) -> bool:
    """True for section 2 (Definitions) or any Schedule heading."""
    if not label:
        return False
    if label == "2" or label.startswith("2("):
        return True
    return label.endswith("Schedule")


def old_label_is_footnote_artefact(existing: str) -> bool:
    """Pure small integers 1-9, or footnote-marker shapes, or year-like numbers."""
    if re.match(r"^\d{1,2}\[|\d{4}$", existing):
        return True
    m = re.match(r"^(\d+)$", existing)
    return bool(m) and int(m.group(1)) <= 9


def old_label_looks_real(existing: str, found: str) -> bool:
    """
    Three-rule classifier (v4):
      1. If text match is section 2 or a Schedule -> old label is a clause number; text wins.
         (Handled by caller; this function is not consulted in that case.)
      2. If old label is a footnote artefact -> text wins (return False so we do not protect it).
      3. Otherwise protect the old label (return True) so the chunk is left unresolved.
    """
    if old_label_is_footnote_artefact(existing):
        return False
    # letter suffix or any other plausible section-looking label
    if re.search(r"[A-Z]$", existing):
        return True
    m = re.match(r"\d+", found)
    if m and int(existing) >= 10 and abs(int(existing) - int(m.group())) <= 3:
        return True
    # any remaining disagreement is treated as "looks real" -> leave alone
    return True


def resolve_chunks(index: Index, chunks: list[dict]) -> dict[str, dict]:
    """chunks: [{id, text, section_id}]. Returns id -> result dict with a 'status'."""
    out: dict[str, dict] = {}
    occs: dict[str, list[int]] = {}
    order_of: dict[str, int] = {}

    # pass 1: find each chunk's text in the pages
    for c in chunks:
        res = {"existing_section": leading_section(c.get("section_id")), "occurrences": 0}
        out[c["id"]] = res
        occ = index.occurrences(c["text"])
        res["occurrences"] = len(occ or [])
        if occ is None:
            res["status"] = "too_short"
        elif not occ:
            res["status"] = "not_found"
        else:
            res["status"] = "anchor" if len(occ) == 1 else "ambiguous"
            occs[c["id"]] = occ
        m = re.search(r":(\d+)$", c["id"])
        if m and "derived" not in c["id"]:
            order_of[c["id"]] = int(m.group(1))

    # informational: how well do unique matches follow chunk-id order?
    uniq = sorted((order_of[cid], cid) for cid in order_of if out[cid]["status"] == "anchor")
    keep = {uniq[i][1] for i in _lis_nondecreasing([occs[cid][0] for _, cid in uniq])}
    for _, cid in uniq:
        out[cid]["order_ok"] = cid in keep

    offset_of = {cid: occs[cid][0] for cid, r in out.items() if r["status"] == "anchor"}

    def trusted_list():
        return sorted((order_of[cid], off) for cid, off in offset_of.items() if cid in order_of)

    def neighbours(trusted, order):
        orders = [t[0] for t in trusted]
        i, j = bisect.bisect_left(orders, order), bisect.bisect_right(orders, order)
        return (trusted[i - 1] if i > 0 else None), (trusted[j] if j < len(trusted) else None)

    # pass 2: repeated text, placed between its two anchored neighbours
    trusted = trusted_list()
    for cid, o in sorted(order_of.items(), key=lambda kv: kv[1]):
        if out[cid]["status"] != "ambiguous":
            continue
        prev, nxt = neighbours(trusted, o)
        lo = prev[1] if prev else 0
        hi = nxt[1] if nxt else len(index.combined)
        if lo > hi or hi - lo > MAX_WINDOW:
            continue
        cand = [x for x in occs[cid] if lo <= x <= hi]
        if len(cand) == 1:
            out[cid]["status"] = "bracketed"
            offset_of[cid] = cand[0]

    # section / title / page for anchored and bracketed chunks
    for cid, off in offset_of.items():
        h = index.heading_at(off)
        if h:
            out[cid].update(section=h.label, title=h.title, page=index.page_for(off))

    # pass 3: leftovers between two neighbours that share a heading
    trusted = trusted_list()
    for cid, o in sorted(order_of.items(), key=lambda kv: kv[1]):
        if out[cid]["status"] in ("too_short", "not_found", "ambiguous"):
            prev, nxt = neighbours(trusted, o)
            if prev and nxt:
                h1, h2 = index.heading_at(prev[1]), index.heading_at(nxt[1])
                if h1 and h2 and h1.label == h2.label:
                    out[cid].update(status="interpolated", section=h1.label, title=h1.title, page=None)

    # ------------------------------------------------------------------
    # v4 gap guard: compute a safe upper bound per gapped heading
    # ------------------------------------------------------------------
    # Collect the earliest match offset of any chunk whose old label looks like
    # the missing successor of a gapped heading. That offset becomes the bound.
    gap_bound: dict[str, int] = {}   # heading label -> safe_end offset
    for label, expected in index.gap_next_expected.items():
        # accept old labels that start with the missing number (62, 62A, 62(1) ...)
        pat = re.compile(rf"^{expected}([A-Z]{{0,3}}|\b)")
        candidates = []
        for cid, r in out.items():
            ex = r.get("existing_section")
            if not ex or not pat.match(ex):
                continue
            # use the best available offset for this chunk
            off = offset_of.get(cid)
            if off is None and cid in occs and occs[cid]:
                off = occs[cid][0]
            if off is not None:
                candidates.append(off)
        if candidates:
            gap_bound[label] = min(candidates)
        else:
            # no old-label evidence → fall back to a fixed distance after the heading
            h = next((h for h in index.sections if h.label == label), None)
            if h:
                gap_bound[label] = h.offset + SAFE_FALLBACK_CHARS

    for cid, r in out.items():
        sec = r.get("section")
        if sec not in index.gap_after:
            continue
        # obtain this chunk's match offset (anchors/bracketed have it; interpolated may not)
        off = offset_of.get(cid)
        if off is None:
            # interpolated: we have no precise offset; be conservative and mark risk
            r["gap_risk"] = True
            continue
        bound = gap_bound.get(sec)
        if bound is not None and off < bound:
            # still safely under the current heading
            r["gap_risk"] = False
            r["gap_bound_used"] = bound
        else:
            r["gap_risk"] = True

    # Flag chunks whose only match sits inside an explicitly omitted historical block.
    # We do this lightly: if the old label itself is a known omitted number, mark it.
    for cid, r in out.items():
        ex = r.get("existing_section")
        if ex and ex in index.omitted_labels:
            r["status"] = "omitted_historical"
            r.pop("section", None)   # do not promote an omitted section as live

    return out


def is_lettered_section_label(label: str) -> bool:
    """True for labels like 4C, 65E, 164A, 236Q (numeric + letter suffix)."""
    return bool(re.match(r"^\d+[A-Z]{1,3}$", label or ""))


def is_section2_clause_label(label: str) -> bool:
    """Definition-clause numbers under section 2 (22AA, 27A, 38AB …). Numeric prefix is 2."""
    m = re.match(r"^(\d+)[A-Z]", label or "")
    return bool(m) and m.group(1) == "2"


def decide(res: dict, index: Index, prefer_text: bool = False):
    """-> (section, title, page, method) or None."""
    existing = res.get("existing_section")

    # ------------------------------------------------------------------
    # Lettered-gap trust (v4.1)
    # If the old label is a real lettered section (4C, 65E, 164A, 236Q …)
    # whose heading was never detected, and it is not a section-2 clause
    # and not an explicitly omitted section, trust the old label.
    # ------------------------------------------------------------------
    if (existing
            and is_lettered_section_label(existing)
            and not is_section2_clause_label(existing)
            and existing not in index.omitted_labels
            and existing not in index.title_by_label):
        # Prefer the old lettered label over a (probably wrong) previous-heading match
        page = res.get("page")
        return existing, index.title_by_label.get(existing) or None, page, "old_label_lettered"

    if res.get("status") not in TRUSTED or not res.get("section"):
        return None
    if res.get("gap_risk") and not prefer_text:
        return None

    found = res["section"]

    # Rule 1: text match is Definitions (2) or a Schedule → always take text match
    if existing and existing != found and is_schedule_or_definitions(found):
        return found, res.get("title") or None, res.get("page"), res["status"]

    # Rule 2 / 3: footnote artefact → text wins; otherwise protect old label
    if existing and existing != found and not prefer_text and old_label_looks_real(existing, found):
        return None

    return found, res.get("title") or None, res.get("page"), res["status"]


def missing_numbers(nums: list[int]) -> list[int]:
    if not nums:
        return []
    present = set(nums)
    return [i for i in range(min(nums), max(nums) + 1) if i not in present]


def missing_ranges(nums: list[int]) -> str:
    miss = missing_numbers(nums)
    if not nums:
        return "none found"
    out, i = [], 0
    while i < len(miss):
        j = i
        while j + 1 < len(miss) and miss[j + 1] == miss[j] + 1:
            j += 1
        out.append(str(miss[i]) if i == j else f"{miss[i]}-{miss[j]}")
        i = j + 1
    return ", ".join(out) or "none"


def diagnose_missing(index: Index, missing: list[int], numbers: int = 12, per: int = 2) -> list[str]:
    """Show the raw lines that start with a missing section number, to see why the pattern missed them."""
    lines = []
    for n in missing[:numbers]:
        if str(n) in index.omitted_labels:
            lines.append(f"   {n}: explicitly omitted (historical quote only) – will not be treated as live")
            continue
        pat = re.compile(rf"^[ \t]*(?:\d{{1,2}}\[|\[)?[ \t]*{n}[A-Z]{{0,3}}\.", re.M)
        hits = []
        for pno, raw in index.raw_pages:
            for m in pat.finditer(raw):
                end = raw.find("\n", m.start())
                hits.append((pno, raw[m.start(): end if end != -1 else len(raw)][:110]))
                if len(hits) >= per:
                    break
            if len(hits) >= per:
                break
        if hits:
            lines += [f"   {n}: page {p}: {t!r}" for p, t in hits]
            continue
        loose = re.compile(rf"(?<![\d.]){n}[A-Z]?\.[ \t]*\S")
        ctx = []
        for pno, raw in index.raw_pages:
            m = loose.search(raw)
            if m:
                ctx.append((pno, raw[max(0, m.start() - 30): m.start() + 70].replace("\n", " | ")))
            if len(ctx) >= per:
                break
        if ctx:
            lines += [f"   {n}: no line starts with '{n}.', but page {p} has: {t!r}" for p, t in ctx]
        else:
            lines.append(f"   {n}: no '{n}.' anywhere (section may be omitted from this consolidated text)")
    return lines


def load_pages(pages_dir: Path) -> list[tuple[int, str]]:
    files = sorted(pages_dir.glob("ordinance_page_*.txt"), key=lambda p: _first_int(p.stem))
    return [(_first_int(p.stem), p.read_text(encoding="utf-8", errors="replace")) for p in files]


# ----------------------------------------------------------------------------
def main() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write resolved_* fields to Chroma (backs up first)")
    ap.add_argument("--prefer-text", action="store_true",
                    help="when the old section label and the text match disagree, use the text match")
    ap.add_argument("--show", nargs="*", default=[], help="print details for chunk ids (substring match)")
    ap.add_argument("--pages-dir", default=str(PAGES_DIR))
    ap.add_argument("--chroma", default=str(CHROMA_PATH))
    args = ap.parse_args()

    pages = load_pages(Path(args.pages_dir))
    if not pages:
        sys.exit(f"No ordinance_page_*.txt files found in {args.pages_dir}")
    index = Index(pages)
    nums = [_leading_int(h.label) for h in index.sections]
    print(f"Pages loaded: {len(pages)}")
    print(f"Section headings found: {len(index.sections)}" + (f" (numbers {min(nums)} to {max(nums)})" if nums else ""))
    print(f"Schedule headings found: {[h.label for h in index.headings if h.label.endswith('Schedule')]}")
    if index.omitted_labels:
        def _omit_key(x: str) -> int:
            m = re.match(r"\d+", x)
            return int(m.group()) if m else 0
        print(f"Explicitly omitted sections detected: {sorted(index.omitted_labels, key=_omit_key)}")
    missing = missing_numbers(nums)
    print(f"Section numbers with no heading found ({len(missing)}): {missing_ranges(nums)}")
    print("Raw lines for the first missing numbers (to see what the pattern misses):")
    print("\n".join(diagnose_missing(index, missing)) or "   (none)")

    import chromadb
    col = chromadb.PersistentClient(path=args.chroma).get_collection(COLLECTION)
    got = col.get(where={"source_type": "ordinance"}, include=["documents", "metadatas"])
    chunks = [{"id": i, "text": d, "section_id": (m or {}).get("section_id")}
              for i, d, m in zip(got["ids"], got["documents"] or [], got["metadatas"] or [])]
    results = resolve_chunks(index, chunks)
    decisions = {cid: d for cid, r in results.items() if (d := decide(r, index, args.prefer_text))}

    status = Counter(r["status"] for r in results.values())
    labelled = [c for c in chunks if leading_section(c["section_id"])]
    unlabelled = [c for c in chunks if not leading_section(c["section_id"])]
    fixed = [c for c in unlabelled if c["id"] in decisions]
    n_ok = sum(1 for r in results.values() if r.get("order_ok") is True)
    n_bad = sum(1 for r in results.values() if r.get("order_ok") is False)

    print(f"\nOrdinance chunks: {len(chunks)}  (old label had a section number: {len(labelled)}, without: {len(unlabelled)})")
    print(f"Outcome for all chunks: {dict(status)}")
    print(f"Chunk-id order vs document order (information only): {n_ok} of {n_ok + n_bad} unique matches in order "
          f"({100 * n_ok / max(1, n_ok + n_bad):.1f}%)")
    print(f"Would be repaired: {len(fixed)} of {len(unlabelled)} chunks without a section number "
          f"({100 * len(fixed) / max(1, len(unlabelled)):.0f}%); {len(decisions)} chunks in total")

    agree = artefact = real_conf = gap = 0
    real_pairs: Counter = Counter()
    art_pairs: Counter = Counter()
    for c in chunks:
        r = results[c["id"]]
        if r["status"] not in TRUSTED or not r.get("section"):
            continue
        if r.get("gap_risk"):
            gap += 1
            continue
        ex = r["existing_section"]
        if not ex:
            continue
        if ex == r["section"]:
            agree += 1
        elif is_schedule_or_definitions(r["section"]) or not old_label_looks_real(ex, r["section"]):
            artefact += 1
            art_pairs[(ex, r["section"])] += 1
        else:
            real_conf += 1
            real_pairs[(ex, r["section"])] += 1
    print("Chunks that had an old section label and a text match:")
    print(f"   old label agrees:                                          {agree}")
    print(f"   old label looks like a footnote artefact (text match used): {artefact}   "
          + ", ".join(f"{a}->{b} x{n}" for (a, b), n in art_pairs.most_common(8)))
    print(f"   old label looks real and disagrees (chunk left alone):      {real_conf}   "
          + ", ".join(f"{a}->{b} x{n}" for (a, b), n in real_pairs.most_common(12)))
    print(f"Left alone because of gap risk (after v4 bound check): {gap}   "
          f"(gapped headings: {sorted(index.gap_after, key=lambda x: _leading_int(x))})")
    orphans = Counter(ex for c in chunks for ex in [leading_section(c["section_id"])]
                      if ex and re.search(r"[A-Z]$", ex) and ex not in index.title_by_label)
    print("Old labels that look like real lettered sections but have no heading found: "
          + (", ".join(f"{k} x{n}" for k, n in orphans.most_common(15)) or "none"))

    print("\nSample repairs:")
    for method in ("anchor", "bracketed", "interpolated"):
        sample = [c for c in fixed if decisions[c["id"]][3] == method]
        for c in sample[:: max(1, len(sample) // 3)][:3]:
            s, t, p, m = decisions[c["id"]]
            print(f"   [{m}] {c['id']} -> section {s} ({t}), page {p}  | {c['text'][:55]!r}")

    for want in args.show:
        for c in chunks:
            if want in c["id"]:
                r = results[c["id"]]
                print(f"\nSHOW {c['id']}: status={r['status']} occurrences={r['occurrences']} "
                      f"gap_risk={r.get('gap_risk')} gap_bound={r.get('gap_bound_used')} "
                      f"decision={decisions.get(c['id'])}\n   text: {c['text'][:150]!r}")

    REPORT.write_text(json.dumps({
        "pages": len(pages), "section_headings": len(index.sections), "missing_numbers": missing,
        "omitted_labels": sorted(index.omitted_labels),
        "chunks": len(chunks), "labelled": len(labelled), "unlabelled": len(unlabelled),
        "status": dict(status), "repaired_unlabelled": len(fixed),
        "label_vs_text": {"agree": agree, "artefact": artefact, "real_conflict": real_conf, "gap_risk": gap,
                          "real_conflict_top": [[a, b, n] for (a, b), n in real_pairs.most_common(25)]},
    }, indent=2), encoding="utf-8")

    if not args.apply:
        print("\nDRY RUN: nothing was written. Review the numbers above, then re-run with --apply.")
        return

    backup = Path(args.chroma).parent / f"chroma_db_backup_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copytree(args.chroma, backup)
    print(f"\nBackup written to {backup}")
    ids = list(decisions)
    for i in range(0, len(ids), 500):
        batch = col.get(ids=ids[i:i + 500], include=["metadatas"])
        metas = []
        for cid, m in zip(batch["ids"], batch["metadatas"] or []):
            m = dict(m or {})
            sec, title, page, method = decisions[cid]
            m["resolved_section"] = sec
            if title:
                m["resolved_title"] = title
            if page is not None:
                m["resolved_page"] = int(page)
            m["resolved_method"] = method
            metas.append(m)
        col.update(ids=batch["ids"], metadatas=metas)
    SIDECAR.write_text(json.dumps(
        {cid: {"section": d[0], "title": d[1], "page": d[2], "method": d[3]} for cid, d in decisions.items()},
        indent=2), encoding="utf-8")
    print(f"Updated {len(ids)} chunks. Map saved to {SIDECAR}")


if __name__ == "__main__":
    main()