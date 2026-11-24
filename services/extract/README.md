# SAHARA document reader service (M1b on a server)

Reads the fields (gross salary, tax deducted, NTN, bill month, ...) from a document's text with the fine-tuned
DistilBERT field tagger at full accuracy (fp32 ONNX on onnxruntime: no PyTorch needed).

```
browser: file → text (PDF text / OCR) → is it yours? → document type (M1a)
                                     │
                                     └─ text only ─► this service: fields ─► back to the browser → checks → you confirm
```

- The file never leaves the browser; only the text it extracted is sent.
- The service keeps nothing: no database, no cache, and the request log is switched off. Errors are reported
  without the text.
- It reads exactly as the model was scored in training: same tokenizer, 512-token windows with stride 128, same
  decoding. `test_reader.py` checks the fields are identical to `training/documents/train_extractor.py` (200 test
  documents, 0 differences).

## Run

```bash
cd services/extract
pip install -r requirements.txt
# the model from the Colab run: training/documents/models/m1b/{onnx/model.onnx, config.json, tokenizer.json, tokenizer_config.json, labels.json}
M1B_MODEL_DIR=../../training/documents/models/m1b uvicorn app:app --port 8001
```

On Windows (PowerShell): `$env:M1B_MODEL_DIR="..\..\training\documents\models\m1b"; uvicorn app:app --port 8001`

The app finds it at `NEXT_PUBLIC_READER_URL` (default `http://localhost:8001`). Allowed origins: `ALLOWED_ORIGINS`
(default `http://localhost:3000`).

## API

- `POST /fields {"text": "..."}` returns `{"fields": {"GROSS": {"value", "confidence", "start", "end"}, ...},
  "spans": [...], "ms": 40}`. 422 for empty or over-long text (200,000 characters).
- `GET /health` returns `{"ok": true, "model": "m1b"}`.

## Before it is public

It has no sign-in check yet: run it on localhost for the demo. Before deploying, require the user's Supabase access
token on `/fields` and rate-limit it.
