"""Détection d'un écran modifié (texte qui défile, page tournée…) pour retirer un calque périmé."""
from __future__ import annotations

import numpy as np
from PIL import Image


class ChangeDetector:
    """Compare les zones de texte de la capture d'origine à une nouvelle capture.

    Le calque est jugé périmé quand les blocs dont l'image a changé représentent une part
    suffisante de la surface de texte : une horloge ou un compteur de jeu qui bouge ne suffit
    pas, mais une nouvelle réplique, un défilement ou un changement de page, si.

    Seul le rectangle qui englobe le texte est surveillé (`crop`, en pixels de la capture) : c'est
    lui qu'il suffit de recapturer, souvent bien plus petit que l'écran (boîte de dialogue d'un jeu).
    """

    def __init__(self, image: Image.Image, regions: list[tuple[float, float, float, float]],
                 scale: int = 4, pixel_threshold: float = 12.0, area_fraction: float = 0.25) -> None:
        self.scale = scale
        self.pixel_threshold = pixel_threshold
        self.area_fraction = area_fraction
        self.full_size = image.size
        self.crop = self._bounds(regions, image.size, scale)
        self.ref = self._reduce(image.crop(self.crop))
        h, w = self.ref.shape
        ox, oy = self.crop[0], self.crop[1]
        self.regions = []
        for l, t, r, b in regions:
            x0, y0 = max(int((l - ox) // scale), 0), max(int((t - oy) // scale), 0)
            x1, y1 = min(int(-(-(r - ox) // scale)), w), min(int(-(-(b - oy) // scale)), h)
            if x1 > x0 and y1 > y0:
                self.regions.append((x0, y0, x1, y1))
        self.total = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in self.regions)

    @staticmethod
    def _bounds(regions, size: tuple[int, int], scale: int) -> tuple[int, int, int, int]:
        """Rectangle (gauche, haut, droite, bas) qui englobe les zones de texte, calé sur la réduction."""
        width, height = size
        if not regions:
            return 0, 0, width, height
        l = max(int(min(r[0] for r in regions)) // scale * scale, 0)
        t = max(int(min(r[1] for r in regions)) // scale * scale, 0)
        r = min(-(-int(max(r[2] for r in regions) + 1) // scale) * scale, width)
        b = min(-(-int(max(r[3] for r in regions) + 1) // scale) * scale, height)
        return (l, t, r, b) if r > l and b > t else (0, 0, width, height)

    @property
    def crop_rect(self) -> tuple[int, int, int, int]:
        """Zone surveillée en (gauche, haut, largeur, hauteur), dans la capture d'origine."""
        l, t, r, b = self.crop
        return l, t, r - l, b - t

    def _reduce(self, image: Image.Image) -> np.ndarray:
        return np.asarray(image.convert("L").reduce(self.scale), dtype=np.float32)

    def changed_fraction(self, image: Image.Image) -> float:
        """`image` : nouvelle capture de la zone surveillée (`crop_rect`), ou de toute la zone d'origine."""
        if image.size == self.full_size and self.full_size != self.crop_rect[2:]:
            image = image.crop(self.crop)
        cur = self._reduce(image)
        if cur.shape != self.ref.shape or not self.total:
            return 1.0 if cur.shape != self.ref.shape else 0.0
        changed = 0
        for x0, y0, x1, y1 in self.regions:
            if np.abs(cur[y0:y1, x0:x1] - self.ref[y0:y1, x0:x1]).mean() > self.pixel_threshold:
                changed += (x1 - x0) * (y1 - y0)
        return changed / self.total

    def changed(self, image: Image.Image) -> bool:
        return self.changed_fraction(image) >= self.area_fraction


def grid(size: tuple[int, int], columns: int = 8, rows: int = 8) -> list[tuple[float, float, float, float]]:
    """Toute l'image en cases (pour surveiller une zone où aucun texte n'a encore été lu)."""
    w, h = size
    return [(w * i / columns, h * j / rows, w * (i + 1) / columns, h * (j + 1) / rows)
            for j in range(rows) for i in range(columns)]


def still(a: Image.Image, b: Image.Image, scale: int = 4, tile: int = 8, pixel_threshold: float = 12.0,
          max_fraction: float = 0.02) -> bool:
    """Vrai si deux captures successives sont pareilles, à un détail près (flèche « suite » qui clignote…) :
    au plus `max_fraction` des cases de `tile` × `scale` pixels ont changé."""
    if a.size != b.size:
        return False
    ga = np.asarray(a.convert("L").reduce(scale), dtype=np.float32)
    gb = np.asarray(b.convert("L").reduce(scale), dtype=np.float32)
    diff = np.abs(ga - gb)
    h, w = diff.shape
    th, tw = h // tile, w // tile
    if not th or not tw:   # zone minuscule : une seule case
        return float(diff.mean()) <= pixel_threshold
    tiles = diff[:th * tile, :tw * tile].reshape(th, tile, tw, tile).mean(axis=(1, 3))
    return float((tiles > pixel_threshold).mean()) <= max_fraction
