"""Train, evaluate, test and write a human-readable report. Run from source root."""
from pathlib import Path
import os,sys,json,subprocess,importlib.util
from .eval_real import ROOT
from .experiment import run,SEEDS
from .categories import CATEGORIES
from .explain_gap import evaluate
from . import analyse_wealth_statement

def render(r,parity,bench,logs,torch_mode,runner):
    lines=['# Nisaab evaluation','',f"CNN training backend: {'PyTorch' if torch_mode else 'NumPy'}. Seeds: {list(SEEDS)}. Sample SD across independent initializations. Checkpoint fixed to first seed before evaluation.",
           '',f"Generator split (start seed, number of people): {r['split_seeds']}. Public set: {r['real']['rows']} masked postings.",
           '', '|Dataset|Model|Accuracy|Macro-F1, fixed categories|','|---|---|---:|---:|']
    datasets = [('Synthetic','synthetic',r['synthetic']),('Frozen public','public',r['real']['metrics']),
                ('External exhibits','external',r['external']['metrics'])]
    for title, dataset, group in datasets:
        for k in ('keyword', 'tfidf'):
            v = group[k]
            lines.append(f"|{title}|{k}|{v['accuracy']:.4f}|{v['macro_f1']:.4f}|")
        stats = r['cnn_summary'][dataset]
        cells = [f"{stats[k]['mean']:.4f} ± {stats[k]['sd']:.4f}" for k in ('accuracy','macro_f1')]
        lines.append(f"|{title}|CNN|{'|'.join(cells)}|")
    lines += ['', '## Automatic decisions and human review', '',
              '|Dataset|Postings|Automatically classified|Correct among automatic|Sent for review|',
              '|---|---:|---:|---:|---:|']
    for split, result in r['operational'].items():
        lines.append(f"|{split}|{result['rows']}|{result['accepted']}|{result['accepted_correct']}|{result['review_count']}|")
    lines += ['', '## Review workload', '',
              '|Dataset|Pending postings|Groups to inspect|First suggestion correct|Correct among two suggestions|',
              '|---|---:|---:|---:|---:|']
    for split, result in r['operational'].items():
        lines.append(f"|{split}|{result['review_count']}|{result['review_groups']}|{result['advisor_first_correct']}|{result['advisor_top_two_correct']}|")
    lines += ['', 'Groups are for navigation. Every posting requires its own confirmation. The TF-IDF suggestions are advisory. Recurring bank templates and masked references may reduce the number of groups in these specimens.']
    prior = json.loads((ROOT/'reports/0.2.0_summary.json').read_text())
    lines += ['', '## Comparison with version 0.2', '',
              '|Reused set|Previously automatic|Currently automatic|Previously correct among automatic|Currently correct among automatic|',
              '|---|---:|---:|---:|---:|']
    for split, previous in prior['operational'].items():
        current = r['operational'][split]
        lines.append(f"|{split}|{previous['accepted']}|{current['accepted']}|{previous['accepted_correct']}|{current['accepted_correct']}|")
    lines += ['', 'The stricter reversal and ambiguity checks can send more rows for review in some sets. The automatic decisions and reviewer suggestions are scored separately.']
    if 'prospective' in r:
        lines += ['', 'The prospective file comes from a separate source reserved for this release. The older public sets are regression benchmarks. Deployment-seed single-posting accuracy on the new source follows.',
                  '', '|Model|Accuracy|', '|---|---:|']
        for model, value in r['prospective']['metrics'].items():
            lines.append(f"|{model}|{value['accuracy']:.4f}|")
    lines+=['','## Per-category F1 and support','',
            'CNN column uses the preselected first seed. metrics.json contains all seed-level reports, bank-level reports and integer confusion matrices (true rows, predicted columns; order below). Public macro-F1 uses the full label list; unsupported classes score zero.',
            '','|Dataset|Category|Support|Keywords|TF-IDF|CNN|','|---|---|---:|---:|---:|---:|']
    key='cnn' if torch_mode else 'numpy_cnn'
    for title,group,cnn in [('Synthetic',r['synthetic'],r['cnn_runs'][0]),('Frozen public',r['real']['metrics'],r['real_cnn_runs'][0]['metrics'][key]),('External exhibits',r['external']['metrics'],r['external']['metrics'][key])]:
        for c in CATEGORIES:
            vals=[m['per_category'][c] for m in (group['keyword'],group['tfidf'],cnn)]
            lines.append(f"|{title}|{c}|{vals[0]['support']}|"+'|'.join(f"{v['f1']:.4f}" for v in vals)+'|')
    lines+=['','## Public error inspection','']
    for bank,group in list(r['real_cnn_runs'][0]['by_bank'].items()) + list(r['external']['by_bank'].items()):
        v=group[key]
        errors=sorted(((n,CATEGORIES[i],CATEGORIES[j]) for i,row in enumerate(v['confusion_matrix']) for j,n in enumerate(row) if i!=j and n),reverse=True)
        lines.append(f"- {bank}, CNN accuracy {v['accuracy']:.4f}. Most frequent errors (count, true, predicted): {errors[:4]}.")
    audit = r['data_audit']
    for name in ('training','public_regression','external'):
        info = audit[name]
        lines.append(f"- {name}: {info['rows']} postings from {info['source_count']} documents. Bank counts: {info['by_bank']}.")
    main = r['external']
    lines += ['', f"External accuracy after giving each bank/narration/direction/label pattern equal weight: {main['pattern_weighted_accuracy']} ({main['distinct_pattern_groups']} patterns). Compare with the posting-weighted headline before drawing conclusions from repeated descriptions."]
    lines+=['','The examples cluster around recurring cheque, transfer, fee and withdrawal descriptions; the bank-style synthetic holdout shares category keywords with training. Neither set establishes general performance for salaried people or shops.',
            '',f"Transfer pairing, synthetic: {r['transfer']}. Public: unmeasurable because the specimens do not identify linked account owners or true pairs.",
            f"Maximum absolute ledger gap with known generator labels/pairs and independently constructed snapshots: PKR {r['truth_max_abs_gap']}.",
            '',f"Export check: {parity}.",
            '', '## Hidden-evidence benchmark','','|Omission|Eligible cases|Top 1|Top 3|Documentation recall|Mean absolute residual PKR|','|---|---:|---:|---:|---:|---:|']
    for k,v in bench.items():
        lines.append(f"|{k}|{v['cases']}|{v['top1']:.4f}|{v['top3']:.4f}|{v['documentation_recall']:.4f}|{v['mean_absolute_remaining_gap']:.2f}|")
    lines+=['','Each hit requires a matching set of transaction IDs, explanation kinds and amounts. An account omission requires a coverage warning. An unlabelled gift needs a documentation question. A missing receipt or unrelated gap should often produce no arithmetic suggestion. Top-k and documentary recall use eligible cases within each scenario as their denominator. gap_metrics.json records attempted and eligible cases, abstention, coverage detection and initial gap.',
            '','## Verification','',f'Test runner: {runner}.','']
    if not torch_mode: lines.append('PyTorch training and PyTorch-to-ONNX parity were not executed in this build. The portable graph was trained with analytic gradients in NumPy.')
    for name,log in logs.items():
        lines+=['',f'### {name}','','```text',log.strip(),'```']
    return '\n'.join(lines)+'\n'

def main():
    os.chdir(ROOT)
    torch_mode=all(importlib.util.find_spec(x) for x in ('torch','onnx','onnxruntime'))
    r=run(ROOT,with_torch=torch_mode)
    if torch_mode:
        parity=r['onnx']
    else:
        from .export_portable import export
        import numpy as np
        with np.load(ROOT/'models/classifier_numpy.npz') as w:
            export(w,ROOT/'models/classifier_numpy.onnx')
        if importlib.util.find_spec('onnxruntime'):
            from .classifier import encode
            from .numpy_cnn import forward
            from .synth import person
            import onnxruntime as ort
            rows=(person('validation',5000).rows+person('validation',5001).rows)[:100]
            x,n=encode(rows)
            with np.load(ROOT/'models/classifier_numpy.npz') as w:
                expected=forward(w,x,n)[0]
            actual=ort.InferenceSession('models/classifier_numpy.onnx').run(None,dict(chars=x,numeric=n))[0]
            np.testing.assert_allclose(actual,expected,atol=1e-5,rtol=1e-5)
            parity=dict(examples=len(rows),max_abs_logit_difference=float(np.max(np.abs(actual-expected))),backend='NumPy / ONNX Runtime')
        else:
            env=os.environ.copy()
            env['PYTHONPATH']=str(ROOT)
            proc=subprocess.run([sys.executable,'scripts/check_native_ort.py'],env=env,capture_output=True,text=True)
            if proc.returncode: raise RuntimeError(proc.stderr[-2000:])
            parity=json.loads(Path('portable_parity.json').read_text())
    bench=evaluate()
    Path('gap_metrics.json').write_text(json.dumps(bench,indent=2))
    sample=json.loads(Path('examples/input.json').read_text())
    Path('examples/output.json').write_text(json.dumps(analyse_wealth_statement(**sample),indent=2))
    runner='pytest' if importlib.util.find_spec('pytest') else 'unittest'
    logs={}
    for file in sorted((ROOT/'tests').glob('test_*.py')):
        module = file.stem.removeprefix('test_')
        args=['-m','pytest','-q',f'tests/test_{module}.py'] if runner=='pytest' else ['-m','unittest',f'tests.test_{module}','-v']
        p=subprocess.run([sys.executable,*args],text=True,capture_output=True)
        logs[module]=p.stdout+p.stderr
        if p.returncode: raise RuntimeError(logs[module])
    Path('RESULTS.md').write_text(render(r,parity,bench,logs,torch_mode,runner))
    summary = dict(backend='PyTorch' if torch_mode else 'NumPy',cnn=r['cnn_summary'],public_rows=r['real']['rows'],transfer=r['transfer'],parity=parity,test_runner=runner,test_groups=list(logs), corpus={k:r['data_audit'][k]['rows'] for k in r['data_audit'] if isinstance(r['data_audit'][k],dict) and 'rows' in r['data_audit'][k]},
                   operational={k:{f:v[f] for f in ('rows','accepted','accepted_correct','review_count','review_groups','advisor_first_correct','advisor_top_two_correct')} for k,v in r['operational'].items()})
    Path('run_summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
