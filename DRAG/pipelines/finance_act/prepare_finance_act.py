"""
Prepares Finance Act parsed chunks for LLM tagging via tagger_agent.py.

Unlike the WHT card (pure structured rate rows -> build_wht_tags.py,
no LLM needed), Finance Act items are prose amendment instructions
("for section 2, clause (1A), insert...", "substitute the words...").
Figuring out which entity types / income types / conditions an
amendment affects requires real interpretation of that text, so these
DO need to go through the LLM tagger like ordinance/rules — not a
deterministic builder.

Two gaps versus what tagger_agent.py expects, fixed here:

1. FA chunks have no "source_type" or "section_id" — they use
   "chunk_id" instead (e.g. "5(1)(a)"). Injected here so
   get_chunk_identifier() and the resume/skip logic work correctly.

2. overrides / override_kind are fully derivable from
   target_act + target_section + target_subsection + amendment_type —
   no need to make the model guess something already known
   structurally. Same pattern your SRO chunks already use
   (Build Roadmap Step 4 sets "overrides"/"override_kind" directly from
   parsed metadata, not from an LLM call).

FA_VERSION_DATE mirrors your manifest.json "finance_act" entry.

Usage:
    python3 prepare_finance_act.py \
        processed/finance_act/parsed/fa_parsed_chunks.json \
        processed/finance_act/prepared/fa_prepared_chunks.json
"""

import json
import sys

FA_VERSION_DATE = "2026-06-30"  # mirror manifest.json "finance_act".version_date
FA_SOURCE_DOCUMENT = "Finance Act 2026"


def build_overrides(row):
    target_act = row.get("target_act") or "Income Tax Ordinance"
    target_year = row.get("target_act_year") or ""
    target_section = row.get("target_section") or ""
    target_subsection = row.get("target_subsection") or ""

    base = f"{target_act} {target_year}".strip()
    parts = [target_section, target_subsection]
    location = ", ".join(p for p in parts if p)

    if not location:
        return None
    return f"{base} - {location}".strip(" -")


def prepare_row(row, index):
    prepared = dict(row)

    prepared["source_type"] = "finance_act"
    prepared["source_document"] = FA_SOURCE_DOCUMENT
    prepared["section_id"] = row.get("chunk_id") or f"FA_{index}"
    prepared["version_date"] = FA_VERSION_DATE
    prepared.setdefault("date_enacted", FA_VERSION_DATE)

    overrides = build_overrides(row)
    prepared["overrides"] = overrides
    prepared["override_kind"] = row.get("amendment_type")

    return prepared


def main(input_file, output_file):
    with open(input_file, "r", encoding="utf-8") as f:
        rows = json.load(f)

    print(f"Loaded {len(rows)} Finance Act items from {input_file}")

    missing_clean_text = 0
    missing_target = 0
    prepared = []
    for i, row in enumerate(rows):
        if not (row.get("clean_text") or "").strip():
            missing_clean_text += 1
        if not row.get("target_section"):
            missing_target += 1
        prepared.append(prepare_row(row, i))

    import os
    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(prepared, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(prepared)} prepared chunks to {output_file}")
    if missing_clean_text:
        print(
            f"NOTE: {missing_clean_text} rows have empty/missing clean_text "
            f"— tagger_agent.py will skip these (logged to its own "
            f"empty-text audit file), same as it does for ordinance/rules."
        )
    if missing_target:
        print(
            f"NOTE: {missing_target} rows have no target_section — their "
            f"'overrides' field will be null rather than guessed."
        )

    print("\nSample prepared chunk:")
    print(json.dumps(prepared[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(
            "Usage: python3 prepare_finance_act.py "
            "<fa_parsed_chunks.json> <fa_prepared_chunks.json>"
        )
        sys.exit(1)

    main(sys.argv[1], sys.argv[2])