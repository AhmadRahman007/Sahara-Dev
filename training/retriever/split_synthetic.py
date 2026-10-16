"""
Clean the generated questions and split them into train / validation / test.

    python split_synthetic.py

Reads data/synthetic_raw.jsonl (from gen_questions.py) and writes
    data/train.jsonl            (question, chunk_id) pairs for fine-tuning
    data/val.jsonl              held out: for choosing settings during training
    data/test_synthetic.jsonl   held out: final scores (evaluate.py picks it up automatically)

The split is by SECTION, not by question: every question about a section lands in the same split, so the test
set only has law the model never saw in training. Chunks without a reliable section label (the Rules, some
Ordinance sub-sections) are grouped with their neighbours in the database (consecutive chunks come from the same
provision), so near-identical neighbours can't leak across the split either.

A question's right answers are its chunk plus any chunk with exactly the same text (the database has duplicates).

    python split_synthetic.py --v2

Version 2 (the production models): also reads the extra runs of gen_questions.py (--mode roman_urdu, --mode short)
and writes data/train_all_v2.jsonl: EVERY question, from all three splits, for training the models the app ships
with. The v1 files above are rewritten exactly as before (from the main run only), so the v1 results stay
reproducible. A model trained on train_all_v2 can no longer be scored on test_synthetic (it has seen those
sections); it is scored on the hand-written test set, whose questions it has never seen.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re

from common import DATA, load_corpus, read_jsonl, section_key, write_jsonl

RAW = DATA / "synthetic_raw.jsonl"
SPLIT = {"train": 80, "val": 10, "test": 10}     # percent of groups
BLOCK = 12                                         # neighbouring chunks grouped together when no section label


def norm(t: str) -> str:
    return re.sub(r"\W+", "", (t or "").lower())


def order_index(chunk_id: str) -> int | None:
    m = re.search(r":(\d+)$", chunk_id)
    return int(m.group(1)) if m else None


def group_of(c: dict) -> str:
    key = section_key(c["meta"], c["id"])
    if key:
        return key
    st = c["meta"].get("source_type") or c["id"].split(":", 1)[0]
    n = order_index(c["id"])
    return f"{st}:block{n // BLOCK}" if n is not None else f"chunk:{c['id']}"


def bucket(group: str) -> str:
    h = int(hashlib.md5(group.encode()).hexdigest(), 16) % 100
    return "train" if h < SPLIT["train"] else "val" if h < SPLIT["train"] + SPLIT["val"] else "test"


def good_question(q: str) -> bool:
    if not 12 <= len(q) <= 300:
        return False
    if re.search(r"chunk|\[\d+\]", q, re.I):          # the model talking about its input
        return False
    return len(re.findall(r"[A-Za-z]+", q)) >= 3


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v2", action="store_true", help="also write data/train_all_v2.jsonl from all generation runs")
    args = ap.parse_args()
    if not RAW.exists():
        raise SystemExit("data/synthetic_raw.jsonl not found: run gen_questions.py first")
    corpus = load_corpus()
    by_id = {c["id"]: c for c in corpus}
    same_text = collections.defaultdict(list)
    for c in corpus:
        same_text[norm(c["text"])].append(c["id"])

    from gen_questions import RAW_FILES, read_raw
    rows = read_raw(RAW)       # tolerant of a line cut off by an interrupted run
    latest = {r["chunk_id"]: r for r in rows}         # if a chunk was generated twice, keep the last
    out, stats = build(latest, by_id, same_text)
    write_v1(out, stats)
    if args.v2:
        write_v2(latest, by_id, same_text, RAW_FILES, read_raw)


def build(latest: dict, by_id: dict, same_text: dict) -> tuple[dict, collections.Counter]:
    seen_q: set[str] = set()
    out = {"train": [], "val": [], "test": []}
    stats = collections.Counter()
    for cid, r in latest.items():
        c = by_id.get(cid)
        if c is None:
            stats["unknown chunk"] += 1
            continue
        if r.get("skip"):
            stats["chunks skipped by the model"] += 1
            continue
        g = group_of(c)
        split = bucket(g)
        gold = same_text[norm(c["text"])]
        sections = sorted({k for x in gold for k in [section_key(by_id[x]["meta"], x)] if k})
        for q in r["questions"]:
            text = q["text"].strip()
            k = norm(text)
            if not good_question(text):
                stats["questions dropped (malformed)"] += 1
                continue
            if k in seen_q:
                stats["questions dropped (duplicate)"] += 1
                continue
            seen_q.add(k)
            out[split].append({"question": text, "chunk_id": cid, "gold_chunks": gold, "gold_sections": sections,
                               "style": q.get("style", "plain"), "source_type": c["meta"].get("source_type"),
                               "group": g})
            stats[f"{split} questions"] += 1
    return out, stats


def write_v1(out: dict, stats: collections.Counter) -> None:
    write_jsonl(DATA / "train.jsonl", out["train"])
    write_jsonl(DATA / "val.jsonl", out["val"])
    # the test file in the shape evaluate.py reads
    test = [{"qid": f"syn{i:05d}", "topic": r["style"], "question": r["question"], "gold_chunks": r["gold_chunks"],
             "gold_sections": r["gold_sections"], "source": "synthetic"} for i, r in enumerate(out["test"], start=1)]
    write_jsonl(DATA / "test_synthetic.jsonl", test)

    groups = {s: len({r["group"] for r in rows_}) for s, rows_ in out.items()}
    overlap = ({r["group"] for r in out["train"]} & {r["group"] for r in out["test"]})
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")
    print(f"  groups (sections / blocks): train {groups['train']}, val {groups['val']}, test {groups['test']}")
    print(f"  groups shared between train and test: {len(overlap)} (must be 0)")
    styles = collections.Counter(r["style"] for r in out["train"])
    print("  train styles: " + ", ".join(f"{k} {v}" for k, v in styles.most_common()))
    print(json.dumps({s: len(v) for s, v in out.items()}))


def write_v2(latest: dict, by_id: dict, same_text: dict, raw_files, read_raw) -> None:
    """Every question from every run (main + roman_urdu + short), all splits together."""
    merged: dict[str, dict] = {cid: {"chunk_id": cid, "skip": r.get("skip"), "questions": list(r.get("questions") or [])}
                               for cid, r in latest.items()}
    extra = collections.Counter()
    for path in raw_files[1:]:
        if not path.exists():
            print(f"  (no {path.name}: that run has not been done)")
            continue
        for r in {x["chunk_id"]: x for x in read_raw(path)}.values():
            if r.get("skip") or not r.get("questions"):
                continue
            m = merged.setdefault(r["chunk_id"], {"chunk_id": r["chunk_id"], "skip": False, "questions": []})
            if m.get("skip"):                       # the main run skipped it, this run did not
                m["skip"], m["questions"] = False, []
            m["questions"].extend(r["questions"])
            extra[path.name] += len(r["questions"])
    out, stats = build(merged, by_id, same_text)
    rows = out["train"] + out["val"] + out["test"]
    write_jsonl(DATA / "train_all_v2.jsonl", rows)
    print("\nversion 2 (all runs, all splits):")
    for k, v in extra.items():
        print(f"  questions from {k}: {v}")
    styles = collections.Counter(r["style"] for r in rows)
    print(f"  data/train_all_v2.jsonl: {len(rows)} questions over {len({r['chunk_id'] for r in rows})} chunks "
          f"({', '.join(f'{k} {v}' for k, v in styles.most_common())})")


if __name__ == "__main__":
    main()
