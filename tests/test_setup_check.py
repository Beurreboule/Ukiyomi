"""Vérification de l'installation : états ✓ / ! / ✗, réparations, ouverture au premier lancement."""
import pytest

import sys

from ukiyomi.config import Settings
from ukiyomi.native.windows import ocr as engines     # OCR de Windows : fichiers OneOCR, OCR de secours
from ukiyomi.setup_check import BAD, OK, WARN, SetupDialog, anki_row, keys_row, needs_setup, ocr_row, yomitan_row

IS_WINDOWS = sys.platform == "win32"

PREFIX = "Software\\ukiyomi_tests_setup\\"     # clés de registre à part : jamais celles des vrais navigateurs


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


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement (fichiers de l'Outil Capture)")
def test_ocr_files_missing_then_present(no_ocr_files, monkeypatch):
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: True)
    row = ocr_row()
    assert row.state == WARN and "reconnaissance de texte de Windows" in row.detail   # secours en service
    monkeypatch.setattr(engines, "windows_ocr_available", lambda: False)
    row = ocr_row()
    assert row.state == BAD and [label for label, _ in row.actions] == ["Copier les fichiers", "Obtenir l'Outil Capture"]
    monkeypatch.setattr(engines, "ensure_oneocr_files",
                        lambda: (_ for _ in ()).throw(engines.OcrError("Outil Capture introuvable")))
    assert row.actions[0][1]() == "Outil Capture introuvable"          # l'explication s'affiche sous la ligne
    no_ocr_files.mkdir()
    for f in engines.ONEOCR_FILES:
        (no_ocr_files / f).write_bytes(b"x")
    assert ocr_row().state == OK


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_yomitan_states_and_bridge_installation(tmp_path, monkeypatch):
    import ukiyomi.bridge as bridge
    monkeypatch.setattr(bridge, "host_dir", lambda: tmp_path)
    try:
        assert yomitan_row(Client(True), PREFIX).state == OK
        row = yomitan_row(Client(False), PREFIX)
        assert row.state == BAD and row.actions[0][0] == "Installer le pont"
        assert "Relancez le navigateur" in row.actions[0][1]()               # pont installé (clés de test)
        row = yomitan_row(Client(False), PREFIX)
        assert row.state == WARN and "Enable Yomitan API" in row.detail     # installé, navigateur fermé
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
        assert not needs_setup(Client(True), PREFIX)          # macOS : rien à installer pour l'OCR
        return
    assert needs_setup(Client(True), PREFIX)                                 # fichiers OCR absents
    no_ocr_files.mkdir()
    for f in engines.ONEOCR_FILES:
        (no_ocr_files / f).write_bytes(b"x")
    assert not needs_setup(Client(True), PREFIX)                             # tout est là
    assert needs_setup(Client(False), PREFIX)                                # ni API, ni pont installé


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
