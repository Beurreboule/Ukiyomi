"""Allègements : guet de l'écran limité au texte, index Anki relu en partie, types de note gardés, préchauffage."""
from PIL import Image, ImageDraw

from ukiyomi.change import ChangeDetector


def _screen(line_y=300, extra=None):
    im = Image.new("RGB", (1000, 600), "white")
    d = ImageDraw.Draw(im)
    for i in range(5):
        d.rectangle([210 + i * 80, line_y, 270 + i * 80, line_y + 30], fill="black")
    if extra:
        d.rectangle(extra, fill="black")
    return im


def test_change_detector_watches_only_the_text_rectangle():
    det = ChangeDetector(_screen(), [(205, 295, 595, 335)])
    l, t, w, h = det.crop_rect
    assert (l, t) == (204, 292) and l % 4 == 0 and t % 4 == 0             # calé sur la réduction (1/4)
    assert w < 400 and h < 50                                               # bien plus petit que l'écran
    crop = (l, t, l + w, t + h)
    assert not det.changed(_screen().crop(crop))                           # même texte (capture réduite)
    assert det.changed(_screen(line_y=310).crop(crop))                     # le texte a bougé
    assert not det.changed(_screen(extra=(800, 50, 900, 120)))             # écran entier : recadré aussi ;
    assert det.changed(_screen(line_y=310))                                # un dessin hors du texte ne compte pas


def test_change_detector_without_regions_watches_everything():
    det = ChangeDetector(_screen(), [])
    assert det.crop_rect == (0, 0, 1000, 600) and not det.changed(_screen())


class CountingAnki:
    def __init__(self, notes):
        self.notes, self.calls = dict(notes), []

    def invoke(self, action, **params):
        self.calls.append(action)
        if action == "findNotes":
            return list(self.notes)
        if action == "notesInfo":
            return [{"noteId": i, "modelName": "Ukiyomi", "fields": {"Word": {"value": self.notes[i], "order": 0}}}
                    for i in params["notes"]]
        if action == "modelNames":
            return ["Ukiyomi"]
        raise AssertionError(action)


def test_known_words_partial_update_reads_only_new_notes():
    from ukiyomi.anki import KnownWords
    anki = CountingAnki({1: "夏", 2: "冬"})
    k = KnownWords(anki)
    assert k.update() == 2                                     # rien encore : relecture complète
    anki.calls.clear()
    anki.notes[3] = "春"
    k.update()
    assert k.match("春") == ("Ukiyomi", [3]) and k.match("夏") == ("Ukiyomi", [1])
    assert anki.calls == ["findNotes", "notesInfo"]
    anki.calls.clear()
    k.update()                                                # aucune note nouvelle : pas de notesInfo
    assert anki.calls == ["findNotes"]
    k.last_full -= k.FULL_EVERY_S + 1                         # une heure plus tard : relecture complète
    del anki.notes[2]
    k.update()
    assert k.match("冬") is None and k.notes == 2


def test_model_names_are_asked_once_per_five_minutes():
    from ukiyomi.anki import AnkiAdder
    anki = CountingAnki({})
    anki.can_add = lambda note: True
    adder = AnkiAdder(yomitan=None, anki=anki, deck="Japanese")
    for word in ("夏", "冬", "春"):
        assert adder.probe(word, "").status == "absent"
    assert anki.calls.count("modelNames") == 1
    adder._model_names = (adder._model_names[0] - adder.MODEL_NAMES_TTL - 1, adder._model_names[1])
    adder.probe("秋", "")
    assert anki.calls.count("modelNames") == 2


def test_warm_up_lays_out_a_card_without_showing_it():
    from ukiyomi.app import App
    from ukiyomi.overlay import Overlay
    app = App.__new__(App)
    app.overlay = Overlay(exclude_capture=False)
    app._warm_up_card()
    assert not app.overlay.popup.isVisible() and not app.overlay.has_popup
