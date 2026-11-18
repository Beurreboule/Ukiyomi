"""Niveau JLPT : correspondance par numéro JMdict, écriture/lecture, et badge sur la fiche."""
from ukiyomi.card import card_html
from ukiyomi.jlpt import DATA_DIR, JlptIndex

HEADER = "jmdict_seq,kana,kanji,waller_definition\n"


def make_index(tmp_path) -> JlptIndex:
    (tmp_path / "n5.csv").write_text(HEADER + "1358280,たべる,食べる,to eat\n1584640,あさって,,day after tomorrow\n",
                                     encoding="utf-8")
    (tmp_path / "n3.csv").write_text(HEADER + "1358280,たべる,食べる,to eat (doublon)\n"
                                     "1000001,ちゃ,茶,tea\n", encoding="utf-8")
    (tmp_path / "n1.csv").write_text(HEADER + '1000002,ああ,嗚呼,"Ah!, Oh!"\n', encoding="utf-8")
    return JlptIndex(tmp_path)


def test_levels_by_sequence_pair_and_term(tmp_path):
    idx = make_index(tmp_path)
    assert idx.level("食べる", "たべる") == 5            # doublon N5/N3 : le plus facile
    assert idx.level("あさって", "あさって") == 5          # mot sans kanji
    assert idx.level("whatever", "", (1000001,)) == 3   # le numéro JMdict prime
    assert idx.level("茶") == 3                          # écriture seule
    assert idx.level("嗚呼", "ああ") == 1
    assert idx.level("似顔絵", "にがおえ") is None


def test_entry_level_uses_yomitan_sequences(tmp_path):
    idx = make_index(tmp_path)
    entry = {"headwords": [{"term": "x", "reading": "y"}], "definitions": [{"sequences": [1000002]}]}
    assert idx.entry_level(entry) == 1


def test_badge_on_card_before_frequency(tmp_path):
    idx = make_index(tmp_path)
    entry = {"headwords": [{"term": "食べる", "reading": "たべる", "tags": [{"name": "news13k"}]}],
             "frequencies": [{"dictionary": "BCCWJ", "frequency": 199}],
             "definitions": [{"dictionary": "Jitendex.org", "sequences": [1358280], "entries": ["to eat"]}]}
    h = card_html([entry], jlpt=idx)
    assert h.index("JLPT N5") < h.index("news13k") < h.index("BCCWJ 199")
    none = dict(entry, headwords=[{"term": "似顔絵", "reading": "にがおえ"}],
                definitions=[{"dictionary": "Jitendex.org", "sequences": [1314620], "entries": ["portrait"]}])
    assert "JLPT" not in card_html([none], jlpt=idx)


def test_bundled_lists_are_present():
    assert all((DATA_DIR / f"n{n}.csv").exists() for n in range(1, 6))
    assert len(JlptIndex()) > 8000
