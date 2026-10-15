"""
Splits the raw Withholding Income Tax Rate Card text into per-section
(and, for large sections, per-batch) text files, ready for
parse_wht_card.py to reconstruct into structured rate rows.

WHY A SEPARATE SPLITTER (same reasoning as split_finance_act.py):
This document is a position-based table extracted from a PDF -- there
are no delimiters between the six columns (Section, Ancillary
Information-A, Ancillary Information-B, ATL Rates, Non-ATL Rates, Late
Filer Rates, Reference for Rates), only horizontal whitespace. Long
cell values (rate formulas, multi-line citations) get wrapped across
2-3 physical lines by the extraction. Untangling that wrapping is a
judgment call best left to the LLM parser -- but deciding WHERE ONE
SECTION ENDS AND THE NEXT BEGINS, and stripping the repeating page
boilerplate that would otherwise waste tokens and risk confusing row
boundaries, is a deterministic, testable, cheap step that should happen
before any LLM call, not be folded into the parsing prompt.

BOILERPLATE STRIPPED:
  - The repeating page title: "Withholding Income Tax Rate Card"
  - The repeating subtitle: "UPDATED UP TO ... AS PER FINANCE ACT, ####"
  - The six-column header row (fingerprinted on "Ancillary Information-A"
    and "ATL Rates" both appearing on the same line -- this combination
    only ever occurs in the header, never in real row data)
  - The disclaimer paragraph ("Disclaimer: This Withholding Tax Rates
    Card is an effort to facilitate...statutory proceedings.") together
    with the trailing lone page-number digit that immediately follows it
  - Any other standalone digit-only line left over elsewhere (page
    footers that didn't happen to sit directly after a disclaimer block)
    -- safe to strip globally in this document because every genuine
    rate/section value carries "%", "Rs.", or descriptive text alongside
    any digits; a line containing ONLY digits is always page-footer noise
    here, never real table content.

SECTION BOUNDARY DETECTION:
A new section starts on a line where, at (or very near) the left
margin, a section token (e.g. "148", "149(IA)", "153(1)(a)") is
followed by a short Capitalized label (e.g. "Imports", "Salary",
"Pension"), then a wide gap (2+ spaces -- the column gap to Ancillary
Information-A), then the first row's description text. Continuation
lines for the same section are indented well past the left margin
(aligned under a later column) and don't match this shape, so they're
correctly left attached to the current section rather than
misidentified as new sections.

SIZE-SAFETY SUB-SPLITTING:
Some sections (e.g. 148 Imports) contain a dozen or more rate rows and
would make an oversized single LLM call. Blocks longer than
MAX_CHARS_PER_CHUNK are further split on blank-line boundaries (which
reliably separate one rate row's block from the next in this document),
grouping consecutive row-blocks up to the size limit. Each resulting
file still carries its parent section/label in the manifest so
parse_wht_card.py can stamp every row correctly regardless of which
batch it came from.

Reads:  <input path, raw WHT card text file> (given as a command-line argument)
Writes: processed/wht/items/wht_section_<section>_<part>.txt
        processed/wht/wht_sections_manifest.json

Run: python3 split_wht_card.py path/to/wht_card_ty2026_raw.txt
"""

import json
import os
import re
import sys

OUTPUT_DIR = "processed/wht/items"
MANIFEST_FILE = "processed/wht/wht_sections_manifest.json"

# FIX: kept generous -- a WHT parser call has to see a whole rate row
# (description + all rate columns + citation) to reconstruct wrapped
# values correctly, so this is sized to comfortably hold several rows,
# not to be a tight token-minimizing limit.
MAX_CHARS_PER_CHUNK = 4000

# --- boilerplate patterns ---------------------------------------------------

DISCLAIMER_PATTERN = re.compile(
    r"Disclaimer:\s*This Withholding Tax Rates Card.*?statutory proceedings\.",
    re.DOTALL,
)
TITLE_LINE_PATTERN = re.compile(
    r"^[ \t]*Withholding Income Tax Rate Card[ \t]*$", re.MULTILINE
)
SUBTITLE_LINE_PATTERN = re.compile(
    r"^[ \t]*UPDATED UP TO.*?AS PER FINANCE ACT,\s*\d{4}[ \t]*$", re.MULTILINE
)
# FIX: fingerprinted on two column names appearing on the SAME line,
# rather than matching "Section" alone at the start of a line -- "Section"
# is also a common word inside real Ancillary-Information text (e.g. "in
# this section"), so anchoring on the header row's distinctive two-column
# co-occurrence avoids false-positive stripping of real content.
HEADER_ROW_PATTERN = re.compile(
    r"^.*Ancillary Information-A.*ATL Rates.*$", re.MULTILINE
)
STANDALONE_PAGENUM_PATTERN = re.compile(r"^[ \t]*\d{1,4}[ \t]*$", re.MULTILINE)

# --- section boundary pattern ------------------------------------------------
# e.g. "148 Imports               Goods falling in..."
#      "149(IA) Pension           Where the amount..."
# Section token: digits, optional trailing letter, optional parenthetical
# suffix(es) like "(IA)", "(1)(a)". Label: short run of capitalized
# words/ampersands/hyphens with only SINGLE spaces between them (so it
# doesn't greedily swallow into the next column, which is separated by a
# much wider gap).
SECTION_START_PATTERN = re.compile(
    r"^[ \t]{0,4}"
    r"(?P<section>\d{2,4}[A-Za-z]?(?:\([A-Za-z0-9]+\))*)"
    r"[ \t]+"
    r"(?P<label>[A-Z][A-Za-z&/\-]*(?:[ \t][A-Z][A-Za-z&/\-]*){0,4})"
    r"[ \t]{2,}"
    r"(?P<rest>\S.*)$",
    re.MULTILINE,
)


def strip_boilerplate(raw_text):
    """
    Removes repeating page furniture from the raw extraction. Order
    matters: the disclaimer block (and its trailing page-number digit,
    swept up as part of the same match since it immediately follows in
    this document) is removed first, then the title/subtitle/header-row
    lines, then any leftover standalone page-number lines elsewhere.
    Returns (cleaned_text, counts) where counts is a dict of how many
    of each boilerplate pattern were stripped, for a sanity-check print.
    """
    counts = {}

    text, n = DISCLAIMER_PATTERN.subn("", raw_text)
    counts["disclaimer_blocks"] = n

    text, n = TITLE_LINE_PATTERN.subn("", text)
    counts["title_lines"] = n

    text, n = SUBTITLE_LINE_PATTERN.subn("", text)
    counts["subtitle_lines"] = n

    text, n = HEADER_ROW_PATTERN.subn("", text)
    counts["header_rows"] = n

    text, n = STANDALONE_PAGENUM_PATTERN.subn("", text)
    counts["leftover_pagenum_lines"] = n

    return text, counts


def split_into_sections(cleaned_text):
    """
    Splits the cleaned text into sections using SECTION_START_PATTERN.
    Returns a list of dicts: {section, label, body}, where body spans
    from this section's own start line to just before the next
    section's start line (or end of document).
    """
    matches = list(SECTION_START_PATTERN.finditer(cleaned_text))
    sections = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(cleaned_text)
        sections.append({
            "section": m.group("section"),
            "label": m.group("label").strip(),
            "body": cleaned_text[start:end].strip("\n"),
        })
    return sections


def chunk_by_blank_lines(text, max_chars):
    """
    Splits text into a list of chunks, breaking only at blank-line
    boundaries (never mid-row), each chunk staying under max_chars
    where possible. If a single blank-line-delimited block already
    exceeds max_chars on its own (an unusually long single row), it is
    kept whole rather than force-cut, since force-cutting risks
    separating a rate value from its own row header mid-reconstruction.
    """
    blocks = re.split(r"\n[ \t]*\n", text)
    chunks = []
    current = []
    current_len = 0

    for block in blocks:
        block_len = len(block)
        if current and current_len + block_len > max_chars:
            chunks.append("\n\n".join(current))
            current = [block]
            current_len = block_len
        else:
            current.append(block)
            current_len += block_len

    if current:
        chunks.append("\n\n".join(current))

    return chunks


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 split_wht_card.py <path_to_raw_wht_card.txt>")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, "r", encoding="utf-8", errors="replace") as f:
        raw_text = f.read()

    cleaned_text, boilerplate_counts = strip_boilerplate(raw_text)

    print("Boilerplate stripped:")
    for k, v in boilerplate_counts.items():
        print(f"  {k}: {v}")

    sections = split_into_sections(cleaned_text)

    if not sections:
        print("\nWARNING: no sections matched SECTION_START_PATTERN. Check the "
              "pattern against the actual section-line formatting in this file "
              "before trusting an empty result.")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    manifest = []

    for section in sections:
        chunks = chunk_by_blank_lines(section["body"], MAX_CHARS_PER_CHUNK)

        for part_idx, chunk_text in enumerate(chunks, start=1):
            filename = f"wht_section_{section['section']}_{part_idx}.txt"
            out_path = os.path.join(OUTPUT_DIR, filename)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(chunk_text.strip() + "\n")

            manifest.append({
                "file": filename,
                "section": section["section"],
                "section_label": section["label"],
                "part": part_idx,
                "part_count": len(chunks),
                "char_length": len(chunk_text),
            })

    os.makedirs(os.path.dirname(MANIFEST_FILE), exist_ok=True)
    with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"\nWrote {len(manifest)} item files to {OUTPUT_DIR}/")
    print(f"Manifest: {MANIFEST_FILE}")
    print(f"Sections found: {len(sections)}")
    for s in sections:
        part_count = len([m for m in manifest if m["section"] == s["section"]])
        print(f"  {s['section']} {s['label']} -- {part_count} part(s), "
              f"{len(s['body'])} chars total")


if __name__ == "__main__":
    main()