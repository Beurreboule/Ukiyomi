"""Raccourcir / rallonger le mot de la fiche (Maj+Q / Maj+D) et choisir une autre découpe dans « also »."""
from ukiyomi.anki import AnkiResult, sentence_parts
from ukiyomi.card import ALT_LINK, card_html
from ukiyomi.config import Settings
from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_page
from ukiyomi.model import Box


def entry(term, reading, length):
    return {"headwords": [{"term": term, "reading": reading}], "maxOriginalTextLength": length,
            "definitions": [{"dictionary": "Jitendex.org", "entries": [f"meaning of {term}"]}]}


TABEMONO, TABERU, TABE2, SHOKU = (entry("食べ物", "たべもの", 3), entry("食べる", "たべる", 2),
                                  entry("食べ", "たべ", 2), entry("食", "しょく", 1))
ENTRIES = [TABEMONO, TABERU, TABE2, SHOKU]   # ordre de Yomitan : le plus long d'abord


class Overlay:
    def __init__(self):
        self.span, self.card, self.banner = [], None, None

    def set_hover(self, hover, span, card, vertical, unfolded=None):
        self.span, self.card = span, card

    def show_banner(self, text, ms=0):
        self.banner = text


class SyncPool:
    def submit(self, fn, *args):
        fn(*args)


class Adder:
    def __init__(self):
        self.added, self.sentences = [], []

    def add(self, lookup, block, offset, length, entries, force=False):
        self.added.append((lookup, length, entries[0]["headwords"][0]["term"]))
        self.sentences.append(sentence_parts(block, offset, length))
        return AnkiResult("added")


def raw_line(text, y):
    words = [RawWord(ch, Box(120 + 40 * i, y, 40, 40)) for i, ch in enumerate(text)]
    return RawLine(text, Box(100 + 20 * len(text), y, 40 * len(text), 40), words)


def make_app(above=""):
    from ukiyomi.app import App, Bridge, Shown
    text = "食べ物が好き"
    raws = [raw_line(text, 120)]
    if above:   # ligne au-dessus avec 1,5 caractère d'interligne : l'OCR en fait un autre paragraphe
        raws.insert(0, raw_line(above, 20))
    page = build_page(raws, 1000, 500)
    block = next(b for b in page.blocks if b.text.startswith(text))
    hit = type("Hit", (), {"char": block.chars[0], "block": block, "offset": 0})()
    app = App.__new__(App)
    app.page = page
    app.s = Settings(anki_check_duplicates=False)
    app.active, app.overlay, app.lookup_pool, app.anki_known, app.kanji_cache = True, Overlay(), SyncPool(), {}, {}
    app.anki_pool = app.lookup_pool
    app._adjust_registered, app.adder = False, Adder()
    app.shown = Shown(None, hit, text, list(ENTRIES))
    app.bridge = Bridge()
    app.bridge.anki_done.connect(lambda shown, result: None)
    app._render(app.shown)
    return app


def test_shorten_then_lengthen_walks_through_the_lengths_found_by_yomitan():
    app = make_app()
    assert len(app.overlay.span) == 3
    app.adjust_match(-1)
    assert app.shown.entries[0] is TABERU and len(app.overlay.span) == 2 and "食べる" in app.overlay.card
    app.adjust_match(-1)
    assert app.shown.entries[0] is SHOKU and len(app.overlay.span) == 1
    app.adjust_match(-1)
    assert app.overlay.banner == "Pas de mot plus court" and app.shown.entries[0] is SHOKU
    app.adjust_match(+1)
    app.adjust_match(+1)
    assert app.shown.entries[0] is TABEMONO and len(app.overlay.span) == 3
    app.adjust_match(+1)
    assert app.overlay.banner == "Pas de mot plus long"


def test_also_words_are_links_that_select_that_entry():
    assert f"{ALT_LINK}1" in card_html(ENTRIES, alt_links=True) and ALT_LINK not in card_html(ENTRIES)
    app = make_app()
    app._on_card_link(f"{ALT_LINK}1")
    assert app.shown.entries[0] is TABERU and len(app.overlay.span) == 2
    app._on_card_link(f"{ALT_LINK}99")                                   # lien périmé : rien
    assert app.shown.entries[0] is TABERU


def test_anki_gets_the_chosen_word_not_the_default_one():
    app = make_app()
    app.add_to_anki()
    assert app.adder.added[-1] == ("食べ物が好き", 3, "食べ物")              # découpe par défaut : inchangé
    app = make_app()
    app.adjust_match(-1)
    app.add_to_anki()
    assert app.adder.added[-1] == ("食べ", 2, "食べる")                   # Yomitan cherchera « 食べ »


def test_anki_gets_the_whole_sentence_when_the_ocr_split_it_into_two_paragraphs():
    app = make_app(above="昨日、母が作った")
    assert len(app.page.blocks) == 2
    app.add_to_anki()
    assert app.adder.sentences[-1] == ("昨日、母が作った", "食べ物", "が好き")
