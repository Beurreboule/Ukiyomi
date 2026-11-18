"""Enchaînement capture -> OCR -> mise en page."""
from __future__ import annotations

import time
from typing import Optional

from PIL import Image

from .capture import Capture, capture_screen
from .engines import OcrEngine
from .layout import build_page
from .model import Page


def ocr_image(image: Image.Image, engine: OcrEngine, origin: tuple[int, int] = (0, 0)) -> Page:
    t = time.perf_counter()
    raw = engine.recognize(image)
    ms = (time.perf_counter() - t) * 1000
    return build_page(raw, image.width, image.height, origin, engine.name, ms, image=image)


def ocr_screen(engine: OcrEngine, monitor: int = 1,
               region: Optional[tuple[int, int, int, int]] = None) -> tuple[Page, Capture]:
    cap = capture_screen(monitor, region)
    return ocr_image(cap.image, engine, (cap.left, cap.top)), cap
