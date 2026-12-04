"""Lectures des kanji du mot : découpage de la lecture, lectures principales, section de la fiche, clic."""
from ukiyomi.card import KANJI_LINK, card_html
from ukiyomi.kanji import kanji_chars, main_readings, section_html, sound_variants, split_reading


def k(ch, on, kun, defs=("x",)):
    return {"character": ch, "onyomi": list(on), "kunyomi": list(kun), "definitions": list(defs)}


KANJIDIC = {e["character"]: e for e in [  # extraits de KANJIDIC (via Yomitan)
    k("食", ["ショク", "ジキ"], ["く.う", "く.らう", "た.べる", "は.む"], ["eat", "food"]),
    k("物", ["ブツ", "モツ"], ["もの", "もの-"], ["thing", "object", "matter"]),
    k("学", ["ガク"], ["まな.ぶ"], ["study"]),
    k("校", ["コウ", "キョウ"], ["くら.べる"], ["school"]),
    k("今", ["コン", "キン"], ["いま"], ["now"]),
    k("年", ["ネン"], ["とし"], ["year"]),
    k("人", ["ジン", "ニン"], ["ひと", "-り", "-と"], ["person"]),
    k("出", ["シュツ", "スイ"], ["で.る", "-で", "だ.す", "-だ.す", "い.でる", "い.だす"], ["exit"]),
    k("来", ["ライ", "タイ"], ["く.る", "きた.る", "きた.す", "き.たす", "き.たる", "き", "こ"], ["come"]),
    k("取", ["シュ"], ["と.る", "と.り", "と.り-", "とり", "-ど.り"], ["take"]),
    k("扱", ["ソウ", "キュウ"], ["あつか.い", "あつか.う", "こ.く"], ["handle"]),
    k("一", ["イチ", "イツ"], ["ひと-", "ひと.つ"], ["one"]),
    k("緒", ["ショ", "チョ"], ["お", "いとぐち"], ["thong"]),
    k("月", ["ゲツ", "ガツ"], ["つき"], ["month"]),
    k("生", ["セイ", "ショウ"], ["い.きる", "い.かす", "い.ける", "う.まれる", "うま.れる", "う.まれ", "うまれ",
                              "う.む", "お.う", "は.える", "は.やす", "き", "なま", "なま-", "な.る"], ["life"]),
]}


def used(term, reading):
    return {c: r.text for c, r in split_reading(term, reading, KANJIDIC).used.items()}


def test_split_reading_between_kanji():
    assert used("食べる", "たべる") == {"食": "た.べる"}            # okurigana : la bonne lecture kun
    assert used("食べ物", "たべもの") == {"食": "た.べる", "物": "もの"}
    assert used("学校", "がっこう") == {"学": "ガク", "校": "コウ"}  # consonne doublée
    assert used("人々", "ひとびと") == {"人": "ひと"}                # 々 sonorisé
    assert used("出来る", "できる") == {"出": "で.る", "来": "き"}  # pas « き.たす »
    assert used("一緒", "いっしょ") == {"一": "イチ", "緒": "ショ"}
    assert used("一ヶ月", "いっかげつ") == {"一": "イチ", "月": "ゲツ"}
    assert used("取り扱い", "とりあつかい") == {"取": "と.り", "扱": "あつか.い"}
    whole = split_reading("今年", "ことし", KANJIDIC)
    assert whole.used == {} and whole.whole == [("今年", "ことし")]   # lecture propre au mot entier
    assert "がっ" in sound_variants("がく") and "びと" in sound_variants("ひと")


def test_main_readings_one_kun_per_stem_and_keep_the_used_one():
    assert [r.text for r in main_readings(KANJIDIC["生"])] == ["セイ", "ショウ", "い.きる", "う.まれる", "お.う"]
    tori = split_reading("取り扱い", "とりあつかい", KANJIDIC).used["取"]
    assert [r.text for r in main_readings(KANJIDIC["取"], tori)] == ["シュ", "と.る", "とり"]   # pas de doublon
    assert kanji_chars("人々の取り扱い") == ["人", "取", "扱"]


def test_section_highlights_the_reading_of_the_word():
    html = section_html("食べ物", "たべもの", KANJIDIC)
    assert "<span class='kuse'>た<span class='kok'>べる</span></span>" in html   # lecture du mot, en bleu
    assert "<span class='kuse'>もの</span>" in html and "eat, food" in html
    assert "reading of the whole word" in section_html("今年", "ことし", KANJIDIC)
    assert section_html("ありがとう", "ありがとう", KANJIDIC) == ""


ENTRY = {"headwords": [{"term": "食べ物", "reading": "たべもの"}],
         "definitions": [{"dictionary": "Jitendex.org", "entries": ["food"]}]}


def test_card_kanji_are_links_and_section_opens_under_the_header():
    closed = card_html([ENTRY], kanji_links=True)
    assert closed.count(KANJI_LINK) == 2 and "kuse" not in closed          # 食 et 物, pas べ
    assert KANJI_LINK not in card_html([ENTRY])
    opened = card_html([ENTRY], kanji_links=True, kanji={c: KANJIDIC[c] for c in "食物"})
    assert opened.index("kuse") < opened.index("food</div>")                # avant les sens anglais


# ------------------------------------------------------------------ clic dans l'application
class FakeYomitan:
    def __init__(self):
        self.asked = []

    def kanji_entries(self, ch):
        self.asked.append(ch)
        return [KANJIDIC[ch]] if ch in KANJIDIC else []


class Overlay:
    def __init__(self):
        self.card = None

    def set_hover(self, hover, span, card, vertical, unfolded=None):
        self.card = card


class SyncPool:
    def submit(self, fn, *args):
        fn(*args)


def make_app():
    from ukiyomi.app import App, Bridge, Shown
    from ukiyomi.engines import RawLine, RawWord
    from ukiyomi.layout import build_page
    from ukiyomi.model import Box
    words = [RawWord(ch, Box(120 + 40 * i, 120, 40, 40)) for i, ch in enumerate("食べ物")]
    block = build_page([RawLine("食べ物", Box(160, 120, 120, 40), words)], 1000, 500).blocks[0]
    hit = type("Hit", (), {"char": block.chars[0], "block": block, "offset": 0})()
    app = App.__new__(App)
    from ukiyomi.config import Settings
    app.active, app.yomitan, app.lookup_pool, app.kanji_cache = True, FakeYomitan(), SyncPool(), {}
    app.s = Settings()
    app.overlay = Overlay()
    app.shown = Shown(None, hit, "食べ物", [ENTRY])
    app.shown.anki = None
    app.bridge = Bridge()
    app.bridge.kanji_done.connect(app._on_kanji_done)
    return app


def test_click_on_a_kanji_opens_then_closes_the_readings():
    app = make_app()
    app._on_card_link(KANJI_LINK)
    assert app.yomitan.asked == ["食", "物"] and "kuse" in app.overlay.card
    app._on_card_link(KANJI_LINK)
    assert "kuse" not in app.overlay.card                                   # second clic : replié
    app._on_card_link(KANJI_LINK)
    assert app.yomitan.asked == ["食", "物"] and "kuse" in app.overlay.card  # cache : aucune nouvelle requête
