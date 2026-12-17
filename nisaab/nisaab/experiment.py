from dataclasses import asdict
from collections import Counter
from pathlib import Path
import json
import joblib
import numpy as np
from threadpoolctl import threadpool_limits
from .advisor import export_advisor
from .synth import person,training_variants
from .corpus import partitions,to_rows
from .categories import CATEGORIES
from .classifier import linear_model,linear_text,train,export_and_check,fit_policy,cnn_probabilities
from .eval_real import ROOT,evaluate_entries,score,pair_metrics,operational
from .transfers import match
from .ledger import CategorisedTransaction
from .reconcile import reconcile_bank_statements_with_wealth,calculate_net_wealth

SPLITS={'train':(1000,48),'validation':(5000,10),'test':(9000,16)}
SEEDS=(17,31,73)

def run(folder=ROOT,with_torch=True):
    folder=Path(folder)
    (folder/'models').mkdir(parents=True,exist_ok=True)
    data={s:[person(s,n+i) for i in range(count)] for s,(n,count) in SPLITS.items()}
    def flat(split):
        return ([t for p in data[split] for t in p.rows],[c for p in data[split] for c in p.labels])
    x,y=flat('train')
    vx,vy=flat('validation')
    tx,ty=flat('test')
    public,audit=partitions(ROOT)
    variants,variant_labels=training_variants(x,y)
    real_x,real_y=to_rows(public['training'])
    # Cap duplicated narration templates when oversampling tiny curated collections.
    # Keep every distinct source training posting once; only resample in training.
    x += variants + real_x
    y += variant_labels + real_y
    repeats=min(4,max(0,len(variants)//max(1,len(real_x))-1)) if real_x else 0
    x += real_x*repeats
    y += real_y*repeats
    audit['synthetic_train_variants']=len(variants)
    audit['real_train_multiplicity']=1+repeats if real_x else 0
    calibration=[person('validation',7000+i) for i in range(20)]
    cx=[t for p in calibration for t in p.rows]
    cy=[c for p in calibration for c in p.labels]
    with threadpool_limits(limits=2):
        linear=linear_model().fit([linear_text(t) for t in x],y)
    export_advisor(linear,folder/'models/advisor.npz')
    joblib.dump(linear,folder/'models/linear.joblib',compress=3)
    out=dict(split_seeds=SPLITS,model_seeds=SEEDS,synthetic=score(tx,ty,linear),data_audit=audit,real=evaluate_entries(public['public_regression'],linear))
    tp=proposed=true=0
    gaps=[]
    for p in data['test']:
        matches=set(match(p.rows))
        tp+=len(matches&p.pairs)
        proposed+=len(matches)
        true+=len(p.pairs)
        lookup=dict(p.pairs)|{c:d for d,c in p.pairs}
        rows=[CategorisedTransaction(t,c,1,lookup.get(t.id),'user') for t,c in zip(p.rows,p.labels)]
        r=reconcile_bank_statements_with_wealth(rows,p.opening,p.closing,p.costs)
        assert r.closing_expected==p.expected==calculate_net_wealth(p.closing)/100
        gaps.append(r.gap)
    out.update(transfer=pair_metrics(tp,proposed,true),truth_max_abs_gap=max(map(abs,gaps)))
    if with_torch is not None:
        scores=[]
        real_scores=[]
        external_scores=[]
        for seed in SEEDS:
            if with_torch:
                model=train(x,y,vx,vy,seed)
            else:
                from .numpy_cnn import train_numpy
                with threadpool_limits(limits=1):
                    model=train_numpy(x,y,vx,vy,seed)
            key='cnn' if with_torch else 'numpy_cnn'
            scores.append(score(tx,ty,linear,model)[key])
            real_scores.append(evaluate_entries(public['public_regression'],linear,model))
            external_scores.append(evaluate_entries(public['external'],linear,model))
            if seed==SEEDS[0]:
                policy=fit_policy(x,cx,cy,cnn_probabilities(model,cx))
                serialized=dict(policy,backend='torch' if with_torch else 'numpy',vocabulary=sorted(policy['vocabulary']))
                (folder/'models/review_policy.json').write_text(json.dumps(serialized,indent=2))
                advisor_path = folder/'models/advisor.npz'
                out['operational']={'synthetic':operational(tx,ty,model,policy,advisor_path)}
                for split in ('public_regression','external','prospective'):
                    if not public[split]:
                        continue
                    ex,ey=to_rows(public[split])
                    out['operational'][split]=operational(ex,ey,model,policy,advisor_path)
                out['external']=external_scores[0]
                if public['prospective']:
                    out['prospective']=evaluate_entries(public['prospective'],linear,model)
                out['policy_calibration']={k:v for k,v in policy.items() if k!='vocabulary'}
                if with_torch:
                    out['onnx']=export_and_check(model,vx,folder/'models')
                else:
                    np.savez_compressed(folder/'models/classifier_numpy.npz',**model)
        out['cnn_runs']=scores
        out['real_cnn_runs']=real_scores
        out['external_cnn_runs']=external_scores
        out['cnn_summary']={dataset:{k:{'mean':float(np.mean([r[k] for r in runs])),
                                          'sd':float(np.std([r[k] for r in runs],ddof=1))}
                                     for k in ('accuracy','macro_f1')} for dataset,runs in
                            [('synthetic',scores),('public',[r['metrics'][key] for r in real_scores])]}
        if public['external']:
            out['cnn_summary']['external']={k:{'mean':float(np.mean([r['metrics'][key][k] for r in external_scores])),
                                                'sd':float(np.std([r['metrics'][key][k] for r in external_scores],ddof=1))}
                                            for k in ('accuracy','macro_f1')}
    (folder/'metrics.json').write_text(json.dumps(out,indent=2,allow_nan=False))
    return out
