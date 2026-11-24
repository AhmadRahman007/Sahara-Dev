"""
Documents printed to an image (slightly rotated, blurred and noisy, like a phone photo or a scan) and read back with
Tesseract, the way a photo of a certificate reaches the model in the app. Then every field is found again in what
Tesseract returned.

Used by build_data.py (--ocr-train, --ocr-test). Needs the tesseract program and `pip install pytesseract pillow`.

Test copies (fuzzy=False): a field must come back exactly (amounts digit for digit). A field Tesseract misread
too badly is dropped and counted in data/test_ocr_lost.json: no reader can get it right, so it is reported apart
rather than counted as a model error.

Training copies (fuzzy=True): a misread value is still labelled where it is (one digit or letter off), so the model
learns to pick it up; the user corrects it on the board. Documents with a field that can't be found at all are
dropped (drop_if_lost), so no field is ever taught as "not a field".
"""
from __future__ import annotations

import difflib
import json
import os
import random
import re
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
TEXT_LABELS = {"ISSUER", "BUYER", "PERIOD", "DATE", "SECTION", "TAX_YEAR"}


def render(text: str, r: random.Random) -> Image.Image:
    fonts = [f for f in FONTS if Path(f).exists()]
    mono = r.random() < 0.7
    font = ImageFont.truetype(r.choice(fonts[:2] if mono else fonts), r.choice([18, 20, 22]))
    lines = []
    for line in text.split("\n"):  # wrap long paragraphs the way a page would
        while len(line) > 90:
            cut = line.rfind(" ", 0, 90)
            cut = cut if cut > 0 else 90
            lines.append(line[:cut])
            line = line[cut:].lstrip()
        lines.append(line)
    w = 40 + 13 * max(1, max(len(l) for l in lines))
    h = 60 + 30 * len(lines)
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((20, 30 + 30 * i), line, fill=r.randint(0, 60), font=font)
    img = img.rotate(r.uniform(-1.2, 1.2), expand=True, fillcolor=255)
    if r.random() < 0.7:
        img = img.filter(ImageFilter.GaussianBlur(r.uniform(0.3, 1.0)))
    px = img.load()
    for _ in range(int(img.width * img.height * r.uniform(0, 0.004))):
        px[r.randrange(img.width), r.randrange(img.height)] = r.randint(0, 120)
    return img


def _digits(s: str) -> str:
    return re.sub(r"[^0-9]", "", re.sub(r"\.00$", "", s))


def _free(a, b, used):
    return all(b <= x or a >= y for x, y in used)


def find_again(ocr: str, value: str, label: str, used, fuzzy: bool):
    """Where the value is in the OCR text. Amounts and numbers match digit by digit (separators free)."""
    if label not in TEXT_LABELS:
        ds = _digits(value)
        if not ds:
            return None
        pat = r"(?<![0-9])" + r"[,.\s]?".join(map(re.escape, ds)) + r"(?:\.00)?(?![0-9])"
        if not re.search(r"[A-Za-z]", value):
            for m in re.finditer(pat, ocr):
                if _free(m.start(), m.end(), used):
                    return m.start(), m.end()
        else:  # account / IBAN / CPR / reference: letters and digits, spacing free
            core = r"\s?".join(map(re.escape, re.sub(r"\s", "", value)))
            for m in re.finditer(core, ocr, flags=re.I):
                if _free(m.start(), m.end(), used):
                    return m.start(), m.end()
        if fuzzy:  # a number one digit off
            for m in re.finditer(r"[0-9][0-9,.\s]*[0-9]|[0-9]", ocr):
                got = _digits(m.group())
                if abs(len(got) - len(ds)) <= 1 and _free(m.start(), m.end(), used):
                    if difflib.SequenceMatcher(None, got, ds).ratio() >= 1 - 1.2 / max(len(ds), 1) and len(ds) >= 3:
                        s, e = m.start(), m.end()
                        while e > s and not ocr[e - 1].isdigit():
                            e -= 1
                        return s, e
        return None
    pat = r"\s+".join(re.escape(w) for w in value.split())
    for m in re.finditer(pat, ocr, flags=re.I):
        if _free(m.start(), m.end(), used):
            return m.start(), m.end()
    if fuzzy and len(value) >= 6:  # a few letters off: best window on any line
        best, where = 0.0, None
        n = len(value)
        for lm in re.finditer(r"[^\n]+", ocr):
            line = lm.group()
            for i in range(0, max(1, len(line) - n + 3)):
                for k in (n - 1, n, n + 1):
                    w = line[i:i + k]
                    if len(w) < n - 1:
                        continue
                    sc = difflib.SequenceMatcher(None, w.lower(), value.lower()).ratio()
                    if sc > best:
                        best, where = sc, (lm.start() + i, lm.start() + i + len(w))
        if where and best >= 0.85 and _free(*where, used):
            s, e = where
            while s < e and ocr[s].isspace():
                s += 1
            while e > s and ocr[e - 1].isspace():
                e -= 1
            return s, e
    return None


def _one(job):
    import pytesseract

    row, seed, fuzzy = job
    r = random.Random(seed)
    ocr = pytesseract.image_to_string(render(row["text"], r), config="--psm 6")
    spans, used, lost = [], [], []
    for s in sorted(row["spans"], key=lambda s: s["start"]):
        value = row["text"][s["start"]:s["end"]]
        hit = find_again(ocr, value, s["label"], used, fuzzy)
        if hit:
            used.append(hit)
            spans.append({"start": hit[0], "end": hit[1], "label": s["label"]})
        else:
            lost.append(s["label"])
    return {**row, "id": row["id"] + "-ocr", "text": ocr, "spans": spans, "source": "tesseract"}, lost


def ocr_documents(rows, seed=5, fuzzy=False, drop_if_lost=False, lost_report: Path | None = None):
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    jobs = [(row, seed * 100003 + i, fuzzy) for i, row in enumerate(rows)]
    out, lost_count, dropped = [], {}, 0
    with Pool(os.cpu_count() or 2) as pool:
        for i, (row, lost) in enumerate(pool.imap(_one, jobs, chunksize=4)):
            for l in lost:
                lost_count[l] = lost_count.get(l, 0) + 1
            if lost and drop_if_lost:
                dropped += 1
            else:
                out.append(row)
            if (i + 1) % 250 == 0:
                print(f"  OCR {i + 1}/{len(rows)}", flush=True)
    total = sum(len(x["spans"]) for x in rows)
    print(f"  OCR done: {len(out)} kept, {dropped} dropped; {sum(lost_count.values())} of {total} fields not found: {lost_count}")
    if lost_report:
        lost_report.write_text(json.dumps({"fields_total": total, "lost_in_ocr": lost_count}, indent=2))
    return out
