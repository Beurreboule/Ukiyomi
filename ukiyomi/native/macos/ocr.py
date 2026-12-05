"""macOS: text recognition engines (macOS 13 Ventura and later, nothing to install).

- "livetext": Live Text, the recognition behind text selection in Photos and Preview (VisionKit). Reads
  vertical Japanese too. It is reached through VisionKit's Objective-C classes, which Apple does not document:
  if a macOS update changes them, Ukiyomi falls back to "vision" with a message.
- "vision"  : the Vision framework (VNRecognizeTextRequest), public and stable, horizontal text only.
"""
from __future__ import annotations

import dataclasses
import functools
import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Optional

from PIL import Image

from ...engines import OcrError, RawLine, RawWord
from ...i18n import tr
from ...model import Box
from ...textutil import has_kanji, is_japanese, is_kanji, kana_ratio

log = logging.getLogger("ukiyomi")

LANGUAGES = ["ja-JP", "en-US"]
TIMEOUT_S = 15.0


def _cgimage(image: Image.Image):
    """PIL image -> CGImage, without encoding it (the pixels are copied once)."""
    import Quartz
    from Foundation import NSData
    img = image.convert("RGBX")
    data = img.tobytes()
    provider = Quartz.CGDataProviderCreateWithCFData(NSData.dataWithBytes_length_(data, len(data)))
    return Quartz.CGImageCreate(img.width, img.height, 8, 32, img.width * 4, Quartz.CGColorSpaceCreateDeviceRGB(),
                                Quartz.kCGImageAlphaNoneSkipLast, provider, None, False,
                                Quartz.kCGRenderingIntentDefault)


def _box(tl, tr_, br, bl, w: int, h: int, flip: bool) -> Box:
    """Normalized corners (0..1) -> Box in pixels; `flip`: Vision's origin is at the bottom left."""
    def px(p):
        return p.x * w, (1 - p.y if flip else p.y) * h
    return Box.from_quad(*px(tl), *px(tr_), *px(br), *px(bl))


# ---------------------------------------------------------------- Live Text (VisionKit)
_LIVE = None


def _live_classes():
    """VisionKit's analyzer classes, loaded once (raises OcrError if this macOS does not have them)."""
    global _LIVE
    if _LIVE is None:
        try:
            import objc
            objc.loadBundle("VisionKit", {}, "/System/Library/Frameworks/VisionKit.framework")
            objc.registerMetaDataForSelector(
                b"VKCImageAnalyzer", b"processRequest:progressHandler:completionHandler:",
                {"arguments": {
                    3: {"callable": {"retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}, 1: {"type": b"d"}}}},
                    4: {"callable": {"retval": {"type": b"v"},
                                     "arguments": {0: {"type": b"^v"}, 1: {"type": b"@"}, 2: {"type": b"@"}}}}}})
            _LIVE = (objc.lookUpClass("VKCImageAnalyzer"), objc.lookUpClass("VKCImageAnalyzerRequest"))
        except Exception as e:  # noqa: BLE001 — ImportError, objc.nosuchclass_error…
            raise OcrError(tr("Live Text is not available on this Mac ({error}).").format(error=e)) from e
    return _LIVE


def _wait(done: threading.Event, timeout: float) -> bool:
    """Waits for a VisionKit answer. It arrives on the main thread: from another thread (the app's OCR thread)
    Qt's event loop delivers it; on the main thread itself (command line), its run loop is turned here."""
    if threading.current_thread() is not threading.main_thread():
        return done.wait(timeout)
    from CoreFoundation import CFRunLoopRunInMode, kCFRunLoopDefaultMode
    end = time.monotonic() + timeout
    while not done.is_set() and time.monotonic() < end:
        CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.02, False)
    return done.is_set()


def _centred(words: list[RawWord], line_box: Box) -> list[RawWord]:
    """Live Text's character boxes are about centred on the characters, but their widths vary a lot (from half a
    character to more than one, on lines with furigana above all). Ukiyomi's cells run from the start of a box
    to the start of the next one, and were then off by up to half a character: pointing at a character gave its
    neighbour. Each character box is widened here to halfway to its neighbours, so the cells are centred on the
    characters. Words of several letters (Latin text) keep their own edges."""
    if len(words) < 2:
        return words
    lb = line_box.normalized()
    pts = [lb.to_local(w.box.cx, w.box.cy) for w in words]
    spread = [max(p[k] for p in pts) - min(p[k] for p in pts) for k in (0, 1)]
    k = 1 if spread[1] > spread[0] else 0                  # along the line: x (horizontal) or y (vertical)
    pos = [p[k] for p in pts]
    if any(b <= a for a, b in zip(pos, pos[1:])):
        return words                                        # not one after the other: left as they are
    boxes = [w.box.normalized() for w in words]
    half = [(b.h if k else b.w) / 2 for b in boxes]
    single = [len(w.text) == 1 for w in words]
    out = []
    for i, w in enumerate(words):
        lo = (pos[i - 1] + pos[i]) / 2 if i and single[i - 1] and single[i] else pos[i] - half[i]
        hi = (pos[i] + pos[i + 1]) / 2 if i + 1 < len(words) and single[i] and single[i + 1] else pos[i] + half[i]
        mid = (lo + hi) / 2
        cx, cy = lb.from_local(*((pts[i][0], mid) if k else (mid, pts[i][1])))
        b = boxes[i]
        box = Box(cx, cy, b.w, hi - lo, lb.rot) if k else Box(cx, cy, hi - lo, b.h, lb.rot)
        out.append(RawWord(w.text, box, w.confidence))
    return out


def _ink(gray, x0: float, x1: float, y0: float, y1: float):
    """Inked pixels of a part of the image (rows × columns, from x0 and y0): dark on light or light on dark."""
    import numpy as np
    band = gray[max(int(y0), 0):max(int(y1), 1), max(int(x0), 0):max(int(x1), 1)]
    if band.size == 0:
        return None
    diff = np.abs(np.arange(256) - int(_quantile(band, 0.5))).astype(np.uint8)[band]   # away from the paper
    return diff > max(30, 0.45 * _quantile(diff, 0.995))


def _quantile(values, q: float) -> float:
    """np.quantile(values, q) of values from 0 to 255 (a grey image), without sorting them: by their counts."""
    import numpy as np
    below = np.cumsum(np.bincount(values.ravel(), minlength=256))
    at = q * (values.size - 1)
    lo, hi = int(np.floor(at)), int(np.ceil(at))
    vlo, vhi = (int(np.searchsorted(below, k, side="right")) for k in (lo, hi))   # the lo-th and hi-th smallest
    return vlo + (at - lo) * (vhi - vlo)


def _ink_columns(gray, x0: float, x1: float, y0: float, y1: float):
    """Columns of a horizontal line that hold ink (middle of the line only: furigana above or below left out),
    from x0."""
    h = y1 - y0
    ink = _ink(gray, x0, x1, y0 + 0.2 * h, y0 + 0.7 * h)
    return None if ink is None else ink.any(axis=0)


def _clearance(ink):
    """For each column, its distance to the nearest inked column."""
    import numpy as np
    n, big = len(ink), 10 ** 6
    idx = np.arange(n)
    left = np.maximum.accumulate(np.where(ink, idx, -big))
    right = np.minimum.accumulate(np.where(ink, idx, big)[::-1])[::-1]
    return np.minimum(idx - left, right - idx)


def _stretches(ink, gap: float) -> list[tuple[int, int]]:
    """(start, end) of the runs of ink parted by blanks at least `gap` wide (a speaker's name and its line…)."""
    import numpy as np
    cols = np.flatnonzero(ink)
    if not len(cols):
        return []
    cuts = np.flatnonzero(np.diff(cols) > gap)
    starts = [int(cols[0])] + [int(cols[i + 1]) for i in cuts]
    ends = [int(cols[i]) + 1 for i in cuts] + [int(cols[-1]) + 1]
    return list(zip(starts, ends))


def _phases(clr, cs, s0: int, s1: int, ps):
    """Best phase of a grid over the stretch [s0, s1), for each pitch of `ps` at once: its edges as far from the
    ink as can be. Arrays, one value per pitch: (score, number of edges, phase, edges between two glyphs); the
    score is below 0 where the glyphs cannot be told apart at that pitch."""
    import numpy as np
    L = len(clr)
    ps = np.asarray(ps, dtype=float)
    phase = 0.5 * np.arange(int(np.ceil(ps.max() / 0.5)))          # 0, 0.5, 1… below each pitch
    K = int((s1 - s0) // ps.min()) + 3          # edges: a pitch with fewer has its last slots past s1, empty
    P = ps[:, None, None]
    B = s0 - P + phase[None, :, None] + P * np.arange(K)[None, None, :]    # edges, the first one before s0
    Bi = np.clip(np.round(B), 0, L - 1).astype(int)
    inside = np.clip(Bi, s0, s1)
    inked = (cs[inside[..., 1:]] - cs[inside[..., :-1]]) > 0          # slot i: from edge i to edge i + 1
    used = np.zeros_like(Bi, dtype=bool)                              # edges of slots that hold ink
    used[..., :-1] |= inked
    used[..., 1:] |= inked
    between = np.zeros_like(used)
    between[..., 1:-1] = inked[..., :-1] & inked[..., 1:]             # between two glyphs
    c = np.minimum(clr[Bi], 0.15 * P)                                 # a wider blank earns no more
    n = used.sum(-1)
    mean = (c * used).sum(-1) / np.maximum(n, 1)
    low = np.where(used, c, np.inf).min(-1)
    score = (mean + low) / ps[:, None]                                # low: a lone glyph is centred in its slot
    nb = between.sum(-1)
    on_ink = ((c == 0) & between).sum(-1)
    score[on_ink > 0.1 * nb + (nb >= 4)] = -1        # glyphs cut: not this phase (two glyphs may touch)
    first = inked.argmax(-1)
    span = inked.shape[-1] - inked[..., ::-1].argmax(-1) - first
    score[inked.sum(-1) < 0.85 * span] = -1                           # holes between glyphs: not an even pitch
    score[phase[None, :] >= ps[:, None]] = -np.inf                    # phases of the larger pitches only
    i = score.argmax(1)
    q = np.arange(len(ps))
    return score[q, i], n[q, i], phase[i], nb[q, i]


def _fit_grid(ink, p0: float) -> Optional[tuple[float, list[tuple[float, float]], list[tuple[int, int]]]]:
    """Japanese set in a book, a game…: every character takes the same width. Finds that pitch (near p0) and,
    for each stretch of the line (parted by wide blanks: after 「名前：」, a tab…), the phase whose edges fall in
    the middle of the blanks between glyphs. (pitch, the slots that hold ink, the stretches left off the grid:
    a speaker's name in another font…), or None when no grid fits (proportional text, Latin letters)."""
    import numpy as np
    clr = _clearance(ink).astype(float)
    cs = np.concatenate([[0], np.cumsum(ink)])
    parts = _stretches(ink, 0.75 * p0)
    if not parts:
        return None
    total = max(int(cs[-1]), 1)
    amount = np.array([float(cs[s1] - cs[s0]) for s0, s1 in parts])[:, None]

    def fit(ps):
        """For each pitch of `ps`: how well the grid fits the line (-inf: not at all), and each stretch's phase."""
        found = [np.stack(_phases(clr, cs, s0, s1, ps)) for s0, s1 in parts]
        score, n, phase, nb = (np.stack([f[k] for f in found]) for k in range(4))    # stretches × pitches
        kept = score >= 0
        off = (amount * ~kept).sum(0)
        weight = (n * kept).sum(0)
        value = (score * n * kept).sum(0) / np.maximum(weight, 1) * (1 - 0.5 * off / total)   # most on the grid
        # no run of 4 glyphs to show the pitch, or most of the line off the grid
        value[~kept.any(0) | ((nb * kept).max(0) < 3) | (off > 0.3 * total)] = -np.inf
        return value, kept, phase

    ps = np.arange(0.75 * p0, 1.25 * p0, 1.0)
    value, kept, phase = fit(ps)
    i = int(value.argmax())
    if value[i] == -np.inf:
        return None
    best, p = float(value[i]), float(ps[i])
    found = [phase[k, i] if kept[k, i] else None for k in range(len(parts))]
    fine = np.arange(p - 1.0, p + 1.0, 0.2)                           # finer
    value, kept, phase = fit(fine)
    i = int(value.argmax())
    if value[i] > best:
        p = float(fine[i])
        found = [phase[k, i] if kept[k, i] else None for k in range(len(parts))]
    slots, off = [], []
    for (s0, s1), f in zip(parts, found):
        if f is None:
            off.append((s0, s1))
            continue
        a = s0 - p + float(f)
        while a < s1:
            lo, hi = int(np.clip(round(a), s0, s1)), int(np.clip(round(a + p), s0, s1))
            if cs[hi] - cs[lo] > 0:
                slots.append((max(a, 0.0), a + p))
            a += p
    return p, slots, off


# Which slot holds which character is told by their shapes too: each character is drawn with the Mac's own
# Japanese fonts (a book's Mincho, a game's Gothic) and compared with the ink of each slot.
_FONTS = ("/System/Library/Fonts/ヒラギノ明朝 ProN.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc")
_GRAIN = 8          # shapes compared as 8 × 8 squares, blurred: the same glyph in another font still matches
_NO_FONT = 0.6      # likeness of every character to every slot when no font could be loaded
_INK_WEIGHT = 0.3   # unlike amounts of ink (、 and 橋) make a character less like a slot
# _align's costs, in cells of the grid and likeness
_DRIFT = 0.1        # Live Text's distance to a slot: little weight, its boxes may be a whole cell off
_BEND = 0.5         # a change of that distance from one character to the next: Live Text drifts smoothly
_SKIP = 0.5         # a slot left out: a glyph Live Text did not read (「心」は read 「炭は)
_STAY = 1.0         # a character kept in its own box: no glyph of its own on the grid (a name in another font)
_MAX_STAY, _MAX_SKIP = 6, 3     # in a row, between two characters placed
_NAME = 8           # a speaker's name before "：" has at most this many characters
_SAID = 0.2         # likeness the line without the name must win by (_on_grid)…
_SAID_TRY = 0.6     # …tried only when the whole line's characters do not look this much like their glyphs
# glyphs Live Text did not read (slots left empty): read again by Vision, with the characters around
_AROUND = 2         # characters placed read with them, on either side
_READ_CELL = 40     # pixels a cell is enlarged to, at least, to be read again
_MAX_READS = 24     # holes read again per capture at most (about 25 ms each)


@functools.lru_cache(maxsize=1)
def _fonts() -> tuple:
    """The fonts of _FONTS this Mac has, loaded once (none: the slots are given by Live Text's places alone)."""
    from PIL import ImageFont
    out = []
    for path in _FONTS:
        try:
            out.append(ImageFont.truetype(path, 96))
        except OSError:
            pass
    return tuple(out)


@functools.lru_cache(maxsize=512)
def _pool(size: int):
    """8 × size: averages a cell's `size` pixels (rows or columns) on 48, blurs them (σ: a twelfth of the cell)
    and averages them on 8."""
    import numpy as np
    edges = np.linspace(0, size, 49)
    x = np.arange(size)
    area = np.clip(np.minimum(edges[1:, None], x + 1) - np.maximum(edges[:-1, None], x), 0, None)   # 48 × size
    d = np.arange(48)
    blur = np.exp(-((d[:, None] - d[None, :]) ** 2) / (2 * 4.0 ** 2))                              # 48 × 48
    box = np.kron(np.eye(_GRAIN), np.ones(48 // _GRAIN))                                           # 8 × 48
    return box @ blur @ area


def _shape(cell):
    """A cell's ink (bool, rows × columns) -> 8 × 8 blurred, zero mean, unit length: two compare by a dot product."""
    import numpy as np
    v = (_pool(cell.shape[0]) @ cell.astype(float) @ _pool(cell.shape[1]).T).ravel()
    v -= v.mean()
    norm = float(np.linalg.norm(v))
    return v / norm if norm else v


@functools.lru_cache(maxsize=4096)
def _glyph(ch: str) -> tuple:
    """The character drawn by each font, on its em square: ((shape, share of the square inked), …)."""
    import numpy as np
    from PIL import ImageDraw
    out = []
    for font in _fonts():
        im = Image.new("L", (96, 96), 0)
        ImageDraw.Draw(im).text((48, 48), ch, fill=255, font=font, anchor="mm")
        ink = np.asarray(im) > 128
        out.append((_shape(ink), float(ink.mean())))
    return tuple(out)


def _shapes(words: list[RawWord], slots: list[tuple[float, float]], gray, x0: float, x1: float, y0: float,
            y1: float, p: float):
    """How much each character looks like the glyph of each slot (slots from x0): n × m, about -1 to 1."""
    import numpy as np
    n, m = len(words), len(slots)
    glyphs = [_glyph(w.text) for w in words]
    ink = _ink(gray, x0, x1, y0, y1)
    if not glyphs[0] or ink is None:
        return np.full((n, m), _NO_FONT)
    k = max(int(round(p)), 1)
    if len(ink) > k:                        # the line's body: the p rows with the most ink (furigana left out)
        rows = np.concatenate([[0], np.cumsum(ink.sum(1))])
        top = int((rows[k:] - rows[:-k]).argmax())
        ink = ink[top:top + k]
    cells = [ink[:, max(int(round(a)), 0):max(int(round(b)), 0)] for a, b in slots]
    D = np.array([_shape(c) if c.size else np.zeros(_GRAIN * _GRAIN) for c in cells])
    ds = np.array([float(c.mean()) if c.size else 0.0 for c in cells])
    ds = ds / max(float(np.median(ds)), 1e-3)
    best = None
    for f in range(len(glyphs[0])):
        C = np.array([g[f][0] for g in glyphs])
        dg = np.array([g[f][1] for g in glyphs])
        dg = dg / max(float(np.median(dg)), 1e-3)
        unlike = np.minimum(np.abs(np.log((dg[:, None] + 0.05) / (ds[None, :] + 0.05))), 3.0)
        s = C @ D.T - _INK_WEIGHT * unlike
        best = s if best is None else np.maximum(best, s)
    return best


def _align(spans: list[tuple[float, float]], slots: list[tuple[float, float]], p: float,
           like) -> list[Optional[int]]:
    """Each character (its box from Live Text: `spans`, start and end) to a slot, in order: to the slot whose
    glyph it looks like (`like`, from _shapes), with a distance to where Live Text put it that changes little
    along the line. Live Text's boxes may be a whole cell off for many characters (after a box twice too wide),
    but they drift smoothly. Slots may be left out (a glyph Live Text did not read); a character may keep its
    own box (None: a glyph off the grid)."""
    import numpy as np
    n, m = len(spans), len(slots)
    if not m:
        return [None] * n
    mid = np.array([(a + b) / 2 for a, b in slots])
    lo, hi = (np.array([s[k] for s in spans], float)[:, None] for k in (0, 1))
    # Live Text's distance, in cells: from the middle of the slot to the box. None inside it: a box two cells
    # wide (it holds a glyph Live Text left out, 稲刈り read 穏り) may be on either of them.
    off = (np.maximum(lo - mid[None, :], 0) - np.maximum(mid[None, :] - hi, 0)) / p
    fit = (1 - like) + _DRIFT * np.minimum(np.abs(off), 2.0)
    # cost[i, pad + j]: best placing of characters 0..i with i in slot j (the last placed); to start with, i is
    # the first one placed. Columns 0..pad - 1: no slot (before the first one).
    pad = _MAX_SKIP + 1
    cost = np.full((n, pad + m), np.inf)
    cost[:, pad:] = _STAY * np.arange(n)[:, None] + _SKIP * np.arange(m)[None, :] + fit
    was = np.zeros((n, pad + m))
    was[:, pad:] = off
    # the moves from the character placed before: di - 1 characters kept in their boxes, dj - 1 slots left out
    di, dj = (a.ravel() for a in np.meshgrid(np.arange(1, _MAX_STAY + 2), np.arange(1, _MAX_SKIP + 2),
                                             indexing="ij"))
    extra = (_STAY * (di - 1) + _SKIP * (dj - 1))[:, None]
    cols = pad - dj[:, None] + np.arange(m)[None, :]                       # column of the slot placed before
    move = np.full((n, m), -1)                                              # -1: the first one placed
    for i in range(1, n):
        ok = np.flatnonzero(di <= i)
        k, c = (i - di[ok])[:, None], cols[ok]
        tries = cost[k, c] + _BEND * np.abs(off[i][None, :] - was[k, c]) + extra[ok]
        best = tries.argmin(0)
        here = tries[best, np.arange(m)] + fit[i]
        better = np.flatnonzero(here < cost[i, pad:])
        cost[i, pad + better] = here[better]
        move[i, better] = ok[best[better]]
    total = cost[:, pad:] + _STAY * (n - 1 - np.arange(n))[:, None] + _SKIP * (m - 1 - np.arange(m))[None, :]
    i, j = (int(x) for x in np.unravel_index(int(total.argmin()), total.shape))
    out: list[Optional[int]] = [None] * n
    while True:
        out[i] = j
        mv = int(move[i, j])
        if mv < 0:
            return out
        i, j = i - int(di[mv]), j - int(dj[mv])


def _speaker(words: list[RawWord]) -> int:
    """Number of words of a speaker's name and its colon at the start of a line (ミラー：そっか。, 42：通う), 0 if
    none."""
    for i, w in enumerate(words[1:_NAME + 1], 1):
        if w.text in ("：", ":"):
            return i + 1
    return 0


def _in_order(words: list[RawWord]) -> bool:
    return all(b.box.cx > a.box.cx for a, b in zip(words, words[1:]))


@dataclass
class _Hole:
    """Slots of a line left empty between two characters placed one after the other: glyphs Live Text did not
    read (or read as one with a neighbour: 「稲作」 read 「集」). `at`: where their characters go in the line's words; `boxes`: their cells; the part of the image to
    read again (x0, y0, x1, y1), with the `before` and `after` characters placed around them."""
    at: int
    boxes: list[Box]
    x0: float
    y0: float
    x1: float
    y1: float
    before: int
    after: int


def _holes(out: list[RawWord], match: list[Optional[int]], slots: list[tuple[float, float]], start: float,
           p: float, lb: Box) -> list[_Hole]:
    """The runs of empty slots of a line on the grid, each read again later (_fill) with up to _AROUND characters
    placed on either side: alone, a glyph is often not read at all."""
    at = {j: i for i, j in enumerate(match) if j is not None}
    n, m = len(out), len(slots)
    _x0, y0, _x1, y1 = lb.bounds()
    holes = []
    j = 0
    while j < m:
        if j in at:
            j += 1
            continue
        k = j
        while k < m and k not in at:
            k += 1
        before = at[j - 1] if j else -1
        after = at[k] if k < m else n
        # between two characters placed one after the other only: at the ends of a line, slots hold rules, the
        # edge of a label, a glyph cut by the capture…
        if 0 <= before and after < n and after == before + 1:
            ref = out[before].box
            boxes = [Box(start + (a + b) / 2, ref.cy, b - a, ref.h) for a, b in slots[j:k]]
            lo, hi = j, k - 1                               # the slots read: theirs and neighbours' in a row
            while j - lo < _AROUND and lo > 0 and lo - 1 in at and slots[lo][0] - slots[lo - 1][1] < 0.5 * p:
                lo -= 1
            while hi - k + 1 < _AROUND and hi + 1 < m and hi + 1 in at and \
                    slots[hi + 1][0] - slots[hi][1] < 0.5 * p:
                hi += 1
            holes.append(_Hole(after, boxes, start + slots[lo][0], y0, start + slots[hi][1], y1,
                               j - lo, hi - k + 1))
        j = k
    return holes


def _grid(words: list[RawWord], lb: Box, gray) -> Optional[tuple[list[RawWord], list[Optional[float]],
                                                                  list[_Hole]]]:
    """_on_grid for one try: (the characters in their slots, how much each looks like its glyph: None for one
    kept off the grid, the slots left empty), or None."""
    x0, y0, x1, y1 = lb.bounds()
    p0 = (x1 - x0) / len(words)
    start = max(x0 - 0.5 * p0, 0.0)
    end = x1 + 0.5 * p0
    ink = _ink_columns(gray, start, end, y0, y1)
    if ink is None or not ink.any():
        return None
    grid = _fit_grid(ink, p0)
    if grid is None:
        return None
    p, slots, _off = grid
    centres = [w.box.cx - start for w in words]
    like = _shapes(words, slots, gray, start, end, y0, y1, p)
    spans = [(w.box.cx - w.box.w / 2 - start, w.box.cx + w.box.w / 2 - start) for w in words]
    match = _align(spans, slots, p, like)
    placed = [i for i, j in enumerate(match) if j is not None]
    if len(placed) < 0.6 * len(words):
        return None                                         # most of the line off the grid: left as it is
    n = len(words)
    out: list[RawWord] = []
    for w, j in zip(words, match):
        if j is not None:
            a, b = slots[j]
            out.append(RawWord(w.text, Box(start + (a + b) / 2, w.box.cy, b - a, w.box.h), w.confidence))
        else:
            out.append(w)
    # characters kept off the grid (a name in another font, figures…): their own boxes, unless these overlap
    # the slots around them; then less Live Text's drift there (none at the ends of the line: its boxes start
    # and end with the ink)
    drift = {-1: 0.0, n: 0.0}
    drift.update((i, centres[i] - sum(slots[match[i]]) / 2) for i in placed)
    own = _centred(words, lb)
    i = 0
    while i < n:
        if match[i] is not None:
            i += 1
            continue
        k = next((k for k in range(i, n) if match[k] is not None), n)       # characters i..k - 1 kept off
        lo = start + slots[match[i - 1]][1] if i else -float("inf")
        hi = start + slots[match[k]][0] if k < n else float("inf")
        overlap = not all(lo < own[r].box.cx < hi for r in range(i, k))
        for r in range(i, k):
            b = own[r].box
            if overlap:
                d = drift[i - 1] + (drift[k] - drift[i - 1]) * (r - i + 1) / (k - i + 1)
                b = Box(b.cx - d, b.cy, b.w, b.h, b.rot)
            out[r] = RawWord(words[r].text, b, words[r].confidence)
        i = k
    if not _in_order(out):
        return None                                         # not one after the other any more
    return (out, [None if j is None else float(like[i, j]) for i, j in enumerate(match)],
            _holes(out, match, slots, start, p, lb))


def _likeness(likes: list[Optional[float]]) -> float:
    return sum(x or 0.0 for x in likes) / max(len(likes), 1)


def _on_grid(words: list[RawWord], line_box: Box, gray) -> Optional[list[RawWord]]:
    r = _placed(words, line_box, gray)
    return None if r is None else r[0]


def _placed(words: list[RawWord], line_box: Box, gray) -> Optional[tuple[list[RawWord], list[_Hole]]]:
    """Live Text's character boxes do not follow the ink: they lie end to end with estimated widths (in steps of
    about a sixth of a character), so a box drifts from its glyph, up to a whole character. On a horizontal line
    of single characters set at an even pitch, each character gets instead the slot of its glyph, found in the
    image (_fit_grid). A line that starts with a speaker's name (ミラー：) is tried without it as well: the name
    is often smaller than what is said, and its pitch would be forced on the whole line. That try wins when its
    characters look clearly more like their glyphs (its pitch is found on fewer glyphs: on a short line, a wrong
    one may fit too). (the characters in their cells, the slots left empty to read again), or None: not such a
    line."""
    if gray is None or len(words) < 4 or any(len(w.text) != 1 for w in words):
        return None
    lb = line_box.normalized()
    if abs(lb.rot) > 0.02 or lb.h > lb.w:
        return None
    whole = _grid(words, lb, gray)
    name = _speaker(words)
    if name and len(words) - name >= 4 and (whole is None or _likeness(whole[1][name:]) < _SAID_TRY):
        a, x1 = words[name].box.normalized().bounds()[0], lb.bounds()[2]
        said = _grid(words[name:], Box((a + x1) / 2, lb.cy, x1 - a, lb.h, lb.rot), gray)
        if said is not None and (whole is None or _likeness(said[1]) > _likeness(whole[1][name:]) + _SAID):
            out = _centred(words, lb)[:name] + said[0]      # the name keeps its own boxes
            if _in_order(out):
                return out, [dataclasses.replace(h, at=h.at + name) for h in said[2]]
    return None if whole is None else (whole[0], whole[2])


def _around(image: Image.Image, hole: _Hole) -> Optional[Image.Image]:
    """The part of the image around a hole, to read again: enlarged, with a margin of the page's own background
    (a glyph at the very edge is often not read)."""
    import numpy as np
    crop = image.crop((int(hole.x0), int(max(hole.y0, 0)), int(round(hole.x1)), int(round(hole.y1))))
    if not crop.width or not crop.height:
        return None
    crop = crop.convert("RGB")
    bg = tuple(int(v) for v in np.median(np.asarray(crop).reshape(-1, 3), axis=0))
    cell = hole.boxes[0].w
    m = int(cell)
    part = Image.new("RGB", (crop.width + 2 * m, crop.height + 2 * m), bg)
    part.paste(crop, (m, m))
    scale = min(3, max(1, math.ceil(_READ_CELL / max(cell, 1.0))))
    return part.resize((part.width * scale, part.height * scale), Image.LANCZOS) if scale > 1 else part


def _read_again(image: Image.Image, holes: list[_Hole], reader) -> list[str]:
    """The text around each hole, read by `reader` (an engine), each part of the image on its own (read together,
    one under the other, parts set at other sizes are read worse, and not faster): the tallest line read in it,
    furigana are read as lines of their own."""
    out = []
    for hole in holes:
        part = _around(image, hole)
        lines = reader.recognize(part) if part is not None else []
        out.append("".join(max(lines, key=lambda l: l.box.normalized().h).text.split()) if lines else "")
    return out


def _fill(words: list[RawWord], hole: _Hole, read: str) -> list[RawWord]:
    """The line's words with the hole's glyphs, as read again around it: only where that reading lines up with
    the characters around (the same number of characters in their place), which are corrected too (稲刈り read
    穏り by Live Text: read again 稲刈り)."""
    import difflib
    known = [w.text for w in words[hole.at - hole.before:hole.at]] + ["\0"] * len(hole.boxes) + \
            [w.text for w in words[hole.at:hole.at + hole.after]]
    got: list[Optional[str]] = [None] * len(known)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, known, list(read), autojunk=False).get_opcodes():
        if op == "replace" and i2 - i1 == j2 - j1 and "\0" in known[i1:i2]:
            got[i1:i2] = read[j1:j2]
    holes = range(hole.before, hole.before + len(hole.boxes))
    if all(got[k] is None for k in holes):
        return words
    out = list(words)
    for k, ch in enumerate(got):
        if ch is not None and k not in holes:              # a neighbour read again otherwise
            i = hole.at - hole.before + k - (k > holes[-1]) * len(hole.boxes)
            out[i] = RawWord(ch, words[i].box, words[i].confidence)
    filled = [RawWord(got[k], b) for k, b in zip(holes, hole.boxes) if got[k] is not None]
    return out[:hole.at] + filled + out[hole.at:]


def _body(line: RawLine, gray) -> Optional[tuple[float, float, float, float, float]]:
    """The part of the image holding a horizontal line's characters without their furigana: the rows of one
    character's height with the most ink, a little more on each side. (x0, y0, x1, y1, character size), or None
    for a line that is not one of single Japanese characters with kanji."""
    import numpy as np
    words = line.words
    if gray is None or len(words) < 2 or not has_kanji(line.text) or any(len(w.text) != 1 for w in words) or \
            any("a" <= c.lower() <= "z" for c in line.text):    # English beside: read worse in a band alone
        return None
    lb = line.box.normalized()
    if abs(lb.rot) > 0.02 or lb.h > lb.w:
        return None
    x0, y0, x1, y1 = lb.bounds()
    p = min(float(np.median([w.box.normalized().w for w in words])), y1 - y0)
    top = y0 - 0.3 * p
    ink = _ink(gray, x0, x1, top, y1 + 0.3 * p)
    k = max(int(round(p)), 1)
    if ink is None or len(ink) <= k:
        return None
    rows = np.concatenate([[0], np.cumsum(ink.sum(1))])
    t = top + int((rows[k:] - rows[:-k]).argmax())
    return max(x0 - 0.5 * p, 0.0), max(t - 0.12 * p, 0.0), x1 + 0.5 * p, t + 1.12 * p, p


def _ruby_windows(words: list[RawWord], gray, body) -> list[tuple[int, int]]:
    """The characters of a line to read again without their furigana: the kanji under or over a furigana (a piece
    of ink of a kana's size just above or below the line's band), with _RUBY_AROUND characters on each side.
    (first, last) index of each run, runs apart from each other."""
    import numpy as np
    x0, y0, x1, y1, p = body
    pieces = []
    for z0, z1 in ((y0 - 0.55 * p, y0 + 0.02 * p), (y1 - 0.02 * p, y1 + 0.55 * p)):    # above, below
        ink = _ink(gray, x0, x1, z0, z1)
        if ink is None or not ink.any():
            continue
        cols = np.flatnonzero(ink.any(0))
        cuts = np.flatnonzero(np.diff(cols) > 0.3 * p)
        for a, b in zip(np.concatenate([[0], cuts + 1]), np.concatenate([cuts, [len(cols) - 1]])):
            c0, c1 = int(cols[a]), int(cols[b]) + 1
            rows = np.flatnonzero(ink[:, c0:c1].any(1))
            if c1 - c0 >= 0.2 * p and rows[-1] - rows[0] + 1 >= 0.15 * p:
                pieces.append((x0 + c0, x0 + c1))
    under = set()
    for a, b in pieces:
        for i, w in enumerate(words):
            box = w.box.normalized()
            if box.cx - box.w / 2 < b and a < box.cx + box.w / 2 and is_kanji(w.text):
                under.add(i)
    runs: list[list[int]] = []
    for i in sorted(under):
        lo, hi = max(i - _RUBY_AROUND, 0), min(i + _RUBY_AROUND, len(words) - 1)
        if runs and lo <= runs[-1][1] + 1:
            runs[-1][1] = max(runs[-1][1], hi)
        else:
            runs.append([lo, hi])
    return [(a, b) for a, b in runs]


def _like_glyph(ch: str, cell) -> Optional[float]:
    """How much a cell's ink (bool) looks like the character drawn by the Mac's fonts (as _shapes), or None."""
    glyphs = _glyph(ch)
    if not glyphs or cell is None or not cell.size or not cell.any():
        return None
    shape, ds = _shape(cell), float(cell.mean())
    return max(float(g @ shape) - _INK_WEIGHT * min(abs(math.log((dg + 0.05) / (ds + 0.05))), 3.0)
               for g, dg in glyphs)


_SWAP_LIKE = 0.3      # a character read again in the kanji band looks at least this much like its glyph…
_SWAP_LESS = 0.15     # …and not much less than Live Text's (alike kanji: 窯 and 空 score about the same)


def _swap(words: list[RawWord], again: str, gray, y0: float, y1: float) -> list[RawWord]:
    """The line's words with the characters read again (`again`, its kanji band alone) where that reading lines
    up with them, one for one: kanji only, when the glyph in the character's cell looks like the new one about as
    much as like Live Text's or more (練習, read 練沓 in the band alone: kept; 窯手 read again 空手: taken)."""
    import difflib
    old = [w.text for w in words]
    out = None
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, list(again), autojunk=False).get_opcodes():
        if op != "replace" or i2 - i1 != j2 - j1:
            continue
        for i, ch in zip(range(i1, i2), again[j1:j2]):
            if not (is_japanese(ch) and is_japanese(old[i]) and (is_kanji(ch) or is_kanji(old[i]))):
                continue                # kanji misread only (Latin letters, signs: read alike with furigana)
            b = words[i].box.normalized()
            cell = _ink(gray, b.cx - b.w / 2, b.cx + b.w / 2, y0, y1)
            new_like, old_like = _like_glyph(ch, cell), _like_glyph(old[i], cell)
            if new_like is not None and old_like is not None and new_like >= max(_SWAP_LIKE, old_like - _SWAP_LESS):
                out = out or list(words)
                out[i] = RawWord(ch, words[i].box, words[i].confidence)
    return words if out is None else out


_RUBY_AROUND = 2      # characters read again with a kanji under or over furigana, on each side
_RUBY_SIZE = 0.75     # furigana are at most this size of the text they annotate (as layout.FURIGANA_MAX_RATIO)
_RUBY_INSIDE = 0.6    # share of a line of kana inside a line of kanji's box that makes it its furigana


def _without_inner_furigana(lines: list[RawLine]) -> list[RawLine]:
    """Live Text gives some furigana as lines of their own (いなさく under 「稲作」) inside the box of the line they
    annotate: the page layout, which takes furigana next to their line, kept them as text, and pointing at the
    lower part of 稲作 gave い or な. They are left out: that part of the screen is the line's own."""
    def inside(a: Box, b: Box) -> float:
        ax0, ay0, ax1, ay1 = a.bounds()
        bx0, by0, bx1, by1 = b.bounds()
        common = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
        return common / max(a.w * a.h, 1.0)

    def flat(line: RawLine) -> Optional[Box]:
        b = line.box.normalized()
        return b if abs(b.rot) <= 0.02 and b.w > b.h else None

    bases = [(line, flat(line)) for line in lines if has_kanji(line.text) and flat(line) is not None]
    out = []
    for line in lines:
        box, text = flat(line), "".join(line.text.split())
        if box is not None and text and not has_kanji(text) and kana_ratio(text) >= 0.6 and any(
                b is not line and box.h <= _RUBY_SIZE * bb.h and inside(box, bb) >= _RUBY_INSIDE
                for b, bb in bases):
            continue
        out.append(line)
    return out


class LiveTextEngine:
    name = "livetext"
    snap_to_ink = False     # cells already placed (_on_grid, _centred); blank columns would cut い, は, う… in two

    def __init__(self) -> None:
        analyzer, self._request = _live_classes()
        self._analyzer = analyzer.alloc().init()
        self._reader = None         # Vision, to read again what Live Text left out (False: not available)
        self._warm = threading.Thread(target=self._start_reader, name="vision-warm-up", daemon=True)

    def _ask(self, image: Image.Image):
        """Sends the image to Live Text; its answer is taken by _answer (other work can be done meanwhile)."""
        from AppKit import NSImage
        w, h = image.size
        ns = NSImage.alloc().initWithCGImage_size_(_cgimage(image), (w, h))
        request = self._request.alloc().initWithImage_requestType_(ns, 1)   # 1: text
        request.setLocales_(LANGUAGES)
        done, out = threading.Event(), {}

        def finished(analysis, error) -> None:
            out["analysis"], out["error"] = analysis, error
            done.set()

        self._analyzer.processRequest_progressHandler_completionHandler_(request, lambda _progress: None, finished)
        return done, out, (w, h)

    @staticmethod
    def _answer(asked) -> list[tuple[str, Box, list[RawWord]]]:
        """Live Text's lines of an image sent by _ask, as it gives them: (text, box, character boxes laid end to
        end)."""
        done, out, (w, h) = asked
        if not _wait(done, TIMEOUT_S):
            raise OcrError(tr("Live Text did not answer in time."))
        if out["analysis"] is None:
            raise OcrError(str(out["error"] or "Live Text failed"))
        lines = []
        for line in out["analysis"].allLines() or []:
            q = line.quad()
            words = []
            for child in line.children() or []:
                c = child.quad()
                words.append(RawWord(str(child.string()), _box(c.topLeft(), c.topRight(), c.bottomRight(),
                                                               c.bottomLeft(), w, h, False)))
            box = _box(q.topLeft(), q.topRight(), q.bottomRight(), q.bottomLeft(), w, h, False)
            lines.append((str(line.string()), box, words))
        return lines

    def _live(self, image: Image.Image) -> list[tuple[str, Box, list[RawWord]]]:
        return self._answer(self._ask(image))

    def recognize(self, image: Image.Image) -> list[RawLine]:
        if self._warm.ident is None:
            self._warm.start()
        import numpy as np
        gray = np.asarray(image.convert("L"))
        lines, holes = [], []
        for text, box, words in self._live(image):
            placed = _placed(words, box, gray)
            if placed is None:
                lines.append(RawLine(text, box, _centred(words, box)))
            else:
                lines.append(RawLine(text, box, placed[0]))
                holes.extend((len(lines) - 1, hole) for hole in placed[1])
        bodies = None
        try:
            bodies = self._ask_bodies(image, gray, lines)          # read by Live Text while Vision reads the holes
        except OcrError:
            log.warning("reading the kanji again without furigana failed", exc_info=True)
        holes = sorted(holes[:_MAX_READS], key=lambda x: (x[0], -x[1].at))   # last first: `at` stays true
        reads = self._read_holes(image, [h for _k, h in holes])
        if bodies is not None:
            try:
                self._swap_bodies(bodies, gray, lines)            # same characters: the holes' places stay true
            except OcrError:
                log.warning("reading the kanji again without furigana failed", exc_info=True)
        for (k, hole), read in zip(holes, reads):
            words = _fill(lines[k].words, hole, read)
            if words is not lines[k].words:
                lines[k] = RawLine("".join(w.text for w in words), lines[k].box, words)
        return _without_inner_furigana(lines)

    def _ask_bodies(self, image: Image.Image, gray, lines: list[RawLine]):
        """Furigana set close to their kanji are read with them by Live Text (主食 under しゅしょく read 声食,
        苗を田んぼ read 煎を思んぼ). The kanji under or over furigana are read again by Live Text without them:
        the band of the line's characters only, with _RUBY_AROUND characters on each side (_ruby_windows), all
        the parts one under the other in one image, sent to Live Text here. (the parts, where
        each is in the image, the request), or None when no kanji has furigana."""
        parts = []
        for k, line in enumerate(lines):
            body = _body(line, gray)
            if body is not None:
                parts.extend((k, i0, i1, body) for i0, i1 in _ruby_windows(line.words, gray, body))
        if not parts:
            return None
        crops = []
        for k, i0, i1, (_x0, y0, _x1, y1, p) in parts:
            a, b = lines[k].words[i0].box.normalized(), lines[k].words[i1].box.normalized()
            crops.append(image.crop((int(max(a.cx - a.w / 2 - 0.3 * p, 0)), int(y0),
                                     int(round(b.cx + b.w / 2 + 0.3 * p)), int(round(y1)))))
        gap = int(max(body[4] for *_i, body in parts))
        page = Image.new("RGB", (max(c.width for c in crops) + 2 * gap, sum(c.height + gap for c in crops) + gap),
                         "white")
        spans, y = [], gap
        for c in crops:
            page.paste(c.convert("RGB"), (gap, y))
            spans.append((y, y + c.height))
            y += c.height + gap
        return parts, spans, self._ask(page)

    def _swap_bodies(self, bodies, gray, lines: list[RawLine]) -> None:
        """Live Text's answer for the parts sent by _ask_bodies: a kanji read otherwise replaces the first one
        when the glyph in its cell looks like it too (_swap). The lines keep as many characters, in their cells."""
        parts, spans, asked = bodies
        read: dict[int, list[tuple[float, str]]] = {}
        for text, box, _words in self._answer(asked):
            b = box.normalized()
            for i, (a, z) in enumerate(spans):
                if a <= b.cy < z:
                    read.setdefault(i, []).append((b.cx, text))
        for i, (k, i0, i1, (_x0, y0, _x1, y1, _p)) in enumerate(parts):
            again = "".join("".join(t.split()) for _cx, t in sorted(read.get(i, [])))
            words = lines[k].words
            if len(words) <= i1:
                continue
            part = _swap(words[i0:i1 + 1], again, gray, y0, y1)
            if [w.text for w in part] != [w.text for w in words[i0:i1 + 1]]:
                words = words[:i0] + part + words[i1 + 1:]
                lines[k] = RawLine("".join(w.text for w in words), lines[k].box, words)

    def _read_holes(self, image: Image.Image, holes: list[_Hole]) -> list[str]:
        """Glyphs left out by Live Text (「心」は read 「炭は): the text around each hole, read again by Vision
        ("" for each when Vision is not available or fails)."""
        if not holes:
            return []
        self._warm.join()
        if not self._reader:
            return [""] * len(holes)
        try:
            return _read_again(image, holes, self._reader)
        except Exception:       # noqa: BLE001 - a read again that fails leaves the holes as they were
            return [""] * len(holes)

    def _start_reader(self) -> None:
        """Vision opened and run once (its first read takes about 250 ms more), while Live Text reads."""
        try:
            reader = VisionEngine()
            img = Image.new("RGB", (240, 80), "white")
            from PIL import ImageDraw, ImageFont
            try:
                font = ImageFont.truetype(_FONTS[-1], 40)
            except OSError:
                font = ImageFont.load_default()
            ImageDraw.Draw(img).text((20, 20), "日本語", fill="black", font=font)
            reader.recognize(img)
            self._reader = reader
        except Exception:       # noqa: BLE001 - no Vision: holes left as they are
            self._reader = False

# ---------------------------------------------------------------- Vision
class VisionEngine:
    name = "vision"

    def __init__(self) -> None:
        try:
            import Vision
        except ImportError as e:
            raise OcrError(tr("The text recognition of macOS is not available ({error}).").format(error=e)) from e
        request = Vision.VNRecognizeTextRequest.alloc().init()
        supported, _err = request.supportedRecognitionLanguagesAndReturnError_(None)
        if "ja-JP" not in (supported or []):
            raise OcrError(tr("The text recognition of this macOS cannot read Japanese (macOS 13 or later needed)."))
        self._vision = Vision

    def recognize(self, image: Image.Image) -> list[RawLine]:
        from Foundation import NSMakeRange
        V = self._vision
        request = V.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(V.VNRequestTextRecognitionLevelAccurate)
        request.setRecognitionLanguages_(LANGUAGES)
        request.setUsesLanguageCorrection_(True)       # fewer misread kanji (剣道, not 突手 or 或道)
        handler = V.VNImageRequestHandler.alloc().initWithCGImage_options_(_cgimage(image), {})
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise OcrError(str(error))
        w, h = image.size
        lines = []
        for obs in request.results() or []:
            candidates = obs.topCandidates_(1)
            if not candidates:
                continue
            best = candidates[0]
            text = str(best.string())
            words = []
            for i, ch in enumerate(text):      # one box per character (Japanese has no spaces between words)
                if ch.isspace():
                    continue
                r, _err = best.boundingBoxForRange_error_(NSMakeRange(i, 1), None)
                if r is not None:
                    words.append(RawWord(ch, _box(r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft(),
                                                  w, h, True), float(best.confidence())))
            b = obs.boundingBox()
            box = Box((b.origin.x + b.size.width / 2) * w, (1 - b.origin.y - b.size.height / 2) * h,
                      b.size.width * w, b.size.height * h)
            lines.append(RawLine(text, box, words))
        return lines


# best first: open_engine() goes on to the next one if the one asked for does not start
ENGINES = {"livetext": LiveTextEngine, "vision": VisionEngine}


def ocr_engines() -> dict:
    return dict(ENGINES)


def live_text_available() -> bool:
    try:
        _live_classes()
        return True
    except OcrError:
        return False


def ocr_ready() -> bool:
    """True once macOS lets Ukiyomi see the screen (Screen Recording): the text recognition itself needs no
    setup step."""
    from .system import screen_readable
    return screen_readable()


def ocr_summary() -> str:
    from .system import screen_readable
    return (f"Live Text {'available' if live_text_available() else 'missing'}, Vision available; "
            f"Screen Recording {'allowed' if screen_readable() else 'NOT allowed'}")


def ocr_fallback_note() -> str:
    """Live Text did not start: Vision reads instead."""
    return tr("Live Text of macOS is not available: Ukiyomi uses the Vision framework, which does not read "
              "vertical text.")


def ocr_row():
    """"Text recognition" line of the setup check window: the Screen Recording permission first (without it
    nothing is read), then the engine."""
    from ...setup_check import BAD, OK, WARN, Row
    from .system import ask_screen_access, screen_access_text, screen_readable
    if not screen_readable():
        def allow() -> str:
            ask_screen_access()
            return tr("Once Ukiyomi is turned on in System Settings, restart Ukiyomi (lantern › Quit, then open "
                      "it again).")
        return Row("ocr", BAD, tr("Text recognition"), screen_access_text(), [(tr("Allow screen access"), allow)])
    if live_text_available():
        return Row("ocr", OK, tr("Text recognition"), tr("Ready (Live Text of macOS)."))
    return Row("ocr", WARN, tr("Text recognition"), ocr_fallback_note())
