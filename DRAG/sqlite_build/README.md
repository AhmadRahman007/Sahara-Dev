# SAHARA knowledge base: deterministic SQLite build

Python only, no LLM. One file, `sahara.db`. Every row traces back to a source PDF (by sha256) and a page.
Replaces the old LLM-parsed Chroma library in `DRAG/library/` (left untouched).

## Stages

| Stage | Script | Fills | Status |
|---|---|---|---|
| 1 | `01_extract_pages.py` | `source_doc`, `page`, `span` | done (Ordinance first) |
| 2 | section parser | `provision`, `footnote` | next |
| 3 | Finance Act / SRO amendments | `amendment` | later |
| 4 | slab tables (hand-entered, script-checked) | `slab` | later |
| 5 | concept table + FTS5 index | `concept`, `provision_fts` | later |

`schema.sql` defines every table now, so the whole design is visible. Each stage records a `build_run`,
writes anything odd to `build_issue`, and exits with code 1 if an ERROR is left without a waiver.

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

## Waivers

A known, accepted ERROR (e.g. a blank page) is waived in `waivers.csv`, committed to git:

```
code,doc_id,object_id,reason,approved_by
no_text_layer,ITO2001,804,blank back cover,Laiba
```
