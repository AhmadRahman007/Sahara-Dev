"""
Run this ONCE before re-running parse_rules.py with the new
rules_exclude.txt in place. It strips out any chunks already sitting
in rules_parsed_chunks.json whose page_range falls in the exclude list,
so the resumability check doesn't skip re-cleaning pages you've now
flagged as junk, and so the junk doesn't linger in your final output.

Run from sahara-tax-ai/DRAG/
"""
import json
import re

OUTPUT_FILE = "processed/parsed/rules_parsed_chunks.json"
EXCLUDE_FILE = "processed/rules_exclude.txt"
BACKUP_FILE = "processed/parsed/rules_parsed_chunks.backup.json"

with open(EXCLUDE_FILE, "r", encoding="utf-8") as f:
    excluded_pages = set(re.findall(r"\d+", f.read()))  # keep as strings, page_range is stored as str

with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
    chunks = json.load(f)

# backup first, always
with open(BACKUP_FILE, "w", encoding="utf-8") as f:
    json.dump(chunks, f, indent=2, ensure_ascii=False)

before = len(chunks)
kept = [c for c in chunks if str(c.get("page_range")) not in excluded_pages]
removed = before - len(kept)

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(kept, f, indent=2, ensure_ascii=False)

print(f"Backup saved to {BACKUP_FILE}")
print(f"Removed {removed} chunks from excluded pages")
print(f"Kept {len(kept)} chunks")