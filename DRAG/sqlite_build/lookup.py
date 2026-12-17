"""Retrieval over the knowledge base, in the order Laiba decided: exact lookup -> concept table -> BM25.
Urdu-script and Roman Urdu tax words are given their English through the checked glossary (glossary_english),
so the concept table and BM25 read them too.
No LLM, no reranker. Optional (dense=True): meaning-based search merged with BM25 after the concept hits (dense.py).
Every hit carries its provision id, page and needs_verification flag.

  find_exact_section(conn, "s.149(1)")              -> [ITO/s149/ss1]          (falls back to ITO/s149 if (1) is not a row)
  find_exact_section(conn, "rule 4")                -> [ITR/s4]
  find_exact_section(conn, "First Schedule, Part I, Division I") -> [ITO/sch1/pI/divI]
  search_by_keywords_bm25(conn, "value of conveyance provided by employer", k=5)
  retrieve_law_sections(conn, question)             -> exact hits, else concept hits followed by BM25 hits (up to k)
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass

ORDINALS = ["FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH", "TENTH"]
NUM = r"(\d{1,3}[A-Z]{0,3})"
SUBS = r"((?:\s*\(\s*\w{1,4}\s*\))*)"        # "(1)", "(1A)", "(1)(a)"

# "section 149", "sections 12", "sec. 12", "s.149(1)", "s 149" ("s" alone needs a dot or a space then a digit)
SECTION_REF = re.compile(r"\b(?:sections?|sec\.?|ss?\.|s(?=\s+\d))\s*" + NUM + SUBS + r"(?![\w])", re.I)
# "rule 4", "rules 4", "r. 4"
RULE_REF = re.compile(r"\b(?:rules?|r\.)\s*" + NUM + SUBS + r"(?![\w])", re.I)
SCHEDULE_REF = re.compile(r"\b(" + "|".join(ORDINALS) + r")\s+schedule\b"
                          r"(?:[^.;]*?\bpart\s*-?\s*([IVXL]+)\b)?"
                          r"(?:[^.;]*?\bdivision\s*-?\s*([IVXL]+[A-Z]{0,2})\b)?", re.I)
# "SRO 17(I)/2026", "S.R.O. 879(I)/2026", "SRO 644/2026", "SRO 1166": the notification's own number
SRO_REF = re.compile(r"\bS\.?\s*R\.?\s*O\.?\s*(?:No\.?\s*)?(\d{1,4})\s*(?:\(\s*I\s*\))?\s*(?:/\s*(\d{4}))?(?![\w])", re.I)


@dataclass
class Hit:
    prov_id: str
    heading: str
    kind: str
    start_page: int
    end_page: int
    needs_verification: int
    via: str                 # "exact" | "concept" | "xref" (cited by an exact or concept hit) | "bm25" | "dense"
    score: float = 0.0
    snippet: str = ""


def _row(conn: sqlite3.Connection, prov_id: str) -> tuple | None:
    return conn.execute("SELECT prov_id, heading, kind, start_page, end_page, needs_verification FROM provision "
                        "WHERE prov_id = ?", (prov_id,)).fetchone()


def _first_existing(conn, ids: list[str]) -> tuple | None:
    for pid in ids:
        r = _row(conn, pid)
        if r:
            return r
    return None


def _sub_ids(base: str, subs: str) -> list[str]:
    """ITO/s149 + "(1)(a)" -> [ITO/s149/ss1, ITO/s149]: the deepest row that exists wins; clauses are not rows."""
    parts = re.findall(r"\(\s*(\w{1,4})\s*\)", subs or "")
    ids = []
    if parts and re.fullmatch(r"\d{1,2}[A-Z]{0,2}", parts[0]):
        ids.append(f"{base}/ss{parts[0]}")
    ids.append(base)
    return ids


def find_exact_section(conn: sqlite3.Connection, question: str) -> list[Hit]:
    """Every provision the question names by its legal address (section, rule, schedule part, division)."""
    hits, seen = [], set()

    def add(r):
        if r and r[0] not in seen:
            seen.add(r[0])
            hits.append(Hit(*r, via="exact"))

    for m in SECTION_REF.finditer(question):
        add(_first_existing(conn, _sub_ids(f"ITO/s{m.group(1).upper()}", m.group(2))))
    for m in RULE_REF.finditer(question):
        add(_first_existing(conn, _sub_ids(f"ITR/s{m.group(1).upper()}", m.group(2))))
    for m in SCHEDULE_REF.finditer(question):
        sch = f"ITO/sch{ORDINALS.index(m.group(1).upper()) + 1}"
        ids = []
        if m.group(2) and m.group(3):
            ids.append(f"{sch}/p{m.group(2).upper()}/div{m.group(3).upper()}")
        if m.group(2):
            ids.append(f"{sch}/p{m.group(2).upper()}")
        ids.append(sch)
        add(_first_existing(conn, ids))
    for m in SRO_REF.finditer(question):
        # drafts and superseded SROs are found too (status 'omitted'): the answer must say they are not in force
        if m.group(2):
            add(_row(conn, f"SRO/{m.group(1)}(I)/{m.group(2)}"))
        else:
            r = conn.execute("SELECT prov_id, heading, kind, start_page, end_page, needs_verification FROM provision "
                             "WHERE kind = 'sro' AND prov_id LIKE ? ORDER BY sort_key DESC", (f"SRO/{m.group(1)}(I)/%",)).fetchone()
            add(r)
    return hits


# Urdu-script spelling variants folded before matching: Arabic yeh, kaf and heh to their Urdu letters, hamza-yeh forms,
# diacritics (zer, zabar, pesh, superscript alef) and tatweel removed. Punctuation (، ؟ ۔) is not a letter.
_URDU_FOLD = str.maketrans({"\u064a": "\u06cc", "\u0649": "\u06cc", "\u0643": "\u06a9", "\u0647": "\u06c1",
                            "\u06c2": "\u06c1", "\u06c0": "\u06c1", "\u0629": "\u06c3", "\u06d3": "\u06d2",
                            "\u0640": None, "\u200d": None, "\u200c": " "})
_URDU_MARKS = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")
_TOKEN = re.compile(r"[a-z0-9]+|[\u0621-\u063a\u0641-\u064a\u0679-\u06d3]+")


def normalize(text: str) -> str:
    """Lower-case words of a question or glossary term, Urdu spellings folded, joined by single spaces."""
    text = _URDU_MARKS.sub("", unicodedata.normalize("NFC", text).translate(_URDU_FOLD)).lower()
    return " ".join(_TOKEN.findall(text))


def urdu_forms(term: str) -> list[str]:
    """The term and the forms its last Urdu word takes inside a sentence: a noun or participle ending in -a/-ah changes
    its ending before a postposition or in the plural (خرچہ -> خرچے, خرچوں; کرایہ -> کرائے; کاٹا -> کاٹے, کاٹی).
    Roman Urdu spellings vary too much for a rule; they are listed as rows instead."""
    words = term.split(" ")
    last = words[-1]
    if not re.search(r"[\u0600-\u06ff]", last) or len(last) < 3:
        return [term]
    if last.endswith("\u06cc\u06c1"):                     # -yah: کرایہ -> کرائے, کرایوں
        ends = [last[:-2] + "\u0626\u06d2", last[:-1] + "\u0648\u06ba"]
    elif last.endswith("\u06c1"):                          # -ah: خرچہ -> خرچے, خرچوں
        ends = [last[:-1] + "\u06d2", last[:-1] + "\u0648\u06ba"]
    elif last.endswith("\u0627"):                          # -a: کاٹا -> کاٹے, کاٹی
        ends = [last[:-1] + "\u06d2", last[:-1] + "\u06cc"]
    else:
        return [term]
    return [term] + [" ".join(words[:-1] + [e]) for e in ends]


def _is_latin(token: str) -> bool:
    return bool(re.match(r"^[a-z0-9]+$", token))


def render_english(conn: sqlite3.Connection, question: str) -> tuple[str, list[tuple[str, str]]]:
    """The question read left to right as English: a glossary term (checked rows, checks/glossary_urdu*.csv; Urdu-script
    terms also in their sentence forms, urdu_forms) becomes its English, a Latin word stays as it is, any other Urdu word
    is dropped. The longest term starting at each word wins. So a phrase split across scripts ("کمرشل electricity bill")
    reads as one English phrase ("commercial electricity bill"), and a term may itself mix scripts ("atl سے نکل").
    Returns (rendering, [(term, english), ...] in question order); ("", []) without a glossary."""
    try:
        rows = conn.execute("SELECT term, english FROM glossary").fetchall()
    except sqlite3.OperationalError:
        return "", []
    terms = {t for t, _ in rows}
    by_first: dict[str, list[tuple[list[str], str, str]]] = {}
    for t, e in rows:
        for f in urdu_forms(t):
            if f == t or f not in terms:
                toks = f.split(" ")
                by_first.setdefault(toks[0], []).append((toks, t, e))
    for cands in by_first.values():
        cands.sort(key=lambda x: (-len(x[0]), x[0]))
    words, out, found, i = normalize(question).split(" ") if question.strip() else [], [], [], 0
    while i < len(words):
        for toks, term, english in by_first.get(words[i], []):
            if words[i:i + len(toks)] == toks:
                out.append(english)
                if (term, english) not in found:
                    found.append((term, english))
                i += len(toks)
                break
        else:
            if _is_latin(words[i]):
                out.append(words[i])
            i += 1
    return " ".join(out), found


def glossary_english(conn: sqlite3.Connection, question: str) -> list[tuple[str, str]]:
    """(term, english) for each checked glossary term in the question, in question order (see render_english)."""
    return render_english(conn, question)[1]


def lexical_query(conn: sqlite3.Connection, question: str) -> tuple[str, list[tuple[str, str]]]:
    """The question with the glossary's English appended (for the concept table and BM25), and what was matched."""
    found = glossary_english(conn, question)
    return (question + " " + " ".join(e for _, e in found)).strip() if found else question, found


def find_by_tax_concept(conn: sqlite3.Connection, question: str) -> list[Hit]:
    """Provisions listed in the hand-entered concept table for a term that occurs in the question."""
    q = " " + re.sub(r"[^a-z0-9]+", " ", question.lower()) + " "
    rows = conn.execute(
        "SELECT c.term, p.prov_id, p.heading, p.kind, p.start_page, p.end_page, p.needs_verification "
        "FROM concept c JOIN provision p ON p.prov_id = c.prov_id ORDER BY length(c.term) DESC, p.sort_key").fetchall()
    hits, seen = [], set()
    for term, *r in rows:
        if f" {term} " in q and r[0] not in seen:
            seen.add(r[0])
            hits.append(Hit(*r, via="concept", snippet=f"concept: {term}"))
    return hits


def concept_rules(conn: sqlite3.Connection, text: str) -> list[Hit]:
    """Signed combination rules (checks/concept_rules.csv, table concept_rule): when every term of a rule occurs in the
    text, its provision comes first. For a question where a short general term would otherwise win ("salary ... advance
    tax" -> s.149, not s.147). Rules with more terms come first. [] when no rule table is loaded."""
    try:
        rows = conn.execute("SELECT terms, prov_id FROM concept_rule").fetchall()
    except sqlite3.OperationalError:
        return []
    q = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    rows.sort(key=lambda r: (-len(r[0].split(" + ")), r[0]))
    hits, seen = [], set()
    for terms, pid in rows:
        if pid not in seen and all(f" {t} " in q for t in terms.split(" + ")):
            r = _row(conn, pid)
            if r:
                seen.add(pid)
                hits.append(Hit(*r, via="concept", snippet=f"concept: {terms}"))
    return hits


_XREF_SECTION = re.compile(r"taxable under section\s+(\d+[A-Z]{0,3})")
_XREF_DIVISION = re.compile(r"Division\s+([IVXL]+[A-Z]{0,2})\s+of\s+Part\s+([IVX]+)\s+of\s+the\s+First\s+Schedule")
XREF_PER_HIT = 3


def cross_references(conn: sqlite3.Connection, prov_id: str) -> list[str]:
    """Provisions the law's own text of prov_id points to: "taxable under section 7B" -> ITO/s7B, then "the rates specified
    in Division VIII of Part I of the First Schedule" -> ITO/sch1/pI/divVIII. Ordinance sections only; at most
    XREF_PER_HIT, each existing in the database."""
    if not prov_id.startswith("ITO/s") or prov_id.startswith("ITO/sch"):
        return []
    row = conn.execute("SELECT text FROM provision WHERE prov_id = ?", (prov_id,)).fetchone()
    if not row:
        return []
    found: list[str] = []
    for pid in ([f"ITO/s{m.group(1)}" for m in _XREF_SECTION.finditer(row[0])]
                + [f"ITO/sch1/p{m.group(2)}/div{m.group(1)}" for m in _XREF_DIVISION.finditer(row[0])]):
        if pid != prov_id and pid not in found and _row(conn, pid):
            found.append(pid)
        if len(found) == XREF_PER_HIT:
            break
    return found


def with_cross_references(conn: sqlite3.Connection, hits: list[Hit]) -> list[Hit]:
    """The exact and concept hits, then the provisions their text points to (via="xref"), without repeats."""
    seen = {h.prov_id for h in hits}
    out = list(hits)
    for h in hits:
        if h.via not in ("exact", "concept"):
            continue
        for pid in cross_references(conn, h.prov_id):
            if pid not in seen and not any(pid.startswith(s + "/") for s in seen):
                r = _row(conn, pid)
                seen.add(pid)
                out.append(Hit(*r, via="xref", snippet=f"referred to by {h.prov_id}"))
    return out


def fts_query(question: str) -> str:
    """FTS5 query from free text: each word quoted (no operators can leak in), joined with OR; BM25 ranks."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", question) if len(w) > 1]
    return " OR ".join(f'"{w}"' for w in words)


# schedule parts, divisions and clauses hold the rate tables (First Schedule Part I Division I: the salaried slabs);
# run 44 showed they could never be found by a word search when only sections were searched
SEARCHABLE_KINDS = "('section', 'subsection', 'schedule_part', 'division', 'clause')"
# in-force SROs (stage 4b) are searched too; their text is OCR, so every SRO hit carries needs_verification


def search_by_keywords_bm25(conn: sqlite3.Connection, question: str, k: int = 5, doc_ids: tuple[str, ...] = ("ITO2001", "RULES2002"),
         include_sro: bool = True) -> list[Hit]:
    """BM25 over provisions in force (sections, subsections, schedule parts, divisions, clauses), headings 5x the text."""
    q = fts_query(question)
    if not q:
        return []
    marks = ",".join("?" * len(doc_ids))
    rows = conn.execute(
        f"SELECT p.prov_id, p.heading, p.kind, p.start_page, p.end_page, p.needs_verification, "
        f"       bm25(provision_fts, 5.0, 1.0) AS score, snippet(provision_fts, 1, '[', ']', ' … ', 12) "
        f"FROM provision_fts JOIN provision p ON p.rowid = provision_fts.rowid "
        f"WHERE provision_fts MATCH ? AND p.status = 'in_force' "
        f"  AND ((p.kind IN {SEARCHABLE_KINDS} AND p.doc_id IN ({marks})) OR (p.kind = 'sro' AND ?)) "
        f"ORDER BY score LIMIT ?", (q, *doc_ids, int(include_sro), k)).fetchall()
    return [Hit(*r[:6], via="bm25", score=r[6], snippet=r[7]) for r in rows]


def retrieve_law_sections(conn: sqlite3.Connection, question: str, k: int = 5, fill: bool = True,
             dense: bool | None = None) -> list[Hit]:
    """Exact lookup first; if the question names no provision, the concept table, then BM25.
    Concept hits always come first, in their own order. With fill=True (default since 2026-11-28) BM25 hits are
    appended after them until there are k results: a wrong or partial concept match no longer hides what BM25 finds.
    BM25 hits that repeat a concept hit, or are a sub-provision of one (ITO/s153/ss3 under ITO/s153), are skipped.
    fill=False is the old behaviour (concept hits only), kept for comparison and rollback.
    dense (default: on, since 2026-12-02; SAHARA_DENSE=0 switches it off): the places after the concept hits are
    filled from BM25 and meaning-based search merged (dense.py, reciprocal rank fusion), so a question with no words
    in common with the law (Urdu script, everyday wording) still finds provisions. Exact and concept hits are never
    moved. It behaves as dense=False when the database has no vectors, when they are older than the text, or when
    the model cannot be loaded (said once on stderr; 03_check_retrieval.py reports all three)."""
    global _DENSE_BROKEN
    found = find_exact_section(conn, question)
    if found:
        return found
    hits = find_by_tax_concept(conn, question)
    lexical, found = lexical_query(conn, question)
    if found:                                   # concept hits from the English reading come after the question's own
        seen = {h.prov_id for h in hits}
        terms = ", ".join(t for t, _ in found)
        for h in find_by_tax_concept(conn, render_english(conn, question)[0]):
            if h.prov_id not in seen:
                seen.add(h.prov_id)
                h.snippet += f" (glossary: {terms})"
                hits.append(h)
    rules = concept_rules(conn, question + " " + (render_english(conn, question)[0] if found else ""))
    if rules:                                   # signed combination rules outrank single terms
        ids = {h.prov_id for h in rules}
        hits = rules + [h for h in hits if h.prov_id not in ids]
    hits = with_cross_references(conn, hits)
    if hits and not fill:
        return hits
    if dense is None:
        dense = os.environ.get("SAHARA_DENSE", "1").strip() != "0"
    if dense and not _DENSE_BROKEN:
        try:
            import dense as D                   # numpy and the model are needed only when this is switched on
            index = D.index_for(conn)
            if index is not None:
                return _fill_fused(conn, question, hits, k, index, lexical)
        except (ImportError, OSError) as e:     # sentence-transformers missing, or the model not downloaded
            _DENSE_BROKEN = True
            print(f"lookup: meaning-based search unavailable ({type(e).__name__}: {e}); using BM25 only",
                  file=sys.stderr)
    seen = [h.prov_id for h in hits]
    for h in search_by_keywords_bm25(conn, lexical, k + len(hits)):
        if len(hits) >= k:
            break
        if not any(h.prov_id == s or h.prov_id.startswith(s + "/") for s in seen):
            hits.append(h)
            seen.append(h.prov_id)
    return hits


DENSE_POOL = 30
_DENSE_BROKEN = False     # set after the first failure, so a broken model is not retried per question


def _fill_fused(conn: sqlite3.Connection, question: str, hits: list[Hit], k: int, index,
                lexical_q: str | None = None) -> list[Hit]:
    """Concept hits first, then BM25 and dense rankings merged at section level (a BM25 hit on ITO/s13/ss12 and a
    dense hit on ITO/s13 are one candidate). For each merged candidate the BM25 hit is kept when there is one (it
    points at the matching sub-provision); otherwise the provision found by dense search, marked via="dense".
    BM25 reads `lexical_q` (the question plus the glossary's English); dense search reads the question as asked."""
    import dense as D
    covered = [h.prov_id for h in hits]
    is_covered = lambda pid: any(pid == c or pid.startswith(c + "/") or c.startswith(pid + "/") for c in covered)
    lexical = search_by_keywords_bm25(conn, lexical_q or question, DENSE_POOL)
    first_bm25: dict[str, Hit] = {}
    for h in lexical:
        first_bm25.setdefault(D.family(h.prov_id), h)
    semantic = index.search(question, DENSE_POOL, mode=os.environ.get("SAHARA_DENSE_MODE", "plain"))
    dense_score = dict(semantic)
    order = D.rrf([list(first_bm25), [pid for pid, _ in semantic]])
    out = list(hits)
    for fam in order:
        if len(out) >= k:
            break
        if is_covered(fam):
            continue
        if fam in first_bm25:
            h = first_bm25[fam]
        else:
            row = _row(conn, fam)
            if not row:
                continue
            h = Hit(*row, via="dense", score=dense_score.get(fam, 0.0), snippet="meaning-based match")
        out.append(h)
        covered.append(h.prov_id)
    return out


def candidates(conn: sqlite3.Connection, question: str, k: int = 30) -> list[Hit]:
    """The pool a reranker reorders: concept hits in today's order, then BM25's top k, without duplicates.
    retrieve_law_sections() is unchanged; this is only used when reranking is switched on."""
    out, seen = [], set()
    for h in find_by_tax_concept(conn, question) + search_by_keywords_bm25(conn, question, k):
        if h.prov_id not in seen:
            seen.add(h.prov_id)
            out.append(h)
    return out


def concept_term(hit: Hit) -> str | None:
    """The concept-table term a concept hit matched ("concept: bonus (glossary: بونس)" -> "bonus")."""
    m = re.match(r"concept: (.+?)( \(glossary:.*)?$", hit.snippet or "")
    return m.group(1) if hit.via == "concept" and m else None


def grounded(hits: list[Hit], conn: sqlite3.Connection | None = None, question: str | None = None) -> bool:
    """True when at least one hit is an exact reference, or a signed concept row whose term is not on the weak list
    (checks/weak_terms.csv: words like "exemption" or "iris" that off-topic questions also contain). False means the
    question reached no specific signed term: it may be outside what Sahara covers, so the answer step should say it is
    not sure instead of citing these sections as the answer.
    With the question given: a question naming a law Sahara does not hold (checks/out_of_law_terms.csv: sales tax,
    customs duty, ...) is not grounded unless it names a section exactly."""
    weak: set[str] = set()
    out_of_law: list[str] = []
    if conn is not None:
        try:
            weak = {r[0] for r in conn.execute("SELECT term FROM concept_weak")}
        except sqlite3.OperationalError:
            weak = set()
        try:
            out_of_law = [r[0] for r in conn.execute("SELECT term FROM out_of_law_term")]
        except sqlite3.OperationalError:
            out_of_law = []
    if question and out_of_law and not any(h.via == "exact" for h in hits):
        q = " " + re.sub(r"[^a-z0-9]+", " ", question.lower()) + " "
        if any(f" {t} " in q for t in out_of_law):
            return False
    return any(h.via == "exact" or (h.via == "concept" and concept_term(h) not in weak) for h in hits)
