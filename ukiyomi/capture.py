"""Screen capture (whole screen or area), in physical pixels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PIL import Image


def open_mss():
    """Screen capture in physical pixels, in the manner of mss (`monitors`, `grab()`): mss itself on
    Windows, a version that keeps the sharpness of Retina screens on a Mac (see native.open_capture)."""
    from .native import open_capture
    return open_capture()


Rect = tuple[int, int, int, int]  # (left, top, width, height) in physical pixels
MIN_WINDOW = (120, 60)           # below that, a "window" is probably not what the user wants to read


def around_rect(point: tuple[int, int], fraction: float, monitor: Rect) -> Rect:
    """Area centered on the mouse, a fraction of the screen in width and height; pushed inwards
    near an edge (same size), never off the screen."""
    ml, mt, mw, mh = monitor
    w, h = max(int(mw * fraction), 1), max(int(mh * fraction), 1)
    l = min(max(point[0] - w // 2, ml), ml + mw - w)
    t = min(max(point[1] - h // 2, mt), mt + mh - h)
    return l, t, w, h


def choose_capture_rect(mode: str, monitor: Rect, window: Optional[Rect], region: Optional[Rect],
                        around: Optional[Rect] = None) -> Rect:
    """Area to read for the mode: fixed area, window under the mouse (limited to the screen), area around the
    mouse (`around`, see around_rect) or whole screen."""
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
    left: int  # position of the image on the virtual desktop
    top: int


def capture_screen(monitor: int = 1, region: Optional[tuple[int, int, int, int]] = None) -> Capture:
    """Captures screen number `monitor` (1 = main) or the area (left, top, width, height)."""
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
