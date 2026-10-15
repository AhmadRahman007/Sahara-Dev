"""
Parses Finance Act 2026 amendment items (already split into one file per
top-level numbered item by split_finance_act.py) into structured JSON
amendment records -- one record per distinct amending action (insertion,
substitution, omission, addition) found within each item, including its
lettered/numbered sub-items.

Same tiered approach as parse_rules.py:
  Tier 1: main prompt, local model, up to MAX_LOCAL_ATTEMPTS, temperature
          ramp on retries.
  Tier 2: simplified fallback prompt, always attempted if tier 1 is empty.
  Tier 3: optional Gemini escalation (schema-constrained), if
          GEMINI_API_KEY is set.

WHY THIS SCHEMA DIFFERS FROM parse_rules.py's:
Rules chunks are freestanding law: "section_number" + "clause_number" +
"clean_text" fully describes them. Finance Act items are never
freestanding -- every one of them is an INSTRUCTION to change some other
Act, so the schema's primary keys are the amendment's TARGET (which
Act/section/sub-section/clause is being changed) and its TYPE (insert /
substitute / omit / add), not just its own position in the Finance Act.
"amendment_history" (used in Rules for historical superseded wording) is
replaced here by explicit old_text/new_text fields, because a Finance
Act substitution instruction ("for the words X the words Y shall be
substituted") gives BOTH the old and new wording as PRESENT, current
text -- it is not a record of past law, it's the substitution itself.

Reads:  processed/finance_act/items/fa_item_<section>_<item>.txt
        processed/finance_act/fa_items_manifest.json (for target_act /
        gazette_pages metadata to stamp onto every chunk)
Writes: processed/finance_act/parsed/fa_parsed_chunks.json
        processed/finance_act/parsed/fa_empty_items_audit.jsonl
Resumable: skips items already present in the output file (tracked via
the "_source_file" field stamped onto every chunk), saves after every
item.

Run: python3 parse_finance_act.py
"""

import json
import os
import re
import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:3b"

ITEMS_DIR = "processed/finance_act/items"
MANIFEST_FILE = "processed/finance_act/fa_items_manifest.json"
OUTPUT_FILE = "processed/finance_act/parsed/fa_parsed_chunks.json"
STILL_FAILED_FILE = "fa_still_failed_items.txt"
EMPTY_AUDIT_FILE = "processed/finance_act/parsed/fa_empty_items_audit.jsonl"

MAX_LOCAL_ATTEMPTS = 3
RETRY_TEMPERATURES = [0.1, 0.4, 0.7]
NUM_PREDICT = 4096
REQUEST_TIMEOUT_SECONDS = 240


# ============================================================
# PROMPTS
# ============================================================

MAIN_SYSTEM_PROMPT = """
You are a precise legal document parser specialized in Pakistani Finance
Act amendment clauses.

You will receive ONE top-level numbered item from an "Amendments of the
[Act Name]" section of a Finance Act (e.g. item "(9)" under "Amendments
of the Income Tax Ordinance, 2001"). This item is an INSTRUCTION that
changes another Act -- it is never freestanding law itself. Your job is
to extract every distinct amending action inside it as its own chunk.

WHAT COUNTS AS ONE "AMENDING ACTION" (= one chunk):
Each of the following patterns is exactly one action, regardless of how
many lines of quoted new text it contains:
  - "after clause (X), the following new clause shall be inserted" -> insertion
  - "the following new section shall be inserted" -> insertion
  - "for the words/expression X, the words/expression Y shall be substituted" -> substitution
  - "for section X, the following shall be substituted" -> substitution
  - "clause/section X shall be omitted" -> omission
  - "after sub-section (X), the following shall be added" -> addition
  - "in the heading, for X, the expression Y shall be substituted" -> substitution (heading only)

A single top-level item like "(1) in section 2, --" is a CONTAINER for
multiple lettered sub-items (a), (b), (c)... -- each lettered sub-item is
usually its own amending action and therefore its own chunk. Nested
numbered/lettered structure INSIDE a quoted insertion (e.g. a brand new
section 7G's own sub-sections (1), (2), (3)) is NOT a separate amending
action -- it is part of the new_text of the single insertion action that
introduced section 7G. Do not create separate chunks for internal
structure of newly inserted/substituted text; capture it whole in
new_text.

DETERMINING amendment_type:
  "insertion"    -- new clause/section/sub-section/proviso is being added
                    where none existed (triggered by "shall be inserted",
                    "shall be added" when adding a wholly new provision)
  "substitution" -- existing wording, a whole clause, or a whole section
                    is being replaced (triggered by "shall be substituted")
  "omission"     -- existing clause/section is being deleted (triggered by
                    "shall be omitted")
  "renumbering"  -- only a heading/number label changes, no substantive
                    text changes (e.g. "in the heading, for the expression
                    '7E', the expression '7G' shall be substituted" where
                    this is purely a cross-reference renumbering, not new
                    law)
  "other"        -- anything not clearly one of the above

DETERMINING target_section / target_subsection:
  target_section is the section of the OTHER Act being amended, exactly
  as written, e.g. "section 2", "section 6A", "section 100B". Do not
  confuse this with the Finance Act's own item number.
  target_subsection is the finer locus within that section that's
  actually being changed, if stated, e.g. "clause (1A)", "sub-section
  (2)", "the proviso", "the heading", "clause (b) of sub-section (2)".
  Use null if the amendment applies to the whole section with no finer
  locus given (e.g. a full-section substitution).

old_text and new_text:
  For "substitution" actions that swap specific wording ("for the words
  X, the words Y shall be substituted"), extract X into old_text and Y
  into new_text VERBATIM, each without the surrounding quote marks.
  For "insertion"/"addition" actions, old_text is null and new_text is
  the full verbatim text of what is being inserted/added (keep the
  quote marks as written, since these often themselves start with a
  clause number, e.g. "(1AA) \\"algorithmic settlement mechanism\\" means...").
  For "omission" actions, old_text should identify what is omitted
  (e.g. "clause (22A)") and new_text is null.
  For whole-section substitutions ("for section X, the following shall
  be substituted"), old_text is null (the old section's full text is not
  reproduced in a Finance Act -- only its identifier) and new_text is
  the full new section text.

clean_text:
  The full, exact instruction text for this one amending action as
  written in the Finance Act, including its own lettered/numbered
  prefix (e.g. "(a) after clause (1A), the following new clause shall
  be inserted, namely:-- ...").

references_sections:
  Any OTHER section numbers of the target Act (or a different Act)
  that this amendment's new/old text itself refers to, e.g. if the new
  text says "as defined in section 227D of this Ordinance", include
  "227D". Do not include the target_section itself here.

OUTPUT FORMAT (strict):
Return ONLY a valid JSON array. No markdown, no explanation.
Each object must look like:
{
  "item_number": "(1)" or "(9)",
  "sub_item": "(a)" or null,
  "target_section": "section 2",
  "target_subsection": "clause (1A)" or null,
  "amendment_type": "insertion",
  "old_text": null,
  "new_text": "exact new/inserted text, quote marks kept as written",
  "clean_text": "exact instruction text for this one action",
  "references_sections": ["134B"],
  "is_continuation_start": false,
  "is_continuation_end": false
}

Only return [] if this item's text is truly empty or contains no
amending instruction at all (this should be extremely rare -- almost
every top-level item exists specifically to amend something).

SELF-CHECK before returning []:
1. Does the text contain "inserted", "substituted", "omitted", or
   "added"? If yes, this is NOT an empty item -- go back and extract
   chunks.
2. Is the output pure valid JSON (starts with [ ends with ])?
"""

FALLBACK_SYSTEM_PROMPT = """
Output ONLY a valid JSON array. Nothing else.

Extract every distinct amending action (insertion, substitution,
omission, addition) from this Finance Act item. Treat internal
numbering INSIDE a newly inserted/substituted section as part of that
single action's new_text, not as separate actions.

For each action output:
{
  "item_number": "",
  "sub_item": null,
  "target_section": "",
  "target_subsection": null,
  "amendment_type": "",
  "old_text": null,
  "new_text": null,
  "clean_text": "",
  "references_sections": [],
  "is_continuation_start": false,
  "is_continuation_end": false
}

Only return [] if there is truly no amending instruction in the text.
"""


# ============================================================
# I/O HELPERS
# ============================================================

def load_manifest():
    with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def load_item_text(filename):
    path = os.path.join(ITEMS_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def stamp_chunk(chunk, manifest_entry):
    chunk["fa_section"] = manifest_entry["fa_section"]
    chunk["target_act"] = manifest_entry["target_act"]
    chunk["target_act_year"] = manifest_entry["target_act_year"]
    chunk["target_act_citation"] = manifest_entry["target_act_citation"]
    chunk["gazette_pages"] = manifest_entry["gazette_pages"]

    # FIX: mirrors parse_rules.py's stamp_chunk -- fall back to the
    # manifest's own item_number if the model didn't echo one back
    # (e.g. fallback-tier prompt leaves it blank), so every chunk is
    # still traceable to its source item even when the model output is
    # incomplete.
    if not chunk.get("item_number"):
        chunk["item_number"] = manifest_entry["item_number"]

    item_number = chunk.get("item_number")
    sub_item = chunk.get("sub_item")
    if item_number and sub_item:
        chunk["chunk_id"] = f"{manifest_entry['fa_section']}{item_number}{sub_item}"
    elif item_number:
        chunk["chunk_id"] = f"{manifest_entry['fa_section']}{item_number}"
    else:
        chunk["chunk_id"] = None

    chunk.setdefault("old_text", None)
    chunk.setdefault("new_text", None)
    chunk.setdefault("target_subsection", None)
    chunk.setdefault("references_sections", [])
    chunk.setdefault("is_continuation_start", False)
    chunk.setdefault("is_continuation_end", False)

    return chunk


def is_good_chunk(chunk):
    """Return True unless the chunk is clearly empty/junk."""
    if not isinstance(chunk, dict):
        return False
    text = (chunk.get("clean_text") or "").strip()
    if len(text) < 10:
        return False
    if not chunk.get("amendment_type"):
        return False
    return True


def extract_json_array(raw_output):
    if not raw_output:
        return None

    clean = raw_output.strip()

    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        pass

    if "```" in clean:
        for part in clean.split("```"):
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part.startswith("[") and part.endswith("]"):
                try:
                    return json.loads(part)
                except json.JSONDecodeError:
                    pass

    start = clean.find("[")
    end = clean.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidate = clean[start:end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    return None


def salvage_truncated_json_array(raw_output):
    if not raw_output:
        return None
    clean = raw_output.strip()
    start = clean.find("[")
    if start == -1:
        return None
    body = clean[start:]

    in_string = False
    escape = False
    last_complete_obj_end = None
    obj_depth = 0

    for i, ch in enumerate(body):
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            obj_depth += 1
        elif ch == "}":
            obj_depth -= 1
            if obj_depth == 0:
                last_complete_obj_end = i

    if last_complete_obj_end is None:
        return None

    candidate = body[:last_complete_obj_end + 1] + "]"
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None


def call_ollama(system_prompt, item_text, temperature=0.1):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Parse this Finance Act item:\n\n{item_text}"},
        ],
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": NUM_PREDICT,
        },
    }

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
        content = data["message"]["content"]
        done_reason = data.get("done_reason")
        return content, done_reason
    except requests.exceptions.Timeout:
        print(f"    timed out after {REQUEST_TIMEOUT_SECONDS}s")
        return None, None
    except Exception as e:
        print(f"    request error: {e}")
        return None, None


def log_empty_item(filename, item_text, attempts_log):
    """
    Mirrors parse_rules.py's log_empty_page -- every item that ends up
    with zero chunks gets its text and every raw model response logged
    here, so an empty result can be spot-checked instead of just trusted.
    """
    os.makedirs(os.path.dirname(EMPTY_AUDIT_FILE) or ".", exist_ok=True)
    record = {
        "file": filename,
        "item_text_preview": item_text[:1500],
        "attempts": attempts_log,
    }
    with open(EMPTY_AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ============================================================
# OPTIONAL TIER 3 -- GEMINI ESCALATION (only if GEMINI_API_KEY set)
# ============================================================

def try_gemini_escalation(item_text):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        print("    google-genai not installed, skipping escalation")
        return None

    schema = types.Schema(
        type=types.Type.ARRAY,
        items=types.Schema(
            type=types.Type.OBJECT,
            required=["clean_text", "amendment_type"],
            properties={
                "item_number": types.Schema(type=types.Type.STRING),
                "sub_item": types.Schema(type=types.Type.STRING),
                "target_section": types.Schema(type=types.Type.STRING),
                "target_subsection": types.Schema(type=types.Type.STRING),
                "amendment_type": types.Schema(type=types.Type.STRING),
                "old_text": types.Schema(type=types.Type.STRING),
                "new_text": types.Schema(type=types.Type.STRING),
                "clean_text": types.Schema(type=types.Type.STRING),
                "references_sections": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "is_continuation_start": types.Schema(type=types.Type.BOOLEAN),
                "is_continuation_end": types.Schema(type=types.Type.BOOLEAN),
            },
        ),
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"Parse this Finance Act item:\n\n{item_text}",
            config=types.GenerateContentConfig(
                system_instruction=MAIN_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.1,
            ),
        )
        if not response.text:
            print("    Gemini escalation failed: empty response")
            return None
        return json.loads(response.text)
    except Exception as e:
        print(f"    Gemini escalation failed: {e}")
        return None


# ============================================================
# MAIN PARSE LOOP
# ============================================================

def item_likely_has_content(item_text):
    text = item_text.strip()
    if len(text) < 15:
        return False
    signals = [
        r"\bshall be inserted\b",
        r"\bshall be substituted\b",
        r"\bshall be omitted\b",
        r"\bshall be added\b",
        r"\bfollowing new\b",
    ]
    return any(re.search(s, text, re.IGNORECASE) for s in signals)


def parse_item_with_all_tiers(filename):
    try:
        item_text = load_item_text(filename)
    except FileNotFoundError:
        print(f"  -> Item file not found: {filename}")
        return None

    if not item_text.strip():
        print(f"  -> {filename} is empty, skipping")
        return []

    looks_substantive = item_likely_has_content(item_text)
    attempts_log = []

    for attempt in range(1, MAX_LOCAL_ATTEMPTS + 1):
        temperature = RETRY_TEMPERATURES[min(attempt - 1, len(RETRY_TEMPERATURES) - 1)]
        raw, done_reason = call_ollama(MAIN_SYSTEM_PROMPT, item_text, temperature)
        chunks = extract_json_array(raw)

        if chunks is None and done_reason == "length":
            salvaged = salvage_truncated_json_array(raw)
            if salvaged:
                print(f"  -> Attempt {attempt} was truncated at {NUM_PREDICT} tokens; "
                      f"salvaged {len(salvaged)} complete chunk(s)")
                chunks = salvaged

        attempts_log.append({
            "tier": "main", "attempt": attempt, "temperature": temperature,
            "done_reason": done_reason, "raw_output": raw,
        })

        if chunks is not None:
            if chunks == []:
                print(f"  -> Main prompt returned 0 chunks (attempt {attempt})")
                continue
            print(f"  -> Success on attempt {attempt} (main prompt) - {len(chunks)} chunks")
            return chunks
        print(f"  -> JSON parse failed (main prompt, attempt {attempt})")

    raw, done_reason = call_ollama(FALLBACK_SYSTEM_PROMPT, item_text, temperature=0.2)
    chunks = extract_json_array(raw)
    if chunks is None and done_reason == "length":
        salvaged = salvage_truncated_json_array(raw)
        if salvaged:
            print(f"  -> Fallback was truncated; salvaged {len(salvaged)} complete chunk(s)")
            chunks = salvaged

    attempts_log.append({"tier": "fallback", "done_reason": done_reason, "raw_output": raw})

    if chunks is not None:
        if chunks != []:
            print(f"  -> Success with fallback prompt - {len(chunks)} chunks")
            return chunks
        print("  -> Fallback also returned 0 chunks")
    else:
        print("  -> JSON parse failed (fallback prompt)")

    chunks = try_gemini_escalation(item_text)
    if chunks is not None:
        print(f"  -> Success via Gemini escalation - {len(chunks)} chunks")
        return chunks

    # FIX: always log the audit trail before deciding the final outcome,
    # whether we end up accepting empty or flagging for manual review --
    # so every "this item had nothing" call is reviewable, not just
    # trusted (same discipline as parse_rules.py's empty-page audit).
    log_empty_item(filename, item_text, attempts_log)

    if looks_substantive:
        print(f"  -> WARNING: {filename} looks substantive but all tiers "
              f"returned 0 chunks -- flagging for manual review")
        return None  # forces it into still_failed list instead of silently passing

    return []


def load_existing_output():
    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_output(all_chunks):
    os.makedirs(os.path.dirname(OUTPUT_FILE) or ".", exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, indent=2, ensure_ascii=False)


def main():
    manifest = load_manifest()
    print("Parsing Finance Act amendment items")
    print(f"Items to process: {len(manifest)}\n")

    all_chunks = load_existing_output()
    done_files = {c.get("_source_file") for c in all_chunks if c.get("_source_file")}
    remaining = [m for m in manifest if m["file"] not in done_files]

    print(f"Resuming - {len(all_chunks)} chunks already parsed, "
          f"{len(remaining)} items remaining\n")

    still_failed = []

    for i, entry in enumerate(remaining, 1):
        filename = entry["file"]
        print(f"[{i}/{len(remaining)}] Processing {filename}...")

        chunks = parse_item_with_all_tiers(filename)

        # None means every tier failed (missing item file, parse failure
        # on all tiers, or a substantive-looking item that all tiers
        # still returned 0 chunks for) -- flag it, don't try to iterate it.
        if chunks is None:
            print(f"  -> FAILED: {filename}")
            still_failed.append(filename)
            continue

        stamped = []
        for item in chunks:
            candidates = item if isinstance(item, list) else [item]
            for sub in candidates:
                if not isinstance(sub, dict):
                    continue
                stamped_chunk = stamp_chunk(sub, entry)
                stamped_chunk["_source_file"] = filename
                if is_good_chunk(stamped_chunk):
                    stamped.append(stamped_chunk)

        if not stamped:
            print(f"  -> No valid amendment chunks in {filename} (filtered)")
            # Genuinely empty item -- treated as successfully processed.
            continue

        all_chunks.extend(stamped)
        save_output(all_chunks)

    print(f"\nTotal Finance Act chunks: {len(all_chunks)}")

    if still_failed:
        with open(STILL_FAILED_FILE, "w", encoding="utf-8") as f:
            f.write(", ".join(still_failed))
        print(f"{len(still_failed)} items failed: {still_failed}")
        print(f"Saved to {STILL_FAILED_FILE}")
    else:
        print("All items parsed successfully.")

    print(f"\nEmpty-result audit log (review this before trusting any [] item): "
          f"{EMPTY_AUDIT_FILE}")


if __name__ == "__main__":
    main()