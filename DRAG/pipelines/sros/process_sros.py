import json
import sys
from pathlib import Path

import pdfplumber

MANIFEST_PATH = Path("processed/manifest.json")
SRO_DIR = Path("source_docs2026-08/sros")
OUT_PATH = Path("processed/sros/sro_chunks.json")
MIN_CHARS = 40  # below this, extraction almost certainly failed

# SROs where "no override target" is expected, not an error.
# Extend this if you add more standalone special-procedure SROs later.
STANDALONE_OK = {"1166(I)/2026"}


def resolve_overrides(sro: dict):
    """
    Return (overrides_string, override_kind) from whichever field is present.
    A single SRO can amend a rule, a section, another SRO, or insert a new
    chapter outright. Only one of these should be set per SRO.
    """
    if sro.get("amends_rule"):
        return sro["amends_rule"], "amends_rule"
    if sro.get("amends_section"):
        return sro["amends_section"], "amends_section"
    if sro.get("amends_sro"):
        return sro["amends_sro"], "amends_sro"
    if sro.get("inserts_chapter"):
        return sro["inserts_chapter"], "inserts_chapter"
    return None, None


def extract_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
    return "\n".join(pages).strip()


def main():
    if not MANIFEST_PATH.exists():
        sys.exit(f"Missing {MANIFEST_PATH} — run Step 0 first.")

    manifest = json.loads(MANIFEST_PATH.read_text())
    sros = manifest.get("sros", [])

    if len(sros) != 17:
        print(f"WARNING: manifest lists {len(sros)} SROs, expected 17. "
              f"Continuing with what's there.")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    chunks = []
    failures = []
    notes = []

    for sro in sros:
        sro_id = sro["id"]
        overrides, override_kind = resolve_overrides(sro)

        if overrides is None and sro_id not in STANDALONE_OK:
            failures.append((sro_id, "no amends_rule/amends_section/amends_sro/"
                                      "inserts_chapter in manifest — fill this in, "
                                      "or add it to STANDALONE_OK if it's genuinely "
                                      "a new standalone procedure"))
            continue
        if overrides is None:
            notes.append((sro_id, "standalone special procedure, no override target "
                                   "(expected for this one)"))

        filename = sro.get("filename") or f"sro_{sro_id.replace('(I)/', '-')}.pdf"
        path = SRO_DIR / filename
        if not path.exists():
            failures.append((sro_id, f"PDF not found at {path}"))
            continue

        try:
            text = extract_text(path)
        except Exception as e:
            failures.append((sro_id, f"pdfplumber error: {e}"))
            continue

        if len(text) < MIN_CHARS:
            failures.append((sro_id, f"extracted only {len(text)} chars — "
                                      "likely scanned/image PDF, needs OCR not pdfplumber"))
            continue

        chunk = {
            "section_id": f"SRO_{sro_id}",
            "clean_text": text,
            "date_enacted": sro.get("date"),
            "overrides": overrides or "",
            "override_kind": override_kind,
            "source_type": "sro",
            "version_date": sro.get("date"),
            "needs_verification": False,
        }
        if sro.get("regime_type"):
            chunk["regime_type"] = sro["regime_type"]
        if sro.get("city"):
            chunk["city"] = sro["city"]
        if sro.get("entity_types"):
            chunk["entity_types"] = sro["entity_types"]

        chunks.append(chunk)

    OUT_PATH.write_text(json.dumps(chunks, indent=2))

    print(f"\n{'='*50}")
    print(f"Processed: {len(chunks)}/{len(sros)} SROs")
    print(f"Written to: {OUT_PATH}")

    if notes:
        print(f"\nNotes:")
        for sro_id, msg in notes:
            print(f"  - {sro_id}: {msg}")

    if failures:
        print(f"\n{len(failures)} FAILED — needs manual attention:")
        for sro_id, reason in failures:
            print(f"  - {sro_id}: {reason}")
    else:
        print("All SROs processed cleanly.")

    if len(chunks) != 17:
        print(f"\n⚠ Only {len(chunks)}/17 chunks produced. Do not proceed to Step 5 "
              f"until this is 17/17 or the shortfall is deliberate and documented.")


if __name__ == "__main__":
    main()