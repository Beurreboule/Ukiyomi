"""Sélection au survol (Alt maintenu) pour copier le texte lu par l'OCR."""
import pytest

from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_page
from ukiyomi.model import Box
from ukiyomi.selection import Pos, Selection, pos_of, preview

LINES = [("教室を出たところで、", 0), ("女の子とぶつかった。", 1), ("次の場面", 8)]   # (texte, rangée)


def make_page():
    raws = []
    for text, row in LINES:
        y = 120 + 60 * row
        words = [RawWord(ch, Box(120 + 40 * i, y, 40, 40)) for i, ch in enumerate(text)]
        raws.append(RawLine(text, Box(100 + 20 * len(text), y, 40 * len(text), 40), words))
    return build_page(raws, 2000, 1200)


def at(row, i):
    """Centre du i-ème caractère de la rangée."""
    return 120 + 40 * i, 120 + 60 * row


def test_selection_follows_reading_order_across_lines_and_blocks():
    page = make_page()
    assert [b.text for b in page.blocks] == ["教室を出たところで、女の子とぶつかった。", "次の場面"]
    a = pos_of(page, page.hit(*at(0, 2)))
    sel = Selection(page, a, a)
    assert sel.move(a) is False and not sel.active                        # pas encore bougé
    assert sel.move(pos_of(page, page.hit(*at(1, 3)))) is True            # devient visible
    assert sel.text() == "を出たところで、女の子と"                           # une phrase, sans retour à la ligne
    sel.move(None)                                                          # entre deux lignes : inchangé
    assert sel.text() == "を出たところで、女の子と"
    sel.move(pos_of(page, page.hit(*at(8, 1))))
    assert sel.text() == "を出たところで、女の子とぶつかった。\n次の"         # un bloc par ligne
    back = Selection(page, a, Pos(0, 0), active=True)                       # vers l'arrière : même résultat
    assert back.text() == "教室を" and len(back.chars()) == 3
    assert preview("あ" * 30) == "あ" * 24 + "…" and preview("一\n二") == "一 / 二"


# ------------------------------------------------------------------ dans l'application
class Overlay:
    def __init__(self):
        self.span, self.copied, self.selecting, self.banner, self.hover = [], False, False, None, None

    def set_hover(self, hover, span, card, vertical, unfolded=None):
        self.hover, self.span, self.copied, self.selecting = hover, span, False, False

    def show_selection(self, span, vertical):
        self.span, self.copied, self.selecting = span, False, True

    def flash_copied(self, span, vertical):
        self.span, self.copied = span, True

    def clear_hover(self):
        self.span, self.copied, self.hover = [], False, None

    def show_banner(self, text, ms=0):
        self.banner = text


@pytest.fixture
def app(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import ukiyomi.app as appmod
    keys = {"alt": False, "other": False}
    masked = []
    monkeypatch.setattr(appmod, "key_down", lambda vk: keys["alt"] if vk == appmod.VK["alt"] else False)
    monkeypatch.setattr(appmod, "other_key_down", lambda: keys["other"])
    monkeypatch.setattr(appmod, "mask_menu_key", lambda: masked.append(True))
    a = appmod.App.__new__(appmod.App)
    a.page, a.overlay, a.active, a.shown, a.cur_key, a.req = make_page(), Overlay(), True, None, None, 0
    a.sel_vk, a.sel, a._sel_press, a._sel_drawn = appmod.VK["alt"], None, None, None
    a._adjust_registered = False
    a.copied = []
    a._set_clipboard = a.copied.append
    a.keys, a.masked = keys, masked
    return a


def step(app, row, i, alt=True, other=False):
    app.keys.update(alt=alt, other=other)
    return app._poll_selection(*at(row, i), on_card=False)


def test_alt_glide_then_release_copies_the_text(app):
    assert step(app, 0, 4) is False                         # Alt sur le mot : rien de visible encore
    assert step(app, 0, 8) is True and app.masked == [True]  # glissé : sélection visible, menu neutralisé
    assert len(app.overlay.span) == 5 and app.overlay.selecting and not app.overlay.copied   # en bleu
    assert step(app, 1, 1) is True and len(app.overlay.span) == 8
    assert step(app, 1, 1, alt=False) is True               # relâché : copié
    assert app.copied == ["たところで、女の"] and app.overlay.copied
    assert app.overlay.banner == "Copié : たところで、女の" and app.sel is None


def test_alt_without_gliding_or_with_another_key_copies_nothing(app):
    step(app, 0, 4)
    step(app, 0, 4, alt=False)                              # Alt seul (ou Alt+A sur le mot) : pas de copie
    assert app.copied == [] and app.masked == []
    step(app, 0, 1)
    step(app, 0, 6)                                         # sélection visible…
    step(app, 0, 6, other=True)                             # … puis Tab / A / F4 : annulée
    step(app, 0, 9)
    step(app, 0, 9, alt=False)
    assert app.copied == [] and app.overlay.span == []


def test_alt_still_held_from_the_read_shortcut_is_ignored(app):
    app._sel_press = "stale"                                # Alt+S : Alt encore enfoncé à l'ouverture
    step(app, 0, 1)
    assert step(app, 0, 7) is False and app.sel is None
    step(app, 0, 7, alt=False)
    assert app.copied == []
    step(app, 0, 0)                                         # appui suivant : normal
    step(app, 0, 3)
    step(app, 0, 3, alt=False)
    assert app.copied == ["教室を出"]
