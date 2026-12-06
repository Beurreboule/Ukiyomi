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
