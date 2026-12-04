"""Icône d'Ukiyomi (lanterne de papier allumée sur l'eau, la nuit) : zone de notification et raccourci du bureau.

Dessin source : assets/ukiyomi.svg. Ses images (assets/ukiyomi.ico, une image nette par taille de 16 à 256 px,
et assets/ukiyomi_512.png) sont produites par  python bench/render_icon.py  (rendu par Edge, avec la police
Kaisei Decol du logo).
"""
from __future__ import annotations

import struct

from .runtime import resources

ASSETS = resources() / "assets"
ICO_FILE = ASSETS / "ukiyomi.ico"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def ico_bytes(pngs: dict[int, bytes]) -> bytes:
    """Fichier .ico fait d'une image PNG par taille (format accepté depuis Windows Vista)."""
    items = sorted(pngs.items())
    header = struct.pack("<HHH", 0, 1, len(items))
    offset = 6 + 16 * len(items)
    entries, blobs = b"", b""
    for size, data in items:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    return header + entries + blobs


def read_ico(data: bytes) -> dict[int, bytes]:
    """Images PNG d'un .ico écrit par ico_bytes(), par taille."""
    _, kind, count = struct.unpack_from("<HHH", data, 0)
    if kind != 1:
        raise ValueError("pas un fichier .ico")
    out = {}
    for i in range(count):
        w, _, _, _, _, _, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        blob = data[offset:offset + length]
        if blob.startswith(PNG_MAGIC):
            out[w or 256] = blob
    return out


def menu_bar_icon():
    """Mac: the lantern as a silhouette with 読 cut out, for the menu bar. Marked as a mask ("template image"),
    so that macOS draws it in the menu bar's colour (black, or white in dark mode), like the system's icons."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
    icon = QIcon()
    for scale in (1, 2, 3):
        pix = QPixmap(22 * scale, 22 * scale)
        pix.setDevicePixelRatio(scale)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("black"))
        p.drawRoundedRect(QRectF(2.5, 1.5, 17, 3.2), 1.4, 1.4)        # top of the lantern
        p.drawRoundedRect(QRectF(2.5, 17.3, 17, 3.2), 1.4, 1.4)       # bottom
        p.drawRect(QRectF(3.8, 4.2, 14.4, 13.6))                       # paper
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        font = QFont("Hiragino Sans")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor("black"))
        p.drawText(QRectF(3.8, 4.2, 14.4, 13.6), Qt.AlignmentFlag.AlignCenter, "読")
        p.end()
        icon.addPixmap(pix)
    icon.setIsMask(True)
    return icon


def app_icon():
    """Icône de la zone de notification et des fenêtres (vide si assets/ukiyomi.ico manque)."""
    from PySide6.QtGui import QIcon, QPixmap
    icon = QIcon()
    try:
        images = read_ico(ICO_FILE.read_bytes())
    except (OSError, ValueError, struct.error):
        return icon
    for blob in images.values():
        pix = QPixmap()
        if pix.loadFromData(blob, "PNG"):
            icon.addPixmap(pix)
    return icon
