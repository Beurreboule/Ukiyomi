"""Étape 6 : construction des cartes Anki (phrase de l'écran + champs Yomitan) et client AnkiConnect."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ukiyomi.anki import (AnkiAdder, AnkiClient, AnkiError, AnkiResult, build_note, markers_in, render,
                          search_text, sentence_parts)
from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_page
from ukiyomi.model import Box

FORMAT = {  # format « Expression » de Yomitan (tel que renvoyé par /ankiCardFormats)
    "name": "Expression", "type": "term", "deck": "Japanese::Yomitan",
    "model": "Basic (optional reversed card)",
    "fields": {"Front": {"value": "{expression}"}, "Back": {"value": "{glossary-brief}"},
               "Add Reverse": {"value": ""}, "Sentence": {"value": "{cloze-prefix}{cloze-body}{cloze-suffix}"},
               "Sentence No word": {"value": "{cloze-prefix} (...) {cloze-suffix}"},
               "Reading": {"value": "{furigana}"}, "Kanji": {"value": "{glossary}"}}}


def block_of(*texts):
    raws = []
    for k, t in enumerate(texts):
        words = [RawWord(ch, Box(100 + 40 * i + 20, 100 + 60 * k + 20, 40, 40)) for i, ch in enumerate(t)]
        raws.append(RawLine(t, Box(100 + 20 * len(t), 100 + 60 * k + 20, 40 * len(t), 40), words))
    return build_page(raws, 3000, 1000).blocks[0]


def test_sentence_parts_cut_at_sentence_ends_and_keep_closing_quotes():
    b = block_of("前の文です。教室を出たところで、女の子と", "ぶつかりそうになった。次の文。")
    off = b.text.index("ぶつかり")
    assert sentence_parts(b, off, 6) == ("教室を出たところで、女の子と", "ぶつかりそう", "になった。")
    q = block_of("「いえ、こちらこそ不注意ですみません。」次")
    off = q.text.index("不注意")
    assert sentence_parts(q, off, 3) == ("「いえ、こちらこそ", "不注意", "ですみません。」")


def test_markers_render_and_note():
    assert markers_in(FORMAT["fields"]) == ["expression", "glossary-brief", "cloze-prefix", "cloze-body",
                                            "cloze-suffix", "furigana", "glossary"]
    assert render("{a}-{b}-{missing}", {"a": "1", "b": "2"}) == "1-2-"
    note = build_note(FORMAT, {"expression": "食べる", "cloze-prefix": "もっと", "cloze-body": "食べ",
                               "cloze-suffix": "なさい"})
    assert note["deckName"] == "Japanese::Yomitan" and note["fields"]["Front"] == "食べる"
    assert note["fields"]["Sentence"] == "もっと食べなさい" and note["fields"]["Sentence No word"] == "もっと (...) なさい"
    assert note["options"]["allowDuplicate"] is False and note["tags"] == ["ukiyomi"]


class FakeYomitan:
    def __init__(self):
        self.asked = None

    def anki_card_formats(self):
        return [FORMAT, {**FORMAT, "name": "Kanji", "type": "kanji"}]

    def anki_fields(self, text, markers, kind="term", max_entries=1, include_media=False):
        self.asked = (text, markers, include_media)
        return {"fields": [{"expression": "ぶつかる", "furigana": "ぶつかる", "glossary": "<ol>…</ol>",
                            "glossary-brief": "to bump into"}], "audioMedia": [], "dictionaryMedia": []}


class FakeAnki:
    def __init__(self, can=True):
        self.can, self.added, self.checked = can, [], []

    def can_add(self, note):
        self.checked.append(note)
        return self.can

    def add_note(self, note):
        self.added.append(note)
        return 1

    def store_media(self, filename, b64):
        pass


def test_adder_fills_sentence_from_screen_and_word_from_yomitan():
    yt, anki = FakeYomitan(), FakeAnki()
    b = block_of("教室を出たところで、女の子とぶつかりそうになった。")
    off = b.text.index("ぶつかり")
    res = AnkiAdder(yt, anki, format_name="Expression").add(b.text_from(off, 20), b, off, 6)
    assert res.status == "added" and res.deck == "Japanese::Yomitan"
    assert yt.asked[0].startswith("ぶつかりそう") and "cloze-body" not in yt.asked[1] and yt.asked[2] is False
    f = anki.added[0]["fields"]
    assert f["Front"] == "ぶつかる" and f["Back"] == "to bump into"
    assert f["Sentence"] == "教室を出たところで、女の子とぶつかりそうになった。"
    assert f["Sentence No word"] == "教室を出たところで、女の子と (...) になった。"


def test_adder_reports_duplicates_and_probe():
    yt, anki = FakeYomitan(), FakeAnki(can=False)
    b = block_of("ぶつかる")
    adder = AnkiAdder(yt, anki, format_name="Expression")
    assert adder.add("ぶつかる", b, 0, 4).status == "duplicate" and not anki.added
    assert adder.probe("ぶつかる", "ぶつかる").status == "present"
    probe_note = anki.checked[-1]
    assert probe_note["fields"]["Front"] == "ぶつかる" and probe_note["fields"]["Back"] == ""
    assert AnkiAdder(yt, FakeAnki(can=True), format_name="Expression").probe("x", "y").status == "absent"
    assert AnkiAdder(yt, anki, format_name="inconnu").current_format()["name"] == "Expression"


# ------------------------------------------------------------------ faux serveur AnkiConnect
class Handler(BaseHTTPRequestHandler):
    requests: list = []
    old_version = False   # ancien AnkiConnect, sans canAddNotesWithErrorDetail

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.requests.append(body)
        reply = {"result": None, "error": None}
        if body["action"] == "canAddNotesWithErrorDetail" and not Handler.old_version:
            note = body["params"]["notes"][0]
            if note["deckName"] == "Nulle part":
                reply["result"] = [{"canAdd": False, "error": "deck was not found: Nulle part"}]
            elif note["fields"]["Front"] == "重複":
                reply["result"] = [{"canAdd": False, "error": "cannot create note because it is a duplicate"}]
            else:
                reply["result"] = [{"canAdd": True}]
        elif body["action"] == "canAddNotes":
            reply["result"] = [True]
        elif body["action"] == "addNote":
            reply["result"] = 1234
        elif body["action"] == "guiBrowse":
            reply["result"] = [11, 12]
        elif body["action"] == "guiSelectCard":
            reply["result"] = True
        else:
            reply["error"] = "unsupported action"
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_ankiconnect():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.requests, Handler.old_version = [], False
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_ankiconnect_client_protocol(fake_ankiconnect):
    client = AnkiClient(fake_ankiconnect)
    note = build_note(FORMAT, {"expression": "食べる"})
    assert client.can_add(note) is True and client.add_note(note) == 1234
    assert [r["action"] for r in Handler.requests] == ["canAddNotesWithErrorDetail", "addNote"]
    assert all(r["version"] == 6 for r in Handler.requests)
    assert Handler.requests[1]["params"]["note"]["fields"]["Front"] == "食べる"
    with pytest.raises(AnkiError, match="unsupported"):
        client.invoke("deckNames")
    with pytest.raises(AnkiError, match="Anki est fermé : ouvrez Anki"):   # fermé, même si l'attente expire
        AnkiClient("http://127.0.0.1:9", timeout=0.5).invoke("version")


def test_closed_and_busy_programs_get_different_messages():
    import socket
    import urllib.error
    from ukiyomi.yomitan import YomitanClient, YomitanError
    with pytest.raises(YomitanError, match="Le navigateur est fermé"):
        YomitanClient("http://127.0.0.1:9", timeout=0.3).term_entries("食べる")
    server = socket.socket()                     # port ouvert qui ne répond jamais : programme occupé
    server.bind(("127.0.0.1", 0))
    server.listen()
    url = f"http://127.0.0.1:{server.getsockname()[1]}"
    try:
        with pytest.raises(YomitanError, match="ne répond pas à temps"):
            YomitanClient(url, timeout=0.3).term_entries("食べる")
        with pytest.raises(AnkiError, match="Anki ne répond pas à temps"):
            AnkiClient(url, timeout=0.3).invoke("version")
    finally:
        server.close()
    assert isinstance(urllib.error.URLError(TimeoutError()).reason, TimeoutError)


def test_card_shows_anki_button_and_status():
    from ukiyomi.card import ADD_LINK, card_html
    entry = {"headwords": [{"term": "食べる", "reading": "たべる"}],
             "definitions": [{"dictionary": "Jitendex.org", "entries": ["to eat"]}]}
    assert ADD_LINK in card_html([entry], anki_button_shown=True)                       # bouton ＋
    assert ADD_LINK not in card_html([entry])                                            # pas de bouton
    present = card_html([entry], anki_status="present", anki_button_shown=True)
    assert "✓" in present and ADD_LINK not in present
    assert "Anki injoignable" in card_html([entry], anki_status="error", anki_message="Anki injoignable")
    assert "not added again" in card_html([entry], anki_status="duplicate")


def test_browse_opens_the_notes_in_anki_and_selects_the_first_card(fake_ankiconnect):
    assert AnkiClient(fake_ankiconnect).browse([5, 6]) == 2
    assert [(r["action"], r["params"]) for r in Handler.requests] == [
        ("guiBrowse", {"query": "nid:5,6"}), ("guiSelectCard", {"card": 11})]


def test_search_text_escapes_anki_wildcards():
    assert search_text('a"b*c_d\\') == r'a\"b\*c\_d\\'


class CardOverlay:
    def __init__(self):
        self.card = None

    def set_hover(self, hover, span, card, vertical, unfolded=None):
        self.card = card


def test_open_button_only_when_the_word_is_already_in_anki():
    from ukiyomi.app import apply_lookup
    from ukiyomi.card import OPEN_LINK
    b = block_of("食べる")
    hit = type("Hit", (), {"char": b.chars[0], "block": b, "offset": 0})()
    entry = {"headwords": [{"term": "食べる", "reading": "たべる"}],
             "definitions": [{"dictionary": "Jitendex.org", "entries": ["to eat"]}]}

    def card(anki):
        ov = CardOverlay()
        apply_lookup(ov, hit, [entry], anki)
        return ov.card
    assert OPEN_LINK in card(AnkiResult("present", source="Genki Decks", note_ids=[7]))
    assert OPEN_LINK in card(AnkiResult("added", note_ids=[8]))
    assert OPEN_LINK in card(AnkiResult("duplicate", forceable=True, note_ids=[7]))   # ＋ puis ↗ dessous
    assert OPEN_LINK not in card(AnkiResult("present"))                               # note introuvable
    assert OPEN_LINK not in card(AnkiResult("adding", note_ids=[7]))
    assert OPEN_LINK not in card(None)
    shown = card(AnkiResult("present", note_ids=[7]))
    assert shown.index("✓") < shown.index(OPEN_LINK)                                   # sous le ✓


class SyncPool:
    def submit(self, fn, *args):
        fn(*args)


class OpenAdder:
    def __init__(self, cards=2, error=None):
        self.cards, self.error, self.opened = cards, error, []

    def open_in_anki(self, note_ids):
        self.opened.append(note_ids)
        if self.error:
            raise self.error
        return self.cards


def make_app(adder, anki):
    """App réduite à ce que le bouton ↗ utilise (pas de raccourcis, d'icône ni de capture)."""
    from ukiyomi.app import App, Bridge, Shown
    b = block_of("食べる")
    hit = type("Hit", (), {"char": b.chars[0], "block": b, "offset": 0})()
    entry = {"headwords": [{"term": "食べる", "reading": "たべる"}], "definitions": []}
    app = App.__new__(App)
    app.active, app.adder, app.lookup_pool, app.anki_known = True, adder, SyncPool(), {}
    app.anki_pool = app.lookup_pool
    app.shown = Shown(None, hit, "食べる", [entry])
    app.shown.anki = anki
    app.overlay, app.closed, app.banners = CardOverlay(), [], []
    app.overlay.show_banner = lambda text, ms=0: app.banners.append(text)
    app.close_overlay = lambda: app.closed.append(True)
    app._refresh_known = app._probe_task = lambda *a: None
    app.bridge = Bridge()
    app.bridge.anki_opened.connect(app._on_anki_opened)
    return app


def test_open_button_shows_the_notes_in_anki_then_closes_the_overlay():
    from ukiyomi.card import OPEN_LINK
    ok = make_app(OpenAdder(), AnkiResult("present", note_ids=[7, 8]))
    ok._on_card_link(OPEN_LINK)
    assert ok.adder.opened == [[7, 8]] and ok.closed == [True]
    down = make_app(OpenAdder(error=AnkiError("Anki injoignable")), AnkiResult("present", note_ids=[7]))
    down._on_card_link(OPEN_LINK)
    assert down.banners == ["Anki injoignable"] and not down.closed          # le calque reste ouvert
    gone = make_app(OpenAdder(cards=0), AnkiResult("present", note_ids=[7]))
    gone._on_card_link(OPEN_LINK)
    assert gone.banners and gone.shown.anki is None and not gone.closed     # note supprimée : ＋ revient
    nothing = make_app(OpenAdder(), AnkiResult("present"))
    nothing._on_card_link(OPEN_LINK)
    assert nothing.adder.opened == []


def test_a_missing_deck_is_an_error_not_a_duplicate(fake_ankiconnect):
    client = AnkiClient(fake_ankiconnect)
    assert client.can_add(build_note(FORMAT, {"expression": "重複"})) is False          # vrai doublon
    with pytest.raises(AnkiError, match="Paquet Anki introuvable : Nulle part"):
        client.can_add(build_note({**FORMAT, "deck": "Nulle part"}, {"expression": "食べる"}))
    Handler.old_version = True                                                         # ancien AnkiConnect
    assert client.can_add(build_note(FORMAT, {"expression": "食べる"})) is True
    assert Handler.requests[-1]["action"] == "canAddNotes"
