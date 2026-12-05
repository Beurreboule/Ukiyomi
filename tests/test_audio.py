"""Pronunciation of words (JapanesePod101) for Anki cards of the Ukiyomi note."""
import base64
import hashlib
import io
import os
import urllib.error
import urllib.parse

import pytest

from ukiyomi import anki_model, audio
from ukiyomi.anki import AnkiAdder, AnkiError
from test_anki_model import FakeAnki, FakeYomitan, block_of


def query(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def test_word_is_asked_by_writing_and_reading_or_by_kana_alone():
    assert query(audio.jpod_url("猫", "ねこ")) == {"kanji": "猫", "kana": "ねこ"}
    assert query(audio.jpod_url("コーヒー", "コーヒー")) == {"kana": "コーヒー"}     # all in kana: reading only
    assert query(audio.jpod_url("凄い", "")) == {"kanji": "凄い", "kana": "凄い"}
    assert audio.jpod_url("猫", "ねこ").startswith(audio.JPOD_URL + "?")


def test_media_file_name_is_stable_and_safe_for_anki():
    assert audio.media_filename("猫", "ねこ") == "ukiyomi_jpod_猫_ねこ.mp3"
    assert audio.media_filename("コーヒー", "コーヒー") == "ukiyomi_jpod_コーヒー.mp3"
    assert audio.media_filename('a/b:c [x]', "") == "ukiyomi_jpod_abcx.mp3"


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_of(data=None, error=None):
    asked = []

    def opener(req, timeout):
        asked.append((req.full_url, timeout))
        if error is not None:
            raise error
        return Reply(data)
    opener.asked = asked
    return opener


def test_recording_is_returned_and_missing_or_unreachable_audio_is_told_apart(monkeypatch):
    mp3 = b"ID3 mot"
    got = opener_of(mp3)
    assert audio.download("猫", "ねこ", opener=got) == (audio.FOUND, mp3) and got.asked[0][1] == 6.0
    placeholder = b"The audio for this clip is currently not available"
    monkeypatch.setattr(audio, "JPOD_MISSING_MD5", hashlib.md5(placeholder).hexdigest())
    assert audio.download("猫", "いぬ", opener=opener_of(placeholder)) == (audio.MISSING, None)   # no recording
    offline = (audio.UNREACHABLE, None)
    assert audio.download("猫", "ねこ", opener=opener_of(error=urllib.error.URLError("offline"))) == offline
    assert audio.download("猫", "ねこ", opener=opener_of(error=TimeoutError())) == offline
    assert audio.download("猫", "ねこ", opener=opener_of(b"x" * (audio.MAX_BYTES + 1))) == (audio.MISSING, None)
    assert audio.download("", "", opener=opener_of(mp3)) == (audio.MISSING, None)


# ---------------------------------------------------------------- note type
def test_audio_field_is_only_in_the_note_type_when_audio_is_on():
    assert anki_model.AUDIO_FIELD not in anki_model.create_params()["inOrderFields"]
    assert "{{Audio}}" not in anki_model.create_params()["cardTemplates"][0]["Back"]
    on = anki_model.create_params(audio=True)
    assert on["inOrderFields"] == anki_model.FIELDS + ["Audio"] and "{{Audio}}" in on["cardTemplates"][0]["Back"]
    assert "{{Audio}}" not in anki_model.back_template("MeaningFR", audio=False)
    assert "{{MeaningFR}}" in anki_model.back_template("MeaningFR", audio=True)


class Collection(FakeAnki):
    """Anki collection that already has the up-to-date Ukiyomi note, without an Audio field."""

    def __init__(self, refuse=False):
        super().__init__(models=["Ukiyomi"], css=anki_model.CSS)
        self.fields = list(anki_model.FIELDS)
        self.refuse, self.slow, self.media = refuse, [], {}

    def invoke(self, action, **params):
        if action == "modelFieldNames":
            self.calls.append((action, params))
            return list(self.fields)
        if action == "storeMediaFile":
            self.media[params["filename"]] = base64.b64decode(params["data"])
        return super().invoke(action, **params)

    def invoke_slow(self, action, timeout, **params):
        self.slow.append((action, timeout, params))
        if self.refuse:
            raise AnkiError("Anki: aborted")
        self.fields.append(params["fieldName"])
        return None

    def store_media(self, filename, b64):
        self.invoke("storeMediaFile", filename=filename, data=b64)


def test_existing_note_type_gets_the_audio_field_once_with_time_to_answer_anki():
    anki, told = Collection(), []
    assert anki_model.ensure_model(anki, audio=True, before_audio_field=lambda: told.append(1)) == "updated"
    assert anki.slow == [("modelFieldAdd", anki_model.AUDIO_FIELD_WAIT_S,
                          {"modelName": "Ukiyomi", "fieldName": "Audio", "index": len(anki_model.FIELDS)})]
    assert told == [1] and anki_model.AUDIO_FIELD_WAIT_S >= 60
    back = dict(anki.calls)["updateModelTemplates"]["model"]["templates"]["Recognition"]["Back"]
    assert "{{Audio}}" in back                                    # template updated even if the version was right
    assert anki_model.ensure_model(anki, audio=True) == "ok" and len(anki.slow) == 1   # already there: nothing to do
    off = Collection()
    assert anki_model.ensure_model(off) == "ok" and not off.slow  # option off: structure unchanged


def adder(anki, monkeypatch, recording=b"ID3 deki"):
    asked = []

    def fetch(term, reading, **kw):
        asked.append((term, reading))
        return (audio.FOUND if recording else audio.MISSING), recording
    monkeypatch.setattr(audio, "word_audio", fetch)
    a = AnkiAdder(FakeYomitan(), anki, deck="Ukiyomi")
    a.audio = True
    a.asked = asked
    return a


def test_added_card_gets_the_pronunciation(monkeypatch):
    anki, told = Collection(), []
    a = adder(anki, monkeypatch)
    a.notice = told.append
    res = a.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8)
    assert res.status == "added" and a.asked == [("出来る", "できる")]
    name = "ukiyomi_jpod_出来る_できる.mp3"
    assert anki.added[0]["fields"]["Audio"] == f"[sound:{name}]" and anki.media[name] == b"ID3 deki"
    assert len(told) == 1 and "Audio" in told[0]                  # warned: Anki may ask a question


def test_no_recording_or_audio_off_adds_the_card_without_audio(monkeypatch):
    anki = Collection()
    a = adder(anki, monkeypatch, recording=None)
    assert a.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8).status == "added"
    assert "Audio" not in anki.added[0]["fields"] and not anki.media
    off = Collection()
    b = adder(off, monkeypatch)
    b.audio = False
    assert b.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8).status == "added"
    assert not b.asked and not off.slow                           # nothing asked of JapanesePod101 or Anki


def test_refused_audio_field_still_adds_the_card_and_says_so(monkeypatch):
    anki, told = Collection(refuse=True), []
    a = adder(anki, monkeypatch)
    a.notice = told.append
    for _ in range(2):
        assert a.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8, force=True).status == "added"
    assert len(anki.slow) == 1 and not a.asked                    # a single question, no audio downloaded
    assert len(told) == 2 and told[1] != told[0] and "Audio" in told[1]   # cards without audio: said
    a.audio = False
    a.audio = True                                                # option checked again: new attempt at the next add
    a.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8, force=True)
    assert len(anki.slow) == 2


def test_duplicate_is_refused_before_downloading_anything(monkeypatch):
    class Full(Collection):
        def can_add(self, note):
            return False
    a = adder(Full(), monkeypatch)
    assert a.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8).status == "duplicate"
    assert not a.asked


@pytest.mark.skipif(os.environ.get("UKIYOMI_LIVE_NET") != "1",
                    reason="queries JapanesePod101: set UKIYOMI_LIVE_NET=1 to run it")
def test_live_japanesepod101_has_common_words_and_reports_missing_ones():
    status, mp3 = audio.download("猫", "ねこ")
    assert status == audio.FOUND
    assert mp3[:3] == b"ID3" or (mp3[0] == 0xFF and mp3[1] & 0xE0 == 0xE0)    # MP3 header or frame
    assert audio.download("コーヒー", "コーヒー")[0] == audio.FOUND
    assert audio.download("猫", "いぬ") == (audio.MISSING, None)


def test_answers_are_remembered_but_not_a_silent_network(monkeypatch):
    calls = []
    answers = [(audio.UNREACHABLE, None), (audio.FOUND, b"ID3 neko")]

    def download(term, reading, timeout=6.0, opener=None):
        calls.append((term, reading))
        return answers.pop(0)
    monkeypatch.setattr(audio, "download", download)
    monkeypatch.setattr(audio, "_cache", type(audio._cache)())
    assert audio.word_audio("猫", "ねこ") == (audio.UNREACHABLE, None)    # no network: not kept…
    assert audio.word_audio("猫", "ねこ") == (audio.FOUND, b"ID3 neko")   # … retried at the next click
    assert audio.word_audio("猫", "ねこ") == (audio.FOUND, b"ID3 neko")   # then kept: ▶ then Alt+A
    assert len(calls) == 2


def test_temporary_file_is_written_once(tmp_path):
    p = audio.audio_file("猫", "ねこ", b"ID3 neko", folder=tmp_path)
    assert p.name == "ukiyomi_jpod_猫_ねこ.mp3" and p.read_bytes() == b"ID3 neko"
    stamp = p.stat().st_mtime_ns
    assert audio.audio_file("猫", "ねこ", b"ID3 neko", folder=tmp_path) == p and p.stat().st_mtime_ns == stamp


def test_card_shows_the_play_button_only_when_asked():
    from ukiyomi.card import ADD_LINK, AUDIO_LINK, card_html
    from test_anki_model import ENTRY
    assert AUDIO_LINK not in card_html([ENTRY])
    html = card_html([ENTRY], audio_link=True, anki_button_shown=True)
    side = html[html.index("<td align='right' valign='top'"):]   # button column, top right
    assert f"href='{AUDIO_LINK}'" in side and side.index(AUDIO_LINK) < side.index(ADD_LINK)   # ▶ left of ＋
    alone = card_html([ENTRY], audio_link=True)                 # without Anki: ▶ alone in the column
    assert f"href='{AUDIO_LINK}'" in alone[alone.index("<td align='right' valign='top'"):]


def test_play_button_downloads_then_plays_or_says_why(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import ukiyomi.app as appmod
    from ukiyomi.app import App, Shown
    from test_anki_model import ENTRY

    class Banner:
        def __init__(self):
            self.texts = []

        def show_banner(self, text, ms=0):
            self.texts.append(text)

    played = []
    monkeypatch.setattr(appmod, "play_audio", lambda path: played.append(path) or True)
    a = App.__new__(App)
    a.active, a.overlay = True, Banner()
    a.shown = shown = Shown(None, None, "出来る", [ENTRY])
    a._on_audio_ready(shown, audio.FOUND, "C:/tmp/x.mp3")
    assert played and not a.overlay.texts                        # played, without a message
    a._on_audio_ready(shown, audio.MISSING, "")
    a._on_audio_ready(shown, audio.UNREACHABLE, "")
    assert len(a.overlay.texts) == 2 and "JapanesePod101" in a.overlay.texts[0] + a.overlay.texts[1]


def test_audio_is_off_by_default_and_saved():
    from PySide6.QtWidgets import QApplication
    from ukiyomi.config import Settings
    from ukiyomi.settings_ui import SettingsDialog
    QApplication.instance() or QApplication([])
    assert not Settings().card_audio and not Settings().anki_audio   # nothing is sent over the Internet without choosing it
    dlg = SettingsDialog(Settings(), autostart=False)
    assert not dlg.card_audio.isChecked() and not dlg.anki_audio.isChecked()
    dlg.card_audio.setChecked(True)
    dlg.anki_audio.setChecked(True)
    dlg._accept()
    s, _ = dlg.result_settings()
    assert s.card_audio and s.anki_audio
