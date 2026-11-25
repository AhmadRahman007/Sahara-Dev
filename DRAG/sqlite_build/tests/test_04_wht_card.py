"""Stage 4e on the real TY2027 WHT card spans (tests/fixtures/spans_WHT2027.csv, from dump_spans.py)."""

import csv
import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402
import wht_card as W  # noqa: E402

FIXTURE = BUILD / "tests" / "fixtures" / "spans_WHT2027.csv"
SLABS = BUILD / "checks" / "slab_salaried_ITO2001.csv"


def spans():
    return [dict(pdf_page=int(r["pdf_page"]), span_no=int(r["span_no"]), x0=float(r["x0"]), y0=float(r["y0"]),
                 x1=float(r["x1"]), y1=float(r["y1"]), size=float(r["size"]), flags=int(r["flags"]), font=r["font"],
                 text=r["text"]) for r in csv.DictReader(open(FIXTURE, encoding="utf-8"))]


def parsed():
    return W.parse(spans())


def test_table_rows_sections_and_endnotes():
    rows, notes, problems = parsed()
    assert problems == [] and len(rows) == 154 and [n for n, *_ in notes] == [1, 2, 3]
    assert len({r.section for r in rows}) == 30
    first = rows[0]
    assert (first.section, first.section_title, first.text("info_a"), first.text("atl"), first.text("non_atl")) == \
        ("148", "Imports", "Goods falling in Part-I, Twelfth Schedule", "1.00%", "2.00%")
    assert first.text("reference") == "Part-II of First Schedule read with R.1 of Tenth Schedule"
    last = rows[-1]
    assert (last.section, last.section_title, last.text("atl"), last.text("non_atl")) == \
        ("236Z", "Bonus Shares Issued by Companies", "10.00%", "20.00%")


def test_salary_rows_are_the_ty2027_slabs():
    rows, _, _ = parsed()
    salary = [r for r in rows if r.section == "149"]
    got = [(*W.bracket(r.text("info_a")), *W.rate(r.text("atl"))[:2]) for r in salary]
    want = [(int(s["lower_excl"]), int(s["upper_incl"]) if s["upper_incl"] else None, float(s["rate_percent"]),
             int(s["fixed_amount"])) for s in csv.DictReader(open(SLABS, encoding="utf-8-sig")) if s["tax_year"] == "2027"]
    assert got == want


def test_cells_crossing_pages_sub_rows_and_marks():
    rows, _, _ = parsed()
    by = {(r.section, r.text("non_atl")): r for r in rows}
    sub = by[("151B", "15.00% (for Non- Resident Person)")]
    assert sub.inherited and sub.text("info_b") == ""                 # its stray line went back to the row above
    main = by[("151B", "30.00% (for Resident Person)")]
    assert main.text("info_b").endswith("family takaful certificate or plan")
    dda = next(r for r in rows if r.text("info_a") == "Sub-section (1DA)")
    assert dda.text("info_b").endswith("invested through FCVA, FCBVA, NRVA or NRBVA")   # continues on the next page
    vehicle = next(r for r in rows if r.section == "231B")
    assert vehicle.endnotes == [1] and vehicle.text("info_a") == "Sub-section 231B(1) & 231B(3) (see endnote)"


def test_reference_and_rate_readers():
    assert W.reference_prov_id("Division-IA, Part-III of First Schedule read with R.1 of Tenth Schedule") == "ITO/sch1/pIII/divIA"
    assert W.reference_prov_id("Division-Xl of Part-IV of First Schedule") == "ITO/sch1/pIV/divXI"     # card's typo
    assert W.reference_prov_id("Section 231AB") == "ITO/s231AB"
    assert W.rate("Rs 6000 + 11.00% of the amount exceeding Rs. 1,200,000") == (11.0, 6000, 1200000)
    assert W.rate("25% and 15%") == (None, None, None)
    assert W.section_prov_id("149(IA)") == "ITO/s149"


def make_db(tmp_path, slab_change=None):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("WHT2027", "ITO2001", "FA2026"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    sp = spans()
    for p in sorted({s["pdf_page"] for s in sp}):
        conn.execute("INSERT INTO page VALUES ('WHT2027', ?, ?, 'detected', 'text_layer', '', 'h', 0, 842, 595)", (p, str(p)))
    conn.executemany("INSERT INTO span VALUES ('WHT2027', ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?)",
                     [(s["pdf_page"], s["span_no"], s["x0"], s["y0"], s["x1"], s["y1"], s["size"], s["flags"], s["font"], s["text"])
                      for s in sp])
    for pid in ("ITO/s148", "ITO/s149", "ITO/s4AB", "ITO/sch1/pI/divI", "ITO/sch1/pI/divI/cl2"):
        conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                     "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, 'ITO2001', 'section', '0', ?, '', 't', 't', 'in_force', 1, 1, 0, 0, 't', 'x')", (pid, pid))
    conn.execute("INSERT INTO amendment (amend_id, doc_id, pdf_page, target_act, target_raw, target_prov_id, action, resolution) "
                 "VALUES ('FA2026/s5/2/b', 'FA2026', 30, 'ITO2001', 'in section 4AB', 'ITO/s4AB', 'substituted', 'resolved')")
    for s in csv.DictReader(open(SLABS, encoding="utf-8-sig")):
        if s["tax_year"] != "2027":
            continue
        fixed = int(s["fixed_amount"]) + (1000 if slab_change == int(s["row_no"]) else 0)
        conn.execute("INSERT INTO slab VALUES (2027, 'ITO/sch1/pI/divI/cl2', ?, ?, ?, ?, ?, NULL, 'FA2026', 54, 'hand', 'Laiba', '')",
                     (int(s["row_no"]), int(s["lower_excl"]), int(s["upper_incl"]) if s["upper_incl"] else None, fixed,
                      float(s["rate_percent"])))
    conn.commit()
    return path


def run(path):
    proc = subprocess.run([sys.executable, str(BUILD / "04_wht_card.py"), "--db", str(path)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def test_load_confirms_the_salary_rows(tmp_path):
    path = make_db(tmp_path)
    rc, s = run(path)
    assert rc == 0 and s["loaded"] == 154 and s["salary_rows_confirmed"] == 8, s
    assert s["issue_counts"]["WARN wht_card_mentions_surcharge"] == 1                  # 149(IA) pension above Rs 10 million
    conn = db.connect(path)
    assert conn.execute("SELECT count(*) FROM wht_rate WHERE needs_verification = 0").fetchone() == (8,)
    assert conn.execute("SELECT count(*) FROM wht_endnote").fetchone() == (3,)
    assert conn.execute("SELECT prov_id, ref_prov_id FROM wht_rate WHERE row_no = 11").fetchone() == ("ITO/s149", "ITO/sch1/pI/divI")


def test_salary_row_differing_from_the_signed_slabs_blocks(tmp_path):
    rc, s = run(make_db(tmp_path, slab_change=5))
    assert rc == 1 and s["loaded"] == 0 and any("wht_salary_slab_mismatch" in i for i in s["issues"])
