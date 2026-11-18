"""Réglages de l'application (fichier %APPDATA%\\Ukiyomi\\settings.json)."""
from __future__ import annotations

import json
import os
import re
import shutil
import winreg
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional

from .i18n import N_
from .yomitan import DEFAULT_URL

def _windows_dir(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback)


# Dossiers habituels de Windows : réglages dans AppData\Roaming, journal dans AppData\Local
CONFIG_DIR = _windows_dir("APPDATA", "AppData/Roaming") / "Ukiyomi"
LOG_DIR = _windows_dir("LOCALAPPDATA", "AppData/Local") / "Ukiyomi" / "logs"
LEGACY_CONFIG_DIRS = (Path.home() / ".config" / "ukiyomi",   # emplacement jusqu'au 18/11/2026
                      Path.home() / ".config" / "ocr_jpn")   # dossier d'avant le nom Ukiyomi
SETTINGS_FILE = CONFIG_DIR / "settings.json"
OWN_FORMAT, LEGACY_FORMAT = "ukiyomi", "ocr_jpn"         # valeur de anki_format pour notre type de note


def migrate_config(new: Path = CONFIG_DIR, olds: tuple[Path, ...] = LEGACY_CONFIG_DIRS) -> bool:
    """Premier lancement après un déménagement : reprend les réglages de l'ancien dossier (le plus récent)."""
    if new.exists():
        return False
    for old in olds:
        if old.is_dir():
            new.parent.mkdir(parents=True, exist_ok=True)
            try:
                old.rename(new)
            except OSError:
                shutil.copytree(old, new)
            return True
    return False
# Textes affichés : en anglais ici, traduits à l'affichage avec tr() (voir i18n.py)
CAPTURE_MODES = {
    "window": N_("Window under the mouse"),
    "around": N_("Around the mouse"),
    "screen": N_("Whole screen"),
    "region": N_("Fixed area"),
}
# Zone « autour de la souris » : part de l'écran (largeur et hauteur), centrée sur la souris
AROUND_SIZES = {"small": (N_("Small (a third of the screen)"), 1 / 3),
                "medium": (N_("Medium (half of the screen)"), 1 / 2),
                "large": (N_("Large (two thirds of the screen)"), 2 / 3)}
# Texte changé à l'écran (nouvelle réplique, page tournée…) pendant que le calque est affiché
TEXT_CHANGES = {"close": N_("Close the overlay"), "reread": N_("Read the text again automatically"),
                "nothing": N_("Do nothing")}
HOVER_DELAYS = (0, 100, 200, 300, 500)   # simple survol : la souris doit s'arrêter ce temps (ms) avant la fiche
LOOKUP_KEYS = {"shift": N_("Shift"), "ctrl": "Ctrl", "alt": "Alt", "none": N_("None (simple hover)")}
SELECT_KEYS = {"alt": "Alt", "ctrl": "Ctrl", "shift": N_("Shift"), "none": N_("None (no selection)")}
# Souris sur le calque : où réapparaît le vrai curseur quand le calque se ferme
CURSOR_RETURNS = {"initial": N_("Where it was before reading"), "pointer": N_("Where Ukiyomi's pointer is")}
AUTO_DICT, NO_DICT = "", "none"     # dictionnaires de la fiche : choix automatique / aucun (ligne de secours)
CARD_SCALES = (90, 100, 115, 130, 150)              # taille du texte de la fiche, en % de la taille d'origine
CARD_THEMES = {"dark": N_("Dark"), "light": N_("Light")}
ALL_DECKS = "deck:*"                # mots déjà connus : toute la collection


def key_at(scancode: int, fallback: str) -> str:
    """Lettre de la touche à cette place du clavier, selon la disposition de Windows (AZERTY, QWERTY…)."""
    try:
        import ctypes
        vk = ctypes.windll.user32.MapVirtualKeyW(scancode, 1)   # MAPVK_VSC_TO_VK
    except (AttributeError, OSError):
        vk = 0
    return chr(vk).lower() if 0x41 <= vk <= 0x5A else fallback


# raccourcir / rallonger : 1re et 3e touches de la rangée du milieu (A et D d'un clavier QWERTY)
SHORTER_KEY, LONGER_KEY = key_at(0x1E, "a"), key_at(0x20, "d")


def follow_lookup_key(spec: Optional[str], old: str, new: str) -> Optional[str]:
    """Raccourci de la fiche qui suit la touche de recherche (on la tient déjà en survolant) : « shift+q »
    devient « ctrl+q » quand on passe de Maj à Ctrl, et « q » tout seul en simple survol (aucune touche
    tenue) ; en revenant du simple survol, « q » redevient « ctrl+q ». Un raccourci choisi autrement (autre
    combinaison) ne change pas."""
    if not spec or old == new:
        return spec
    *mods, key = spec.split("+")
    if old == "none":
        follows = not mods or (len(mods) == 1 and mods[0] in ("shift", "ctrl", "alt"))
    else:
        follows = mods == [old]
    if not follows:
        return spec
    return key if new == "none" else f"{new}+{key}"


def _deck_term(deck: str) -> str:
    if re.fullmatch(r'[^\s"*()\\_]+', deck):
        return f"deck:{deck}"
    return '"deck:' + re.sub(r'([\\"*_])', r"\\\1", deck) + '"'


def decks_query(decks: list[str]) -> str:
    """Recherche Anki des mots déjà connus à partir des paquets cochés (sous-paquets compris) ;
    aucun paquet : toute la collection."""
    return " OR ".join(_deck_term(d) for d in decks) if decks else ALL_DECKS


_DECK_TERM = re.compile(r'deck:([^\s"*()]+)|"deck:((?:[^"\\]|\\.)+)"|deck:"((?:[^"\\]|\\.)+)"')


def query_decks(query: str) -> Optional[list[str]]:
    """Paquets d'une recherche faite de « deck:… » reliés par OR ([] : toute la collection) ; None pour une
    recherche plus complexe, tapée à la main (gardée telle quelle)."""
    q = (query or "").strip()
    if q in ("", ALL_DECKS):
        return []
    decks = []
    for part in re.split(r"\s+OR\s+", q, flags=re.I):
        m = _DECK_TERM.fullmatch(part.strip())
        if not m:
            return None
        name = next(g for g in m.groups() if g is not None)
        decks.append(re.sub(r"\\(.)", r"\1", name))
    return decks


@dataclass
class Settings:
    hotkey: str = "alt+s"               # lire l'écran (et relire si le calque est déjà affiché)
    region_hotkey: str = "alt+shift+s"  # choisir la zone fixe à lire
    anki_hotkey: str = "alt+a"          # ajouter le mot affiché à Anki (actif seulement quand le calque est affiché)
    # raccourcir / rallonger le mot de la fiche (actifs seulement quand une fiche est affichée ; vide : pas de
    # raccourci). Par défaut, selon la place des touches sous la main gauche : Q / D en AZERTY, A / D en QWERTY.
    shorter_hotkey: str = field(default_factory=lambda: "shift+" + SHORTER_KEY)
    longer_hotkey: str = field(default_factory=lambda: "shift+" + LONGER_KEY)
    wheel_adjust: bool = True           # souris sur le calque : la molette sur le mot le rallonge / raccourcit
    anki_format: str = "ukiyomi"        # « ukiyomi » (type de note minimaliste) ou nom d'un modèle de carte Yomitan
    anki_deck: str = "Ukiyomi"          # paquet Anki, créé au besoin (vide = celui du 1er modèle de carte de Yomitan)
    anki_check_duplicates: bool = True  # indiquer sur la fiche si le mot est déjà dans Anki
    anki_known_query: str = "deck:*"    # où chercher les mots déjà connus (recherche Anki ; « deck:Japanese* »…)
    kanji_always: bool = False          # lectures des kanji toujours dépliées (sinon : clic sur un kanji du mot)
    lookup_key: str = "shift"           # touche à maintenir pour chercher : shift, ctrl, alt ou none
    select_key: str = "alt"             # touche à maintenir en glissant pour sélectionner et copier le texte
    close_key: str = "esc"              # fermer le calque
    capture_mode: str = "window"        # window, around, screen ou region
    region: Optional[list[int]] = None  # zone fixe [gauche, haut, largeur, hauteur] en pixels physiques
    around_size: str = "medium"         # zone autour de la souris : small, medium ou large (voir AROUND_SIZES)
    mouse_layer: bool = True            # pendant la lecture, la souris reste sur le calque (le logiciel dessous ne la voit plus)
    cursor_return: str = "initial"      # calque fermé : curseur à sa place d'avant (initial) ou sur le pointeur (pointer)
    main_dictionary: str = ""           # dictionnaire des sens de la fiche (nom sans version ; vide : le 1er de Yomitan)
    backup_dictionary: str = NO_DICT    # ligne de secours (« none » : aucune ; vide : un dictionnaire français)
    close_on_click: bool = True         # un clic hors de la fiche ferme le calque
    text_change: str = "close"          # texte changé à l'écran : close, reread ou nothing (voir TEXT_CHANGES)
    hover_delay_ms: int = 0             # simple survol (sans touche) : arrêt de la souris avant la fiche
    scan_length: int = 20               # caractères envoyés à Yomitan à partir du caractère survolé
    engine: str = "oneocr"
    exclude_from_capture: bool = True   # calque invisible pour les captures (dont les nôtres)
    yomitan_url: str = DEFAULT_URL
    language: str = ""                  # langue de l'interface (« en », « fr »… ; vide : celle de Windows)
    setup_shown: bool = False           # vérification de l'installation déjà proposée au premier lancement
    startup_notice: bool = True         # notification « Prêt » au démarrage (les erreurs sont toujours signalées)
    card_scale: int = 100               # taille du texte de la fiche (%, voir CARD_SCALES)
    card_theme: str = "dark"            # fiche sombre ou claire (voir CARD_THEMES)

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        s = cls()
        if path == SETTINGS_FILE:
            try:
                migrate_config()
            except OSError:
                pass
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        names = {f.name for f in fields(cls)}
        for k, v in data.items():
            # valeur du mauvais type (fichier modifié à la main…) : la valeur par défaut, plutôt qu'un plantage
            if k in names and (getattr(s, k) is None or type(v) is type(getattr(s, k))):
                setattr(s, k, v)
        if s.region is not None and not (isinstance(s.region, list) and len(s.region) == 4
                                         and all(type(n) is int for n in s.region)):
            s.region = None
        if s.capture_mode not in CAPTURE_MODES:
            s.capture_mode = "window"
        if s.around_size not in AROUND_SIZES:
            s.around_size = "medium"
        if "text_change" not in data and data.get("close_when_text_changes") is False:   # ancien réglage
            s.text_change = "nothing"
        if s.text_change not in TEXT_CHANGES:
            s.text_change = "close"
        if not isinstance(s.hover_delay_ms, int) or not 0 <= s.hover_delay_ms <= 2000:
            s.hover_delay_ms = 0
        if s.lookup_key == "none":   # simple survol : les raccourcis d'origine (Maj+Q / Maj+D) deviennent Q / D
            for name in ("shorter_hotkey", "longer_hotkey"):
                spec = getattr(s, name)
                if spec == getattr(cls(), name):
                    setattr(s, name, spec.split("+")[-1])
        if s.card_scale not in CARD_SCALES:
            s.card_scale = 100
        if s.card_theme not in CARD_THEMES:
            s.card_theme = "dark"
        if s.cursor_return not in CURSOR_RETURNS:
            s.cursor_return = "initial"
        if s.lookup_key not in LOOKUP_KEYS:
            s.lookup_key = "shift"
        if s.select_key not in SELECT_KEYS or (s.select_key == s.lookup_key and s.select_key != "none"):
            s.select_key = "alt" if s.lookup_key != "alt" else "none"
        if not s.anki_format or s.anki_format == LEGACY_FORMAT:  # vide : ancien « premier modèle de Yomitan »
            s.anki_format = OWN_FORMAT
        return s

    def save(self, path: Path = SETTINGS_FILE) -> None:
        """Écrit d'un bloc (fichier temporaire puis remplacement) : une coupure en pleine écriture ne laisse jamais
        un fichier à moitié écrit, qui ferait repartir des réglages par défaut."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)


# ---------------------------------------------------------------- démarrage avec Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Ukiyomi"
LEGACY_RUN_VALUES = ("OCR_jpn",)


def pythonw_path() -> Path:
    """Programme qui lance Ukiyomi sans console : pythonw du projet, ou Ukiyomi.exe une fois installé."""
    from .runtime import app_command
    return app_command()[0]


def autostart_command() -> str:
    """Commande lancée à l'ouverture de session, sans console (pythonw -m ukiyomi run, ou Ukiyomi.exe)."""
    from .runtime import app_command, command_line
    return command_line(*app_command("run"))


def autostart_enabled(key: str = RUN_KEY, value: str = RUN_VALUE) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.QueryValueEx(k, value)
            return True
    except OSError:
        return False


def set_autostart(on: bool, key: str = RUN_KEY, value: str = RUN_VALUE,
                  legacy: tuple[str, ...] = LEGACY_RUN_VALUES) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if on:
            winreg.SetValueEx(k, value, 0, winreg.REG_SZ, autostart_command())
        for name in (legacy if on else (value, *legacy)):  # l'ancienne entrée « OCR_jpn » disparaît
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass


def refresh_autostart(key: str = RUN_KEY, value: str = RUN_VALUE,
                      legacy: tuple[str, ...] = LEGACY_RUN_VALUES) -> bool:
    """Au lancement : si le démarrage avec Windows est activé (sous ce nom ou l'ancien), réécrit la commande
    avec le chemin actuel du projet (dossier renommé ou déplacé). Renvoie True s'il est activé."""
    if not any(autostart_enabled(key, v) for v in (value, *legacy)):
        return False
    set_autostart(True, key, value, legacy)
    return True
