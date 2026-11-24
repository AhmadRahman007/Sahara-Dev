"""
The OCR test set: test documents printed to an image (slightly rotated, blurred and noisy, like a phone photo or a
scan), read back with Tesseract, and the fields found again in what Tesseract returned.

Called by `python build_data.py --ocr 150`. Needs the tesseract program (`apt install tesseract-ocr`) and
`pip install pytesseract pillow`.

A field Tesseract misread so badly it can't be found in the text any more is dropped from that document and
counted in data/test_ocr_lost.json: no extractor can get it right, so it's reported separately rather than
counted as a model error.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"]


def render(text: str, r: random.Random) -> Image.Image:
    font = ImageFont.truetype(r.choice([f for f in FONTS if Path(f).exists()]), r.choice([18, 20, 22]))
    lines = []
    for line in text.split("\n"):  # wrap long paragraphs the way a page would
        while len(line) > 90:
            cut = line.rfind(" ", 0, 90)
            cut = cut if cut > 0 else 90
            lines.append(line[:cut])
            line = line[cut:].lstrip()
        lines.append(line)
    w = 40 + 13 * max(len(l) for l in lines)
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


def find_again(ocr: str, value: str, label: str, used: list[tuple[int, int]]):
    """Where the value is in the OCR text (amounts matched digit by digit, separators free)."""
    is_amount = label not in {"EMPLOYER", "BANK", "PERIOD"}
    if is_amount:
        ds = re.sub(r"\.00$", "", value)
        ds = re.sub(r"[^0-9]", "", ds)
        if not ds:
            return None
        pat = r"(?<![0-9])" + r"[,.\s]?".join(map(re.escape, ds)) + r"(?:\.00)?(?![0-9])"
    else:
        words = [re.escape(w) for w in value.split()]
        pat = r"\s+".join(words)
    for m in re.finditer(pat, ocr, flags=re.I):
        if all(m.end() <= a or m.start() >= b for a, b in used):
            return m.start(), m.end()
    return None


def build_ocr_test(rows: list[dict], out: Path, seed: int = 5):
    import pytesseract

    r = random.Random(seed)
    lost = {}
    kept = []
    for i, row in enumerate(rows):
        img = render(row["text"], r)
        ocr = pytesseract.image_to_string(img, config="--psm 6")
        spans, used = [], []
        for s in row["spans"]:
            value = row["text"][s["start"]:s["end"]]
            hit = find_again(ocr, value, s["label"], used)
            if hit:
                used.append(hit)
                spans.append({"start": hit[0], "end": hit[1], "label": s["label"]})
            else:
                lost[s["label"]] = lost.get(s["label"], 0) + 1
        kept.append({**row, "id": row["id"] + "-ocr", "text": ocr, "spans": spans, "source": "tesseract"})
        if (i + 1) % 25 == 0:
            print(f"  OCR {i + 1}/{len(rows)}")
    with open(out, "w", encoding="utf-8") as f:
        for row in kept:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    total = sum(len(x["spans"]) for x in rows)
    (out.parent / "test_ocr_lost.json").write_text(json.dumps({"fields_total": total, "lost_in_ocr": lost}, indent=2))
    print(f"test_ocr        {len(kept)} documents; {sum(lost.values())} of {total} fields unreadable after OCR: {lost}")
