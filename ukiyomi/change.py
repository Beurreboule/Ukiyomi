"""Detection of a changed screen (scrolling text, page turned…) to remove an outdated overlay."""
from __future__ import annotations

import numpy as np
from PIL import Image


class ChangeDetector:
    """Compares the text areas of the original capture with a new capture.

    The overlay is considered outdated when the blocks whose image changed make up a large enough
    share of the text surface: a clock or a game counter that changes is not enough, but a new line
    of dialogue, a scroll or a page change is.

    Only the rectangle around the text is watched (`crop`, in capture pixels): it is all that needs
    capturing again, often much smaller than the screen (a game's dialogue box).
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
        """Rectangle (left, top, right, bottom) around the text areas, aligned on the reduction."""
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
        """Watched area as (left, top, width, height), in the original capture."""
        l, t, r, b = self.crop
        return l, t, r - l, b - t

    def _reduce(self, image: Image.Image) -> np.ndarray:
        return np.asarray(image.convert("L").reduce(self.scale), dtype=np.float32)

    def changed_fraction(self, image: Image.Image) -> float:
        """`image`: new capture of the watched area (`crop_rect`), or of the whole original area."""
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
    """The whole image in tiles (to watch an area where no text has been read yet)."""
    w, h = size
    return [(w * i / columns, h * j / rows, w * (i + 1) / columns, h * (j + 1) / rows)
            for j in range(rows) for i in range(columns)]


def still(a: Image.Image, b: Image.Image, scale: int = 4, tile: int = 8, pixel_threshold: float = 12.0,
          max_fraction: float = 0.02) -> bool:
    """True if two successive captures are the same, but for a detail (a blinking "next" arrow…):
    at most `max_fraction` of the tiles of `tile` × `scale` pixels changed."""
    if a.size != b.size:
        return False
    ga = np.asarray(a.convert("L").reduce(scale), dtype=np.float32)
    gb = np.asarray(b.convert("L").reduce(scale), dtype=np.float32)
    diff = np.abs(ga - gb)
    h, w = diff.shape
    th, tw = h // tile, w // tile
    if not th or not tw:   # tiny area: a single tile
        return float(diff.mean()) <= pixel_threshold
    tiles = diff[:th * tile, :tw * tile].reshape(th, tile, tw, tile).mean(axis=(1, 3))
    return float((tiles > pixel_threshold).mean()) <= max_fraction
