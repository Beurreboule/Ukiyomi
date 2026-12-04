"""Capture d'écran (écran entier ou zone), en pixels physiques."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PIL import Image


def open_mss():
    """Capture d'écran en pixels physiques, à la manière de mss (`monitors`, `grab()`) : mss lui-même sous
    Windows, une version qui garde la netteté des écrans Retina sur Mac (voir native.open_capture)."""
    from .native import open_capture
    return open_capture()


Rect = tuple[int, int, int, int]  # (gauche, haut, largeur, hauteur) en pixels physiques
MIN_WINDOW = (120, 60)           # en dessous, une « fenêtre » n'est sans doute pas ce qu'on veut lire


def around_rect(point: tuple[int, int], fraction: float, monitor: Rect) -> Rect:
    """Zone centrée sur la souris, d'une fraction de l'écran en largeur et en hauteur ; poussée vers l'intérieur
    près d'un bord (même taille), jamais hors de l'écran."""
    ml, mt, mw, mh = monitor
    w, h = max(int(mw * fraction), 1), max(int(mh * fraction), 1)
    l = min(max(point[0] - w // 2, ml), ml + mw - w)
    t = min(max(point[1] - h // 2, mt), mt + mh - h)
    return l, t, w, h


def choose_capture_rect(mode: str, monitor: Rect, window: Optional[Rect], region: Optional[Rect],
                        around: Optional[Rect] = None) -> Rect:
    """Zone à lire selon le mode : zone fixe, fenêtre sous la souris (limitée à l'écran), zone autour de la
    souris (`around`, voir around_rect) ou écran entier."""
    if mode == "region" and region and region[2] > 0 and region[3] > 0:
        return tuple(int(v) for v in region)
    if mode == "around" and around:
        return around
    if mode == "window" and window:
        l, t = max(window[0], monitor[0]), max(window[1], monitor[1])
        r = min(window[0] + window[2], monitor[0] + monitor[2])
        b = min(window[1] + window[3], monitor[1] + monitor[3])
        if r - l >= MIN_WINDOW[0] and b - t >= MIN_WINDOW[1]:
            return l, t, r - l, b - t
    return monitor


@dataclass
class Capture:
    image: Image.Image
    left: int  # position de l'image sur le bureau virtuel
    top: int


def capture_screen(monitor: int = 1, region: Optional[tuple[int, int, int, int]] = None) -> Capture:
    """Capture l'écran n° `monitor` (1 = principal) ou la zone (gauche, haut, largeur, hauteur)."""
    from .native import make_dpi_aware
    make_dpi_aware()
    with open_mss() as sct:
        if region:
            l, t, w, h = region
            mon = {"left": l, "top": t, "width": w, "height": h}
        else:
            mon = sct.monitors[monitor]
        shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    return Capture(img, mon["left"], mon["top"])
