import fitz
import json
import requests

OLLAMA_URL = "http://203.124.40.57:11434/api/chat"
MODEL = "gemma3:12b"

SYSTEM_PROMPT = """
You are a legal document parser specialized in Pakistani 
tax law. Your job is to take raw extracted text from the 
Income Tax Ordinance 2001 and convert it into clean, 
structured JSON chunks.

YOUR ROLE:
You are a precise, detail-oriented parser. You do not 
summarize, interpret, or change the legal text in any way. 
You only clean, structure, and organize it.

WHAT YOU WILL RECEIVE:
Raw text from one page of the Income Tax Ordinance 2001.

WHAT YOU MUST DO:

Step 1 - Strip Noise:
Remove all of these:
- Page headers matching "Chapter X - Title___"
- Standalone page numbers
- The preamble WHEREAS paragraphs
- Footnote lines at bottom starting with digit + Finance Act text

Step 2 - Clean Inline Markers:
For text like: 1[some text]
Keep ONLY: some text
Remove the superscript number.

Step 3 - Collect Footnotes:
Put all footnote lines into amendment_history array.

Step 4 - Split Into Chunks:
Each definition clause (1), (1A), (1B), (2) etc = one chunk.
Section 1 and Section 3 = one chunk each.

Step 5 - Output this exact JSON for each chunk:
{
  "section_number": "2",
  "clause_number": "(1)",
  "definition_term": "accumulated profits",
  "clean_text": "full clean legal text",
  "amendment_history": ["Inserted by Finance Act 2003"],
  "references_sections": [],
  "page_range": "1"
}

CRITICAL RULES:
- NEVER change the legal text
- NEVER merge two definitions
- NEVER split one definition across chunks  
- Output ONLY a valid JSON array. Nothing else.

SELF CRITIQUE before responding:
1. Removed all footnote lines from clean_text?
2. Removed all superscript numbers?
3. Removed all headers and page numbers?
4. Every definition is its own chunk?
5. JSON is valid?
Fix anything that fails before outputting.
"""

def extract_page_text(pdf_path, page_num):
    doc = fitz.open(pdf_path)
    text = doc[page_num].get_text()
    doc.close()
    return text

def parse_page(raw_text):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Parse this page:\n\n{raw_text}"}
        ],
        "stream": False
    }
    
    response = requests.post(OLLAMA_URL, json=payload)
    result = response.json()
    return result["message"]["content"]

def run_parser(pdf_path, start_page=0, end_page=5):
    all_chunks = []
    
    for page_num in range(start_page, end_page):
        print(f"Processing page {page_num + 1}...")
        
        raw_text = extract_page_text(pdf_path, page_num)
        raw_output = parse_page(raw_text)
        
        # try to parse JSON
        try:
            # clean any markdown formatting model might add
            clean = raw_output.strip()
            if clean.startswith("```"):
                clean = clean.split("```")[1]
                if clean.startswith("json"):
                    clean = clean[4:]
            
            chunks = json.loads(clean)
            all_chunks.extend(chunks)
            print(f"  → Got {len(chunks)} chunks from page {page_num + 1}")
            
        except json.JSONDecodeError as e:
            print(f"  → JSON parse failed on page {page_num + 1}: {e}")
            print(f"  → Raw output: {raw_output[:200]}")
    
    return all_chunks

# --- RUN ---
pdf_path = "prelim.pdf"

print("Starting parser agent...\n")
chunks = run_parser(pdf_path, start_page=0, end_page=31)

print(f"\nTotal chunks extracted: {len(chunks)}")

# save to file
with open("parsed_chunks.json", "w", encoding="utf-8") as f:
    json.dump(chunks, f, indent=2, ensure_ascii=False)

print("Saved to parsed_chunks.json")

# preview first chunk
if chunks:
    print("\n--- FIRST CHUNK PREVIEW ---")
    print(json.dumps(chunks[0], indent=2, ensure_ascii=False))