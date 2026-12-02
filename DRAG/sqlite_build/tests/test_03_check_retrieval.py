"""Stage 3 closing check: test questions against retrieve(); the question file agrees with the approved concept table."""

import csv
import json
import re
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUILD))

import db  # noqa: E402

QUESTIONS = BUILD / "checks" / "retrieval_questions_salaried.csv"
CONCEPTS = BUILD / "checks" / "concepts_salaried.csv"

PROVS = [  # prov_id, doc, parent, kind, number, heading, text
    ("ITO/s12", "ITO2001", None, "section", "12", "Salary", "any pay, wages, bonus"),
    ("ITO/s12/ss3", "ITO2001", "ITO/s12", "subsection", "3", "", "the employer agrees to pay the tax; grossed up"),
    ("ITO/s13", "ITO2001", None, "section", "13", "Value of perquisites", "perquisite provided by an employer"),
    ("ITO/s13/ss7", "ITO2001", "ITO/s13", "subsection", "7", None, "a loan is made by an employer below the benchmark rate"),
    ("ITO/s149", "ITO2001", None, "section", "149", "Salary", "employer shall deduct tax"),
]


def make_db(tmp_path, questions):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    conn.execute("INSERT INTO source_doc (doc_id, title, file_name, sha256, size_bytes, page_count, extractor, "
                 "extractor_version, extracted_at) VALUES ('ITO2001', 't', 'f.pdf', 'x', 1, 1, 'e', 'v', 'now')")
    for pid, doc, parent, kind, num, head, text in PROVS:
        conn.execute("INSERT INTO provision (prov_id, doc_id, parent_id, kind, number, sort_key, heading, text, text_marked, "
                     "status, start_page, end_page, start_line, end_line, parse_rule, text_sha256) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_force', 1, 1, 0, 0, 'test', 'x')",
                     (pid, doc, parent, kind, num, pid, head, text, text))
    conn.execute("INSERT INTO provision_fts(provision_fts) VALUES ('rebuild')")
    conn.execute("INSERT INTO concept VALUES ('bonus', 'ITO/s12', 'salaried', 'test')")
    conn.commit()
    checks = tmp_path / "checks"
    checks.mkdir()
    with open(checks / "retrieval_questions_salaried.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question", "expect", "route", "why", "checked_by", "checked_on"])
        w.writerows(questions)
    return path, checks


def run(path, checks):
    proc = subprocess.run([sys.executable, str(BUILD / "03_check_retrieval.py"), "--db", str(path), "--checks-dir", str(checks)],
                          capture_output=True, text=True, encoding="utf-8", cwd=BUILD)
    body = proc.stdout.split("=== PASTE FROM HERE ===")[1].split("=== TO HERE ===")[0]
    return proc.returncode, json.loads(body)


def codes(s):
    return {i.split("[")[1].split("]")[0] for i in s["issues"]}


def test_concept_exact_and_bm25_questions_pass(tmp_path):
    rc, s = run(*make_db(tmp_path, [
        ("is my bonus taxable", "ITO/s12", "concept", "", "T", "2026-11-25"),
        ("section 149", "ITO/s149", "exact", "", "T", "2026-11-25"),
        ("interest free loan below the benchmark rate", "ITO/s13", "bm25", "", "T", "2026-11-25"),  # ss7 counts for s13
    ]))
    assert rc == 0 and s["found_in_top3"] == 3, s


def test_miss_unchecked_and_unknown_are_errors(tmp_path):
    rc, s = run(*make_db(tmp_path, [
        ("is my bonus taxable", "ITO/s13", "concept", "", "T", "2026-11-25"),
        ("section 149", "ITO/s149", "exact", "", "", ""),
        ("section 149", "ITO/s999", "exact", "", "T", "2026-11-25"),
    ]))
    assert rc == 1 and {"retrieval_miss", "question_not_checked", "question_expect_unknown"} <= codes(s)


def test_route_differs_is_a_warning(tmp_path):
    rc, s = run(*make_db(tmp_path, [("bonus", "ITO/s12", "bm25", "", "T", "2026-11-25")]))
    assert rc == 0 and codes(s) == {"route_differs"}


def test_concept_questions_hit_approved_terms():
    """Without the real database: every concept-route question (all scopes) contains an approved term for each
    expected provision, and each expected provision is among the first three concept hits (lookup.concept orders by
    term length). Terms of every concepts_*.csv count, as in the loaded table."""
    terms = []
    for f in sorted((BUILD / "checks").glob("concepts_*.csv")):
        terms += [(r["term"], r["prov_id"]) for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
    terms = list(dict.fromkeys(terms))
    rules = []
    for rf in sorted((BUILD / "checks").glob("concept_rules*.csv")):
        rules += [([t.strip() for t in r["terms"].split("+")], r["prov_id"]) for r in csv.DictReader(open(rf, encoding="utf-8-sig"))]
        rules.sort(key=lambda x: -len(x[0]))
    terms.sort(key=lambda t: -len(t[0]))
    for qf in sorted((BUILD / "checks").glob("retrieval_questions_*.csv")):
        for r in csv.DictReader(open(qf, encoding="utf-8-sig")):
            if r["route"] != "concept":
                continue
            if re.search(r"[\u0600-\u06ff]", r["question"]):     # reaches its concept through the glossary: the gate
                continue                                          # checks it against the real database
            if "cross-reference" in r.get("why", ""):    # found through the law's own text: the gate checks it
                continue
            q = " " + re.sub(r"[^a-z0-9]+", " ", r["question"].lower()) + " "
            hits = []
            for rterms, pid in rules:                     # signed combination rules come first
                if all(f" {t} " in q for t in rterms) and pid not in hits:
                    hits.append(pid)
            for term, pid in terms:
                if f" {term} " in q and pid not in hits:
                    hits.append(pid)
            for want in [w.strip() for w in r["expect"].split(";")]:
                assert want in hits[:3], (qf.name, r["question"], want, hits)
