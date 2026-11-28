"""
SAHARA document reader on a Modal GPU: Qwen3-VL-8B-Instruct reads the page image(s) and returns the
document type and our fields as JSON. Nothing is stored: no request logging, and images live only in memory.

Deploy (from this folder, after `pip install modal` and `python -m modal setup`):
    modal secret create sahara-reader READER_TOKEN=<pick a long random string>
    modal deploy modal_app.py

It prints a URL like https://<you>--sahara-reader-reader-web.modal.run. POST to <URL>/fields with the header
`Authorization: Bearer <READER_TOKEN>` and JSON:
    {"images": ["<base64 png/jpg>", ...],   # 1-3 pages
     "text": "<text layer of a digital PDF, optional>"}
Returns {"doc_type", "doc_type_confidence", "fields": {LABEL: {"value": str}}, "model", "seconds"}.
"""
import base64
import io
import json
import os
import re
import time

import modal

MODEL = "Qwen/Qwen3-VL-8B-Instruct"
GPU = ["L40S", "A100-40GB"]  # 48 / 40 GB. 24 GB cards (L4, A10G) ran out of memory at start-up: 8B weights (~17 GB) + vision encoder + KV cache

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("vllm==0.11.0", "transformers==4.57.1", "pillow", "fastapi[standard]")
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "0"})
)
weights = modal.Volume.from_name("sahara-hf-cache", create_if_missing=True)
app = modal.App("sahara-reader", image=image)

# The fields SAHARA reads, per document type (same as training/documents/gen/registry.py).
FIELDS = {
    "salary_certificate": {"ISSUER": "employer", "ISSUER_NTN": "employer NTN", "PERIOD": "period",
                           "GROSS": "gross salary", "BASIC": "basic salary", "MEDICAL": "medical allowance",
                           "TAX": "income tax deducted"},
    "bank_tax_certificate": {"ISSUER": "bank", "PROFIT": "profit paid", "TAX": "tax deducted on profit",
                             "ZAKAT": "zakat deducted"},
    "bank_statement": {"ISSUER": "bank", "ACCOUNT": "account number / IBAN", "PERIOD": "statement period",
                       "OPENING": "opening balance", "CLOSING": "closing balance"},
    "wht_certificate": {"ISSUER": "withholding agent", "ISSUER_NTN": "agent's NTN", "SECTION": "section of law",
                        "AMOUNT": "gross amount", "TAX": "tax deducted", "PERIOD": "period", "DATE": "payment date"},
    "dividend_certificate": {"ISSUER": "paid by", "AMOUNT": "gross dividend / profit", "TAX": "tax deducted",
                             "ZAKAT": "zakat", "DATE": "payment date", "PERIOD": "period"},
    "tax_payment_receipt": {"SECTION": "section of law", "TAX": "tax paid", "DATE": "payment date",
                            "REF": "CPR / PSID number", "AMOUNT": "value on which tax was paid"},
    "invoice": {"ISSUER": "seller", "ISSUER_NTN": "seller NTN", "STRN": "seller sales tax registration no.",
                "BUYER": "buyer", "BUYER_NTN": "buyer NTN", "DATE": "invoice date",
                "VALUE_EXCL": "value excluding sales tax", "SALES_TAX": "sales tax", "TOTAL": "total"},
    "electricity_bill": {"ISSUER": "electricity company", "REF": "reference number", "PERIOD": "bill month",
                         "AMOUNT": "amount payable within due date", "TAX": "income tax"},
    "phone_bill": {"ISSUER": "telecom company", "REF": "phone number / account", "PERIOD": "bill period",
                   "AMOUNT": "bill amount payable", "TAX": "advance income tax"},
    "token_tax_receipt": {"ISSUER": "excise office", "REF": "vehicle registration number", "DATE": "payment date",
                          "TAX": "income tax u/s 234", "AMOUNT": "total paid"},
    "donation_receipt": {"ISSUER": "organisation", "ISSUER_NTN": "organisation NTN", "AMOUNT": "donation amount",
                         "DATE": "date", "PERIOD": "period"},
    "insurance_certificate": {"ISSUER": "insurer / fund", "REF": "policy number",
                              "AMOUNT": "premium / contribution paid", "PERIOD": "period", "DATE": "date"},
    "wealth_statement": {"TAX_YEAR": "tax year", "NET_ASSETS": "net assets"},
}

PROMPT = """You read Pakistani financial documents for a tax assistant. Look at the document and reply with JSON only.

1. Decide which type it is, from this list: {types}, or "other" if none fits.
2. For that type only, extract these fields:
{fields}

Rules:
- Copy each value exactly as printed (same digits, commas, dates and spelling). Do not calculate, convert or reformat.
- If a field is not printed on the document, or is unreadable, blacked out or masked, use null. Never guess.
- For amounts, give only the number (no "Rs", "PKR" or "/-"). For a bill, AMOUNT is the amount payable within the
  due date, not the amount after the due date.
- Do not take a phone number, helpline or a different code as a reference number.

Reply exactly in this form:
{{"doc_type": "<type>", "confidence": <0 to 1>, "fields": {{"<LABEL>": "<value or null>", ...}}}}"""


def _field_list() -> str:
    out = []
    for t, fs in FIELDS.items():
        out.append(f"  {t}: " + "; ".join(f"{k} = {v}" for k, v in fs.items()))
    return "\n".join(out)


def _json_from(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    m = re.search(r"\{.*\}", text, flags=re.S)
    return json.loads(m.group(0)) if m else {}


@app.cls(gpu=GPU, volumes={"/root/.cache/huggingface": weights}, scaledown_window=300, timeout=900, max_containers=1,
         secrets=[modal.Secret.from_name("sahara-reader")])
class Reader:
    @modal.enter()
    def load(self):
        from vllm import LLM, SamplingParams
        self.llm = LLM(model=MODEL, max_model_len=12288, gpu_memory_utilization=0.92,
                       limit_mm_per_prompt={"image": 3}, mm_processor_kwargs={"max_pixels": 1600 * 1600})
        self.params = SamplingParams(temperature=0.0, max_tokens=700)
        self.prompt = PROMPT.format(types=", ".join(FIELDS), fields=_field_list())
        weights.commit()

    @modal.asgi_app()
    def web(self):
        from fastapi import FastAPI, Header, HTTPException

        api = FastAPI(title="SAHARA document reader")
        token = os.environ["READER_TOKEN"]

        def check(authorization: str | None):
            if authorization != f"Bearer {token}":
                raise HTTPException(status_code=401, detail="missing or wrong token")

        @api.get("/health")
        def health(authorization: str | None = Header(default=None)):
            check(authorization)
            return {"ok": True, "model": MODEL}

        @api.post("/fields")
        def fields(body: dict, authorization: str | None = Header(default=None)):
            check(authorization)
            return self._fields(body)

        return api

    def _fields(self, body: dict) -> dict:
        from PIL import Image
        t0 = time.time()
        images = body.get("images") or []
        if not 1 <= len(images) <= 3:
            return {"error": "send 1 to 3 page images"}
        content = []
        for b64 in images:
            img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}})
        prompt = self.prompt
        if body.get("text"):
            prompt += "\n\nThe document's own text layer (exact characters, use it to read values precisely):\n" + body["text"][:20000]
        content.append({"type": "text", "text": prompt})
        out = self.llm.chat([{"role": "user", "content": content}], self.params)[0].outputs[0].text
        try:
            parsed = _json_from(out)
        except json.JSONDecodeError:
            parsed = {}
        doc_type = parsed.get("doc_type") if parsed.get("doc_type") in FIELDS else "other"
        allowed = FIELDS.get(doc_type, {})
        fields = {}
        for k, v in (parsed.get("fields") or {}).items():
            if k in allowed and v not in (None, "", "null"):
                fields[k] = {"value": str(v).strip()}
        return {"doc_type": doc_type, "doc_type_confidence": parsed.get("confidence"), "fields": fields,
                "model": MODEL, "seconds": round(time.time() - t0, 2), "raw": out if not parsed else None}
