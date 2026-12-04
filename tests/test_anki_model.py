"""Type de note Ukiyomi : création / mise à jour dans Anki, champs, phrase de l'écran."""
from ukiyomi import anki_model
from ukiyomi.anki import AnkiAdder, kanji_html, ocr_fields, sentence_parts
from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_page
from ukiyomi.model import Box

GLOSSARY = {"type": "structured-content", "content": [
    {"tag": "span", "title": "word usually written using kana alone", "data": {"code": "uk"}, "content": "kana"},
    {"tag": "li", "data": {"sense-number": "1"}, "content": [
        {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": "to be able to do"}]},
        {"tag": "div", "data": {"content": "extra-info"}, "content": {
            "tag": "div", "data": {"content": "example-sentence"}, "content": [
                {"tag": "div", "data": {"content": "example-sentence-a"}, "content": [
                    {"tag": "span", "data": {"content": "example-keyword"}, "content": "出来"}, "ない"]},
                {"tag": "div", "data": {"content": "example-sentence-b"}, "content": "can't"}]}}]},
    {"tag": "li", "data": {"sense-number": "2"}, "content": [
        {"tag": "ul", "data": {"content": "glossary"}, "content": [{"tag": "li", "content": "to be good at"}]}]}]}
ENTRY = {"headwords": [{"term": "出来る", "reading": "できる"}],
         "frequencies": [{"dictionary": "BCCWJ", "frequency": 50, "headwordIndex": 0}],
         "definitions": [{"dictionary": "Jitendex.org", "sequences": [1340450], "entries": [GLOSSARY]},
                         {"dictionary": "JMdict (French)", "entries": ["pouvoir", "savoir faire"]}]}
KANJI = [{"character": "出", "definitions": ["exit", "leave", "go out", "extra"],
          "onyomi": ["シュツ", "スイ"], "kunyomi": ["で.る", "-で", "だ.す"]},
         {"character": "来", "definitions": ["come"], "onyomi": ["ライ"], "kunyomi": ["く.る"]}]


def block_of(*texts):
    raws = []
    for k, t in enumerate(texts):
        words = [RawWord(ch, Box(100 + 40 * i + 20, 100 + 60 * k + 20, 40, 40)) for i, ch in enumerate(t)]
        raws.append(RawLine(t, Box(100 + 20 * len(t), 100 + 60 * k + 20, 40 * len(t), 40), words))
    return build_page(raws, 4000, 1000).blocks[0]


def test_ocr_fields_are_minimal_and_complete():
    f = ocr_fields(ENTRY, "<ruby>出来<rt>でき</rt></ruby>る", ("何も", "出来ませんでした", "。"), KANJI, 5)
    assert list(f) == anki_model.FIELDS
    assert f["Word"] == "出来る" and f["Reading"] == "できる" and "<ruby>" in f["Furigana"]
    assert f["Meaning"] == "<ol><li>to be able to do</li><li>to be good at</li></ol>"
    assert f["Meaning2"] == "pouvoir · savoir faire"
    assert f["Sentence"] == "何も<b>出来ませんでした</b>。"
    assert "<span class='kw'>出来</span>ない" in f["Example"] and "can't" in f["Example"]
    assert f["JLPT"] == "JLPT N5" and f["Frequency"] == "BCCWJ 50" and f["Info"] == "usually kana"
    assert f["Kanji"].count("class='k'") == 2


def test_kanji_tiles_drop_suffix_readings_and_limit_meanings():
    h = kanji_html(KANJI)
    assert "exit, leave, go out" in h and "extra" not in h
    assert "シュツ · スイ · で.る · だ.す" in h and "-で" not in h


def test_sentence_rules_bullets_references_speakers_and_length():
    b = block_of("・AIBOは何も出来ませんでしたが、〜【読:ll.44-45】", "・パロやAIBOは")
    off = b.text.index("出来")
    assert sentence_parts(b, off, 8) == ("AIBOは何も", "出来ませんでした", "が、〜")
    d = block_of("姉:ねえ、ちょっとお願いがあるんだけど。")
    off = d.text.index("お願い")
    assert sentence_parts(d, off, 3)[0] == "ねえ、ちょっと"
    long = block_of("あ" * 30 + "、" + "い" * 30 + "、" + "日本" + "、" + "う" * 50 + "。")
    pre, body, suf = sentence_parts(long, long.text.index("日本"), 2)
    assert pre == "…" + "い" * 30 + "、" and body == "日本" and suf == "、" + "う" * 49 + "…"


class FakeAnki:
    def __init__(self, models=(), css=""):
        self.models, self.css, self.calls, self.added = list(models), css, [], []

    def invoke(self, action, **params):
        self.calls.append((action, params))
        if action == "modelNames":
            return self.models
        if action == "modelFieldNames":
            return anki_model.FIELDS[:-1]   # un champ manque : il doit être ajouté
        if action == "modelStyling":
            return {"css": self.css}
        if action == "createModel":
            self.models.append(params["modelName"])
        return None

    def can_add(self, note):
        return True

    def add_note(self, note):
        self.added.append(note)
        return 1


def test_ensure_model_creates_then_updates_only_when_version_changes():
    a = FakeAnki()
    assert anki_model.ensure_model(a) == "created"
    create = dict(a.calls)["createModel"]
    assert create["inOrderFields"] == anki_model.FIELDS and create["cardTemplates"][0]["Name"] == "Recognition"
    old = FakeAnki(models=[anki_model.MODEL_NAME], css="/* ancienne version */")
    assert anki_model.ensure_model(old) == "updated"
    actions = [c[0] for c in old.calls]
    assert "modelFieldAdd" in actions and "updateModelStyling" in actions and "updateModelTemplates" in actions
    same = FakeAnki(models=[anki_model.MODEL_NAME], css=anki_model.CSS)
    assert anki_model.ensure_model(same) == "ok"
    assert not {"updateModelStyling", "updateModelTemplates"} & {c[0] for c in same.calls}


def test_old_note_type_name_is_used_until_renamed_in_anki():
    assert anki_model.model_name(["Basic", "OCR_jpn"]) == "OCR_jpn"          # pas encore renommé dans Anki
    assert anki_model.model_name(["OCR_jpn", "Ukiyomi"]) == "Ukiyomi"
    assert anki_model.model_name(None) == "Ukiyomi"
    old = FakeAnki(models=["OCR_jpn"], css="/* ancienne version */")
    assert anki_model.ensure_model(old) == "updated" and old.models == ["OCR_jpn"]  # pas de second type de note
    assert dict(old.calls)["updateModelStyling"]["model"]["name"] == "OCR_jpn"
    anki = FakeAnki(models=["OCR_jpn"], css=anki_model.CSS)
    res = AnkiAdder(FakeYomitan(), anki).add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8)
    assert res.status == "added" and anki.added[0]["modelName"] == "OCR_jpn"
    assert anki.added[0]["tags"] == ["ukiyomi"]


class FakeYomitan:
    def term_entries(self, text):
        return [ENTRY]

    def anki_fields(self, text, markers, **kw):
        return {"fields": [{"furigana": "<ruby>出来<rt>でき</rt></ruby>る"}]}

    def kanji_entries(self, ch):
        return [k for k in KANJI if k["character"] == ch]

    def anki_card_formats(self):
        return [{"name": "Expression", "type": "term", "deck": "Japanese::Yomitan", "model": "x", "fields": {}}]


def test_adder_with_own_model_creates_type_and_adds_note():
    anki = FakeAnki()
    b = block_of("何も出来ませんでした。")
    res = AnkiAdder(FakeYomitan(), anki).add("出来ませんでした。", b, 2, 8)
    assert res.status == "added" and res.deck == "Japanese::Yomitan"   # paquet du modèle Yomitan par défaut
    assert res.note_ids == [1]                                          # pour le bouton ↗
    note = anki.added[0]
    assert note["modelName"] == anki_model.MODEL_NAME and note["fields"]["Word"] == "出来る"
    assert note["fields"]["Sentence"] == "何も<b>出来ませんでした</b>。"
    assert anki_model.MODEL_NAME in anki.models
    res2 = AnkiAdder(FakeYomitan(), FakeAnki(), deck="Japanese::Mots").add("出来ませんでした。", b, 2, 8)
    assert res2.deck == "Japanese::Mots"


def test_new_user_deck_is_created_once_before_the_first_card():
    anki = FakeAnki(models=["Ukiyomi"], css=anki_model.CSS)
    adder = AnkiAdder(FakeYomitan(), anki, deck="Ukiyomi")
    for _ in range(2):
        adder.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8, force=True)
    assert [c[1] for c in anki.calls if c[0] == "createDeck"] == [{"deck": "Ukiyomi"}]
    assert [n["deckName"] for n in anki.added] == ["Ukiyomi", "Ukiyomi"]


def test_old_meaningfr_field_is_kept_and_filled_never_renamed():
    legacy = [f if f != "Meaning2" else "MeaningFR" for f in anki_model.FIELDS]
    assert anki_model.second_field(legacy) == "MeaningFR" and anki_model.second_field(anki_model.FIELDS) == "Meaning2"

    class Old(FakeAnki):
        def invoke(self, action, **params):
            if action == "modelFieldNames":
                self.calls.append((action, params))
                return legacy
            return super().invoke(action, **params)

    anki = Old(models=["Ukiyomi"], css="/* ancienne version */")
    adder = AnkiAdder(FakeYomitan(), anki, deck="Ukiyomi")
    adder.add("出来ませんでした。", block_of("何も出来ませんでした。"), 2, 8, force=True)
    actions = [c[0] for c in anki.calls]
    assert "modelFieldAdd" not in actions and "modelFieldRename" not in actions   # pas de changement de structure
    back = dict(anki.calls)["updateModelTemplates"]["model"]["templates"]["Recognition"]["Back"]
    assert "{{MeaningFR}}" in back and "Meaning2" not in back
    fields = anki.added[0]["fields"]
    assert fields["MeaningFR"] == "pouvoir · savoir faire" and "Meaning2" not in fields


def test_dictionary_text_cannot_inject_html_into_anki_cards():
    """Anki affiche les champs en HTML (et y exécute le JavaScript) : un dictionnaire importé piégé, ou du texte
    lu à l'écran, n'y entre qu'échappé."""
    evil = {"headwords": [{"term": "<img src=x onerror=alert(1)>", "reading": "<b>x</b>"}],
            "definitions": ENTRY.get("definitions", [])}
    f = ocr_fields(evil, "", ("<script>", "x&y", ""), [], None)
    assert "<img" not in f["Word"] and "&lt;img" in f["Word"] and "<b>" not in f["Reading"]
    assert "<img" not in f["Furigana"] and "&lt;script&gt;" in f["Sentence"] and "x&amp;y" in f["Sentence"]
