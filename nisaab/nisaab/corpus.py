"""Immutable hand-transcribed evaluation partitions, with disjoint source checks."""
from pathlib import Path
from urllib.parse import urlsplit,unquote
from collections import Counter
from itertools import combinations
import hashlib
import json
import re
from .ledger import Transaction
from .categories import CATEGORIES, INFLOWS, OUTFLOWS


def canonical_source(url:str)->str:
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname:
        raise ValueError('A public posting needs a valid source URL')
    host=parsed.hostname.lower().removeprefix('www.')
    return host+unquote(parsed.path).lower().rstrip('/')


def read_records(path:Path)->list[dict]:
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()]


def to_rows(entries:list[dict]):
    rows=[]
    truth=[]
    for i,e in enumerate(entries):
        t=Transaction(str(e.get('id',i)),str(e.get('account_id',e['bank'])),e['date'],e['narration'],e['debit'],e['credit'])
        label=e['true_category']
        if label not in CATEGORIES or (t.credit and label in OUTFLOWS) or (t.debit and label in INFLOWS):
            raise ValueError(f'Incompatible truth label in row {i}')
        rows.append(t)
        truth.append(label)
    return rows,truth


def signature(e:dict)->tuple:
    return (e['bank'].lower(),e['date'],str(e['narration']).strip().casefold(),float(e['debit']),float(e['credit']))


def partitions(root:Path):
    layout={'training':['data/real/train_allied.jsonl','data/real/train_public.jsonl','data/real_train/train.jsonl'],
            'public_regression':['data/real/test_real.jsonl'],
            'external':['data/real/external_public.jsonl','data/real_external/test.jsonl','data/real_external/more.jsonl'],
            'prospective':['data/prospective/test.jsonl']}
    data={}
    audit={}
    sources={}
    identities={}
    families={}
    for split,paths in layout.items():
        entries=[]
        files={}
        for path in paths:
            f=root/path
            if f.is_file():
                files[path]=hashlib.sha256(f.read_bytes()).hexdigest()
                entries.extend(read_records(f))
        # Within one exhibit repeat postings are valid if separately transcribed.
        # Exact duplicate documents must not be present under alternate filenames.
        if len(set(files.values()))!=len(files) and any(entries):
            raise ValueError(f'Duplicate input file in {split}')
        data[split]=entries
        sources[split]={canonical_source(e['source_url']) for e in entries}
        families[split]={str(e['source_family']).strip().casefold() for e in entries if e.get('source_family')}
        identities[split]={signature(e) for e in entries}
        audit[split]=dict(rows=len(entries),source_count=len(sources[split]),by_bank=dict(Counter(e['bank'] for e in entries)),
                          files_sha256=files,observed_labels=dict(Counter(e['true_category'] for e in entries)))
    for a,b in combinations(layout,2):
        if sources[a]&sources[b] or identities[a]&identities[b] or families[a]&families[b]:
            raise ValueError(f'Data overlap between {a} and {b}; resolve before fitting')
    if not data['public_regression']:
        raise ValueError('Original frozen test is missing')
    expected='ea1ccd0f9654e7d6410d55107c184e3779014152560bd4669b87f199007013fd'
    actual=audit['public_regression']['files_sha256']['data/real/test_real.jsonl']
    if expected!=actual:
        raise ValueError('Original frozen test changed; supply an independent file via eval_real')
    return data,audit
