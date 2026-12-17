"""Match postings between accounts belonging to one owner."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
import re

from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching

from .ledger import Transaction

_REFERENCE = re.compile(r'\b(?:REF(?:ERENCE)?|RRN|TRACE|STAN|TRN)\s*[:/\-#]?\s*([A-Z0-9]{5,32})\b')
_SELF = re.compile(r'\b(?:SELF|OWN(?:\s+ACCOUNT)?)\b')
_RAIL = re.compile(r'\b(?:IBFT|RAAST|FT|IBG|TRF|TFR|TRANSFER)\b')
_REVERSAL = re.compile(r'\b(?:REVERSAL|REVERSED|REJECTED|FAILED|RETURNED)\b')


def _evidence(t: Transaction, own_name=None) -> tuple[set[str], bool, bool]:
    text = t.narration.upper()
    if _REVERSAL.search(text):
        return set(), False, False
    refs = {r for r in _REFERENCE.findall(text) if any(ch.isdigit() for ch in r)}
    # "SELF" / "OWN ACCOUNT", or the account holder's own name ("RAAST OUT TO SANA IQBAL NAYAPAY ...")
    own = bool(_SELF.search(text)) or bool(own_name and own_name(t.narration))
    return refs, own, bool(_RAIL.search(text)) or own or bool(refs)


def match_own_account_transfers(rows: list[Transaction], own_name=None) -> tuple[list[tuple[str, str]], list[str]]:
    """Assign evidence-backed edges, allowing unmatched rows and withholding tied alternatives.
    own_name: narration -> bool, True when it names the account holder (then it counts like "SELF")."""
    if len({t.id for t in rows}) != len(rows):
        raise ValueError("Duplicate posting ID")
    debits = sorted((t for t in rows if t.debit), key=lambda t: t.id)
    credits = sorted((t for t in rows if t.credit), key=lambda t: t.id)
    if not debits or not credits:
        return [], []

    evidence = {t.id: _evidence(t, own_name) for t in rows}
    by_day = defaultdict(list)
    for j, c in enumerate(credits):
        if evidence[c.id][2]:
            by_day[date.fromisoformat(c.date).toordinal()].append((c.cash, j))
    for day_entries in by_day.values():
        day_entries.sort()

    scores = {}
    weak = defaultdict(set)
    options_d, options_c = defaultdict(list), defaultdict(list)
    for i, d in enumerate(debits):
        refs_d, own_d, rail_d = evidence[d.id]
        if not rail_d:
            continue
        amount = -d.cash
        date_d = date.fromisoformat(d.date).toordinal()
        for offset in range(-3, 4):
            entries = by_day.get(date_d + offset, ())
            first = bisect_left(entries, (amount - 5000, -1))
            last = bisect_right(entries, (amount, len(credits)))
            for received, j in entries[first:last]:
                c = credits[j]
                if c.account_id == d.account_id:
                    continue
                refs_c, own_c, _ = evidence[c.id]
                shared = bool(refs_d & refs_c)
                if refs_c and refs_d and not shared:
                    continue
                if not shared and not (own_c or own_d):
                    if offset == 0 and amount == received:
                        weak[d.id].add(c.id)
                    continue
                # Reference and ownership dominate timing; exact value outranks a fee estimate.
                score = (100000 * shared + 25000 * (own_d + own_c)
                         + 6000 * (amount == received) + (3 - abs(offset)) * 100 + 5001 - (amount - received))
                scores[i, j] = score
                options_d[i].append(score)
                options_c[j].append(score)

    reports = [f"{tid}: same-day generic transfer of the same amount to/from "
               f"{', '.join(sorted(ids))}; confirm ownership and reference." for tid, ids in sorted(weak.items())]
    ambiguous_d = {i for i, options in options_d.items() if options.count(max(options)) > 1}
    ambiguous_c = {j for j, options in options_c.items() if options.count(max(options)) > 1}
    if ambiguous_d or ambiguous_c:
        ids = {debits[i].id for i in ambiguous_d} | {credits[j].id for j in ambiguous_c}
        reports.append("Equally supported transfer counterparts; confirm the pair for " + ", ".join(sorted(ids)) + ".")

    # One private dummy per debit allows independent abstention. Sparse assignment
    # avoids allocating a year-wide dense debit x credit matrix.
    candidates = {(i, j): score for (i, j), score in scores.items()
                  if i not in ambiguous_d and j not in ambiguous_c}
    if not candidates:
        return [], reports
    indices = list(candidates) + [(i, len(credits) + i) for i in range(len(debits))]
    costs = [-candidates.get(edge, 0) - 1 for edge in indices]
    rr, cc = zip(*indices)
    matrix = coo_matrix((costs, (rr, cc)), shape=(len(debits), len(credits) + len(debits))).tocsr()
    left, right = min_weight_full_bipartite_matching(matrix)
    pairs = [(debits[i].id, credits[j].id) for i, j in zip(left, right) if j < len(credits)]
    return pairs, reports


def match(rows: list[Transaction]) -> list[tuple[str, str]]:
    return match_own_account_transfers(rows)[0]
