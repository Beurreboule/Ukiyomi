"""Installation diagnostic, to attach to a bug report (in English, like the command line).
Nothing that was read leaves it: the Japanese characters at the end of the log are masked, and the user's
paths are shortened to %APPDATA%, %LOCALAPPDATA%… or ~ on a Mac (without the user name).

    python -m ukiyomi diagnose [--out FILE]      Ukiyomi.exe diagnose --out diagnostic.txt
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
    """Path without the user name (%LOCALAPPDATA%\\Ukiyomi…)."""
    text = str(path)
    for var in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        value = os.environ.get(var)
        if value:
            text = re.sub(re.escape(value), f"%{var}%", text, flags=re.I)
    home = str(Path.home())
    if len(home) > 1:                     # macOS, Linux: /Users/name -> ~ (on Windows, %USERPROFILE% already)
        text = text.replace(home, "~")
    return text


def _redact(line: str) -> str:
    """Log line without Japanese text (words added to Anki…) or user name."""
    return _short(JAPANESE.sub("…", line))


def report() -> str:
    from . import __version__
    from .config import CONFIG_DIR, LOG_DIR, Settings
    from .i18n import current_language, qt_translations_dir
    from .native import DATA_DIR, bridge_registered, ocr_summary
    from .runtime import FROZEN, resources
    from .yomitan import listening
    settings = Settings.load()
    qt_dir = qt_translations_dir()
    browsers = ", ".join(b for b, p in bridge_registered().items() if p) or "none"
    lines = [
        f"Ukiyomi {__version__} ({'installed app' if FROZEN else 'from sources'})",
        f"{platform.system()} {platform.version()} ({platform.machine()}), Python {platform.python_version()}",
        f"Interface language: {current_language()} (setting: {settings.language or 'system'}); "
        f"Qt translations: {_short(qt_dir) if qt_dir else 'missing'}",
        f"App files: {_short(resources())}",
        f"Settings: {_short(CONFIG_DIR)}; dictionaries: {_short(DATA_DIR)}; log: {_short(LOG_DIR)}",
        f"OCR: {ocr_summary()}; engine setting: {settings.engine}",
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
