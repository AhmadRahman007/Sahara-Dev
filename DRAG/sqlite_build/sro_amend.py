"""Read the amending instructions of a final SRO that changes the Income Tax Rules, 2002. Deterministic; no LLM.

An SRO amends the Rules in one of two shapes (FBR notifications, 2026):
  In the aforesaid Rules, in rule 81B, for sub-rule (9), the following shall be substituted, namely: - "(9) ..."
  In the aforesaid Rules, in rule 80B, - (i) in sub-rule (1), for clause (a), the following shall be substituted,
      namely: - "(a) ...;"; and (ii) after sub-rule (5), the following new sub-rule shall be added, namely: - "(6) ..."
The text is OCR of a scanned notice, so:
  - quotes are plain " (the Gazette's ―‖ do not survive the scan) and the new text runs to the last quote before
    the next instruction marker or the file number [F.No...];
  - digits in a legal address can be read as letters ('rule 8lB' is rule 81B, 'l8lA' is 181A): only inside the
    address, l/I become 1 and O becomes 0;
  - every new text is kept as read and marked needs_verification: the PDF, not the OCR, is the law.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

START = re.compile(r"In\s+the\s+aforesaid\s+Rules\s*,", re.I)
RULE_CTX = re.compile(r"^\s*in\s+rule\s+([0-9lIO]{1,3}[A-Z]{0,3})\s*,", re.I)
ITEM = re.compile(r"(?:^|\s)\((i{1,3}|iv|v|vi{0,3}|ix|x)\)\s+(?=in\s|for\s|after\s|before\s)")
VERB = re.compile(r"shall\s+be\s+(substituted|inserted|omitted|added)\b")
NAMELY = re.compile(r"namely\s*:?\s*[-—–]*\s*", re.I)
END = re.compile(r"\[\s*F\.?\s*No|\(\d+\)R&S|\bSecretary\b|\(Muhammad")


@dataclass
class SroInstruction:
    amend_id: str
    target_raw: str
    action: str
    new_text: str | None
    pdf_page: int


def fix_digits(token: str) -> str:
    """'8lB' -> '81B', 'l8lA' -> '181A': letters that OCR puts for digits, only in the numeric part."""
    m = re.match(r"([0-9lIO]+)([A-Z]*)$", token)
    if not m:
        return token
    return m.group(1).replace("l", "1").replace("I", "1").replace("O", "0") + m.group(2)


def flat(pages: list[tuple[int, str]]) -> tuple[str, list[tuple[int, int]]]:
    """Join the pages into one string; return it with (offset, pdf_page) marks to find a page by position."""
    text, marks = "", []
    for page, t in pages:
        marks.append((len(text), page))
        text += t + "\n"
    return text, marks


def page_at(marks: list[tuple[int, int]], pos: int) -> int:
    return max((p for off, p in marks if off <= pos), default=marks[0][1])


def instructions(doc_id: str, pages: list[tuple[int, str]]) -> tuple[list[SroInstruction], list[str]]:
    text, marks = flat(pages)
    problems: list[str] = []
    m = START.search(text)
    if not m:
        return [], [f"{doc_id}: 'In the aforesaid Rules,' not found"]
    body = text[m.end():]
    end = END.search(body)
    body = body[: end.start()] if end else body
    ctx = RULE_CTX.match(body)
    if not ctx:
        return [], [f"{doc_id}: no 'in rule N,' after 'In the aforesaid Rules,'"]
    rule = fix_digits(ctx.group(1))
    rest = body[ctx.end():]
    # one instruction, or (i) (ii) ... items each holding one
    starts = [it.start() for it in ITEM.finditer(rest)]
    chunks = [rest[a:b] for a, b in zip(starts, starts[1:] + [len(rest)])] if starts else [rest]
    out: list[SroInstruction] = []
    for n, chunk in enumerate(chunks, start=1):
        chunk = ITEM.sub(" ", chunk, count=1) if starts else chunk
        v = VERB.search(chunk)
        if not v:
            problems.append(f"{doc_id} item {n}: no 'shall be substituted/inserted/omitted/added'")
            continue
        address = re.sub(r"\s+", " ", chunk[: v.start()]).strip(" ,-")
        address = re.sub(r",?\s*the following(?: new [\w-]+)?$", "", address).strip(" ,")
        new = None
        if v.group(1) != "omitted":
            nm = NAMELY.search(chunk, v.end())
            if nm:
                q = chunk[nm.end():]
                a, b = q.find('"'), q.rfind('"')
                new = q[a + 1: b] if 0 <= a < b else q
                new = re.sub(r"\s+", " ", new).strip(" ;-")
                new = re.sub(r'"?;?\s*and$', "", new).strip(' ";')
            else:
                problems.append(f"{doc_id} item {n}: no 'namely' before the new text")
        pos = m.end() + ctx.end() + (starts[n - 1] if starts else 0)
        out.append(SroInstruction(f"{doc_id}/{n}" if len(chunks) > 1 else f"{doc_id}/1",
                                  f"in rule {rule}, {address}", v.group(1), new, page_at(marks, pos)))
    return out, problems
