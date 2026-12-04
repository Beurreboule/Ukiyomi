"""A closed Anki must not slow down hovering: its checks have their own thread and are not repeated."""
from test_adjust import ENTRIES, make_app

from ukiyomi.anki import AnkiResult


class Recorder:
    def __init__(self):
        self.tasks = []

    def submit(self, fn, *args):
        self.tasks.append(getattr(fn, "__name__", "tâche"))


class ClosedAnki:
    """Like AnkiAdder when Anki is closed: every question fails (after ~2 s for real)."""
    def __init__(self):
        self.asked = 0

    def probe(self, term, reading, usually_kana=False):
        self.asked += 1
        return AnkiResult("error", "Anki injoignable : Anki est-il ouvert (avec AnkiConnect) ?")


def test_anki_check_goes_to_its_own_thread_not_the_lookup_one():
    app = make_app()
    app.s.anki_check_duplicates = True
    app.lookup_pool, app.anki_pool = Recorder(), Recorder()
    app.cur_key, app._set_adjust_keys = None, lambda on: None
    app._show(app.shown.hit, app.shown.text, list(ENTRIES))
    assert app.anki_pool.tasks == ["_probe_task"] and app.lookup_pool.tasks == []


def test_closed_anki_is_not_asked_again_for_every_word():
    app = make_app()
    app.adder = ClosedAnki()
    got = []
    app.bridge.anki_done.connect(lambda shown, result: got.append(result.status))
    app._probe_task(app.shown)
    app._probe_task(app.shown)                       # next word, a few seconds later
    assert app.adder.asked == 1 and got == ["absent"]
    app._anki_down_until = 0.0                       # 30 s plus tard : nouvel essai
    app._probe_task(app.shown)
    assert app.adder.asked == 2
