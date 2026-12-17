"""
SAHARA document reader on a Modal GPU: Qwen3-VL-8B-Instruct reads the page image(s) and returns the
document type and our fields as JSON. Nothing is stored: no request logging, and images live only in memory.

Deploy (from this folder, after `pip install modal` and `python -m modal setup`):
    modal secret create sahara-reader READER_TOKEN=<pick a long random string>
    modal deploy modal_app.py

It prints a URL like https://<you>--sahara-reader-reader-web.modal.run. POST to <URL>/fields with the header
`Authorization: Bearer <READER_TOKEN>` and JSON:
    {"images": ["<base64 png/jpg>", ...],   # 1-3 pages
     "text": "<text layer of a digital PDF, optional>",
     "doc_type": "<optional: the type the user chose; only that type's fields are read>"}
Returns {"doc_type", "doc_type_confidence", "fields": {LABEL: {"value", "printed_label"}}, "dropped": {LABEL: reason},
"model", "seconds"}.
"""
import base64
import io
import json
import os
import re
import threading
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

# On every type: who the document is for, so the app can refuse someone else's documents.
HOLDER_FIELDS = {"HOLDER": "name of the person the document is issued to or for (employee, account holder, consumer, "
                           "taxpayer, donor), not the company issuing it",
                 "HOLDER_CNIC": "that person's CNIC number, if printed"}

# What each type is, so similar-looking tax documents are told apart.
TYPES = {
    "salary_certificate": "salary certificate or pay slip from an employer",
    "bank_tax_certificate": "certificate from a bank about profit paid on deposits and the tax / zakat deducted from it",
    "bank_statement": "account statement from a bank listing transactions and balances",
    "wht_certificate": "certificate of collection or deduction of tax issued BY a company, bank or telecom TO the taxpayer "
                       "(the Part VII / rule 42 certificate format), for tax collected on something other than bank profit",
    "dividend_certificate": "dividend or mutual-fund profit certificate",
    "tax_payment_receipt": "CPR / PSID / challan showing tax the taxpayer PAID to FBR through a bank",
    "invoice": "sales invoice or POS receipt from a seller",
    "electricity_bill": "electricity bill",
    "phone_bill": "mobile, landline or internet bill",
    "token_tax_receipt": "motor vehicle token tax receipt",
    "donation_receipt": "receipt for a donation to a charity or trust",
    "insurance_certificate": "insurance premium receipt or pension (VPS) contribution certificate",
    "wealth_statement": "wealth statement",
}

PROMPT = """You read Pakistani financial documents for a tax assistant. Look at the document and reply with JSON only.

1. Decide which type it is:
{types}
   or "other" if none fits.
2. For that type only, extract these fields:
{fields}

Rules:
- Copy each value exactly as printed (same digits, commas, dates and spelling). Do not calculate, convert or reformat.
- If a field is not printed on the document, or is blank, "-", unreadable, blacked out or masked, use null. Never guess.
- Never return a printed label or heading (like "Account Number" or "NTN/STN") as a value.
- For amounts, give only the number (no "Rs", "PKR" or "/-"). If an amount is crossed out and another is printed
  next to it, use the one that is not crossed out.
- For a bill, AMOUNT is the amount payable within the due date, not the amount after the due date.
- TAX means INCOME tax only: income tax, advance (income) tax, withholding tax or tax deducted under a section of the
  Income Tax Ordinance. It is NEVER sales tax, GST, FED, excise duty, motor vehicle tax, TV fee, a late-payment
  surcharge, Zakat, or "total deductions". If the document has no income tax figure, TAX is null.
- SECTION is only the section number, like "149", "151" or "236A".
- Do not take a phone number, helpline or a different code as a reference number.
- For every value, also give the label printed next to it on the document, word for word.

Reply exactly in this form:
{{"doc_type": "<type>", "confidence": <0 to 1>,
  "fields": {{"<LABEL>": {{"value": "<value or null>", "printed_label": "<label next to it>"}}, ...}}}}"""

AMOUNTS = {"GROSS", "BASIC", "MEDICAL", "TAX", "PROFIT", "ZAKAT", "OPENING", "CLOSING", "AMOUNT", "VALUE_EXCL",
           "SALES_TAX", "TOTAL", "NET_ASSETS"}
NEEDS_DIGITS = AMOUNTS | {"ISSUER_NTN", "BUYER_NTN", "STRN", "ACCOUNT", "REF", "SECTION", "DATE", "TAX_YEAR", "HOLDER_CNIC"}
INCOME_TAX = re.compile(r"income|advance|i\.?\s*tax|wht|withholding|w\.h\.t|u/s|under section|sec\.|tax deducted|deduction of tax", re.I)
NOT_INCOME_TAX = re.compile(r"sales|gst|g\.s\.t|fed|excise|vehicle|surcharge|total deduction|zakat|duty|tv fee|stax", re.I)


def check_extracted_value(label: str, value: str, printed: str) -> tuple[str | None, str | None]:
    """Code-level guard on top of the prompt. Returns (value, reason it was dropped)."""
    if label in NEEDS_DIGITS and not re.search(r"\d", value):
        return None, "no digits"
    if label == "TAX" and printed and NOT_INCOME_TAX.search(printed) and not INCOME_TAX.search(printed):
        return None, f"label {printed!r} is a different tax or charge, not income tax"
    if label == "SECTION":
        m = re.search(r"\b(\d{2,3}[A-Z]{0,2})\b", value)
        if not m:
            return None, "no section number"
        value = m.group(1)
    return value, None


CLASSIFY_PROMPT = """You sort Pakistani bank-statement postings into categories for a wealth reconciliation.
Each posting has an id, the bank's narration, a direction ("in" = money into the account, "out" = money out) and an
amount in PKR. Common abbreviations: IBFT / IBG / FT / RAAST = interbank or account transfer, 1LINK = ATM network,
POS = card purchase, CHQ / CLG = cheque / clearing, WHT = withholding tax, PLS = profit and loss sharing account.

Categories for money IN:
{cats_in}
Categories for money OUT:
{cats_out}

Rules:
- Use only a category listed for the posting's direction.
- Judge only from the narration and amount. If the purpose is not clear from them, use other_in / other_out with a
  low confidence rather than guessing.
- confidence is your probability (0 to 1) that the category is right. Be honest; most transfers to a named person
  are uncertain.
- alternative is your second most likely category.

Postings:
{items}

Reply with JSON only, one result per posting, in the same order:
{{"results": [{{"id": "<id>", "category": "<category>", "alternative": "<category>", "confidence": <0 to 1>}}, ...]}}"""


def _field_list() -> str:
    out = []
    for t, fs in FIELDS.items():
        out.append(f"  {t}: " + "; ".join(f"{k} = {v}" for k, v in fs.items()))
    out.append("  and for every type: " + "; ".join(f"{k} = {v}" for k, v in HOLDER_FIELDS.items()))
    return "\n".join(out)


def _json_from(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return {}
    block = m.group(0)
    for attempt in (block, re.sub(r",\s*([}\]])", r"\1", block)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    return {}


@app.cls(gpu=GPU, volumes={"/root/.cache/huggingface": weights}, scaledown_window=300, timeout=900, max_containers=1,
         secrets=[modal.Secret.from_name("sahara-reader")])
class Reader:
    @modal.enter()
    def load(self):
        from vllm import LLM, SamplingParams
        self.llm = LLM(model=MODEL, max_model_len=12288, gpu_memory_utilization=0.92,
                       limit_mm_per_prompt={"image": 3}, mm_processor_kwargs={"max_pixels": 1600 * 1600})
        self.params = SamplingParams(temperature=0.0, max_tokens=700)
        # vLLM's offline engine runs one generation at a time. A request the caller gave up on keeps generating in
        # its thread; a second request calling the engine meanwhile locked the container up for good (4 Dec 2026:
        # /classify calls queued and never finished, and the document reader with them). So every call waits its turn.
        self.lock = threading.Lock()
        self.prompt = PROMPT.format(types="\n".join(f"   - {k}: {v}" for k, v in TYPES.items()), fields=_field_list())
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

        @api.post("/classify")
        def classify(body: dict, authorization: str | None = Header(default=None)):
            check(authorization)
            return self._classify(body)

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
        forced = body.get("doc_type")
        if forced in FIELDS:  # the user corrected the type in the app: read only that type's fields
            prompt += (f"\n\nThe user says this document is a {forced} ({TYPES[forced]}). Use doc_type \"{forced}\" "
                       f"and extract only its fields. Also add \"matches_expected\": true if the document really is "
                       f"this kind of document, false if it is clearly something else, and \"looks_like\": the type "
                       f"from the list it actually is.")
        if body.get("text"):
            prompt += "\n\nThe document's own text layer (exact characters, use it to read values precisely):\n" + body["text"][:20000]
        content.append({"type": "text", "text": prompt})
        with self.lock:
            out = self.llm.chat([{"role": "user", "content": content}], self.params)[0].outputs[0].text
        parsed = _json_from(out)
        doc_type = forced if forced in FIELDS else (parsed.get("doc_type") if parsed.get("doc_type") in FIELDS else "other")
        allowed = {**FIELDS.get(doc_type, {}), **HOLDER_FIELDS}
        fields, dropped = {}, {}
        for k, v in (parsed.get("fields") or {}).items():
            if k not in allowed:
                continue
            if isinstance(v, dict):
                value, printed = v.get("value"), str(v.get("printed_label") or "").strip()
            else:
                value, printed = v, ""
            if value in (None, "", "null"):
                continue
            value, why = check_extracted_value(k, str(value).strip(), printed)
            if value is None:
                dropped[k] = why
                continue
            fields[k] = {"value": value, "printed_label": printed}
        looks_like = parsed.get("looks_like") if parsed.get("looks_like") in FIELDS else None
        matches = parsed.get("matches_expected") if forced in FIELDS else None
        if forced in FIELDS and looks_like and looks_like != forced and matches is None:
            matches = False
        return {"doc_type": doc_type, "doc_type_confidence": parsed.get("confidence"), "fields": fields,
                "matches_expected": matches if isinstance(matches, bool) else None, "looks_like": looks_like,
                "dropped": dropped, "model": MODEL, "seconds": round(time.time() - t0, 2),
                "raw": out if not parsed.get("fields") else None}

    def _classify(self, body: dict) -> dict:
        """Categories for bank-statement postings (used by Nisaab). Text only; at most 60 postings per call."""
        from vllm import SamplingParams
        t0 = time.time()
        items, cats = body.get("items") or [], body.get("categories") or {}
        if not 1 <= len(items) <= 60 or not cats.get("in") or not cats.get("out"):
            return {"error": "send 1 to 60 items and categories for 'in' and 'out'"}
        fmt = lambda d: "\n".join(f"  - {k}: {v}" for k, v in d.items())
        lines = "\n".join(json.dumps({"id": str(i.get("id")), "narration": str(i.get("narration", ""))[:300],
                                      "direction": i.get("direction"), "amount": i.get("amount")}) for i in items)
        prompt = CLASSIFY_PROMPT.format(cats_in=fmt(cats["in"]), cats_out=fmt(cats["out"]), items=lines)
        params = SamplingParams(temperature=0.0, max_tokens=60 * len(items) + 200)
        with self.lock:
            out = self.llm.chat([{"role": "user", "content": [{"type": "text", "text": prompt}]}], params)[0].outputs[0].text
        parsed = _json_from(out)
        results = []
        wanted = {str(i.get("id")): i.get("direction") for i in items}
        for r in parsed.get("results") or []:
            rid = str(r.get("id"))
            allowed = cats.get(wanted.get(rid)) or {}
            if rid in wanted and r.get("category") in allowed:
                results.append({"id": rid, "category": r["category"],
                                "alternative": r.get("alternative") if r.get("alternative") in allowed else None,
                                "confidence": r.get("confidence")})
        return {"results": results, "model": MODEL, "seconds": round(time.time() - t0, 2),
                "raw": out if not results else None}
