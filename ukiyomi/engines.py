"""Moteurs OCR interchangeables.

Chaque moteur renvoie des RawLine (texte, cadre, mots) en pixels de l'image fournie.
- moteurs du système : native/<système>/ocr.py (Windows : "oneocr", l'Outil Capture, puis "windows")
- "screenai", "ndlocrlite", "meikiocr" : via la bibliothèque owocr (solutions de secours, à installer à part)
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Optional, Protocol

from PIL import Image

from .i18n import tr
from .model import Box


class OcrError(RuntimeError):
    pass


@dataclass
class RawWord:
    text: str
    box: Box
    confidence: Optional[float] = None


@dataclass
class RawLine:
    text: str
    box: Box
    words: list[RawWord] = field(default_factory=list)


class OcrEngine(Protocol):
    name: str

    def recognize(self, image: Image.Image) -> list[RawLine]: ...


# ---------------------------------------------------------------- owocr (secours)
_OWOCR = {
    "screenai": lambda ocr: ocr.ChromeScreenAI(),
    "ndlocrlite": lambda ocr: ocr.NDLOCRLite(),
    "meikiocr": lambda ocr: ocr.MeikiOCR(),
}


def quiet_owocr_logs() -> None:
    try:
        from loguru import logger
        logger.remove()
        logger.add(sys.stderr, level="WARNING")
    except ImportError:
        pass


class OwocrEngine:
    def __init__(self, name: str) -> None:
        quiet_owocr_logs()
        from owocr import ocr
        self.name = name
        self._engine = _OWOCR[name](ocr)
        if not getattr(self._engine, "available", False):
            raise OcrError(tr("The {engine} engine is not available (see the messages above).").format(engine=name))

    def recognize(self, image: Image.Image) -> list[RawLine]:
        img = image.convert("RGB") if image.mode != "RGB" else image
        ok, res = self._engine(img)
        if not ok:
            raise OcrError(str(res))
        W, H = img.size

        def box(bb) -> Box:
            return Box(bb.center_x * W, bb.center_y * H, bb.width * W, bb.height * H, bb.rotation_z or 0.0)

        lines = []
        for p in res.paragraphs:
            for ln in p.lines:
                words = [RawWord(w.text, box(w.bounding_box)) for w in ln.words]
                text = ln.text or "".join(w.text + (w.separator or "") for w in ln.words)
                lines.append(RawLine(text, box(ln.bounding_box), words))
        return lines


def native_engines() -> dict:
    """Moteurs du système, le meilleur d'abord (vide si ce système n'en a pas encore)."""
    try:
        from .native import ocr_engines
    except NotImplementedError:
        return {}
    return ocr_engines()


def engine_names() -> tuple[str, ...]:
    return (*native_engines(), *_OWOCR)


def open_engine(name: str = "oneocr") -> tuple[OcrEngine, Optional[str]]:
    """Moteur demandé ; s'il ne démarre pas (Windows : pas d'Outil Capture), les moteurs suivants du système.
    Renvoie le moteur et, en cas de repli, la raison (à signaler). OcrError si aucun n'est disponible.
    Un moteur que ce système n'a pas (réglages venus d'un autre système) : son meilleur moteur, sans message."""
    natives = native_engines()
    if name not in natives and name not in _OWOCR and natives:
        name = next(iter(natives))
    try:
        return get_engine(name), None
    except (OcrError, ImportError, OSError) as e:
        if name not in natives:
            raise
        first = e
    reasons = [str(first)]
    names = list(natives)
    for other in names[names.index(name) + 1:]:
        try:
            return natives[other](), " ".join(reasons)
        except (OcrError, ImportError, OSError) as e:
            reasons.append(str(e))
    if len(reasons) == 1:
        raise first
    raise OcrError(" ".join(reasons)) from first


def get_engine(name: str = "oneocr") -> OcrEngine:
    natives = native_engines()
    if name in natives:
        return natives[name]()
    if name in _OWOCR:
        return OwocrEngine(name)
    raise ValueError(f"Moteur inconnu : {name} (choix : {', '.join(engine_names())})")
