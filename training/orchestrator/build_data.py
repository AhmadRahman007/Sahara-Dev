"""
Training data for the orchestrator's classifier: which law agent answers a question.

    python build_data.py        -> data/train.jsonl, data/val.jsonl  ({"text", "label"})

Two sources:
  1. The law questions generated for the search model (training/retriever/data/train.jsonl and val.jsonl),
     labelled weakly by labels.py: from their own words, else from the pipeline tags of the chunk each was written
     for. 7,500 questions; questions naming two kinds of taxpayer are left out.
  2. Questions written here from templates, mainly for the freelancer agent: the generated questions rarely
     mention freelancing (the law has few sections about it), so templates give it enough examples. Salaried,
     business and general templates keep the classes balanced in style.

Split by source group (the chunk for generated questions, the template for written ones), 88 / 12.
"""
from __future__ import annotations

import collections
import hashlib
import json
import random
from pathlib import Path

from labels import LABELS, weak_label

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
RETRIEVER = HERE.parent / "retriever" / "data"
SEED = 7

SUBJECTS = {
    "freelancer": ["freelancing", "freelance work", "Upwork", "Fiverr", "YouTube", "TikTok", "social media",
                   "IT export", "software export", "my foreign clients", "Payoneer payments",
                   "graphic design for clients abroad", "web development for a US client", "content creation",
                   "online tutoring for students abroad", "my YouTube channel", "remote work for a foreign company",
                   "app development for foreign clients", "my Instagram page", "digital marketing for clients abroad"],
    "salaried": ["my salary", "salary", "my bonus", "medical allowance", "house rent allowance",
                 "conveyance allowance", "the company car my employer gives me", "my provident fund", "gratuity",
                 "leave encashment", "salary arrears", "overtime pay", "my employer's housing", "my pay slip",
                 "a salary from two employers", "my joining bonus", "my annual increment"],
    "business": ["my shop", "my business", "my company", "a partnership firm", "an AOP", "my turnover",
                 "a wholesale business", "a retail shop", "a manufacturing unit", "my restaurant",
                 "an import business", "a trading business", "my sole proprietorship", "my factory",
                 "my distribution business", "a construction business"],
    "general": ["a plot", "my car", "bank profit", "prize bonds", "a gift from my father", "inheritance",
                "the wealth statement", "a refund", "the NTN", "the electricity bill", "the mobile bill",
                "buying a house", "selling a plot", "being a non filer", "late filing", "the ATL", "gold",
                "shares", "dividends", "rent from a house"],
}
PATTERNS_EN = [
    "how is {s} taxed", "do I pay tax on {s}", "what is the tax rate on {s}", "is {s} taxable in pakistan",
    "how much tax on {s}", "what tax applies to {s}", "do I have to show {s} in my return",
    "is there any exemption for {s}", "is the tax on {s} final", "how much tax is deducted on {s}",
    "can I claim expenses against {s}", "what are the rules for {s}", "tell me about tax on {s}",
    "is income from {s} taxed differently", "what if I don't declare {s}",
]
PATTERNS_RU = [
    "{s} pe tax kitna hai", "{s} pe tax lagta hai kya", "{s} ka tax kaise banta hai", "{s} pe kitna tax katega",
    "{s} return mein dikhana hai", "{s} pe koi chhoot hai", "{s} ka tax final hai", "{s} ke baare mein batao",
]
FREELANCE_EXTRA = [
    "I earn in dollars from foreign clients, how much tax do I pay", "do freelancers have to register with PSEB",
    "is freelance income from abroad taxed at 0.25 percent", "do I need to file a return as a freelancer",
    "I am a freelancer, is my income final tax", "main freelancer hoon mujhe kitna tax dena hoga",
    "Upwork ki kamai pe tax kaise lagta hai", "YouTube ki earning pe tax hai", "Fiverr se paise aate hain tax?",
    "do YouTubers pay tax in Pakistan", "how are TikTokers taxed", "tax on money received through Payoneer",
    "I design websites for a UK client, is it export of services", "is IT export income exempt",
    "what is the tax on export of computer services", "do content creators pay advance tax",
    "how is social media income taxed in pakistan", "my clients are abroad and pay me online, what tax applies",
    "freelancing income pe withholding tax kitna katta hai", "online kaam ki income pe tax",
    "I teach online to students in the US, is it taxable", "I work remotely for a foreign company as a contractor",
]


def from_templates(rng: random.Random) -> list[tuple[str, str, str]]:
    out = []
    for label, subjects in SUBJECTS.items():
        for i, pattern in enumerate(PATTERNS_EN + PATTERNS_RU):
            for s in rng.sample(subjects, min(4 if label == "freelancer" else 2, len(subjects))):
                text = pattern.format(s=s)
                out.append((text[:1].upper() + text[1:] + ("?" if rng.random() < 0.6 else ""), label, f"t:{label}:{i}"))
    for i, text in enumerate(FREELANCE_EXTRA):
        out.append((text + ("?" if rng.random() < 0.6 else ""), "freelancer", f"x:{i}"))
    return out


def main() -> None:
    rng = random.Random(SEED)
    corpus = {json.loads(l)["id"]: json.loads(l) for l in (RETRIEVER / "corpus.jsonl").open(encoding="utf-8")}
    rows: list[tuple[str, str, str]] = []
    for name in ("train.jsonl", "val.jsonl"):
        for line in (RETRIEVER / name).open(encoding="utf-8"):
            r = json.loads(line)
            label = weak_label(r["question"], corpus[r["chunk_id"]]["meta"])
            if label:
                rows.append((r["question"], label, f"c:{r.get('group') or r['chunk_id']}"))
    rows += from_templates(rng)

    seen, train, val = set(), [], []
    for text, label, group in rows:
        if text.lower() in seen:
            continue
        seen.add(text.lower())
        h = int(hashlib.md5(group.encode()).hexdigest(), 16) % 100
        (val if h < 12 else train).append({"text": text, "label": label})
    DATA.mkdir(exist_ok=True)
    for name, part in (("train", train), ("val", val)):
        with open(DATA / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        c = collections.Counter(r["label"] for r in part)
        print(f"{name}: {len(part)}  " + ", ".join(f"{k} {c[k]}" for k in LABELS))


if __name__ == "__main__":
    main()
