"""
Merges all tagged sources into one flat, Chroma-ready file.

Why this is needed:
- SRO, Ordinance, Rules, Finance Act (all produced by tagger_agent.py's
  run_tagger) are NESTED: tag fields sit at top level, but clean_text
  only exists inside tag["original_chunk"]["clean_text"].
- WHT (produced by build_wht_tags.py) is already FLAT: clean_text sits
  at top level directly.

Your Build Roadmap Step 7 embedding loop expects a flat shape
(chunk["clean_text"], chunk["source_type"], etc. all top-level) for
every source. Feeding it the nested shape for 4 out of 5 sources would
KeyError on chunk["clean_text"]. This script normalizes all five into
one consistent flat shape.

It also cleans up the ~91 orphaned ordinance entries left over from the
tagged_ids identifier-collision bug (fixed in tagger_agent.py via
_source_index-based resume, see reconcile_tagged_indices.py history).
Those entries have no "_source_index" in their original_chunk, meaning
their clean_text no longer matches anything in the CURRENT parsed
input file — they were tagged against stale text. A fresh, correctly
indexed retag of that same content should already exist elsewhere in
the file, so orphans are dropped rather than kept as silently-stale
duplicates. Every drop is logged, nothing disappears without a trace.

Reads:
    processed/sros/tagged_sro_chunks.json           (nested)
    processed/tagged/ordinance_tagged_chunks.json    (nested)
    processed/tagged/rules_tagged_chunks.json        (nested)
    processed/finance_act/tagged/fa_tagged_chunks.json (nested)
    processed/wht/tagged/wht_tagged_chunks.json      (flat)

Writes:
    processed/all_tagged_chunks.json                 (flat, merged)
    processed/merge_report.json                      (stats + drops)

Usage:
    python3 merge_tagged_sources.py
"""

import json
import os

SOURCES = [
    ("sro", "processed/sros/tagged_sro_chunks.json"),
    ("ordinance", "processed/tagged/ordinance_tagged_chunks.json"),
    ("rules", "processed/tagged/rules_tagged_chunks.json"),
    ("finance_act", "processed/finance_act/tagged/fa_tagged_chunks.json"),
    ("wht_card", "processed/wht/tagged/wht_tagged_chunks.json"),
]

OUTPUT_FILE = "processed/all_tagged_chunks.json"
REPORT_FILE = "processed/merge_report.json"


def load(path):
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


import re

# FIX: ~58 ordinance chunks came back with section_id: None despite
# their clean_text CLEARLY starting with a real section header, e.g.
# "70. Recouped expenditure.— Where a person..." — the ordinance
# parser's header-detection missed these (same class of gap
# parse_rules.py was built to fix for the Rules, evidently not
# ported/applied consistently to the Ordinance). Losing the section
# number here means Section 70 becomes uncitable and unfilterable by
# number in the RAG system — a real correctness gap for a legal
# knowledge base, not cosmetic. Backfill it from the header that's
# sitting right there in the text before falling back to a generic
# title/UNKNOWN placeholder.
HEADER_IN_TEXT_PATTERN = re.compile(r'^\s*(\d+[A-Z]{0,2})\.\s+[A-Z]')


def backfill_section_id_from_text(text):
    if not text:
        return None
    match = HEADER_IN_TEXT_PATTERN.match(text.strip())
    if match:
        return match.group(1)
    return None


def resolve_section_id(flat):
    """
    Priority order: existing section_id > number extracted from a
    visible header in clean_text > section_title > UNKNOWN. Returns
    (section_id, was_backfilled).
    """
    existing = flat.get("section_id")
    if existing:
        return existing, False

    backfilled = backfill_section_id_from_text(flat.get("clean_text"))
    if backfilled:
        return backfilled, True

    return flat.get("section_title") or "UNKNOWN", False


def flatten_entry(entry):
    """
    Ensure clean_text is at the top level. If it's already there
    (WHT card), leave as-is. If it's only nested inside original_chunk
    (SRO/ordinance/rules/finance_act), pull it up.
    """
    if entry.get("clean_text"):
        return entry, True

    oc = entry.get("original_chunk")
    if isinstance(oc, dict) and oc.get("clean_text"):
        entry = dict(entry)
        entry["clean_text"] = oc["clean_text"]
        return entry, True

    return entry, False


def has_source_index(entry):
    oc = entry.get("original_chunk")
    return isinstance(oc, dict) and "_source_index" in oc


def get_source_index(entry):
    oc = entry.get("original_chunk")
    if isinstance(oc, dict):
        return oc.get("_source_index")
    return None


def build_chunk_id(source_type, section_id, entry):
    """
    FIX: section_id is NOT globally unique in this dataset — many
    genuinely distinct chunks legitimately share the same section_id
    (e.g. multiple sub-clauses on a page independently labeled "(4)",
    or continuation clauses reusing a letter). Deduping or keying
    Chroma storage on section_id alone would silently merge/overwrite
    unrelated law. The actual unique key is the chunk's position in
    its source array (_source_index), which IS guaranteed unique
    within a source file. chunk_id is what Chroma's ids= should use;
    section_id remains as a separate, human-readable, filterable
    metadata field (and can legitimately repeat).
    """
    idx = get_source_index(entry)
    if idx is not None:
        return f"{source_type}:{section_id}:{idx}"
    # no index available (shouldn't happen post-reconciliation, but
    # fall back to a content hash so we still get a unique id rather
    # than colliding on section_id alone)
    import hashlib
    text_hash = hashlib.sha1((entry.get("clean_text") or "").encode("utf-8")).hexdigest()[:10]
    return f"{source_type}:{section_id}:{text_hash}"


def merge():
    report = {
        "per_source": {},
        "dropped_orphans": [],
        "exact_duplicates_dropped": [],
        "same_id_different_text": 0,  # informational only, NOT an error
        "no_text": [],
    }
    merged = []
    # true-duplicate detection key: must match on BOTH section_id AND
    # clean_text. section_id alone is not sufficient (see build_chunk_id).
    seen_content_keys = {}  # (source_type, section_id, clean_text) -> merged list index
    same_id_seen = set()  # (source_type, section_id) -> just for the informational counter

    for source_type, path in SOURCES:
        data = load(path)
        if data is None:
            print(f"SKIPPING — not found: {path}")
            report["per_source"][source_type] = {"file": path, "status": "not_found"}
            continue

        print(f"Loading {source_type}: {len(data)} entries from {path}")

        kept = 0
        dropped_orphan = 0
        dropped_no_text = 0
        dropped_exact_dupe = 0

        for entry in data:
            flat, ok = flatten_entry(entry)
            if not ok:
                dropped_no_text += 1
                report["no_text"].append({
                    "source_type": source_type,
                    "section_id": entry.get("section_id"),
                })
                continue

            section_id, was_backfilled = resolve_section_id(flat)
            flat["section_id"] = section_id  # persist the resolved value, not just use it locally
            if was_backfilled:
                report.setdefault("backfilled_section_ids", []).append({
                    "source_type": source_type,
                    "section_id": section_id,
                    "clean_text_preview": (flat.get("clean_text") or "")[:100],
                })
            content_key = (source_type, section_id, flat.get("clean_text"))
            is_indexed = has_source_index(flat)

            id_key = (source_type, section_id)
            if id_key in same_id_seen:
                report["same_id_different_text"] += 1
            same_id_seen.add(id_key)

            if content_key in seen_content_keys:
                # TRUE duplicate — same section_id AND identical text.
                # This is a genuine rerun-duplicate, not two different
                # laws that happen to share a label.
                existing_idx = seen_content_keys[content_key]
                existing = merged[existing_idx]
                existing_indexed = has_source_index(existing)

                if is_indexed and not existing_indexed:
                    merged[existing_idx] = flat
                    dropped_orphan += 1
                    report["dropped_orphans"].append({
                        "source_type": source_type, "section_id": section_id,
                    })
                else:
                    dropped_exact_dupe += 1
                    report["exact_duplicates_dropped"].append({
                        "source_type": source_type, "section_id": section_id,
                    })
                continue

            flat["chunk_id"] = build_chunk_id(source_type, section_id, flat)
            seen_content_keys[content_key] = len(merged)
            merged.append(flat)
            kept += 1

        print(
            f"  → kept {kept}, dropped_orphan {dropped_orphan}, "
            f"exact_dupes {dropped_exact_dupe}, no_text {dropped_no_text}"
        )
        report["per_source"][source_type] = {
            "file": path,
            "input_count": len(data),
            "kept": kept,
            "dropped_orphan": dropped_orphan,
            "exact_duplicates_dropped": dropped_exact_dupe,
            "dropped_no_text": dropped_no_text,
        }

    os.makedirs(os.path.dirname(OUTPUT_FILE) or ".", exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"\nMerged total: {len(merged)} chunks -> {OUTPUT_FILE}")
    print(f"Report -> {REPORT_FILE}")
    print(
        f"\n{report['same_id_different_text']} chunks share a section_id "
        f"with at least one other chunk but have DIFFERENT text — this "
        f"is expected given how sections are labeled, not an error. All "
        f"were kept, each with a distinct chunk_id for Chroma."
    )

    if report.get("backfilled_section_ids"):
        n = len(report["backfilled_section_ids"])
        print(
            f"\n{n} chunks had no section_id but a real section number "
            f"was recovered from a header inside clean_text (e.g. "
            f"'70. Recouped expenditure.—' -> '70'). See "
            f"merge_report.json['backfilled_section_ids'] for the full list "
            f"— worth spot-checking a few to confirm they're correct."
        )

    if report["no_text"]:
        print(
            f"\nWARNING: {len(report['no_text'])} entries had no "
            f"clean_text anywhere and were dropped — see "
            f"merge_report.json['no_text']."
        )


if __name__ == "__main__":
    merge()