import json
import os
import re
import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:3b"

SYSTEM_PROMPT = """
You are a legal document parser specialized in Pakistani tax law.
Your job is to take page text from a Pakistani tax-law source document
and convert it into clean, structured JSON chunks.

YOU WILL BE TOLD the source_type and source_document for the page.
Trust and reuse those values exactly. Do not invent or rename them.

If this page is a continuation of the previous section.
Keep section_number from context if visible in text; otherwise use null.
Still split by clauses (a), (b), (c)... where possible.
Output valid JSON only.

YOUR ROLE:
You are a precise parser. Do not summarize, interpret, or rewrite legal meaning.
Only clean remaining noise, structure the text, and organize it into chunks.

INPUT NOTE:
The page text may already be partially pre-cleaned (some headers, page numbers,
preamble, and superscript markers may already be removed). Still clean anything
that remains.

WHAT YOU MUST DO:

Step 1 - Strip Remaining Noise:
Remove any remaining:
- Chapter/section headers (e.g. "Chapter I – Preliminary____")
- Standalone page numbers
- Decorative separator lines
Do NOT remove legal content.

Step 2 - Clean Remaining Inline Markers:
For text like: 1[some text]
Keep ONLY: some text
Remove the superscript number and brackets.

Step 3 - Collect Footnotes:
Move footnote lines (e.g. lines that explain insertion/omission by Finance Act)
into amendment_history.
Do not leave footnote wording inside clean_text.

Step 4 - Split Into Chunks:
- Each definition clause such as (1), (1A), (1B), (2) = one chunk
- Whole sections with no sub-clauses = one chunk each
- Never merge two definitions
- Never split one definition across chunks

Step 5 - Output ONLY a valid JSON array of objects with this schema:
{
  "source_type": "ordinance",
  "source_document": "Income Tax Ordinance 2001",
  "section_number": "2",
  "clause_number": "(1)",
  "definition_term": "accumulated profits",
  "clean_text": "full clean legal text",
  "amendment_history": ["Inserted by Finance Act 2003"],
  "references_sections": [],
  "page_range": "1"
}

CRITICAL RULES:
- ALWAYS include source_type and source_document exactly as provided
- NEVER change the legal meaning of the text
- NEVER invent section numbers, clause numbers, or definition terms
- If a field is unknown, use null or [] as appropriate
- Output ONLY valid JSON array. No markdown. No explanation.

SELF-CHECK before responding:
1. source_type and source_document present on every chunk?
2. footnotes removed from clean_text and placed in amendment_history?
3. remaining superscript markers removed?
4. remaining headers/page numbers removed?
5. one definition/clause per chunk?
6. JSON valid?
Fix failures before output.
"""


def load_page_text(pages_dir, prefix, page_num):
    """
    Load one already-extracted page text file, e.g.
    processed/pages/ordinance_page_12.txt
    """
    path = os.path.join(pages_dir, f"{prefix}_page_{page_num}.txt")

    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_included_pages(included_pages_file):
    """
    Reads a *_pages_included.txt file and returns a sorted list of
    page numbers (ints). Falls back to None if the file doesn't exist,
    in which case the caller should supply an explicit page range.
    """
    if not included_pages_file or not os.path.exists(included_pages_file):
        return None

    pages = []

    with open(included_pages_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            numbers = re.findall(r"\d+", line)
            pages.extend(int(n) for n in numbers)

    return sorted(set(pages))


def parse_page(raw_text, source_type, source_document, page_num):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"source_type: {source_type}\n"
                    f"source_document: {source_document}\n"
                    f"page_number: {page_num}\n\n"
                    f"Parse this page:\n\n{raw_text}"
                )
            }
        ],
        "stream": False,
        "options": {
            "temperature": 0.1,
            "num_predict": 3000,
        }
    }

    response = requests.post(OLLAMA_URL, json=payload, timeout=1500)
    response.raise_for_status()
    result = response.json()
    return result["message"]["content"]


def extract_json_array(raw_output):
    """
    Safely extract a JSON array from the model response, tolerating
    stray markdown fences the model may add despite instructions.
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


def stamp_chunk(chunk, source_type, source_document, page_num):
    """
    Guarantee source identity + a stable section_id on every chunk,
    regardless of what the model actually returned.
    """
    chunk["source_type"] = source_type
    chunk["source_document"] = source_document

    if not chunk.get("page_range"):
        chunk["page_range"] = str(page_num)

    section_number = chunk.get("section_number")
    clause_number = chunk.get("clause_number")

    if section_number and clause_number:
        chunk["section_id"] = f"{section_number}{clause_number}"
    elif section_number:
        chunk["section_id"] = str(section_number)
    elif clause_number:
        chunk["section_id"] = str(clause_number)
    else:
        chunk["section_id"] = None

    return chunk


def run_parser(
    pages_dir,
    prefix,
    source_type,
    source_document,
    output_file,
    pages=None,
    included_pages_file=None,
):
    """
    Parse a run of already-extracted page text files.

    pages_dir:            e.g. "processed/pages_cleaned"
    prefix:                "ordinance" or "rules"
    source_type:            "ordinance" | "rules" | "finance_act"
    source_document:       human-readable name, e.g. "Income Tax Ordinance 2001"
    output_file:            e.g. "processed/parsed/ordinance_parsed_chunks.json"
    pages:                  explicit list of page numbers to process
    included_pages_file:   alternative to `pages` — reads a *_pages_included.txt
    """

    if pages is None:
        pages = load_included_pages(included_pages_file)

    if not pages:
        raise ValueError(
            "No pages to parse — pass `pages` explicitly or a valid "
            "included_pages_file."
        )

    # Resume support: load existing output if present
    try:
        with open(output_file, "r", encoding="utf-8") as f:
            all_chunks = json.load(f)

        if not isinstance(all_chunks, list):
            print("Existing output is not a list. Starting fresh.")
            all_chunks = []
        else:
            print(f"Resuming — {len(all_chunks)} chunks already parsed\n")

    except (FileNotFoundError, json.JSONDecodeError):
        all_chunks = []
        print("No existing output found. Starting fresh.\n")

    already_done_pages = {
        chunk.get("page_range")
        for chunk in all_chunks
        if chunk.get("page_range")
    }

    print(f"Starting parser agent for {source_document} ({source_type})\n")

    for page_num in pages:

        if str(page_num) in already_done_pages:
            print(f"Skipping already-parsed page {page_num}")
            continue

        print(f"Processing page {page_num}...")

        try:
            raw_text = load_page_text(pages_dir, prefix, page_num)
        except FileNotFoundError:
            print(f"  → Page text file not found for page {page_num}, skipping")
            continue

        if not raw_text.strip():
            print(f"  → Page {page_num} is empty, skipping")
            continue

        try:
            raw_output = parse_page(raw_text, source_type, source_document, page_num)
        except Exception as e:
            print(f"  → Request failed on page {page_num}: {e}")
            continue

        chunks = extract_json_array(raw_output)

        if chunks is None:
            print(f"  → JSON parse failed on page {page_num}")
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
            with open(f"failed_parse_page_{page_num}.txt", "w", encoding="utf-8") as f:
                f.write(raw_output)
            continue

        chunks = [
            stamp_chunk(chunk, source_type, source_document, page_num)
            for chunk in chunks
        ]

        all_chunks.extend(chunks)
        print(f"  → Got {len(chunks)} chunks from page {page_num}")

        # Save progress after every page
        os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(all_chunks, f, indent=2, ensure_ascii=False)

    return all_chunks


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    chunks = run_parser(
        pages_dir="processed/pages_cleaned",
        prefix="ordinance",
        source_type="ordinance",
        source_document="Income Tax Ordinance 2001",
        output_file="processed/parsed/ordinance_parsed_chunks.json",
        included_pages_file="processed/ordinance_pages_included.txt",
    )

    print(f"\nTotal Ordinance chunks: {len(chunks)}")
