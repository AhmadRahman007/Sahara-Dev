"""Reranker helpers shared by the baseline, training and kb_api. Deterministic given the model.

passage(conn, prov_id) : the text the model reads: the provision id, the two nearest headings (e.g. the Part and the
                         section), then the first PASSAGE_WORDS words.
fuse(base, model)      : final score = alpha * model + (1 - alpha) * base, both scaled to 0..1 within the query.
                         base comes from today's order (concept hits first, then BM25), so alpha = 0 is today.
"""

from __future__ import annotations

import sqlite3

PASSAGE_WORDS = 160          # with the headings, about 256 tokens: the model reads at most MAX_LENGTH
MAX_LENGTH = 256
MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L6-v2"


def heading_chain(conn: sqlite3.Connection, prov_id: str, levels: int = 2) -> str:
    """The nearest `levels` headings above and including this provision, outermost first, e.g.
    ITO/s149 -> 'ADVANCE TAX AND DEDUCTION OF TAX AT SOURCE > Salary' and ITO/s12 -> 'HEAD OF INCOME: SALARY > Salary'.
    A bare sub-section gets its section's subject, and two sections both headed 'Salary' become distinguishable."""
    found, pid = [], prov_id
    while pid and len(found) < levels:
        row = conn.execute("SELECT heading, parent_id FROM provision WHERE prov_id = ?", (pid,)).fetchone()
        if not row:
            break
        if row[0]:
            found.append(row[0].strip())
        pid = row[1]
    return " > ".join(reversed(found))


def passage(conn: sqlite3.Connection, prov_id: str, words: int = PASSAGE_WORDS) -> str:
    text = conn.execute("SELECT text FROM provision WHERE prov_id = ?", (prov_id,)).fetchone()[0] or ""
    return f"{prov_id} | {heading_chain(conn, prov_id)}. {' '.join(text.split()[:words])}"


def minmax(xs: list[float]) -> list[float]:
    lo, hi = min(xs), max(xs)
    return [0.5] * len(xs) if hi == lo else [(x - lo) / (hi - lo) for x in xs]


def base_scores(n: int) -> list[float]:
    """Today's order as a score: first candidate 1.0, last 0.0."""
    return [1.0] if n == 1 else [1 - i / (n - 1) for i in range(n)]


def fuse(model_scores: list[float], alpha: float) -> list[float]:
    base = base_scores(len(model_scores))
    m = minmax(list(model_scores))
    return [alpha * a + (1 - alpha) * b for a, b in zip(m, base)]
