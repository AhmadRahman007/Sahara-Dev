"""
Splits the raw Finance Act 2026 amendments blob into per-item text files,
each covering one top-level numbered amendment (e.g. "(1)", "(9)") under
one enacting section (e.g. "5. Amendments of the Income Tax Ordinance,
2001"), ready for parse_finance_act.py to further decompose into
individual amendment records (sub-clauses, insertions, substitutions).

WHY ITEM-BASED, NOT PAGE-BASED (unlike the Rules/Ordinance splitters):
Finance Act numbered items routinely span two or more gazette pages
mid-sentence (e.g. item (1) of section 6A's new sub-section (3) runs
from page 558 into 559 in the source samples). Splitting on gazette page
boundaries would recreate the exact continuation-stitching problem
parse_rules.py had to solve with CONTINUATION_ONLY_SYSTEM_PROMPT -- but
here it's avoidable up front, since the FA's own numbering already gives
natural, complete boundaries. Gazette page numbers are still extracted
and kept as metadata (gazette_pages: [first, last]) for citation
purposes, but they no longer control where a chunk starts or ends.

QUOTE NESTING, NOT INDENTATION, DECIDES ITEM BOUNDARIES:
A naive split on "any line starting with (N)" fails because inserted
new provisions frequently invent their OWN internal numbering that
looks identical to a top-level FA item -- e.g. item (9) inserts a new
section 64D whose own sub-section "(2)" is indented similarly to a
real top-level item. The FIX: track nesting depth of the raw (pre-
normalization) opening/closing quote glyphs (see QUOTE_OPEN/QUOTE_CLOSE
below) line by line. A "(N)" line is only treated as a new top-level
item boundary when we are NOT currently inside an open quotation --
i.e. quote_depth == 0. Everything typed while quote_depth > 0 is by
definition new law being inserted/substituted, not a new FA item.

PAGE MARKERS:
The gazette PDF extraction embeds a running header/footer on every
page in one of two mirrored forms (verso/recto), confirmed from two
consecutive header/footer pairs in the source samples:
    558   THE GAZETTE OF PAKISTAN, EXTRA., JUNE 26, 2026        [PART I
    PART I]     THE GAZETTE OF PAKISTAN, EXTRA., JUNE 26, 2026       559
These are stripped from the text and their page numbers are recorded
against the surrounding content, then the marker line itself is
discarded (it carries no legal content). Assumption, only confirmed on
two transitions: the marker is a HEADER for the page that follows it
(content after the marker belongs to the new page number). Worth a
spot-check across a few more transitions once this has run on the full
589-page blob -- if that assumption is backwards, every gazette_pages
value from the first bad transition onward will be off by one page.

MOJIBAKE QUOTES:
The PDF extraction rendered curly quotes as several distinct glyphs
instead of standard Unicode curly quotes:
    - opens a double-quoted insertion   -> "
    - closes a double-quoted insertion  -> "
    - opens a single-quoted term        -> '
    - closes a single-quoted term       -> '
Plain em/en-dashes are already correct and left untouched.
Normalization is applied only to the OUTPUT text; the RAW glyphs are
used for quote-depth tracking, since normalizing first would make
opens and closes indistinguishable.

Reads:  <input path, blob file> (given as a command-line argument)
Writes: processed/finance_act/items/fa_item_<enacting_section>_<item>.txt
        processed/finance_act/fa_items_manifest.json

Run: python3 split_finance_act.py path/to/finance_act_income_tax_amendments.txt
"""

import json
import os
import re
import sys

OUTPUT_DIR = "processed/finance_act/items"
MANIFEST_FILE = "processed/finance_act/fa_items_manifest.json"

# --- page marker patterns -------------------------------------------------

PAGE_MARKER_PATTERN = re.compile(
    r"[ \t]*(?:"
    r"(?P<num_a>\d{2,4})[ \t]+THE GAZETTE OF PAKISTAN,\s*EXTRA\.,\s*[A-Z]+\s+\d{1,2},\s*\d{4}"
    r"[ \t]+\[PART[ \t]+(?P<part_a>[IVXLC]+)\]?"
    r"|"
    r"PART[ \t]+(?P<part_b>[IVXLC]+)\][ \t]+THE GAZETTE OF PAKISTAN,\s*EXTRA\.,\s*[A-Z]+\s+\d{1,2},\s*\d{4}"
    r"[ \t]+(?P<num_b>\d{2,4})"
    r")[ \t]*\n?",
    re.IGNORECASE,
)

# --- mojibake quote normalization ------------------------------------------
# FIX: kept as a single str.translate map rather than chained .replace()
# calls -- same effect, marginally faster on a 589-page document, and
# keeps the mapping table auditable/extensible in one place.
QUOTE_NORMALIZE_MAP = str.maketrans({
    "\u2015": '"',   # ―  observed opening double-quote glyph
    "\u2016": '"',   # ‖  observed closing double-quote glyph
    "\u2017": "'",   # ‗  observed opening single-quote glyph
    "\u2018": "'",   # ‘  observed closing single-quote glyph
})

QUOTE_OPEN = "\u2015"   # ―
QUOTE_CLOSE = "\u2016"  # ‖

# FIX: tested against real source text and found the source itself
# sometimes drops the closing ‖ for a newly-inserted section (confirmed
# case: item (8)'s inserted section 53A opens with ― but is never
# closed before item (9) begins -- almost certainly the same OCR/
# extraction damage responsible for the mojibake glyphs in the first
# place). Taken literally, an open quote_depth would then swallow every
# subsequent item as "still inside the insertion" until, by chance, some
# later stray glyph rebalances it -- silently merging unrelated items
# together exactly like the very first test run of this script did
# (items 9-14 vanished into item 8's file). RUNAWAY_QUOTE_LINE_LIMIT
# bounds how many lines an open quote is allowed to span before a new
# "(N)" item-start line is trusted anyway and the stale depth is force-
# reset to 0. A gazette page holds roughly 30-40 lines of this text, so
# a limit of 60 gives real multi-page insertions comfortable room while
# still catching a dropped-quote case within a page or two.
RUNAWAY_QUOTE_LINE_LIMIT = 60

# --- enacting-section pattern -----------------------------------------------
# e.g. "5.   Amendments of the Income Tax Ordinance, 2001 (XLIX of 2001). —"
# Deliberately generic on the Act name so this also catches Sales Tax Act,
# Federal Excise Act, Customs Act sections etc. if this Finance Act (or a
# future one reusing this script) amends more than one law.
ENACTING_SECTION_PATTERN = re.compile(
    r"^[ \t]{0,6}(?P<fa_section>\d{1,3})\.\s+Amendments? of the (?P<act_name>[^,]+),\s*"
    r"(?P<act_year>\d{4})\s*\((?P<act_citation>[^)]+)\)\.\s*[\u2013\u2014-]",
    re.MULTILINE,
)

# --- top-level item pattern (used only where quote_depth == 0) -------------
ITEM_START_PATTERN = re.compile(r"^[ \t]{0,12}\((?P<item_num>\d{1,3}[A-Za-z]?)\)[ \t]+\S")

LEADING_DIGITS_PATTERN = re.compile(r"^(\d+)")


def is_next_sequential_item(current_item_num, candidate_item_num):
    """
    Returns True if candidate_item_num is exactly one more than
    current_item_num's leading integer (ignoring any letter suffix,
    e.g. "19A" -> 19). This is a much sharper signal than a line-count
    guard for deciding whether a "(N)" line hit mid-open-quote is a
    genuine new top-level item: a freshly inserted section's OWN
    internal numbering always restarts at (1) -- it never happens to
    continue the enclosing Finance Act item's sequence -- so seeing the
    exact next integer is close to conclusive, and can override the
    quote-depth check immediately rather than waiting on a line count.
    """
    if not current_item_num or not candidate_item_num:
        return False
    current_match = LEADING_DIGITS_PATTERN.match(current_item_num)
    candidate_match = LEADING_DIGITS_PATTERN.match(candidate_item_num)
    if not current_match or not candidate_match:
        return False
    return int(candidate_match.group(1)) == int(current_match.group(1)) + 1


def strip_and_record_page_markers(raw_text):
    """
    Removes every gazette header/footer marker from raw_text and returns
    (cleaned_text, list_of_(char_offset_in_cleaned_text, page_number))
    so page numbers can later be attributed to whatever content
    surrounds a given offset.
    """
    cleaned_parts = []
    page_breaks = []  # (offset_in_cleaned_text, page_number)
    cursor = 0
    out_len = 0

    for m in PAGE_MARKER_PATTERN.finditer(raw_text):
        chunk = raw_text[cursor:m.start()]
        cleaned_parts.append(chunk)
        out_len += len(chunk)

        page_num = m.group("num_a") or m.group("num_b")
        if page_num:
            page_breaks.append((out_len, int(page_num)))

        cursor = m.end()

    cleaned_parts.append(raw_text[cursor:])
    cleaned_text = "".join(cleaned_parts)
    return cleaned_text, page_breaks


def page_range_for_span(start_offset, end_offset, page_breaks):
    """
    Returns [first_page, last_page] covering [start_offset, end_offset)
    in the page-marker-stripped text, using the recorded page_breaks.
    If a span starts before the first recorded marker, its first page
    is reported as None (unknown -- likely early in the blob, outside
    the sampled range used to derive PAGE_MARKER_PATTERN).
    """
    pages_touched = []
    current_page = None
    for offset, page_num in page_breaks:
        if offset <= start_offset:
            current_page = page_num
        if start_offset <= offset < end_offset:
            pages_touched.append(page_num)
    first_page = current_page
    last_page = pages_touched[-1] if pages_touched else current_page
    return [first_page, last_page]


def split_items_respecting_quotes(section_text):
    """
    Splits one enacting-section's body into top-level numbered items,
    e.g. "(1)", "(2)", ... "(15)". A "(N)" line only starts a NEW item
    when we are not currently inside an open quoted insertion (see
    module docstring), UNLESS the runaway-quote guard fires (see
    RUNAWAY_QUOTE_LINE_LIMIT). Returns (items, warnings): items is a
    list of (item_num, item_text) in document order, where item_num is
    None for any leading text before the first numbered item (normally
    just the enacting sentence itself, e.g. "...the following further
    amendments shall be made, namely:-"); warnings is a list of
    human-readable strings for any forced quote-depth resets, which
    should be surfaced to whoever runs this rather than swallowed.
    """
    lines = section_text.split("\n")
    items = []
    current_item_num = None
    current_lines = []
    quote_depth = 0
    lines_since_quote_opened = 0
    warnings = []

    for line_idx, line in enumerate(lines):
        m = ITEM_START_PATTERN.match(line)

        # FIX (runaway-quote guard): a "(N)" item-start line that shows up
        # while quote_depth > 0 is normally NOT a new item (it's internal
        # numbering inside an insertion, e.g. new section 7G's own "(1)").
        # Two independent signals can override that assumption:
        #   1. Sequential match (PRIMARY, fires immediately): the "(N)"
        #      is exactly one more than the current item -- a freshly
        #      inserted section's own numbering always restarts at (1),
        #      so this is close to conclusive on its own. Confirmed this
        #      catches item (9) right after item (8)'s unclosed insertion,
        #      which the line-count guard alone missed (it only tripped
        #      two items later, at (11), silently losing (9) and (10)).
        #   2. Runaway line count (FALLBACK): for lettered/irregular
        #      jumps a simple "+1" check won't catch (e.g. 19 -> 19A),
        #      fall back to treating an implausibly long open quote as
        #      evidence of a dropped closing glyph.
        sequential_override = m and is_next_sequential_item(current_item_num, m.group("item_num"))
        runaway_override = quote_depth > 0 and lines_since_quote_opened > RUNAWAY_QUOTE_LINE_LIMIT
        force_close = sequential_override or runaway_override

        if m and (quote_depth == 0 or force_close):
            if force_close and quote_depth > 0:
                reason = (
                    f"item ({m.group('item_num')}) is the next sequential number "
                    f"after ({current_item_num})"
                    if sequential_override else
                    f"{lines_since_quote_opened} lines passed with no closing quote glyph seen"
                )
                warnings.append(
                    f"Forced quote-depth reset before item ({m.group('item_num')}) "
                    f"-- {reason}; likely a dropped closing quote glyph in the "
                    f"source. Verify item ({current_item_num})'s content wasn't cut short."
                )
            items.append((current_item_num, "\n".join(current_lines)))
            current_item_num = m.group("item_num")
            current_lines = [line]
            quote_depth = 0
            lines_since_quote_opened = 0
        else:
            current_lines.append(line)

        # FIX: depth is updated using counts, not a boolean flip, since
        # a single line can legitimately open AND close a quotation
        # (short substitutions like `for the words "X" the words "Y"
        # shall be substituted` open/close twice on one line).
        depth_before = quote_depth
        quote_depth += line.count(QUOTE_OPEN) - line.count(QUOTE_CLOSE)
        # FIX: never let tracked depth go negative on a stray/unmatched
        # closing glyph (OCR/extraction noise) -- treat as depth 0 so a
        # single bad glyph can't silently swallow every later item as
        # "inside a quote" for the rest of the section.
        if quote_depth < 0:
            quote_depth = 0

        if quote_depth > 0:
            lines_since_quote_opened = lines_since_quote_opened + 1 if depth_before > 0 else 1
        else:
            lines_since_quote_opened = 0

    items.append((current_item_num, "\n".join(current_lines)))

    for w in warnings:
        print(f"  WARNING: {w}")

    return items, warnings


def split_enacting_sections(cleaned_text):
    """
    Splits the full cleaned blob into enacting sections (each amending
    one Act), returning a list of dicts with the section's own metadata
    and its raw body text (from its own heading to just before the next
    enacting section, or end of document).
    """
    matches = list(ENACTING_SECTION_PATTERN.finditer(cleaned_text))
    sections = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(cleaned_text)
        sections.append({
            "fa_section": m.group("fa_section"),
            "act_name": m.group("act_name").strip(),
            "act_year": m.group("act_year"),
            "act_citation": m.group("act_citation").strip(),
            "start": start,
            "end": end,
            "body": cleaned_text[start:end],
        })
    return sections


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 split_finance_act.py <path_to_blob.txt>")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, "r", encoding="utf-8", errors="replace") as f:
        raw_text = f.read()

    cleaned_text, page_breaks = strip_and_record_page_markers(raw_text)
    sections = split_enacting_sections(cleaned_text)

    if not sections:
        print("WARNING: no enacting sections matched ENACTING_SECTION_PATTERN. "
              "Check the pattern against the actual heading wording in this blob "
              "before trusting an empty result.")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    manifest = []
    all_warnings = []

    for section in sections:
        fa_section = section["fa_section"]
        items, warnings = split_items_respecting_quotes(section["body"])
        all_warnings.extend(f"[section {fa_section}] {w}" for w in warnings)

        # FIX: item offsets are computed relative to section["body"], so
        # convert back to cleaned_text-absolute offsets before looking up
        # page ranges -- otherwise every item after the first would report
        # the wrong page.
        running_offset = section["start"]
        for item_num, item_text in items:
            item_start = running_offset
            item_end = item_start + len(item_text)
            running_offset = item_end + 1  # +1 for the '\n' join separator

            if item_num is None:
                # Leading enacting sentence before item (1) -- keep for
                # context/audit but don't emit it as its own numbered
                # chunk; parse_finance_act.py folds it into item (1)'s
                # prompt context instead of parsing it standalone.
                continue

            gazette_pages = page_range_for_span(item_start, item_end, page_breaks)
            normalized_text = item_text.translate(QUOTE_NORMALIZE_MAP).strip()

            filename = f"fa_item_{fa_section}_{item_num}.txt"
            out_path = os.path.join(OUTPUT_DIR, filename)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(normalized_text)

            manifest.append({
                "file": filename,
                "fa_section": fa_section,
                "target_act": section["act_name"],
                "target_act_year": section["act_year"],
                "target_act_citation": section["act_citation"],
                "item_number": item_num,
                "gazette_pages": gazette_pages,
                "char_length": len(normalized_text),
            })

    os.makedirs(os.path.dirname(MANIFEST_FILE), exist_ok=True)
    with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(manifest)} item files to {OUTPUT_DIR}/")
    print(f"Manifest: {MANIFEST_FILE}")
    print(f"Enacting sections found: {len(sections)}")
    for s in sections:
        item_count = len([m for m in manifest if m["fa_section"] == s["fa_section"]])
        print(f"  Section {s['fa_section']}: {s['act_name']} "
              f"({s['act_citation']}) -- {item_count} items")

    if all_warnings:
        # FIX: warnings are written to their own file, not just printed,
        # since a 589-page run's console output won't realistically be
        # scrolled back through by hand -- this needs to be a checkable
        # artifact, same spirit as parse_rules.py's empty-page audit log.
        warnings_path = os.path.join(
            os.path.dirname(MANIFEST_FILE), "fa_split_warnings.txt"
        )
        with open(warnings_path, "w", encoding="utf-8") as f:
            f.write("\n".join(all_warnings) + "\n")
        print(f"\n{len(all_warnings)} forced quote-depth reset(s) occurred during "
              f"splitting -- these usually mean the source dropped a closing quote "
              f"glyph. Review before trusting the affected items:\n  {warnings_path}")


if __name__ == "__main__":
    main()