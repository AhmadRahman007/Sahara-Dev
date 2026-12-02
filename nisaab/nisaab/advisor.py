"""Portable, review-only suggestions from the trained character TF-IDF model."""
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .categories import CATEGORIES, INFLOWS, OUTFLOWS
from .classifier import linear_text
from .ledger import Transaction


def export_advisor(model, path: Path) -> None:
    vectorizer, classifier = [step for _, step in model.steps]
    np.savez_compressed(path, terms=vectorizer.get_feature_names_out().astype(str),
                        idf=vectorizer.idf_, weights=classifier.coef_, bias=classifier.intercept_,
                        labels=classifier.classes_.astype(str))


def reviewer_options(rows: list[Transaction], path: Path) -> list[list[dict]]:
    """Return the two strongest direction-compatible alternatives, with their raw logits."""
    if not rows:
        return []
    with np.load(path, allow_pickle=False) as data:
        terms = data['terms'].tolist()
        vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(2, 5), sublinear_tf=True,
                                     vocabulary={term: i for i, term in enumerate(terms)})
        vectorizer.idf_ = data['idf']
        labels = data['labels'].tolist()
        if len(set(labels)) != len(labels) or set(labels) - set(CATEGORIES):
            raise ValueError('Invalid advisor category list')
        features = vectorizer.transform([linear_text(row) for row in rows])
        scores = features @ data['weights'].T + data['bias']
    result = []
    for row, logits in zip(rows, scores, strict=True):
        allowed = (INFLOWS if row.credit else OUTFLOWS) + ('own_transfer',)
        order = [i for i in np.argsort(-logits, kind='stable') if labels[i] in allowed]
        result.append([dict(category=labels[i], logit=float(logits[i])) for i in order[:2]])
    return result
