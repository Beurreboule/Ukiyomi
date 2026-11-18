"""Image de contrôle : blocs, lignes, caractères et furigana dessinés sur la capture."""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from .model import Box, Page

PALETTE = [(230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180),
           (0, 160, 160), (240, 50, 230), (128, 128, 0), (0, 128, 128), (170, 110, 40)]
GREY = (120, 120, 120)


def draw_page(image: Image.Image, page: Page) -> Image.Image:
    ox, oy = page.origin
    base = image.convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    try:
        font = ImageFont.load_default(size=15)
    except TypeError:  # Pillow ancien
        font = ImageFont.load_default()

    def poly(box: Box) -> list[tuple[float, float]]:
        return [(x - ox, y - oy) for x, y in box.corners()]

    for bi, b in enumerate(page.blocks):
        col = PALETTE[bi % len(PALETTE)]
        for li, line in enumerate(b.lines):
            d.polygon(poly(line.box), outline=col + (255,), width=2)
            for c in line.chars:
                if not c.synthetic:
                    d.polygon(poly(c.box), outline=col + (90,), width=1)
            x0, y0 = poly(line.box)[0]
            label = f"{bi}" if li == 0 else f"{bi}.{li}"
            tw = d.textlength(label, font=font)
            d.rectangle([x0, y0 - 17, x0 + tw + 4, y0], fill=col + (220,))
            d.text((x0 + 2, y0 - 17), label, fill=(255, 255, 255, 255), font=font)
    for f in page.furigana:
        d.polygon(poly(f.box), outline=GREY + (255,), width=2)
        if f.base is not None:
            d.line([(f.box.cx - ox, f.box.cy - oy), (f.base.box.cx - ox, f.base.box.cy - oy)],
                   fill=GREY + (120,), width=1)
    return Image.alpha_composite(base, layer).convert("RGB")
