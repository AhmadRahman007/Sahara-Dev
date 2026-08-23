import json
import requests
import time
import os

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "gemma3:12b"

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

5. Never classify an SRO as "ordinance".

6. Preserve the input section_id exactly when one exists.

7. Never convert an SRO section_id into an Ordinance section_id.

8. If section_id does not exist but clause_number exists, use clause_number.

9. source_document:
   - Preserve the input source_document when available.
   - For SROs, identify the SRO itself.
   - Do not replace an SRO's identity with "Income Tax Ordinance 2001".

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

SRO OVERRIDE RULES:

1. If input contains "overrides", preserve that value when it identifies the provision being amended.

2. If input contains "override_kind", preserve that relationship where appropriate.

3. For an SRO, overrides must describe the actual legal provision being amended.

4. Do not set:
   "overrides": "Income Tax Ordinance 2001"
   merely because the SRO was issued under the Ordinance.

5. If the SRO does not clearly identify an override target, use null.

DATE RULES:

1. date_enacted:
   - Preserve input date_enacted when available.
   - Otherwise use version_date when appropriate.
   - For original Income Tax Ordinance 2001 material, use "2001-07-01" only when appropriate.

2. date_amended:
   - If amendment_history exists, use the most recent amendment date.
   - If amendment_history is empty, use source date/version_date when available.
   - For an original Ordinance definition with no amendment information, use "2001-07-01".
   - NEVER assume "2001-07-01" for an SRO.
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

Use "slab_table" only when the chunk itself defines or contains a tax-rate/slab table that is the applicable computation structure.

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
7. Did I avoid converting an SRO into an Ordinance section?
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

    text = chunk.get("clean_text", "")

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

    # Normal JSON response
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        pass

    # Remove markdown fences if the model ignored the instruction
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

    # Find the outermost JSON object
    start = clean.find("{")
    end = clean.rfind("}")

    if start != -1 and end != -1 and end > start:
        candidate = clean[start:end + 1]

        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    return None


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

    # Load parsed chunks
    with open(input_file, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    print(f"Loaded {len(chunks)} chunks to tag\n")

    # Load existing progress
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

    # Build identifiers of already tagged chunks
    tagged_ids = {
        tag.get("section_id")
        for tag in tagged
        if tag.get("section_id")
    }

    for i, chunk in enumerate(chunks):

        identifier = get_chunk_identifier(chunk)

        # Skip chunks already tagged
        if identifier and identifier in tagged_ids:
            print(
                f"Skipping already tagged "
                f"{i + 1}/{len(chunks)}: {identifier}"
            )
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

            # Merge complete original chunk with tag.
            tag["original_chunk"] = chunk

            tagged.append(tag)

            if tag.get("section_id"):
                tagged_ids.add(tag["section_id"])

            print("  → Tagged successfully")

            # Save after every successful chunk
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
                f"failed_tag_{i}.txt",
                "w",
                encoding="utf-8"
            ) as f:
                f.write(raw_output)

        except Exception as e:
            print(f"  → Validation failed: {e}")

            with open(
                f"failed_tag_{i}.txt",
                "w",
                encoding="utf-8"
            ) as f:
                f.write(raw_output)

    return tagged


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    print("Starting tagger agent...\n")

    tagged = run_tagger(
        "parsed_chunks.json",
        "processed/sros/tagged_sro_chunks.json"
    )

    print(
        f"\nDone. Total tagged: {len(tagged)}"
    )

    print(
        "Saved to processed/sros/tagged_sro_chunks.json"
    )

    if tagged:
        print("\n--- FIRST TAGGED CHUNK ---")

        print(
            json.dumps(
                tagged[0],
                indent=2,
                ensure_ascii=False
            )
        )