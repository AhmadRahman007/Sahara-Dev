"""make_inventory.build: hand rows first and unsigned, everything else auto, sample fixed by the seed."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_inventory as mi  # noqa: E402


def draft():
    rows = []
    for ch in ("I", "II", "III"):
        rows.append({"prov_id": f"ITO/ch{ch}", "kind": "chapter", "heading": f"Chapter {ch}", "pdf_page": "1", "printed_page": "1"})
        for n in range(1, 16):
            rows.append({"prov_id": f"ITO/s{ch}{n}", "kind": "section", "heading": f"Section {ch}{n}", "pdf_page": "2", "printed_page": "2"})
    rows.append({"prov_id": "ITO/s229", "kind": "section", "heading": "Tricky", "pdf_page": "3", "printed_page": "3"})
    rows.append({"prov_id": "ITO/sIII1/1", "kind": "subsection", "heading": "", "pdf_page": "2", "printed_page": "2"})
    return rows


def test_split_and_order():
    out = mi.build(draft(), {"ITO/sIII1"})
    hand = [r for r in out if r["check"] == "hand"]
    assert out[: len(hand)] == hand                       # hand rows listed first
    ids = {r["prov_id"] for r in hand}
    assert {"ITO/sIII1", "ITO/sIII1/1", "ITO/s229", "ITO/chIII"} <= ids   # scope incl. children, tricky
    assert all(r["checked_by"] == "" for r in hand)
    auto = [r for r in out if r["check"] == "auto"]
    assert all(r["checked_by"] == "auto" and r["note"] == mi.AUTO_NOTE for r in auto)
    assert len(out) == len(draft())                        # nothing lost or duplicated
    sample = [r for r in hand if r["why"].startswith("random sample")]
    assert len(sample) == mi.SAMPLE_SIZE
    chapter_of, ch = {}, None
    for r in draft():
        if r["kind"] == "chapter":
            ch = r["prov_id"]
        chapter_of[r["prov_id"]] = ch
    per_chapter = {}
    for r in sample:
        per_chapter[chapter_of[r["prov_id"]]] = per_chapter.get(chapter_of[r["prov_id"]], 0) + 1
    assert len(per_chapter) == 3 and max(per_chapter.values()) - min(per_chapter.values()) <= 1  # round-robin


def test_sample_is_reproducible():
    a = [r["prov_id"] for r in mi.build(draft(), set()) if r["check"] == "hand"]
    b = [r["prov_id"] for r in mi.build(draft(), set()) if r["check"] == "hand"]
    assert a == b


def test_read_csv_accepts_excel_bom(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("stage2", Path(__file__).resolve().parents[1] / "02_parse_sections.py")
    stage2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage2)
    f = tmp_path / "inv.csv"
    f.write_bytes("prov_id,checked_by\r\nITO/s9,Laiba\r\n".encode("utf-8-sig"))   # what Excel's "CSV UTF-8" writes
    assert stage2.read_csv(f) == [{"prov_id": "ITO/s9", "checked_by": "Laiba"}]


def test_rules_use_their_own_tricky_list():
    rows = [{"prov_id": "ITR/chII", "kind": "chapter", "heading": "", "pdf_page": "15", "printed_page": "3"}]
    rows += [{"prov_id": f"ITR/s{n}", "kind": "section", "heading": "", "pdf_page": "15", "printed_page": "3"} for n in range(1, 40)]
    out = mi.build(rows, {"ITR/s3"}, mi.TRICKY_RULES)
    why = {r["prov_id"]: r["why"] for r in out if r["check"] == "hand"}
    assert why["ITR/s3"] == "salaried scope" and why["ITR/s6"].startswith("plain untitled") and "ITR/s22" in why
    assert not any(k.startswith("ITO/") for k in why)
