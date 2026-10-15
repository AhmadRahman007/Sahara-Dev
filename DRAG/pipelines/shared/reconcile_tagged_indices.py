"""
One-time repair script.

Your existing *_tagged_chunks.json files were written before the
_source_index fix, so run_tagger() has no reliable way to know which
input chunks they correspond to — without this, it would either
false-skip (old bug) or retag everything from scratch (safe but wasteful).

This script recovers the mapping WITHOUT calling the LLM: each tagged
entry already carries its full original_chunk (including clean_text).
Since tags were appended in strictly increasing original-array order
(the tagger never reorders or skips ahead when it appends), a left-to-
right match of tagged[j].original_chunk.clean_text against
parsed[i].clean_text is exact — even if a few chunks happen to share
identical text (e.g. short repeated boilerplate).

After running this, tagger_agent.py's index-based resume will correctly
recognize every already-tagged chunk and only process what's genuinely
missing — no retagging, no silent gaps.

Usage:
    python3 reconcile_tagged_indices.py \
        processed/parsed/ordinance_parsed_chunks.json \
        processed/tagged/ordinance_tagged_chunks.json

    python3 reconcile_tagged_indices.py \
        processed/parsed/rules_parsed_chunks.json \
        processed/tagged/rules_tagged_chunks.json

Safe to run multiple times — entries that already have _source_index
are left untouched and not rematched.
"""

import json
import sys


def normalize_text(t):
    return (t or "").strip()


def reconcile(parsed_file, tagged_file):
    with open(parsed_file, "r", encoding="utf-8") as f:
        parsed = json.load(f)

    with open(tagged_file, "r", encoding="utf-8") as f:
        tagged = json.load(f)

    print(f"Parsed input: {len(parsed)} chunks")
    print(f"Tagged output: {len(tagged)} entries\n")

    parsed_texts = [normalize_text(c.get("clean_text")) for c in parsed]

    already_indexed = sum(
        1 for tag in tagged
        if isinstance(tag.get("original_chunk"), dict)
        and "_source_index" in tag["original_chunk"]
    )
    if already_indexed:
        print(
            f"{already_indexed} entries already have _source_index — "
            f"leaving those untouched.\n"
        )

    cursor = 0  # next unmatched index in parsed[]
    matched = 0
    unmatched = []

    for j, tag in enumerate(tagged):
        oc = tag.get("original_chunk")
        if not isinstance(oc, dict):
            unmatched.append((j, "no original_chunk"))
            continue

        if "_source_index" in oc:
            # already reconciled in a previous run of this script
            continue

        target_text = normalize_text(oc.get("clean_text"))

        found_index = None
        # search forward from cursor for the next chunk with matching text
        for i in range(cursor, len(parsed)):
            if parsed_texts[i] == target_text:
                found_index = i
                break

        if found_index is None:
            unmatched.append((j, oc.get("section_id") or "unknown"))
            continue

        oc["_source_index"] = found_index
        cursor = found_index + 1
        matched += 1

    with open(tagged_file, "w", encoding="utf-8") as f:
        json.dump(tagged, f, indent=2, ensure_ascii=False)

    print(f"Matched and stamped: {matched}")
    if unmatched:
        print(f"\nCOULD NOT MATCH {len(unmatched)} tagged entries:")
        for j, identifier in unmatched[:20]:
            print(f"  - tagged[{j}]: {identifier}")
        if len(unmatched) > 20:
            print(f"  ... and {len(unmatched) - 20} more")
        print(
            "\nThese entries could not be traced back to a specific input "
            "chunk (usually because clean_text was edited/truncated after "
            "tagging, or the parsed input file has changed since this was "
            "tagged). They are left as-is in the output — not deleted, not "
            "re-tagged automatically. Investigate manually if this list "
            "is large; if it's small it's likely fine to ignore."
        )

    covered_indices = {
        tag["original_chunk"]["_source_index"]
        for tag in tagged
        if isinstance(tag.get("original_chunk"), dict)
        and "_source_index" in tag["original_chunk"]
    }
    remaining = len(parsed) - len(covered_indices)
    print(
        f"\nAfter reconciliation: {len(covered_indices)}/{len(parsed)} "
        f"input chunks are covered by an existing tag. "
        f"{remaining} still need tagging on the next run."
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(
            "Usage: python3 reconcile_tagged_indices.py "
            "<parsed_chunks.json> <tagged_chunks.json>"
        )
        sys.exit(1)

    reconcile(sys.argv[1], sys.argv[2])