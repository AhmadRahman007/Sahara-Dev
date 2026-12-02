"""Evaluate a JSONL without fitting models or selecting thresholds."""
from pathlib import Path
from dataclasses import asdict
from .advisor import reviewer_options
from .review import review_queue
import argparse,json
from collections import Counter
import numpy as np
from sklearn.metrics import classification_report,confusion_matrix,accuracy_score
from .categories import CATEGORIES
from .classifier import keyword,linear_probabilities,cnn_probabilities,network,directed,load_policy,suggest,normalize
from .corpus import to_rows,read_records
from .ledger import Transaction
from .transfers import match

ROOT=Path(__file__).resolve().parents[1]

def metrics(truth,pred):
    report=classification_report(truth,pred,labels=list(CATEGORIES),output_dict=True,zero_division=0)
    return dict(accuracy=accuracy_score(truth,pred),macro_f1=report['macro avg']['f1-score'],
                macro_f1_supported=float(np.mean([report[c]['f1-score'] for c in CATEGORIES if report[c]['support']])),
                per_category={c:dict(f1=report[c]['f1-score'],support=int(report[c]['support'])) for c in CATEGORIES},
                confusion_matrix=confusion_matrix(truth,pred,labels=list(CATEGORIES)).tolist())

def score(rows,truth,linear,cnn=None):
    def labels(probabilities):
        return [CATEGORIES[i] for i in directed(rows,probabilities).argmax(axis=1)]
    preds={'keyword':[keyword(t) for t in rows],
           'tfidf':labels(linear_probabilities(linear,rows))}
    if cnn is not None:
        preds['numpy_cnn' if isinstance(cnn,dict) else 'cnn']=labels(cnn_probabilities(cnn,rows))
    return {name:metrics(truth,p) for name,p in preds.items()}


def operational(rows,truth,model,policy,advisor_path=None):
    if not rows:
        return dict(rows=0,accepted=0,review_count=0,coverage=None,accepted_accuracy=None,all_row_accuracy=None)
    suggestions=[suggest(t,p,policy) for t,p in zip(rows,cnn_probabilities(model,rows))]
    accepted=[(a,y) for a,y in zip(suggestions,truth) if not a['review_required']]
    correct=sum(a['category']==y for a,y in accepted)
    pred=[a['category'] for a in suggestions]
    workload = {}
    if advisor_path is not None:
        pending = [(t,s,y) for t,s,y in zip(rows,suggestions,truth,strict=True) if s['review_required']]
        options = reviewer_options([t for t,s,y in pending],advisor_path)
        details = [dict(s,transaction=asdict(t)) for t,s,y in pending]
        workload = dict(review_groups=review_queue(details)['group_count'],
                        advisor_first_correct=sum(opts[0]['category']==y for opts,(_,_,y) in zip(options,pending,strict=True)),
                        advisor_top_two_correct=sum(any(o['category']==y for o in opts) for opts,(_,_,y) in zip(options,pending,strict=True)))
    return dict(**workload,rows=len(truth),accepted=len(accepted),review_count=len(rows)-len(accepted),coverage=len(accepted)/len(rows),
                accepted_correct=correct,accepted_accuracy=correct/len(accepted) if accepted else None,
                all_row_accuracy=accuracy_score(truth,pred),ledger_metrics=metrics(truth,pred),
                review_reasons=dict(Counter(a['reason'] for a in suggestions if a['review_required'])),
                accepted_by_source=dict(Counter(a['source'] for a,_ in accepted)),
                accepted_errors=[dict(truth=y,predicted=a['category']) for a,y in accepted if a['category']!=y])


def pair_metrics(tp,proposed,true):
    return dict(correct=tp,proposed=proposed,known_pairs=true,precision=tp/proposed if proposed else None,
                recall=tp/true if true else None)

def evaluate(path,linear,cnn=None,policy=None):
    return evaluate_entries(read_records(Path(path)),linear,cnn,policy)


def evaluate_entries(entries,linear,cnn=None,policy=None):
    if not entries:
        return {'rows':0,'metrics':None}
    rows,truth=to_rows(entries)
    def group(indices):
        return score([rows[i] for i in indices],[entries[i]['true_category'] for i in indices],linear,cnn)
    banks=sorted({e['bank'] for e in entries})
    out=dict(rows=len(rows),by_bank={b:group([i for i,e in enumerate(entries) if e['bank']==b]) for b in banks},
             metrics=group(range(len(rows))),transfer=None)
    # Equal weight to repeated narration types within a bank (direction and label
    # are part of the group); it complements the frequency-weighted row metrics.
    patterns={}
    for i,(t,label) in enumerate(zip(rows,truth)):
        pattern=(entries[i]['bank'],bool(t.credit),normalize(t.narration),label)
        patterns.setdefault(pattern,[]).append(i)
    weights=np.zeros(len(rows))
    for indices in patterns.values():
        weights[indices]=1/len(indices)
    by_model={'keyword':[keyword(t) for t in rows]}
    by_model['tfidf']=[CATEGORIES[i] for i in directed(rows,linear_probabilities(linear,rows)).argmax(axis=1)]
    if cnn is not None:
        key='numpy_cnn' if isinstance(cnn,dict) else 'cnn'
        by_model[key]=[CATEGORIES[i] for i in directed(rows,cnn_probabilities(cnn,rows)).argmax(axis=1)]
    out.update(distinct_pattern_groups=len(patterns),pattern_weighted_accuracy={
        k:float(accuracy_score(truth,labels,sample_weight=weights)) for k,labels in by_model.items()})
    if policy is not None and cnn is not None:
        out['operational']=operational(rows,truth,cnn,policy)
    if all(all(k in e for k in ('owner_id','account_id','id','matched_with')) for e in entries):
        tp=proposed=known=0
        for owner in {e['owner_id'] for e in entries}:
            indices=[i for i,e in enumerate(entries) if e['owner_id']==owner]
            truth={(rows[i].id,str(entries[i]['matched_with'])) for i in indices if rows[i].debit and entries[i]['matched_with'] is not None}
            predicted=set(match([rows[i] for i in indices]))
            tp+=len(truth&predicted)
            proposed+=len(predicted)
            known+=len(truth)
        out['transfer']=pair_metrics(tp,proposed,known)
    return out

if __name__=='__main__':
    import joblib
    p=argparse.ArgumentParser()
    p.add_argument('file',nargs='?',default=ROOT/'data/real/test_real.jsonl')
    args=p.parse_args()
    model=None
    policy=load_policy(ROOT/'models')
    if policy['backend']=='torch':
        import torch
        model=network()
        model.load_state_dict(torch.load(ROOT/'models/classifier.pt',map_location='cpu',weights_only=True))
        model.eval()
    elif (ROOT/'models/classifier_numpy.npz').exists():
        model=dict(np.load(ROOT/'models/classifier_numpy.npz',allow_pickle=False))
    print(json.dumps(evaluate(args.file,joblib.load(ROOT/'models/linear.joblib'),model,policy),indent=2))
