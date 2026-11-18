"""Taille du texte et thème de la fiche (réglages), démarrage silencieux."""
import json
import re

from ukiyomi.card import LIGHT_TEXT, card_html, styled_card
from ukiyomi.config import Settings

ENTRY = {"headwords": [{"term": "読む", "reading": "よむ", "sources": [{"originalText": "読んだ"}]}],
         "definitions": [{"dictionary": "Jitendex", "entries": ["to read"]}],
         "frequencies": [{"dictionary": "BCCWJ", "frequency": 300}]}


def test_text_size_scales_every_pixel_size_and_dark_theme_is_unchanged():
    card = card_html([ENTRY], anki_button_shown=True)
    assert styled_card(card) == card
    bigger = styled_card(card, 1.5)
    assert "font-size: 33px" in bigger and "font-size: 22px" not in bigger        # mot : 22 px -> 33 px
    assert bigger.count("px") == card.count("px")


def test_light_theme_darkens_text_but_keeps_light_text_on_colored_badges():
    card = card_html([ENTRY], anki_button_shown=True)
    light = styled_card(card, theme="light")
    assert "color: #FFFFFF" not in light and "color: #1A1A1A" in light            # mot en noir sur fond clair
    assert "color:#FEFEFE" in light and "background-color:" in light              # badge : texte blanc gardé
    text_colors = {c.upper() for c in re.findall(r"(?<![\w-])color:\s*(#[0-9A-Fa-f]{6})", light)}
    assert not text_colors & set(LIGHT_TEXT)                                       # plus aucune couleur « sombre »


def test_popup_follows_the_chosen_size_and_theme():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ukiyomi.overlay import POPUP_WIDTH, CardPopup
    popup = CardPopup(exclude_capture=False)
    card = card_html([ENTRY])
    popup.set_card(card)
    small = popup.size()
    popup.set_style(1.3, "light")
    popup.set_card(card)
    assert popup.width() == round(POPUP_WIDTH * 1.3) and popup.height() > small.height()
    assert popup.theme == "light" and "#1A1A1A" in popup.view.toHtml().upper()


def test_wrong_size_or_theme_fall_back_and_silent_start_is_kept(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"card_scale": 77, "card_theme": "pink", "startup_notice": False}), encoding="utf-8")
    s = Settings.load(path)
    assert (s.card_scale, s.card_theme, s.startup_notice) == (100, "dark", False)


def test_ready_notification_only_when_wanted():
    from ukiyomi.app import App
    for wanted in (True, False):
        app = App.__new__(App)
        app.s = Settings(startup_notice=wanted, setup_shown=True)
        notes = []
        app.notify = lambda text, error=False: notes.append((text, error))
        app._register_hotkeys = lambda: []
        app.qapp = type("Qt", (), {"exec": lambda self: 0})()
        app.lookup_vk = None
        app.shutdown = lambda: None
        app.start()
        assert bool(notes) == wanted
        app._register_hotkeys = lambda: ["Alt+S"]                                  # raccourci pris : toujours dit
        notes.clear()
        app.start()
        assert notes and notes[0][1] is True
