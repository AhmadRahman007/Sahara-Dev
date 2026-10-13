"""
Parses Withholding Income Tax Rate Card sections (already split into one
file per section/batch by split_wht_card.py) into structured JSON rate
records -- one record per distinct rate row (one description + its rate
columns + its citation) within each section.

Same tiered approach as parse_rules.py / parse_finance_act.py:
  Tier 1: main prompt, local model, up to MAX_LOCAL_ATTEMPTS, temperature
          ramp on retries.
  Tier 2: simplified fallback prompt, always attempted if tier 1 is empty.
  Tier 3: optional Gemini escalation (schema-constrained), if
          GEMINI_API_KEY is set.

WHY THIS NEEDS AN LLM AT ALL (rather than pure column-position parsing):
The source is a PDF table extracted with layout preserved as whitespace
gaps, not real delimiters. Long cell values wrap across 2-3 physical
lines (e.g. a rate formula split as "Rs 6000 + 11.00% of" / "the
amount" / "exceeding Rs.\n600,000"), and the wrap point shifts depending
on how long each particular row's text happens to be -- there is no
fixed column-width to parse against reliably. Reconstructing "these
three wrapped fragments are one rate value" is exactly the kind of
judgment call suited to a model reading the whole row in context, not a
fixed-width text parser.

SCHEMA NOTES:
  - "description" merges Ancillary Information-A (the main condition
    for this row, e.g. "Where taxable income exceeds Rs. 600,000 but
    does not exceed Rs. 1,200,000") -- kept verbatim, since these are
    often themselves multi-clause conditions that matter for downstream
    matching logic.
  - "secondary_condition" carries Ancillary Information-B when it's a
    distinct qualifier layered on top of the main condition (e.g. "Age
    below 70 years" for the pension section) -- null when that column
    was blank for this row.
  - "atl_rate" / "non_atl_rate" / "late_filer_rate" are kept as WRITTEN
    (e.g. "1.00%", "Rs 6000 + 11.00% of the amount exceeding Rs.
    600,000") rather than parsed into separate numeric fields, since
    many of them are multi-part formulas, not bare percentages, and
    forcing them into a number now would lose information a downstream
    tax-computation step will need to parse itself anyway.
  - "reference" is the citation column, reconstructed as one clean
    string even when it wrapped across lines.

Reads:  processed/wht/items/wht_section_<section>_<part>.txt
        processed/wht/wht_sections_manifest.json (for section_label /
        part metadata to stamp onto every chunk)
Writes: processed/wht/parsed/wht_parsed_chunks.json
        processed/wht/parsed/wht_empty_items_audit.jsonl
Resumable: skips items already present in the output file (tracked via
the "_source_file" field stamped onto every chunk), saves after every
item.c

Run: python3 parse_wht_card.py
"""

import json
import os
import re
import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:3b"

ITEMS_DIR = "processed/wht/items"
MANIFEST_FILE = "processed/wht/wht_sections_manifest.json"
OUTPUT_FILE = "processed/wht/parsed/wht_parsed_chunks.json"
STILL_FAILED_FILE = "wht_still_failed_items.txt"
EMPTY_AUDIT_FILE = "processed/wht/parsed/wht_empty_items_audit.jsonl"

MAX_LOCAL_ATTEMPTS = 3
RETRY_TEMPERATURES = [0.1, 0.4, 0.7]
NUM_PREDICT = 4096
REQUEST_TIMEOUT_SECONDS = 240


# ============================================================
# PROMPTS
# ============================================================

MAIN_SYSTEM_PROMPT = """
You are a precise data extractor specialized in Pakistani Withholding
Income Tax Rate Cards.

You will receive ONE section (or part of a large section) of a rate
card table, extracted from a PDF with layout preserved as whitespace
positioning rather than real table delimiters. The table has these
columns, left to right:
  1. Section       -- the WHT section number (e.g. "148", "149(IA)"),
                       only printed once at the very start of the
                       section, blank for every subsequent row
  2. Section Label  -- a short category name (e.g. "Imports", "Salary"),
                       also only printed once at the start
  3. Ancillary Information-A -- the main condition/description for one
                       specific rate row (e.g. "Goods falling in Part-I,
                       Twelfth Schedule", "Where taxable income exceeds
                       Rs. 600,000 but does not exceed Rs. 1,200,000")
  4. Ancillary Information-B -- a secondary qualifier layered on top of
                       column 3, often blank (e.g. "Age below 70 years")
  5. ATL Rates      -- the rate for taxpayers on the Active Taxpayers List
  6. Non-ATL Rates  -- the rate for taxpayers NOT on the Active Taxpayers
                       List, often blank when column 5 already covers
                       both cases via a formula
  7. Late Filer Rates -- rate for late filers, often blank
  8. Reference for Rates -- the legal citation for this row (e.g.
                       "Part-II of First Schedule read with R.1 of
                       Tenth Schedule")

CRITICAL -- RECONSTRUCTING WRAPPED VALUES:
Because this is plain-text-extracted layout, a single cell's value is
frequently WRAPPED across 2 or more physical lines when it's long. This
is NORMAL and does not mean there are multiple rows. Examples of what
you must join back into ONE value:
  "Rs 6000 + 11.00% of" / "the amount" / "exceeding Rs." / "600,000"
    -> one atl_rate value: "Rs 6000 + 11.00% of the amount exceeding Rs. 600,000"
  "Part-II of First Schedule read with R.1" / "of Tenth Schedule"
    -> one reference value: "Part-II of First Schedule read with R.1 of Tenth Schedule"
  "Where taxable income exceeds Rs. 600,000 but" / "does not exceed Rs. 1,200,000"
    -> one description value: "Where taxable income exceeds Rs. 600,000 but does not exceed Rs. 1,200,000"
Use vertical/column alignment as your guide to which fragments belong
to which column and which row -- fragments that are indented to line up
under the same column heading as each other, appearing consecutively,
belong to the same cell.

WHAT COUNTS AS ONE ROW (= one chunk):
Each distinct Ancillary Information-A description within the section is
one row, together with whatever Ancillary Information-B, rates, and
reference apply specifically to it. A section commonly contains many
rows (e.g. one row per goods category, or one row per income slab).

SECTION AND LABEL:
If this text chunk is a continuation part of a larger section (no
"Section"/"Section Label" text visible at the start because it was
already printed on an earlier, separate part), leave section and
section_label as null in your output -- the calling script already
knows which section this belongs to and will fill them in. Only include
section/section_label in your output if you can actually see them
written at the start of this specific text.

OUTPUT FORMAT (strict):
Return ONLY a valid JSON array. No markdown, no explanation.
Each object must look like:
{
  "section": "148" or null,
  "section_label": "Imports" or null,
  "description": "exact Ancillary Information-A text for this row",
  "secondary_condition": "exact Ancillary Information-B text" or null,
  "atl_rate": "exact ATL rate/formula as written" or null,
  "non_atl_rate": "exact Non-ATL rate/formula as written" or null,
  "late_filer_rate": "exact late filer rate as written" or null,
  "reference": "exact citation text, reconstructed from any wrapped lines"
}

Only return [] if this chunk contains no actual rate row data at all
(e.g. it is entirely blank or boilerplate that slipped through).

SELF-CHECK before returning []:
1. Does the text contain a percentage sign, "Rs.", or a rate formula
   anywhere? If yes, this is NOT empty -- go back and extract rows.
2. Is the output pure valid JSON (starts with [ ends with ])?
"""

FALLBACK_SYSTEM_PROMPT = """
Output ONLY a valid JSON array. Nothing else.

Extract every distinct rate row from this Withholding Income Tax Rate
Card section text. Reconstruct any cell value that was wrapped across
multiple lines into one continuous value (use column alignment as your
guide -- fragments indented under the same position, appearing right
after each other, belong to the same value).

For each row output:
{
  "section": null,
  "section_label": null,
  "description": "",
  "secondary_condition": null,
  "atl_rate": null,
  "non_atl_rate": null,
  "late_filer_rate": null,
  "reference": ""
}

Only return [] if there is truly no rate row data in the text.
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
    # FIX: the model is explicitly told to leave section/section_label
    # null on continuation parts (see prompt) -- backfill from the
    # manifest here so every chunk is traceable and usable downstream
    # regardless of which part of a multi-part section it came from.
    if not chunk.get("section"):
        chunk["section"] = manifest_entry["section"]
    if not chunk.get("section_label"):
        chunk["section_label"] = manifest_entry["section_label"]

    chunk["part"] = manifest_entry["part"]
    chunk["part_count"] = manifest_entry["part_count"]

    chunk.setdefault("secondary_condition", None)
    chunk.setdefault("atl_rate", None)
    chunk.setdefault("non_atl_rate", None)
    chunk.setdefault("late_filer_rate", None)
    chunk.setdefault("reference", None)

    return chunk


def is_good_chunk(chunk):
    """Return True unless the chunk is clearly empty/junk."""
    if not isinstance(chunk, dict):
        return False
    description = (chunk.get("description") or "").strip()
    if len(description) < 5:
        return False
    # A row with no rates and no reference at all is very likely a
    # mis-parse (every real row in this document carries at least one
    # rate or a citation) rather than genuine data.
    has_rate = any(chunk.get(k) for k in ("atl_rate", "non_atl_rate", "late_filer_rate"))
    has_reference = bool((chunk.get("reference") or "").strip())
    if not has_rate and not has_reference:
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
            {"role": "user", "content": f"Parse this Rate Card section:\n\n{item_text}"},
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
    Mirrors parse_rules.py's log_empty_page / parse_finance_act.py's
    log_empty_item -- every item that ends up with zero chunks gets its
    text and every raw model response logged here, so an empty result
    can be spot-checked instead of just trusted.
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
            required=["description"],
            properties={
                "section": types.Schema(type=types.Type.STRING),
                "section_label": types.Schema(type=types.Type.STRING),
                "description": types.Schema(type=types.Type.STRING),
                "secondary_condition": types.Schema(type=types.Type.STRING),
                "atl_rate": types.Schema(type=types.Type.STRING),
                "non_atl_rate": types.Schema(type=types.Type.STRING),
                "late_filer_rate": types.Schema(type=types.Type.STRING),
                "reference": types.Schema(type=types.Type.STRING),
            },
        ),
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"Parse this Rate Card section:\n\n{item_text}",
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
    if len(text) < 10:
        return False
    signals = [
        r"\d+(\.\d+)?%",
        r"\bRs\.?\s*\d",
        r"\bSchedule\b",
        r"\bDivision\b",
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
    print("Parsing WHT Rate Card sections")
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
            print(f"  -> No valid rate rows in {filename} (filtered)")
            continue

        all_chunks.extend(stamped)
        save_output(all_chunks)

    print(f"\nTotal WHT Rate Card chunks: {len(all_chunks)}")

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