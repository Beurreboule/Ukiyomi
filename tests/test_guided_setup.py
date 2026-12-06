import io

import pytest

from ukiyomi import dictionary_ui as ui


def test_download_streams_selected_dictionary(monkeypatch, tmp_path):
    payload = b"zip" * 100000
    response = io.BytesIO(payload)
    response.headers = {"Content-Length": str(len(payload))}
    urls, updates = [], []

    def open_url(url, timeout):
        urls.append(url)
        return response

    monkeypatch.setattr(ui.urllib.request, "urlopen", open_url)
    name = "JMdict_french.zip"
    ui.download_dictionary(name, tmp_path, lambda *args: updates.append(args))
    assert urls == [ui.DICTIONARY_BASE + name]
    assert (tmp_path / name).read_bytes() == payload
    assert updates[-1][1:] == (len(payload), len(payload))


def test_incomplete_download_never_reaches_import(monkeypatch, tmp_path):
    response = io.BytesIO(b"short")
    response.headers = {"Content-Length": "10"}
    monkeypatch.setattr(ui.urllib.request, "urlopen", lambda *args, **kwargs: response)
    with pytest.raises(OSError):
        ui.download_dictionary("JMdict_french.zip", tmp_path, lambda *args: None)


@pytest.mark.parametrize("reply, expected", [(6, True), (5, False), (None, False), ({}, False)])
def test_ankiconnect_checks_protocol_even_if_port_is_open(monkeypatch, reply, expected):
    from ukiyomi.anki import AnkiClient
    client = AnkiClient()
    monkeypatch.setattr(client, "listening", lambda: True)
    def respond(action, timeout):
        assert action == "version"
        return reply
    monkeypatch.setattr(client, "invoke_slow", respond)
    assert client.connected() is expected


def test_recommended_dialog_prioritizes_install_and_uses_selected_archive(monkeypatch):
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton, QToolButton
    app = QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(ui.webbrowser, "open", opened.append)
    monkeypatch.setattr(ui, "progress_dialog", lambda local, paths, parent, filename: filename)

    def select(dialog):
        language, dictionary = dialog.findChildren(QComboBox)
        assert dictionary.currentData() == "JMdict_french.zip"
        assert dictionary.findData("KANJIDIC_french.zip") >= 0
        language.setCurrentText("Deutsch")
        assert dictionary.findData("KANJIDIC_french.zip") == -1
        language.setCurrentText("English")
        dictionary.setCurrentIndex(dictionary.findData("JMdict_english_with_examples.zip"))
        assert next(b for b in dialog.findChildren(QPushButton) if b.isDefault()).text() == "Télécharger et importer"
        menu = dialog.findChild(QToolButton).menu()
        assert not menu.isVisible()
        menu.actions()[0].trigger()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", select)
    assert ui.recommended_dialog(None) == "JMdict_english_with_examples.zip"
    assert opened == [ui.DICTIONARY_BASE + "JMdict_english_with_examples.zip"]
