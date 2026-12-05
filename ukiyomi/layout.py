"""Layout: raw OCR lines -> characters, furigana, blocks and reading order."""
from __future__ import annotations

import math
from typing import Iterable, Optional

from .engines import RawLine, RawWord
from .model import Block, Box, Char, Line, Page
from .textutil import has_kanji, is_fullwidth, kana_ratio

# Settings (in character sizes)
FURIGANA_MAX_RATIO = 0.75   # a furigana is at most 75 % of the size of the text it annotates
FURIGANA_MIN_KANA = 0.6     # ... and made mostly of kana
FURIGANA_MAX_GAP = 0.5      # ... next to the text (gap ≤ 0.5 base character)
FURIGANA_MAX_OVERLAP = 0.6  # ... overlap allowed (in furigana sizes)
JOIN_MIN_SIZE_RATIO = 0.7   # two lines of the same paragraph have close sizes
JOIN_MAX_GAP = 1.0          # largest line spacing (in character sizes)
SENTENCE_MAX_GAP = 2.0      # a sentence still goes from a paragraph to the next line up to this line spacing
LABEL_MAX_CHARS = 8         # a character's name or a title above the text: short, without punctuation...
LABEL_MAX_SIZE_RATIO = 0.9  # ... and in another size than the text,
LABEL_MIN_GAP = 0.6         # ... or set further apart from it than lines of text are
LABEL_PUNCTUATION = set("、。，．,.！？!?「」『』（）()…")
OPENERS, CLOSING = "「『（(〔", "」』）)〕"


# ------------------------------------------------------------------ lines
def _guess_vertical(box: Box, words: list[RawWord], text: str) -> Optional[bool]:
    pts = [box.to_local(w.box.cx, w.box.cy) for w in words if w.text.strip()]
    if len(pts) >= 2:
        sx = max(p[0] for p in pts) - min(p[0] for p in pts)
        sy = max(p[1] for p in pts) - min(p[1] for p in pts)
        if sx or sy:
            return sy > sx
    if len(text.strip()) >= 2:
        return box.h > box.w * 1.2
    return None


def _split_word(word: RawWord, vertical: Optional[bool]) -> list[Char]:
    b, n = word.box, len(word.text)
    if n <= 1:
        return [Char(word.text, b, word.confidence)] if n else []
    chars = []
    for i, ch in enumerate(word.text):
        if vertical:
            step = b.h / n
            cx, cy = b.from_local(0, -b.h / 2 + (i + 0.5) * step)
            box = Box(cx, cy, b.w, step, b.rot)
        else:
            step = b.w / n
            cx, cy = b.from_local(-b.w / 2 + (i + 0.5) * step, 0)
            box = Box(cx, cy, step, b.h, b.rot)
        chars.append(Char(ch, box, word.confidence))
    return chars


def build_line(raw: RawLine) -> Optional[Line]:
    box = raw.box.normalized()
    words = [RawWord(w.text, w.box.normalized(), w.confidence) for w in raw.words if w.text]
    if not words:
        if not raw.text:
            return None
        words = [RawWord(raw.text, box)]
    vertical = _guess_vertical(box, words, raw.text)

    chars: list[Char] = []
    pos = 0
    for w in words:
        wchars = _split_word(w, vertical)
        idx = raw.text.find(w.text, pos)
        if idx > pos and chars and wchars and raw.text[pos:idx].isspace():
            # space between two words (Latin text): added with a box in the gap
            a, b = chars[-1].box, wchars[0].box
            gap = math.hypot(b.cx - a.cx, b.cy - a.cy)
            if vertical:
                sbox = Box((a.cx + b.cx) / 2, (a.cy + b.cy) / 2, box.w, max(gap - (a.h + b.h) / 2, 1.0), box.rot)
            else:
                sbox = Box((a.cx + b.cx) / 2, (a.cy + b.cy) / 2, max(gap - (a.w + b.w) / 2, 1.0), box.h, box.rot)
            chars.append(Char(" ", sbox))
        chars.extend(wchars)
        if idx >= 0:
            pos = idx + len(w.text)
    if not "".join(c.text for c in chars).strip():
        return None
    line = Line(chars, box, vertical)
    assign_cells(line)
    return line


def assign_cells(line: Line) -> None:
    """Splits the line into contiguous cells, one per character.

    OneOCR's boxes start at the right place but are often narrower than the character
    (の, に, は, bold…). So each character takes the space from the start of its box to the start
    of the next one; the last one gets at least the usual width of a character of the line.
    """
    chars = line.chars
    if not chars:
        return
    b = line.box
    vertical = bool(line.vertical)

    def extent(box: Box) -> tuple[float, float]:
        vals = [(b.to_local(x, y)[1] if vertical else b.to_local(x, y)[0]) for x, y in box.corners()]
        return min(vals), max(vals)

    spans = [extent(c.box) for c in chars]
    starts = [s for s, _ in spans]
    pitches = sorted(starts[i + 1] - starts[i] for i in range(len(chars) - 1)
                     if is_fullwidth(chars[i].text) and starts[i + 1] > starts[i])
    pitch = pitches[len(pitches) // 2] if pitches else 0.0
    line_start, line_end = (-b.h / 2, b.h / 2) if vertical else (-b.w / 2, b.w / 2)
    for i, c in enumerate(chars):
        c0 = min(starts[0], line_start) if i == 0 else starts[i]
        if i + 1 < len(chars):
            # the next one starts at the same place (zero-width space…): the cell stops at its box, instead
            # of going to the end of the line and pushing all the next ones there
            c1 = starts[i + 1] if starts[i + 1] > c0 else spans[i][1]
        else:
            c1 = max(spans[i][1], line_end)
            if pitch and is_fullwidth(c.text):
                c1 = max(c1, c0 + 0.95 * pitch)
        c1 = max(c1, spans[i][1], c0 + 1.0)
        mid = (c0 + c1) / 2
        cx, cy = b.from_local(0, mid) if vertical else b.from_local(mid, 0)
        c.cell = Box(cx, cy, b.w, c1 - c0, b.rot) if vertical else Box(cx, cy, c1 - c0, b.h, b.rot)


INK_DELTA = 48          # difference from the background (gray levels) from which a pixel is "ink"
SNAP_WINDOW = 0.45      # search for a boundary within ± 0.45 character of the estimate
MAX_SNAP_ROT = 0.05     # beyond ~3° of slant, the estimated cells are kept


def _runs_of_zero(profile, lo: int, hi: int) -> list[tuple[int, int]]:
    runs, start = [], None
    for k in range(lo, hi):
        if profile[k] == 0:
            start = k if start is None else start
        elif start is not None:
            runs.append((start, k - 1))
            start = None
    if start is not None:
        runs.append((start, hi - 1))
    return runs


def snap_cells_to_ink(line: Line, gray, origin: tuple[int, int] = (0, 0)) -> None:
    """Aligns the boundaries between cells on the empty columns of the image (OCR boxes off by a few
    pixels), and stretches the first and last cells to the end of the ink."""
    import numpy as np
    chars = line.chars
    if not chars or any(c.cell is None for c in chars) or abs(line.box.rot) > MAX_SNAP_ROT:
        return
    vertical = bool(line.vertical)
    ox, oy = origin
    H, W = gray.shape
    l, t, r, b = line.box.bounds()
    pitch = sorted((c.cell.h if vertical else c.cell.w) for c in chars)[len(chars) // 2]
    pad = int(0.6 * max(pitch, 1))
    if vertical:
        x0, x1 = max(int(l - ox), 0), min(int(r - ox) + 1, W)
        y0, y1 = max(int(t - oy) - pad, 0), min(int(b - oy) + pad + 1, H)
    else:
        x0, x1 = max(int(l - ox) - pad, 0), min(int(r - ox) + pad + 1, W)
        y0, y1 = max(int(t - oy), 0), min(int(b - oy) + 1, H)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    strip = gray[y0:y1, x0:x1].astype(np.int16)
    ink = np.abs(strip - int(np.median(strip))) > INK_DELTA
    profile = ink.sum(axis=1 if vertical else 0)
    base = (y0 + oy) if vertical else (x0 + ox)   # screen coordinate of profile[0]
    n = len(profile)

    def bounds(c) -> tuple[float, float]:
        cl, ct, cr, cb = c.cell.bounds()
        return (ct, cb) if vertical else (cl, cr)

    edges = [bounds(chars[0])[0]] + [bounds(c)[1] for c in chars]
    win = SNAP_WINDOW * pitch
    # inner boundaries: center of the empty run closest to the estimate
    for i in range(1, len(chars)):
        est = edges[i]
        lo, hi = max(int(est - win - base), 0), min(int(est + win - base) + 1, n)
        if hi - lo < 2:
            continue
        zeros = _runs_of_zero(profile, lo, hi)
        if zeros:
            s, e = min(zeros, key=lambda z: abs((z[0] + z[1]) / 2 + base - est))
            edges[i] = base + (s + e) / 2 + 0.5
        else:
            seg = profile[lo:hi]
            k = min(range(len(seg)), key=lambda j: (seg[j], abs(lo + j + base - est)))
            edges[i] = base + lo + k + 0.5
    # outer edges: up to the end of the ink (without going past half a cell)
    lo, hi = max(int(edges[0] - win - base), 0), min(int(edges[0] + win - base) + 1, n)
    first = next((k for k in range(lo, hi) if profile[k]), None)
    if first is not None and base + first < edges[0]:
        edges[0] = base + first - 0.5
    lo, hi = max(int(edges[-1] - win - base), 0), min(int(edges[-1] + win - base) + 1, n)
    last = next((k for k in range(hi - 1, lo - 1, -1) if profile[k]), None)
    if last is not None:
        edges[-1] = base + last + 1.5
    for i in range(1, len(edges)):  # keep cells in order and not empty
        edges[i] = max(edges[i], edges[i - 1] + 1.0)
    bx = line.box
    for i, c in enumerate(chars):
        c0, c1 = edges[i], edges[i + 1]
        mid = (c0 + c1) / 2
        if vertical:
            c.cell = Box(bx.cx, mid, bx.w, c1 - c0, bx.rot)
        else:
            c.cell = Box(mid, bx.cy, c1 - c0, bx.h, bx.rot)


# ------------------------------------------------------------------ furigana
def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _furigana_gap(f: Line, base: Line, vertical: bool) -> Optional[float]:
    """Gap between a candidate furigana and a base line, or None if they are not next to each other.

    Measured in the base line's frame, so that its slant does not skew it.
    A slight overlap is accepted: OCR boxes often go a little above the text.
    """
    pts = [base.box.to_local(x, y) for x, y in f.box.corners()]
    lxs, lys = [p[0] for p in pts], [p[1] for p in pts]
    hw, hh = base.box.w / 2, base.box.h / 2
    lo, hi = -FURIGANA_MAX_OVERLAP * f.size, FURIGANA_MAX_GAP * base.size
    if vertical:  # furigana right (or left) of a column; the text goes along y
        if _overlap(min(lys), max(lys), -hh, hh) < 0.5 * (max(lys) - min(lys)):
            return None
        gaps = [min(lxs) - hw, -hw - max(lxs)]
    else:         # furigana above (or below) a line; the text goes along x
        if _overlap(min(lxs), max(lxs), -hw, hw) < 0.5 * (max(lxs) - min(lxs)):
            return None
        gaps = [-hh - max(lys), min(lys) - hh]
    valid = [g for g in gaps if lo <= g <= hi]
    return min(valid, key=abs) if valid else None


def mark_furigana(lines: list[Line]) -> None:
    bases = [l for l in lines if has_kanji(l.text)]
    for f in lines:
        if has_kanji(f.text) or kana_ratio(f.text) < FURIGANA_MIN_KANA:
            continue
        best = None
        for b in bases:
            if b is f or f.size > FURIGANA_MAX_RATIO * b.size:
                continue
            for vertical in ([b.vertical] if b.vertical is not None else [False, True]):
                g = _furigana_gap(f, b, vertical)
                if g is not None and (best is None or abs(g) < best[0]):
                    best = (abs(g), b)
        if best:
            f.is_furigana, f.base = True, best[1]


# ------------------------------------------------------------------ blocks
def _joins(a: Line, b: Line, vertical: bool, max_gap: float = JOIN_MAX_GAP) -> bool:
    """True if b continues a (or the other way round) in the same paragraph."""
    sa, sb = a.size, b.size
    if min(sa, sb) <= 0 or min(sa, sb) / max(sa, sb) < JOIN_MIN_SIZE_RATIO:
        return False
    s = max(sa, sb)
    A, B = a.box.bounds(), b.box.bounds()
    if vertical:  # columns: the next one is to the left
        right, left = (A, B) if a.box.cx >= b.box.cx else (B, A)
        gap = right[0] - left[2]
        aligned = (_overlap(right[1], right[3], left[1], left[3])
                   >= 0.3 * min(right[3] - right[1], left[3] - left[1])) or abs(right[1] - left[1]) <= 1.5 * s
    else:         # lines: the next one is below
        upper, lower = (A, B) if a.box.cy <= b.box.cy else (B, A)
        gap = lower[1] - upper[3]
        aligned = (_overlap(upper[0], upper[2], lower[0], lower[2])
                   >= 0.3 * min(upper[2] - upper[0], lower[2] - lower[0])) or abs(upper[0] - lower[0]) <= 1.5 * s
    first, second = (a, b) if (a.box.cx >= b.box.cx if vertical else a.box.cy <= b.box.cy) else (b, a)
    return -0.3 * s <= gap <= max_gap * s and aligned and not _is_label(first, second, vertical, gap)


def _is_label(first: Line, text: Line, vertical: bool, gap: float) -> bool:
    """True if `first`, just above `text` (to its right in columns), is a character's name or a title rather than
    the start of the paragraph: a short line without punctuation, at most half as long as the text, and in another
    size or further apart than lines of text (name box of a game's dialogue window)."""
    label = first.text.strip()
    if not label or len(label) > LABEL_MAX_CHARS or any(c in LABEL_PUNCTUATION for c in label):
        return False
    if (first.box.h if vertical else first.box.w) > 0.5 * (text.box.h if vertical else text.box.w):
        return False
    s = max(first.size, text.size)
    return min(first.size, text.size) / s < LABEL_MAX_SIZE_RATIO or gap > LABEL_MIN_GAP * s


def reading_order(lines: list[Line], vertical: bool) -> list[Line]:
    """Rows from top to bottom (columns from right to left), then in each row from left to right
    (top to bottom). Two lines whose centers are less than half a size apart are in the same row."""
    def main(l: Line) -> float:
        return -l.box.cx if vertical else l.box.cy

    def sub(l: Line) -> float:
        return l.box.cy if vertical else l.box.cx

    rows: list[list[Line]] = []
    for l in sorted(lines, key=main):
        if rows and abs(main(l) - main(rows[-1][0])) <= 0.5 * max(l.size, rows[-1][0].size):
            rows[-1].append(l)
        else:
            rows.append([l])
    return [l for row in rows for l in sorted(row, key=sub)]


def group_blocks(lines: list[Line]) -> list[Block]:
    n = len(lines)
    parent = list(range(n))
    orient: list[Optional[bool]] = [l.vertical for l in lines]

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            ri, rj = find(i), find(j)
            if ri == rj:
                continue
            oi, oj = orient[ri], orient[rj]
            if oi is not None and oj is not None and oi != oj:
                continue
            v = oi if oi is not None else oj
            if _joins(lines[i], lines[j], bool(v)):
                parent[rj] = ri
                orient[ri] = v

    groups: dict[int, list[Line]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(lines[i])

    blocks = []
    for root, members in groups.items():
        vertical = bool(orient[root])
        for l in members:
            if l.vertical is None:
                l.vertical = vertical
        blocks.append(Block(reading_order(members, vertical), vertical))

    def order(b: Block):
        l, t, r, _ = b.box().bounds()
        return (t, -r if b.vertical else l)

    blocks.sort(key=order)
    return blocks


# ------------------------------------------------------------------ sentence over several blocks
def _ends_open(block: Block) -> bool:
    """The text visibly stops in the middle of a sentence: trailing comma or a quote left open."""
    text = block.text.rstrip()
    opened = sum(text.count(c) for c in OPENERS) - sum(text.count(c) for c in CLOSING)
    return text[-1:] in ("、", "，", ",") or opened > 0


def _follows(a: Block, b: Block) -> bool:
    """True if b continues a's sentence on the next line, when the OCR made two paragraphs of it (slightly wide
    line spacing): line just below (column just to the left), aligned, of the same size, within
    SENTENCE_MAX_GAP; and a filled its line (wrapped text) or ends on a comma or an open
    quote. So a character's name or a title above the text is not glued to it."""
    if a is b or a.vertical != b.vertical:
        return False
    last, first = a.lines[-1], b.lines[0]
    v = a.vertical
    if (first.box.cx >= last.box.cx) if v else (first.box.cy <= last.box.cy):
        return False
    if not _joins(last, first, v, SENTENCE_MAX_GAP):
        return False
    far = 3 if v else 2   # bottom of a column, right of a line
    full = last.box.bounds()[far] >= first.box.bounds()[far] - max(last.size, first.size)
    return full or _ends_open(a)


def sentence_context(blocks: list[Block], block: Block, offset: int, reach: int) -> tuple[Block, int]:
    """Block enlarged to the neighbouring paragraphs that continue the sentence of character `offset` (see _follows),
    and position of this character in the enlarged block. Stops as soon as there are `reach` characters on each side."""
    seen = [block]
    before: list[Block] = []
    cur, n = block, offset
    while n < reach:
        prev = next((b for b in blocks if b not in seen and _follows(b, cur)), None)
        if prev is None:
            break
        before.insert(0, prev)
        seen.append(prev)
        cur, n = prev, n + len(prev.chars)
    after: list[Block] = []
    cur, n = block, len(block.chars) - offset
    while n < reach:
        nxt = next((b for b in blocks if b not in seen and _follows(cur, b)), None)
        if nxt is None:
            break
        after.append(nxt)
        seen.append(nxt)
        cur, n = nxt, n + len(nxt.chars)
    if not before and not after:
        return block, offset
    merged = Block([l for b in (*before, block, *after) for l in b.lines], block.vertical)
    return merged, merged.line_starts[sum(len(b.lines) for b in before)] + offset


# ------------------------------------------------------------------ page
def build_page(raw_lines: Iterable[RawLine], width: int, height: int,
               origin: tuple[int, int] = (0, 0), engine: str = "", ocr_ms: float = 0.0,
               image=None) -> Page:
    """`image` (optional, PIL): the capture, to align the character cells on the ink."""
    ox, oy = origin
    lines = []
    for r in raw_lines:
        if ox or oy:
            r = RawLine(r.text, r.box.translate(ox, oy),
                        [RawWord(w.text, w.box.translate(ox, oy), w.confidence) for w in r.words])
        line = build_line(r)
        if line is not None:
            lines.append(line)
    if image is not None and lines:
        import numpy as np
        gray = np.asarray(image.convert("L"))
        for line in lines:
            snap_cells_to_ink(line, gray, origin)
    mark_furigana(lines)
    blocks = group_blocks([l for l in lines if not l.is_furigana])
    return Page(width, height, origin, blocks, [l for l in lines if l.is_furigana], engine, ocr_ms)
