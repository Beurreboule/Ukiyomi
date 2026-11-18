"""Mots déjà présents dans Anki, quel que soit le type de note (index de la collection)."""
from ukiyomi.anki import AnkiAdder, AnkiResult, KnownWords, field_role, field_words

NOTES = [  # échantillon calqué sur la collection réelle (types de note, noms de champs, formats)
    {"modelName": "Japanese sentences+", "fields": {
        "SentKanji": {"value": "木村先生は時々<b>厳しい</b>です。", "order": 0},
        "VocabKanji": {"value": "厳しい", "order": 4},
        "VocabFurigana": {"value": "厳[きび]しい", "order": 5},
        "VocabDef": {"value": "strict", "order": 8}}},
    {"modelName": "Genki Decks", "fields": {
        "japanese_kana": {"value": "ありがとう。", "order": 0}, "kanjis": {"value": "", "order": 1},
        "english": {"value": "thank you", "order": 3}, "kanji_meaning": {"value": "Now - Year", "order": 4}}},
    {"modelName": "Genki Decks", "fields": {
        "japanese_kana": {"value": "ことし", "order": 0}, "kanjis": {"value": "今年", "order": 1}}},
    {"modelName": "Yomitan_Basique (carte inversée optionnelle)", "fields": {
        "Front": {"value": "ボロボロ", "order": 0},
        "Back": {"value": "<div class='yomitan-glossary'>worn out; でも</div>", "order": 1},
        "Sentence": {"value": "でも汚れてる", "order": 3}, "Reading": {"value": "ぼろぼろ", "order": 5},
        "Kanji": {"value": "<ol><li>(★, Jitendex) tattered; worn-out; ragged; see also ぼろ, ぼろい ...</li></ol>",
                  "order": 6}}},
    {"modelName": "Japanese Superdeck RTKanji", "fields": {"Kanji": {"value": "夏", "order": 0}}},
    {"modelName": "Basic (and reversed card)+", "fields": {
        "Front": {"value": "｛そんな / こんな / あんな｝N", "order": 0}, "Back": {"value": "that kind of", "order": 1}}},
    {"modelName": "ionl dictionnaire judo", "fields": {
        "Japonais": {"value": "背負い投げ", "order": 0}, "Français": {"value": "projection", "order": 1}}},
    {"modelName": "Ukiyomi", "fields": {
        "Word": {"value": "夏", "order": 0}, "Furigana": {"value": "<ruby>夏<rt>なつ</rt></ruby>", "order": 2},
        "Sentence": {"value": "日本の<b>夏</b>は暑い。", "order": 5}}},
]


class FakeAnki:
    def __init__(self):
        self.queries = []

    def invoke(self, action, **params):
        if action == "findNotes":
            self.queries.append(params["query"])
            return [1000 + i for i in range(len(NOTES))]
        if action == "notesInfo":
            return [NOTES[i - 1000] for i in params["notes"]]
        if action == "modelNames":
            return []
        raise AssertionError(action)

    def can_add(self, note):
        return True

    def add_note(self, note):
        return 1


def test_field_roles():
    assert [field_role(n) for n in ["VocabKanji", "VocabFurigana", "kanjis", "Front", "Word", "Japonais"]] == ["word"] * 6
    assert [field_role(n) for n in ["Reading", "japanese_kana"]] == ["reading", "reading"]
    assert {field_role(n) for n in ["SentKanji", "VocabDef", "VocabPitchPattern", "kanji_meaning", "Back",
                                    "Sentence No word", "english", "Français", "VocabAudio"]} == {None}


def test_field_words_cleaning():
    assert field_words("厳[きび]しい") == ["厳しい"]
    assert field_words("<ruby>夏<rt>なつ</rt></ruby>") == ["夏"]
    assert field_words("(〜を)運ぶ") == ["運ぶ"]
    assert field_words("｛そんな / こんな / あんな｝N") == ["そんな", "こんな", "あんな"]
    assert field_words("ありがとう。") == ["ありがとう"]
    assert field_words("x" * 50 + "長い定義のような文章") == []      # champ trop long : pas un mot


def test_index_finds_words_from_any_note_type_without_false_positives():
    k = KnownWords(FakeAnki())
    k.refresh()
    assert k.find("厳しい") == "Japanese sentences+"
    assert k.find("今年", "ことし") == "Genki Decks"
    assert k.find("ボロボロ") == "Yomitan_Basique (carte inversée optionnelle)"
    assert k.find("こんな") == "Basic (and reversed card)+"
    assert k.find("背負い投げ") == "ionl dictionnaire judo"
    assert k.find("夏") == "Ukiyomi"                                       # pas via la carte de kanji RTK
    assert k.find("ありがとう", "ありがとう", usually_kana=True) == "Genki Decks"
    assert k.find("でも") is None                                          # présent seulement dans des phrases / définitions
    assert k.find("ぼろ") is None and k.find("木村") is None
    assert k.find("こと") is None and k.find("紙", "かみ") is None


def test_adder_blocks_known_words_then_allows_forcing():
    adder = AnkiAdder(yomitan=None, anki=FakeAnki())
    entries = [{"headwords": [{"term": "厳しい", "reading": "きびしい"}], "definitions": []}]
    assert adder.probe("厳しい", "きびしい").status == "present"
    first = adder.add("厳しい", block=None, offset=0, length=3, entries=entries)
    assert first.status == "duplicate" and first.forceable and first.source == "Japanese sentences+"
    adder._add_own = lambda *a, **k: AnkiResult("added", note_ids=[42])
    assert adder.add("厳しい", None, 0, 3, entries, force=True).status == "added"
    new = [{"headwords": [{"term": "似顔絵", "reading": "にがおえ"}], "definitions": []}]
    assert adder.add("似顔絵", None, 0, 3, new).status == "added"
    assert adder.known.match("似顔絵") == ("Ukiyomi", [42])                # ajouté à l'index, avec sa note


def test_index_keeps_the_notes_of_each_word_for_the_open_button():
    k = KnownWords(FakeAnki())
    k.refresh()
    assert k.match("厳しい") == ("Japanese sentences+", [1000])
    assert k.match("今年", "ことし") == ("Genki Decks", [1002])
    assert k.match("ありがとう", "ありがとう", usually_kana=True) == ("Genki Decks", [1001])
    assert k.match("夏") == ("Ukiyomi", [1007])                              # la carte RTK (1004) est ignorée
    assert k.match("でも") is None
    k.add("夏", "Ukiyomi", "なつ", note_id=99)
    assert k.match("夏")[1] == [1007, 99] and k.match("なつ")[1] == [99]


def test_probe_and_duplicate_carry_the_note_ids():
    adder = AnkiAdder(yomitan=None, anki=FakeAnki())
    assert adder.probe("背負い投げ", "せおいなげ").note_ids == [1006]
    entries = [{"headwords": [{"term": "こんな", "reading": "こんな"}], "definitions": []}]
    dup = adder.add("こんな", None, 0, 3, entries)
    assert dup.status == "duplicate" and dup.note_ids == [1005]


def test_known_words_only_in_the_chosen_deck():
    from ukiyomi.anki import scope_deck
    assert scope_deck("deck:Japanese::Vocab") == "Japanese::Vocab" == scope_deck('"deck:Japanese::Vocab"')
    assert scope_deck('deck:"Japanese::Workbook 文法"') == "Japanese::Workbook 文法"
    assert scope_deck("deck:*") is None and scope_deck("deck:A or deck:B") is None
    anki = FakeAnki()
    srs = AnkiAdder(yomitan=None, anki=anki, deck="Japanese::Vocab::Yomitan", known_query="deck:Japanese::Vocab")
    srs.refresh_known(force=True)
    assert anki.queries == ["deck:Japanese::Vocab"]                          # index limité au paquet Vocab
    opts = srs._ocr_note({"Word": "夏"})["options"]                         # contrôle d'Anki : même paquet
    assert opts["duplicateScope"] == "deck"
    assert opts["duplicateScopeOptions"] == {"deckName": "Japanese::Vocab", "checkChildren": True,
                                             "checkAllModels": False}
    srs.find_note_ids("OCR_jpn", "Word", "夏")                               # ancien nom du type de note
    assert anki.queries[-1] == r'"note:OCR\_jpn" "Word:夏" "deck:Japanese::Vocab"'  # _ : joker d'Anki, échappé
    everywhere = AnkiAdder(yomitan=None, anki=FakeAnki(), deck="Japanese::Vocab::Yomitan")
    assert everywhere._ocr_note({"Word": "夏"})["options"]["duplicateScope"] == "collection"
