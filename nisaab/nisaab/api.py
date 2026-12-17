"""Offline analysis of one resident individual's personal and sole-proprietor accounts."""
import re
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from pathlib import Path

import numpy as np

from .period import first, last, tax_year, year
from .decisions import posting_fingerprint, resolve_decisions
from .review import review_queue
from .ai_suggest import checked, remote_suggester
from .classifier import choose_transaction_category
from .explain_gap import check_bank_account_coverage, explain_wealth_gap
from .ledger import CategorisedTransaction, Transaction, identifier, paisa
from .reconcile import reconcile_bank_statements_with_wealth
from .risk import assess_audit_risk
from .transfers import match_own_account_transfers
from .withholding import collect_withholding_tax

FIRST = date(2026, 7, 1)
LAST = date(2027, 6, 30)


def _read_bank_statements(statements, closing_date):
    rows, opening, closing = [], {}, {}
    incomplete, discrepancies = [], defaultdict(list)
    for statement in statements:
        account = statement['account_id']
        if not isinstance(account, str) or not account.strip() or account in opening:
            raise ValueError('Account aliases must be distinct nonempty strings')
        if statement.get('currency', 'PKR') != 'PKR':
            raise ValueError('Only PKR accounts are supported')
        if type(statement.get('complete', True)) is not bool:
            raise ValueError('complete must be boolean')
        if statement.get('complete') is False:
            incomplete.append(account)
        opening[account] = statement['opening_balance']
        closing[account] = statement['closing_balance']
        rolling = paisa(opening[account])
        previous = first()
        for raw in statement['transactions']:
            t = Transaction(**({'account_id': account} | raw))
            day = date.fromisoformat(t.date)
            if t.account_id != account or not previous <= day <= closing_date:
                raise ValueError('Account, posting order or reporting date is inconsistent')
            previous = day
            rows.append(t)
            rolling += t.cash
            if t.balance is not None:
                reported = paisa(t.balance)
                if reported != rolling:
                    discrepancies[account].append(t.id)
                rolling = reported
    return rows, opening, closing, incomplete, discrepancies


def _pairs(rows, context):
    indexed = {t.id: t for t in rows}
    if len(indexed) != len(rows):
        raise ValueError('Duplicate transaction ID')
    overrides = context.get('category_overrides', {})
    if set(overrides) - indexed.keys():
        raise ValueError('Override has unknown transaction ID')
    allocated = set(context.get('posting_allocations', {}))
    confirmed = {}
    confirmation_evidence = {}
    seen_evidence = set()
    for item in context.get('confirmed_transfers', []):
        if not isinstance(item, dict) or item.get('debit_id') not in indexed or item.get('credit_id') not in indexed:
            raise ValueError('Confirmed transfers must identify two available postings')
        d, c = indexed[item['debit_id']], indexed[item['credit_id']]
        reference = identifier(item.get('evidence_id'), 'confirmed transfer evidence ID')
        if reference in seen_evidence:
            raise ValueError('Use a distinct transfer advice line ID for each confirmed pair')
        seen_evidence.add(reference)
        confirmation_evidence[d.id] = confirmation_evidence[c.id] = reference
        if (not d.debit or not c.credit or d.account_id == c.account_id or not 0 <= -d.cash-c.cash <= 5000
            or abs((date.fromisoformat(d.date)-date.fromisoformat(c.date)).days) > 3):
            raise ValueError('Confirmed pair falls outside supported transfer bounds')
        if {d.id, c.id} & (confirmed.keys() | allocated) or any(overrides.get(k, 'own_transfer')!='own_transfer' for k in (d.id,c.id)):
            raise ValueError('Inconsistent or overlapping transfer decisions')
        confirmed[d.id], confirmed[c.id] = c.id, d.id
    candidates = [t for t in rows if t.id not in confirmed and t.id not in allocated
                  and overrides.get(t.id, 'own_transfer') == 'own_transfer']
    names = [n for n in context.get('holder_names', []) if isinstance(n, str)]
    pairs, review = match_own_account_transfers(candidates, (lambda text: _own_name(text, names)) if names else None)
    return confirmation_evidence, confirmed | dict(pairs) | {c:d for d,c in pairs}, review


_VOWELS = re.compile(r'[AEIOUY]')


def _name_key(word: str) -> str:
    """Muhammad / Mohammad, Ahmad / Ahmed, Rehman / Rahman are one name: compare the consonants."""
    return _VOWELS.sub('', word.upper())


def _own_name(narration: str, names: list[str]) -> bool:
    """A transfer to or from a person whose full name is one of the user's own (two words or more, in order)."""
    words = [_name_key(w) for w in re.findall(r'[A-Za-z]+', narration)]
    if not re.search(r'\b(?:TRANSFER|RAAST|IBFT|IBG|FT|SENT|RECEIVED)\b', narration.upper()):
        return False
    for name in names:
        key = [_name_key(w) for w in re.findall(r'[A-Za-z]+', name or '')]
        if len(key) >= 2 and any(words[i:i + len(key)] == key for i in range(len(words) - len(key) + 1)):
            return True
    return False


OWN_NAME_REASON = ('To or from an account in your own name. If it is yours, confirm, and add that account\'s statement '
                   '(or its balances) so both sides are counted.')


def _categorise_transactions(rows, context, suggester):
    confirmed, pairs, review = _pairs(rows, context)
    overrides = context.get('category_overrides', {})
    pending = [t for t in rows if t.id not in overrides and t.id not in pairs]
    from .classifier import evidence
    # Transfers to or from the user's own name (from their profile): suggested as their own account, for them to confirm
    names = [n for n in context.get('holder_names', []) if isinstance(n, str)]
    own_name = {t.id for t in pending if names and evidence(t)[0] is None and _own_name(t.narration, names)}
    unsettled = [t for t in pending if evidence(t)[0] is None and t.id not in own_name]
    raw = suggester(unsettled) if (suggester and unsettled) else {}
    for t in pending:
        if t.id in own_name:
            raw[t.id] = {'category': 'own_transfer', 'alternative': 'other_in' if t.credit else 'other_out',
                         'confidence': 0.95}
    suggestions = {t.id: choose_transaction_category(t, checked(t, raw.get(t.id))) for t in pending}
    ledger, detail, alternatives = [], [], {}
    for t in rows:
        if t.id in pairs:
            row = CategorisedTransaction(t,'own_transfer',1,pairs[t.id],'user' if t.id in confirmed else 'rule')
            meta = dict(review_required=False, reason='Confirmed transfer' if t.id in confirmed else 'Matched transfer evidence')
            if t.id in confirmed:
                meta['evidence_id'] = confirmed[t.id]
        elif t.id in overrides:
            row = CategorisedTransaction(t,overrides[t.id],1,None,'user')
            meta = dict(review_required=False,reason='User-supplied category')
            if t.id in context['category_decisions']:
                meta['evidence_id'] = context['category_decisions'][t.id]['evidence_id']
        else:
            picked = suggestions[t.id]
            row = CategorisedTransaction(t,picked['category'],picked['confidence'],None,picked['source'])
            meta = {k:picked[k] for k in ('suggested_category','alternative','reason','review_required')}
            alternative = picked['suggested_category'] if picked['category'] != picked['suggested_category'] else picked['alternative']
            if alternative != row.category:
                alternatives[t.id] = alternative
            if t.id in own_name:
                meta['reason'] = picked['reason'] = OWN_NAME_REASON
            if picked['review_required']:
                meta['review_options'] = picked['review_options']
                review.append(f"{t.id}: {picked['reason']}")
        meta['posting_fingerprint'] = posting_fingerprint(t)
        ledger.append(row)
        detail.append(asdict(row) | meta)
    return ledger, detail, alternatives, review


def analyse_wealth_statement(statements: list[dict], opening_wealth: dict, documents: list[dict], suggester=None) -> dict:
    """suggester: rows -> {id: {category, alternative, confidence}}. Defaults to the Qwen server named in
    NISAAB_AI_URL / NISAAB_AI_TOKEN; with neither, postings without clear keyword evidence go to review."""
    with tax_year(opening_wealth.get('tax_year', 2027)):
        return _run_wealth_analysis(statements, opening_wealth, documents, suggester)


def _run_wealth_analysis(statements: list[dict], opening_wealth: dict, documents: list[dict], suggester=None) -> dict:
    if suggester is None:
        suggester = remote_suggester()
    context = dict(opening_wealth.get('context',{}))
    if opening_wealth.get('taxpayer_type','salaried') not in ('salaried','sole_proprietor'):
        raise ValueError('Supported profiles are salaried individuals and sole proprietors')
    closing_date = date.fromisoformat(opening_wealth.get('closing_date',last().isoformat()))
    if not first() <= closing_date <= last():
        raise ValueError(f'Closing date falls outside TY{year()}')
    if closing_date < last():
        for doc in documents:
            if doc.get('tax_year') == year():
                end = doc.get('period_end') or doc.get('date')
                if not end or date.fromisoformat(end) > closing_date:
                    raise ValueError('Interim withholding evidence requires a deduction date or period end by the closing date')
                facts = doc.get('facts', {})
                if facts.get('annual_profit_complete') or facts.get('annual_bills_complete'):
                    raise ValueError('Full-year totals cannot be asserted in an interim report')
    rows, ob, cb, incomplete, discrepancies = _read_bank_statements(statements,closing_date)
    if any('banks' in opening_wealth[k] for k in ('opening','closing')):
        raise ValueError('Supply bank balances once, in statements')
    opening = dict(opening_wealth['opening'], banks=ob)
    closing = dict(opening_wealth['closing'], banks=cb)
    for entry in context.get('off_statement_entries',[]):
        if not first() <= date.fromisoformat(entry['date']) <= closing_date:
            raise ValueError('Off-statement entry falls outside the reporting period')
    context = resolve_decisions(rows, context)
    ledger, detail, alternatives, review = _categorise_transactions(rows,context,suggester)
    coverage = check_bank_account_coverage(ledger,ob,cb,incomplete_accounts=incomplete,running_discrepancies=discrepancies)
    acquisitions = list(context.get('acquisitions',[]))
    declared = {identifier(a['asset_id'], 'acquisition asset ID'): paisa(a['amount']) for a in acquisitions}
    if len(declared) != len(acquisitions):
        raise ValueError('Combine purchase evidence into one acquisition total per asset ID')
    # An undeclared asset increase is linked to its payment only when that is unambiguous: exactly one unlinked
    # investment / asset-purchase payment of exactly the increase. Anything else is left for the user to link.
    linked = {i for a in acquisitions for i in a.get('funding_ids', [])}
    for name,value in closing['assets'].items():
        increase = paisa(value)-paisa(opening['assets'].get(name,0))
        if increase>0 and name not in declared:
            # (a loan given to someone is an asset too: "Loan to Kamran" is funded by the money lent)
            same = [r.transaction.id for r in ledger if r.category in ('asset_purchase','investment','loan_given_or_repaid')
                    and r.transaction.debit and paisa(r.transaction.debit) == increase and r.transaction.id not in linked]
            funding = same if len(same) == 1 else []
            linked.update(funding)
            acquisitions.append(dict(asset_id=name,amount=increase/100,funding_ids=funding,auto_linked=bool(funding)))
        elif name in declared and increase > declared[name]:
            review.append(f"{name}: acquisition evidence covers PKR {declared[name]/100:,.2f} of "
                          f"the PKR {increase/100:,.2f} carrying-value increase. Check all additions and valuations.")
    context.update(acquisitions=acquisitions,alternatives=alternatives,account_coverage=coverage)
    allocated = context.get('posting_allocations',{})
    rec = reconcile_bank_statements_with_wealth(ledger,opening,closing,context.get('sale_costs'),posting_allocations=allocated,
                    off_statement_entries=context.get('off_statement_entries'))
    rec.review.extend(review)
    rec.review.extend(f"{item['account_id']}: {', '.join(item['reasons'])}" for item in coverage)
    if closing_date < last():
        rec.review.append('Interim figures: full-year bank balances, expenses and certificates remain necessary.')
    gap_rows = [r for r in ledger if r.transaction.id not in allocated]
    return dict(ledger=detail,review_queue=review_queue(detail),reconciliation=rec.to_dict(),withholding=collect_withholding_tax(ledger,documents),
                risk=assess_audit_risk(ledger,rec,context),gap_explanations=explain_wealth_gap(gap_rows,rec,context),
                bank_coverage=coverage,period=dict(tax_year=year(),start=first().isoformat(),
                end=closing_date.isoformat(),interim=closing_date<last()))
