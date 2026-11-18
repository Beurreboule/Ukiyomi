"""Modèle de données : cadres, caractères, lignes, blocs et page OCR.

Toutes les coordonnées sont en pixels écran (origine de la capture déjà ajoutée).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Box:
    """Rectangle éventuellement tourné : centre, largeur, hauteur, rotation (radians)."""
    cx: float
    cy: float
    w: float
    h: float
    rot: float = 0.0

    @staticmethod
    def from_quad(x1, y1, x2, y2, x3, y3, x4, y4) -> "Box":
        """Quadrilatère (haut-gauche, haut-droit, bas-droit, bas-gauche) -> Box."""
        cx = (x1 + x2 + x3 + x4) / 4
        cy = (y1 + y2 + y3 + y4) / 4
        w = (math.hypot(x2 - x1, y2 - y1) + math.hypot(x3 - x4, y3 - y4)) / 2
        h = (math.hypot(x4 - x1, y4 - y1) + math.hypot(x3 - x2, y3 - y2)) / 2
        return Box(cx, cy, w, h, math.atan2(y2 - y1, x2 - x1))

    def normalized(self) -> "Box":
        """Même rectangle, avec une rotation ramenée entre -45° et +45° (largeur/hauteur échangées si besoin)."""
        k = round(self.rot / (math.pi / 2))
        w, h = (self.h, self.w) if k % 2 else (self.w, self.h)
        return Box(self.cx, self.cy, w, h, self.rot - k * math.pi / 2)

    # --- repère local : axe x le long de la largeur, axe y le long de la hauteur
    @property
    def ux(self) -> tuple[float, float]:
        return math.cos(self.rot), math.sin(self.rot)

    @property
    def uy(self) -> tuple[float, float]:
        return -math.sin(self.rot), math.cos(self.rot)

    def to_local(self, x: float, y: float) -> tuple[float, float]:
        dx, dy = x - self.cx, y - self.cy
        (ax, ay), (bx, by) = self.ux, self.uy
        return dx * ax + dy * ay, dx * bx + dy * by

    def from_local(self, lx: float, ly: float) -> tuple[float, float]:
        (ax, ay), (bx, by) = self.ux, self.uy
        return self.cx + lx * ax + ly * bx, self.cy + lx * ay + ly * by

    def corners(self) -> list[tuple[float, float]]:
        hw, hh = self.w / 2, self.h / 2
        return [self.from_local(dx, dy) for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]

    def bounds(self) -> tuple[float, float, float, float]:
        """Rectangle englobant aligné sur les axes : (gauche, haut, droite, bas)."""
        pts = self.corners()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        lx, ly = self.to_local(x, y)
        return abs(lx) <= self.w / 2 + margin and abs(ly) <= self.h / 2 + margin

    def translate(self, ox: float, oy: float) -> "Box":
        return Box(self.cx + ox, self.cy + oy, self.w, self.h, self.rot)

    def to_dict(self) -> dict:
        return {"cx": round(self.cx, 1), "cy": round(self.cy, 1), "w": round(self.w, 1),
                "h": round(self.h, 1), "rot": round(self.rot, 4)}


@dataclass
class Char:
    text: str
    box: Box
    confidence: Optional[float] = None
    synthetic: bool = False  # espace ajoutée par la mise en page, absente de l'image
    cell: Optional[Box] = None  # case occupée dans la ligne (sans trou avec les voisins), pour survol et surlignage

    @property
    def area(self) -> Box:
        return self.cell or self.box


@dataclass(eq=False)
class Line:
    chars: list[Char]
    box: Box
    vertical: Optional[bool]  # None = indéterminé (ligne d'un seul caractère)
    is_furigana: bool = False
    base: Optional["Line"] = field(default=None, repr=False)  # ligne annotée, pour les furigana

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.chars)

    @property
    def size(self) -> float:
        """Taille d'un caractère : hauteur d'une ligne horizontale, largeur d'une colonne."""
        if self.vertical is None:
            return min(self.box.w, self.box.h)
        return self.box.w if self.vertical else self.box.h

    def axis(self, x: float, y: float) -> float:
        """Position du point le long du sens de lecture, dans le repère de la ligne."""
        lx, ly = self.box.to_local(x, y)
        return ly if self.vertical else lx

    def cross(self, x: float, y: float) -> float:
        """Distance du point à l'axe de la ligne (perpendiculaire au sens de lecture)."""
        lx, ly = self.box.to_local(x, y)
        return abs(lx) if self.vertical else abs(ly)

    def char_at(self, x: float, y: float) -> int:
        """Indice du caractère sous le point (ou le plus proche le long de la ligne)."""
        p = self.axis(x, y)
        best_i, best_d = 0, math.inf
        for i, c in enumerate(self.chars):
            a = c.area
            cp = self.axis(a.cx, a.cy)
            half = (a.h if self.vertical else a.w) / 2
            if cp - half <= p < cp + half and not c.synthetic:
                return i
            d = abs(p - cp)
            if d < best_d:
                best_i, best_d = i, d
        return best_i


@dataclass(eq=False)
class Block:
    """Paragraphe : lignes consécutives lues à la suite (le texte continue d'une ligne à l'autre)."""
    lines: list[Line]
    vertical: bool
    chars: list[Char] = field(default_factory=list)
    line_starts: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.chars:
            self._index()

    def _index(self) -> None:
        from .textutil import is_latin_alnum
        self.chars, self.line_starts = [], []
        for line in self.lines:
            if self.chars and line.chars:
                prev, nxt = self.chars[-1].text, line.chars[0].text
                if is_latin_alnum(prev[-1:]) and is_latin_alnum(nxt[:1]):
                    b = self.chars[-1].box
                    self.chars.append(Char(" ", Box(b.cx, b.cy, 0, 0, b.rot), synthetic=True))
            self.line_starts.append(len(self.chars))
            self.chars.extend(line.chars)

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.chars)

    def offset(self, line_index: int, char_index: int) -> int:
        return self.line_starts[line_index] + char_index

    def text_from(self, offset: int, max_len: int = 20) -> str:
        return "".join(c.text for c in self.chars[offset:offset + max_len])

    def span(self, offset: int, length: int) -> list[Char]:
        return [c for c in self.chars[offset:offset + length] if not c.synthetic]

    def box(self) -> Box:
        xs0, ys0, xs1, ys1 = zip(*(l.box.bounds() for l in self.lines))
        l, t, r, b = min(xs0), min(ys0), max(xs1), max(ys1)
        return Box((l + r) / 2, (t + b) / 2, r - l, b - t)


@dataclass
class Hit:
    block: Block
    offset: int  # indice du caractère survolé dans block.chars

    @property
    def char(self) -> Char:
        return self.block.chars[self.offset]

    def text(self, max_len: int = 20) -> str:
        return self.block.text_from(self.offset, max_len)


@dataclass
class Page:
    width: int
    height: int
    origin: tuple[int, int]
    blocks: list[Block]
    furigana: list[Line]
    engine: str = ""
    ocr_ms: float = 0.0
    _where: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._where = {id(line): (b, i) for b in self.blocks for i, line in enumerate(b.lines)}

    def hit(self, x: float, y: float) -> Optional[Hit]:
        """Caractère sous le point écran (x, y), ou None."""
        best = None
        for b in self.blocks:
            for li, line in enumerate(b.lines):
                if line.box.contains(x, y, margin=0.2 * line.size):
                    d = line.cross(x, y) / max(line.size, 1.0)
                    if best is None or d < best[0]:
                        best = (d, b, li, line)
        if best:
            _, b, li, line = best
            return Hit(b, b.offset(li, line.char_at(x, y)))
        # survol d'un furigana : on renvoie le caractère de base correspondant
        for f in self.furigana:
            if f.base is not None and f.box.contains(x, y, margin=0.2 * f.size):
                loc = self._where.get(id(f.base))
                if loc:
                    b, li = loc
                    return Hit(b, b.offset(li, f.base.char_at(x, y)))
        return None

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)

    def to_dict(self) -> dict:
        def line_d(l: Line) -> dict:
            return {"text": l.text, "vertical": l.vertical, "box": l.box.to_dict(),
                    "chars": [{"t": c.text, "box": c.box.to_dict(), "conf": c.confidence} for c in l.chars]}
        return {
            "engine": self.engine, "ocr_ms": round(self.ocr_ms, 1),
            "width": self.width, "height": self.height, "origin": list(self.origin),
            "blocks": [{"vertical": b.vertical, "text": b.text, "lines": [line_d(l) for l in b.lines]}
                       for b in self.blocks],
            "furigana": [{**line_d(f), "base": f.base.text if f.base else None} for f in self.furigana],
        }
