"""Interface translation: texts written in English in the code, translations in ukiyomi/locale/<language>.po.

    tr("Read the screen")            -> "Lire l'écran" when the interface is in French
    tr("Copied: {text}").format(...) -> the {fields} are filled in after the translation
    N_("Whole screen")               -> marks a text stored in a constant, translated later with tr()

The .po files (gettext format, editable with Poedit or a text editor) are read directly, without
compiling. A new language = a new .po file, without touching the code. Language: Windows', or the one
chosen in the settings.
"""
from __future__ import annotations

import ast
import locale
from pathlib import Path
from typing import Optional

LOCALE_DIR = Path(__file__).resolve().parent / "locale"
SOURCE_LANGUAGE = "en"
AUTO_LANGUAGE = ""
# Name of each language in that language (shown as is in the settings)
LANGUAGE_NAMES = {"en": "English", "fr": "Français"}

_catalog: dict[str, str] = {}
_language = SOURCE_LANGUAGE


def N_(text: str) -> str:
    """Marks a text to translate without translating it yet (module constants)."""
    return text


def tr(text: str) -> str:
    """Text in the interface language (the original English if the translation is missing)."""
    return _catalog.get(text) or text


def _unquote(s: str) -> str:
    return ast.literal_eval(s.strip())


def read_po(path: Path) -> dict[str, str]:
    """msgid -> msgstr of a .po file, entries separated by an empty line (untranslated entries, header and
    "#, fuzzy" ignored)."""
    out: dict[str, str] = {}
    msgid = msgstr = None
    field = None
    fuzzy = False

    def flush() -> None:
        if msgid and msgstr and not fuzzy:
            out[msgid] = msgstr

    for raw in path.read_text(encoding="utf-8").splitlines() + [""]:
        line = raw.strip()
        if not line:
            flush()
            msgid = msgstr = field = None
            fuzzy = False
        elif line.startswith("#"):
            fuzzy = fuzzy or (line.startswith("#,") and "fuzzy" in line)
        elif line.startswith("msgid "):
            msgid, msgstr, field = _unquote(line[6:]), None, "id"
        elif line.startswith("msgstr "):
            msgstr, field = _unquote(line[7:]), "str"
        elif line.startswith('"'):
            if field == "id":
                msgid += _unquote(line)
            elif field == "str":
                msgstr += _unquote(line)
    return out


def available_languages() -> list[str]:
    return [SOURCE_LANGUAGE] + sorted(p.stem for p in LOCALE_DIR.glob("*.po"))


def system_language() -> str:
    """Language of the system interface ("fr", "en"…)."""
    try:
        from .native import system_language as native_language
        return native_language()
    except NotImplementedError:
        return (locale.getlocale()[0] or "").split("_")[0].lower()


def set_language(code: str = AUTO_LANGUAGE) -> str:
    """Chooses the interface language (empty: Windows'); returns the one used."""
    global _catalog, _language
    code = (code or system_language()).lower()
    if code not in available_languages():
        code = SOURCE_LANGUAGE
    _catalog = {} if code == SOURCE_LANGUAGE else read_po(LOCALE_DIR / f"{code}.po")
    _language = code
    return code


def current_language() -> str:
    return _language


_qt_translator = None


def qt_translations_dir(language: str = "") -> Optional[Path]:
    """Folder that contains qtbase_<language>.qm (Qt's translations): the one Qt gives, otherwise PySide6's
    (built application); None if the language is not there."""
    import PySide6
    from PySide6.QtCore import QLibraryInfo
    language = language or _language
    for folder in (Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)),
                   Path(PySide6.__file__).resolve().parent / "translations"):
        if (folder / f"qtbase_{language}.qm").exists():
            return folder
    return None


def install_qt_translation(qapp) -> bool:
    """Translations shipped with Qt (qtbase_fr…) for its standard buttons; True if loaded."""
    global _qt_translator
    from PySide6.QtCore import QTranslator
    if _qt_translator is not None:
        qapp.removeTranslator(_qt_translator)
        _qt_translator = None
    if _language == SOURCE_LANGUAGE:
        return False
    folder = qt_translations_dir()
    translator = QTranslator()
    if folder is None or not translator.load(f"qtbase_{_language}", str(folder)):
        return False
    qapp.installTranslator(translator)
    _qt_translator = translator
    return True


set_language()
