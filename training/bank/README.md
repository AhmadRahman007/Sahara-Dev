# M2: bank statement line classifier

Reads each line of an uploaded bank statement and decides what it is (salary, bank profit, tax deducted on
profit, zakat, electricity bill, ...; 18 kinds, listed in `build_data.py`), so SAHARA can fill the return
from the statement instead of asking the user for every figure.

## Data

```bash
python build_data.py        # data/train.jsonl, val.jsonl, test_synthetic.jsonl
python test_handwritten.py  # data/test_handwritten.jsonl (never used for training)
```

| split | lines | template families |
|---|---|---|
| train | 8,838 | 150 |
| val | 2,151 | 36 (not in train) |
| test_synthetic | 2,130 | 36 (not in train or val) |
| test_handwritten | 86 (+ real lines added later) | written separately |

Each line is `{"text", "dir", "label", "family"}`. `dir` is CR (money in) or DR (money out).

## Models (to do)

1. `train_baseline.py`: TF-IDF (word and character n-grams) + logistic regression. Report accuracy and
   macro-F1 on val, test_synthetic and test_handwritten, plus a confusion matrix, saved to `results/`.
2. `train_minilm.py`: fine-tuned MiniLM sentence classifier, the same report, compared against the baseline.

Results go in this README when they exist.
