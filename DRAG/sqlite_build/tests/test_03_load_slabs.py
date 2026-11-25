"""Stage 3c: the signed slab CSV is loaded only when every number is confirmed by the law's own text."""

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402

spec = importlib.util.spec_from_file_location("load_slabs", BUILD / "03_load_slabs.py")
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)

REAL_CSV = BUILD / "checks" / "slab_salaried_ITO2001.csv"


def rows_of(ty):
    out = []
    for r in csv.DictReader(open(REAL_CSV, encoding="utf-8-sig")):
        if int(r["tax_year"]) == ty:
            out.append(dict(row_no=int(r["row_no"]), lower_excl=int(r["lower_excl"]),
                            upper_incl=int(r["upper_incl"]) if r["upper_incl"] else None,
                            fixed_amount=int(r["fixed_amount"]), rate_percent=float(r["rate_percent"])))
    return out


def table_text(ty):
    """A Table in the Gazette's style, written from the signed rows (what the real source must contain)."""
    parts = []
    for r in rows_of(ty):
        up = f"{r['upper_incl']:,}" if r["upper_incl"] else "and above"
        parts.append(f"Where taxable income exceeds Rs. {r['lower_excl']:,} but does not exceed Rs. {up}: "
                     f"Rs. {r['fixed_amount']:,} + {r['rate_percent']:g}% of the amount exceeding Rs. {r['lower_excl']:,}")
    return "; ".join(parts)


def make_db(tmp_path, ty2026_text=None, ty2027_text=None, csv_text=None):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    for d in ("FA2026", "ITO2001"):
        conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                     "extractor_version, extracted_at) VALUES (?, 't', 'f.pdf', ?, 1, 1, 'e', 'v', 'now')", (d, d))
    conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                 "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                 "VALUES ('ITO/sch1/pI/divI/cl2', 'ITO2001', 'clause', '2', 'x', '', ?, ?, 'in_force', 493, 493, 0, 0, 't', 'x')",
                 (ty2026_text if ty2026_text is not None else table_text(2026),) * 2)
    if ty2027_text is not False:
        conn.execute("INSERT INTO amendment (amend_id, doc_id, pdf_page, target_act, target_raw, target_prov_id, action, "
                     "new_text, effective_from, effective_tax_year, resolution) VALUES ('FA2026/s5/44/a/i', 'FA2026', 60, "
                     "'ITO2001', 'in clause (2), for the Table', 'ITO/sch1/pI/divI/cl2', 'substituted', ?, '2026-07-01', 2027, "
                     "'resolved')", (ty2027_text if ty2027_text is not None else table_text(2027),))
    conn.commit()
    checks = tmp_path / "checks"
    checks.mkdir()
    (checks / "slab_salaried_ITO2001.csv").write_text(csv_text or REAL_CSV.read_text(encoding="utf-8-sig"), encoding="utf-8")
    return path, checks


def run(path, checks):
    proc = subprocess.run([sys.executable, str(BUILD / "03_load_slabs.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def codes(summary):
    return {i.split("[")[1].split("]")[0] for i in summary["issues"]}


def test_signed_tables_chain_correctly():
    assert L.chain_problems(rows_of(2026)) == []
    assert L.chain_problems(rows_of(2027)) == []


def test_chain_check_catches_a_wrong_fixed_amount_and_a_gap():
    rows = rows_of(2027)
    rows[4]["fixed_amount"] += 1000
    rows[6]["lower_excl"] = 5700000
    probs = L.chain_problems(rows)
    assert any("row 5 fixed amount" in p for p in probs)
    assert any("row 7 starts at 5700000" in p for p in probs)


def test_loads_14_rows_with_sources(tmp_path):
    path, checks = make_db(tmp_path)
    rc, s = run(path, checks)
    assert rc == 0 and s["status"] == "passed" and s["loaded"] == 14, s
    conn = db.connect(path)
    got = conn.execute("SELECT tax_year, count(*), min(doc_id), min(amend_id), min(pdf_page), min(verified_by) FROM slab "
                       "GROUP BY tax_year ORDER BY tax_year").fetchall()
    assert got == [(2026, 6, "ITO2001", None, 493, "Laiba"), (2027, 8, "FA2026", "FA2026/s5/44/a/i", 60, "Laiba")]
    assert conn.execute("SELECT upper_incl FROM slab WHERE tax_year = 2027 AND row_no = 8").fetchone() == (None,)


def test_amount_missing_from_the_act_blocks_the_load(tmp_path):
    path, checks = make_db(tmp_path, ty2027_text=table_text(2027).replace("1,424,000", "1,425,000"))
    rc, s = run(path, checks)
    assert rc == 1 and s["loaded"] == 0
    assert "slab_not_in_source" in codes(s) and any("1424000" in i for i in s["issues"])
    assert db.connect(path).execute("SELECT count(*) FROM slab").fetchone() == (0,)


def test_missing_amendment_blocks_the_load(tmp_path):
    path, checks = make_db(tmp_path, ty2027_text=False)
    rc, s = run(path, checks)
    assert rc == 1 and "slab_source_missing" in codes(s)


def test_unverified_row_blocks_the_load(tmp_path):
    lines = REAL_CSV.read_text(encoding="utf-8-sig").splitlines()
    lines[3] = lines[3].replace(",Laiba,", ",,")
    path, checks = make_db(tmp_path, csv_text="\n".join(lines) + "\n")
    rc, s = run(path, checks)
    assert rc == 1 and "slab_not_verified" in codes(s)


BUS_CSV = BUILD / "checks" / "slab_business_ITO2001.csv"


def bus_text():
    rows = [r for r in csv.DictReader(open(BUS_CSV, encoding="utf-8-sig")) if r["tax_year"] == "2026"]
    return "; ".join(f"exceeds Rs. {int(r['lower_excl']):,} up to Rs. {int(r['upper_incl']):,}: Rs. {int(r['fixed_amount']):,} + "
                     f"{float(r['rate_percent']):g}%" if r["upper_incl"] else
                     f"exceeds Rs. {int(r['lower_excl']):,}: Rs. {int(r['fixed_amount']):,} + {float(r['rate_percent']):g}%"
                     for r in rows)


def make_bus_db(tmp_path, amend_cl1=False):
    rows = [dict(r, verified_by="Tester", verified_on="2026-11-26") for r in csv.DictReader(open(BUS_CSV, encoding="utf-8-sig"))]
    path, checks = make_db(tmp_path)
    with open(checks / "slab_business_ITO2001.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    conn = db.connect(path)
    conn.execute("INSERT INTO provision (prov_id, doc_id, kind, number, sort_key, heading, text, text_marked, status, "
                 "start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                 "VALUES ('ITO/sch1/pI/divI/cl1', 'ITO2001', 'clause', '1', 'y', '', ?, ?, 'in_force', 492, 492, 0, 0, 't', 'x')",
                 (bus_text(),) * 2)
    if amend_cl1:
        conn.execute("INSERT INTO amendment (amend_id, doc_id, pdf_page, target_act, target_raw, target_prov_id, action, new_text, "
                     "effective_from, effective_tax_year, resolution) VALUES ('FA2026/s5/99', 'FA2026', 60, 'ITO2001', 'in clause (1)', "
                     "'ITO/sch1/pI/divI/cl1', 'substituted', 'x', '2026-07-01', 2027, 'resolved')")
    conn.commit()
    return path, checks


def test_business_table_loads_for_both_years(tmp_path):
    rc, s = run(*make_bus_db(tmp_path))
    assert rc == 0 and s["loaded"] == 26, s                      # 14 salaried + 12 business
    got = db.connect(tmp_path / "t.db").execute("SELECT tax_year, count(*) FROM slab WHERE schedule_path = "
                                                "'ITO/sch1/pI/divI/cl1' GROUP BY tax_year").fetchall()
    assert got == [(2026, 6), (2027, 6)]


def test_business_ty2027_blocked_if_a_finance_act_amends_clause_1(tmp_path):
    rc, s = run(*make_bus_db(tmp_path, amend_cl1=True))
    assert rc == 1 and "slab_amended_not_sourced" in codes(s)
