import json
import requests
import time

OLLAMA_URL = "http://203.124.40.57:11434/api/chat"
MODEL = "gemma3:12b"

SYSTEM_PROMPT = """
You are a legal document tagger specialized in Pakistani tax law.
You will receive a parsed chunk from the Income Tax Ordinance 2001.
Your job is to output a structured JSON tag for that chunk.

YOUR ROLE:
You are precise and methodical. You read the chunk carefully and 
determine exactly who this law applies to and what it relates to.

WHAT YOU WILL RECEIVE:
A JSON object representing a parsed legal document chunk.

The chunk may come from the Income Tax Ordinance, Rules, or an SRO.

Common fields include:
- clean_text: the actual law text
- section_id or clause_number: identifier for the chunk
- definition_term: the legal term being defined, when applicable
- amendment_history: list of amendments, when available
- references_sections: sections this chunk refers to, when available
- date_enacted: enactment date, when available
- overrides: what this SRO amends, when applicable
- override_kind: type of override, when applicable
- source_type: source document type, when available

WHAT YOU MUST OUTPUT:
A single JSON tag object with exactly this structure:

{
  "source_type": "ordinance",
  "source_document": "Income Tax Ordinance 2001",
  "section_id": "ITO_S2_[clause_number]",
  "section_title": "[definition_term]",
  "date_enacted": "2001-07-01",
  "date_amended": "[extract from amendment_history, use 2001-07-01 if none]",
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

RULES FOR applies_when:
For income_types use only these values:
["has_salary_income", "has_rental_income", "has_business_income",
 "has_capital_gains", "has_dividend_income", "has_foreign_income",
 "has_prize_bond_income", "has_agricultural_income",
 "has_social_media_income"]

For entity_types use only these values:
["individual", "company", "AOP", "sole_proprietor", "trust"]

For filer_status use only these values:
["filer", "non_filer", "any"]

For asset_types use only these values:
["owns_property", "owns_vehicle", "owns_stocks", 
 "owns_foreign_assets", "owns_business"]

For conditions use only these values:
["income_exceeds_600000", "rental_exceeds_200000",
 "turnover_exceeds_10M", "is_employer", "has_dependents",
 "is_non_resident", "is_resident"]

For province use only these values:
["any", "Punjab", "Sindh", "KPK", "Balochistan", "ICT"]

For regime_type use only these values:
["standard", "special_procedure", "slab_table"]

Use "special_procedure" only when the chunk describes a self-contained
alternate tax regime (e.g. Small Shopkeepers, Social Media Content) that
REPLACES standard computation for qualifying taxpayers, not merely a
deduction or exemption within the standard regime. Default to "standard".

RULES FOR related_sections:
- must_retrieve: sections that MUST be read alongside this one
- contextual: sections that give supporting context
- amended_by: fill from amendment_history field

RULES FOR date_amended:

- If amendment_history exists, find the most recent amendment and use its date.
- If amendment_history is empty or unavailable, use the source's date_enacted
  or version_date when available.
- For an original Ordinance definition with no amendments, use "2001-07-01".
- Do not assume "2001-07-01" for SROs.

SPECIAL RULE FOR DEFINITIONS (highest priority — check this first):
If this chunk has a definition_term:
- Leave applies_when fields empty UNLESS the definition text itself
  clearly restricts to one entity type or income type (e.g. "salary"
  only applies to has_salary_income).
- Leave date_amended at default ("2001-07-01") if amendment_history is empty.
- Populate related_sections.contextual instead of must_retrieve.
Apply this rule before any other instruction in this prompt.

SELF CRITIQUE before responding:
1. Is section_id unique and correctly formatted?
2. Did I only use allowed values in applies_when?
3. Did I populate related_sections from references_sections?
4. Is date_amended correctly extracted?
5. Is the JSON valid?

Output ONLY valid JSON. No explanation. No markdown. Just JSON.
"""

def tag_chunk(chunk):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Tag this chunk:\n\n{json.dumps(chunk, indent=2)}"}
        ],
        "stream": False,
        "options": {
            "num_predict": 2048,
            "temperature": 0.1
        }
    }
    
    for attempt in range(3):
        try:
            response = requests.post(
                OLLAMA_URL,
                json=payload,
                timeout=300
            )
            result = response.json()
            return result["message"]["content"]
        except Exception as e:
            print(f"  → Attempt {attempt + 1} failed: {e}")
            if attempt < 2:
                print(f"  → Retrying in 10 seconds...")
                time.sleep(10)
            else:
                return None

def run_tagger(input_file="parsed_chunks.json", output_file="tagged_chunks.json"):
    
    # load parsed chunks
    with open(input_file, "r", encoding="utf-8") as f:
        chunks = json.load(f)
    
    print(f"Loaded {len(chunks)} chunks to tag\n")
    
    # load existing progress
    try:
        with open(output_file, "r", encoding="utf-8") as f:
            tagged = json.load(f)
        print(f"Resuming — {len(tagged)} already tagged\n")
    except:
        tagged = []
    
    start_from = len(tagged)
    
    for i, chunk in enumerate(chunks[start_from:], start=start_from):
        print(f"Tagging chunk {i+1}/{len(chunks)}: {chunk.get('definition_term', 'unknown')}...")
        
        raw_output = tag_chunk(chunk)
        
        if raw_output is None:
            print(f"  → Failed, skipping")
            continue
        
        try:
            clean = raw_output.strip()
            if "```" in clean:
                parts = clean.split("```")
                for part in parts:
                    if part.startswith("json"):
                        clean = part[4:].strip()
                        break
                    elif "{" in part:
                        clean = part.strip()
                        break
            
            tag = json.loads(clean)
            
            # merge original chunk data with tag
            tag["original_chunk"] = chunk
            
            tagged.append(tag)
            print(f"  → Tagged successfully")
            
            # save after every chunk
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(tagged, f, indent=2, ensure_ascii=False)
                
        except json.JSONDecodeError as e:
            print(f"  → JSON parse failed: {e}")
            with open(f"failed_tag_{i}.txt", "w", encoding="utf-8") as f:
                f.write(raw_output)
    
    return tagged

# --- RUN ---
print("Starting tagger agent...\n")
tagged = run_tagger()
print(f"\nDone. Total tagged: {len(tagged)}")
print("Saved to tagged_chunks.json")

# preview first result
if tagged:
    print("\n--- FIRST TAGGED CHUNK ---")
    print(json.dumps(tagged[0], indent=2, ensure_ascii=False))