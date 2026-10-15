"""
Builds tagged chunks for the Withholding Tax Card — deterministically,
no LLM call, per Build Roadmap Step 6:

  "manually construct the tag structure for the Finance Act / WHT Card
   table rows from Steps 2-3 (they're structured data, not prose - no
   LLM call needed, just fill the schema directly with
   regime_type: 'slab_table')"

WHT card rows (wht_parsed_chunks.json) look like:
  {
    "section": "148",
    "section_label": "Imports",
    "description": "Goods falling in Part-I, Twelfth Schedule",
    "atl_rate": "1.00%",
    "non_atl_rate": "2.00%",
    "late_filer_rate": null,
    "reference": "Part-II of First Schedule read with R.1 of Tenth Schedule",
    "part": 1,
    "part_count": 1,
    "secondary_condition": null,
    "_source_file": "wht_section_148_1.txt"
  }

There is no clean_text — that's expected, this is structured data, not
prose. This script synthesizes a clean_text sentence from the fields so
the row is still embeddable/retrievable in Chroma, and outputs a FLAT
chunk shape matching what Step 7's embedding loop expects:
  chunk["clean_text"], chunk["section_id"], chunk["source_type"],
  chunk["applies_when"], chunk["regime_type"], chunk["needs_verification"]
This is the SAME shape as your sro_chunks.json — NOT the nested
tag/original_chunk shape tagger_agent.py produces for LLM-tagged sources.

WHT_VERSION_DATE / WHT_SOURCE_DOCUMENT / WHT_NEEDS_VERIFICATION below
mirror your manifest.json entry for the WHT card (dated to Finance Act
2025, needs_verification: true until manually checked against Finance
Act 2026 per Build Roadmap Step 3).

Usage:
    python3 build_wht_tags.py \
        processed/wht/parsed/wht_parsed_chunks.json \
        processed/wht/tagged/wht_tagged_chunks.json
"""

import json
import sys

# --- mirror these from your processed/manifest.json "wht_card" entry ---
WHT_VERSION_DATE = "2025-06-30"
WHT_SOURCE_DOCUMENT = "Withholding Tax Card TY2026"
WHT_NEEDS_VERIFICATION = True
WHT_PRIORITY = 3  # matches PRIORITY["wht_card"] in Step 7, kept here for reference only


def build_clean_text(row):
    """Synthesize a retrievable sentence from the structured row."""
    section = row.get("section") or "unknown section"
    label = row.get("section_label") or ""
    description = row.get("description") or ""
    atl = row.get("atl_rate")
    non_atl = row.get("non_atl_rate")
    late = row.get("late_filer_rate")
    reference = row.get("reference") or ""
    condition = row.get("secondary_condition")

    parts = [
        f"Under section {section}"
        + (f" ({label})" if label else "")
        + (f", for {description}" if description else "")
        + ", the withholding tax rate is"
    ]
    rate_bits = []
    if atl:
        rate_bits.append(f"{atl} for persons on the Active Taxpayers' List")
    if non_atl:
        rate_bits.append(f"{non_atl} for persons not on the Active Taxpayers' List")
    if late:
        rate_bits.append(f"{late} for late filers")
    parts.append(", ".join(rate_bits) if rate_bits else "not specified")

    text = " ".join(parts).strip()
    if condition:
        text += f". Applies when: {condition}"
    if reference:
        text += f". Reference: {reference}"
    return text.strip() + "."


def build_section_id(row, index):
    section = (row.get("section") or "UNKNOWN").replace(" ", "")
    part = row.get("part")
    suffix = f"_p{part}" if part is not None else ""
    # index disambiguates multiple rows for the same section/part
    return f"WHT_{section}{suffix}_{index}"


def build_filer_status(row):
    """
    filer_status enum only has filer/non_filer/any — it has no concept
    of "late filer", which some rows genuinely distinguish via
    late_filer_rate. Rather than lose that distinction or invent an
    enum value, default to ["any"] here (actual rate selection happens
    off the numeric fields at query time, not off this tag) and flag
    rows with a late_filer_rate for manual schema review.
    """
    return ["any"]


def build_chunk(row, index, review_log):
    section_id = build_section_id(row, index)
    clean_text = build_clean_text(row)

    if row.get("late_filer_rate"):
        review_log.append({
            "section_id": section_id,
            "note": "has late_filer_rate — filer_status enum has no "
                    "'late_filer' value, defaulted to ['any']",
            "late_filer_rate": row.get("late_filer_rate"),
        })

    return {
        "source_type": "wht_card",
        "source_document": WHT_SOURCE_DOCUMENT,
        "section_id": section_id,
        "section_title": f"{row.get('section_label') or 'WHT'} — {row.get('description') or section_id}",
        "clean_text": clean_text,
        "date_enacted": WHT_VERSION_DATE,
        "date_amended": WHT_VERSION_DATE,
        "version_date": WHT_VERSION_DATE,
        "needs_verification": WHT_NEEDS_VERIFICATION,
        "priority": WHT_PRIORITY,
        "is_active": True,
        "regime_type": "standard",
        "applies_when": {
            "income_types": [],
            "entity_types": [],
            "filer_status": build_filer_status(row),
            "asset_types": [],
            "conditions": [],
            "province": ["any"],
        },
        "related_sections": {
            "must_retrieve": [],
            "contextual": [row["reference"]] if row.get("reference") else [],
            "amended_by": [],
        },
        "overrides": None,
        "overridden_by": None,
        # keep the raw structured fields too — useful for the actual
        # rate lookup logic in the RAG/computation layer, not just for
        # semantic retrieval
        "structured_fields": {
            "section": row.get("section"),
            "atl_rate": row.get("atl_rate"),
            "non_atl_rate": row.get("non_atl_rate"),
            "late_filer_rate": row.get("late_filer_rate"),
            "part": row.get("part"),
            "part_count": row.get("part_count"),
            "secondary_condition": row.get("secondary_condition"),
        },
        "original_chunk": {**row, "_source_index": index},
    }


def main(input_file, output_file):
    with open(input_file, "r", encoding="utf-8") as f:
        rows = json.load(f)

    print(f"Loaded {len(rows)} WHT rows from {input_file}")

    review_log = []
    chunks = [build_chunk(row, i, review_log) for i, row in enumerate(rows)]

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(chunks)} tagged WHT chunks to {output_file}")

    if review_log:
        review_path = output_file + ".review.jsonl"
        with open(review_path, "w", encoding="utf-8") as f:
            for entry in review_log:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(
            f"\n{len(review_log)} rows have a late_filer_rate but no "
            f"enum slot for it — logged to {review_path} for review. "
            f"These were still tagged (filer_status defaulted to "
            f"['any']), just flagged so you know the distinction exists "
            f"in the data even though the current schema can't express it."
        )

    print("\nSample chunk:")
    print(json.dumps(chunks[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(
            "Usage: python3 build_wht_tags.py "
            "<wht_parsed_chunks.json> <wht_tagged_chunks.json>"
        )
        sys.exit(1)

    main(sys.argv[1], sys.argv[2])