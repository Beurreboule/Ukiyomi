"""Diagnostic pour les signalements de bug : complet, mais sans rien de ce qu'on lit ni le nom d'utilisateur."""
import sys
from pathlib import Path

from ukiyomi import diagnose


def test_report_lists_the_installation_without_personal_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Someone\AppData\Local")
    assert diagnose._short(r"C:\Users\Someone\AppData\Local\Ukiyomi\logs") == r"%LOCALAPPDATA%\Ukiyomi\logs"
    line = r"INFO carte Anki ajoutée : 削除 (Japanese::Vocab) C:\Users\Someone\AppData\Local\x"
    assert diagnose._redact(line) == r"INFO carte Anki ajoutée : … (Japanese::Vocab) %LOCALAPPDATA%\x"
    text = diagnose.report()
    ocr = "OCR: OneOCR" if sys.platform == "win32" else "OCR: Live Text"
    for needed in ("Ukiyomi ", "Interface language:", ocr, "Yomitan: API", "Anki: AnkiConnect"):
        assert needed in text
    assert str(Path.home()) not in text                                  # ni le nom d'utilisateur
    out = tmp_path / "diagnostic.txt"
    assert diagnose.main(str(out)) == 0 and out.read_text(encoding="utf-8").startswith("Ukiyomi ")


def test_tray_menu_copies_the_diagnostic(monkeypatch):
    from ukiyomi.app import App
    app = App.__new__(App)
    copied, notes = [], []
    monkeypatch.setattr(App, "_set_clipboard", staticmethod(lambda text: copied.append(text)))
    app.notify = lambda text, error=False: notes.append(text)
    app.copy_diagnostic()
    assert copied[0].startswith("Ukiyomi ") and notes and "Diagnostic copié" in notes[0]
