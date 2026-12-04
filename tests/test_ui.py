"""Tests de l'étape 2 : raccourcis, fiche, détection d'écran modifié, placement et rendu du calque."""
import threading

import pytest
from PIL import Image, ImageDraw

from ukiyomi.card import card_html, short_dict
from ukiyomi.change import ChangeDetector
from ukiyomi.native.windows.input import IS_WINDOWS, MOD_ALT, MOD_CONTROL, parse_hotkey
from ukiyomi.yomitan import extract_senses


# ------------------------------------------------------------------ raccourcis
def test_parse_hotkey():
    assert parse_hotkey("alt+s") == (MOD_ALT, ord("S"))
    assert parse_hotkey("Ctrl + Alt + F12") == (MOD_CONTROL | MOD_ALT, 0x7B)
    assert parse_hotkey("esc") == (0, 0x1B)
    for bad in ["", "hyper+s", "alt+é"]:
        with pytest.raises(ValueError):
            parse_hotkey(bad)


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_hotkey_thread_roundtrip():
    from ukiyomi.native.windows.input import HotkeyThread
    got, ev = [], threading.Event()
    hk = HotkeyThread(lambda i: (got.append(i), ev.set()))
    hk.start()
    try:
        assert hk.register(41, "ctrl+alt+shift+f11")
        other = HotkeyThread(lambda i: None)
        other.start()
        assert not other.register(42, "ctrl+alt+shift+f11")  # déjà pris
        other.stop()
        hk.simulate(41)
        assert ev.wait(1) and got == [41]
    finally:
        hk.stop()
        hk.join(1)
    assert not hk.is_alive()


# ------------------------------------------------------------------ fiche
JITENDEX_LIKE = {"type": "structured-content", "content": [
    {"tag": "span", "title": "Ichidan verb", "data": {"code": "v1"}, "content": "1-dan"},
    {"tag": "ol", "content": [
        {"tag": "li", "data": {"sense-number": "1"}, "content": [
            {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": "to eat"}]},
            {"tag": "div", "data": {"content": "extra-info"}, "content": "EXEMPLE À IGNORER"}]},
        {"tag": "li", "data": {"sense-number": "2"}, "content": [
            {"tag": "span", "title": "colloquial", "content": "col"},
            {"tag": "ul", "data": {"content": "glossary"}, "content": [
                {"tag": "li", "content": "to live on"}, {"tag": "li", "content": "<b>"}]}]}]}]}


def test_extract_senses_keeps_glosses_and_tags_only():
    senses = extract_senses([JITENDEX_LIKE])
    assert [(s.tags, s.glosses) for s in senses] == [(["1-dan"], ["to eat"]), (["1-dan", "col"], ["to live on", "<b>"])]
    assert [s.glosses for s in extract_senses(["manger", "  "])] == [["manger"]]


EXAMPLE = {"tag": "div", "data": {"content": "extra-info"}, "content": {
    "tag": "div", "data": {"content": "example-sentence"}, "content": [
        {"tag": "div", "data": {"content": "example-sentence-a"}, "content": [
            "もっと", {"tag": "ruby", "content": ["果", {"tag": "rt", "content": "くだ"}]}, "物を",
            {"tag": "span", "data": {"content": "example-keyword"}, "content": "食べる"}, "べきです。"]},
        {"tag": "div", "data": {"content": "example-sentence-b"}, "content": [
            "You should eat more fruit.", {"tag": "span", "data": {"content": "attribution-footnote"}, "content": "[1]"}]}]}}


def test_usually_kana_is_shown_when_the_main_sense_says_so():
    uk = {"type": "structured-content", "content": [
        {"tag": "span", "title": "Ichidan verb", "data": {"code": "v1"}, "content": "1-dan"},
        {"tag": "span", "title": "word usually written using kana alone", "data": {"code": "uk"}, "content": "kana"},
        {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": "to be able to do"}]}]}
    senses = extract_senses([uk])
    assert senses[0].usually_kana and senses[0].codes == ["v1", "uk"]

    def entry(term, reading, content):
        return {"headwords": [{"term": term, "reading": reading}],
                "definitions": [{"dictionary": "Jitendex.org", "entries": [content]}]}
    assert "usually kana" in card_html([entry("出来る", "できる", uk)])
    assert "usually kana" not in card_html([entry("できる", "できる", uk)])        # déjà écrit en kana
    assert "usually kana" not in card_html([entry("食べる", "たべる", JITENDEX_LIKE)])


def test_examples_are_extracted_without_furigana():
    content = {"type": "structured-content", "content": [{"tag": "li", "data": {"sense-number": "1"}, "content": [
        {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": "to eat"}]}, EXAMPLE]}]}
    ex = extract_senses([content])[0].examples[0]
    assert ex.jp_html == "もっと果物を<span class='kw'>食べる</span>べきです。"
    assert ex.en == "You should eat more fruit."


def test_minimal_card_order_and_content():
    from ukiyomi.card import rank_color
    content = {"type": "structured-content", "content": [{"tag": "li", "data": {"sense-number": "1"}, "content": [
        {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": g} for g in
                                                                 ["to eat", "to dine", "to feed", "to munch"]]},
        EXAMPLE]}]}
    entry = {"headwords": [{"term": "食べる", "reading": "たべる", "sources": [{"originalText": "食べた"}],
                            "tags": [{"name": "⭐"}, {"name": "news13k"}]}],
             "frequencies": [{"dictionary": "BCCWJ", "frequency": 266, "headwordIndex": 0},
                             {"dictionary": "BCCWJ", "frequency": 199, "headwordIndex": 0}],
             "inflectionRuleChainCandidates": [{"inflectionRules": [{"name": "-た"}]}],
             "definitions": [{"dictionary": "Jitendex.org [2025-03-04]", "entries": [content]},
                             {"dictionary": "JMdict (French) [2025-03-17]", "entries": ["manger"]},
                             {"dictionary": "JMdict (French) [2025-03-17]", "entries": ["se <nourrir>"]}]}
    other = {"headwords": [{"term": "食", "reading": "しょく"}], "definitions": []}
    h = card_html([entry, other])
    order = [h.index(x) for x in ["食べる", "news13k", "BCCWJ 199", "食べた ← -た", "to eat; to dine; to feed; …",
                                  "You should eat more fruit.", "manger · se &lt;nourrir&gt;", "食 しょく"]]
    assert order == sorted(order)
    assert "[1]" not in h and "くだ" not in h  # ni renvoi de source, ni furigana dans l'exemple
    assert rank_color(199) != rank_color(30000)
    assert short_dict("Jitendex.org [2025-03-04]") == "Jitendex.org"


# ------------------------------------------------------------------ écran modifié
def _frame(text_color=0, clock="12:00", shift=0):
    im = Image.new("RGB", (800, 400), "white")
    d = ImageDraw.Draw(im)
    for i in range(6):  # « dialogue » : des barres sombres qui imitent du texte
        d.rectangle([60 + i * 100, 300 + shift, 130 + i * 100, 330 + shift], fill=(text_color,) * 3)
    d.text((740, 10), clock, fill="black")
    return im


def test_change_detector_ignores_small_changes_but_sees_new_text():
    regions = [(50, 290, 700, 340), (735, 5, 790, 25)]  # dialogue + horloge
    det = ChangeDetector(_frame(), regions)
    assert not det.changed(_frame())                       # identique
    assert not det.changed(_frame(clock="12:01"))          # seule l'horloge change
    assert det.changed(_frame(shift=40))                   # le texte a bougé (défilement / nouvelle réplique)


# ------------------------------------------------------------------ calque
def test_place_popup_and_runs():
    from PySide6.QtCore import QPointF, QRectF, QSizeF

    from ukiyomi.model import Box, Char
    from ukiyomi.overlay import place_popup, runs
    area = QRectF(0, 0, 1000, 800)
    below = place_popup(QRectF(100, 100, 60, 30), QSizeF(300, 200), area, vertical=False)
    assert below == QPointF(100, 138)
    above = place_popup(QRectF(100, 700, 60, 30), QSizeF(300, 200), area, vertical=False)
    assert above.y() == 700 - 8 - 200
    left = place_popup(QRectF(900, 100, 30, 120), QSizeF(300, 200), area, vertical=True)
    assert left.x() == 900 - 8 - 300
    clamped = place_popup(QRectF(950, 100, 40, 30), QSizeF(300, 200), area, vertical=False)
    assert clamped.x() == 1000 - 300 - 4
    chars = [Char("a", Box(10 + 20 * i, 10, 20, 20)) for i in range(3)] + [Char("b", Box(10, 60, 20, 20))]
    assert [len(r) for r in runs(chars)] == [3, 1]


def test_overlay_renders_highlight_and_popup():
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from ukiyomi.model import Box, Char
    from ukiyomi.overlay import Overlay
    QApplication.instance() or QApplication([])
    ov = Overlay(exclude_capture=False)
    ov.cover(QRect(0, 0, 800, 600), 1.0, (0, 0))
    span = [Char(c, Box(110 + 20 * i, 110, 20, 20)) for i, c in enumerate("日本")]
    ov.set_hover(span[0], span, "<b>日本</b> 【にほん】<div>Japan</div>", vertical=False)
    img = QImage(800, 600, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    ov.render_all(p)   # calque + fenêtre de la fiche
    p.end()
    hl = img.pixelColor(120, 110)            # dans le mot surligné : teinte jaune
    assert hl.red() > 200 and hl.blue() < 230
    popup = img.pixelColor(400, 140)         # dans la fiche (sous le mot) : fond sombre
    assert popup.red() < 80
    assert img.pixelColor(700, 500) == QColor("white")  # ailleurs : transparent


def test_card_popup_is_selectable_and_plus_link_emits():
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication

    from ukiyomi.card import ADD_LINK, card_html
    from ukiyomi.overlay import CardPopup
    app = QApplication.instance() or QApplication([])
    popup = CardPopup(exclude_capture=False)
    entry = {"headwords": [{"term": "食べる", "reading": "たべる"}],
             "definitions": [{"dictionary": "Jitendex.org", "entries": ["to eat"]}]}
    popup.set_card(card_html([entry], anki_button_shown=True))
    assert popup.height() > 40 and popup.view.height() > 20       # taille calée sur le contenu
    got = []
    popup.link_clicked.connect(got.append)
    popup.view.anchorClicked.emit(QUrl(ADD_LINK))                   # clic sur « ＋ »
    assert got == [ADD_LINK]
    saved = app.clipboard().text()                                  # on rend le presse-papiers intact
    try:
        popup.view.selectAll()
        popup.view.copy()                                           # Ctrl+C
        assert "to eat" in app.clipboard().text() and "食べる" in app.clipboard().text()
    finally:
        app.clipboard().setText(saved)
    popup.set_card(None)
    assert popup.html is None and not popup.isVisible()


def test_popup_goes_above_when_unfolded_kanji_would_not_fit_below():
    """Fiche qui tient sous le mot, mais plus une fois les kanji dépliés : placée d'emblée au-dessus, pour
    qu'un clic sur un kanji ne la fasse pas sauter sur le mot (la souris le quitterait, la fiche se fermerait)."""
    from PySide6.QtCore import QRectF, QSizeF

    from ukiyomi.overlay import place_popup
    area, word = QRectF(0, 0, 1000, 800), QRectF(100, 500, 60, 30)
    assert place_popup(word, QSizeF(300, 200), area, vertical=False).y() == 538            # tient : dessous
    above = place_popup(word, QSizeF(300, 200), area, vertical=False, room=300)            # 538 + 300 > 800
    assert above.y() == 500 - 8 - 200
    grown = place_popup(word, QSizeF(300, 300), area, vertical=False, room=300)            # dépliée : vers le haut
    assert grown.y() + 300 == above.y() + 200


def test_card_popup_measures_unfolded_card():
    from PySide6.QtWidgets import QApplication

    from ukiyomi.app import KANJI_PLACEHOLDER
    from ukiyomi.card import card_html
    from ukiyomi.overlay import CardPopup
    QApplication.instance() or QApplication([])
    popup = CardPopup(exclude_capture=False)
    entry = {"headwords": [{"term": "食事", "reading": "しょくじ"}],
             "definitions": [{"dictionary": "Jitendex.org", "entries": ["meal"]}]}
    folded = card_html([entry], kanji_links=True)
    unfolded = card_html([entry], kanji_links=True, kanji={c: KANJI_PLACEHOLDER for c in "食事"})
    popup.set_card(folded, unfolded=unfolded)
    assert popup.room > popup.height() + 30          # deux lignes de kanji en plus
    # marge de sécurité : plus haut que la fiche dépliée mesurée (vrais kanji aux sens plus longs)
    popup.set_card(unfolded)
    assert popup.room == 0
    popup.set_card(folded, unfolded=unfolded)
    assert popup.room >= popup.height() * 1.15 or popup.room >= popup.height() + 40
    popup.set_card(folded)
    assert popup.room == 0


def test_popup_stays_out_of_the_taskbar():
    """Barre des tâches en bas : la place sous le mot se compte sans elle, la fiche ne passe pas dessous."""
    from PySide6.QtCore import QRectF
    from PySide6.QtWidgets import QApplication

    from ukiyomi.overlay import Overlay
    QApplication.instance() or QApplication([])
    ov = Overlay(exclude_capture=False)
    ov.resize(1000, 800)
    ov._usable = QRectF(0, 0, 1000, 752)              # barre des tâches de 48 px
    ov.popup.set_card("<div>x</div>")
    ov.popup.resize(300, 200)
    ov.popup.room = 220
    ov._rect = lambda chars: QRectF(100, 500, 60, 30)  # mot à 530 : 538 + 220 > 752 - 4, mais < 800
    ov.span, ov.vertical = [object()], False
    r = ov.popup_rect()
    assert r.bottom() <= 500                          # au-dessus du mot, pas sous la barre des tâches
    ov._usable = None
    assert ov.popup_rect().top() == 538               # écran entier : la fiche tiendrait dessous
