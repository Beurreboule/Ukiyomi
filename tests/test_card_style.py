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


def ink_box(img, back):
    """Rectangle (gauche, haut, droite, bas) des pixels du symbole : ni transparents, ni du fond du cadre."""
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 128 and abs(c.red() - back.red()) + abs(c.green() - back.green()) > 120:
                xs.append(x)
                ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def test_card_buttons_are_drawn_with_their_symbol_in_the_middle():
    """Les symboles des polices (▶ ＋ ↗) tombaient trop haut dans leur cadre : les boutons sont dessinés."""
    from PySide6.QtGui import QColor
    from ukiyomi.overlay import ICON_BACK, card_icon
    for ratio in (1.0, 2.0):
        for name in ("add", "open", "play", "done", "busy"):
            img = card_icon(name, 22, ratio)
            assert img.width() == img.height() == round(22 * ratio)          # net : un pixel d'image par pixel d'écran
            back = ICON_BACK if name in ("add", "open", "play") else QColor(0, 0, 0)
            left, top, right, bottom = ink_box(img, back)
            side = img.width() - 1
            assert abs(top - (side - bottom)) <= ratio                          # centré de haut en bas
            if name != "play":                                                   # ▶ : un peu à droite, voulu
                assert abs(left - (side - right)) <= ratio
            else:
                assert 0 <= left - (side - right) <= 3 * ratio
    assert card_icon("add", 22, 1.0).pixelColor(11, 0) == ICON_BACK            # ▶ ＋ ↗ : dans un cadre
    assert card_icon("done", 22, 1.0).pixelColor(11, 0).alpha() == 0           # ✓ … : sur le fond de la fiche


def test_card_buttons_follow_the_text_size_and_are_not_copied():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ukiyomi.card import ICON_NAMES, ICON_SCHEME
    from ukiyomi.overlay import CardPopup
    card = card_html([ENTRY], anki_button_shown=True, audio_link=True)
    assert "width='22' height='22'" in card and "width='29' height='29'" in styled_card(card, 1.3)
    popup = CardPopup(exclude_capture=False)
    popup.icon_ratio = 2.0                                                       # fiche sur un écran Retina
    popup.set_style(1.3)
    popup.set_card(card)
    doc = popup.view.document()
    for name in ICON_NAMES:
        img = doc.resource(QTextDocument.ResourceType.ImageResource, QUrl(ICON_SCHEME + name))
        assert img.width() == 58                                                 # 29 px × 2
    popup.view.selectAll()
    text = popup.selected_text()
    assert "to read" in text and "\ufffc" not in text                          # les boutons ne sont pas copiés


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
