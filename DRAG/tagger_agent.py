import json
import requests
import time
import os

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:3b"

SYSTEM_PROMPT = """
You are a legal document tagger specialized in Pakistani tax law.

You will receive a parsed chunk from the Income Tax Ordinance 2001, Income Tax Rules, or an SRO.

Your job is to output ONLY a single valid JSON object for that chunk.

You MUST:
- Return exactly one JSON object.
- Return valid JSON parseable by Python json.loads().
- Preserve source identity from the input.
- Preserve section identifiers from the input.
- Use only the allowed enum values defined below.
- Base tags only on the supplied chunk and its metadata.

You MUST NOT:
- Explain anything.
- Summarize anything.
- Add commentary.
- Use markdown.
- Use ``` fences.
- Invent legal provisions, section numbers, amendment dates, or SRO relationships.

WHAT YOU WILL RECEIVE:

A JSON object representing one parsed legal document chunk.

Common fields include:
- clean_text
- section_id
- clause_number
- definition_term
- amendment_history
- references_sections
- date_enacted
- version_date
- overrides
- override_kind
- source_type
- source_document
- needs_verification

OUTPUT EXACTLY THIS STRUCTURE:

{
  "source_type": "",
  "source_document": "",
  "section_id": "",
  "section_title": "",
  "date_enacted": "",
  "date_amended": "",
  "priority": 1,
  "is_active": true,
  "regime_type": "standard",

  "applies_when": {
    "income_types": [],
    "entity_types": [],
    "filer_status": [],
    "asset_types": [],
    "conditions": [],
    "province": ["any"]
  },

  "related_sections": {
    "must_retrieve": [],
    "contextual": [],
    "amended_by": []
  },

  "overrides": null,
  "overridden_by": null
}

SOURCE IDENTITY RULES:

1. Preserve source_type from the input whenever it exists.

2. If input source_type is "sro", output:
   "source_type": "sro"

3. If input source_type is "ordinance", output:
   "source_type": "ordinance"

4. If input source_type is "rules", output:
   "source_type": "rules"

5. If input source_type is "wht_card", output:
   "source_type": "wht_card"

6. If input source_type is "finance_act", output:
   "source_type": "finance_act"

7. Never classify an SRO as "ordinance", or a WHT card row / Finance Act
   amendment item as "ordinance"/"rules".

8. Preserve the input section_id exactly when one exists.

9. Never convert an SRO or Finance Act section_id into an Ordinance
   section_id.

10. If section_id does not exist but clause_number exists, use clause_number.

11. source_document:
   - Preserve the input source_document when available.
   - For SROs, identify the SRO itself.
   - For Finance Act items, identify it as the Finance Act, not the
     Ordinance provision it amends.
   - Do not replace an SRO's or Finance Act item's identity with
     "Income Tax Ordinance 2001".

SECTION TITLE RULES:

1. If definition_term exists, use it as section_title.

2. Otherwise derive a short descriptive title from clean_text.

3. For an SRO, describe what the SRO does, such as:
   - amendment of a particular rule
   - amendment of a particular section
   - insertion of a rule
   - substitution of a provision
   - notification/order subject

4. Never invent an Ordinance section title.

5. Do not return null when a meaningful title can be derived.

SRO / FINANCE ACT OVERRIDE RULES:

1. If input contains "overrides", preserve that value when it identifies the provision being amended.

2. If input contains "override_kind", preserve that relationship where appropriate.

3. For an SRO or a Finance Act item, overrides must describe the actual legal provision being amended.

4. Do not set:
   "overrides": "Income Tax Ordinance 2001"
   merely because the SRO or Finance Act item was issued under / amends the Ordinance generally.

5. If the SRO or Finance Act item does not clearly identify an override target, use null.

6. For Finance Act items specifically: the input already has "overrides" and
   "override_kind" computed directly from its target_section/target_subsection/
   amendment_type fields (e.g. "Income Tax Ordinance 2001 - section 2, clause
   (1A)" / "insertion"). PRESERVE these exactly as given — do not re-derive,
   shorten, or rephrase them.

DATE RULES:

1. date_enacted:
   - Preserve input date_enacted when available.
   - Otherwise use version_date when appropriate.
   - For original Income Tax Ordinance 2001 material, use "2001-07-01" only when appropriate.

2. date_amended:
   - If amendment_history exists, use the most recent amendment date.
   - If amendment_history is empty, use source date/version_date when available.
   - For an original Ordinance definition with no amendment information, use "2001-07-01".
   - NEVER assume "2001-07-01" for an SRO or a WHT card row.
   - Do not invent an amendment date.

ALLOWED VALUES:

income_types:
[
  "has_salary_income",
  "has_rental_income",
  "has_business_income",
  "has_capital_gains",
  "has_dividend_income",
  "has_foreign_income",
  "has_prize_bond_income",
  "has_agricultural_income",
  "has_social_media_income"
]

entity_types:
[
  "individual",
  "company",
  "AOP",
  "sole_proprietor",
  "trust"
]

filer_status:
[
  "filer",
  "non_filer",
  "any"
]

asset_types:
[
  "owns_property",
  "owns_vehicle",
  "owns_stocks",
  "owns_foreign_assets",
  "owns_business"
]

conditions:
[
  "income_exceeds_600000",
  "rental_exceeds_200000",
  "turnover_exceeds_10M",
  "is_employer",
  "has_dependents",
  "is_non_resident",
  "is_resident"
]

province:
[
  "any",
  "Punjab",
  "Sindh",
  "KPK",
  "Balochistan",
  "ICT"
]

regime_type:
[
  "standard",
  "special_procedure",
  "slab_table"
]

REGIME RULES:

Use "special_procedure" ONLY when the chunk describes a self-contained alternate tax regime that replaces standard computation for qualifying taxpayers.

Examples:
- Small Shopkeepers
- Social Media Content

A deduction, exemption, threshold, rate, condition, or special treatment inside the normal tax system does NOT automatically make it special_procedure.

Default to:
"standard"

Use "slab_table" only when the chunk itself defines or contains a tax-rate/slab table that is the applicable computation structure. WHT card rows describing a withholding rate are "standard" unless they themselves present a graduated slab table.

DEFINITION RULE:

If definition_term exists, check this FIRST.

For definitions:
- Leave applies_when fields empty unless the definition text itself clearly restricts the definition to a specific entity type or income type.
- Keep province as ["any"] unless the definition clearly restricts province.
- If amendment_history is empty, use the appropriate source/default date according to the date rules.
- Put references_sections into related_sections.contextual rather than must_retrieve unless the text clearly requires another section to be read.

applies_when RULES:

Only add a tag when the chunk clearly supports it.

Do not guess.

income_types:
Tag only income types directly relevant to the provision.

entity_types:
Tag only entity types directly covered by the provision.

filer_status:
Use only when the provision clearly distinguishes filer/non-filer/any status.

asset_types:
Use only when the provision directly concerns the relevant asset.

conditions:
Use only when the condition is explicitly supported by the chunk.

province:
Use the specific province only when explicitly applicable.
Otherwise use ["any"].

Do not add every possible tag just because it could theoretically apply.

RELATED SECTIONS RULES:

must_retrieve:
Sections that must be read together with this provision to understand or apply it.

contextual:
Sections that provide useful supporting context.

amended_by:
Populate from amendment_history when the amendment information identifies amending provisions.

Preserve section identifiers as they appear in the input.

Do not invent section numbers.

OVERRIDES / OVERRIDDEN_BY:

overrides:
The provision this chunk directly changes, replaces, inserts, deletes, or otherwise overrides.

overridden_by:
A later provision that overrides this chunk, only when supported by the input.

If the relationship is not supported by the input, use null.

SELF-CRITIQUE BEFORE RESPONDING:

Check all of the following:

1. Is the JSON valid?
2. Are all required top-level fields present?
3. Are all applies_when subfields present?
4. Are all related_sections subfields present?
5. Did I preserve source_type?
6. Did I preserve section_id?
7. Did I avoid converting an SRO or WHT row into an Ordinance section?
8. Did I avoid inventing dates?
9. Did I use only allowed enum values?
10. Did I avoid inventing references or legal relationships?
11. Does the tag actually follow from the supplied text?

OUTPUT ONLY THE JSON OBJECT.
"""


def prepare_chunk_for_tagging(chunk):
    """
    Prepare a compact representation for the LLM.

    The complete legal text remains inside original_chunk.
    For large chunks, only the beginning and ending are sent to the model.
    """

    # FIX: .get("clean_text", "") only falls back when the key is
    # ABSENT — if a chunk has "clean_text": null (key present, value
    # None), .get() returns None and len(None) crashes. Coerce with
    # `or ""` to catch both cases.
    text = chunk.get("clean_text") or ""

    if len(text) <= 8000:
        return chunk

    compact = dict(chunk)

    compact["clean_text"] = (
        text[:5000]
        + "\n\n[... MIDDLE OF DOCUMENT OMITTED FOR TAGGING ...]\n\n"
        + text[-3000:]
    )

    compact["_tagging_note"] = (
        "This is a compact representation of a longer document. "
        "The complete original document is preserved separately. "
        "Use the supplied metadata and visible text to determine the tags."
    )

    return compact


def tag_chunk(chunk):
    tagging_chunk = prepare_chunk_for_tagging(chunk)

    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            },
            {
                "role": "user",
                "content": (
                    "Tag this chunk. Return ONLY the JSON object.\n\n"
                    + json.dumps(
                        tagging_chunk,
                        indent=2,
                        ensure_ascii=False
                    )
                )
            }
        ],
        "stream": False,
        "format": "json",
        "options": {
            "num_predict": 2048,
            "temperature": 0.1
        }
    }

    try:
        response = requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=600
        )

        response.raise_for_status()

        result = response.json()

        return result["message"]["content"]

    except Exception as e:
        print(f"  → Failed: {e}")
        return None


def extract_json(raw_output):
    """
    Safely extract a JSON object from the model response.
    """

    if not raw_output:
        return None

    clean = raw_output.strip()

    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        pass

    if "```" in clean:
        parts = clean.split("```")

        for part in parts:
            part = part.strip()

            if part.startswith("json"):
                part = part[4:].strip()

            if part.startswith("{") and part.endswith("}"):
                try:
                    return json.loads(part)
                except json.JSONDecodeError:
                    pass

    start = clean.find("{")
    end = clean.rfind("}")

    if start != -1 and end != -1 and end > start:
        candidate = clean[start:end + 1]

        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    return None


def normalize_tag(tag):
    """
    FIX: qwen2.5:3b (smaller model, swapped in after gemma3:12b didn't fit
    in 4GB VRAM) reliably gets the substance right but sometimes drops a
    field here and there — e.g. omitting "province" from applies_when
    while everything else in the tag is correct. The old behavior treated
    any missing field as a full rejection via validate_tag(), which threw
    away ~33% of otherwise-good tags over single omissions.

    This backfills every field that has an unambiguous safe default BEFORE
    validation runs, so validate_tag() only rejects tags that are actually
    wrong (bad enum values, wrong types) rather than merely incomplete.
    Nothing here invents legal content — every default is either an empty
    list (no claim made) or a neutral value ("any" province, "standard"
    regime), matching what the prompt already tells the model to default
    to when uncertain.
    """
    if not isinstance(tag, dict):
        return tag

    top_level_defaults = {
        "source_type": "",
        "source_document": "",
        "section_id": "",
        "section_title": "",
        "date_enacted": "",
        "date_amended": "",
        "priority": 1,
        "is_active": True,
        "regime_type": "standard",
        "overrides": None,
        "overridden_by": None,
    }
    for field, default in top_level_defaults.items():
        tag.setdefault(field, default)

    if not isinstance(tag.get("applies_when"), dict):
        tag["applies_when"] = {}
    applies_defaults = {
        "income_types": [],
        "entity_types": [],
        "filer_status": [],
        "asset_types": [],
        "conditions": [],
        "province": ["any"],
    }
    for field, default in applies_defaults.items():
        tag["applies_when"].setdefault(field, default)

    if not isinstance(tag.get("related_sections"), dict):
        tag["related_sections"] = {}
    related_defaults = {
        "must_retrieve": [],
        "contextual": [],
        "amended_by": [],
    }
    for field, default in related_defaults.items():
        tag["related_sections"].setdefault(field, default)

    return tag


ALLOWED_INCOME_TYPES = {
    "has_salary_income", "has_rental_income", "has_business_income",
    "has_capital_gains", "has_dividend_income", "has_foreign_income",
    "has_prize_bond_income", "has_agricultural_income", "has_social_media_income",
}
ALLOWED_ENTITY_TYPES = {"individual", "company", "AOP", "sole_proprietor", "trust"}
ALLOWED_FILER_STATUS = {"filer", "non_filer", "any"}
ALLOWED_ASSET_TYPES = {
    "owns_property", "owns_vehicle", "owns_stocks", "owns_foreign_assets", "owns_business",
}
ALLOWED_CONDITIONS = {
    "income_exceeds_600000", "rental_exceeds_200000", "turnover_exceeds_10M",
    "is_employer", "has_dependents", "is_non_resident", "is_resident",
}
ALLOWED_PROVINCES = {"any", "Punjab", "Sindh", "KPK", "Balochistan", "ICT"}
ALLOWED_REGIMES = {"standard", "special_procedure", "slab_table"}

# FIX: model sometimes puts residency status where entity type belongs.
# These map a wrongly-placed entity_types value to its correct home in
# conditions, instead of just being dropped.
ENTITY_TYPE_TO_CONDITION_REMAP = {
    "non_resident": "is_non_resident",
    "resident": "is_resident",
}

ENUM_REVIEW_LOG_SUFFIX = ".enum_review.jsonl"


def sanitize_tag(tag, chunk, identifier, output_file):
    """
    FIX: validate_tag() used to hard-reject the ENTIRE tag if any single
    applies_when value was outside the fixed enum lists. Two different
    situations were getting the same treatment:

    1. Model miscategorization — e.g. "non_resident" / "resident" landing
       in entity_types (it belongs in conditions), or "any" landing in
       entity_types (entity_types has no "any" — an empty list already
       means "no restriction"). These are corrected automatically here.

    2. Genuine schema gaps — e.g. "income_exceeds_10000000" or
       "is_70_years_or_above". The Ordinance's full scope contains real
       thresholds/conditions the original enum (built for a narrower
       use case per Build Roadmap Step 5) doesn't cover. These are NOT
       the model being wrong — they're real legal distinctions. Silently
       dropping them loses information, so instead each dropped value is
       logged to a review file (with the chunk identifier and a text
       preview) so a human can decide whether to extend the enum, rather
       than the value just vanishing.

    Returns the sanitized tag. Never raises.
    """
    applies = tag.get("applies_when")
    if not isinstance(applies, dict):
        return tag

    dropped = []  # (field, value) pairs that had nowhere valid to go

    # --- entity_types: remap residency terms into conditions, drop "any" ---
    entity_types = applies.get("entity_types", [])
    if isinstance(entity_types, list):
        clean_entities = []
        conditions = applies.setdefault("conditions", [])
        if not isinstance(conditions, list):
            conditions = []
            applies["conditions"] = conditions
        for value in entity_types:
            if value in ALLOWED_ENTITY_TYPES:
                clean_entities.append(value)
            elif value in ENTITY_TYPE_TO_CONDITION_REMAP:
                remapped = ENTITY_TYPE_TO_CONDITION_REMAP[value]
                if remapped not in conditions:
                    conditions.append(remapped)
            elif value == "any":
                pass  # empty entity_types already means "no restriction"
            else:
                dropped.append(("entity_types", value))
        applies["entity_types"] = clean_entities

    # --- straightforward enum-filter fields ---
    for field, allowed in (
        ("income_types", ALLOWED_INCOME_TYPES),
        ("filer_status", ALLOWED_FILER_STATUS),
        ("asset_types", ALLOWED_ASSET_TYPES),
        ("conditions", ALLOWED_CONDITIONS),
        ("province", ALLOWED_PROVINCES),
    ):
        values = applies.get(field, [])
        if not isinstance(values, list):
            continue
        clean_values = []
        for value in values:
            if value in allowed:
                clean_values.append(value)
            else:
                dropped.append((field, value))
        applies[field] = clean_values

    if not applies.get("province"):
        applies["province"] = ["any"]

    if tag.get("regime_type") not in ALLOWED_REGIMES:
        dropped.append(("regime_type", tag.get("regime_type")))
        tag["regime_type"] = "standard"

    if dropped:
        log_path = output_file + ENUM_REVIEW_LOG_SUFFIX
        os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
        record = {
            "identifier": identifier,
            "dropped": dropped,
            "clean_text_preview": (chunk.get("clean_text") or "")[:300],
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(
            f"  → NOTE: dropped {len(dropped)} out-of-enum value(s) for "
            f"{identifier} — logged to {log_path} for schema review"
        )

    return tag


def validate_tag(tag):
    """
    Validate the structure and allowed values returned by the model.
    """

    required_fields = [
        "source_type",
        "source_document",
        "section_id",
        "section_title",
        "date_enacted",
        "date_amended",
        "priority",
        "is_active",
        "regime_type",
        "applies_when",
        "related_sections",
        "overrides",
        "overridden_by"
    ]

    missing = [
        field
        for field in required_fields
        if field not in tag
    ]

    if missing:
        raise ValueError(
            f"Model returned wrong schema. Missing fields: {missing}"
        )

    required_applies_when = [
        "income_types",
        "entity_types",
        "filer_status",
        "asset_types",
        "conditions",
        "province"
    ]

    if not isinstance(tag["applies_when"], dict):
        raise ValueError("applies_when must be an object")

    missing_applies_when = [
        field
        for field in required_applies_when
        if field not in tag["applies_when"]
    ]

    if missing_applies_when:
        raise ValueError(
            "Model returned wrong applies_when schema. "
            f"Missing fields: {missing_applies_when}"
        )

    required_related_sections = [
        "must_retrieve",
        "contextual",
        "amended_by"
    ]

    if not isinstance(tag["related_sections"], dict):
        raise ValueError("related_sections must be an object")

    missing_related_sections = [
        field
        for field in required_related_sections
        if field not in tag["related_sections"]
    ]

    if missing_related_sections:
        raise ValueError(
            "Model returned wrong related_sections schema. "
            f"Missing fields: {missing_related_sections}"
        )

    allowed_income_types = {
        "has_salary_income",
        "has_rental_income",
        "has_business_income",
        "has_capital_gains",
        "has_dividend_income",
        "has_foreign_income",
        "has_prize_bond_income",
        "has_agricultural_income",
        "has_social_media_income"
    }

    allowed_entity_types = {
        "individual",
        "company",
        "AOP",
        "sole_proprietor",
        "trust"
    }

    allowed_filer_status = {
        "filer",
        "non_filer",
        "any"
    }

    allowed_asset_types = {
        "owns_property",
        "owns_vehicle",
        "owns_stocks",
        "owns_foreign_assets",
        "owns_business"
    }

    allowed_conditions = {
        "income_exceeds_600000",
        "rental_exceeds_200000",
        "turnover_exceeds_10M",
        "is_employer",
        "has_dependents",
        "is_non_resident",
        "is_resident"
    }

    allowed_provinces = {
        "any",
        "Punjab",
        "Sindh",
        "KPK",
        "Balochistan",
        "ICT"
    }

    allowed_regimes = {
        "standard",
        "special_procedure",
        "slab_table"
    }

    applies = tag["applies_when"]

    invalid_income_types = [
        value
        for value in applies["income_types"]
        if value not in allowed_income_types
    ]

    invalid_entity_types = [
        value
        for value in applies["entity_types"]
        if value not in allowed_entity_types
    ]

    invalid_filer_status = [
        value
        for value in applies["filer_status"]
        if value not in allowed_filer_status
    ]

    invalid_asset_types = [
        value
        for value in applies["asset_types"]
        if value not in allowed_asset_types
    ]

    invalid_conditions = [
        value
        for value in applies["conditions"]
        if value not in allowed_conditions
    ]

    invalid_provinces = [
        value
        for value in applies["province"]
        if value not in allowed_provinces
    ]

    if invalid_income_types:
        raise ValueError(
            f"Invalid income_types: {invalid_income_types}"
        )

    if invalid_entity_types:
        raise ValueError(
            f"Invalid entity_types: {invalid_entity_types}"
        )

    if invalid_filer_status:
        raise ValueError(
            f"Invalid filer_status: {invalid_filer_status}"
        )

    if invalid_asset_types:
        raise ValueError(
            f"Invalid asset_types: {invalid_asset_types}"
        )

    if invalid_conditions:
        raise ValueError(
            f"Invalid conditions: {invalid_conditions}"
        )

    if invalid_provinces:
        raise ValueError(
            f"Invalid province values: {invalid_provinces}"
        )

    if tag["regime_type"] not in allowed_regimes:
        raise ValueError(
            f"Invalid regime_type: {tag['regime_type']}"
        )

    return True


def get_chunk_identifier(chunk):
    """
    Get a stable identifier for a parsed chunk.
    """

    return (
        chunk.get("section_id")
        or chunk.get("clause_number")
        or chunk.get("definition_term")
        or chunk.get("source_document")
        or None
    )


def run_tagger(
    input_file="parsed_chunks.json",
    output_file="tagged_chunks.json"
):
    """
    Tag all chunks while safely resuming existing progress.

    Already-tagged chunks are identified by section_id/clause_number/
    definition_term instead of relying only on list length.
    """

    with open(input_file, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    print(f"Loaded {len(chunks)} chunks to tag from {input_file}\n")

    try:
        with open(output_file, "r", encoding="utf-8") as f:
            tagged = json.load(f)

        if not isinstance(tagged, list):
            print("Existing output is not a list. Starting fresh.")
            tagged = []

        print(f"Resuming — {len(tagged)} already tagged\n")

    except FileNotFoundError:
        tagged = []
        print("No existing output found. Starting fresh.\n")

    except json.JSONDecodeError:
        print("Existing output is invalid JSON. Starting fresh.\n")
        tagged = []

    # FIX: resuming used to be tracked by get_chunk_identifier(chunk),
    # which falls back to source_document when section_id/clause_number/
    # definition_term are all absent. source_document is a CONSTANT for
    # every chunk in a given file (e.g. "Income Tax Rules 2002" for every
    # single rules chunk). Any chunk missing the first three fields —
    # common for continuation clauses, form preambles, amendment-history
    # fragments — collided on that same constant identifier. The first
    # such chunk tagged would poison tagged_ids for every later chunk of
    # the same shape, causing them to be silently skipped as "already
    # tagged" when they were never actually sent to the model.
    #
    # Fixed by tracking resume state via each chunk's ORIGINAL ARRAY
    # INDEX instead — guaranteed unique, no collision possible, as long
    # as the input file's chunk order doesn't change between runs (which
    # it won't, since it's static parser output).
    tagged_indices = {
        tag["original_chunk"]["_source_index"]
        for tag in tagged
        if isinstance(tag.get("original_chunk"), dict)
        and "_source_index" in tag["original_chunk"]
    }

    for i, chunk in enumerate(chunks):

        identifier = get_chunk_identifier(chunk)

        if i in tagged_indices:
            print(
                f"Skipping already tagged "
                f"{i + 1}/{len(chunks)}: {identifier or 'unknown'} (index {i})"
            )
            continue

        # FIX: a chunk with null/empty clean_text (seen in ordinance
        # parsed output) has nothing for the model to tag from — sending
        # it just wastes a call and risks a hallucinated tag. Log it to
        # its own audit file instead of silently dropping it, same spirit
        # as parse_rules.py's empty-page audit log.
        chunk_text = chunk.get("clean_text") or ""
        if not chunk_text.strip():
            print(
                f"  → SKIPPING {i + 1}/{len(chunks)}: {identifier or 'unknown'} "
                f"— clean_text is empty/null, nothing to tag"
            )
            audit_path = os.path.join(
                os.path.dirname(output_file) or ".",
                f"{os.path.basename(output_file)}.empty_text_audit.jsonl",
            )
            os.makedirs(os.path.dirname(audit_path) or ".", exist_ok=True)
            with open(audit_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"index": i, "chunk": chunk}, ensure_ascii=False) + "\n")
            continue

        print(
            f"Tagging chunk {i + 1}/{len(chunks)}: "
            f"{identifier or 'unknown'}..."
        )

        raw_output = tag_chunk(chunk)

        if raw_output is None:
            print("  → Failed, skipping")
            continue

        try:
            tag = extract_json(raw_output)

            if tag is None:
                raise ValueError(
                    "Could not extract valid JSON from model output"
                )

            tag = normalize_tag(tag)
            tag = sanitize_tag(tag, chunk, identifier, output_file)

            validate_tag(tag)

            # Preserve source identity from input.
            if chunk.get("source_type"):
                tag["source_type"] = chunk["source_type"]

            # Preserve section identity from input.
            if chunk.get("section_id"):
                tag["section_id"] = chunk["section_id"]
            elif chunk.get("clause_number") and not tag.get("section_id"):
                tag["section_id"] = chunk["clause_number"]

            # Preserve source document when available.
            if chunk.get("source_document"):
                tag["source_document"] = chunk["source_document"]

            # FIX: Step 7's embedding loop reads version_date and
            # needs_verification off the TOP LEVEL of each tagged chunk
            # (chunk.get("version_date", ...), chunk.get("needs_verification",
            # False)) — not from original_chunk. Without this, WHT card rows
            # flagged needs_verification: true in Step 3 lose that flag the
            # moment they're tagged, and Step 8's "does a needs_verification
            # row outrank Finance Act 2026" check becomes untestable.
            if "version_date" in chunk:
                tag["version_date"] = chunk["version_date"]
            if "needs_verification" in chunk:
                tag["needs_verification"] = chunk["needs_verification"]
            if "date_enacted" in chunk and "date_enacted" not in tag:
                tag["date_enacted"] = chunk["date_enacted"]

            # FIX: overrides/override_kind for SRO and finance_act chunks
            # are computed deterministically upstream (Step 4 for SROs,
            # prepare_finance_act.py for FA items) from structural fields
            # the parser already extracted — they are facts, not
            # judgment calls. Force-preserve them so a model slip can't
            # silently overwrite a correct, derived value with a guess.
            if chunk.get("source_type") in ("sro", "finance_act"):
                if chunk.get("overrides") is not None:
                    tag["overrides"] = chunk["overrides"]
                if chunk.get("override_kind") is not None:
                    tag["override_kind"] = chunk["override_kind"]

            # Merge complete original chunk with tag, stamping the source
            # index so resume tracking above is collision-proof.
            chunk_with_index = dict(chunk)
            chunk_with_index["_source_index"] = i
            tag["original_chunk"] = chunk_with_index

            tagged.append(tag)
            tagged_indices.add(i)

            print("  → Tagged successfully")

            os.makedirs(
                os.path.dirname(output_file) or ".",
                exist_ok=True
            )

            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(
                    tagged,
                    f,
                    indent=2,
                    ensure_ascii=False
                )

        except json.JSONDecodeError as e:
            print(f"  → JSON parse failed: {e}")
            print(
                f"  → Raw output length: "
                f"{len(raw_output)} characters"
            )

            with open(
                f"failed_tag_{os.path.basename(output_file)}_{i}.txt",
                "w",
                encoding="utf-8"
            ) as f:
                f.write(raw_output)

        except Exception as e:
            print(f"  → Validation failed: {e}")

            with open(
                f"failed_tag_{os.path.basename(output_file)}_{i}.txt",
                "w",
                encoding="utf-8"
            ) as f:
                f.write(raw_output)

    return tagged


# ============================================================
# RUN — three separate sources, three separate resumable outputs
# ============================================================

# NOTE: SROs are already done (processed/sros/tagged_sro_chunks.json) —
# not included here. Finance Act First Schedule rows are structured slab
# tables per Build Roadmap Step 6 ("manually construct the tag structure
# ... no LLM call needed") — also not included here. If you actually want
# those LLM-tagged too (e.g. because your finance_act_parsed_chunks.json
# has prose alongside the tables), add a fourth tuple below.

SOURCES = [
    (
        "processed/parsed/ordinance_parsed_chunks.json",
        "processed/tagged/ordinance_tagged_chunks.json",
    ),
    (
        "processed/parsed/rules_parsed_chunks.json",
        "processed/tagged/rules_tagged_chunks.json",
    ),
    (
        # NOTE: points at the PREPARED file (run prepare_finance_act.py
        # first), not the raw fa_parsed_chunks.json — the raw file lacks
        # source_type/section_id/overrides that this tagger expects.
        "processed/finance_act/prepared/fa_prepared_chunks.json",
        "processed/finance_act/tagged/fa_tagged_chunks.json",
    ),
]

# NOTE: WHT card rows are NOT included above. They are structured rate
# data with no clean_text, so they don't go through the LLM tagger at
# all — run build_wht_tags.py separately (deterministic, no Ollama,
# runs instantly) to produce processed/wht/tagged/wht_tagged_chunks.json.

if __name__ == "__main__":

    print("Starting tagger agent...\n")

    grand_total = 0

    for input_file, output_file in SOURCES:
        if not os.path.exists(input_file):
            print(f"SKIPPING — input file not found: {input_file}\n")
            continue

        print(f"=== Tagging {input_file} → {output_file} ===\n")

        tagged = run_tagger(input_file, output_file)

        print(f"\nDone with {input_file}. Total tagged: {len(tagged)}")
        print(f"Saved to {output_file}\n")
        print("-" * 60 + "\n")

        grand_total += len(tagged)

    print(f"\nAll sources processed. Grand total tagged chunks: {grand_total}")