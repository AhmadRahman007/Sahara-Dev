# M1: document field extractor

Reads the text of an uploaded salary certificate, bank tax certificate or bank statement and marks where each
field is: employer, NTN, period, gross salary, basic, medical allowance, tax deducted; bank, profit, tax on profit,
zakat; account, opening and closing balance.

```
upload ──► text (PDF text layer, or Tesseract OCR for photos and scans; already in the app: readText.ts)
       ──► M1 marks the fields
       ──► checks (basic ≤ gross, tax < gross, NTN has 7 digits, period is July 2025 to June 2026)
       ──► board, every value tagged with the document it came from
```

It replaces the hand-written rules in `frontend/lib/intake/extract/parsers.ts`, which are the baseline.

## Data

```bash
pip install pytesseract pillow          # and the tesseract program, for the OCR test
python build_data.py --ocr 160
node evaluate_rules.mjs                 # the baseline: today's rules on the same documents
```

| split | documents | layouts |
|---|---|---|
| train | 6,600 | 10 layouts |
| val | 660 | 3 layouts not in train (labels and values on separate lines, ...) |
| test_synthetic | 880 | 4 layouts in neither (prose certificate, monthly + annual columns, several accounts with a total row, closing balance only as the last running balance) |
| test_ocr | 160 | test documents printed to a noisy, slightly rotated image and read back by Tesseract |
| test_real | to come | real certificates and statements from the team, with personal details removed |

Each line: `{"id", "doc_type", "layout", "text", "spans": [{"start", "end", "label"}]}`, with character offsets.

## Baseline: today's rules

| | val | test_synthetic | test_ocr |
|---|---|---|---|
| amount fields correct | 88.6% | 54.4% | 51.8% |
| documents with every amount right | 66.7% | 50.0% | 40.0% |

The rules get 0% of profit and tax on profit when a certificate lists several accounts with a total row.
After OCR, 224 of 853 fields were misread too badly to find in the text (`data/test_ocr_lost.json`); no
extractor can get those right, so they are left out of both scores.

## The model (Ahmed): `train_extractor.py`

Token classification with DistilBERT (`distilbert-base-cased`), BIO tags (`B-GROSS`, `I-GROSS`, ..., `O`).

1. Tokenise each document with a fast tokenizer and `return_offsets_mapping=True`. A token gets `B-X` if it starts
   inside a span labelled X, `I-X` if it continues one, otherwise `O`. Special tokens get -100.
2. Documents longer than 512 tokens: `return_overflowing_tokens=True, stride=128`, so every part is seen.
3. Train with `Trainer`: 3–4 epochs, learning rate 5e-5, batch 16. Pick the epoch on val.
4. Decode: join B/I tokens back into character spans with the offsets. If a field is marked more than once,
   keep the most confident span.
5. Write `results/pred_<split>.jsonl` as `{"id", "fields": {"GROSS": "2,450,000", ...}}` and score it with
   `score.py`, which compares exactly the way the rules were scored. Report val, test_synthetic and test_ocr.
6. Export to ONNX for the app.

Train on Colab (T4): about 15 minutes.
