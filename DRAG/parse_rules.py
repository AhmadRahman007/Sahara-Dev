"""
Parses the Income Tax Rules 2002 into structured JSON chunks.

Same tiered approach that recovered the 82 failed Ordinance pages, but
applied from page 1 this time instead of as a cleanup pass:
  Tier 1: main prompt (continuation-page + historical-quote rules baked
          in), local model, up to MAX_LOCAL_ATTEMPTS, with temperature
          increased on each retry so retries actually explore different
          completions instead of repeating the same answer.
  Tier 2: simplified fallback prompt, local model — now ALWAYS attempted
          when tier 1 comes back empty, regardless of the "looks
          substantive" heuristic (see FIX #1 below).
  Tier 3: optional Gemini escalation (schema-constrained), only if
          GEMINI_API_KEY is set

Reads:  processed/pages_cleaned/rules_page_{N}.txt (falls back to
        processed/pages if pages_cleaned doesn't exist)
Pages:  from processed/rules_pages_included.txt (already reflects
        rules_defer.txt / rules_exclude.txt filtering upstream)
Writes: processed/parsed/rules_parsed_chunks.json
        processed/parsed/rules_empty_pages_audit.jsonl  <- FIX: every page
        that comes back empty is logged here with the raw model output(s)
        so an empty result can be manually spot-checked, not just trusted.
Resumable: skips pages already present in the output file, saves after
every page.

Run: python3 parse_rules.py
"""

import json
import os
import re
import requests

NOTIFICATION_PATTERN = re.compile(
    r"is pleased to make the following rules|"
    r"S\.?R\.?O\.?\s*\d+\(I\)/\d{4}|"
    r"GOVERNMENT OF PAKISTAN|"
    r"^\s*CHAPTER\s*[-–]\s*[IVXLC\d]+|"
    r"^\s*PART[-\s][IVXLC\d]+",
    re.IGNORECASE | re.MULTILINE
)

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:3b"

PAGES_DIR = "processed/pages_cleaned"   # falls back to processed/pages if not found
PAGES_DIR_FALLBACK = "processed/pages"
PREFIX = "rules"
SOURCE_TYPE = "rules"
SOURCE_DOCUMENT = "Income Tax Rules 2002"
INCLUDED_PAGES_FILE = "processed/rules_pages_included.txt"
OUTPUT_FILE = "processed/parsed/rules_parsed_chunks.json"
STILL_FAILED_FILE = "rules_still_failed_pages.txt"
EMPTY_AUDIT_FILE = "processed/parsed/rules_empty_pages_audit.jsonl"  # FIX: new

MAX_LOCAL_ATTEMPTS = 3
# FIX: temperature ramp for retries — 0.1 three times in a row on a small
# deterministic-ish model just reproduces the same (wrong) output. Give
# each retry a genuine chance to land somewhere different.
RETRY_TEMPERATURES = [0.1, 0.4, 0.7]

# FIX: raised from 2048. A 2048-token cap can truncate a page's JSON mid
# object on pages with many/long sub-rules, which then fails to parse and
# gets treated as a generic "parse failure" instead of what it actually is
# (ran out of room). Raised timeout to match — a bigger completion takes
# longer even on a 3B model.
NUM_PREDICT = 4096
REQUEST_TIMEOUT_SECONDS = 240


# ============================================================
# PROMPTS (same fixes proven on the Ordinance retry pass)
# ============================================================

MAIN_SYSTEM_PROMPT = """
You are a precise legal document parser specialized in the Pakistani Income Tax Rules 2002.

You will receive the text of ONE page. Your job is to extract ONLY real legal content (actual rules and sub-rules).

HOW TO TELL A REAL RULE FROM A TABLE-OF-CONTENTS ENTRY:
A Table of Contents / Arrangement-of-Rules entry looks like a SHORT single line:
  "3. Valuation of perquisites, allowances and benefits ... 12"
  (a title, followed by dots or spaces, followed by a page number, and NOTHING else)

A REAL RULE has substantive text AFTER the title — full sentences, explanations,
provisos, formulas, percentages, or cross-references:
  "3. Valuation of perquisites, allowances and benefits.-
   For the purposes of computing the income chargeable to tax under the head
   'salary', the value of all perquisites... shall be included..."

If a numbered item is followed by actual explanatory sentences (even one sentence),
it is REAL CONTENT — extract it. Do NOT reject a page just because it starts with a
Chapter/Part heading (e.g. "CHAPTER - II", "PART-I: SALARY") — headings are normal
at the top of real rule pages. Only ignore the heading line itself; extract everything
substantive below it.

A page containing a VALUATION TABLE (rows of percentages, amounts, or formulas tied
to a rule, e.g. "5% of the cost to the employer") is REAL CONTENT, not a Table of
Contents, even though the rows are short and numeric. Tables of Contents contain
TITLES followed by page numbers; valuation tables contain RATES, AMOUNTS, or
FORMULAS. If you see "%", "Rs.", or a formula anywhere in a numbered item, it is
real content — extract it.

STRICTLY IGNORE AND DO NOT CREATE ANY CHUNKS FOR:
- Cover/title pages with no rule text
- A genuine Table of Contents / Arrangement of Rules page (a list of SHORT title-only
  lines each ending in a page number, with no explanatory sentences, rates, or
  formulas anywhere on the page)
- Completely empty pages
- A bare chapter/part heading line with absolutely nothing else on the page

IMPORTANT: Do NOT ignore a page just because it contains amendment footnotes, SRO
references, continuation text, provisos, or a formula. If there is ANY real legal
rule text on the page, extract it.

WHEN UNCERTAIN: if you are not fully sure whether something is a TOC entry or a real
rule, ASSUME IT IS REAL CONTENT and extract it as a chunk. It is far worse to silently
drop real law than to extract one extra chunk — a downstream filter will clean up
mistakes later.

RULE NUMBER PROPAGATION — CRITICAL:
Every chunk must include the "section_number" of the RULE it belongs to, even if
that rule number is not repeated next to every sub-clause.

GENERAL RULE — NEVER RETURN [] JUST BECAUSE OF WHAT'S AT THE TOP OF THE PAGE:
Many real rule pages begin with boilerplate before the actual rule text:
government notification headers, chapter titles ("CHAPTER - II"), part titles
("PART-I: SALARY"), or repeated document headers/footers. NONE of these by
themselves justify returning an empty array. Read the ENTIRE page. If numbered
rule text with real explanatory content appears ANYWHERE on the page — even
below several lines of boilerplate — extract it.

Only return [] if, after reading the FULL page top to bottom, there is no
explanatory rule text, rate, or formula anywhere on it.

RULE TEXT FOLLOWED BY A FORM — DO NOT DISCARD THE RULE TEXT:
Many pages contain a real, substantive rule clause that ends by referring to
an official form, e.g.:
  "(1) Where any person... may submit an application in this behalf in
       the Form prescribed below, namely:-"
  ... followed by blank form fields (Name, Address, Signature, etc.)

The clause BEFORE "Form prescribed below" / "in the following form" /
"namely:-" is real law and MUST be extracted as its own chunk, even though
the rest of the page is a blank form you should ignore. Do not treat the
presence of a form later on the page as a reason to return [] for the whole
page. Extract the explanatory clause; skip only the blank fillable fields.

How to determine section_number:
1. Scan the page for the most recent top-level rule header before this chunk's
   text, in the form "N. Title.-" or "N. Title:-" (e.g. "4. Valuation of
   accommodation.-", "10A. Some title.-"). That N (which may include a letter
   suffix like "10A") is the section_number for THIS chunk and every sub-rule
   ((1), (2), (a), (b), etc.) that follows it on the page, until a new rule
   header appears.
2. If a sub-rule clause appears on the page with NO rule header above it
   anywhere on this page (i.e. the page starts mid-rule, continuing from the
   previous page), set section_number to null AND set
   "is_continuation_start": true — do not guess a number you cannot see.
3. NEVER leave section_number null just because the header appeared a few
   lines above the specific sub-clause you are extracting — propagate it down.

Example: if the page contains
  "2.  Definitions.-
   (1) In these rules...
   (2) All other expressions..."
then BOTH the (1) chunk and the (2) chunk must have "section_number": "2".

CONTINUATION-OF-DEFINITIONS EXAMPLE — VERY COMMON, DO NOT RETURN [] FOR THIS SHAPE:
A definitions rule is often several pages long, enumerated (a), (b), (c)... and
when it runs past (z) it continues as (aa), (ab), (ac)... A page like this is
REAL LAW even though it has NO "N. Title.-" header on it at all:

  "CHAPTER - I

   (ab) \"digital certificate\" means a digital certificate issued by an
        agency approved by the Board;

   (ac) \"e-intermediary\" means a person registered as,-
        (i) Chartered Accountant ...

   (b) \"electronic transmission\" means a facsimile or electronic-mail
       transmission;"

This is NOT a Table of Contents and NOT empty. It is rule 2 (Definitions)
continuing from the previous page. Extract EVERY lettered clause as its own
chunk with "section_number": null and "is_continuation_start": true on the
first one. A chapter heading at the top ("CHAPTER - I") is boilerplate to
skip, not a signal that the page is empty.

RULES FOR REAL CONTENT:
- Each numbered rule and each lettered/numbered sub-rule ((1), (2), (a), (b), etc.) = one chunk
- If the page is a continuation of a rule that started earlier, still extract what is present and set "is_continuation_start": true
- If a rule is cut off at the end of the page, extract only what is on this page and set "is_continuation_end": true
- Put any historical / superseded quoted text (the old version of a rule) into the "amendment_history" array as ONE single string. Do not make separate chunks for old versions.

OUTPUT FORMAT (strict):
Return ONLY a valid JSON array. No markdown, no explanation.
Each object must look like:
{
  "section_number": "12" or null,
  "clause_number": "(2)" or null,
  "definition_term": null,
  "clean_text": "exact clean legal text of this rule/sub-rule only",
  "amendment_history": [],
  "references_sections": [],
  "page_range": "1",
  "is_continuation_start": false,
  "is_continuation_end": false
}

Return an empty array [] ONLY if the page is genuinely a title page, a real Table of
Contents, or completely empty — never because a heading appears at the top of the page,
and never because the content is arranged as a table of rates or a formula.

SELF-CHECK before returning []:
1. Does the page contain ANY sentence longer than a title (i.e. more than ~8 words after
   the numbered heading)? If yes, this is NOT a TOC page — go back and extract chunks.
2. Does the page contain "Provided that", a percentage, "Rs.", a formula, or a
   cross-reference to another rule/section? If yes, this is real content — extract it.
3. Is the output pure valid JSON (starts with [ ends with ])?
"""

FALLBACK_SYSTEM_PROMPT = """
Output ONLY a valid JSON array. Nothing else.

Extract every real legal rule and sub-rule from this page of the Income Tax Rules 2002.

A rule is REAL if a numbered item is followed by explanatory sentences, provisos,
formulas, percentages, or rate tables — extract it, even if the page also starts
with a chapter or part heading, and even if the content is arranged as a table.

Only return [] if this page is a cover/title page, a genuine Table of Contents (short
title-only lines ending in page numbers, no explanatory sentences, rates, or formulas
at all), or empty.

If a clause is followed by "...in the Form prescribed below, namely:-" or similar,
extract the clause text itself (it is real law) and ignore only the blank form
fields that follow it. Do not return [] for the page just because it also contains
a form.

If unsure whether something is a TOC entry or real content, treat it as real content
and extract it.

For each real rule/sub-rule output:
{
  "section_number": "",
  "clause_number": "",
  "definition_term": null,
  "clean_text": "exact legal text only",
  "amendment_history": [],
  "references_sections": [],
  "page_range": "",
  "is_continuation_start": false,
  "is_continuation_end": false
}
"""

# FIX #2 (after page-14 still failed with the general prompt patched):
# a 3B model given a long, multi-purpose prompt with lots of competing
# instructions was still confidently outputting [] on continuation-only
# pages, even with an explicit note added to the user message. Rather than
# keep layering more instructions onto the already-large MAIN_SYSTEM_PROMPT,
# this is a small, single-purpose prompt used ONLY when a deterministic
# regex check (not the model) has already confirmed the page has no rule
# header and does have lettered/numbered clauses. Small models are much
# more reliable at one narrow task than at correctly navigating a large
# prompt's edge cases.
CONTINUATION_ONLY_SYSTEM_PROMPT = """
Output ONLY a valid JSON array. Nothing else — no explanation, no markdown.

This page is the MIDDLE of a list of clauses (often a definitions list) in a
Pakistani legal document. It has NO section/rule header on it — you are only
seeing lettered or numbered clauses like (a), (aa), (ab), (b), (c), (i), (ii)
that continue from a previous page you cannot see. This is completely normal.
It is NOT a Table of Contents and NOT an empty page.

A heading like "CHAPTER - I" or "PART-I" at the very top is boilerplate —
ignore that one line, then extract every clause below it.

Extract EVERY clause on this page as one JSON object each, in the order they
appear. Do not skip any, do not merge two clauses into one object, do not
summarize — copy the clause text exactly as written.

For each clause output:
{
  "section_number": null,
  "clause_number": "(ab)",
  "definition_term": "the quoted term being defined, if this clause defines one (e.g. digital certificate), else null",
  "clean_text": "exact text of this clause only",
  "amendment_history": [],
  "references_sections": [],
  "page_range": "",
  "is_continuation_start": true,
  "is_continuation_end": false
}

Only return [] if, after reading the entire page, there is truly nothing on
it besides a heading — if you see even one clause with real text after it,
extract it.
"""



# ============================================================
# I/O HELPERS
# ============================================================
# module-level, before the main loop
last_known_section_number = {"value": None}


# FIX: there used to be TWO definitions of stamp_chunk(). The second one
# silently replaced the first, which meant the section-number backfill for
# continuation pages (a real feature, not dead code) never actually ran.
# There is now exactly one definition, keeping the backfill behavior.
def stamp_chunk(chunk, page_num):
    chunk["source_type"] = SOURCE_TYPE
    chunk["source_document"] = SOURCE_DOCUMENT
    chunk["page_range"] = str(page_num)

    section_number = chunk.get("section_number")
    clause_number = chunk.get("clause_number")

    # Backfill section_number on continuation pages where the model
    # couldn't see the original "N. Title.-" header
    if not section_number and chunk.get("is_continuation_end") and last_known_section_number["value"]:
        section_number = last_known_section_number["value"]
        chunk["section_number"] = section_number
        chunk["_section_number_inferred"] = True

    if section_number:
        last_known_section_number["value"] = section_number

    if section_number and clause_number:
        chunk["section_id"] = f"{section_number}{clause_number}"
    elif section_number:
        chunk["section_id"] = str(section_number)
    elif clause_number:
        chunk["section_id"] = str(clause_number)
    else:
        chunk["section_id"] = None

    chunk.setdefault("amendment_history", [])
    chunk.setdefault("references_sections", [])
    chunk.setdefault("is_continuation_start", False)
    chunk.setdefault("is_continuation_end", False)

    return chunk


# FIX: detects whether the page has a real "N. Title.-" rule header
# anywhere on it (e.g. "4. Valuation of accommodation.-"), and whether it
# has clause-like lines ((a), (ab), (iii), etc). A page with clauses but
# NO header is a continuation of a rule that started on a previous page —
# extremely common for long definitions sections — and needs an explicit,
# unambiguous instruction, because the small local model was defaulting
# to [] on this exact shape (see page 14 audit case).
HEADER_PATTERN = re.compile(r'^\s*\d+[A-Z]?\.\s+[A-Z]', re.MULTILINE)
CLAUSE_START_PATTERN = re.compile(r'^\s*\([a-z]{1,3}\)', re.MULTILINE | re.IGNORECASE)

# FIX #3 (page 13 case): telling the model "skip the notification header,
# it's boilerplate" doesn't reliably work when that header is large relative
# to the page — the model seems to read the whole page as one boilerplate
# document and returns []. Deterministically strip the notification block
# BEFORE the model sees the page at all, rather than relying on it to ignore
# text that's still sitting in front of it. Bounded, non-greedy match from
# "GOVERNMENT OF PAKISTAN" through the "...namely-" that always closes a
# gazette notification preamble, so it can't accidentally eat real rule text
# that happens to follow on the same page.
NOTIFICATION_BLOCK_PATTERN = re.compile(
    r"GOVERNMENT OF PAKISTAN.*?namely[\s\-]*\n?",
    re.IGNORECASE | re.DOTALL,
)


def strip_notification_boilerplate(page_text):
    stripped = NOTIFICATION_BLOCK_PATTERN.sub("", page_text)
    return stripped if stripped.strip() else page_text


def build_user_message(page_text, page_num):
    notes = []

    if NOTIFICATION_PATTERN.search(page_text):
        # FIX: previously said "extract every numbered rule and sub-rule" —
        # on a page that only has lettered continuation clauses (no numbered
        # rule at all), that wording told the model there was nothing to
        # extract. Now explicitly includes lettered clauses.
        notes.append(
            "This page begins with a government notification/gazette header, or "
            "a chapter/part title. That is boilerplate — SKIP IT, then extract "
            "every rule, sub-rule, or lettered clause that appears below it, "
            "whether or not it starts with a number. Do not return [] for this "
            "page just because of what's at the top."
        )

    has_header = bool(HEADER_PATTERN.search(page_text))
    has_clause = bool(CLAUSE_START_PATTERN.search(page_text))
    if not has_header and has_clause:
        # FIX: this is the deterministic version of the continuation-of-
        # definitions example added to the system prompt — a page with
        # clause markers but no rule header is almost always a
        # continuation, not an empty/TOC page.
        notes.append(
            "IMPORTANT: This page has NO 'N. Title.-' rule header anywhere on "
            "it. That means it is a CONTINUATION of a rule or definitions list "
            "that started on a previous page you cannot see — this is normal "
            "and does NOT mean the page is empty. Extract EVERY lettered or "
            "numbered clause on this page as its own chunk. Set "
            "\"section_number\": null and \"is_continuation_start\": true on the "
            "first chunk. Entries like '(ab) \"digital certificate\" means ...' "
            "are real law — extract every one of them."
        )

    prefix = ("\n\n".join(notes) + "\n\n") if notes else ""
    return f"{prefix}page_number: {page_num}\n\nParse this page:\n\n{page_text}"

def resolve_pages_dir():
    return PAGES_DIR if os.path.isdir(PAGES_DIR) else PAGES_DIR_FALLBACK


def discover_pages_from_directory(pages_dir, prefix):
    """
    Scans pages_dir for files named {prefix}_page_{N}.txt and returns
    the sorted list of page numbers found. Used when no
    *_pages_included.txt manifest exists.
    """
    if not os.path.isdir(pages_dir):
        raise FileNotFoundError(f"Pages directory not found: {pages_dir}")

    pattern = re.compile(rf"^{re.escape(prefix)}_page_(\d+)\.txt$")
    pages = []

    for filename in os.listdir(pages_dir):
        match = pattern.match(filename)
        if match:
            pages.append(int(match.group(1)))

    if not pages:
        raise FileNotFoundError(
            f"No files matching {prefix}_page_N.txt found in {pages_dir}"
        )

    return sorted(pages)


# FIX: "amended upto"/etc. used to reject ANY chunk under 200 chars that
# merely mentioned one of these phrases anywhere, even as an incidental
# footnote inside otherwise-legitimate short sub-rule text. Now it only
# rejects when the signal phrase makes up most of the chunk (i.e. the
# chunk basically IS the boilerplate, not real rule text that happens to
# reference it).
# FIX: a "header-only" chunk is clean_text that IS the rule/section title
# line itself ("39B.        Definitions.-") with no clause body attached.
# Seen when the model is asked to extract several sub-clauses of a rule
# but, unable to find their distinct text, echoes the header for each one
# instead. Matches "<number><optional letter>. <Title...>-" with nothing
# else on the line.
HEADER_ONLY_PATTERN = re.compile(r'^\s*\d+[A-Z]?\.\s+\S.*[-\u2013]\s*$')

# FIX: phrases the model uses to describe its own uncertainty rather than
# quote real page text. A "clause" whose content is the model talking
# ABOUT the page ("the term is not defined here") is not extracted law —
# it's a hedge that leaked into the output because nothing filtered it.
SELF_REFERENTIAL_PATTERNS = [
    r"\bis not defined (on|in) this page\b",
    r"\bnot defined (on|in) the (page|text|source)\b",
    r"\bcannot (be )?(find|determine|locate)\b",
    r"\bno (further )?(content|text|definition) (is )?(available|found|present)\b",
    r"\bthe (term|text|content) is not (present|available|specified)\b",
    r"\bthis (clause|page) does not (contain|specify)\b",
]
SELF_REFERENTIAL_RE = re.compile("|".join(SELF_REFERENTIAL_PATTERNS), re.IGNORECASE)

# FIX: the few-shot examples baked into MAIN_SYSTEM_PROMPT and
# CONTINUATION_ONLY_SYSTEM_PROMPT contain concrete sample text (e.g. the
# "digital certificate" / "e-intermediary" definitions) so the model
# understands the target shape. A small model, unable to find real content
# on an actual page, will sometimes echo this in-context example back as
# if it were page content instead of returning []. Any chunk whose text is
# a close match to these literal prompt examples is almost certainly
# leakage, not a real coincidence — reject it.
PROMPT_EXAMPLE_SNIPPETS = [
    "digital certificate\" means a digital certificate issued by an",
    "digital certificate\" issued by an agency approved by the board",
    "e-intermediary\" means a person registered as",
    "electronic transmission\" means a facsimile or electronic-mail",
]


def _looks_like_prompt_leakage(text_lower):
    return any(snippet in text_lower for snippet in PROMPT_EXAMPLE_SNIPPETS)


def is_good_chunk(chunk):
    """Return True unless the chunk is clearly front-matter/TOC junk,
    a header echoed as content, model self-commentary, or leaked
    few-shot example text from the prompts themselves."""
    if not isinstance(chunk, dict):
        return False

    text = (chunk.get("clean_text") or "").strip()

    # Completely empty or extremely short (lowered from 25 -> 15;
    # some short sub-rules like "(a) 5% of the value." are legitimate)
    if len(text) < 15:
        return False

    lower = text.lower()

    strong_bad_signals = [
        "table of contents",
        "arrangement of rules",
        "income tax manual\npart ii",
        "amended upto",
    ]
    for signal in strong_bad_signals:
        if signal in lower:
            # FIX: only reject if the signal phrase dominates the chunk —
            # i.e. this chunk is basically nothing but the boilerplate —
            # rather than any chunk under an arbitrary 200-char cutoff that
            # happens to contain the phrase anywhere.
            if len(text) < 200 and len(signal) / max(len(text), 1) > 0.3:
                return False

    # Reject pure chapter/part headings with no legal content
    if (lower.startswith("chapter") or lower.startswith("part-") or lower.startswith("part ")) \
            and len(text) < 80:
        return False

    # FIX: reject a chunk whose entire clean_text is just the rule/section
    # header line, with no clause body — see the 39B(f)/39B(g) case where
    # both clauses came back with clean_text == "39B.        Definitions.-"
    if HEADER_ONLY_PATTERN.match(text):
        return False

    # FIX: reject model self-commentary / hedging masquerading as content
    if SELF_REFERENTIAL_RE.search(text):
        return False

    # FIX: reject leaked few-shot example text from the system prompts
    if _looks_like_prompt_leakage(lower):
        return False

    return True


def dedupe_page_chunks(stamped_chunks):
    """FIX: drop chunks on the same page whose clean_text is identical.
    Sibling sub-clauses that all came back with the same text (e.g. every
    clause echoing the shared section header) are a symptom of the same
    failure HEADER_ONLY_PATTERN targets, but a belt-and-suspenders check
    here also catches near-duplicate output the pattern doesn't match."""
    seen = set()
    deduped = []
    for c in stamped_chunks:
        key = (c.get("page_range"), (c.get("clean_text") or "").strip())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(c)
    return deduped

def normalize_amendment_history(raw_list):
    """Flatten whatever shape the model gave us into plain strings."""
    if not isinstance(raw_list, list):
        return []
    out = []
    for item in raw_list:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            ref = item.get("reference", "")
            action = item.get("action", "")
            if isinstance(action, list):
                action = "; ".join(str(a) for a in action)
            out.append(f"{ref} — {action}".strip(" —"))
        else:
            out.append(str(item))
    return out

def load_excluded_pages(path):
    """
    Reads an optional exclusion/defer list (e.g. rules_exclude.txt,
    rules_defer.txt) and returns a set of page numbers to skip. Returns
    an empty set if the file doesn't exist - these are optional.
    """
    if not path or not os.path.exists(path):
        return set()

    excluded = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            excluded.update(int(n) for n in re.findall(r"\d+", line))
    return excluded


def load_included_pages():
    """
    Determines which Rules pages to process, in priority order:
      1. processed/rules_pages_included.txt, if it exists (explicit manifest)
      2. Otherwise, auto-discover from whichever rules_page_*.txt files
         actually exist in the resolved pages directory, then subtract
         any pages listed in rules_exclude.txt and rules_defer.txt if
         those happen to exist.
    """
    if os.path.exists(INCLUDED_PAGES_FILE):
        pages = []
        with open(INCLUDED_PAGES_FILE, "r", encoding="utf-8") as f:
            for line in f:
                pages.extend(int(n) for n in re.findall(r"\d+", line))
        return sorted(set(pages))

    print(
        f"{INCLUDED_PAGES_FILE} not found - auto-discovering pages "
        f"from {resolve_pages_dir()} instead.\n"
    )

    pages = set(discover_pages_from_directory(resolve_pages_dir(), PREFIX))

    excluded = set()
    excluded |= load_excluded_pages("processed/rules_exclude.txt")
    excluded |= load_excluded_pages("processed/rules_defer.txt")

    if excluded:
        before = len(pages)
        pages -= excluded
        print(f"Excluded {before - len(pages)} pages via rules_exclude.txt/rules_defer.txt\n")

    return sorted(pages)


def load_page_text(page_num):
    pages_dir = resolve_pages_dir()
    path = os.path.join(pages_dir, f"{PREFIX}_page_{page_num}.txt")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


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


# FIX: salvage partial JSON when generation was cut off by the token cap.
# We close any open string, drop the trailing incomplete object, and close
# the array. This recovers every COMPLETE object the model already
# generated instead of discarding the whole page because the last object
# ran out of room.
def salvage_truncated_json_array(raw_output):
    if not raw_output:
        return None
    clean = raw_output.strip()
    start = clean.find("[")
    if start == -1:
        return None
    body = clean[start:]

    # Walk the string tracking bracket/brace depth and whether we're
    # inside a string, so we can cut at the last point where we had a
    # complete top-level object.
    depth = 0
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


def call_ollama(system_prompt, page_text, page_num, temperature=0.1):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": build_user_message(page_text, page_num),
            },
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
        # FIX: surface whether Ollama stopped because it hit num_predict
        # ("length") vs finished naturally ("stop"), so callers can tell
        # a truncated response apart from a genuinely bad one.
        done_reason = data.get("done_reason")
        return content, done_reason
    except requests.exceptions.Timeout:
        print(f"    timed out after {REQUEST_TIMEOUT_SECONDS}s")
        return None, None
    except Exception as e:
        print(f"    request error: {e}")
        return None, None


def log_empty_page(page_num, page_text, attempts_log):
    """
    FIX: whenever a page ends up with zero chunks, write the page text and
    every raw model response that produced [] to an audit file, so an
    empty result can be spot-checked instead of just trusted. This is the
    safety net against silently losing real law.
    """
    os.makedirs(os.path.dirname(EMPTY_AUDIT_FILE) or ".", exist_ok=True)
    record = {
        "page_num": page_num,
        "page_text_preview": page_text[:1500],
        "attempts": attempts_log,
    }
    with open(EMPTY_AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ============================================================
# OPTIONAL TIER 3 - GEMINI ESCALATION (only if GEMINI_API_KEY set)
# ============================================================

def try_gemini_escalation(page_text, page_num):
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
            required=["clean_text"],
            properties={
                "section_number": types.Schema(type=types.Type.STRING),
                "clause_number": types.Schema(type=types.Type.STRING),
                "definition_term": types.Schema(type=types.Type.STRING),
                "clean_text": types.Schema(type=types.Type.STRING),
                "amendment_history": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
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
            contents=f"page_number: {page_num}\n\nParse this page:\n\n{page_text}",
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

def page_likely_has_content(page_text):
    text = page_text.strip()
    if len(text) < 40:
        return False

    # FIX: check POSITIVE signals of real legal content FIRST. Previously
    # the TOC-shape check ran first and could return False before these
    # signals were ever looked at — which meant a page full of a rate
    # table (short lines, lots of numbers — exactly what a valuation
    # table looks like) got misclassified as "not substantive" and its
    # empty model output was accepted with no retry/fallback/escalation.
    signals = [
        r"provided that",
        r"\bshall\b",
        r"\d+\s*%",
        r"rs\.?\s*\d",
        r"in accordance with",
        r"for the purposes of",
        r"\brule\s+\d",
        r"\bsection\s+\d",
        r"\bmeans\b",  # FIX: definitions clauses ("(ab) ... means ...") are
                        # real content but hit none of the original signals
    ]
    if any(re.search(s, text, re.IGNORECASE) for s in signals):
        return True

    if re.search(r"\d+\.\s+[A-Za-z][^\n]{40,}", text):
        return True

    # FIX: a page of lettered clauses with no rule header (continuation of
    # a definitions list) is real content even without any of the signals
    # above — see the page-14 case.
    if not HEADER_PATTERN.search(text) and CLAUSE_START_PATTERN.search(text):
        return True

    # Only now apply the negative TOC heuristic, and require it to be much
    # stronger evidence than before: real dot-leaders ("....") specifically,
    # not just "some text, then whitespace, then a number" (which also
    # matches ordinary table rows and column-formatted numbers coming out
    # of `pdftotext -layout`).
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if lines:
        toc_line_pattern = re.compile(r".{5,}\.{3,}\s*\d{1,4}$")
        toc_like = sum(1 for l in lines if toc_line_pattern.match(l))
        if len(lines) >= 8 and toc_like / len(lines) > 0.7:
            return False

    return False

def parse_page_with_all_tiers(page_num):
    try:
        page_text = load_page_text(page_num)
    except FileNotFoundError:
        print(f"  → Page text file not found for page {page_num}")
        return None

    if not page_text.strip():
        print(f"  → Page {page_num} is empty, skipping")
        return []

    # FIX: strip notification-preamble boilerplate before the model ever
    # sees the page (see NOTIFICATION_BLOCK_PATTERN above) — this is what
    # actually fixed page 13, where telling the model to "ignore" the
    # header wasn't reliable. page_text (unstripped) is kept for the
    # heuristic checks below and for the audit log, so a stripping mistake
    # would still be visible on review.
    model_text = strip_notification_boilerplate(page_text)
    if model_text != page_text:
        print(f"  → Stripped notification boilerplate from page {page_num} "
              f"before sending to the model")

    looks_substantive = page_likely_has_content(page_text)
    attempts_log = []

    # FIX: deterministic check (not model judgment) for the continuation-
    # only shape that was empirically confirmed to defeat the general
    # prompt (page 14: lettered clauses, no rule header). When detected,
    # try the small single-purpose prompt FIRST — it's cheaper and, per
    # the page-14 evidence, the general prompt reliably fails here anyway.
    is_continuation_shape = (
        not HEADER_PATTERN.search(model_text) and CLAUSE_START_PATTERN.search(model_text)
    )
    if is_continuation_shape:
        for temperature in (0.1, 0.5):
            raw, done_reason = call_ollama(
                CONTINUATION_ONLY_SYSTEM_PROMPT, model_text, page_num, temperature
            )
            chunks = extract_json_array(raw)
            if chunks is None and done_reason == "length":
                salvaged = salvage_truncated_json_array(raw)
                if salvaged:
                    chunks = salvaged
            attempts_log.append({
                "tier": "continuation_only", "temperature": temperature,
                "done_reason": done_reason, "raw_output": raw,
            })
            if chunks:
                plausible = [
                    c for c in chunks
                    if isinstance(c, dict) and is_good_chunk(stamp_chunk(dict(c), page_num))
                ]
                if not plausible:
                    print(f"  → continuation-only (temp={temperature}) returned "
                          f"{len(chunks)} chunk(s) but all failed validation — retrying")
                    continue
                print(f"  → Success via continuation-only prompt (temp={temperature}) "
                      f"- {len(chunks)} chunks")
                return chunks
        print("  → Continuation-only prompt also returned 0 chunks — "
              "falling back to general-purpose tiers")

    for attempt in range(1, MAX_LOCAL_ATTEMPTS + 1):
        temperature = RETRY_TEMPERATURES[min(attempt - 1, len(RETRY_TEMPERATURES) - 1)]
        raw, done_reason = call_ollama(MAIN_SYSTEM_PROMPT, model_text, page_num, temperature)
        chunks = extract_json_array(raw)

        if chunks is None and done_reason == "length":
            # FIX: response was cut off by num_predict, not malformed by
            # the model. Try to salvage the complete objects before
            # giving up on this attempt.
            salvaged = salvage_truncated_json_array(raw)
            if salvaged:
                print(f"  → Attempt {attempt} was truncated at {NUM_PREDICT} tokens; "
                      f"salvaged {len(salvaged)} complete chunk(s)")
                chunks = salvaged

        attempts_log.append({
            "tier": "main", "attempt": attempt, "temperature": temperature,
            "done_reason": done_reason, "raw_output": raw,
        })

        if chunks is not None:
            if chunks == []:
                print(f"  → Main prompt returned 0 chunks (attempt {attempt})")
                # FIX: no longer gated on looks_substantive — even a page
                # the heuristic thinks looks empty gets at least one more
                # look from a different prompt before we accept "empty".
                continue

            # FIX: a non-empty response can still be entirely garbage
            # (header echoed as every clause's text, hallucinated/leaked
            # few-shot example content, self-referential hedging). Filter
            # through is_good_chunk() before treating this as success —
            # otherwise the retry ramp never fires for exactly the
            # "confidently wrong, not empty" failures it exists to catch.
            plausible = [
                c for c in chunks
                if isinstance(c, dict) and is_good_chunk(stamp_chunk(dict(c), page_num))
            ]
            if not plausible:
                print(f"  → Main prompt returned {len(chunks)} chunk(s) on attempt "
                      f"{attempt} but all failed validation (echoed header / "
                      f"self-referential / leaked example text) — retrying")
                continue

            print(f"  → Success on attempt {attempt} (main prompt) - {len(chunks)} chunks")
            return chunks
        print(f"  → JSON parse failed (main prompt, attempt {attempt})")

    # FIX: fallback is now ALWAYS tried when main comes back empty/failed,
    # not only when the (fallible) heuristic agreed the page looked
    # substantive. This is the main fix for silently-dropped pages.
    raw, done_reason = call_ollama(FALLBACK_SYSTEM_PROMPT, model_text, page_num, temperature=0.2)
    chunks = extract_json_array(raw)
    if chunks is None and done_reason == "length":
        salvaged = salvage_truncated_json_array(raw)
        if salvaged:
            print(f"  → Fallback was truncated; salvaged {len(salvaged)} complete chunk(s)")
            chunks = salvaged

    attempts_log.append({
        "tier": "fallback", "done_reason": done_reason, "raw_output": raw,
    })

    if chunks is not None:
        if chunks != []:
            print(f"  → Success with fallback prompt - {len(chunks)} chunks")
            return chunks
        print("  → Fallback also returned 0 chunks")
    else:
        print("  → JSON parse failed (fallback prompt)")

    # FIX: last-resort local attempt with the narrow continuation prompt,
    # in case the deterministic shape check above didn't fire (e.g. an
    # OCR/extraction quirk hid the clause markers from the regex) but the
    # underlying page is still this same "no header, just clauses" shape.
    if not is_continuation_shape:
        raw, done_reason = call_ollama(
            CONTINUATION_ONLY_SYSTEM_PROMPT, model_text, page_num, temperature=0.3
        )
        chunks = extract_json_array(raw)
        if chunks is None and done_reason == "length":
            salvaged = salvage_truncated_json_array(raw)
            if salvaged:
                chunks = salvaged
        attempts_log.append({
            "tier": "continuation_only_last_resort", "done_reason": done_reason,
            "raw_output": raw,
        })
        if chunks:
            print(f"  → Success via last-resort continuation-only prompt - {len(chunks)} chunks")
            return chunks

    chunks = try_gemini_escalation(page_text, page_num)
    if chunks is not None:
        print(f"  → Success via Gemini escalation - {len(chunks)} chunks")
        return chunks

    # FIX: always log the audit trail before deciding the final outcome,
    # whether we end up accepting empty or flagging for manual review —
    # so every "this page had nothing" call is reviewable, not just trusted.
    log_empty_page(page_num, page_text, attempts_log)

    if looks_substantive:
        print(f"  → WARNING: page {page_num} looks substantive but all tiers "
              f"returned 0 chunks — flagging for manual review")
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
    pages = load_included_pages()
    print(f"Parsing {SOURCE_DOCUMENT} ({SOURCE_TYPE})")
    print(f"Pages to process: {len(pages)}")
    print(f"Reading pages from: {resolve_pages_dir()}\n")

    all_chunks = load_existing_output()
    done_pages = {c.get("page_range") for c in all_chunks if c.get("page_range")}
    remaining = [p for p in pages if str(p) not in done_pages]

    print(f"Resuming - {len(all_chunks)} chunks already parsed, "
          f"{len(remaining)} pages remaining\n")

    still_failed = []

    for i, page_num in enumerate(remaining, 1):
        print(f"[{i}/{len(remaining)}] Processing page {page_num}...")

        chunks = parse_page_with_all_tiers(page_num)

        # None means every tier failed (missing page file, parse failure
        # on all tiers, or a substantive-looking page that all tiers
        # still returned 0 chunks for) — flag it, don't try to iterate it.

        if chunks is None:
            print(f"  → FAILED: page {page_num}")
            still_failed.append(page_num)
            continue

        # Clean + stamp + filter bad chunks
        stamped = []
        for item in chunks:
            candidates = item if isinstance(item, list) else [item]
            for sub in candidates:
                stamped_chunk = stamp_chunk(sub, page_num)
                if stamped_chunk and is_good_chunk(stamped_chunk):
                    stamped.append(stamped_chunk)

        # FIX: drop same-page duplicate clean_text (header-echo / repeated
        # leakage that produced multiple distinct chunk objects with
        # identical text — is_good_chunk() catches many of these but not
        # all shapes, so this is a second pass).
        stamped = dedupe_page_chunks(stamped)

        if not stamped:
            print(f"  → No valid legal chunks on page {page_num} (filtered)")
            # Genuinely empty/TOC page — treated as successfully processed (empty).
            continue

        all_chunks.extend(stamped)
        save_output(all_chunks)

    print(f"\nTotal Rules chunks: {len(all_chunks)}")

    if still_failed:
        with open(STILL_FAILED_FILE, "w", encoding="utf-8") as f:
            f.write(", ".join(str(p) for p in still_failed))
        print(f"{len(still_failed)} pages failed: {still_failed}")
        print(f"Saved to {STILL_FAILED_FILE}")
    else:
        print("All pages parsed successfully.")

    print(f"\nEmpty-result audit log (review this before trusting any [] page): "
          f"{EMPTY_AUDIT_FILE}")


if __name__ == "__main__":
    main()