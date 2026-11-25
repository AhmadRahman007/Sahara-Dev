-- SAHARA knowledge base: deterministic build, no LLM.
-- One SQLite file (sahara.db). Every row traces back to a source PDF (sha256) and a page.
--
-- Stage 1 (01_extract_pages.py) fills: source_doc, page, span.
-- Stage 2 (02_parse_sections.py) fills: line, provision, footnote.
-- Every stage fills build_run and build_issue. Later stages fill the rest; their tables are defined now.
--
-- Rules for every stage:
--   * IDs come from the legal address (e.g. ITO/s149/ss1/cl(a)), never from row order.
--   * Nothing is dropped silently: anything a stage cannot place is written to build_issue.
--   * A stage exits non-zero if it leaves an ERROR that has no matching row in waiver.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- sources and pages (stage 1)

CREATE TABLE IF NOT EXISTS source_doc (
    doc_id            TEXT PRIMARY KEY,          -- short stable name, e.g. ITO2001, RULES2002, FA2026
    title             TEXT NOT NULL,
    version_date      TEXT,                      -- "amended up to" date printed on the PDF, ISO yyyy-mm-dd
    file_name         TEXT NOT NULL,
    sha256            TEXT NOT NULL UNIQUE,      -- of the PDF bytes: identifies exactly which file was read
    size_bytes        INTEGER NOT NULL,
    page_count        INTEGER NOT NULL,
    extractor         TEXT NOT NULL,             -- library + call used, so text order can be reproduced
    extractor_version TEXT NOT NULL,
    extracted_at      TEXT NOT NULL,             -- UTC ISO timestamp
    run_id            INTEGER REFERENCES build_run(run_id)
);

CREATE TABLE IF NOT EXISTS page (
    doc_id              TEXT    NOT NULL REFERENCES source_doc(doc_id) ON DELETE CASCADE,
    pdf_page            INTEGER NOT NULL,        -- 1-based position in the PDF file (what a PDF viewer shows)
    printed_page        TEXT,                    -- number printed on the page itself; NULL if none found
    printed_page_status TEXT    NOT NULL
        CHECK (printed_page_status IN ('detected', 'missing', 'out_of_sequence')),
    method              TEXT    NOT NULL
        CHECK (method IN ('text_layer', 'no_text_layer')),   -- 'ocr' will be added for scanned SROs
    raw_text            TEXT    NOT NULL,        -- exactly what the extractor returned, unmodified
    text_sha256         TEXT    NOT NULL,
    char_count          INTEGER NOT NULL,
    width               REAL    NOT NULL,
    height              REAL    NOT NULL,
    PRIMARY KEY (doc_id, pdf_page)
);

-- Every text span with its position and font. Stage 2 uses these to tell footnote markers
-- (superscript, small font) and page furniture (headers, footers) apart from the law text.
CREATE TABLE IF NOT EXISTS span (
    doc_id   TEXT    NOT NULL,
    pdf_page INTEGER NOT NULL,
    span_no  INTEGER NOT NULL,                   -- order within the page
    block_no INTEGER NOT NULL,
    line_no  INTEGER NOT NULL,                   -- line index within its block
    x0 REAL NOT NULL, y0 REAL NOT NULL, x1 REAL NOT NULL, y1 REAL NOT NULL,
    size     REAL    NOT NULL,
    flags    INTEGER NOT NULL,                   -- PyMuPDF span flags; bit 0 = superscript
    font     TEXT    NOT NULL,
    text     TEXT    NOT NULL,
    PRIMARY KEY (doc_id, pdf_page, span_no),
    FOREIGN KEY (doc_id, pdf_page) REFERENCES page(doc_id, pdf_page) ON DELETE CASCADE
);

-- ---------------------------------------------------------------- the law (stage 2 onward)

-- Every visual line of every page (stage 2), with the zone it was put in and the provision that owns it.
-- This is the audit trail: any line can be traced to its page, and every body line has exactly one owner.
CREATE TABLE IF NOT EXISTS line (
    doc_id   TEXT    NOT NULL,
    pdf_page INTEGER NOT NULL,
    idx      INTEGER NOT NULL,                   -- position on the page, top to bottom
    body_no  INTEGER,                            -- position among all body lines of the document; NULL if not body
    zone     TEXT    NOT NULL CHECK (zone IN ('body', 'header', 'page_number', 'footnote', 'front')),  -- front: cover/contents
    owner    TEXT,                               -- prov_id (body lines only)
    text     TEXT    NOT NULL,                   -- footnote markers kept as {{fn:N}}
    y0 REAL, x0 REAL, size REAL, bold INTEGER,
    PRIMARY KEY (doc_id, pdf_page, idx),
    FOREIGN KEY (doc_id, pdf_page) REFERENCES page(doc_id, pdf_page) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS provision (
    prov_id      TEXT PRIMARY KEY,               -- legal address, e.g. ITO/s149, ITO/s149/ss1, ITO/chX/pV, ITO/sch1/pI
    doc_id       TEXT NOT NULL REFERENCES source_doc(doc_id),
    parent_id    TEXT REFERENCES provision(prov_id),
    kind         TEXT NOT NULL,                  -- front_matter, chapter, part, section, subsection, schedule, schedule_part
    number       TEXT NOT NULL,                  -- as printed: 149, 4AB, (1A), III
    sort_key     TEXT NOT NULL,                  -- natural order key: 3 < 3A < 4 < 4A < 4AA < 4AB
    heading      TEXT,
    text         TEXT NOT NULL,                  -- display text: markers removed, square brackets kept as printed
    text_marked  TEXT NOT NULL,                  -- same text with {{fn:N}} markers, to link footnotes
    status       TEXT NOT NULL CHECK (status IN ('in_force', 'omitted')),
    start_page   INTEGER NOT NULL,
    end_page     INTEGER NOT NULL,
    start_line   INTEGER NOT NULL,               -- line.body_no of the first and last line
    end_line     INTEGER NOT NULL,
    parse_rule   TEXT NOT NULL,                  -- which rule produced the row
    text_sha256  TEXT NOT NULL,
    needs_verification INTEGER NOT NULL DEFAULT 0,   -- 1: may be incomplete; later stages must not present it as verified
    verification_note  TEXT
);

-- Footnotes record the amendment history printed in the PDF ("Clause (ba) inserted by the Finance Act, 2025").
-- Many also quote the OLD text of what was substituted or omitted: footnote text is history, never current law.
CREATE TABLE IF NOT EXISTS footnote (
    doc_id       TEXT    NOT NULL REFERENCES source_doc(doc_id),
    pdf_page     INTEGER NOT NULL,
    marker       TEXT    NOT NULL,               -- the number printed before the bracket, e.g. 3 in "3[Companies Act]"
    end_pdf_page INTEGER,                        -- set when the footnote continues onto later pages
    text         TEXT    NOT NULL,
    action       TEXT,                           -- inserted / substituted / omitted / added / renumbered
    by_instrument TEXT,                          -- e.g. Finance Act, 2025 or SRO 161(I)/2015
    prov_id      TEXT REFERENCES provision(prov_id),
    needs_verification INTEGER NOT NULL DEFAULT 0,
    verification_note  TEXT,
    PRIMARY KEY (doc_id, pdf_page, marker)
);

CREATE TABLE IF NOT EXISTS amendment (
    amend_id          TEXT PRIMARY KEY,          -- enacting address, e.g. FA2026/s5/44/a/i
    doc_id            TEXT NOT NULL REFERENCES source_doc(doc_id),
    pdf_page          INTEGER NOT NULL,
    printed_page      TEXT,
    target_act        TEXT NOT NULL,             -- ITO2001, RULES2002, ... (FA 2026 also amends Customs, Sales Tax, FED)
    target_raw        TEXT NOT NULL,             -- the words used: "in the First Schedule, in Part I, in Division I, in clause (2)"
    target_prov_id    TEXT REFERENCES provision(prov_id),  -- NULL until resolved; unresolved = build_issue
    action            TEXT NOT NULL CHECK (action IN ('substituted', 'inserted', 'omitted', 'added', 'renumbered')),
    old_words         TEXT,                      -- for "for the word X": X, checked to occur in the target text
    new_text          TEXT,
    effective_from    TEXT,                      -- ISO date
    effective_tax_year INTEGER,                  -- FA 2026 -> 2027 unless the Act says otherwise
    resolution        TEXT NOT NULL CHECK (resolution IN ('resolved', 'unresolved', 'waived')),
    resolution_note   TEXT,
    needs_verification INTEGER NOT NULL DEFAULT 0,   -- 1: read with a doubt (unclosed quote, old words not found ...)
    verification_note  TEXT
);

-- Slab tables are entered by hand, then checked by script against the PDF and a reference book.
CREATE TABLE IF NOT EXISTS slab (
    tax_year      INTEGER NOT NULL,
    schedule_path TEXT    NOT NULL,              -- e.g. ITO/sch1/p1/divI/cl2
    row_no        INTEGER NOT NULL,
    lower_excl    INTEGER NOT NULL,              -- tax applies to income that EXCEEDS this
    upper_incl    INTEGER,                       -- NULL = no upper limit
    fixed_amount  INTEGER NOT NULL,
    rate_percent  REAL    NOT NULL,
    amend_id      TEXT REFERENCES amendment(amend_id),
    doc_id        TEXT    NOT NULL REFERENCES source_doc(doc_id),
    pdf_page      INTEGER NOT NULL,
    entered_by    TEXT    NOT NULL,
    verified_by   TEXT,                          -- NULL until a second person checks it against the PDF
    verified_against_book TEXT,                  -- book title, edition and page
    PRIMARY KEY (tax_year, schedule_path, row_no)
);

-- Hand-curated meaning layer: user words (English or Roman Urdu) -> provisions.
CREATE TABLE IF NOT EXISTS concept (
    term     TEXT NOT NULL,                      -- normalised lower case, e.g. "medical allowance", "tankhwah"
    prov_id  TEXT NOT NULL REFERENCES provision(prov_id),
    scope    TEXT NOT NULL,                      -- salaried / business / freelancer / general
    added_by TEXT NOT NULL,
    PRIMARY KEY (term, prov_id)
);

-- External-content full-text index over provisions; the text lives once, in provision.
CREATE VIRTUAL TABLE IF NOT EXISTS provision_fts USING fts5(
    heading, text,
    content = 'provision', content_rowid = 'rowid',
    tokenize = 'porter unicode61'
);

-- Per-page footnote counts of every stage-2 run, kept for the regression guard: a page may not lose footnotes
-- against the previous run unless the lost footnotes' text is still inside another footnote (merged, not lost).
CREATE TABLE IF NOT EXISTS page_stats (
    run_id         INTEGER NOT NULL,
    doc_id         TEXT    NOT NULL,
    pdf_page       INTEGER NOT NULL,
    footnotes      INTEGER NOT NULL,
    footnote_lines INTEGER NOT NULL,
    footnote_heads TEXT    NOT NULL,             -- JSON list: first 60 characters of each footnote on the page
    zone_verdict   TEXT,                         -- agree / extended / only_B / disagree / none
    PRIMARY KEY (run_id, doc_id, pdf_page)
);

-- ---------------------------------------------------------------- build records (every stage)

CREATE TABLE IF NOT EXISTS build_run (
    run_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    stage          TEXT NOT NULL,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    git_sha        TEXT,
    python_version TEXT NOT NULL,
    args_json      TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('running', 'passed', 'failed')),
    summary_json   TEXT
);

CREATE TABLE IF NOT EXISTS build_issue (
    issue_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    INTEGER NOT NULL REFERENCES build_run(run_id),
    stage     TEXT NOT NULL,
    severity  TEXT NOT NULL CHECK (severity IN ('ERROR', 'WARN', 'INFO')),
    code      TEXT NOT NULL,                     -- e.g. no_text_layer, printed_page_missing
    doc_id    TEXT,
    pdf_page  INTEGER,
    object_id TEXT,
    message   TEXT NOT NULL
);

-- Hand-approved exceptions, kept in git as waivers.csv and loaded by each stage.
CREATE TABLE IF NOT EXISTS waiver (
    code        TEXT NOT NULL,
    doc_id      TEXT NOT NULL,
    object_id   TEXT NOT NULL,                   -- e.g. a pdf_page number or a prov_id
    reason      TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    PRIMARY KEY (code, doc_id, object_id)
);

-- ---------------------------------------------------------------- stage 4: WHT rate card and SROs

-- FBR's Withholding Income Tax Rate Card, one row per table row. The card is NOT law (its own disclaimer): every
-- row points at the provision it cites, and where card and law disagree the law wins (build_issue, never a fix).
CREATE TABLE IF NOT EXISTS wht_rate (
    doc_id        TEXT    NOT NULL REFERENCES source_doc(doc_id),
    row_no        INTEGER NOT NULL,
    pdf_page      INTEGER NOT NULL,              -- page where the row starts
    section       TEXT    NOT NULL,              -- as printed in the Section column: 149, 149(IA), 231B
    section_title TEXT,                          -- e.g. "Salary", "Motor Vehicles"
    prov_id       TEXT REFERENCES provision(prov_id),     -- ITO/s<section>, NULL if not in the parsed Ordinance
    info_a        TEXT,
    info_b        TEXT,
    atl_text      TEXT,                          -- the cell exactly as printed (lines joined)
    non_atl_text  TEXT,
    reference     TEXT,                          -- "Division-I, Part-I of First Schedule read with R.10(a) of Tenth Schedule"
    ref_prov_id   TEXT REFERENCES provision(prov_id),     -- the First Schedule division or section the reference names
    amend_id      TEXT REFERENCES amendment(amend_id),    -- the Finance Act item that inserted a section/division the
                                                          -- parsed Ordinance (amended to 31 July 2025) does not have yet
    atl_rate_percent  REAL,                      -- parsed only when the cell is a plain rate; NULL otherwise
    atl_fixed_amount  INTEGER,                   -- "Rs. 116,000 + 20% of the amount exceeding Rs. 2,200,000"
    atl_over_amount   INTEGER,
    lower_excl    INTEGER,                       -- income bracket read from info_a ("exceeds Rs. X but does not exceed Rs. Y")
    upper_incl    INTEGER,
    needs_verification INTEGER NOT NULL DEFAULT 1,  -- 0 only for rows confirmed against the law (the s.149 slabs)
    verification_note  TEXT,
    PRIMARY KEY (doc_id, row_no)
);

CREATE TABLE IF NOT EXISTS wht_endnote (
    doc_id   TEXT    NOT NULL REFERENCES source_doc(doc_id),
    note_no  INTEGER NOT NULL,
    pdf_page INTEGER NOT NULL,
    text     TEXT    NOT NULL,
    PRIMARY KEY (doc_id, note_no)
);

-- One row per S.R.O. (FBR / Federal Government notification), from the hand-checked register checks/sro_register.csv.
-- Only final, not-superseded SROs are in force; drafts ("proposes to make") are never applied.
CREATE TABLE IF NOT EXISTS sro (
    doc_id          TEXT PRIMARY KEY REFERENCES source_doc(doc_id),
    sro_no          TEXT NOT NULL UNIQUE,        -- 17(I)/2026
    date            TEXT,                        -- ISO date of the notification
    issued_by       TEXT NOT NULL,               -- FBR / Federal Government
    under           TEXT,                        -- the power used: s.237(1), s.68(4) ...
    kind            TEXT NOT NULL CHECK (kind IN ('final', 'draft')),
    instrument      TEXT,                        -- what it changes: Income Tax Rules 2002, SRO 1712(I)/2024, standalone
    changes         TEXT,
    finalises_draft TEXT,
    supersedes      TEXT,
    superseded_by   TEXT,
    in_force        INTEGER NOT NULL,            -- 1 = final and not superseded
    salaried_scope  INTEGER NOT NULL,
    text_quality    REAL NOT NULL,               -- share of readable words in the OCR text (0-1)
    note            TEXT,
    checked_by      TEXT NOT NULL,
    checked_on      TEXT NOT NULL
);
