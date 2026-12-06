"""Installation check: ✓ / ! / ✗ states, repairs, opening at first launch."""
import pytest

import sys

from ukiyomi.config import Settings
from ukiyomi.native.windows import ocr as engines     # Windows OCR: OneOCR files, fallback OCR
from ukiyomi.setup_check import BAD, OK, WARN, SetupDialog, anki_row, keys_row, needs_setup, ocr_row, yomitan_row

IS_WINDOWS = sys.platform == "win32"

PREFIX = "Software\\ukiyomi_tests_setup\\"     # separate registry keys: never those of the real browsers


class Client:
    def __init__(self, up):
        self.up = up

    def listening(self):
        return self.up


class Anki:
    def __init__(self, up):
        self.up = up

    def listening(self):
        return self.up

    connected = listening


class Adder:
    def __init__(self, up, models=()):
        self.anki, self.models, self.model_name, self.ensured = Anki(up), list(models), "Ukiyomi", 0

    def _find_model(self):
        return self.models

    def ensure_model(self):
        self.ensured += 1
        self.models.append("Ukiyomi")


@pytest.fixture
def no_ocr_files(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "ONEOCR_DIR", tmp_path / "oneocr")
    return tmp_path / "oneocr"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows only (Snipping Tool files)")
def test_ocr_files_missing_then_present(no_ocr_files, monkeypatch):
    monkeypatch.setattr(engines, "snipping_tool_reads_text", lambda: True)      # Windows 11
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: True)
    row = ocr_row()
    assert row.state == WARN and "reconnaissance de texte de Windows" in row.detail   # fallback in use
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: False)
    row = ocr_row()
    assert row.state == BAD and [label for label, _ in row.actions] == ["Copier les fichiers", "Obtenir l'Outil Capture"]
    monkeypatch.setattr(engines, "ensure_oneocr_files",
                        lambda: (_ for _ in ()).throw(engines.OcrError("Outil Capture introuvable")))
    assert row.actions[0][1]() == "Outil Capture introuvable"          # the explanation shows below the line
    no_ocr_files.mkdir()
    for f in engines.ONEOCR_FILES:
        (no_ocr_files / f).write_bytes(b"x")
    assert ocr_row().state == OK


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows only")
def test_windows_10_reads_with_windows_ocr_and_asks_for_the_japanese_language(no_ocr_files, monkeypatch):
    import ukiyomi.setup_check as setup_check
    monkeypatch.setattr(engines, "snipping_tool_reads_text", lambda: False)     # Windows 10
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: True)
    assert ocr_row().state == OK and engines.ocr_ready()
    assert engines.ocr_fallback_note() == ""                     # no "install Snipping Tool" message
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: False)
    row = ocr_row()
    assert row.state == BAD and not engines.ocr_ready() and "japonais" in row.detail
    assert [label for label, _ in row.actions] == ["Paramètres de langue"]
    opened = []
    monkeypatch.setattr(setup_check.webbrowser, "open", opened.append)
    row.actions[0][1]()
    assert opened == [engines.LANGUAGE_SETTINGS]
    with pytest.raises(engines.OcrError, match="Windows 11"):
        engines.ensure_oneocr_files()                            # no Snipping Tool to copy from


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows only")
def test_yomitan_states_and_bridge_installation(tmp_path, monkeypatch):
    import ukiyomi.bridge as bridge
    monkeypatch.setattr(bridge, "host_dir", lambda: tmp_path)
    try:
        assert yomitan_row(Client(True), PREFIX).state == OK
        row = yomitan_row(Client(False), PREFIX)
        assert row.state == BAD and row.actions[0][0] == "Installer le pont"
        assert "Relancez le navigateur" in row.actions[0][1]()               # bridge installed (test keys)
        row = yomitan_row(Client(False), PREFIX)
        assert row.state == WARN and "Enable Yomitan API" in row.detail     # installed, browser closed
    finally:
        import winreg

        def drop(key):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    while True:
                        try:
                            name = winreg.EnumKey(k, 0)
                        except OSError:
                            break
                        drop(key + "\\" + name)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass
        drop(PREFIX.rstrip("\\"))


def test_anki_is_optional_and_the_note_type_can_be_created():
    assert anki_row(Adder(False)).state == WARN
    adder = Adder(True)
    row = anki_row(adder)
    assert row.state == WARN and row.actions[0][0] == "Créer le type de note"
    assert row.actions[0][1]() is None and adder.ensured == 1
    assert anki_row(adder).state == OK


def test_keys_row_and_first_run_rule(no_ocr_files):
    opened = []
    row = keys_row(Settings(lookup_key="none"), lambda: opened.append(1))
    read = "⌥S" if sys.platform == "darwin" else "Alt+S"
    assert f"Lire l'écran : {read}" in row.detail and "Chercher : survol" in row.detail
    row.actions[0][1]()
    assert opened == [1]
    if not IS_WINDOWS:
        assert not needs_setup(Client(True), PREFIX)          # macOS: nothing to install for the OCR
        return
    assert needs_setup(Client(True), PREFIX)                                 # OCR files missing
    no_ocr_files.mkdir()
    for f in engines.ONEOCR_FILES:
        (no_ocr_files / f).write_bytes(b"x")
    assert not needs_setup(Client(True), PREFIX)                             # everything is there
    assert needs_setup(Client(False), PREFIX)                                # neither API nor bridge installed


def test_dialog_shows_rows_and_runs_repairs(qtbot=None):
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    app = QApplication.instance() or QApplication([])
    from ukiyomi.setup_check import Row
    state = {"done": False}

    def fix():
        state["done"] = True
        return "réparé"

    def make():
        return [Row("x", OK if state["done"] else BAD, "Élément", "détail", [("Réparer", fix)])]

    dlg = SetupDialog(make)
    button = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Réparer")
    button.click()
    app.processEvents()
    label = dlg.findChild(QLabel, "row_x")
    assert state["done"] and "réparé" in label.text() and dlg.rows[0].state == OK
    assert dlg.windowTitle() == "Ukiyomi — Vérification de l'installation"
