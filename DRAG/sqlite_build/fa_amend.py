"""Parse an amending section of a Finance Act (e.g. FA 2026 s.5, 'Amendments of the Income Tax Ordinance, 2001')
into one record per instruction, and resolve each to the provision it changes. Deterministic; no LLM.

The Act's own layout (FA 2026, Gazette print):
  (44) in the First Schedule,—
        (a) in Part I,—
             (i) in Division I, in clause (2), for the Table, the following shall be substituted, namely:— ―TABLE ...‖;
  - items nest by numbering style: (1) (a) (i) (A) (1) ...; a level is recognised by the marker being the next in
    its sequence ((h) -> (i) is a letter, (iv) -> (v) a roman numeral), or the first of a new deeper level
  - new or old text is quoted ―like this‖ (other prints: “like this”); markers inside quotes are new law, not items
  - a leaf item holds one or more instructions: "... shall be substituted / inserted / omitted / added"
Amendments are attached to the provision they change, never merged into its text (Laiba's decision).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

OPEN, CLOSE = "―“", "‖”"
HEADER = re.compile(r"THE GAZETTE OF PAKISTAN", re.I)
PAGE_MARK = re.compile(r"^===== pdf page (\d+) \(printed (\S+)\) =====$")
MARKER = re.compile(r"^\s*\((\d{1,2}|[a-z]{1,2}|[ivxl]{1,5}|[A-Z])\)\s+")
# what an instruction item starts with; text inside quotes ("(a) on account of death ...") does not
INSTRUCTION_START = re.compile(r"(?:[Ii]n|for|after|before|against|at|the\s+(?:words?|expression|figure)|clauses?\s|"
                               r"sections?\s|sub-?sections?\s|sub-?entry|Division\s|entry|paragraph|S\.\s*No|Sr\.|rules?\s)")
# an instruction beyond doubt: a preposition then a legal address word ("(c) after S. No. 2, ...",
# "(d) against S. No. 10, in column (3)"); used where an unclosed quote in the source would otherwise swallow the
# rest of an item (FA 2026 (33)(a)). Quoted law ("(a) on account of death", "(2) For the purposes of") never matches.
STRONG_INSTRUCTION = re.compile(r"(?:in|In|for|after|before|against)\s+(?:the\s+)?(?:omitted\s+)?(?:S\.\s*No|Sr\.\s*No|"
                                r"sub-?sections?|clauses?|sections?|Division|Part|paragraph|sub-?paragraph|column|"
                                r"entry|sub-?entry|words?|expression|figure|proviso|heading|Table|Explanation|rules?)\b")
VERB = re.compile(r"shall\s+be\s+(substituted|inserted|omitted|added)\b")
ORDINALS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth",
            "Eleventh", "Twelfth", "Thirteenth"]
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11,
         "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16, "xvii": 17, "xviii": 18, "xix": 19, "xx": 20}


@dataclass
class Item:
    marker: str
    kind: str                       # digit | alpha | roman | upper
    page: int
    printed: str
    path: tuple = ()                # ("44", "a", "i")
    lines: list = field(default_factory=list)
    children: list = field(default_factory=list)
    parent: "Item | None" = None
    numbering_note: str = ""


@dataclass
class Instruction:
    amend_id: str                   # FA2026/s5/44/a/i  (+ "#2" for a second instruction in the same item)
    path: tuple
    page: int
    printed: str
    target_raw: str                 # the item chain outside quotes: "in the First Schedule, in Part I, in Division I, ..."
    action: str
    old_words: str | None
    new_text: str | None
    mode: str                       # how old/new were read (for the record)
    quotes_balanced: bool
    notes: list = field(default_factory=list)


# ---------- text ----------

def section_lines(pages: list[tuple[int, str, str]], start: re.Pattern, end: re.Pattern) -> list[tuple[int, str, str]]:
    """(pdf_page, printed, line) for every line from the line matching `start` up to (not including) `end`;
    the Gazette running header line of each page is dropped."""
    out, on = [], False
    for pdf_page, printed, text in pages:
        for line in text.splitlines():
            if HEADER.search(line):
                continue
            if not on and start.search(line):
                on = True
            elif on and end.search(line):
                return out
            if on:
                out.append((pdf_page, printed, line.rstrip()))
    return out


def pages_from_dump(text: str) -> list[tuple[int, str, str]]:
    """Read a find_text.py --pages dump back into (pdf_page, printed, raw_text) (used by the tests)."""
    pages, cur = [], None
    for line in text.splitlines():
        m = PAGE_MARK.match(line)
        if m:
            cur = [int(m.group(1)), m.group(2), []]
            pages.append(cur)
        elif cur is not None:
            cur[2].append(line)
    return [(p, pp, "\n".join(ls)) for p, pp, ls in pages]


def outside_quotes(s: str) -> str:
    depth, out = 0, []
    for ch in s:
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def quote_spans(s: str) -> list[tuple[int, int, str]]:
    """Outermost quoted spans (start, end, text) in s; an unclosed quote runs to the end."""
    spans, depth, begin = [], 0, None
    for i, ch in enumerate(s):
        if ch in OPEN:
            if depth == 0:
                begin = i
            depth += 1
        elif ch in CLOSE and depth:
            depth -= 1
            if depth == 0:
                spans.append((begin, i + 1, s[begin + 1:i]))
    if depth and begin is not None:
        spans.append((begin, len(s), s[begin + 1:]))
    return spans


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# ---------- numbering ----------

def kinds_of(m: str) -> list[str]:
    k = []
    if m.isdigit():
        k.append("digit")
    if m in ROMAN:
        k.append("roman")
    if re.fullmatch(r"[a-z]{1,2}", m):
        k.append("alpha")
    if re.fullmatch(r"[A-Z]", m):
        k.append("upper")
    return k


def is_next(kind: str, last: str, m: str) -> bool:
    if kind == "digit":
        return m.isdigit() and int(m) == int(last) + 1
    if kind == "roman":
        return m in ROMAN and ROMAN[m] == ROMAN.get(last, -9) + 1
    if kind == "alpha":
        if len(last) == 1 and m == chr(ord(last) + 1):
            return True
        if len(last) == 2 and last[0] == last[1] and m == chr(ord(last[0]) + 1):
            return True                                     # (aa) -> (b)
        return len(last) == 1 and m == last * 2            # (a) -> (aa): a sibling inserted later
    if kind == "upper":
        return len(m) == 1 and len(last) == 1 and ord(m) == ord(last) + 1
    return False


FIRST = {"digit": "1", "alpha": "a", "roman": "i", "upper": "A"}


def build_tree(lines: list[tuple[int, str, str]]) -> tuple[list[Item], list[str], list[Item]]:
    """Items of the section, nested by numbering. Returns (top-level items, numbering problems, all items)."""
    root = Item("", "", 0, "")
    stack: list[Item] = [root]       # stack[k] = open item at depth k
    problems: list[str] = []
    every: list[Item] = []
    depth_q = 0
    cur = root
    for page, printed, line in lines:
        m = MARKER.match(line)
        accepted = None
        if m:
            rest = line[m.end():]
            instr = INSTRUCTION_START.match(rest)
            # inside quotes a marker is new law, unless it is the next item of an open level and reads like an instruction
            # (an unclosed quote in the source must not swallow the rest of the section)
            strict = depth_q > 0
            mk = m.group(1)
            strong = STRONG_INSTRUCTION.match(rest)
            for lvl in range(len(stack) - 1, 0, -1):          # innermost first: is it the next marker of an open level?
                it = stack[lvl]
                if it.kind in kinds_of(mk) and is_next(it.kind, it.marker, mk) and instr and (not strict or strong):
                    accepted = (lvl, it.kind, "")
                    break
            if accepted is None and strict and strong and len(stack) > 1:
                # an unclosed quote: a sibling at the innermost open level of the same numbering style
                lvl = next((l for l in range(len(stack) - 1, 0, -1) if stack[l].kind in kinds_of(mk)), None)
                if lvl is not None:
                    note = "" if is_next(stack[lvl].kind, stack[lvl].marker, mk) else f"({mk}) follows ({stack[lvl].marker})"
                    accepted = (lvl, stack[lvl].kind, note)
            if accepted is None and instr and not strict:
                kinds = kinds_of(mk)
                first = next((k for k in ("digit", "alpha", "roman", "upper") if k in kinds and FIRST[k] == mk), None)
                if first and not (len(stack) == 1 and first != "digit"):
                    accepted = (len(stack), first, "")
                elif len(stack) > 1:
                    # irregular numbering in the source ((a), (c), (c) ...): a sibling at the innermost level of that style
                    lvl = next((l for l in range(len(stack) - 1, 0, -1) if stack[l].kind in kinds), None)
                    if lvl is not None:
                        prev = stack[lvl].marker
                        accepted = (lvl, stack[lvl].kind, f"({mk}) follows ({prev})")
        if accepted:
            lvl, kind, note = accepted
            if depth_q:
                problems.append(f"p{page}: quote still open when item ({m.group(1)}) starts; closed there")
                cur.numbering_note = (cur.numbering_note + "; quote not closed").strip("; ")
                depth_q = 0
            del stack[lvl:]
            parent = stack[-1]
            key = m.group(1)
            if any(c.marker == key for c in parent.children):          # printed twice ((33)(c), (45)(c)(vi)): keep both
                key = f"{key}~{1 + sum(1 for c in parent.children if c.marker == key)}"
            it = Item(m.group(1), kind, page, printed, parent.path + (key,), [line[m.end():]], parent=parent,
                      numbering_note=note)
            if note:
                problems.append(f"p{page}: numbering irregular at {'/'.join(it.path)}: {note}")
            parent.children.append(it)
            stack.append(it)
            every.append(it)
            cur = it
            text = line[m.end():]
        else:
            cur.lines.append(line)
            text = line
        for ch in text:
            if ch in OPEN:
                depth_q += 1
            elif ch in CLOSE:
                depth_q = max(0, depth_q - 1)
    return root.children, problems, every


# ---------- instructions ----------

def own_text(it: Item) -> str:
    return norm(" ".join(it.lines))


def chain_context(it: Item) -> str:
    """The words of the ancestors (outside quotes): "in the First Schedule, in Part I, ..."."""
    parts, p = [], it.parent
    while p is not None and p.marker:
        parts.append(norm(outside_quotes(own_text(p))).rstrip("—–-:, "))
        p = p.parent
    return ", ".join(reversed(parts))


# "after the word ―ship‖ ...": the quote right after "after/before the word(s)/expression/figure" is an anchor;
# "after the semicolon at the end, the word ―and‖ shall be added": the quote is the new word
ANCHOR_BEFORE = re.compile(r"\b(?:after|before)\s+the\s+(?:words?|expression|figures?)\s*$", re.I)


def instructions(it: Item, act: str = "FA2026", section: str = "s5") -> list[Instruction]:
    text = own_text(it)
    balanced = text.count("―") + text.count("“") == text.count("‖") + text.count("”")
    quotes = quote_spans(text)
    verbs = [m for m in VERB.finditer(text) if not any(a <= m.start() < b for a, b, _ in quotes)]
    res = []
    prev_end = 0
    base = f"{act}/{section}/" + "/".join(it.path)
    ctx = chain_context(it)
    for n, v in enumerate(verbs):
        nxt = verbs[n + 1].start() if n + 1 < len(verbs) else len(text)
        before = [q for q in quotes if prev_end <= q[0] < v.start()]
        # only a quote that directly follows the verb ("shall be substituted, namely:— ―...‖") belongs to it
        after = [q for q in quotes if v.end() <= q[0] < nxt
                 and re.fullmatch(r"[\s,;:.—–-]*(?:namely)?[\s,;:.—–-]*", text[v.end():q[0]])][:1]
        action = v.group(1)
        old = new = None
        mode = ""
        if action == "substituted":
            if len(before) >= 2:
                old, new, mode = before[-2][2], before[-1][2], "for ―old‖ ... ―new‖"
            elif len(before) == 1 and after:
                old, new, mode = before[0][2], after[0][2], "for ―old‖ ... namely ―new‖"
            elif after:
                new, mode = after[0][2], "whole: the following shall be substituted ―new‖"
            elif len(before) == 1:
                new, mode = before[0][2], "the ... ―new‖ shall be substituted (no old words quoted)"
        elif action in ("inserted", "added"):
            if len(before) >= 2:
                old, new, mode = before[-2][2], before[-1][2], "after ―anchor‖ ... ―new‖"
            elif len(before) == 1 and after:
                old, new, mode = before[0][2], after[0][2], "after ―anchor‖ ... namely ―new‖"
            elif len(before) == 1:
                lead = text[prev_end:before[0][0]]
                if ANCHOR_BEFORE.search(lead):
                    old, mode = before[0][2], "after ―anchor‖; the new text is not quoted (e.g. a comma)"
                else:
                    new, mode = before[0][2], "the ... ―new‖ shall be added"
            elif after:
                new, mode = after[0][2], "the following ... namely ―new‖"
        elif action == "omitted":
            if before:
                old, mode = before[-1][2], "―old‖ shall be omitted"
            else:
                mode = "whole provision omitted"
        # the target is read from the item's words up to this verb, so a second instruction of the same item
        # ("..., and thereafter the following proviso shall be added") keeps the item's address
        clause = norm(outside_quotes(text[:v.end()]))
        target_raw = ", ".join(x for x in (ctx, clause) if x)
        res.append(Instruction(base + (f"#{n + 1}" if len(verbs) > 1 else ""), it.path, it.page, it.printed,
                               target_raw, action, norm(old) if old else None, new.strip() if new else None, mode,
                               balanced))
        prev_end = (after[-1][1] if after else v.end())
    return res


def parse_section(lines, act="FA2026", section="s5"):
    tops, problems, every = build_tree(lines)
    out = []
    for it in every:
        ins = instructions(it, act, section)
        if it.children:
            if ins:
                problems.append(f"p{it.page}: item {'/'.join(it.path)} has sub-items and also an instruction of its own")
            continue
        if not ins:
            problems.append(f"p{it.page}: item {'/'.join(it.path)} has no 'shall be substituted/inserted/omitted/added'")
        out.extend(ins)
    return tops, out, problems


# ---------- target ----------

REF = re.compile(
    r"\b(?P<sch>" + "|".join(ORDINALS) + r")\s+Schedule\b"
    r"|\bPart\s*-?\s*(?P<part>[IVXL]+)\b"
    r"|\bDivision\s+(?P<div>[IVXL]+[A-Z]{0,3})\b"
    r"|\bsub-?(?:sections?|rules?)\s+\((?P<sub>\w{1,4})\)"
    r"|\bclauses?\s+\((?P<clause>\w{1,5})\)"
    r"|\b(?:sections?|rules?)\s+\(?(?P<sec>\d{1,3}[A-Z]{0,3})\)?"     # the Rules: rule 81B, sub-rule (9)
)


def target_candidates(target_raw: str, prefix: str = "ITO") -> list[str]:
    """Provision ids for the words, deepest first: 'in section 79, in sub-section (1), in clause (b)' ->
    [ITO/s79/ss1, ITO/s79]; 'in the First Schedule, in Part I, in Division I' -> [ITO/sch1/pI/divI, ITO/sch1/pI, ITO/sch1];
    'in section 2, after clause (1A)' -> [ITO/s2/ss1A, ITO/s2] (definitions are rows of section 2)."""
    st = {}
    for m in REF.finditer(target_raw):
        k = m.lastgroup
        v = m.group(k)
        if k == "sch":
            st = {"sch": ORDINALS.index(v.title()) + 1}
        elif k == "sec" and "sch" not in st:
            st = {"sec": v}
        elif k in ("part", "div") and "sch" in st:
            st[k] = v
            if k == "part":
                st.pop("div", None)
        elif k == "sub" and "sec" in st:
            st["sub"] = v
        elif k == "clause":
            st.setdefault("clause", v)
    ids = []
    if "sch" in st:
        base = f"{prefix}/sch{st['sch']}"
        if "part" in st and "div" in st and "clause" in st:
            ids.append(f"{base}/p{st['part']}/div{st['div']}/cl{st['clause']}")     # Division I, clause (2)
        if "part" in st and "div" in st:
            ids.append(f"{base}/p{st['part']}/div{st['div']}")
        if "part" in st and "clause" in st and "div" not in st:
            ids.append(f"{base}/p{st['part']}/cl{st['clause']}")                 # Second Schedule, Part I, clause (57)
        if "part" in st:
            ids.append(f"{base}/p{st['part']}")
        ids.append(base)
    elif "sec" in st:
        base = f"{prefix}/s{st['sec']}"
        if "sub" in st:
            ids.append(f"{base}/ss{st['sub']}")
        if st["sec"] == "2" and "clause" in st:
            ids.append(f"{base}/ss{st['clause']}")
        ids.append(base)
    return ids
