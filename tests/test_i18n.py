"""Interface traduisible : textes anglais dans le code, traductions dans ukiyomi/locale/*.po."""
import re
import sys
from pathlib import Path

from ukiyomi.config import CAPTURE_MODES
from ukiyomi.i18n import (LOCALE_DIR, available_languages, current_language, read_po, set_language, tr,
                          windows_language)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import update_po  # noqa: E402

FIELDS = re.compile(r"\{\w*\}")


def test_every_text_of_the_code_has_a_french_translation_with_the_same_fields():
    texts, fr = update_po.extract(), read_po(LOCALE_DIR / "fr.po")
    missing = [t for t in texts if t not in fr]
    assert not missing, f"textes sans traduction : lancer python tools/update_po.py puis traduire : {missing}"
    wrong = [t for t in texts if sorted(FIELDS.findall(t)) != sorted(FIELDS.findall(fr[t]))]
    assert not wrong, f"champs {{…}} différents entre l'anglais et le français : {wrong}"
    assert not [t for t in fr if t not in texts], "traductions inutilisées : lancer python tools/update_po.py"


def test_language_follows_the_setting_then_windows_and_falls_back_to_english():
    assert available_languages()[:1] == ["en"] and "fr" in available_languages()
    assert set_language("fr") == "fr" and tr("Whole screen") == "Écran entier"
    assert tr(CAPTURE_MODES["window"]) == "Fenêtre sous la souris"
    assert set_language("en") == "en" and tr("Whole screen") == "Whole screen"
    assert set_language("xx") == "en" and current_language() == "en"     # langue sans fichier : anglais
    assert tr("Not in any file") == "Not in any file"
    assert set_language("") == (windows_language() if windows_language() in available_languages() else "en")


def test_po_files_round_trip(tmp_path):
    texts = {"One\nTwo": ["a.py:1"], 'Say "hi"': ["a.py:2"], "Path C:\\x": ["a.py:3"], "Empty": ["a.py:4"]}
    tr_ = {"One\nTwo": "Un\nDeux", 'Say "hi"': "Dis « salut »", "Path C:\\x": "Chemin C:\\x"}
    path = tmp_path / "xx.po"
    assert update_po.write_po(path, texts, tr_) == (4, 1)
    assert read_po(path) == tr_                                              # « Empty » : pas traduit
    path.write_text(path.read_text(encoding="utf-8").replace("#: a.py:2", "#, fuzzy\n#: a.py:2"), encoding="utf-8")
    assert 'Say "hi"' not in read_po(path)                                   # à revoir : ignorée


def test_missing_ocr_engine_is_reported_at_startup():
    from ukiyomi.app import App
    from ukiyomi.engines import OcrError
    app = App.__new__(App)
    sent = []
    app.bridge = type("Bridge", (), {"warning": type("Sig", (), {"emit": lambda self, t: sent.append(t)})()})()

    def no_engine():
        raise OcrError(tr("Ukiyomi reads the screen with the text recognition of Windows' Snipping Tool, which is "
                          "not installed: install “Snipping Tool” from the Microsoft Store, then restart Ukiyomi."))
    app._ensure_engine = no_engine
    app._start_engine()
    assert sent and sent[0].startswith("La reconnaissance de texte n'est pas disponible : Ukiyomi lit l'écran")
