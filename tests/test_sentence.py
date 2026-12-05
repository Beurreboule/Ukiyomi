"""Sentence of Anki cards: never cut at a line break, at most MAX_SIDE characters on each side."""
from ukiyomi.anki import MAX_SIDE, SENTENCE_REACH, sentence_parts
from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_page, sentence_context
from ukiyomi.model import Box

SIZE = 40
GAP = 60   # 1.5 characters of line spacing: too much for the same paragraph, enough for a sentence wrapped to the next line


def hline(text, x, y):
    words = [RawWord(ch, Box(x + (i + 0.5) * SIZE, y + SIZE / 2, SIZE, SIZE)) for i, ch in enumerate(text)]
    return RawLine(text, Box(x + len(text) * SIZE / 2, y + SIZE / 2, len(text) * SIZE, SIZE), words)


def vline(text, x, y):
    words = [RawWord(ch, Box(x + SIZE / 2, y + (i + 0.5) * SIZE, SIZE, SIZE)) for i, ch in enumerate(text)]
    return RawLine(text, Box(x + SIZE / 2, y + len(text) * SIZE / 2, SIZE, len(text) * SIZE), words)


def rows(*texts, gap=GAP):
    """Lines one below the other, all left-aligned."""
    return build_page([hline(t, 100, 100 + k * (SIZE + gap)) for k, t in enumerate(texts)], 3000, 1500)


def parts(page, word, length=None):
    block = next(b for b in page.blocks if word in b.text)
    block, offset = sentence_context(page.blocks, block, block.text.index(word), SENTENCE_REACH)
    return sentence_parts(block, offset, length or len(word))


def test_sentence_split_into_two_paragraphs_by_a_wide_line_spacing_is_joined_again():
    page = rows("前の文です。教室を出たところで、女の子と", "ぶつかりそうになった。次の文。")
    assert len(page.blocks) == 2
    assert parts(page, "ぶつかりそう") == ("教室を出たところで、女の子と", "ぶつかりそう", "になった。")
    assert parts(page, "女の子") == ("教室を出たところで、", "女の子", "とぶつかりそうになった。")


def test_short_line_ending_on_an_open_quote_continues_on_the_next_line():
    page = rows("「ねえ、ちょっと", "お願いがあるんだけど」")
    assert parts(page, "お願い") == ("「ねえ、ちょっと", "お願い", "があるんだけど」")


def test_name_tag_title_and_far_paragraph_are_not_glued_to_the_sentence():
    page = rows("姉", "ねえ、ちょっとお願いがあるんだけど。")
    assert parts(page, "お願い")[0] == "ねえ、ちょっと"
    page = rows("第三課", "日本の料理を食べてみましょう。")
    assert parts(page, "料理")[0] == "日本の"
    page = rows("前の段落はここで終わる", "次の段落です。", gap=3 * SIZE)
    assert parts(page, "段落です")[0] == "次の"


def test_name_box_of_a_dialogue_window_is_not_glued_to_the_sentence():
    small = 0.8 * SIZE   # the name, a bit smaller than the text, just above it
    words = [RawWord(ch, Box(100 + (i + 0.5) * small, 100 + small / 2, small, small)) for i, ch in enumerate("坊っちゃん")]
    name = RawLine("坊っちゃん", Box(100 + 5 * small / 2, 100 + small / 2, 5 * small, small), words)
    page = build_page([name, hline("親譲りの無鉄砲で小供の時から損ばかりしている。", 100, 100 + small + 25)], 3000, 1500)
    assert parts(page, "無鉄砲") == ("親譲りの", "無鉄砲", "で小供の時から損ばかりしている。")


def test_vertical_columns_split_by_a_wide_spacing_are_joined_too():
    right, left = vline("今日は教室を出たところで", 300, 100), vline("女の子とぶつかった。", 300 - SIZE - GAP, 100)
    page = build_page([left, right], 3000, 1500)
    assert len(page.blocks) == 2 and all(b.vertical for b in page.blocks)
    assert parts(page, "女の子") == ("今日は教室を出たところで", "女の子", "とぶつかった。")


def test_nothing_to_join_keeps_the_same_block():
    page = rows("ひとつだけの行です。")
    block = page.blocks[0]
    assert sentence_context(page.blocks, block, 3, SENTENCE_REACH) == (block, 3)


def test_closing_quote_of_the_previous_sentence_is_not_kept():
    page = rows("「はい。」次の文で単語を見る。")
    assert parts(page, "単語") == ("次の文で", "単語", "を見る。")


def test_at_most_fifty_characters_on_each_side():
    assert MAX_SIDE == 50
    page = rows("あ" * 70 + "日本" + "い" * 70 + "。")
    assert parts(page, "日本") == ("…" + "あ" * 50, "日本", "い" * 50 + "…")
    page = rows("う" * 20 + "、" + "あ" * 45 + "日本" + "い" * 10 + "。")      # cut at the comma
    assert parts(page, "日本")[0] == "…" + "あ" * 45
    page = rows("う" * 20 + "、" + "あ" * 25 + "日本" + "い" * 10 + "。")      # 46 characters: nothing to cut
    assert parts(page, "日本")[0] == "う" * 20 + "、" + "あ" * 25
