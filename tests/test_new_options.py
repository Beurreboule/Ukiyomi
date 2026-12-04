"""Relecture automatique, zone autour de la souris, délai avant la fiche (simple survol)."""
import json

from PIL import Image, ImageDraw

from ukiyomi.capture import around_rect, choose_capture_rect
from ukiyomi.change import ChangeDetector, grid, still
from ukiyomi.config import Settings

MONITOR = (0, 0, 2560, 1440)


def test_around_the_mouse_is_centered_and_stays_on_screen():
    assert around_rect((1280, 720), 1 / 2, MONITOR) == (640, 360, 1280, 720)
    assert around_rect((10, 10), 1 / 2, MONITOR) == (0, 0, 1280, 720)               # coin : poussée dedans
    assert around_rect((2550, 1430), 1 / 3, MONITOR) == (1707, 960, 853, 480)
    assert around_rect((3000, 500), 1 / 2, (2560, 0, 1920, 1080)) == (2560, 230, 960, 540)  # 2e écran
    zone = around_rect((1280, 720), 1 / 3, MONITOR)
    assert choose_capture_rect("around", MONITOR, None, None, zone) == zone
    assert choose_capture_rect("around", MONITOR, None, None, None) == MONITOR


def test_old_settings_are_carried_over(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"close_when_text_changes": False}), encoding="utf-8")
    assert Settings.load(path).text_change == "nothing"
    path.write_text(json.dumps({"close_when_text_changes": True}), encoding="utf-8")
    assert Settings.load(path).text_change == "close"
    path.write_text(json.dumps({"text_change": "?", "around_size": "?", "hover_delay_ms": -5}), encoding="utf-8")
    s = Settings.load(path)
    assert (s.text_change, s.around_size, s.hover_delay_ms) == ("close", "medium", 200)   # défaut : 200 ms
    Settings(text_change="reread", around_size="small", hover_delay_ms=0).save(path)
    s = Settings.load(path)
    assert (s.text_change, s.around_size, s.hover_delay_ms) == ("reread", "small", 0)


def test_settings_window_saves_the_new_options():
    from PySide6.QtWidgets import QApplication

    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    dlg = SettingsDialog(Settings(lookup_key="shift"), autostart=False)
    assert not dlg.hover_delay.isEnabled() and not dlg.around.isEnabled()   # sans objet : grisés
    dlg.lookup.setCurrentIndex(dlg.lookup.findData("none"))
    dlg.mode.setCurrentIndex(dlg.mode.findData("around"))
    assert dlg.hover_delay.isEnabled() and dlg.around.isEnabled()
    dlg.hover_delay.setCurrentIndex(dlg.hover_delay.findData(300))
    dlg.around.setCurrentIndex(dlg.around.findData("large"))
    dlg.text_change.setCurrentIndex(dlg.text_change.findData("reread"))
    dlg._accept()
    s, _ = dlg.result_settings()
    assert (s.capture_mode, s.around_size, s.hover_delay_ms, s.text_change) == ("around", "large", 300, "reread")


def _box(text_len=6, cursor=False):
    im = Image.new("RGB", (800, 240), "white")
    d = ImageDraw.Draw(im)
    for i in range(text_len):   # le texte « s'écrit » : de plus en plus de caractères
        d.rectangle([40 + i * 60, 80, 90 + i * 60, 130], fill="black")
    if cursor:                 # petite flèche « suite » qui clignote
        d.rectangle([760, 200, 772, 212], fill="black")
    return im


def test_still_waits_for_the_text_to_stop_being_written():
    assert not still(_box(3), _box(4))                 # encore en train de s'écrire
    assert still(_box(6), _box(6))                     # immobile
    assert still(_box(6), _box(6, cursor=True))        # seule la flèche « suite » clignote
    assert not still(_box(6), _box(6).resize((400, 120)))


def test_empty_zone_watch_sees_text_arrive():
    blank = Image.new("RGB", (800, 240), "white")
    det = ChangeDetector(blank, grid(blank.size), area_fraction=0.05)
    assert len(grid(blank.size)) == 64 and not det.changed(blank)
    assert det.changed(_box(6))                        # une réplique apparaît
    assert not det.changed(_box(0, cursor=True))       # un petit détail ne suffit pas


class FakeOverlay:
    excluded = True

    def __init__(self):
        self.banners, self.page, self.shown_now = [], None, False

    def set_page(self, page):
        self.page = page

    def show_banner(self, text, ms=0):
        self.banners.append(text)

    def show(self):
        self.shown_now = True


def _app(text_change="reread"):
    from ukiyomi.app import App
    app = App.__new__(App)
    app.s = Settings(text_change=text_change)
    app.overlay = FakeOverlay()
    app.layer, app.active, app.busy, app._reading = None, True, True, True
    app.lookup_vk, app.sel_vk = None, None
    app._esc_registered = app._anki_registered = True
    app.req, app.cur_key, app.shown, app.sel = 0, None, None, None
    app._adjust_registered = False
    from PySide6.QtCore import QTimer
    app.poll, app.watch = QTimer(), QTimer()
    app.closed = []
    app.close_overlay = lambda: app.closed.append(True)
    return app


def _page(chars):
    from ukiyomi.engines import RawLine, RawWord
    from ukiyomi.layout import build_page
    from ukiyomi.model import Box
    if not chars:
        return build_page([], 800, 240)
    words = [RawWord(c, Box(65 + 60 * i, 105, 50, 50)) for i, c in enumerate(chars)]
    return build_page([RawLine(chars, Box(35 + 30 * len(chars), 105, 60 * len(chars), 50), words)], 800, 240)


def test_auto_reread_is_quiet_and_stops_after_empty_reads():
    from PySide6.QtWidgets import QApplication

    from ukiyomi.app import MAX_EMPTY_REREADS
    from ukiyomi.capture import Capture
    QApplication.instance() or QApplication([])
    app = _app()
    cap = Capture(_box(3), 0, 0)
    app._auto_read = True
    app._on_ocr_done(_page("今日は"), cap)
    assert app.overlay.banners == [None] and app.detector is not None    # pas de message à chaque réplique
    assert app.watch.interval() == 400
    for i in range(MAX_EMPTY_REREADS):               # plus de texte : on guette encore un peu, puis on ferme
        app.busy = app._reading = app._auto_read = True
        app._on_ocr_done(_page(""), Capture(Image.new("RGB", (800, 240), "white"), 0, 0))
    assert app.closed == [True] and app._empty_reads == MAX_EMPTY_REREADS


def test_text_change_closes_or_rereads():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    app = _app("close")
    app.detector, app._selftest, app.cap_rect = object(), False, (0, 0, 800, 240)
    app._on_screen_checked(app.detector, True)
    assert app.closed == [True]
    app = _app("reread")
    app.detector, app._selftest, app.cap_rect = object(), False, (0, 0, 800, 240)
    submitted = []
    app.ocr_pool = type("Pool", (), {"submit": lambda self, *a: submitted.append(a)})()
    app.page = _page("今日は")
    app._on_screen_checked(app.detector, True)
    assert not app.closed and app.page is None and app._watch_busy                    # ancien texte retiré
    assert submitted and submitted[0][0] == app._settle_task
    reads = []
    app.read_screen = lambda rect=None, auto=False: reads.append((rect, auto))
    app._on_text_settled(app.detector)
    assert reads == [((0, 0, 800, 240), True)] and not app._watch_busy               # même zone, relue


def test_hover_delay_only_in_simple_hover(monkeypatch):
    from ukiyomi import app as app_module
    now = [100.0]
    monkeypatch.setattr(app_module.time, "monotonic", lambda: now[0])
    app = _app()
    app.s.hover_delay_ms = 200
    assert app._hover_wait("a")                        # la souris vient d'arriver
    now[0] += 0.1
    assert app._hover_wait("a")
    now[0] += 0.15
    assert not app._hover_wait("a")                    # arrêtée assez longtemps : la fiche vient
    assert app._hover_wait("b")                        # autre caractère : on attend de nouveau
    app.lookup_vk = 0x10                               # avec une touche : jamais de délai
    assert not app._hover_wait("c")


def test_settings_window_mouse_layer_click_and_wheel_options():
    from PySide6.QtWidgets import QApplication

    from ukiyomi.native import MouseLayer
    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    assert Settings().layer_click_passes and Settings().layer_wheel_passes      # par défaut : sortie d'un geste
    dlg = SettingsDialog(Settings(mouse_layer=True), autostart=False)
    assert dlg.layer_click.isEnabled() and dlg.layer_wheel.isEnabled()
    dlg.close_click.setChecked(False)                    # le clic ne ferme plus : rien à faire passer
    assert not dlg.layer_click.isEnabled() and dlg.layer_wheel.isEnabled()
    dlg.close_click.setChecked(True)
    dlg.mouse_layer.setChecked(False)                    # sans calque souris : sans objet
    assert not dlg.layer_click.isEnabled() and not dlg.layer_wheel.isEnabled()
    assert not dlg.cursor_return.isEnabled()
    dlg.mouse_layer.setChecked(True)
    dlg.layer_click.setChecked(False)
    dlg.layer_wheel.setChecked(False)
    dlg._accept()
    s, _ = dlg.result_settings()
    assert (s.layer_click_passes, s.layer_wheel_passes) == (False, False)
    assert dlg._layer_passes() == hasattr(MouseLayer, "take_left")   # montrées là où le calque sait le faire


def test_settings_window_groups_what_goes_together():
    from PySide6.QtWidgets import QApplication, QGroupBox

    from ukiyomi.native import MouseLayer
    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    dlg = SettingsDialog(Settings(mouse_layer=True), autostart=False)
    tabs = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert len(tabs) == 7 and tabs[-2] == "Anki"                 # Lecture, Souris, … Anki, Général

    def group_of(widget):
        while widget is not None and not isinstance(widget, QGroupBox):
            widget = widget.parentWidget()
        return widget

    if MouseLayer is not None:   # tout ce qui dépend de la souris sur le calque est dans son cadre, coché au titre
        assert isinstance(dlg.mouse_layer, QGroupBox) and dlg.mouse_layer.isCheckable()
        assert group_of(dlg.cursor_return) is dlg.mouse_layer
        if dlg._layer_passes():
            assert group_of(dlg.layer_click) is dlg.mouse_layer and group_of(dlg.layer_wheel) is dlg.mouse_layer
        dlg.mouse_layer.setChecked(False)
        assert not dlg.cursor_return.isEnabled() and not dlg.layer_click.isEnabled()
        dlg.mouse_layer.setChecked(True)
        assert dlg.cursor_return.isEnabled() and dlg.layer_click.isEnabled()
    assert group_of(dlg.close_click) is group_of(dlg.wheel_adjust)          # clic et molette ensemble
    assert group_of(dlg.lookup) is group_of(dlg.select)                     # chercher et copier
    assert group_of(dlg.autostart) is group_of(dlg.startup_notice)          # démarrage
