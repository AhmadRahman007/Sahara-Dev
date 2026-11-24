"""
Table-aware text preparation: tell the model which column header each number sits under.

The field tagger reads plain text, so in a table like

    Account          Profit       Tax        Zakat
    Total            2,167,591    433,518    57,289

it can't see that 433,518 is under "Tax". This step finds table headers and, before every number in the rows below
them, writes its header:

    Total            <Profit> 2,167,591    <Tax> 433,518    <Zakat> 57,289

Nothing is removed and nothing moves inside a value: the original characters are all still there, in order, with
short header hints inserted before cells. linearize() returns the new text and a map from each new character to its
position in the original (-1 for inserted characters), so field spans found in the new text map back exactly.

A header is a line of two or more word cells (cells are separated by two or more spaces) followed by rows of two or
more cells with at least one number. A row's numbers are matched to header cells by position when the cell counts are equal, otherwise by
horizontal overlap (the text keeps the columns' spacing). Text where columns collapsed to single spaces (some OCR) is
left as it was.

The same file is used in training (train_extractor.py) and on the reader service (services/extract/linearize.py);
the two copies must stay identical (checked by services/extract/test_reader.py).
"""
from __future__ import annotations

import re

CELL = re.compile(r"\S+(?: \S+)*")  # cells: runs separated by 2+ spaces
NUM = re.compile(r"^[(\-]?(?:(?:rs|pkr)\.?\s*)?[\d][\d,]*(?:\.\d+)?(?:/-)?\)?$", re.I)
WORDY = re.compile(r"[A-Za-z]")


def _cells(line: str):
    return [(m.start(), m.end(), m.group()) for m in CELL.finditer(line)]


def _is_num(s: str) -> bool:
    return bool(NUM.match(s.strip()))


def _is_header(cells) -> bool:
    return len(cells) >= 2 and sum(_is_num(c[2]) for c in cells) == 0 and all(WORDY.search(c[2]) for c in cells) \
        and all(len(c[2]) <= 30 for c in cells)


def _hint(header: str) -> str:
    return "<" + re.sub(r"\s+", " ", header.strip())[:24] + "> "


def linearize(text: str) -> tuple[str, list[int]]:
    lines = text.split("\n")
    out_parts: list[str] = []
    new_to_orig: list[int] = []
    pos = 0  # start of the current line in the original text
    header = None
    for li, line in enumerate(lines):
        cells = _cells(line)
        inserts: dict[int, str] = {}
        if header is not None:
            nums = [c for c in cells if _is_num(c[2])]
            if not line.strip() or not nums or len(cells) < 2:
                header = None  # the table has ended
            else:
                if len(cells) == len(header):
                    pairs = [(c, h) for c, h in zip(cells, header) if _is_num(c[2])]
                else:
                    pairs = []
                    for c in nums:
                        best, gap = None, 10**9
                        for h in header:
                            overlap = min(c[1], h[1]) - max(c[0], h[0])
                            d = -overlap if overlap > 0 else min(abs(c[0] - h[1]), abs(h[0] - c[1])) + 1
                            if d < gap:
                                best, gap = h, d
                        if best is not None and gap <= 4:
                            pairs.append((c, best))
                for c, h in pairs:
                    inserts[c[0]] = _hint(h[2])
        if header is None and _is_header(cells):
            # a header only if the next non-empty line is a row: two or more cells, at least one a number
            nxt = _cells(next((l for l in lines[li + 1:] if l.strip()), ""))
            if len(nxt) >= 2 and any(_is_num(c[2]) for c in nxt):
                header = cells
                inserts = {}
        for i, ch in enumerate(line):
            if i in inserts:
                out_parts.append(inserts[i])
                new_to_orig.extend([-1] * len(inserts[i]))
            out_parts.append(ch)
            new_to_orig.append(pos + i)
        if li < len(lines) - 1:
            out_parts.append("\n")
            new_to_orig.append(pos + len(line))
        pos += len(line) + 1
    return "".join(out_parts), new_to_orig


def forward_map(new_to_orig: list[int], n_orig: int) -> list[int]:
    """orig position -> new position (for moving training spans into the prepared text)."""
    f = [0] * (n_orig + 1)
    for j, o in enumerate(new_to_orig):
        if o >= 0:
            f[o] = j
    f[n_orig] = len(new_to_orig)
    return f


def back(new_to_orig: list[int], s: int, e: int, n_orig: int) -> tuple[int, int] | None:
    """A span in the prepared text -> the same span in the original (inserted hint characters dropped)."""
    keep = [o for o in new_to_orig[s:e] if o >= 0]
    if not keep:
        return None
    return keep[0], keep[-1] + 1
