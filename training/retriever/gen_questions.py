"""
Training data for the law search model: questions a taxpayer would ask, written by an LLM for each law chunk.

For every useful chunk of the DRAG database (no amendment footnotes, fragments, garbled OCR or duplicates), the
model writes 2-3 questions that the chunk answers, in the words a Pakistani taxpayer would use (plain English,
a scenario, and Roman Urdu where it fits). Each (question -> chunk) pair is one training example.

    python gen_questions.py --dry-run           # show the first prompt and the cost estimate, call nothing
    python gen_questions.py --trial 20          # a small trial across all sources; prints the questions
    python gen_questions.py                     # everything (stops at --budget dollars)
    python split_synthetic.py                   # then: clean and split into train / val / test

Provider and key (read from the environment or backend/.env, never typed in the chat):
    --provider claude   ANTHROPIC_API_KEY   model claude-sonnet-5-5 (default)
    --provider gemini   GEMINI_API_KEY      model gemini-2.5-flash-lite (free tier: slower, rate limited)

Resumable: every batch is written to data/synthetic_raw.jsonl (and flushed to disk) as soon as it comes back, and
the money spent is kept in data/gen_progress.json. If the run stops for any reason (error, Ctrl+C, internet or
power cut), run the same command again: it continues with the chunks not done yet, and --budget counts what was
already spent. Ctrl+C waits for requests already sent, so nothing that was paid for is lost.
    python gen_questions.py --status            # how far it got and what it has cost

Only public law text is sent: no user data is involved.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from common import DATA, ROOT, load_corpus

RAW = DATA / "synthetic_raw.jsonl"
PROGRESS = DATA / "gen_progress.json"     # money spent so far, across all runs
BATCH = 10                  # chunks per request
MAX_CHUNK_CHARS = 1800      # long chunks are cut for the prompt (the training pair keeps the full chunk)

# $ per million tokens (input, output), standard API pricing, checked 15 Oct 2026
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "gemini": (0.0, 0.0)}

SOURCE_NAMES = {"ordinance": "Income Tax Ordinance 2001", "rules": "Income Tax Rules 2002",
                "wht_card": "Withholding Tax Rate Card (FY2025-26)", "finance_act": "Finance Act 2026",
                "sro": "FBR notification (SRO)"}

SYSTEM = """You write training data for a search engine over Pakistani income tax law (tax year 2026). \
The users are ordinary Pakistani taxpayers - mostly salaried people - who ask in plain words, not legal language.

You get numbered chunks of law. For EACH chunk write questions that the chunk answers, as real users would type \
them into a tax assistant:
- Write 2 questions per chunk; write 3 if the chunk matters to individuals (salary, rent, bank profit, vehicles, \
property, bills, gifts, filing, refunds, penalties, deductions, credits).
- Make them different from each other: one short and plain ("Is my medical allowance taxable?"), one a concrete \
situation ("I sold a plot I bought six months ago, how much tax is taken at the registry?").
- If the chunk matters to individuals, make ONE of the questions Roman Urdu as Pakistanis type it \
("gari ki registration pe kitna advance tax lagta hai?"). Otherwise English only.
- Each question must be answerable from THAT chunk. Do not copy its sentences; use everyday words. Mention a \
section number in at most one question, and only if a user plausibly would.
- Do not include the answer. Do not number the questions.
- Skip a chunk (skip = true, no questions) if it cannot answer any realistic question: a bare definition \
fragment, a list item with no context, procedural text about FBR's internal administration that no taxpayer \
would search for, or text too garbled to understand.

Answer with JSON: one item per chunk, in order, with "chunk" set to the chunk's number in square brackets."""

SYSTEM_MAIN = SYSTEM

SYSTEM_ROMAN_URDU = """You write training data for a search engine over Pakistani income tax law (tax year 2026). \
Its users are ordinary Pakistanis, who often type in Roman Urdu: Urdu written in English letters, mixed with English \
tax words, as in a WhatsApp message.

For EACH numbered chunk write 2 questions in Roman Urdu that the chunk answers:
- One short and direct ("gari ke token tax ke saath kitna advance tax lagta hai?"), one about a personal situation \
("maine january mein plot khareeda hai, registry pe kitna tax katega?").
- Write naturally: mix English tax words (tax, filer, non-filer, return, salary, refund, NTN, FBR, challan) with Urdu, \
and vary spellings the way people do (gari/gaari, khareedna/kharidna, paise/paisay, kya/kia, mein/main).
- Be specific to what THIS chunk says (buying vs selling, filer vs non-filer, salary vs rent ...), so the question \
points to this chunk and not to a similar one.
- Do not copy the chunk's sentences, do not include the answer, and mention a section number only if a user plausibly \
would.
- Skip a chunk (skip = true, no questions) only if no ordinary person would ever ask about it.

Answer with JSON: one item per chunk, in order, with "chunk" set to the chunk's number in square brackets, and \
"style" set to "roman_urdu" for every question."""

SYSTEM_SHORT = SYSTEM_MAIN.replace(
    "You get numbered chunks of law.",
    "You get numbered chunks of law. These chunks are SHORT: single provisions, definitions or rules. Write only "
    "1 or 2 questions per chunk, and skip bare cross-references (\"X means X as defined in section Y\") and anything "
    "too fragmentary to answer a real question.")

# --mode: main (the first run), roman_urdu (more Roman Urdu for chunks that matter to individuals),
#         short (meaningful chunks under 120 characters, which the main run filtered out)
MODES = {
    "main":       {"raw": "synthetic_raw.jsonl",            "progress": "gen_progress.json"},
    "roman_urdu": {"raw": "synthetic_raw_roman_urdu.jsonl", "progress": "gen_progress_roman_urdu.json"},
    "short":      {"raw": "synthetic_raw_short.jsonl",      "progress": "gen_progress_short.json"},
}
RAW_FILES = [DATA / m["raw"] for m in MODES.values()]


MODE = "main"


def set_mode(mode: str) -> None:
    global RAW, PROGRESS, SYSTEM, MODE
    MODE = mode
    RAW, PROGRESS = DATA / MODES[mode]["raw"], DATA / MODES[mode]["progress"]
    SYSTEM = {"main": SYSTEM_MAIN, "roman_urdu": SYSTEM_ROMAN_URDU, "short": SYSTEM_SHORT}[mode]


# The reply's JSON shape (structured outputs: every object needs additionalProperties false and all keys required)
SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chunk": {"type": "integer", "description": "the chunk number shown in square brackets"},
                    "skip": {"type": "boolean"},
                    "questions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string"},
                                "style": {"type": "string", "enum": ["plain", "scenario", "roman_urdu"]},
                            },
                            "required": ["text", "style"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["chunk", "skip", "questions"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

# ------------------------------------------------------------------------------------------------
# Which chunks
# ------------------------------------------------------------------------------------------------
AMEND = re.compile(r"(substituted|inserted|omitted|added|re-?numbered|renumbered)\s+(by|through|vide)\s+(the\s+)?"
                   r"(Finance|Tax Laws)", re.I)
JUNK = re.compile(r"if this clause defines one|else null|read as follows|withholding tax rate is not specified", re.I)
ORDER = {"wht_card": 0, "ordinance": 1, "finance_act": 2, "sro": 3, "rules": 4}   # most useful first


def clean(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def norm(t: str) -> str:
    return re.sub(r"\W+", "", (t or "").lower())


def eligible(c: dict) -> bool:
    t = clean(c["text"])
    if len(t) < 120 or JUNK.search(t):
        return False
    if AMEND.search(t) and len(t) < 400:
        return False
    return sum(ch.isalpha() for ch in t) / len(t) >= 0.6


def select(corpus: list[dict]) -> list[dict]:
    """Useful chunks, one per distinct text, most useful sources first."""
    seen, out = set(), []
    for c in corpus:
        if not eligible(c):
            continue
        key = norm(c["text"])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    random.Random(7).shuffle(out)
    out.sort(key=lambda c: ORDER.get(c["meta"].get("source_type"), 9))
    return out


def select_short(corpus: list[dict]) -> list[dict]:
    """Chunks of 50-119 characters that state a rule (the main run needed 120+): one per distinct text,
    leaving out texts the main run already covered."""
    seen = {norm(c["text"]) for c in select(corpus)}
    out = []
    for c in corpus:
        t = clean(c["text"])
        if not 50 <= len(t) < 120 or JUNK.search(t) or AMEND.search(t):
            continue
        if sum(ch.isalpha() for ch in t) / len(t) < 0.7:
            continue
        if not re.search(r"\b(shall|is|are|means|may|be|tax)\b", t, re.I):
            continue
        k = norm(t)
        if k in seen:
            continue
        seen.add(k)
        out.append(c)
    return out


def select_roman_urdu(corpus: list[dict]) -> list[dict]:
    """Chunks that matter to individuals: those the main run wrote a Roman Urdu question for."""
    wanted = {r["chunk_id"] for r in read_raw(DATA / MODES["main"]["raw"])
              if any(q.get("style") == "roman_urdu" for q in r.get("questions") or [])}
    return [c for c in select(corpus) if c["id"] in wanted]


def chunks_for(mode: str, corpus: list[dict]) -> list[dict]:
    return {"main": select, "short": select_short, "roman_urdu": select_roman_urdu}[mode](corpus)


def prompt_for(batch: list[dict]) -> str:
    parts = []
    for i, c in enumerate(batch, start=1):
        m = c["meta"]
        head = SOURCE_NAMES.get(m.get("source_type"), m.get("source_type") or "law")
        sec = m.get("resolved_section") or m.get("section_id") or ""
        if m.get("source_type") == "wht_card":           # internal ids like WHT_149_p1_10 -> 149
            hit = re.match(r"WHT_(\d+[A-Z]*(?:\([^)]*\))*)", str(sec))
            sec = hit.group(1) if hit else ""
        title = m.get("resolved_title") or ""
        text = clean(c["text"])
        if m.get("source_type") == "wht_card":
            # the rate card's motor vehicle tax rows were parsed as "section 1001"; they are section 234
            # (Division III of Part IV of the First Schedule)
            text = text.replace("Under section 1001 (", "Under section 234 (tax collected every year with the motor "
                                "vehicle token tax, not at registration; ")
            sec = "234" if str(sec) == "1001" else sec
        if len(text) > MAX_CHUNK_CHARS:
            text = text[:MAX_CHUNK_CHARS] + " ..."
        label = f", section {sec}" if sec and str(sec).upper() != "UNKNOWN" else ""
        parts.append(f"[{i}] {head}{label}{' - ' + title if title else ''}\n{text}")
    return "Chunks:\n\n" + "\n\n".join(parts)


# ------------------------------------------------------------------------------------------------
# Providers
# ------------------------------------------------------------------------------------------------
def key_from_env(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / "backend" / ".env"
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    except OSError:
        pass
    return None


class Truncated(Exception):
    """The reply hit the length limit: the batch is split in two and retried (tokens still counted)."""

    def __init__(self, tin: int, tout: int):
        super().__init__("reply cut off at the length limit")
        self.tin, self.tout = tin, tout


class Refused(Truncated):
    """The model declined the request (billed, no usable output): logged, retried on the next run."""


class Claude:
    def __init__(self, model: str):
        import anthropic
        key = key_from_env("ANTHROPIC_API_KEY")
        if not key:
            raise SystemExit("ANTHROPIC_API_KEY not found (environment or backend/.env)")
        self.client = anthropic.Anthropic(api_key=key, max_retries=6)
        self.model = model

    def call(self, prompt: str) -> tuple[list[dict], int, int]:
        # Structured outputs (output_config.format): the reply is JSON that matches SCHEMA. Forced tool calls are
        # rejected by Sonnet 5.5, and `temperature` is no longer accepted by the SDK.
        # effort "low": writing questions needs little reasoning, and thinking tokens are billed as output.
        msg = self.client.messages.create(
            model=self.model, max_tokens=8000, system=SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": prompt}])
        tin, tout = msg.usage.input_tokens, msg.usage.output_tokens
        if msg.stop_reason == "max_tokens":
            raise Truncated(tin, tout)
        if msg.stop_reason == "refusal":
            raise Refused(tin, tout)
        text = next(b.text for b in msg.content if getattr(b, "type", None) == "text")
        return json.loads(text).get("items") or [], tin, tout


class Gemini:
    def __init__(self, model: str):
        from google import genai
        key = key_from_env("GEMINI_API_KEY")
        if not key:
            raise SystemExit("GEMINI_API_KEY not found (environment or backend/.env)")
        self.client = genai.Client(api_key=key)
        self.model = model

    def call(self, prompt: str) -> tuple[list[dict], int, int]:
        from google.genai import types
        schema = {"type": "OBJECT", "properties": {"items": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "chunk": {"type": "INTEGER"}, "skip": {"type": "BOOLEAN"},
            "questions": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
                "text": {"type": "STRING"}, "style": {"type": "STRING", "enum": ["plain", "scenario", "roman_urdu"]}},
                "required": ["text", "style"]}}}, "required": ["chunk", "skip", "questions"]}}}, "required": ["items"]}
        for attempt in range(6):
            try:
                r = self.client.models.generate_content(
                    model=self.model, contents=prompt,
                    config=types.GenerateContentConfig(system_instruction=SYSTEM, temperature=0.7,
                                                       response_mime_type="application/json",
                                                       response_schema=types.Schema.model_validate(schema)))
                u = r.usage_metadata
                return (json.loads(r.text or "{}").get("items") or [], getattr(u, "prompt_token_count", 0) or 0,
                        getattr(u, "candidates_token_count", 0) or 0)
            except Exception as e:                       # free tier: 429 rate limits
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    time.sleep(min(60, 8 * (attempt + 1)))
                    continue
                raise
        raise RuntimeError("Gemini kept refusing (rate limit). Try again later or lower --workers.")


# ------------------------------------------------------------------------------------------------
def read_raw(path: Path | None = None) -> list[dict]:
    """Every saved result. A line cut off by a crash or power cut is dropped (its chunks are simply redone)."""
    path = path or RAW
    if not path.exists():
        return []
    rows, bad = [], 0
    for line in path.open(encoding="utf-8", errors="replace"):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            if "chunk_id" in r:
                rows.append(r)
                continue
        except json.JSONDecodeError:
            pass
        bad += 1
    if bad:                                               # rewrite the file without the broken line(s)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        os.replace(tmp, path)
        print(f"Repaired {path.name}: removed {bad} incomplete line(s) left by an interrupted run.")
    return rows


def done_ids() -> set[str]:
    return {r["chunk_id"] for r in read_raw()}


def load_progress() -> dict:
    try:
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"cost": 0.0, "tokens_in": 0, "tokens_out": 0, "requests": 0}


def save_progress(p: dict) -> None:
    tmp = PROGRESS.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, indent=1), encoding="utf-8")
    os.replace(tmp, PROGRESS)                             # never left half-written


def append_rows(rows: list[dict]) -> None:
    """One write per batch, flushed to disk before the next request counts as done."""
    if not rows:
        return
    with RAW.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        f.flush()
        os.fsync(f.fileno())


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=list(MODES), default="main",
                    help="main | roman_urdu (2 more Roman Urdu questions per chunk that matters to individuals) | "
                         "short (meaningful chunks under 120 characters); each has its own files and budget")
    ap.add_argument("--provider", choices=["claude", "gemini"], default="claude")
    ap.add_argument("--model", help="default: claude-sonnet-5-5 / gemini-2.5-flash-lite")
    ap.add_argument("--limit", type=int, help="do only this many more chunks, then stop")
    ap.add_argument("--budget", type=float,
                    help="stop when this mode's total spent (all its runs together) reaches this many dollars "
                         "(default: main 7.00, roman_urdu 2.30, short 0.70)")
    ap.add_argument("--status", action="store_true", help="show progress and money spent so far; call nothing")
    ap.add_argument("--workers", type=int, default=2, help="requests at the same time (Gemini free tier: use 1)")
    ap.add_argument("--trial", type=int, help="a trial on this many chunks picked across all sources; prints them")
    ap.add_argument("--dry-run", action="store_true", help="print the first prompt and the estimate; call nothing")
    args = ap.parse_args()

    set_mode(args.mode)
    if args.budget is None:
        args.budget = {"main": 7.0, "roman_urdu": 2.3, "short": 0.7}[args.mode]
    model = args.model or ("claude-sonnet-5-5" if args.provider == "claude" else "gemini-2.5-flash-lite")
    price_in, price_out = PRICES.get(model, PRICES["gemini"] if args.provider == "gemini" else (2.0, 10.0))

    chunks = chunks_for(args.mode, load_corpus())
    skip = done_ids()
    progress = load_progress()
    if args.status:
        rows = read_raw()
        print(f"{len(skip)} of {len(chunks)} chunks done, {sum(len(r['questions']) for r in rows)} questions saved, "
              f"{sum(1 for r in rows if r['skip'])} chunks skipped by the model")
        print(f"spent so far: ${progress['cost']:.2f} in {progress['requests']} requests (budget ${args.budget:.2f})")
        return
    todo = [c for c in chunks if c["id"] not in skip]
    if args.trial:
        by_src: dict[str, list[dict]] = {}
        for c in todo:
            by_src.setdefault(c["meta"].get("source_type"), []).append(c)
        picked, i = [], 0
        while len(picked) < args.trial and any(by_src.values()):
            for src in list(by_src):
                if by_src[src] and len(picked) < args.trial:
                    picked.append(by_src[src].pop(random.Random(i).randrange(len(by_src[src]))))
                    i += 1
        todo = picked
    elif args.limit:
        todo = todo[:args.limit]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    est_in = sum(len(prompt_for(b)) / 3.6 + len(SYSTEM) / 3.6 + 350 for b in batches)
    est_out = sum(len(b) * 2.6 * 28 + 60 for b in batches)
    est = est_in / 1e6 * price_in + est_out / 1e6 * price_out
    print(f"{len(chunks)} useful chunks, {len(skip)} already done, {len(todo)} to do in {len(batches)} requests")
    if progress["cost"]:
        print(f"already spent in earlier runs: ${progress['cost']:.2f} (budget ${args.budget:.2f} for all runs together)")
    print(f"model {model}: estimated ~{est_in / 1e6:.2f}M tokens in, ~{est_out / 1e6:.2f}M out, about ${est:.2f}")
    if args.dry_run:
        print("\n--- system ---\n" + SYSTEM + "\n\n--- first request ---\n" + (prompt_for(batches[0]) if batches else ""))
        return
    if not batches:
        print("nothing to do")
        return
    if progress["cost"] >= args.budget:
        print(f"The budget is used up (${progress['cost']:.2f} of ${args.budget:.2f}). "
              "Run again with a higher --budget to continue.")
        return

    llm = Claude(model) if args.provider == "claude" else Gemini(model)
    lock = threading.Lock()
    spent = {"in": 0, "out": 0, "q": 0, "skipped": 0, "failed": 0}
    stop = threading.Event()

    def cost() -> float:                                   # this run
        return spent["in"] / 1e6 * price_in + spent["out"] / 1e6 * price_out

    base = dict(progress)

    def record_spend() -> None:                            # call with the lock held
        progress.update(cost=round(base["cost"] + cost(), 6), tokens_in=base["tokens_in"] + spent["in"],
                        tokens_out=base["tokens_out"] + spent["out"], requests=progress["requests"] + 1)
        save_progress(progress)
        if progress["cost"] >= args.budget:
            stop.set()

    def work(batch: list[dict]) -> None:
        if stop.is_set():
            return
        try:
            items, tin, tout = llm.call(prompt_for(batch))
        except Refused as t:
            with lock:
                spent["in"] += t.tin
                spent["out"] += t.tout
                record_spend()
                spent["failed"] += 1
                print("  the model declined one request; those chunks will be retried next run")
            return
        except Truncated as t:
            with lock:
                spent["in"] += t.tin
                spent["out"] += t.tout
                record_spend()
            if len(batch) > 1 and not stop.is_set():                          # smaller batches fit
                work(batch[:len(batch) // 2])
                work(batch[len(batch) // 2:])
            return
        except Exception as e:
            with lock:
                spent["failed"] += 1
                print(f"  request failed ({type(e).__name__}: {str(e)[:160]}); those chunks will be retried next run")
            return
        nums = [it.get("chunk") for it in items if isinstance(it, dict)]
        shift = 1 if nums and 0 in nums and len(batch) not in nums else 0     # model counted from 0
        by_num = {it.get("chunk") + shift: it for it in items if isinstance(it, dict) and isinstance(it.get("chunk"), int)}
        rows = []
        for i, c in enumerate(batch, start=1):
            it = by_num.get(i)
            if it is None:
                continue                                  # not answered: retried next run
            qs = [q for q in (it.get("questions") or []) if isinstance(q, dict) and clean(q.get("text", ""))]
            rows.append({"chunk_id": c["id"], "skip": bool(it.get("skip")) or not qs,
                         "questions": [{"text": clean(q["text"]), "style": "roman_urdu" if MODE == "roman_urdu" else q.get("style", "plain")} for q in qs],
                         "model": model})
        with lock:
            append_rows(rows)                              # saved first, then counted
            spent["in"] += tin
            spent["out"] += tout
            spent["q"] += sum(len(r["questions"]) for r in rows)
            spent["skipped"] += sum(1 for r in rows if r["skip"])
            record_spend()

    DATA.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    interrupted = False
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        pending = {pool.submit(work, b) for b in batches}
        n = 0
        try:
            while pending:
                # short waits so Ctrl+C is noticed straight away (also on Windows)
                finished, pending = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
                for _ in finished:
                    n += 1
                    if n % 10 == 0 or n == len(batches):
                        print(f"  {n}/{len(batches)} requests, {spent['q']} questions, {spent['skipped']} chunks "
                              f"skipped, ${cost():.2f} this run (${progress['cost']:.2f} in total), "
                              f"{time.time() - t0:.0f}s", flush=True)
        except KeyboardInterrupt:
            interrupted = True
            stop.set()
            for f in pending:
                f.cancel()                                 # not sent yet: nothing to pay for
            print("\nStopping: waiting for the requests already sent so their answers are saved "
                  "(you have paid for them)...", flush=True)
    if interrupted:
        print(f"Stopped. Saved everything finished so far; ${progress['cost']:.2f} spent in total. "
              "Run the same command to continue from here.")
        return
    if stop.is_set():
        print(f"Stopped at the budget (${progress['cost']:.2f} of ${args.budget:.2f}). "
              "Run again with a higher --budget to continue.")
    if spent["failed"]:
        print(f"{spent['failed']} requests failed; run the same command again to retry them.")
    if args.trial:
        ids = {c["id"] for c in todo}
        by_id = {c["id"]: c for c in todo}
        for r in read_raw():
            if r["chunk_id"] in ids:
                c = by_id[r["chunk_id"]]
                print(f"\n[{c['meta'].get('source_type')}] {clean(c['text'])[:220]}")
                if r["skip"]:
                    print("   -> skipped")
                for q in r["questions"]:
                    print(f"   -> ({q['style']}) {q['text']}")
    if args.trial and todo and cost() > 0:
        rest = len(chunks_for(args.mode, load_corpus())) - len(done_ids())
        print(f"\nThis trial cost ${cost():.3f} for {len(todo)} chunks: the remaining {rest} chunks would cost about "
              f"${cost() / len(todo) * rest:.2f}.")
    print(f"Done: {spent['q']} questions, cost about ${cost():.2f}. Next: python split_synthetic.py")


if __name__ == "__main__":
    sys.exit(main())
