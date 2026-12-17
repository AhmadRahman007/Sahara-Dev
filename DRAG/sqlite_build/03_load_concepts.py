"""Stage 3e: load the approved concept table (user words -> provisions). Deterministic; no LLM.

Reads   checks/concepts_<scope>.csv (salaried, business: hand-drafted; a row counts only with approved_by filled)
Writes  concept (scope 'salaried'), build_run / build_issue, reports/03_concepts.json

Checks
  - ERROR concept_not_approved     a row has no approved_by: nothing is loaded until every row is approved
  - ERROR concept_target_missing   prov_id is not a provision in the database
  - ERROR concept_term_bad         the term is not lower case words and digits separated by single spaces
                                   (lookup.concept matches whole words of the normalised question)
  - ERROR concept_date_bad         approved_on is not YYYY-MM-DD (Excel rewrites dates as 25-11-26, which reads either way)
  - ERROR concept_duplicate        the same (term, prov_id) twice
  - ERROR concept_lookup_failed    after loading, lookup.retrieve_law_sections(term) does not return the row's provision
  - WARN  scope_without_concept    a salaried-scope provision no term points at (reachable by exact lookup and BM25 only)
  - ERROR rule_bad / rule_target_missing   a row of checks/concept_rules.csv with fewer than 2 terms or no such provision
  - WARN  rule_not_approved        a combination rule without approved_by (not used)
  - WARN  weak_term_not_approved   a row of checks/weak_terms.csv has no approved_by (it is not used)
  - WARN  concept_target_unchecked a row points at a provision outside the signed scopes that has no signed 'ok' row in
                                   checks/handcheck_sections.csv (its parsed text was not compared with the PDF)
Usage (from DRAG/sqlite_build/):
  python 03_load_concepts.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import db
import lookup as L

STAGE = "03_load_concepts"
TERM_RE = re.compile(r"^[a-z0-9]+( [a-z0-9]+)*$")


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--checks-dir", default=str(db.HERE / "checks"))
    args = ap.parse_args()
    checks = Path(args.checks_dir)
    conn = db.connect(args.db)
    run_id = db.start_run(conn, STAGE, vars(args))
    issues: list[tuple[str, str, str]] = []

    # every concepts_<scope>.csv (salaried, business, ...): the same term may point at the same provision in two
    # scopes (zakat -> s.60); it is stored once, under the first scope that lists it
    files = sorted(checks.glob("concepts_*.csv"))
    rows = []
    for f in files:
        scope = re.sub(r"_\d+$", "", f.stem.split("_", 1)[1])      # concepts_general_2.csv: scope general
        rows += [dict(r, _scope=scope, _file=f.name) for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
    known = {r[0] for r in conn.execute("SELECT prov_id FROM provision")}
    seen, good = {}, []
    unapproved = [f"{r['_file']}: {r['term']}" for r in rows if not (r.get("approved_by") or "").strip()]
    if unapproved:
        issues.append(("ERROR", "concept_not_approved", f"{len(unapproved)} of {len(rows)} rows have no approved_by "
                                                         f"(first: {', '.join(unapproved[:5])})"))
    line = {}
    for r in rows:
        line[r["_file"]] = line.get(r["_file"], 1) + 1
        n = f"{r['_file']} line {line[r['_file']]}"
        term, pid = r["term"].strip(), r["prov_id"].strip()
        if not TERM_RE.match(term):
            issues.append(("ERROR", "concept_term_bad", f"{n}: {term!r}"))
        if pid not in known:
            issues.append(("ERROR", "concept_target_missing", f"{n}: {term!r} -> {pid} not in the database"))
        if (r.get("approved_by") or "").strip() and not re.match(r"^\d{4}-\d{2}-\d{2}$", (r.get("approved_on") or "").strip()):
            issues.append(("ERROR", "concept_date_bad", f"{n}: approved_on {r.get('approved_on')!r}, write YYYY-MM-DD"))
        if (term, pid) in seen:
            if seen[(term, pid)] == r["_scope"]:
                issues.append(("ERROR", "concept_duplicate", f"{n}: {term!r} -> {pid}"))
            else:
                issues.append(("INFO", "concept_in_two_scopes", f"{n}: {term!r} -> {pid} already in {seen[(term, pid)]}"))
            continue
        seen[(term, pid)] = r["_scope"]
        good.append((term, pid, (r.get("approved_by") or "").strip(), r["_scope"], r["_file"]))

    blocking = [i for i in issues if i[0] == "ERROR"]
    loaded = 0
    if not blocking:
        with conn:
            conn.execute("DELETE FROM concept")
            conn.executemany("INSERT INTO concept (term, prov_id, scope, added_by) VALUES (?, ?, ?, ?)",
                             [(t, p, s, f"approved by {a} (checks/{f})") for t, p, a, s, f in good])
        loaded = len(good)
        for term, pid, *_ in good:
            got = [h.prov_id for h in L.retrieve_law_sections(conn, term)]
            if pid not in got:
                issues.append(("ERROR", "concept_lookup_failed", f"{term!r}: expected {pid}, got {got[:5]}"))
        # weak terms: concept words too generic to ground an answer on their own (lookup.grounded)
        conn.execute("CREATE TABLE IF NOT EXISTS concept_weak (term TEXT PRIMARY KEY, added_by TEXT NOT NULL)")
        wf = checks / "weak_terms.csv"
        weak = []
        if wf.exists():
            for r in csv.DictReader(open(wf, encoding="utf-8-sig")):
                if (r.get("approved_by") or "").strip():
                    weak.append((r["term"].strip(), f"approved by {r['approved_by'].strip()} (checks/weak_terms.csv)"))
                else:
                    issues.append(("WARN", "weak_term_not_approved", f"{r['term']!r}: not used until approved"))
        with conn:
            conn.execute("DELETE FROM concept_weak")
            conn.executemany("INSERT OR IGNORE INTO concept_weak (term, added_by) VALUES (?, ?)", weak)
        # combination rules: all terms present -> the provision comes first (lookup.concept_rules)
        conn.execute("CREATE TABLE IF NOT EXISTS concept_rule (terms TEXT NOT NULL, prov_id TEXT NOT NULL, "
                     "added_by TEXT NOT NULL, PRIMARY KEY (terms, prov_id))")
        rules = []
        for rf in sorted(checks.glob("concept_rules*.csv")):          # concept_rules.csv, concept_rules_2.csv, ...
            for n, r in enumerate(csv.DictReader(open(rf, encoding="utf-8-sig")), start=2):
                terms = [t.strip() for t in r["terms"].split("+") if t.strip()]
                pid = r["prov_id"].strip()
                if len(terms) < 2 or not all(TERM_RE.match(t) for t in terms):
                    issues.append(("ERROR", "rule_bad", f"{rf.name} line {n}: {r['terms']!r} needs 2+ terms"))
                elif pid not in known:
                    issues.append(("ERROR", "rule_target_missing", f"{rf.name} line {n}: {pid}"))
                elif not (r.get("approved_by") or "").strip():
                    issues.append(("WARN", "rule_not_approved", f"{rf.name} line {n}: not used until approved"))
                else:
                    rules.append((" + ".join(terms), pid, f"approved by {r['approved_by'].strip()} (checks/{rf.name})"))
        with conn:
            conn.execute("DELETE FROM concept_rule")
            conn.executemany("INSERT OR IGNORE INTO concept_rule (terms, prov_id, added_by) VALUES (?, ?, ?)", rules)
        pointed_rules = {r[1] for r in rules}
        # terms naming a law Sahara does not hold: such a question is not grounded (lookup.grounded)
        conn.execute("CREATE TABLE IF NOT EXISTS out_of_law_term (term TEXT PRIMARY KEY, added_by TEXT NOT NULL)")
        of = checks / "out_of_law_terms.csv"
        ool = []
        if of.exists():
            for n, r in enumerate(csv.DictReader(open(of, encoding="utf-8-sig")), start=2):
                t = r["term"].strip()
                if not TERM_RE.match(t):
                    issues.append(("ERROR", "out_of_law_term_bad", f"out_of_law_terms.csv line {n}: {t!r}"))
                elif (r.get("approved_by") or "").strip():
                    ool.append((t, f"approved by {r['approved_by'].strip()} (checks/out_of_law_terms.csv)"))
                else:
                    issues.append(("WARN", "out_of_law_term_not_approved", f"{t!r}: not used until approved"))
        with conn:
            conn.execute("DELETE FROM out_of_law_term")
            conn.executemany("INSERT OR IGNORE INTO out_of_law_term (term, added_by) VALUES (?, ?)", ool)
        scope = db.scope_ids(checks)
        pointed = {g[1] for g in good} | pointed_rules
        handchecked = set()
        for hc in sorted(checks.glob("handcheck_sections*.csv")):     # handcheck_sections.csv, _2.csv, ...
            handchecked |= {r["prov_id"].strip() for r in csv.DictReader(open(hc, encoding="utf-8-sig"))
                            if (r.get("checked_by") or "").strip() and (r.get("verdict") or "").strip().lower() == "ok"}
        in_scope = set(scope)
        for pid in sorted(pointed):
            covered = any(pid == s_ or pid.startswith(s_ + "/") or s_.startswith(pid + "/") for s_ in in_scope)
            if not covered and pid not in handchecked:
                issues.append(("WARN", "concept_target_unchecked",
                               f"{pid}: outside the signed scopes and not hand-checked (checks/handcheck_sections.csv)"))
        for pid in scope:
            if pid not in pointed:
                issues.append(("WARN", "scope_without_concept", f"{pid}: no term (exact lookup and BM25 only)"))

    errors = [i for i in issues if i[0] == "ERROR"]
    for sev, code, msg in issues:
        db.add_issue(conn, run_id, STAGE, sev, code, msg)
    summary = {"status": "failed" if errors else "passed", "run_id": run_id, "rows_in_csv": len(rows),
               "loaded": loaded if not errors else 0, "terms": len({g[0] for g in good}), "by_scope": {s: sum(1 for g in good if g[3] == s) for s in sorted({g[3] for g in good})},
               "issues": [f"{s} [{c}] {m}" for s, c, m in issues], "blocking_errors": len(errors)}
    if errors and loaded:
        with conn:
            conn.execute("DELETE FROM concept")
    db.finish_run(conn, run_id, summary["status"], summary)
    (db.HERE / "reports").mkdir(exist_ok=True)
    (db.HERE / "reports" / "03_concepts.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("=== PASTE FROM HERE ===")
    print(json.dumps(summary, indent=2))
    print("=== TO HERE ===")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
