"""Traduction de l'interface : textes écrits en anglais dans le code, traductions dans ukiyomi/locale/<langue>.po.

    tr("Read the screen")            -> « Lire l'écran » quand l'interface est en français
    tr("Copied: {text}").format(...) -> les {champs} se placent après la traduction
    N_("Whole screen")               -> marque un texte rangé dans une constante, traduit plus tard avec tr()

Les fichiers .po (format gettext, éditables avec Poedit ou un éditeur de texte) sont lus directement, sans
compilation. Une nouvelle langue = un nouveau fichier .po, sans toucher au code. Langue : celle de Windows,
ou celle choisie dans les réglages.
"""
from __future__ import annotations

import ast
import locale
from pathlib import Path
from typing import Optional

LOCALE_DIR = Path(__file__).resolve().parent / "locale"
SOURCE_LANGUAGE = "en"
AUTO_LANGUAGE = ""
# Nom de chaque langue dans cette langue (affiché tel quel dans les réglages)
LANGUAGE_NAMES = {"en": "English", "fr": "Français"}

_catalog: dict[str, str] = {}
_language = SOURCE_LANGUAGE


def N_(text: str) -> str:
    """Marque un texte à traduire sans le traduire tout de suite (constantes du module)."""
    return text


def tr(text: str) -> str:
    """Texte dans la langue de l'interface (l'anglais d'origine si la traduction manque)."""
    return _catalog.get(text) or text


def _unquote(s: str) -> str:
    return ast.literal_eval(s.strip())


def read_po(path: Path) -> dict[str, str]:
    """msgid -> msgstr d'un fichier .po, entrées séparées par une ligne vide (entrées non traduites, en-tête et
    « #, fuzzy » ignorés)."""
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


def windows_language() -> str:
    """Langue de l'interface de Windows (« fr », « en »…)."""
    try:
        import ctypes
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lcid, "")
    except (AttributeError, OSError):
        name = locale.getlocale()[0] or ""
    return name.split("_")[0].lower()


def set_language(code: str = AUTO_LANGUAGE) -> str:
    """Choisit la langue de l'interface (vide : celle de Windows) ; renvoie celle retenue."""
    global _catalog, _language
    code = (code or windows_language()).lower()
    if code not in available_languages():
        code = SOURCE_LANGUAGE
    _catalog = {} if code == SOURCE_LANGUAGE else read_po(LOCALE_DIR / f"{code}.po")
    _language = code
    return code


def current_language() -> str:
    return _language


_qt_translator = None


def qt_translations_dir(language: str = "") -> Optional[Path]:
    """Dossier qui contient qtbase_<langue>.qm (traductions de Qt) : celui que Qt indique, sinon celui de
    PySide6 (application construite) ; None si la langue n'y est pas."""
    import PySide6
    from PySide6.QtCore import QLibraryInfo
    language = language or _language
    for folder in (Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)),
                   Path(PySide6.__file__).resolve().parent / "translations"):
        if (folder / f"qtbase_{language}.qm").exists():
            return folder
    return None


def install_qt_translation(qapp) -> bool:
    """Traductions fournies avec Qt (qtbase_fr…) pour ses boutons standard ; vrai si chargées."""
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
