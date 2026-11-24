# M1: SAHARA's document reader

Reads every document a salaried person or a small business owner uploads, on the user's own device:

```
file ──► text        PDF text layer, or Tesseract OCR for photos and scans      frontend/lib/extract/readText.ts
     ──► whose?      refused if it's someone else's (CNIC, then name)            frontend/lib/docOwner.ts
     ──► M1a type    which of 16 kinds of document this is                       frontend/lib/extract/docType.ts
     ──► M1b fields  where each field is in the text (DistilBERT, int8 ONNX)     frontend/lib/extract/fields.ts + tagger.ts
     ──► checks      figures that don't add up are flagged, never changed        frontend/lib/extract/checks.ts
     ──► the user confirms every figure
```

Try it in the app: dashboard → **Try the document reader** (`/dashboard/reader`).

## The documents (16 types, 41 layouts)

| Document | Fields |
|---|---|
| Salary certificate | employer, NTN, period, gross, basic, medical allowance, tax deducted |
| Bank tax certificate | bank, profit, tax on profit (151), zakat |
| Bank statement (personal / business) | bank, account / IBAN, period, opening, closing balance |
| Withholding certificate (153) | withholding agent, agent NTN, section, gross amount, tax, period, date |
| Dividend / National Savings certificate | paid by, gross amount, tax (150 / 151), zakat, date, period |
| Tax payment receipt (CPR / PSID) | section (236K, 236C, 231B, ...), tax paid, date, CPR / PSID no., value taxed |
| Sales tax invoice | seller, seller NTN, STRN, buyer, buyer NTN, date, value excl. tax, sales tax, total |
| Electricity bill | company, reference no., bill month, bill amount, income tax (235) |
| Phone / internet bill | company, number / account, period, bill amount, advance tax (236) |
| Token tax receipt | excise office, vehicle no., date, income tax (234), total |
| Donation receipt | organisation, NTN, amount, date |
| Insurance / pension certificate | insurer / fund, policy no., premium or contribution, period |
| Last year's wealth statement | tax year, net assets |
| Rent agreement, property deed, other | no fields (kept as proof / "not a tax document") |

Labels are generic (`ISSUER` is the employer on a salary certificate and the seller on an invoice), so one model
learns all 13 kinds with fields: 24 fields, 49 BIO tags. `gen/registry.py` and `frontend/lib/extract/schema.ts`
say what each means on each document.

## Data (`build_data.py`, `gen/`)

```bash
pip install pytesseract pillow           # and the tesseract program
python build_data.py --ocr-train 2500 --ocr-test 320    # about 20 minutes (OCR)
```

| split | what |
|---|---|
| train | synthetic documents from 38 layouts + 2,500 of them printed to noisy images and read back by Tesseract (fields re-found with one-character tolerance, so misread values are still taught) |
| val | 26 layouts: 9 never in train + a share of documents from types without a val layout |
| val_ocr | 320 val documents through Tesseract (for choosing settings) |
| test_synthetic | **17 layouts never in train or val**: at least one per document type |
| test_ocr | 320 test documents through Tesseract; fields Tesseract destroyed are counted apart (`data/test_ocr_lost.json`) |

Every layout has its own random stream, so adding a layout never changes another layout's documents.

## M1a: document type (`train_doctype.py`, trained here)

TF-IDF of words (1-2-grams) and of character 2-5-grams inside words + logistic regression. Training documents are
augmented: lines dropped at random and boilerplate every document can carry added ("To whom it may concern",
"Certificate", dates, addresses), so the model has to use the words that really tell the kinds apart. C and whether
to train on the Tesseract copies are chosen on val + val_ocr (320 val documents through Tesseract), never on test:
chosen C = 64, with the Tesseract copies.

| | accuracy | macro-F1 |
|---|---|---|
| test_synthetic (unseen layouts) | **97.0%** | 0.969 |
| test_ocr (unseen layouts, through Tesseract) | **95.3%** | 0.951 |

How it got there (on the same test): 79% at first. It had learnt "looks like a certificate" instead of "says Jazz"
or "dividend". Then three more training layouts in other styles (a prose letter, a table, a certificate) for the
weak types, and the boilerplate augmentation.
Remaining mistakes: some dividend certificates read as bank profit certificates (both are profit with tax
deducted), some CPRs as token tax receipts. Below 60% confidence the app asks the user to pick the type.

Runs in the browser with no library (`public/models/m1a_doctype.json`, 3.9 MB). The export gives
scikit-learn's probabilities to within 3e-6 (checked in training and in `frontend/tests/extract.test.mjs`).

## M1b: fields (`train_extractor.py`, trained on Colab)

DistilBERT (`distilbert-base-cased`, 66M parameters), token classification.
- Tokens get B-/I-/O tags from the character spans via the tokenizer's offsets.
- Documents longer than 512 tokens are read in overlapping windows (stride 128).
- Training: 4 epochs, lr 5e-5, best epoch by token F1 on val.
- Reading back: neighbouring tokens with the same field join into one span, and the most confident span per field
  wins.
- Scored with `score.py`, the same comparison as the rules baseline.

```bash
python make_colab_zip.py        # -> sahara_m1.zip; open colab/M1b_train.ipynb on a T4 and run it (about 25 min)
# download sahara_m1b_model.zip, unzip here, then copy models/m1b to frontend/public/models/m1b
```

Checked before Colab:
- `python train_extractor.py --smoke` runs the whole script with a tiny local model: train, score, save, ONNX
  export. The int8 ONNX model agrees with PyTorch.
- Given the gold tags, the decoder gets 100% of fields back, so labels, windows and decoding are right.
- The browser reproduces the Python tokenizer's pieces, offsets and windows exactly (`frontend/tests/extract.test.mjs`).

## Baseline: the 60% app's hand-written rules (`evaluate_rules.mjs`, frozen in `baseline/`)

The rules read only three of the 16 document types; the other 13 had nothing.

| (3 types the rules read) | val | test_synthetic | test_ocr |
|---|---|---|---|
| amount fields correct | 88.6% | 53.3% | 51.5% |
| documents with every amount right | 66.7% | 50.0% | 43.3% |

M1b results go here after the Colab run (`results/m1b_eval.json`).
