"""Windows: text recognition engines.

- "oneocr"  : moteur de l'Outil Capture de Windows 11, appelé directement (recommandé)
- "windows" : OCR intégré à Windows (Windows.Media.Ocr), secours quand l'Outil Capture manque
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from PIL import Image

from ...engines import OcrError, RawLine, RawWord
from ...i18n import tr
from ...model import Box

ONEOCR_DIR = Path.home() / ".config" / "oneocr"
ONEOCR_FILES = ("oneocr.dll", "oneocr.onemodel", "onnxruntime.dll")
# chemin complet : jamais un « powershell.exe » posé dans le dossier courant
POWERSHELL = str(Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                      "powershell.exe"))


# ---------------------------------------------------------------- OneOCR
def ensure_oneocr_files() -> None:
    """Copie les fichiers OCR de l'Outil Capture dans ~/.config/oneocr s'ils manquent."""
    if all((ONEOCR_DIR / f).exists() for f in ONEOCR_FILES):
        return
    try:
        out = subprocess.run(
            [POWERSHELL, "-NoProfile", "-Command",
             "(Get-AppxPackage Microsoft.ScreenSketch).InstallLocation"],
            capture_output=True, text=True, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except Exception as e:  # noqa: BLE001
        raise OcrError(tr("Snipping Tool not found ({error})").format(error=e)) from e
    src = Path(out) / "SnippingTool"
    if not out or not src.is_dir():
        raise OcrError(tr("Ukiyomi reads the screen with the text recognition of Windows' Snipping Tool, which is "
                         "not installed: install “Snipping Tool” from the Microsoft Store, then restart Ukiyomi."))
    if not all((src / f).exists() for f in ONEOCR_FILES):     # version trop ancienne : pas encore d'OCR dedans
        raise OcrError(tr("This version of Snipping Tool has no text recognition yet: update it in the Microsoft "
                          "Store (Library › Get updates), then restart Ukiyomi."))
    try:
        ONEOCR_DIR.mkdir(parents=True, exist_ok=True)
        for f in ONEOCR_FILES:
            shutil.copy2(src / f, ONEOCR_DIR / f)
    except OSError as e:
        raise OcrError(tr("The files of Snipping Tool could not be copied: {error}").format(error=e)) from e


def _quad(r: dict) -> Box:
    return Box.from_quad(r["x1"], r["y1"], r["x2"], r["y2"], r["x3"], r["y3"], r["x4"], r["y4"])


class OneOcrEngine:
    name = "oneocr"
    MIN_SIDE = 50  # OneOCR refuse les images plus petites

    def __init__(self) -> None:
        ensure_oneocr_files()
        import oneocr
        try:
            self._engine = oneocr.OcrEngine()
        except Exception as e:  # noqa: BLE001
            raise OcrError(tr("OneOCR could not start: {error}").format(error=e)) from e

    def recognize(self, image: Image.Image) -> list[RawLine]:
        img = image.convert("RGB") if image.mode != "RGB" else image
        if img.width < self.MIN_SIDE or img.height < self.MIN_SIDE:
            # on agrandit le canevas sans redimensionner : les coordonnées restent valables
            canvas = Image.new("RGB", (max(img.width, self.MIN_SIDE), max(img.height, self.MIN_SIDE)), img.getpixel((0, 0)))
            canvas.paste(img, (0, 0))
            img = canvas
        res = self._engine.recognize_pil(img)
        if res.get("error"):
            raise OcrError(str(res["error"]))
        lines = []
        for l in res.get("lines", []):
            words = [RawWord(w.get("text", ""), _quad(w["bounding_rect"]), w.get("confidence"))
                     for w in l.get("words", []) if w.get("bounding_rect")]
            lines.append(RawLine(l.get("text", ""), _quad(l["bounding_rect"]), words))
        return lines


# ---------------------------------------------------------------- OCR intégré à Windows (secours)
def _joins_with_space(a: str, b: str) -> bool:
    """Windows sépare chaque mot par une espace, même en japonais : on ne la garde qu'entre deux mots latins."""
    from ...textutil import is_latin_alnum
    return bool(a and b) and is_latin_alnum(a[-1]) and is_latin_alnum(b[0])


class WindowsOcrEngine:
    """Reconnaissance de texte de Windows (Windows.Media.Ocr), présente sur tout Windows 10 / 11 une fois la
    langue japonaise et sa « reconnaissance optique de caractères » ajoutées. Moins précise que OneOCR et sans
    texte vertical : solution de secours quand l'Outil Capture manque."""
    name = "windows"

    def __init__(self, language: str = "ja") -> None:
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine as WinOcr
        except ImportError as e:
            raise OcrError(tr("Windows text recognition is not available ({error}).").format(error=e)) from e
        if not WinOcr.is_language_supported(Language(language)):
            raise OcrError(tr("Windows' Japanese text recognition is not installed: in Windows settings, add the "
                              "Japanese language with its “Optical character recognition” feature."))
        self._engine = WinOcr.try_create_from_language(Language(language))
        self._max_side = int(WinOcr.max_image_dimension or 10000)

    def recognize(self, image: Image.Image) -> list[RawLine]:
        import asyncio
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter
        img = image.convert("RGBA")
        scale = min(1.0, self._max_side / max(img.size))
        if scale < 1.0:
            img = img.resize((int(img.width * scale), int(img.height * scale)))
        writer = DataWriter()
        writer.write_bytes(img.tobytes("raw", "BGRA"))
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                        img.width, img.height, BitmapAlphaMode.PREMULTIPLIED)

        async def run():
            return await self._engine.recognize_async(bitmap)

        result = asyncio.run(run())
        lines = []
        for ln in result.lines:
            words, text = [], ""
            for wd in ln.words:
                r = wd.bounding_rect
                x, y, w, h = r.x / scale, r.y / scale, r.width / scale, r.height / scale
                words.append(RawWord(wd.text, Box(x + w / 2, y + h / 2, w, h)))
                text += (" " if _joins_with_space(text, wd.text) else "") + wd.text
            if not words:
                continue
            l = min(w.box.cx - w.box.w / 2 for w in words)
            t = min(w.box.cy - w.box.h / 2 for w in words)
            r_ = max(w.box.cx + w.box.w / 2 for w in words)
            b = max(w.box.cy + w.box.h / 2 for w in words)
            lines.append(RawLine(text, Box((l + r_) / 2, (t + b) / 2, r_ - l, b - t), words))
        return lines


def windows_ocr_available(language: str = "ja") -> bool:
    """Vrai si l'OCR de Windows sait lire cette langue (paquets winrt présents, langue installée)."""
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine as WinOcr
        return bool(WinOcr.is_language_supported(Language(language)))
    except (ImportError, OSError):
        return False


# meilleur moteur d'abord : open_engine() passe au suivant si celui demandé ne démarre pas
ENGINES = {"oneocr": OneOcrEngine, "windows": WindowsOcrEngine}


def ocr_engines() -> dict:
    return dict(ENGINES)


def oneocr_present() -> bool:
    return all((ONEOCR_DIR / f).exists() for f in ONEOCR_FILES)


def ocr_ready() -> bool:
    """Vrai si OneOCR est prêt (fichiers déjà copiés depuis l'Outil Capture)."""
    return oneocr_present()


def ocr_summary() -> str:
    return (f"OneOCR {'present' if oneocr_present() else 'missing'}, Windows OCR (Japanese) "
            f"{'available' if windows_ocr_available() else 'missing'}")


def ocr_fallback_note() -> str:
    """OneOCR n'a pas démarré (pas d'Outil Capture) : l'OCR de Windows lit à sa place, moins précis
    (≈ 4 % d'erreurs contre 0,2 %)."""
    return tr("Using Windows' text recognition, which is less accurate. For better results, install Snipping Tool "
              "from the Microsoft Store, then restart Ukiyomi.")


STORE_SNIPPING_TOOL = "ms-windows-store://pdp/?productid=9MZ95KL8MR0L"


def ocr_row():
    """Ligne « Reconnaissance de texte » de la fenêtre de vérification."""
    from ...setup_check import BAD, OK, WARN, Row, open_link
    if oneocr_present():
        return Row("ocr", OK, tr("Text recognition"), tr("Ready (files of Windows' Snipping Tool)."))

    def copy() -> Optional[str]:
        try:
            ensure_oneocr_files()
        except OcrError as e:
            return str(e)
        return None

    detail = tr("Ukiyomi uses the text recognition of Windows' Snipping Tool; its files are not copied yet.")
    fallback = windows_ocr_available()
    if fallback:
        detail += " " + tr("Meanwhile, Windows' own text recognition is used: it works, but makes more mistakes.")
    return Row("ocr", WARN if fallback else BAD, tr("Text recognition"), detail,
               [(tr("Copy the files"), copy),
                (tr("Get Snipping Tool"), lambda: open_link(STORE_SNIPPING_TOOL))])
