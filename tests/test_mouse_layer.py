"""Souris sur le calque : décisions du crochet, clics sur la fiche, et (sur demande) vrai crochet Windows."""
import os
import time

import pytest

from ukiyomi.mouse_layer import WM_MOUSEMOVE, WM_MOUSEWHEEL, PointerState

LDOWN, LUP, RDOWN, RUP, XDOWN, XUP = 0x201, 0x202, 0x204, 0x205, 0x20B, 0x20C
SCREEN = (0, 0, 1920, 1080)


def engaged(start=(500, 400), gain=1.0):
    s = PointerState()
    s.engage(start, SCREEN, gain)
    return s


def test_moves_are_held_back_and_drive_the_virtual_pointer():
    s = engaged()
    real = (500, 400)                                   # le vrai curseur ne bouge jamais
    assert s.handle(WM_MOUSEMOVE, (507, 395), real=real) is True
    assert s.pos == (507, 395)
    assert s.handle(WM_MOUSEMOVE, (503, 410), real=real) is True    # chaque mouvement part du curseur figé
    assert s.pos == (510, 405)
    for _ in range(50):
        s.handle(WM_MOUSEMOVE, (600, 400), real=real)
    assert s.pos == (1919, 405)                         # pas au-delà de l'écran lu
    assert s.handle(WM_MOUSEWHEEL, (500, 400), data=120 << 16) is True      # molette retenue aussi…
    assert s.handle(WM_MOUSEWHEEL, (500, 400), data=(0x10000 - 240) << 16) is True
    assert list(s.events) == [("wheel", 120, 1919, 405), ("wheel", -240, 1919, 405)]   # … et signalée


def test_pointer_starts_in_the_middle_when_the_mouse_is_on_another_screen():
    s = PointerState()
    s.engage((-800, 300), SCREEN)
    assert s.pos == (960, 540)


def test_cursor_stuck_against_the_screen_edge_uses_the_raw_movement():
    s = engaged(start=(1919, 1079), gain=1.5)          # souris rangée dans le coin avant Alt+S
    real = (1919, 1079)
    edge = lambda p, sx, sy: (sx > 0 and p[0] >= 1919) or (sy > 0 and p[1] >= 1079)
    s.handle(WM_MOUSEMOVE, (1819, 979), real=real, raw=(-100, -100, False), edge=edge)
    assert s.pos == (1819, 979)
    # retour vers le coin : Windows bloque le curseur au bord (pt == curseur), le mouvement brut prend le relais
    s.handle(WM_MOUSEMOVE, (1919, 1079), real=real, raw=(20, 10, False), edge=edge)
    assert s.pos == (1819 + 30, 979 + 15)               # à la vitesse du pointeur réglée dans Windows (1,5)
    # mouvement trop petit pour Windows (sous le pixel), loin du bord : rien n'est ajouté
    s2 = engaged()
    s2.handle(WM_MOUSEMOVE, (500, 400), real=(500, 400), raw=(1, 0, False), edge=lambda p, sx, sy: False)
    assert s2.pos == (500, 400)


def test_absolute_devices_place_the_pointer_directly():
    s = engaged()
    s.handle(WM_MOUSEMOVE, (1200, 300), real=(500, 400), raw=(0, 0, True))
    assert s.pos == (1200, 300)


def test_clicks_are_held_back_and_reported_but_earlier_presses_are_released_normally():
    s = engaged()
    assert s.handle(LUP, (500, 400)) is False          # bouton appuyé avant Alt+S : son relâchement passe
    assert s.handle(LDOWN, (500, 400)) is True and s.handle(LUP, (500, 400)) is True
    assert s.handle(XDOWN, (0, 0), data=2 << 16) is True
    assert list(s.events) == [("down", "left", 500, 400), ("up", "left", 500, 400), ("down", "x2", 500, 400)]


def test_release_keeps_holding_the_button_pressed_on_the_layer_until_it_goes_up():
    s = engaged()
    s.handle(RDOWN, (500, 400))
    s.release()                                         # le clic droit a fermé le calque…
    assert s.engaged and not s.active
    assert s.handle(WM_MOUSEMOVE, (510, 400), real=(500, 400)) is False   # la souris est rendue…
    assert s.handle(LDOWN, (510, 400)) is False
    assert s.handle(RUP, (510, 400)) is True            # … mais ce relâchement n'atteint pas le jeu
    assert not s.engaged
    s2 = engaged()
    s2.release()
    assert not s2.engaged and s2.handle(LDOWN, (0, 0)) is False


# ---------------------------------------------------------------- dans l'application
class FakeLayer:
    def __init__(self, pos=(300, 200)):
        self.active, self.pos, self.state = True, pos, type("S", (), {"engaged": True})()
        self.events, self.released = [], 0

    def take_events(self):
        out, self.events = self.events, []
        return out

    def ack(self):
        pass

    def release(self, warp=None):
        self.warp = warp
        self.released += 1
        self.active = self.state.engaged = False


@pytest.fixture
def app(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ukiyomi.app import App
    from ukiyomi.config import Settings
    from ukiyomi.overlay import Overlay
    a = App.__new__(App)
    a.s, a.overlay, a.active, a.layer = Settings(), Overlay(exclude_capture=False), True, FakeLayer()
    a.beat_timer = type("T", (), {"stop": lambda self: None})()
    a.closed, a.copied = [], []
    a.close_overlay = lambda: a.closed.append(True)
    a._set_clipboard = a.copied.append
    return a


def card(app, html):
    """Fiche placée en (400, 300) sur un calque qui couvre l'écran à l'échelle 1 (pixels physiques = Qt)."""
    from PySide6.QtCore import QRect
    app.overlay.cover(QRect(0, 0, 1920, 1080), 1.0, (0, 0))
    popup = app.overlay.popup
    popup.set_card(html)
    popup.move(400, 300)

    def at_text(fragment, end=False, shift=0):
        """Point de l'écran sur le texte `fragment` de la fiche (début, ou fin si `end`)."""
        i = popup.view.document().toPlainText().index(fragment) + (len(fragment) if end else 0)
        cur = popup.view.textCursor()
        cur.setPosition(i)
        p = popup.view.viewport().mapToGlobal(popup.view.cursorRect(cur).center())
        return p.x() + shift, p.y()
    return at_text


def test_click_outside_the_card_closes_without_reaching_the_game(app):
    app.overlay.on_popup = lambda x, y: False
    app.layer.events = [("down", "left", 50, 50)]
    app._on_pointer()
    assert app.closed == [True]


def test_clicks_on_the_card_reach_its_links_and_selection_is_copied(app):
    from ukiyomi.card import ADD_LINK, card_html
    popup = app.overlay.popup
    entry = {"headwords": [{"term": "食べる", "reading": "たべる"}],
             "definitions": [{"dictionary": "Jitendex.org", "entries": ["to eat something"]}]}
    at_text = card(app, card_html([entry], anki_button_shown=True))
    app.overlay.on_popup = lambda x, y: True                   # (la fiche n'est pas montrée pendant les tests)
    links = []
    popup.link_clicked.connect(links.append)
    plus = at_text("＋", shift=4)                              # au milieu du « ＋ »
    app._on_layer_button("down", "left", *plus)
    app._on_layer_button("up", "left", *plus)
    assert links == [ADD_LINK] and app.copied == [] and app.closed == []
    start, end = at_text("to eat"), at_text("to eat", end=True)
    app._on_layer_button("down", "left", *start)               # glisser sur « to eat » …
    app.layer.pos = end
    app._on_pointer()
    app._on_layer_button("up", "left", *end)                   # … et relâcher : copié
    assert app.copied == ["to eat"] and app.overlay._banner == "Copié : to eat"
    assert links == [ADD_LINK] and app.closed == []


def test_pointer_position_replaces_the_real_mouse_while_on_the_layer(app, monkeypatch):
    import ukiyomi.app as appmod
    monkeypatch.setattr(appmod, "cursor_pos", lambda: (1, 1))
    assert app._pointer_pos() == (300, 200)
    app.layer.active = False
    assert app._pointer_pos() == (1, 1)


# ---------------------------------------------------------------- vrai crochet Windows (sur demande)
@pytest.mark.skipif(os.environ.get("UKIYOMI_LIVE_MOUSE") != "1",
                    reason="bloque la vraie souris une seconde : UKIYOMI_LIVE_MOUSE=1 pour le lancer")
def test_live_hook_freezes_the_real_cursor(tmp_path):
    import ctypes
    from ctypes import wintypes as W

    from ukiyomi.mouse_layer import MouseLayer

    class MI(ctypes.Structure):
        _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("data", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD),
                    ("extra", ctypes.c_size_t)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("mi", MI)]

    u32 = ctypes.WinDLL("user32")
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    def send(flags, dx=0, dy=0, data=0):
        i = INPUT(0, MI(dx, dy, data, flags, 0, 0))
        assert u32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT)) == 1
        time.sleep(0.05)

    def cursor():
        p = W.POINT()
        u32.GetPhysicalCursorPos(ctypes.byref(p))
        return p.x, p.y

    notes = []
    marker = tmp_path / "curseurs_masques"
    layer = MouseLayer(lambda: (notes.append(1), layer.ack()), marker)
    layer.start()
    start = cursor()
    mon = (start[0] - 400, start[1] - 400, 800, 800)
    try:
        assert layer.engage(start, mon)
        assert marker.exists()                                   # curseurs masqués
        send(0x1, 30, -20)                                       # mouvement relatif
        send(0x1, 5, 5)
        send(0x2), send(0x4)                                     # clic gauche
        send(0x0800, data=120)                                   # un cran de molette vers le haut
        time.sleep(0.1)
        assert cursor() == start                                 # le vrai curseur n'a pas bougé
        assert layer.pos[0] > start[0] + 20                      # le pointeur d'Ukiyomi, lui, a bougé
        events = [e[:2] for e in layer.take_events()]            # (la vraie souris peut s'y ajouter)
        assert ("down", "left") in events and ("up", "left") in events
        assert ("wheel", 120) in events
        assert notes
        pointer = layer.pos
    finally:
        layer.release(warp=layer.pos)                            # réglage « là où est le pointeur »
        time.sleep(0.1)
    assert not marker.exists()                                   # curseurs rendus
    assert cursor() == pointer                                   # le curseur réapparaît sur le pointeur
    send(0x1, 3, 0)
    moved = cursor()
    u32.SetPhysicalCursorPos(*start)                             # remis où il était avant le test
    layer.stop()
    assert moved != pointer                                      # la souris est rendue


@pytest.mark.skipif(os.environ.get("UKIYOMI_LIVE_MOUSE") != "1",
                    reason="touche à la vraie souris : UKIYOMI_LIVE_MOUSE=1 pour le lancer")
def test_live_wheel_only_capture_leaves_the_mouse_free():
    import ctypes
    from ctypes import wintypes as W

    from ukiyomi.mouse_layer import MouseLayer

    class MI(ctypes.Structure):
        _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("data", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD),
                    ("extra", ctypes.c_size_t)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("mi", MI)]

    u32 = ctypes.WinDLL("user32")

    def send(flags, dx=0, dy=0, data=0):
        i = INPUT(0, MI(dx, dy, data, flags, 0, 0))
        assert u32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT)) == 1
        time.sleep(0.05)

    def cursor():
        p = W.POINT()
        u32.GetPhysicalCursorPos(ctypes.byref(p))
        return p.x, p.y

    layer = MouseLayer(lambda: layer.ack())
    layer.start()
    try:
        layer.capture_wheel(True)
        time.sleep(0.1)
        start = cursor()
        send(0x0800, data=(-120) & 0xFFFFFFFF)                   # un cran vers le bas : retenu et signalé
        send(0x1, 4, 0)                                          # la souris, elle, bouge normalement
        moved = cursor()
        send(0x1, -4, 0)
        assert moved != start and not layer.active
        assert [e[:2] for e in layer.take_events()] == [("wheel", -120)]
        assert not layer._raw_on                                 # molette seule : pas de mouvements bruts
        layer.capture_wheel(False)
        time.sleep(0.1)
        assert layer._hook is None                               # crochet retiré
        assert layer.engage(cursor(), (0, 0, 800, 600), hide_cursor=False)
        assert layer._raw_on                                     # calque : mouvements bruts (bord de l'écran)
        layer.release()
        time.sleep(0.1)
        assert layer._hook is None and not layer._raw_on
    finally:
        layer.stop()
