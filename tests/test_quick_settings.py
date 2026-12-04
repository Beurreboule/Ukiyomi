"""Réglages rapides : menus de l'icône, retour de la souris, dictionnaires de la fiche, onglets des réglages."""
import sys

import pytest

from ukiyomi.card import card_html, dictionary_names, split_dictionaries
from ukiyomi.config import LONGER_KEY, SHORTER_KEY, Settings
from ukiyomi.settings_ui import follow_lookup_key

ENTRY = {"headwords": [{"term": "猫", "reading": "ねこ"}],
         "definitions": [{"dictionary": "Jitendex.org [2025-03-04]", "entries": ["cat"]},
                         {"dictionary": "JMdict [2025-01-01]", "entries": ["cat (animal)"]},
                         {"dictionary": "JMdict (French) [2025-03-17]", "entries": ["chat"]},
                         {"dictionary": "Wiktionnaire FR", "entries": ["félin domestique"]}]}


def glosses(senses):
    return [g for s in senses for g in s.glosses]


def test_dictionaries_chosen_in_settings_feed_the_card():
    assert dictionary_names([ENTRY]) == ["Jitendex.org", "JMdict", "JMdict (French)", "Wiktionnaire FR"]
    main, backup = split_dictionaries(ENTRY)                                  # automatique
    assert glosses(main) == ["cat"] and glosses(backup) == ["chat"]
    main, backup = split_dictionaries(ENTRY, "JMdict", "Wiktionnaire FR")
    assert glosses(main) == ["cat (animal)"] and glosses(backup) == ["félin domestique"]
    main, backup = split_dictionaries(ENTRY, "Absent", "none")                # pas ce mot : automatique ; aucune
    assert glosses(main) == ["cat"] and backup == []
    html = card_html([ENTRY], dictionaries=("JMdict", "none"))
    assert "cat (animal)" in html and "chat" not in html


def test_adjust_shortcuts_follow_the_lookup_key():
    assert follow_lookup_key("shift+q", "shift", "ctrl") == "ctrl+q"
    assert follow_lookup_key("shift+d", "shift", "alt") == "alt+d"
    assert follow_lookup_key("ctrl+alt+q", "shift", "ctrl") == "ctrl+alt+q"   # choisi à la main : gardé
    assert follow_lookup_key("shift+q", "shift", "none") == "q"               # simple survol : Q tout seul
    assert follow_lookup_key("q", "none", "ctrl") == "ctrl+q"                 # retour d'un simple survol
    assert follow_lookup_key("shift+q", "none", "ctrl") == "ctrl+q"
    assert follow_lookup_key("ctrl+alt+q", "shift", "none") == "ctrl+alt+q"
    assert follow_lookup_key("ctrl+shift+q", "none", "alt") == "ctrl+shift+q"
    assert follow_lookup_key(None, "shift", "ctrl") is None


def test_settings_tabs_roundtrip_and_lookup_change_moves_the_adjust_keys():
    from PySide6.QtWidgets import QApplication

    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    dlg = SettingsDialog(Settings(), autostart=False, dictionaries=["Jitendex.org", "JMdict (French)"])
    dlg.lookup.setCurrentIndex(dlg.lookup.findData("ctrl"))                   # Maj -> Ctrl
    dlg.main_dict.setCurrentIndex(dlg.main_dict.findData("Jitendex.org"))
    dlg.backup_dict.setCurrentIndex(dlg.backup_dict.findData("none"))
    dlg.cursor_return.setCurrentIndex(dlg.cursor_return.findData("pointer"))
    dlg.mouse_layer.setChecked(False)
    assert not dlg.cursor_return.isEnabled()                                  # sans calque souris : sans objet
    dlg._accept()
    s, _ = dlg.result_settings()
    assert (s.lookup_key, s.shorter_hotkey, s.longer_hotkey) ==         ("ctrl", f"ctrl+{SHORTER_KEY}", f"ctrl+{LONGER_KEY}")                   # Q / D en AZERTY, A / D en QWERTY
    assert (s.main_dictionary, s.backup_dictionary, s.cursor_return, s.mouse_layer) == \
        ("Jitendex.org", "none", "pointer", False)
    old = Settings(main_dictionary="Ancien dico")                             # navigateur fermé : choix gardé
    dlg2 = SettingsDialog(old, autostart=False)
    assert dlg2.main_dict.currentData() == "Ancien dico"


def test_known_word_decks_become_an_anki_search_and_back():
    from ukiyomi.config import decks_query, query_decks
    assert decks_query([]) == "deck:*" and query_decks("deck:*") == []
    q = decks_query(["Japanese::Vocab", "Japanese::Workbook 文法"])
    assert q == 'deck:Japanese::Vocab OR "deck:Japanese::Workbook 文法"'
    assert query_decks(q) == ["Japanese::Vocab", "Japanese::Workbook 文法"]
    assert query_decks('deck:"X Y"') == ["X Y"] and query_decks("deck:A tag:x") is None   # tapée à la main


def test_known_word_decks_are_checked_in_a_tree():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    decks = ["Japanese", "Japanese::Vocab", "Japanese::Vocab::Genki 1", "Japanese::Workbook 文法", "Sciences"]
    dlg = SettingsDialog(Settings(anki_known_query="deck:Japanese::Vocab"), autostart=False, anki_decks=decks)
    tree = dlg.known_decks
    genki = tree._items["Japanese::Vocab::Genki 1"]
    assert genki.checkState(0) == Qt.CheckState.Checked and genki.isDisabled()  # compris dans Vocab
    assert tree.checked_decks() == ["Japanese::Vocab"]
    tree._items["Japanese::Workbook 文法"].setCheckState(0, Qt.CheckState.Checked)
    assert "Workbook 文法" in dlg.known_label.text()
    dlg._accept()
    assert dlg.result_settings()[0].anki_known_query == 'deck:Japanese::Vocab OR "deck:Japanese::Workbook 文法"'
    custom = SettingsDialog(Settings(anki_known_query="deck:Japanese tag:vocab"), autostart=False, anki_decks=decks)
    custom._accept()                                                          # rien coché : recherche gardée
    assert custom.result_settings()[0].anki_known_query == "deck:Japanese tag:vocab"
    closed = SettingsDialog(Settings(anki_known_query="deck:Japanese::Vocab"), autostart=False)   # Anki fermé
    assert closed.known_decks.checked_decks() == ["Japanese::Vocab"] and "Anki est fermé" in closed.known_label.text()


def test_simple_hover_settings_get_plain_q_and_d(tmp_path):
    import json
    from ukiyomi.config import SHORTER_KEY
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"lookup_key": "none", "shorter_hotkey": f"shift+{SHORTER_KEY}",
                                "longer_hotkey": "ctrl+alt+d"}), encoding="utf-8")
    s = Settings.load(path)
    assert (s.shorter_hotkey, s.longer_hotkey) == (SHORTER_KEY, "ctrl+alt+d")   # celui choisi à la main reste


@pytest.mark.skipif(sys.platform != "win32", reason="Windows uniquement (codes de position du clavier)")
def test_default_adjust_keys_follow_the_place_on_the_keyboard():
    from ukiyomi.config import LONGER_KEY, SHORTER_KEY
    from ukiyomi.native.windows.system import key_at, physical_key
    assert physical_key("a") == key_at(0x1E, "a") and physical_key("d") == key_at(0x20, "d")
    assert key_at(0x1E, "a") in ("a", "q") and key_at(0x20, "d") == "d"     # QWERTY : A / D ; AZERTY : Q / D
    assert key_at(0x7FF, "x") == "x"                                       # touche inconnue : lettre de secours
    s = Settings()                                                         # simple survol : la touche seule
    assert (s.shorter_hotkey, s.longer_hotkey) == (SHORTER_KEY, LONGER_KEY)


def test_default_adjust_keys_follow_the_lookup_key_of_older_settings(tmp_path):
    import json

    from ukiyomi.config import LONGER_KEY, SHORTER_KEY
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"lookup_key": "shift"}), encoding="utf-8")       # sans raccourcis : Maj+Q / Maj+D
    s = Settings.load(path)
    assert (s.shorter_hotkey, s.longer_hotkey) == (f"shift+{SHORTER_KEY}", f"shift+{LONGER_KEY}")
    path.write_text(json.dumps({"lookup_key": "none", "shorter_hotkey": f"shift+{SHORTER_KEY}"}), encoding="utf-8")
    assert Settings.load(path).shorter_hotkey == SHORTER_KEY                     # ancien défaut en simple survol
    path.write_text("[1, 2]", encoding="utf-8")                                  # fichier abîmé : défauts
    assert Settings.load(path) == Settings()


def test_wheel_on_the_layer_lengthens_or_shortens_the_word():
    from test_adjust import make_app
    app = make_app()
    app.s.wheel_adjust = True                                                  # Mac : désactivé par défaut
    steps = []
    app.adjust_match = steps.append
    app._on_layer_button("wheel", 120, 300, 200)                             # un cran vers le haut
    app._on_layer_button("wheel", -240, 300, 200)                            # deux crans vers le bas
    app._on_layer_button("wheel", 60, 300, 200)                              # molette fine : demi-cran…
    assert steps == [1, -1, -1]
    app._on_layer_button("wheel", 60, 300, 200)                              # … puis l'autre moitié
    assert steps == [1, -1, -1, 1]
    app.s.wheel_adjust = False
    app._on_layer_button("wheel", 120, 300, 200)                             # réglage coupé : rien
    assert steps == [1, -1, -1, 1]
    app.s.wheel_adjust, app.shown = True, None
    app._on_layer_button("wheel", 120, 300, 200)                             # pas de fiche : rien
    assert steps == [1, -1, -1, 1]


class WheelLayer:
    """Crochet souris sans calque : seulement la molette, retenue pendant qu'une fiche est affichée."""
    def __init__(self, active=False):
        self.active, self.wheel_only, self.captures, self.events = active, False, [], []

    def capture_wheel(self, on):
        self.captures.append(on)
        self.wheel_only = on

    def take_events(self):
        out, self.events = self.events, []
        return out

    def ack(self):
        pass


def test_without_the_layer_the_wheel_is_taken_only_while_a_card_is_shown():
    from test_adjust import make_app
    app = make_app()
    app.s.wheel_adjust = True                                                  # Mac : désactivé par défaut
    app.layer, app._wheel_capturing = WheelLayer(), False
    app.beat_timer = type("T", (), {"start": lambda self: None, "stop": lambda self: None})()
    app.hotkeys = type("H", (), {"register": lambda self, h, s: True, "unregister": lambda self, h: None})()
    app._set_adjust_keys(True)                                                # fiche affichée
    app._set_adjust_keys(False)                                               # fiche fermée : molette rendue
    assert app.layer.captures == [True, False]
    steps = []
    app.adjust_match = steps.append
    app._set_adjust_keys(True)
    app.layer.events = [("wheel", 120, 300, 200), ("wheel", -120, 300, 200)]
    app._on_pointer()                                                         # crans signalés par le crochet
    assert steps == [1, -1]
    app._set_adjust_keys(False)
    app.s.wheel_adjust = False                                                # réglage coupé : jamais prise
    app._set_adjust_keys(True)
    assert app.layer.captures == [True, False, True, False]
    app.s.wheel_adjust, app.layer = True, WheelLayer(active=True)             # calque souris : il la retient déjà
    app._set_adjust_keys(False)
    app._set_adjust_keys(True)
    assert app.layer.captures == []


def test_resize_shortcuts_can_be_left_empty_when_keys_are_taken(monkeypatch):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QApplication

    import ukiyomi.settings_ui as ui
    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    warnings = []
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *a: warnings.append(a[1]))   # pas de vraie fenêtre
    dlg = SettingsDialog(Settings(mouse_layer=False), autostart=False)
    assert dlg.wheel_adjust.isEnabled()                                       # utile aussi sans calque souris
    dlg.shorter_key.clear()
    dlg.longer_key.clear()                                                    # Q / D servent déjà dans le jeu
    dlg.wheel_adjust.setChecked(False)
    dlg._accept()
    s, _ = dlg.result_settings()
    assert (s.shorter_hotkey, s.longer_hotkey, s.wheel_adjust) == ("", "", False)
    dlg2 = SettingsDialog(Settings(), autostart=False)
    dlg2.longer_key.setKeySequence(QKeySequence(SHORTER_KEY.upper()))          # deux fois le même : refusé
    dlg2._accept()
    assert warnings == ["Raccourcis identiques"] and dlg2.result() != dlg2.DialogCode.Accepted

    class Hotkeys:
        def __init__(self):
            self.registered = []

        def register(self, hid, spec):
            self.registered.append(spec)
            return True
    from ukiyomi.app import App
    app = App.__new__(App)
    app.s, app.hotkeys, app._adjust_registered = s, Hotkeys(), False
    app._set_adjust_keys(True)
    assert app.hotkeys.registered == []                                      # rien n'est pris à Windows


class FakeLayer:
    def __init__(self):
        self.active, self.pos, self.warps = True, (640, 360), []
        self.state = type("S", (), {"engaged": True})()

    def release(self, warp=None):
        self.warps.append(warp)
        self.active = self.state.engaged = False


@pytest.fixture
def app(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ukiyomi.app import App
    from ukiyomi.overlay import Overlay
    saved = []
    monkeypatch.setattr(Settings, "save", lambda self, *a, **k: saved.append(True))
    import ukiyomi.app as app_module
    if app_module.MouseLayer is None:   # Mac : pas de calque souris ; le menu rapide de Windows est testé quand même
        monkeypatch.setattr(app_module, "MouseLayer", object)
    a = App.__new__(App)
    a.s, a.saved = Settings(region=[0, 0, 100, 100], mouse_layer=True), saved   # Mac : désactivé par défaut
    a.overlay = Overlay(exclude_capture=False)
    a.beat_timer = type("T", (), {"stop": lambda self: None})()
    return a


@pytest.mark.parametrize("mode,expected", [("initial", None), ("pointer", (640, 360))])
def test_cursor_comes_back_where_the_setting_says(app, mode, expected):
    app.s.cursor_return, app.layer = mode, FakeLayer()
    app._release_layer()
    assert app.layer.warps == [expected]


def menus(app):
    """Menu du clic droit (en partie) et menu rapide du clic gauche, comme _make_tray les construit."""
    from PySide6.QtWidgets import QMenu
    menu = QMenu()
    app._act_read, app._act_region = menu.addAction(""), menu.addAction("")
    from ukiyomi.config import CAPTURE_MODES
    app._mode_actions = {k: [] for k in CAPTURE_MODES}
    app._layer_actions, app._return_actions = [], {"initial": [], "pointer": []}
    app._add_mode_actions(menu.addMenu("Zone lue"))
    app._add_layer_action(menu)
    app.tray = type("Tray", (), {"setToolTip": lambda self, t: None})()
    app._adjust_registered = False
    quick = app._make_quick_menu()
    app._refresh_menu()
    return menu, quick


def test_quick_menu_and_tray_menu_share_the_same_settings(app):
    menu, quick = menus(app)
    labels = [a.text().strip() for a in quick.actions() if a.text()]
    keys = (["⇧ Maj", "⌘ Commande", "⌥ Option  (sert à copier)"] if sys.platform == "darwin"
            else ["Maj", "Ctrl", "Alt  (sert à copier)"])
    assert labels == ["Connexions", "… Yomitan", "… Anki", "Touche pour chercher", *keys, "Aucune (simple survol)",
                      "Souris sur le calque", "Retour de la souris", "À sa place d'avant la lecture",
                      "Là où est le pointeur d'Ukiyomi", "Zone lue", "Fenêtre sous la souris",
                      "Autour de la souris", "Écran entier", "Zone fixe"]
    app._return_actions["pointer"][0].trigger()                               # menu rapide
    app._mode_actions["screen"][1].trigger()
    app._layer_actions[1].trigger()                                           # calque souris coupé
    assert (app.s.cursor_return, app.s.capture_mode, app.s.mouse_layer) == ("pointer", "screen", False)
    assert app._mode_actions["screen"][0].isChecked() and not app._layer_actions[0].isChecked()  # menu du clic droit
    assert not app._return_actions["pointer"][0].isEnabled() and len(app.saved) == 3


def test_lookup_key_from_the_quick_menu_moves_the_adjust_shortcuts(app):
    from ukiyomi.native import VK
    menu, quick = menus(app)
    assert app._lookup_actions["none"].isChecked() and not app._lookup_actions["alt"].isEnabled()   # Alt : copie
    app._lookup_actions["ctrl"].trigger()
    assert (app.s.lookup_key, app.lookup_vk) == ("ctrl", VK["ctrl"])
    q, d = app.s.shorter_hotkey.split("+")[-1], app.s.longer_hotkey.split("+")[-1]   # Q / D en AZERTY
    assert (app.s.shorter_hotkey, app.s.longer_hotkey) == (f"ctrl+{q}", f"ctrl+{d}")
    app._lookup_actions["none"].trigger()                                     # simple survol
    assert (app.s.lookup_key, app.lookup_vk, app.s.shorter_hotkey, app.s.longer_hotkey) == ("none", None, q, d)
    app.set_lookup_key("alt")                                                 # sert à copier : refusé
    assert app.s.lookup_key == "none" and app._lookup_actions["none"].isChecked()


def test_connection_state_in_the_quick_menu_and_tooltip_lantern_never_dimmed(app):
    menu, quick = menus(app)
    icons, tips = [], []
    app.tray = type("Tray", (), {"setToolTip": lambda self, t: tips.append(t),
                                 "setIcon": lambda self, i: icons.append(i)})()
    app.links, app._links_busy = {"yomitan": None, "anki": None}, True
    app._on_links(False, False)                                                # navigateur et Anki fermés
    texts = [a.text().strip() for a in quick.actions()]
    assert "✗ Yomitan ne répond pas : navigateur fermé ?" in texts and "✗ Anki fermé : pas de ＋ ni de ✓" in texts
    assert "Yomitan ne répond pas" in tips[-1] and "Anki fermé" in tips[-1]
    assert not app._links_busy
    app._on_links(True, True)
    texts = [a.text().strip() for a in quick.actions()]
    assert "✓ Yomitan (navigateur)" in texts and "✓ Anki" in texts and "\n" not in tips[-1]
    assert icons == []                                                          # la lanterne ne change jamais
