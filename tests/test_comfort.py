"""Tests de l'étape 5 : zone lue, réglages, raccourcis saisis, démarrage avec Windows."""
import json
import sys

import pytest

from ukiyomi.capture import choose_capture_rect
from ukiyomi.config import Settings, migrate_config
from ukiyomi.native import qt_to_spec

IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:   # démarrage avec Windows : clé de registre « Run »
    import winreg

    from ukiyomi.native.windows.system import autostart_command, autostart_enabled, refresh_autostart, set_autostart

MONITOR = (0, 0, 2560, 1440)


def test_choose_capture_rect():
    assert choose_capture_rect("screen", MONITOR, (100, 100, 800, 600), None) == MONITOR
    assert choose_capture_rect("window", MONITOR, (100, 100, 800, 600), None) == (100, 100, 800, 600)
    # fenêtre agrandie qui déborde de l'écran (ombres) : limitée à l'écran
    assert choose_capture_rect("window", MONITOR, (-8, -8, 2576, 1456), None) == MONITOR
    assert choose_capture_rect("window", MONITOR, (10, 10, 50, 30), None) == MONITOR   # trop petite
    assert choose_capture_rect("window", MONITOR, None, None) == MONITOR                # bureau
    assert choose_capture_rect("region", MONITOR, None, (100, 1000, 1500, 300)) == (100, 1000, 1500, 300)
    assert choose_capture_rect("region", MONITOR, None, None) == MONITOR                 # pas encore choisie


def test_settings_roundtrip_and_sanitizing(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(hotkey="ctrl+alt+s", capture_mode="region", region=[1, 2, 300, 400], lookup_key="ctrl")
    s.save(path)
    assert Settings.load(path) == s
    path.write_text(json.dumps({"capture_mode": "nimporte", "lookup_key": "hyper", "inconnu": 1}), encoding="utf-8")
    loaded = Settings.load(path)
    assert loaded.capture_mode == "window" and loaded.lookup_key == "none"           # défaut : simple survol
    assert Settings.load(tmp_path / "absent.json") == Settings()


def test_qt_key_text_to_spec():
    assert qt_to_spec("Alt+S") == "alt+s"
    assert qt_to_spec("Ctrl+Alt+Shift+F1") == "ctrl+alt+shift+f1"
    assert qt_to_spec("Meta+Q") == "win+q"
    assert qt_to_spec("") is None and qt_to_spec("Alt+S, Alt+D") is None and qt_to_spec("Alt+é") is None


def test_settings_dialog_roundtrip():
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QApplication

    from ukiyomi.settings_ui import SettingsDialog, spec_to_qt
    QApplication.instance() or QApplication([])
    assert spec_to_qt("alt+shift+s") == "Alt+Shift+S"
    dlg = SettingsDialog(Settings(), autostart=False)
    dlg.read_key.setKeySequence(QKeySequence("Ctrl+Alt+R"))
    dlg.mode.setCurrentIndex(dlg.mode.findData("screen"))
    dlg.lookup.setCurrentIndex(dlg.lookup.findData("none"))
    dlg.autostart.setChecked(True)
    dlg._accept()
    s, autostart = dlg.result_settings()
    assert (s.hotkey, s.capture_mode, s.lookup_key, autostart) == ("ctrl+alt+r", "screen", "none", True)


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_autostart_registry_on_a_test_key():
    key, value = r"Software\ukiyomi_tests", "Ukiyomi_test"
    try:
        set_autostart(True, key, value)
        assert autostart_enabled(key, value)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            assert winreg.QueryValueEx(k, value)[0] == autostart_command()
        set_autostart(False, key, value)
        assert not autostart_enabled(key, value)
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass
    assert autostart_command().endswith('pythonw.exe" -m ukiyomi run')


def test_settings_of_the_old_ocr_jpn_folder_are_taken_over(tmp_path):
    old, new = tmp_path / "ocr_jpn", tmp_path / "Roaming" / "Ukiyomi"
    old.mkdir()
    (old / "settings.json").write_text(json.dumps({"anki_format": "ocr_jpn", "anki_deck": "Japanese::Vocab"}),
                                       encoding="utf-8")
    assert migrate_config(new, (tmp_path / "absent", old)) and not old.exists()
    s = Settings.load(new / "settings.json")
    assert (s.anki_format, s.anki_deck) == ("ukiyomi", "Japanese::Vocab")  # ancien nom de notre type de note
    assert not migrate_config(new, (old,))                                # une seule fois


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_settings_move_from_dot_config_to_the_usual_windows_folders(tmp_path):
    from ukiyomi.config import CONFIG_DIR, LOG_DIR
    import os
    from pathlib import Path
    assert CONFIG_DIR == Path(os.environ["APPDATA"]) / "Ukiyomi"
    assert LOG_DIR == Path(os.environ["LOCALAPPDATA"]) / "Ukiyomi" / "logs"
    dot, older, new = tmp_path / ".config" / "ukiyomi", tmp_path / ".config" / "ocr_jpn", tmp_path / "Ukiyomi"
    for d, deck in ((dot, "Recent"), (older, "Old")):
        d.mkdir(parents=True)
        (d / "settings.json").write_text(json.dumps({"anki_deck": deck}), encoding="utf-8")
    (dot / "raccourci_menu.json").write_text("{}", encoding="utf-8")
    assert migrate_config(new, (dot, older))
    assert Settings.load(new / "settings.json").anki_deck == "Recent" and (new / "raccourci_menu.json").exists()
    assert not dot.exists() and older.exists()                           # le plus récent seulement


def test_new_user_defaults_are_neutral():
    s = Settings()
    assert s.anki_deck == "Ukiyomi" and s.backup_dictionary == "none"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_autostart_follows_the_project_and_drops_the_old_name():
    key = r"Software\ukiyomi_tests"
    try:
        assert not refresh_autostart(key, "Ukiyomi_test", ("OCR_jpn_test",))   # désactivé : rien à faire
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.SetValueEx(k, "OCR_jpn_test", 0, winreg.REG_SZ, r'"C:\ancien\pythonw.exe" -m ocr_jpn run')
        assert refresh_autostart(key, "Ukiyomi_test", ("OCR_jpn_test",))
        assert autostart_enabled(key, "Ukiyomi_test") and not autostart_enabled(key, "OCR_jpn_test")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            assert winreg.QueryValueEx(k, "Ukiyomi_test")[0] == autostart_command()
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


def test_icon_file_has_every_size():
    from ukiyomi.icon import ICO_FILE, ICO_SIZES, ico_bytes, read_ico
    images = read_ico(ICO_FILE.read_bytes())
    assert sorted(images) == sorted(ICO_SIZES)
    assert read_ico(ico_bytes({16: images[16], 256: images[256]})) == {16: images[16], 256: images[256]}


def test_region_picker_converts_to_physical_pixels():
    from PySide6.QtCore import QRect

    from ukiyomi.picker import to_physical
    assert to_physical(QRect(10, 20, 100, 50), 1.0, (0, 0)) == (10, 20, 100, 50)
    assert to_physical(QRect(10, 20, 100, 50), 1.5, (2560, 0)) == (2575, 30, 150, 75)


def test_settings_survive_wrong_values_and_are_written_in_one_go(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"language": 3, "mouse_layer": "oui", "scan_length": True, "region": [1, 2, "x", 4],
                                "anki_deck": "Japanese::Vocab", "hover_delay_ms": 300}), encoding="utf-8")
    s = Settings.load(path)
    assert (s.language, s.mouse_layer, s.scan_length, s.region) == ("en", False, 20, None)   # défauts
    assert (s.anki_deck, s.hover_delay_ms) == ("Japanese::Vocab", 300)                     # le reste est gardé
    s.region = [10, 20, 300, 200]
    s.save(path)
    assert Settings.load(path).region == [10, 20, 300, 200]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["settings.json"]                 # pas de fichier temporaire
