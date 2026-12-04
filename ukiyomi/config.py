"""Réglages de l'application (settings.json dans CONFIG_DIR : %APPDATA%\\Ukiyomi sous Windows)."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional

from .i18n import N_
from .native import CONFIG_DIR, LOG_DIR, physical_key
from .platform_ui import IS_MAC, modifier_label
from .yomitan import DEFAULT_URL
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
# touches tenues avec la souris : « Maj », « Ctrl », « Alt » (Mac : « ⇧ Maj », « ⌘ Commande »…)
LOOKUP_KEYS = {k: modifier_label(k) for k in ("shift", "ctrl", "alt")} | {"none": N_("None (simple hover)")}
SELECT_KEYS = {k: modifier_label(k) for k in ("alt", "ctrl", "shift")} | {"none": N_("None (no selection)")}
# Souris sur le calque : où réapparaît le vrai curseur quand le calque se ferme
CURSOR_RETURNS = {"initial": N_("Where it was before reading"), "pointer": N_("Where Ukiyomi's pointer is")}
AUTO_DICT, NO_DICT = "", "none"     # dictionnaires de la fiche : choix automatique / aucun (ligne de secours)
CARD_SCALES = (90, 100, 115, 130, 150)              # taille du texte de la fiche, en % de la taille d'origine
CARD_THEMES = {"dark": N_("Dark"), "light": N_("Light")}
# où chercher les mots : l'extension Yomitan du navigateur, ou les dictionnaires importés (hors ligne)
DICTIONARY_SOURCES = {"yomitan": N_("Yomitan (browser)"), "builtin": N_("Built-in (offline)")}
ALL_DECKS = "deck:*"                # mots déjà connus : toute la collection


# raccourcir / rallonger : 1re et 3e touches de la rangée du milieu (A et D d'un clavier QWERTY)
SHORTER_KEY, LONGER_KEY = physical_key("a"), physical_key("d")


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
    # raccourci). Par défaut, selon la place des touches sous la main gauche : Q / D en AZERTY, A / D en QWERTY ;
    # seules en simple survol (défaut), avec la touche de recherche sinon (Maj+Q… : voir follow_lookup_key).
    shorter_hotkey: str = field(default_factory=lambda: SHORTER_KEY)
    longer_hotkey: str = field(default_factory=lambda: LONGER_KEY)
    # la molette sur le mot (fiche affichée) le rallonge / raccourcit ; Mac : option, désactivée par défaut
    # (autorisation Accessibilité ; sinon défiler ferme le calque, même sur un mot)
    wheel_adjust: bool = not IS_MAC
    anki_format: str = "ukiyomi"        # « ukiyomi » (type de note minimaliste) ou nom d'un modèle de carte Yomitan
    anki_deck: str = "Ukiyomi"          # paquet Anki, créé au besoin (vide = celui du 1er modèle de carte de Yomitan)
    anki_check_duplicates: bool = True  # indiquer sur la fiche si le mot est déjà dans Anki
    anki_audio: bool = False            # note Ukiyomi : prononciation du mot (JapanesePod101, Internet) dans Audio
    anki_known_query: str = "deck:*"    # où chercher les mots déjà connus (recherche Anki ; « deck:Japanese* »…)
    kanji_always: bool = False          # lectures des kanji toujours dépliées (sinon : clic sur un kanji du mot)
    lookup_key: str = "none"            # touche à maintenir pour chercher : shift, ctrl, alt ou none (simple survol)
    select_key: str = "alt"             # touche à maintenir en glissant pour sélectionner et copier le texte
    close_key: str = "esc"              # fermer le calque
    capture_mode: str = "window"        # window, around, screen ou region
    region: Optional[list[int]] = None  # zone fixe [gauche, haut, largeur, hauteur] en pixels physiques
    around_size: str = "medium"         # zone autour de la souris : small, medium ou large (voir AROUND_SIZES)
    # pendant la lecture, la souris reste sur le calque (le logiciel dessous ne la voit plus) : pour les jeux,
    # désactivé par défaut (Mac : autorisation Accessibilité, et défiler ferme le calque sans lui)
    mouse_layer: bool = False
    cursor_return: str = "initial"      # calque fermé : curseur à sa place d'avant (initial) ou sur le pointeur (pointer)
    main_dictionary: str = ""           # dictionnaire des sens de la fiche (nom sans version ; vide : le 1er de Yomitan)
    backup_dictionary: str = NO_DICT    # ligne de secours (« none » : aucune ; vide : un dictionnaire français)
    close_on_click: bool = True         # un clic hors de la fiche ferme le calque
    # Windows, souris sur le calque : ce clic va aussi au jeu, sous le pointeur ; la molette hors du mot surligné
    # (ou de sa fiche) va au jeu et ferme le calque. Décochés : le clic ferme seulement, la molette ne fait rien.
    layer_click_passes: bool = True
    layer_wheel_passes: bool = True
    scroll_closes: bool = True          # Mac : faire défiler la page (trackpad, molette) ferme le calque
    text_change: str = "close"          # texte changé à l'écran : close, reread ou nothing (voir TEXT_CHANGES)
    hover_delay_ms: int = 200           # simple survol (sans touche) : arrêt de la souris avant la fiche
    scan_length: int = 20               # caractères envoyés à Yomitan à partir du caractère survolé
    engine: str = "oneocr"
    exclude_from_capture: bool = True   # calque invisible pour les captures (dont les nôtres)
    yomitan_url: str = DEFAULT_URL
    dictionary_source: str = "builtin"  # builtin (dictionnaires importés, hors ligne) ou yomitan (extension du navigateur)
    language: str = "en"                # langue de l'interface (« en », « fr »… ; vide : celle du système)
    setup_shown: bool = False           # vérification de l'installation déjà proposée au premier lancement
    startup_notice: bool = True         # notification « Prêt » au démarrage (les erreurs sont toujours signalées)
    card_scale: int = 100               # taille du texte de la fiche (%, voir CARD_SCALES)
    card_theme: str = "dark"            # fiche sombre ou claire (voir CARD_THEMES)
    card_audio: bool = False            # bouton ▶ sur la fiche : écouter le mot (JapanesePod101, au clic seulement)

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
        if not isinstance(data, dict):   # fichier abîmé ou modifié à la main : réglages par défaut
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
            s.hover_delay_ms = cls.hover_delay_ms
        if s.lookup_key not in LOOKUP_KEYS:
            s.lookup_key = cls.lookup_key
        for name, key in (("shorter_hotkey", SHORTER_KEY), ("longer_hotkey", LONGER_KEY)):
            if name not in data:     # défaut (la touche seule) : avec la touche de recherche choisie, s'il y en a une
                setattr(s, name, follow_lookup_key(key, "none", s.lookup_key))
            elif s.lookup_key == "none" and getattr(s, name) == "shift+" + key:   # ancien défaut, en simple survol
                setattr(s, name, key)
        if s.card_scale not in CARD_SCALES:
            s.card_scale = 100
        if s.dictionary_source not in DICTIONARY_SOURCES:
            s.dictionary_source = cls.dictionary_source
        if s.card_theme not in CARD_THEMES:
            s.card_theme = "dark"
        if s.cursor_return not in CURSOR_RETURNS:
            s.cursor_return = "initial"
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


