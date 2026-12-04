"""Démonstration sans contenu protégé : une scène de jeu dessinée ici, avec un texte du domaine public
(Natsume Sōseki, « Botchan », 1906, Aozora Bunko) écrit en BIZ UDGothic (police libre, SIL OFL), lue par la
vraie chaîne d'Ukiyomi (OCR, dictionnaire intégré, réglages par défaut). Produit docs/demo.gif et
docs/screenshot.png pour le README.

    python tools/make_demo.py            (OneOCR et des dictionnaires importés dans le dictionnaire intégré)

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


FONT_DIRS = (Path("C:/Windows/Fonts"), Path.home() / "Library" / "Fonts", Path("/Library/Fonts"))
# macOS without BIZ UDGothic (free on Google Fonts): Hiragino, for the tests; the published demo keeps BIZ UDGothic
MAC_FALLBACK = (Path("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc"), Path("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc"))


def font_path(bold: bool = False) -> Path:
    name = FONT_FILES[1 if bold else 0]
    for folder in FONT_DIRS:
        if (folder / name).exists():
            return folder / name
    if sys.platform == "darwin" and MAC_FALLBACK[bold].exists():
        return MAC_FALLBACK[bold]
    raise FileNotFoundError(f"police {name} absente (BIZ UDGothic, fournie avec Windows 10 / 11)")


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


def _glide(a: tuple[float, float], b: tuple[float, float], steps: int) -> list[tuple[float, float]]:
    """Positions de la souris de a vers b, qui accélère puis ralentit (comme une main), b exclu."""
    out = []
    for i in range(steps):
        t = i / steps
        t = t * t * (3 - 2 * t)                       # départ et arrivée en douceur
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


GLIDE_STEPS, GLIDE_MS = 12, 40     # trajet d'un mot à l'autre : environ un demi-seconde
CARD_MS = 2200                     # fiche affichée


def frames(image: Image.Image) -> list[tuple[Image.Image, int]]:
    """(image, durée en ms) : la scène, le bandeau de lecture, puis la souris qui glisse de mot en mot ; chaque
    mot montre sa fiche quand la souris s'y arrête (simple survol, réglages par défaut d'Ukiyomi)."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    from ukiyomi.app import apply_lookup
    from ukiyomi.config import Settings
    from ukiyomi.engines import open_engine
    from ukiyomi.i18n import set_language, tr
    from ukiyomi.overlay import Overlay
    from ukiyomi.pipeline import ocr_image
    from ukiyomi.platform_ui import key_label
    from ukiyomi.source import make_source
    QApplication.instance() or QApplication([])
    s = Settings()                     # réglages par défaut : anglais, survol simple, dictionnaire intégré
    set_language(s.language)
    engine, _ = open_engine()
    page = ocr_image(image, engine)
    ov = Overlay(exclude_capture=False)
    ov.cover(QRect(0, 0, image.width, image.height), 1.0, (0, 0))
    ov.set_page(page)
    words = make_source(s)             # dictionnaires importés (hors ligne), comme au premier usage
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

    pointer = (image.width * 0.72, image.height * 0.42)      # au-dessus de la boîte de dialogue
    out = [(shot(pointer), 1000)]
    n = sum(len(b.chars) for b in page.blocks)
    ov.show_banner(tr("{n} characters read · {how} to look up · {copy}{anki}: Anki · {close} to close").format(
        n=n, how=tr("Hover"), copy=tr("{key} + drag: copy · ").format(key=key_label(s.select_key)),
        anki=key_label(s.anki_hotkey), close=key_label(s.close_key)))
    out.append((shot(pointer), 1800))
    ov.show_banner(None)
    for word in HOVERED:
        block = next(b for b in page.blocks if word in b.text)
        char = block.chars[block.text.index(word)].box
        target = (char.cx + 6, char.cy + 4)
        ov.set_hover(None, [], None, False)                  # la fiche d'avant disparaît quand la souris part
        out += [(shot(at), GLIDE_MS) for at in _glide(pointer, target, GLIDE_STEPS)]
        out.append((shot(target), s.hover_delay_ms))         # arrêt sur le mot : la fiche vient après ce délai
        hit = page.hit(char.cx, char.cy)
        apply_lookup(ov, hit, words.term_entries(hit.text(s.scan_length)),
                     dictionaries=(s.main_dictionary, s.backup_dictionary), audio=s.card_audio)
        out.append((shot(target), CARD_MS))
        pointer = target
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
    cards = [im for im, ms in shots if ms == CARD_MS]
    cards[0].save(docs / "screenshot.png", optimize=True)     # la fiche du premier mot
    print(f"docs/demo.gif ({(docs / 'demo.gif').stat().st_size // 1024} Ko), docs/screenshot.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
