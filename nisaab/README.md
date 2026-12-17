# Nisaab

Nisaab helps a Pakistani salaried individual or sole proprietor prepare a normal TY2027 wealth reconciliation. It runs locally on a CPU. Give it one owner's bank transactions, independently stated opening and closing wealth, and supporting documents encoded as JSON. It returns a ledger, the unexplained difference, withholding evidence, review findings and possible explanations. It also identifies gaps in the bank records.

## Run the demo

Use Python 3.11 or later. In the extracted project folder, install the package and run the supplied example.

```bash
python -m pip install .
python -m nisaab analyse examples/input.json
```

A wheel can also be installed into an application environment with `python -m pip install path/to/nisaab_wealth-0.3.0-py3-none-any.whl`. The inference wheel carries the trained model, review policy and rule data. Keep the source archive for examples, training data, reproduction commands and tests.

The example records a salary and a cash withdrawal. The bank balance reconciles, but the cash count leaves a wealth difference. A cash-diary reference supports a possible expense for that amount. Nisaab shows what confirming it would change and keeps the original figures visible. Removing the supporting reference leaves a question for the filer.

For CSV exports, provide an explicit column mapping and the two bank balances. The example below creates a single statement object for the `statements` array.

```bash
python -m nisaab import-csv examples/bank_export.csv --mapping examples/bank_mapping.json --account A --opening 10000 --closing 58000
```

Analysis accepts an interim closing date and marks its output accordingly. Provide the actual year-to-date balances and certificate periods for an interim run. Use the same cutoff for every account and register.

## What the application receives

|Output|Use|
|---|---|
|Ledger|Trace each classification to a posting, inspect suggested categories, review ambiguity and pair transfers between the same owner's accounts.|
|Reconciliation|Compare independent opening and closing net wealth with recorded changes. Look up posting IDs and evidence IDs for each signed line.|
|Withholding|See the documented adjustable amount, provisional amounts, separate tax regimes, and deductions or reversals requiring review.|
|Risk|Inspect the reason for each preparation check and its supporting records.|
|Gap explanations|Compare evidence-backed hypotheses and their residuals. An incomplete statement directs the user back to the bank evidence.|
|Bank coverage and period|Check missing statement movements or running-balance discrepancies and distinguish interim figures from the year-end reporting date.|

For integration use `from nisaab import analyse_wealth_statement`. Pass the three keys in examples/input.json as keyword arguments. See api_contract.md for the request and response, and LEGAL.md for the official sources, case-specific facts and evidence required before a deduction enters the documented total. The package prepares information for review. Filing in IRIS and verifying originals remain separate steps.

## Reproduce the evaluation

Run these commands in the source folder. Training writes checkpoints and reports to that folder. Use a fresh extraction to retain an earlier run.

```bash
python -m pip install -e ".[training]"
python -m nisaab.run_all
python -m nisaab.eval_real data/real/test_real.jsonl
python -m pytest -q
```

The experiment compares a phrase baseline, character TF-IDF logistic regression and a character CNN trained from random initialization. Short bank narrations contain abbreviated words, payment rails and references. Character filters can learn useful word fragments while keeping the deployed model small. The ONNX model produces logits from character IDs and five numeric features. The enclosing application supplies normalization, direction checks, model-review policy and evidence handling. Browser integration and latency measurement require a separate implementation.

RESULTS.md and metrics.json identify the actual backend, tests, export checks, class-level scores, errors, and how many classifications required human review. The public corpus contains selected examples from manuals and exhibits. Recognition of these examples does not establish accuracy for a new filer’s full accounts. The recorded portable run used the NumPy implementation. PyTorch training, a native PyTorch checkpoint and PyTorch-to-ONNX parity require a run with those dependencies installed. Use the executed report when describing outcomes to a reviewer.

## Reviewing repeated bank descriptions

Open `review_queue` in the analysis response to see pending postings grouped by account, direction and description. Each row shows two TF-IDF suggestions and a fingerprint. A reviewer can confirm an individual posting against a payslip, invoice or other evidence. If the bank export changes later, Nisaab detects the stale confirmation. See the worked confirmation in api_contract.md.

After installing the wheel, run `python examples/review_demo.py` from the extracted project folder. It demonstrates two ambiguous credits and one confirmation supported by a synthetic payslip.
