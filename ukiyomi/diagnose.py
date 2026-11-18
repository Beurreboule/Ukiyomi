"""Diagnostic de l'installation, à joindre à un signalement de bug (en anglais, comme la ligne de commande).
Rien de ce qu'on lit n'en sort : les caractères japonais de la fin du journal sont masqués, et les chemins de
l'utilisateur sont abrégés en %APPDATA%, %LOCALAPPDATA%… (sans son nom).

    python -m ukiyomi diagnose [--out FICHIER]      Ukiyomi.exe diagnose --out diagnostic.txt
"""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

JAPANESE = re.compile(r"[　-ヿ㐀-鿿豈-﫿ｦ-ﾟ]+")
LOG_LINES = 15


def _short(path) -> str:
    """Chemin sans le nom de l'utilisateur (%LOCALAPPDATA%\\Ukiyomi…)."""
    text = str(path)
    for var in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        value = os.environ.get(var)
        if value:
            text = re.sub(re.escape(value), f"%{var}%", text, flags=re.I)
    return text


def _redact(line: str) -> str:
    """Ligne du journal sans texte japonais (mots ajoutés à Anki…) ni nom d'utilisateur."""
    return _short(JAPANESE.sub("…", line))


def report() -> str:
    from . import __version__
    from .bridge import registered
    from .config import CONFIG_DIR, LOG_DIR, Settings
    from .engines import ONEOCR_DIR, ONEOCR_FILES, windows_ocr_available
    from .i18n import current_language, qt_translations_dir
    from .runtime import FROZEN, resources
    from .yomitan import listening
    settings = Settings.load()
    qt_dir = qt_translations_dir()
    oneocr = all((ONEOCR_DIR / f).exists() for f in ONEOCR_FILES)
    browsers = ", ".join(b for b, p in registered().items() if p) or "none"
    lines = [
        f"Ukiyomi {__version__} ({'installed app' if FROZEN else 'from sources'})",
        f"Windows {platform.version()} ({platform.machine()}), Python {platform.python_version()}",
        f"Interface language: {current_language()} (setting: {settings.language or 'Windows'}); "
        f"Qt translations: {_short(qt_dir) if qt_dir else 'missing'}",
        f"App files: {_short(resources())}",
        f"Settings: {_short(CONFIG_DIR)}; log: {_short(LOG_DIR)}",
        f"OCR: OneOCR {'present' if oneocr else 'missing'}, Windows OCR (Japanese) "
        f"{'available' if windows_ocr_available() else 'missing'}; engine setting: {settings.engine}",
        f"Yomitan: API {'answers' if listening(settings.yomitan_url) else 'does not answer'}; "
        f"bridge registered for: {browsers}",
        f"Anki: AnkiConnect {'answers' if listening('http://127.0.0.1:8765') else 'does not answer'}",
        f"Reading: area {settings.capture_mode}, lookup key {settings.lookup_key}, mouse on the overlay "
        f"{'yes' if settings.mouse_layer else 'no'}, text change: {settings.text_change}",
    ]
    log = LOG_DIR / "app.log"
    if log.exists():
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_LINES:]
        lines += ["", f"Last {len(tail)} log lines:"] + [_redact(line) for line in tail]
    return "\n".join(lines) + "\n"


def main(out: str | None = None) -> int:
    text = report()
    if out:
        Path(out).write_text(text, encoding="utf-8")
    elif sys.stdout is not None:
        sys.stdout.write(text)
    return 0
