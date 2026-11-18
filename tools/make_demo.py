"""Démonstration sans contenu protégé : une scène de jeu dessinée ici, avec un texte du domaine public
(Natsume Sōseki, « Botchan », 1906, Aozora Bunko) écrit en BIZ UDGothic (police libre, SIL OFL), lue par la
vraie chaîne d'Ukiyomi (OCR, Yomitan). Produit docs/demo.gif et docs/screenshot.png pour le README.

    python tools/make_demo.py            (OneOCR et le navigateur avec l'API Yomitan doivent être disponibles)

scene() sert aussi aux tests : une image de texte japonais qu'on peut publier, à la place des captures privées.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FONT_FILES = ("BIZ-UDGothicR.ttc", "BIZ-UDGothicB.ttc")   # Morisawa BIZ UD Gothic, SIL Open Font License 1.1
SPEAKER = "坊っちゃん"
LINES = ("親譲りの無鉄砲で小供の時から損ばかりしている。",
         "小学校に居る時分学校の二階から飛び降りて",
         "一週間ほど腰を抜かした事がある。")
HOVERED = ("無鉄砲", "損", "飛び降りて", "腰を抜かした")   # mots survolés dans la démonstration
SIZE = (1280, 720)


def font_path(bold: bool = False) -> Path:
    path = Path("C:/Windows/Fonts") / FONT_FILES[1 if bold else 0]
    if not path.exists():
        raise FileNotFoundError(f"police {path.name} absente (BIZ UDGothic, fournie avec Windows 10 / 11)")
    return path


def scene(size: tuple[int, int] = SIZE) -> Image.Image:
    """Scène de jeu : ciel du soir, collines, boîte de dialogue avec le nom du personnage et trois lignes."""
    w, h = size
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for y in range(h):                                       # ciel : bleu nuit vers orange
        t = y / h
        draw.line([(0, y), (w, y)], fill=(int(40 + 190 * t), int(52 + 90 * t), int(110 - 40 * t)))
    draw.ellipse((w * 0.68, h * 0.18, w * 0.68 + 90, h * 0.18 + 90), fill=(255, 226, 170))
    for i, (top, color) in enumerate(((0.52, (52, 70, 92)), (0.6, (36, 50, 68)))):
        points = [(x, h * top + 40 * ((x / w * (3 + i)) % 1 - 0.5) ** 2 * 4) for x in range(0, w + 40, 40)]
        draw.polygon([(0, h)] + points + [(w, h)], fill=color)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    box = Image.new("RGBA", size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(box)
    bx0, by0, bx1, by1 = 60, int(h * 0.64), w - 60, h - 40
    bd.rounded_rectangle((bx0, by0, bx1, by1), 18, fill=(14, 16, 28, 215), outline=(210, 220, 255, 160), width=2)
    bd.rounded_rectangle((bx0 + 24, by0 - 30, bx0 + 230, by0 + 14), 12, fill=(70, 86, 140, 235))
    img = Image.alpha_composite(img.convert("RGBA"), box).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.text((bx0 + 44, by0 - 26), SPEAKER, font=ImageFont.truetype(str(font_path(True)), 30), fill="white")
    text_font = ImageFont.truetype(str(font_path()), 38)
    for i, line in enumerate(LINES):
        draw.text((bx0 + 44, by0 + 34 + i * 58), line, font=text_font, fill=(245, 245, 245))
    return img


def _arrow(painter, x: float, y: float) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPen, QPolygonF
    from ukiyomi.overlay import ARROW
    painter.setPen(QPen(QColor(0, 0, 0), 1.2))
    painter.setBrush(QColor(255, 255, 255))
    painter.drawPolygon(QPolygonF([QPointF(x + dx * 1.3, y + dy * 1.3) for dx, dy in ARROW]))


def frames(image: Image.Image) -> list[tuple[Image.Image, int]]:
    """(image, durée en ms) : la scène, le bandeau de lecture, puis un mot survolé par image."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    from ukiyomi.app import apply_lookup
    from ukiyomi.engines import open_engine
    from ukiyomi.i18n import set_language, tr
    from ukiyomi.overlay import Overlay
    from ukiyomi.pipeline import ocr_image
    from ukiyomi.yomitan import YomitanClient
    QApplication.instance() or QApplication([])
    set_language("en")
    engine, _ = open_engine()
    page = ocr_image(image, engine)
    ov = Overlay(exclude_capture=False)
    ov.cover(QRect(0, 0, image.width, image.height), 1.0, (0, 0))
    ov.set_page(page)
    yomitan = YomitanClient()
    base = QImage(image.tobytes("raw", "RGB"), image.width, image.height, 3 * image.width,
                  QImage.Format.Format_RGB888).convertToFormat(QImage.Format.Format_ARGB32)

    def shot(pointer=None) -> Image.Image:
        frame = base.copy()
        p = QPainter(frame)
        ov.render_all(p)
        if pointer:
            _arrow(p, *pointer)
        p.end()
        frame = frame.convertToFormat(QImage.Format.Format_RGB888)
        return Image.frombuffer("RGB", (frame.width(), frame.height()), bytes(frame.constBits()), "raw", "RGB",
                                frame.bytesPerLine(), 1).copy()

    out = [(image.copy(), 1200)]
    n = sum(len(b.chars) for b in page.blocks)
    ov.show_banner(tr("{n} characters read · {how} to look up · {copy}{anki}: Anki · {close} to close").format(
        n=n, how="Shift + hover", copy="Alt + drag: copy · ", anki="Alt+A", close="Esc"))
    out.append((shot(), 1800))
    ov.show_banner(None)
    for word in HOVERED:
        block = next(b for b in page.blocks if word in b.text)
        char = block.chars[block.text.index(word)].box
        hit = page.hit(char.cx, char.cy)
        apply_lookup(ov, hit, yomitan.term_entries(hit.text(20)), dictionaries=("", "none"))
        out.append((shot((char.cx + 6, char.cy + 4)), 2300))
    return out


def save_gif(path: Path, shots: list[tuple[Image.Image, int]], width: int = 960) -> None:
    images = [im.resize((width, round(im.height * width / im.width)), Image.LANCZOS) for im, _ in shots]
    palette = images[-1].quantize(colors=200, method=Image.Quantize.MEDIANCUT)
    frames_ = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    frames_[0].save(path, save_all=True, append_images=frames_[1:], duration=[d for _, d in shots], loop=0,
                    optimize=True)


def main() -> int:
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    shots = frames(scene())
    save_gif(docs / "demo.gif", shots)
    shots[3][0].save(docs / "screenshot.png", optimize=True)
    print(f"docs/demo.gif ({(docs / 'demo.gif').stat().st_size // 1024} Ko), docs/screenshot.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
