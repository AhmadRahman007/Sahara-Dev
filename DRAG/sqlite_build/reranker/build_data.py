"""Reranker step R2a: build training data from sahara.db. Deterministic, no LLM, no network. Read-only on the db.

Usage (from DRAG/sqlite_build/, venv active):
  python reranker/build_data.py
  python reranker/build_data.py --out reranker/data --protect checks/heldout_questions.csv
Writes reranker/data/{train.jsonl, dev.jsonl, report.json}.

Queries come from the knowledge base itself:
  * every approved concept term, in English and Roman Urdu templates  -> the concept's provision
  * every in-force section heading (ITO and Rules), in English templates -> that section
    (in-scope sections get more templates than the rest)
  * the same query text from two sources keeps both provisions as positives (two sections are both headed "Salary")
Negatives are mined from lookup.candidates(): today's concept hits and BM25 top 30 that are not a positive and not
in the same section family (s.153 and s.153(3) are never each other's negatives).

Never training data: the 51 signed retrieval questions, any file passed with --protect (the held-out set), and any
generated query that overlaps one of them by more than JACCARD_MAX of its words. Exact references
("section 153") are not generated: exact lookup answers those before the reranker runs.
Dev = 10% of target sections, chosen with a fixed seed; a section's queries are all in train or all in dev.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "reranker"))

import db  # noqa: E402
import lookup as L  # noqa: E402
import rerank as R  # noqa: E402

SEED = 13
NEGATIVES = 7
JACCARD_MAX = 0.6
DEV_SHARE = 0.10

TERM_EN = ["{t}", "is {t} taxable", "tax on {t}", "what is the rule for {t}"]
TERM_RU = ["{t} par kitna tax hai", "{t} pe tax lagta hai", "{t} ka tax kaise hota hai"]
HEAD_SCOPE = ["{t}", "rules for {t}", "tax on {t}", "what does the law say about {t}", "how is {t} taxed"]
HEAD_OTHER = ["{t}", "rules for {t}"]
EXACT_REF = re.compile(r"\b(section|sec|rule|sro|s\.r\.o|clause)\s*\d", re.I)


def norm(q: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", q.lower()))


def jaccard(a: str, b: str) -> float:
    x, y = set(norm(a).split()), set(norm(b).split())
    return len(x & y) / max(1, len(x | y))


def family(prov_id: str) -> str:
    """ITO/s153/ss3 -> ITO/s153 : the section a provision belongs to."""
    parts = prov_id.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 and parts[0] in ("ITO", "ITR") else prov_id


def protected_questions(extra: list[Path]) -> list[str]:
    qs = []
    for p in [HERE / "checks" / "retrieval_questions_salaried.csv",
              HERE / "checks" / "retrieval_questions_business.csv", *extra]:
        if p.exists():
            with p.open(newline="", encoding="utf-8") as f:
                qs += [r["question"] for r in csv.DictReader(f)]
    return qs


def generate(conn) -> tuple[dict[str, set[str]], dict[str, str]]:
    """query -> positive prov_ids, and query -> source label"""
    pos: dict[str, set[str]] = defaultdict(set)
    src: dict[str, str] = {}

    def add(q, prov, label):
        q = " ".join(q.split()).lower()
        if len(q) < 3 or EXACT_REF.search(q):
            return
        pos[q].add(prov)
        src.setdefault(q, label)

    for term, prov in conn.execute("SELECT term, prov_id FROM concept ORDER BY term, prov_id"):
        for t in TERM_EN:
            add(t.format(t=term), prov, "concept_en")
        for t in TERM_RU:
            add(t.format(t=term), prov, "concept_ru")

    scope = set()
    for f in ("scope_salaried.csv", "scope_business.csv"):
        with (HERE / "checks" / f).open(newline="", encoding="utf-8") as fh:
            scope |= {family(r["prov_id"]) for r in csv.DictReader(fh)}
    for prov, heading in conn.execute(
            "SELECT prov_id, heading FROM provision WHERE status = 'in_force' AND kind = 'section' "
            "AND doc_id IN ('ITO2001', 'RULES2002') AND heading IS NOT NULL ORDER BY sort_key"):
        h = heading.strip().rstrip(".").lower()
        for t in (HEAD_SCOPE if prov in scope else HEAD_OTHER):
            add(t.format(t=h), prov, "heading_scope" if prov in scope else "heading")
    return pos, src


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--out", default=str(HERE / "reranker" / "data"))
    ap.add_argument("--protect", nargs="*", type=Path, default=[])
    a = ap.parse_args()
    random.seed(SEED)
    conn = sqlite3.connect(f"file:{Path(a.db).as_posix()}?mode=ro", uri=True)

    pos, src = generate(conn)
    protected = protected_questions(a.protect)
    leaks = [q for q in pos if any(norm(q) == norm(p) or jaccard(q, p) > JACCARD_MAX for p in protected)]
    for q in leaks:
        del pos[q]

    families = sorted({family(min(p)) for p in pos.values()})
    random.shuffle(families)
    dev_fams = set(families[: max(1, int(len(families) * DEV_SHARE))])

    passages: dict[str, str] = {}

    def text(prov):
        if prov not in passages:
            passages[prov] = R.passage(conn, prov)
        return passages[prov]

    train, dev, no_neg = [], [], 0
    for q in sorted(pos):
        positives = sorted(pos[q])
        fams = {family(p) for p in positives}
        cands = [h.prov_id for h in L.candidates(conn, q, 30)]
        negs = [c for c in cands if family(c) not in fams][:NEGATIVES]
        if not negs:
            no_neg += 1
        if family(positives[0]) in dev_fams:
            docs = list(dict.fromkeys(positives + cands))
            dev.append({"query": q, "positive": [text(p) for p in positives], "documents": [text(d) for d in docs],
                        "src": src[q]})
            continue
        for p in positives:
            train.append({"query": q, "passage": text(p), "label": 1, "prov_id": p, "src": src[q]})
        for n in negs:
            train.append({"query": q, "passage": text(n), "label": 0, "prov_id": n, "src": src[q]})

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("dev.jsonl", dev)):
        with (out / name).open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    by_src = defaultdict(int)
    for q in pos:
        by_src[src[q]] += 1
    report = {
        "db_sha256": hashlib.sha256(Path(a.db).read_bytes()).hexdigest(),
        "seed": SEED, "queries": len(pos), "queries_by_source": dict(sorted(by_src.items())),
        "removed_overlapping_protected_questions": len(leaks), "protected_questions": len(protected),
        "train_pairs": len(train), "train_positives": sum(r["label"] for r in train),
        "dev_queries": len(dev), "dev_sections": len(dev_fams), "queries_without_negatives": no_neg,
        "train_sha256": hashlib.sha256((out / "train.jsonl").read_bytes()).hexdigest(),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
