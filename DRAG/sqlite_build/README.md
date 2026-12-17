# SAHARA knowledge base: deterministic SQLite build

Python only, no LLM. One file, `sahara.db`. Every row traces back to a source PDF (by sha256) and a page.
Replaces the old LLM-parsed Chroma library in `DRAG/library/` (left untouched).

## Stages

| Stage | Script | Fills | Status |
|---|---|---|---|
| 1 | `01_extract_pages.py` | `source_doc`, `page`, `span` | done (Ordinance) |
| 2 | `02_parse_sections.py` (logic in `parse_lib.py`) | `line`, `provision`, `footnote` | Ordinance: open until signed off (see below) |
| 3 | Finance Act / SRO amendments | `amendment` | later |
| 4 | slab tables (hand-entered, script-checked) | `slab` | later |
| 5 | concept table + FTS5 index | `concept`, `provision_fts` | later |

`schema.sql` defines every table now, so the whole design is visible. Each stage records a `build_run`,
writes anything odd to `build_issue`, and exits with code 1 if an ERROR is left without a waiver.

## Status: business scope closed (18 sign-offs, Laiba, commit 8be4d0f)

The salaried work repeated for small business owners (`checks/scope_business.csv`, 43 provisions: s.18-35, 57,
99B, 113, 114A, 147, 153, 174, 177, 181, 181A, 235, 236G/H, Division I clause (1), Division IX, the WHT rate
Divisions and the Third Schedule). Four sign-offs, all signed 2026-11-28:

- **business_bracket_warns:** 9 unmatched brackets (s.18, 21, 56A, 113, 147 ×3, 181, 236K) all printed that way in
  the FBR PDF (`checks/bracket_verdicts_business_ITO2001.csv`). Stage-2 fixes for this scope (run 92) were general
  parser rules: footnotes with indented or bracketed numbers, footnotes carried to the next page.
- **business_slab_table (run 97):** clause (1) Table, pdf p.491 (printed 490), 6 brackets 0/15/20/30/40/45%,
  `checks/slab_business_ITO2001.csv` for TY2026 and TY2027 (FA 2026 does not amend clause (1)). The superseded
  FA 2024 table in footnote 1 does not leak into the parsed clause (`python show_provision.py --absent ...`).
  The proviso (professional-firm AOP: 40% instead of 45% in row 6) is not in the slab rows: the calculator must apply it.
- **concept_table_business (run 98):** 54 rows in `checks/concepts_business.csv`.
- **retrieval_check_business (runs 99-100):** 51/51 questions (21 business, 30 salaried) find their provisions in the top 3.

The two inventory sign-offs were re-signed after the business rows were added (ITO 500 rows, Rules 428 rows).

## Status: stages 1-4 closed (14 sign-offs, Laiba, commit c0e5b9c)

- **4e WHT card (run 83):** `python 04_wht_card.py`: TY2027 card, 154 rows; the 8 s.149 rows equal the signed
  slabs; FA 2026 insertions (151B, 154B, Div IC, Div IIIAB) linked to their amendments. Open WARN: pension surcharge.
- **4b SRO register (run 87):** `python 04_sro_register.py` loads `checks/sro_register.csv` (17 SROs, checked by
  Laiba): 13 in force, 2 drafts never applied, 2 superseded by 644(I)/2026.
- **4c (run 88):** `python 04_sro_amendments.py` attaches the Rules changes of SROs 17 and 879 (3 instructions).
- **4d (runs 89-90):** SROs searchable (exact by number, BM25 over in-force ones); `03_check_retrieval.py` still 30/30.
- Known gap: SROs of 2024-2025 and the Rules after 24 Nov 2023 are not collected.

## Stage 5: meaning-based search (built 2026-12-01; on by default since 2026-12-02)

Questions in Urdu script, mixed Urdu and English, or everyday wording share no words with the law, so BM25 finds
nothing for them (baseline on `checks/eval_retrieval.csv`: Urdu script 0/29, mixed 0/6 in the top 3).
`dense.py` adds a fourth step:

- Every in-force section, schedule part, division and clause of the Ordinance and the Rules is cut into pieces of
  180 words, with 40 words shared between neighbouring pieces. Each piece is labelled with its place (for example
  "Income Tax Ordinance 2001, section 116. RETURNS > Wealth statement."). 2250 pieces from 850 provisions.
- The pieces are encoded with `intfloat/multilingual-e5-small` (MIT licence, 384 dimensions, about 48 s on Laiba's
  laptop). The model runs where the database is read; the law text is never sent anywhere.
- SROs are not embedded: their OCR text is largely garbled, and in the first dev run such pieces came out on top
  for unrelated Urdu questions. They stay reachable by exact reference and BM25.
- `lookup.retrieve_law_sections` keeps exact and concept hits first, unchanged. The places after them are filled from BM25 and
  meaning-based search merged by reciprocal rank fusion (k=60), at section level.

```
pip install sentence-transformers           # once, in the venv
python 05_build_dense.py                    # the vectors into sahara.db; rerun after ANY rebuild of the provisions
python 03_check_retrieval.py                # the gate, as the API runs (dense on)
python 05_eval_retrieval.py --split dev     # measurement (add --no-dense to compare with BM25 only)
```

**Switch.** On unless `SAHARA_DENSE=0`. It falls back to BM25 alone, and says so, when the database has no
vectors, when the vectors were built from older text (the stored passage hash no longer matches), or when the model
cannot be loaded. The gate reports the first two as warnings (errors with `--dense`) and a model that cannot load
as an error. `/version` reports `dense.enabled`, `fresh`, the model and the passage hash.

**Results** (top 3 / first place / MRR@10; `reports/05_test_*.json`, run 2026-12-02):

| Test half (35 questions, used once) | BM25 only | With dense |
|---|---|---|
| Urdu script (18) | 0/18, 0/18, 0.000 | 7/18, 3/18, 0.269 |
| English (11) | 5/11, 5/11, 0.485 | 6/11, 6/11, 0.556 |
| Mixed Urdu and English (6) | 0/6, 0/6, 0.000 | 0/6, 0/6, 0.000 |
| All | 5/35, 5/35, 0.152 | 13/35, 9/35, 0.313 |
| Questions with no result at all | 23 | 0 |

Choices made on the dev half (14 questions; Urdu script 11): e5-small plain 6/11 in the top 3; with hubness
correction (CSLS) 4/11, rejected; e5-base 5/11, a tie at four times the size, so e5-small was kept. The gate passed
65/65 with every variant. Still missed by every variant: mixed Urdu and English questions, Roman Urdu outside the
concept table, and one in two English paraphrases. These are the reranker's starting point.

## Stage 5b: Urdu glossary (2026-12-02)

The concept table and BM25 read only a-z words, so a question in Urdu script reached neither, even when the same
question in English was answered by the concept table. `checks/glossary_urdu.csv` maps Urdu-script and Roman Urdu
tax words to English (بونس -> bonus, کاٹا گیا -> deducted, kat gaya -> deducted). `lookup.retrieve_law_sections` appends the
English of every glossary term in the question; concept hits found that way come after the question's own, and
BM25 reads the question plus the English. Meaning-based search still reads the question as asked.

- Spellings are folded before matching (Arabic yeh, kaf and heh; diacritics; superscript alef), so زکوٰۃ and زکوۃ match.
- Longer terms win, and a word used by a longer term is not matched again.
- Rows are general tax vocabulary, not words taken from the measurement questions. Each row needs `checked_by`.

```
python 05_load_glossary.py                  # refuses to load while any row is unchecked
python 05_load_glossary.py --provisional    # loads unchecked rows for measuring; the gate fails until they are checked
```

Dev half, without meaning-based search (2026-12-02, provisional rows): Urdu script 0/11 -> 10/11 in the top 3,
gate 65/65. Most dev Urdu questions are translations of English questions the concept table already answers, so
this overstates what new questions will see; the final number comes from new questions written outside the team.

## Outside questions and what they changed (2026-12-02)

`checks/eval_holdout.csv`: 14 questions written by someone outside the team, expected sections signed by Laiba,
measured once with dense and the glossary: **7/14 in the top 3, 4/14 first**. Every miss was a vocabulary gap (the
right section was nowhere in the top 10), not a ranking problem, so the reranker was put on hold. These questions
are dev questions from now on; the next honest number needs a new batch from someone else.

Fixes, all general rather than per question:
- Urdu sentence forms: a glossary term ending in -ah / -yah / -a also matches its sentence forms (خرچہ: خرچے, خرچوں).
- `checks/glossary_urdu_2.csv`: cash withdrawal, freelance and foreign clients, buying, late, well-known charities.
- `checks/concepts_general.csv`: provisions outside the signed parse scopes (text not hand-checked): s.231AB cash
  withdrawal, s.154A export of services, s.182 penalty, s.231B motor vehicles (decision 2026-12-02: added, after
  a real user asked about it; removed from known_gaps_retrieval.csv), and "how much tax" -> the slabs.
- `checks/retrieval_questions_general.csv`: 5 gate questions for them.

Without dense (measured here): outside questions 4/14 -> 9/14; gate 70/70.

Second round (the two remaining misses, fixed in general ways): plain "expense(s)" -> s.20; claiming back withheld
tax -> s.168 ("claim back", "adjustable tax", wapas lena, واپس لینا); refund -> s.170; خرچے میں ڈال -> deductible
expenses. Files: concepts_general_2.csv, glossary_urdu_3.csv, retrieval_questions_general_2.csv (numbered files
keep their scope: concepts_general_2.csv is scope general). Without dense: gate 73/73, test half 21 -> 22/35,
dev unchanged, outside questions: h03 and h04 now found.

## Batches 2 and 3 of outside questions (2026-12-02)

Measured once each, with dense and the glossary, before any fix (every listed section must be in the top 3):
- Batch 2 (`checks/eval_holdout_2.csv`, 13 scored, Urdu script, many topics outside the salaried and business
  scope): 2/13; an expected section first for 5/13.
- Batch 3 (`checks/eval_holdout_3.csv`, 20 scored, salaried and business topics): 9/20; Roman Urdu 4/5, Urdu
  script 4/10, mixed 1/5.
Out-of-scope rows are listed, not scored; Sahara still returns sections for them (the answer step must hedge
when there is no exact or concept hit).

Fixes from batch 3 (general vocabulary; batch 3 is a dev set from here on): glossary_urdu_4.csv (exemption,
depreciation spelled in two parts, forms of "deduct", treasury, records and receipts, personal bank account),
concepts_general_3.csv (exemption -> Second Schedule Part I, treasury and deposit -> s.160, records -> s.174,
bank account -> s.114A, non filer -> Tenth Schedule), retrieval_questions_general_3.csv (5 gate questions).
Without dense: batch 3 9/20 -> 16/20 (mixed 1/5 -> 4/5, Urdu script 4/10 -> 8/10); gate 78/78; dev, test and
batch 1 unchanged.

## Hand-check, coverage, the grounded signal and mixed scripts (2026-12-02)

- `checks/handcheck_sections.csv`: sections that concept rows point at outside the signed scopes, with PDF pages and
  the start of the parsed text. Laiba compares each with the PDF and writes verdict ok (or fix) and her name.
  03_load_concepts warns `concept_target_unchecked` for every concept target outside the scopes without a signed ok.
- `concepts_coverage.csv`, `glossary_urdu_5.csv`, `retrieval_questions_coverage.csv`: rental income (s.15, s.155),
  capital gains (s.37, s.37A, s.236C), profit on debt (s.151, s.7B), agricultural income (s.41), remittances
  (s.111), not on the ATL (Tenth Schedule). Sign them only after their sections are hand-checked. The gate questions
  were written for these rows, not taken from any holdout batch.
- Grounded signal: `lookup.grounded(hits, conn)` and `/retrieve` -> `"grounded"`. True when a hit is an exact
  reference or a concept row whose term is not on the weak list (`checks/weak_terms.csv`, signed). False: the
  answer step should say it is not sure. Without the weak list, the school-fee question (via "exemption") and the
  IRIS-password question (via "iris") were grounded; with it, neither is, and 5 of 133 in-scope questions that
  matched only a weak word also hedge.
- Mixed scripts: `lookup.render_english` reads the question left to right; a glossary term becomes its English, a
  Latin word stays, so a phrase split across scripts reads as one ("کمرشل electricity bill" -> "commercial
  electricity bill"). Glossary rows may be kind `mixed` ("atl سے نکل" -> "not on atl").
- Batch 2 is a dev set now: its misses chose these topics. The next held-out number needs a new batch on them.

Without dense, every new row provisionally signed: gate 86/86; batch 3 16 -> 17/20; dev, test half and batch 1
unchanged; batch 2 (dev) 3 -> 6/13.

## Cross-references, combination rules and batch 4 vocabulary (2026-12-02, dev work: batch 4 is seen)

- Cross-references (`lookup.cross_references`): when an exact or concept hit is an Ordinance section whose own text
  says "taxable under section N" or names "Division X of Part Y of the First Schedule", those provisions follow the
  concept hits, marked via="xref" (s.37 -> Division VIII, s.151 -> s.7B, s.236K -> Division XVIII). All 63 division
  references in the Ordinance resolve. At most 3 per hit. xref hits never ground an answer on their own.
- Combination rules (`checks/concept_rules.csv`, signed, table concept_rule): when every term of a rule occurs, its
  provision comes first. For questions where a short general term won: salary + advance tax -> s.149 (not s.147);
  salary + deducted + fbr -> s.165; active taxpayers list + penalty / last date / late -> s.182A; purchase +
  expenses or depreciation -> s.22 (not s.20).
- `concepts_general_4.csv`, `glossary_urdu_6.csv`: back on the ATL, rented out, property or plot purchase (s.236K),
  keep accounts; forms of خریدنا. s.165 and s.236K are on the hand-check list (`checks/handcheck_sections_2.csv`).
- `retrieval_questions_general_4.csv`: 6 regression questions written for these rules, not taken from any batch.

Without dense, rows provisionally signed: regression gate 92/92; batch 3 (dev) 17 -> 19/20; batch 4 (dev now, 12
answerable incl. seen rows) 5 -> 8/12; dev, test half, batches 1 and 2 unchanged.

## Status: stage 3 done

- **3a/3b done.** FA 2026 s.5 parsed: 48 items, 127 instructions, all resolved, 0 blocking (run 54). The one
  finding in the salaried scope, (2)(b) old words not found, was reviewed by Laiba (`checks/amendment_verdicts_FA2026.csv`).
- **3c done (run 55).** `python 03_load_slabs.py` loaded 14 slab rows; every amount and rate is found in the law's
  own text (TY2026 the parsed clause, TY2027 the FA 2026 amendment) and the brackets chain.
- **3e done (run 62).** `python 03_load_concepts.py`: 75 approved rows, 68 terms (`checks/concepts_salaried.csv`).
- **Closing check (run 63).** `python 03_check_retrieval.py`: 30/30 salaried test questions find their provisions in
  the top 3 (`checks/retrieval_questions_salaried.csv`, expected answers checked by Laiba).
- Edit the `checks/*.csv` files in a text editor, not Excel: Excel rewrites dates (`25-11-26`) on save, and the
  loaders reject them.
- **Ordinance sign-off 3 reopened and re-signed (2026-11-25, Laiba).** The FA 2026 amendments pointed at two
  sections the parser had missed: s.4AB (the surcharge, printed `(4AB) Subject to ...` like a sub-section) and
  s.227D (heading `227D.- ...`). Both are now parsed (a bracketed number is a section only when a footnote on the
  same page says "Section (N) inserted"; a dash after the full stop is accepted), added to
  `checks/inventory_ITO2001.csv` as hand rows and checked by Laiba (pdf p34, p445). Stage 2 run 53: 370 sections,
  0 blocking. The earlier status follows.

## Status (run 18): stage 2 on the Ordinance is closed

Stage 2 on the Ordinance passes with 0 ERRORs and a clean salaried scope; the footnote-zone methods disagree on
26 pages, all outside the scope and flagged `needs_verification`. All three sign-offs are recorded in
`checks/signoffs.csv`:

1. **signed 2026-11-24 (Laiba)**: the 8 `brackets_unbalanced` WARNs in the salaried scope. All 14 unmatched
   brackets (s.4, 13, 60A, 61, 101, 114 ×7, 116, 169) were checked on the printed pages and are printed that way
   in the FBR PDF; none was lost by the parser. Page and reason per bracket in `checks/bracket_verdicts_ITO2001.csv`
   (found with `python bracket_report.py`). The WARNs stay visible as documented source defects;
2. **signed 2026-11-24 (Laiba)**: the salaried slab table (First Schedule, Part I, Division I, clause (2)). Both
   tables are in `checks/slab_salaried_ITO2001.csv` with their sources: TY2026 (6 rows, Ordinance pdf p.493) and
   TY2027 (8 rows, Finance Act 2026 s.5 item (44)(a)(i), in force 1 July 2026; equal to the reference book p.386).
   `tests/test_checks_files.py` re-checks both on every run (contiguous slabs, rising rates, and each fixed
   amount equal to the tax at the top of the slab before it);
3. **signed 2026-11-25 (Laiba)**: the section inventory, `checks/inventory_ITO2001.csv` (498 rows). The 52 hand
   rows from `make_inventory.py` were checked against the Ordinance PDF pages and all match; the other 446 are
   marked `auto` and rest on the stage-2 cross-checks. This is a check against the same PDF the parser reads, not
   an independent printed edition. Runs 17 and 18: 0 blocking errors.

### Income Tax Rules, 2002 (RULES2002, prefix ITR): stage 2 closed (run 40)

`python 02_parse_sections.py --doc-id RULES2002 --prefix ITR` passes with 0 ERRORs: 357 rules, 27 chapters,
2 schedules, no unexplained rule gap. The Rules have their own parsing profile (`PROFILES["ITR"]` in
`parse_lib.py`): footer page numbers, three-line running headers, the cover and contents kept as front matter,
untitled rules, '[19D].' headings, detached footnote markers, 'PART-IX OF THE FIRST SCHEDULE'. The Ordinance
profile is unchanged (Ordinance runs 22-on: no change). Signed by Laiba on 2026-11-25 in `checks/signoffs.csv`:

1. **rules_scope_bracket_warns**: salaried scope = rules 3-7 (Part I, Salary); its one WARN is the bracket of the
   Part I substitution (opens p15, closes after rule 7 on p16), printed that way in the source;
2. **rules_form_pages**: pp.378, 380, 446, 455, 470, 477, 511, 799, 927 are forms printed as images or forms inside
   rule 231C; listed in `checks/needs_verification_pages.csv`, where their checks are WARN and provisions flagged;
3. **rules_section_inventory**: `checks/inventory_RULES2002.csv`, 40 hand rows all match, 385 auto.

Known limits, recorded in the inventory notes: rules 47-66 are inferred to be the omitted Part III of Chapter IX
(the note does not list them); Second Schedule Parts III, V, VI, VIII are not in the text, VII and IX are image
pages; the printed table of contents is an OCR layer and is not used as a check; the Rules are amended only up to
24 Nov 2023 (later changes would come from the SROs).

Stage 3: see the status at the top.

## Run stage 1

```bash
cd DRAG/sqlite_build
pip install -r requirements.txt
python -m pytest -q tests
python 01_extract_pages.py --pdf ../source_docs2026-08/<ordinance file>.pdf ^
    --doc-id ITO2001 --title "Income Tax Ordinance, 2001" --version-date 2025-07-31 ^
    --sample-pages 1,116,804
```
(`^` continues a line in Windows cmd; use `` ` `` in PowerShell, `\` in bash.)

Re-running the same `--doc-id` needs `--replace`. The script refuses if the PDF is a different file from the
one stored (different sha256) unless `--replace` is given, so a silent swap of source files cannot happen.

## What stage 1 stores

- `pdf_page`: position in the PDF file (1-based). `printed_page`: the number printed on the page, found as the
  bottom-most (else top-most) bare number in the outer 10% of the page, then checked against its neighbours:
  `detected`, `missing`, or `out_of_sequence`. Citations will use both.
- `raw_text`: exactly what PyMuPDF returns, unmodified (no header/footer removal: that is stage 2's job, using spans).
- `method`: `text_layer`, or `no_text_layer` (an ERROR: scanned page, needs OCR).
- `span`: every text span with position, font, size and flags (superscript = bit 0), for footnote markers.

## Run stage 2 (Ordinance)

```bash
python 02_parse_sections.py --doc-id ITO2001 --sample ITO/s149,ITO/s12,ITO/sch1/pI
```
Each run also reports `changes_since_previous_run`, `sections_added/removed_since_previous_run`, and keeps
per-page footnote counts in `page_stats` for the regression guard; `python diff_runs.py 3 4` lists the issues that appeared
or disappeared between any two runs, page by page (all runs stay in `build_issue`).

The console output is UTF-8 (law text has “ ” — ’), and the whole PASTE block, including the full list of
ERROR/WARN on salaried-scope pages and every footnote-zone disagreement, is also saved as
`reports/02_console_<doc>.txt` to attach.

`--dump-pages 491,497` prints every line of those pages with its zone, x, y and font size (for tuning a page
without sharing the database).

How it reads a page:
- **Lines**: spans are grouped into visual lines by vertical overlap. A footnote marker becomes `{{fn:N}}`: either
  MuPDF flagged it superscript, or (at the start of a line, where MuPDF cannot flag it) it is a bare number that
  is smaller and raised just before `[`. The summary reports how many markers came from each rule.
- **Zones**: the running header (`Chapter III – …`, top 12%), the printed page number, and footnotes. The footnote
  block is found two ways, and the build says which one it used on every page (`footnote_zone_verdicts`):
  - A (runs 1–3): the run of footnote-size lines at the bottom of the page that starts with a footnote number;
  - B (run 4): from footnote number 1 to the bottom of the page whatever the font, because a quoted old table
    or its closing `]”` can be printed in body size (pp. 491, 497, 511).
  If they agree, fine. If A stopped only at a body-size line of at most 3 characters (the closing `”` of an old
  table quoted from the page before, p498) and otherwise equals B, B is used (`extended`). If B only adds lines at or below footnote 1 that A missed (`extended`, `only_B`), B is
  used and listed as INFO. Any other difference is `footnote_zone_disagreement` (the console lists separately
  the pages where only text continued from the previous page differs): A is used and the page is
  reported (ERROR in scope). Lines with no text once markers and brackets are removed (blank lines, `[ ]`) are
  left out of that comparison and only counted in the detail. A footnote number may touch its first word (`{{fn:1}}Inserted by…`); a body marker
  is the one that sits on a `[`.
- **Footnotes**: numbers restart at 1 on each page. A line opens a new footnote only if it carries the NEXT
  number (a skip of one or two is allowed with a WARN) and its number sits at the left edge of the footnote
  block. Numbered rows of a quoted old table, and the old text's own markers, are indented or out of sequence,
  so they stay inside the footnote they belong to.
- **Structure**: CHAPTER, PART, sections (`N. Title.—` with any dash variant), subsections `(1)`, `(1A)`,
  schedules (`THE FIRST SCHEDULE`), their parts, Divisions (`ITO/sch1/pI/divI`) and the clauses of a Division
  (`ITO/sch1/pI/divI/cl2`: the salaried slab table). Section headings are chosen as the longest increasing run of
  candidate numbers, so a stray numbered line cannot reorder the law; every candidate not chosen is reported.

Checks (in `checks/scope_salaried.csv` scope they are ERRORs and fail the run; elsewhere WARNs):

| Check | Catches |
|---|---|
| `rejected_heading_candidate` | a heading-shaped line that breaks the section order: stray line or missed heading |
| `section_gap` | a missing section number that no "Section N omitted" / "The omitted section N" footnote explains |
| `header_chapter_mismatch` | the page's printed running header disagrees with the chapter found in the body |
| `marker_without_footnote` / `footnote_without_marker` | markers and footnotes on a page do not pair up |
| `duplicate_id`, `duplicate_footnote_marker`, `unowned_line` | structural errors |
| `superseded_text_in_body` (always ERROR) | a footnote's "… substituted … read as follows" text inside a provision: a footnote block was read as law |
| `quoted_text_in_body` (always ERROR) | a quoted block opens (`“Table`, `“Division …`) or closes (a line that is only `”` / `]”`) inside a provision: old law quoted in a footnote, found by its quotation marks rather than by "read as follows" |
| `quoted_text_missing` (always ERROR) | a footnote introduces old text ("read as follows") but none follows it |
| `footnote_count_dropped` (always ERROR) | a page has fewer footnotes than in the previous run, and a lost footnote's text is not inside another footnote |
| `golden_*` (always ERROR) | the hand-checked headings in `checks/golden_<doc>.csv` |
| `inventory_*` (always ERROR) | once reviewed, the full section list in `checks/inventory_<doc>.csv` |
| `division_gap` (WARN; INFO if a nearby footnote says "Division VI omitted", "Division VI and VIA omitted", any case) | a Division number missing, reported on the page where the gap is |
| WARN only | `subsection_gap` (INFO if a footnote of the section says it was omitted), `part_gap`, `brackets_unbalanced`, `section_very_long/short`, `marker_repeated` (INFO when its footnote exists) |

**The PDF has no table of contents**, so the independent section list is the reference book. Each run writes
`reports/inventory_draft_<doc>.csv`. `python make_inventory.py` turns it into `checks/inventory_<doc>.csv`
(it will not overwrite an existing one without `--force`):

- **hand** rows, listed first with `checked_by` empty: the whole salaried scope, the known tricky provisions
  (re-inserted sections, both sides of the s.230E gap, Divisions IIIB/IV, the salary chapter and parts) and a
  random sample of 20 other sections spread over the chapters (seed 2026, so the same sample every time). Check
  each against the book, put your name in `checked_by`, and write any difference in `note`;
- **auto** rows, `checked_by` = `auto`: not checked against the book; they rest on the stage-2 cross-checks
  (independent pdftotext section list, running headers, gaps explained by omission footnotes, golden headings).

Until every hand row has a name, stage 2 fails with `inventory_extra`. From then on any difference from the
inventory fails the build.

`checks/scope_salaried.csv` is a proposed salaried scope: confirm or edit it.

## Known limitation: law tables printed in small type (group B)

Some law tables are printed in footnote-size type: the s.182 penalty table (pp. 381–394) and parts of the
Second Schedule (e.g. the equipment list on p641). Method A then reads their rows as footnotes (row "22 Where
an offshore tax evader…" on p391 becomes "footnote 22"), so that law text is missing from its provision; method B
finds no footnote 1 there, so the page stays in the `footnote_zone_disagreement` list.

Until this is fixed, every provision and footnote with a line on such a page has `needs_verification = 1` and a
`verification_note`; later stages must not present those as verified. The pages are those listed in
`checks/needs_verification_pages.csv` (pp. 381–394, p641) plus every page the zone methods still disagree on.
A flagged provision inside the salaried scope fails the build (`scope_needs_verification`).

Pages whose body is only empty-bracket placeholders (`1[ ] 2[ ]`, the rest of the page footnotes quoting omitted
law: group A, e.g. pp. 90, 132, 505) are handled: method B accepts footnote 1 below such a body.

**Separator rule: tested and rejected (run 13, decided by Laiba).** The idea was that a blank 12pt line sits
directly above each real footnote block (p391: y=571.6; p641 has none). `separator_report.py` (read-only) tested
it on all 804 pages: it would change the footnote zone of 50 pages, in both directions. Law lines would become
footnotes on pp. 100, 162, 167 and 578, and real footnotes would be lost on pp. 381, 383, 385 and 387. The footnote
zone is therefore left as it is; s.182 and the Second Schedule tables stay `needs_verification`. The report
script is kept only as a diagnostic.

## Mutation test on real pages

`tests/test_real_mutation.py` runs only where `sahara.db` exists (stages 1 and 2 done). It copies the database,
prints the footnote block of p498 and p511 in body-size type, re-runs stage 2 on the copy and requires
`quoted_text_in_body` on both pages (p498 has no "read as follows", so the quotation marks alone must catch it).
Its control step requires the unmutated last run to be clean on those pages. It takes as long as one stage-2 run.

## Waivers

A known, accepted ERROR (e.g. a blank page) is waived in `waivers.csv`, committed to git:

```
code,doc_id,object_id,reason,approved_by
no_text_layer,ITO2001,804,blank back cover,Laiba
```
