"""OCR intégré à Windows : secours automatique quand OneOCR (Outil Capture) manque."""
import pytest
from PIL import Image, ImageDraw, ImageFont

from ukiyomi import engines
from ukiyomi.engines import OcrError, open_engine, windows_ocr_available
from ukiyomi.layout import build_page

FONT = "C:/Windows/Fonts/YuGothM.ttc"


@pytest.mark.skipif(not windows_ocr_available(), reason="OCR japonais de Windows absent")
def test_windows_ocr_reads_japanese_with_character_boxes():
    img = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(img).text((40, 60), "日本語の勉強は楽しいです。", fill="black", font=ImageFont.truetype(FONT, 48))
    raw = engines.WindowsOcrEngine().recognize(img)
    page = build_page(raw, img.width, img.height)
    text = "".join(b.text for b in page.blocks)
    assert "日本語の勉強は楽しい" in text and " " not in text          # pas d'espaces entre les mots japonais
    first = page.blocks[0].chars[0]
    assert 30 < first.box.cx < 110 and 60 < first.box.cy < 140          # cadres dans le repère de l'image


def test_latin_words_keep_their_spaces_japanese_ones_do_not():
    assert engines._joins_with_space("Hello", "world") and not engines._joins_with_space("日本", "語")
    assert not engines._joins_with_space("", "x")


def test_missing_oneocr_falls_back_to_windows_then_reports_both_reasons(monkeypatch):
    def no_oneocr(name="oneocr"):
        raise OcrError("Outil Capture introuvable.")

    class FakeWindows:
        name = "windows"

    monkeypatch.setattr(engines, "get_engine", no_oneocr)
    monkeypatch.setattr(engines, "WindowsOcrEngine", FakeWindows)
    engine, why = open_engine("oneocr")
    assert isinstance(engine, FakeWindows) and why == "Outil Capture introuvable."

    def no_windows():
        raise OcrError("Japonais absent.")
    monkeypatch.setattr(engines, "WindowsOcrEngine", no_windows)
    with pytest.raises(OcrError, match="Outil Capture introuvable. Japonais absent."):
        open_engine("oneocr")
    with pytest.raises(OcrError):
        open_engine("windows")                                              # demandé explicitement : pas de repli
