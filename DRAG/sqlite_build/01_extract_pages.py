"""Stage 1: read one PDF into the database, page by page. No parsing, no cleaning, no LLM.

For every page it stores:
  pdf_page       1-based position in the PDF file
  printed_page   the page number printed on the page (bottom-most or top-most number on the page),
                 with a status: detected / missing / out_of_sequence
  raw_text       exactly what PyMuPDF returns (get_text("text", sort=True)), unmodified
  method         text_layer, or no_text_layer for a page with no extractable text (needs OCR)
and every text span with its position, font, size and flags, which stage 2 needs to separate
footnote markers and page headers/footers from the law text.

The PDF's sha256 is stored, so the database always says exactly which file it was built from.
Anything odd is written to build_issue. The run fails (exit code 1) if it leaves an ERROR without a waiver.

Usage (from DRAG/sqlite_build/):
  python 01_extract_pages.py --pdf ../source_docs2026-08/ordinance_2001_upto_2025-07-31.pdf \
      --doc-id ITO2001 --title "Income Tax Ordinance, 2001" --version-date 2025-07-31 \
      --sample-pages 1,116,804
Add --replace to extract the same doc_id again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # older PyMuPDF releases only provide the "fitz" name
    import fitz

import db

STAGE = "01_extract_pages"
EXTRACTOR = 'pymupdf get_text("text", sort=True) + get_text("dict", sort=True)'

SUPERSCRIPT = 1          # PyMuPDF span flag bit 0
BAND = 0.10              # top and bottom 10% of the page are searched for the printed page number
NEAR_EMPTY_CHARS = 40    # fewer non-space characters than this on a page is reported

ARABIC = re.compile(r"^\d{1,4}$")
ROMAN = re.compile(r"^[ivxlc]{1,7}$")
NUMBER_AFTER_GAP = re.compile(r"\S\s{2,}(\d{1,4})$")    # "THE GAZETTE OF PAKISTAN ...      581"
NUMBER_BEFORE_GAP = re.compile(r"^(\d{1,4})\s{2,}\S")   # "582   THE GAZETTE OF PAKISTAN ..."
TITLE_THEN_NUMBER = re.compile(r"\b(?:Rules|Ordinance|Act),?\s+\d{4}\s+(\d{1,4}|[ivxlc]{1,7})$")  # "Income Tax Rules, 2002 38"
WIDE_BAND = 0.15         # tried only when nothing is found in BAND (the Rules print their footer at 86% of the page)


def extractor_version() -> str:
    return f"{fitz.version[0]} (MuPDF {fitz.version[1]})"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_spans(page) -> list[dict]:
    spans = []
    for b_no, block in enumerate(page.get_text("dict", sort=True)["blocks"]):
        if block.get("type") != 0:          # 1 = image block
            continue
        for l_no, line in enumerate(block["lines"]):
            for s in line["spans"]:
                if not s["text"]:
                    continue
                x0, y0, x1, y1 = s["bbox"]
                spans.append(dict(block_no=b_no, line_no=l_no, x0=x0, y0=y0, x1=x1, y1=y1,
                                  size=s["size"], flags=s["flags"], font=s["font"], text=s["text"]))
    return spans


def find_printed_page(spans: list[dict], height: float, band: float = BAND) -> str | None:
    """The printed number is the bottom-most bare number in the bottom band, else the top-most in the top band.

    Footnote markers also appear near the bottom as bare numbers, but always above the page number,
    and are usually superscript; the sequence check in main() catches any wrong pick.
    """
    bottom, top = [], []
    for s in spans:
        if s["flags"] & SUPERSCRIPT:
            continue
        t = s["text"].strip()
        value = t if (ARABIC.match(t) or ROMAN.match(t)) else None
        if value is None:
            m = NUMBER_AFTER_GAP.search(t) or NUMBER_BEFORE_GAP.match(t) or TITLE_THEN_NUMBER.search(t)
            value = m.group(1) if m else None
        if value is None:
            continue
        if s["y0"] >= height * (1 - band):
            bottom.append((s["y0"], value))
        elif s["y1"] <= height * band:
            top.append((s["y0"], value))
    if bottom:
        return max(bottom)[1]
    if top:
        return min(top)[1]
    if band < WIDE_BAND:
        return find_printed_page(spans, height, WIDE_BAND)
    return None


def odd_chars(text: str) -> dict:
    counts = {
        "replacement_char": text.count("�"),
        "private_use": sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF),
        "control": sum(1 for c in text if ord(c) < 32 and c not in "\n\r\t\f"),
    }
    return {k: v for k, v in counts.items() if v}


def sequence_statuses(printed: dict[int, str | None]) -> dict[int, str]:
    """A detected arabic number is accepted if pdf_page - number matches at least one of the (up to) two
    detected neighbours on each side. Looking two deep stops one wrong page from also condemning the
    correct page next to it."""
    status = {}
    arabic = [(p, int(v)) for p, v in sorted(printed.items()) if v is not None and v.isdigit()]
    offsets = {p: p - n for p, n in arabic}
    pages = [p for p, _ in arabic]
    for i, p in enumerate(pages):
        neighbours = [offsets[q] for q in pages[max(0, i - 2):i] + pages[i + 1:i + 3]]
        status[p] = "detected" if not neighbours or offsets[p] in neighbours else "out_of_sequence"
    for p, v in printed.items():
        if v is None:
            status[p] = "missing"
        elif p not in status:          # roman numerals (preliminary pages): kept as found
            status[p] = "detected"
    return status


def page_runs(rows: list[dict]) -> list[dict]:
    """Compress the page list into runs that share the same rule, for a short summary."""
    def rule(r):
        if r["printed_page_status"] == "missing":
            return "no printed number"
        if r["printed_page_status"] == "out_of_sequence":
            return f"OUT OF SEQUENCE (printed {r['printed_page']})"
        v = r["printed_page"]
        if not v.isdigit():
            return "roman numeral"
        off = r["pdf_page"] - int(v)
        return "printed = pdf_page" if off == 0 else f"printed = pdf_page {'-' if off > 0 else '+'} {abs(off)}"

    runs = []
    for r in rows:
        k = rule(r)
        if runs and runs[-1]["rule"] == k and runs[-1]["last"] == r["pdf_page"] - 1:
            runs[-1]["last"] = r["pdf_page"]
        else:
            runs.append({"first": r["pdf_page"], "last": r["pdf_page"], "rule": k})
    return [{"pdf_pages": f"{x['first']}" if x["first"] == x["last"] else f"{x['first']}-{x['last']}", "rule": x["rule"]} for x in runs]


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", required=True, type=Path)
    ap.add_argument("--doc-id", required=True, help="short stable name, e.g. ITO2001")
    ap.add_argument("--title", required=True)
    ap.add_argument("--version-date", help="the 'amended up to' date printed on the PDF, yyyy-mm-dd")
    ap.add_argument("--db", type=Path, default=db.DEFAULT_DB)
    ap.add_argument("--replace", action="store_true", help="delete and re-extract an existing doc_id")
    ap.add_argument("--sample-pages", default="", help="comma-separated pdf pages to print (first 600 characters)")
    args = ap.parse_args()

    pdf = args.pdf.resolve()
    if not pdf.is_file():
        sys.exit(f"PDF not found: {pdf}")
    if not re.fullmatch(r"[A-Z0-9_]+", args.doc_id):
        sys.exit("--doc-id must be upper-case letters, digits or _ (e.g. ITO2001)")
    if args.version_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.version_date):
        sys.exit("--version-date must be yyyy-mm-dd")

    sha = sha256_of(pdf)
    conn = db.connect(args.db)

    existing = conn.execute("SELECT doc_id, sha256 FROM source_doc WHERE doc_id = ? OR sha256 = ?", (args.doc_id, sha)).fetchall()
    for doc_id, old_sha in existing:
        if doc_id != args.doc_id:
            sys.exit(f"This PDF (sha256 {sha[:12]}…) is already stored as {doc_id}. Use that doc_id.")
        if not args.replace:
            same = "the same file" if old_sha == sha else f"a DIFFERENT file (stored sha256 {old_sha[:12]}…, this one {sha[:12]}…)"
            sys.exit(f"{args.doc_id} is already extracted from {same}. Add --replace to extract it again.")

    run_id = db.start_run(conn, STAGE, {**vars(args), "pdf": str(pdf), "sha256": sha})
    try:
        doc = fitz.open(pdf)
    except Exception as exc:  # corrupt or unreadable PDF
        db.add_issue(conn, run_id, STAGE, "ERROR", "pdf_unreadable", str(exc), doc_id=args.doc_id)
        db.finish_run(conn, run_id, "failed", {"error": str(exc)})
        print(f"FAILED: cannot open {pdf}: {exc}")
        return 1
    if doc.needs_pass:
        db.add_issue(conn, run_id, STAGE, "ERROR", "pdf_encrypted", "PDF needs a password", doc_id=args.doc_id)
        db.finish_run(conn, run_id, "failed", {"error": "encrypted"})
        print("FAILED: the PDF is password-protected")
        return 1

    with conn:  # one transaction: either the whole document is stored, or nothing is
        if existing:
            # stage 2 rows refer to this document: remove them first (stage 2 is re-run after a re-extract)
            for table in ("footnote", "line"):
                conn.execute(f"DELETE FROM {table} WHERE doc_id = ?", (args.doc_id,))
            conn.execute("UPDATE provision SET parent_id = NULL WHERE doc_id = ?", (args.doc_id,))
            conn.execute("DELETE FROM provision WHERE doc_id = ?", (args.doc_id,))
            conn.execute("DELETE FROM source_doc WHERE doc_id = ?", (args.doc_id,))  # pages and spans cascade
        conn.execute(
            "INSERT INTO source_doc VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (args.doc_id, args.title, args.version_date, pdf.name, sha, pdf.stat().st_size, doc.page_count,
             EXTRACTOR, extractor_version(), db.utc_now(), run_id),
        )

        rows, all_spans = [], {}
        font_use, superscript_spans, superscript_pages = Counter(), 0, 0
        for i, page in enumerate(doc):
            p = i + 1
            text = page.get_text("text", sort=True)
            spans = page_spans(page)
            all_spans[p] = spans
            h = page.rect.height
            non_space = len(re.sub(r"\s", "", text))
            method = "text_layer" if non_space else "no_text_layer"

            sup = sum(1 for s in spans if s["flags"] & SUPERSCRIPT)
            superscript_spans += sup
            superscript_pages += bool(sup)
            for s in spans:
                font_use[(s["font"], round(s["size"], 1))] += len(s["text"])

            if method == "no_text_layer":
                imgs = len(page.get_images())
                db.add_issue(conn, run_id, STAGE, "ERROR", "no_text_layer",
                             f"no extractable text ({imgs} image(s) on the page): scanned page, needs OCR",
                             doc_id=args.doc_id, pdf_page=p)
            elif non_space < NEAR_EMPTY_CHARS:
                db.add_issue(conn, run_id, STAGE, "WARN", "near_empty_page", f"only {non_space} non-space characters",
                             doc_id=args.doc_id, pdf_page=p)
            odd = odd_chars(text)
            if odd:
                db.add_issue(conn, run_id, STAGE, "WARN", "odd_characters", json.dumps(odd), doc_id=args.doc_id, pdf_page=p)

            rows.append(dict(pdf_page=p, printed_page=find_printed_page(spans, h), raw_text=text,
                             text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                             char_count=len(text), width=page.rect.width, height=h, method=method))

        statuses = sequence_statuses({r["pdf_page"]: r["printed_page"] for r in rows})
        for r in rows:
            r["printed_page_status"] = statuses[r["pdf_page"]]
            if r["printed_page_status"] == "missing":
                db.add_issue(conn, run_id, STAGE, "WARN", "printed_page_missing", "no printed page number found",
                             doc_id=args.doc_id, pdf_page=r["pdf_page"])
            elif r["printed_page_status"] == "out_of_sequence":
                db.add_issue(conn, run_id, STAGE, "WARN", "printed_page_out_of_sequence",
                             f"found {r['printed_page']}, which does not follow its neighbours",
                             doc_id=args.doc_id, pdf_page=r["pdf_page"])

        conn.executemany(
            """INSERT INTO page (doc_id, pdf_page, printed_page, printed_page_status, method, raw_text, text_sha256,
                                 char_count, width, height)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(args.doc_id, r["pdf_page"], r["printed_page"], r["printed_page_status"], r["method"], r["raw_text"],
              r["text_sha256"], r["char_count"], r["width"], r["height"]) for r in rows],
        )
        conn.executemany(
            "INSERT INTO span VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(args.doc_id, p, n, s["block_no"], s["line_no"], s["x0"], s["y0"], s["x1"], s["y1"],
              s["size"], s["flags"], s["font"], s["text"])
             for p, spans in all_spans.items() for n, s in enumerate(spans)],
        )

    stored = conn.execute("SELECT COUNT(*) FROM page WHERE doc_id = ?", (args.doc_id,)).fetchone()[0]
    if stored != doc.page_count:
        db.add_issue(conn, run_id, STAGE, "ERROR", "page_count_mismatch",
                     f"PDF has {doc.page_count} pages, {stored} stored", doc_id=args.doc_id)
    conn.commit()

    issues = conn.execute(
        "SELECT severity, code, COUNT(*), GROUP_CONCAT(pdf_page) FROM build_issue WHERE run_id = ? GROUP BY severity, code ORDER BY severity, code",
        (run_id,),
    ).fetchall()
    blocking = db.unwaived_errors(conn, run_id)
    status = "failed" if blocking else "passed"

    def first_pages(csv_pages):
        ps = [int(x) for x in (csv_pages or "").split(",") if x]
        return ps[:15] + (["…"] if len(ps) > 15 else [])

    summary = {
        "status": status,
        "run_id": run_id,
        "doc_id": args.doc_id,
        "file": pdf.name,
        "sha256": sha,
        "extractor": f"PyMuPDF {extractor_version()}",
        "pdf_pages": doc.page_count,
        "pages_stored": stored,
        "text_layer_pages": sum(r["method"] == "text_layer" for r in rows),
        "no_text_layer_pages": sum(r["method"] == "no_text_layer" for r in rows),
        "total_chars": sum(r["char_count"] for r in rows),
        "spans": sum(len(s) for s in all_spans.values()),
        "superscript_spans": superscript_spans,
        "pages_with_superscript": superscript_pages,
        "top_fonts": [f"{f} {sz}pt: {n} chars" for (f, sz), n in font_use.most_common(6)],
        "printed_page_runs": page_runs(rows),
        "issues": [{"severity": s, "code": c, "count": n, "pdf_pages": first_pages(pp)} for s, c, n, pp in issues],
        "blocking_errors": len(blocking),
    }
    db.finish_run(conn, run_id, status, summary)

    reports = args.db.resolve().parent / "reports"
    reports.mkdir(exist_ok=True)
    detail = conn.execute(
        "SELECT severity, code, pdf_page, message FROM build_issue WHERE run_id = ? ORDER BY issue_id", (run_id,)
    ).fetchall()
    report_path = reports / f"01_extract_{args.doc_id}.json"
    report_path.write_text(json.dumps({**summary, "issue_detail": [dict(zip(("severity", "code", "pdf_page", "message"), d)) for d in detail]},
                                      indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    for p in [int(x) for x in args.sample_pages.split(",") if x.strip()]:
        row = conn.execute("SELECT printed_page, printed_page_status, method, raw_text FROM page WHERE doc_id = ? AND pdf_page = ?",
                           (args.doc_id, p)).fetchone()
        print(f"\n--- sample pdf_page {p} ---")
        if row is None:
            print("(no such page)")
            continue
        print(f"printed_page={row[0]} ({row[1]}), method={row[2]}")
        print(row[3][:600])
        if p in all_spans:
            sup = [s["text"] for s in all_spans[p] if s["flags"] & SUPERSCRIPT]
            print(f"[superscript spans on this page: {sup[:20]}]")
    print("=== TO HERE ===")
    print(f"Full issue list: {report_path}")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
