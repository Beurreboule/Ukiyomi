"""Layout tests on synthetic data (without OCR)."""
import math

import pytest

from ukiyomi.engines import RawLine, RawWord
from ukiyomi.layout import build_line, build_page
from ukiyomi.model import Box


def hline(text: str, x: float, y: float, size: float) -> RawLine:
    """Horizontal line: one word per character, from left to right starting at (x, y)."""
    words = [RawWord(ch, Box(x + (i + 0.5) * size, y + size / 2, size, size)) for i, ch in enumerate(text)]
    return RawLine(text, Box(x + len(text) * size / 2, y + size / 2, len(text) * size, size), words)


def vline(text: str, x: float, y: float, size: float) -> RawLine:
    """Vertical column: one word per character, from top to bottom starting at (x, y)."""
    words = [RawWord(ch, Box(x + size / 2, y + (i + 0.5) * size, size, size)) for i, ch in enumerate(text)]
    return RawLine(text, Box(x + size / 2, y + len(text) * size / 2, size, len(text) * size), words)


# ------------------------------------------------------------------ Box
def test_box_from_quad_and_contains_rotated():
    b = Box.from_quad(0, 0, 100, 0, 100, 20, 0, 20)
    assert (b.cx, b.cy, b.w, b.h) == (50, 10, 100, 20) and b.rot == 0
    r = Box(0, 0, 100, 20, math.radians(90))  # rotated by 90°: takes x∈[-10,10], y∈[-50,50]
    assert r.contains(0, 45) and not r.contains(45, 0)
    n = r.normalized()
    assert abs(n.rot) < 1e-9 and (round(n.w), round(n.h)) == (20, 100)
    assert n.contains(0, 45) and not n.contains(45, 0)


# ------------------------------------------------------------------ lines
def test_multichar_word_is_split_and_spaces_kept():
    raw = RawLine("ab cd", Box(60, 10, 120, 20), [
        RawWord("ab", Box(20, 10, 40, 20)), RawWord("cd", Box(100, 10, 40, 20))])
    line = build_line(raw)
    assert line.text == "ab cd" and line.vertical is False
    assert [round(c.box.cx) for c in line.chars] == [10, 30, 60, 90, 110]


def test_vertical_detection():
    assert build_line(vline("日本語", 0, 0, 30)).vertical is True
    assert build_line(hline("日本語", 0, 0, 30)).vertical is False
    assert build_line(hline("日", 0, 0, 30)).vertical is None


# ------------------------------------------------------------------ furigana
def test_furigana_above_kanji_is_removed():
    page = build_page([hline("まほう", 100, 70, 15), hline("魔法を使う", 100, 88, 40)], 800, 600)
    assert [b.text for b in page.blocks] == ["魔法を使う"]
    assert page.furigana[0].text == "まほう" and page.furigana[0].base.text == "魔法を使う"


def test_furigana_below_and_vertical_right():
    below = build_page([hline("元は英語", 100, 100, 40), hline("もと", 100, 142, 15)], 800, 600)
    assert [b.text for b in below.blocks] == ["元は英語"]
    vert = build_page([vline("留守番", 300, 100, 40), vline("るすばん", 342, 100, 12)], 800, 600)
    assert [b.text for b in vert.blocks] == ["留守番"]


def test_normal_kana_line_is_not_furigana():
    page = build_page([hline("ありがとう", 100, 40, 40), hline("日本語です", 100, 100, 40)], 800, 600)
    assert not page.furigana
    assert page.blocks[0].text == "ありがとう日本語です"


# ------------------------------------------------------------------ blocks and reading order
def test_vertical_columns_read_right_to_left_as_one_block():
    raws = [vline("トのイベ", 100, 100, 40), vline("ロボッ", 170, 100, 40)]  # right column = start
    page = build_page(raws, 800, 600)
    assert len(page.blocks) == 1 and page.blocks[0].vertical
    assert page.blocks[0].text == "ロボットのイベ"


def test_label_slightly_lower_on_same_row_comes_first():
    raws = [hline("ありがとう。", 160, 100, 40), hline("姉", 60, 106, 40), hline("はい、分かりました。", 60, 160, 40)]
    page = build_page(raws, 900, 600)
    assert page.blocks[0].text == "姉ありがとう。はい、分かりました。"


def test_different_sizes_or_far_lines_are_separate_blocks():
    raws = [hline("見出し", 100, 50, 80), hline("本文です", 100, 140, 30), hline("別の段落", 100, 400, 30)]
    texts = [b.text for b in build_page(raws, 800, 600).blocks]
    assert texts == ["見出し", "本文です", "別の段落"]


def test_name_box_above_the_dialogue_is_a_block_of_its_own():
    # a game's name box: smaller name just above the text (or same size, set apart); in columns, to its right
    dialogue = ["親譲りの無鉄砲で小供の時から損ばかりしている。", "小学校に居る時分学校の二階から飛び降りて"]
    for name in (hline("坊っちゃん", 100, 100, 32), hline("坊っちゃん", 100, 85, 40)):
        raws = [name, hline(dialogue[0], 100, 158, 40), hline(dialogue[1], 100, 213, 40)]
        assert [b.text for b in build_page(raws, 2000, 600).blocks] == ["坊っちゃん", "".join(dialogue)]
    raws = [vline("坊っちゃん", 500, 100, 32), vline("親譲りの無鉄砲で", 430, 100, 40)]
    assert [b.text for b in build_page(raws, 800, 800).blocks] == ["坊っちゃん", "親譲りの無鉄砲で"]


def test_short_line_of_a_paragraph_stays_in_it():
    # a line broken by hand, or ending on punctuation, is not taken for a name
    for first in ("なるほど", "ねえ、"):
        raws = [hline(first, 100, 100, 40), hline("そういうことだったのか。", 100, 155, 40)]
        assert [b.text for b in build_page(raws, 2000, 600).blocks] == [first + "そういうことだったのか。"]


def test_side_by_side_columns_of_a_table_are_not_merged():
    raws = [hline("暮らす", 100, 100, 30), hline("くらす", 400, 100, 30)]
    assert sorted(b.text for b in build_page(raws, 800, 600).blocks) == ["くらす", "暮らす"]


def test_latin_lines_get_a_space_between_them():
    page = build_page([hline("in", 100, 100, 20), hline("addition", 100, 125, 20)], 800, 600)
    assert page.blocks[0].text == "in addition"


# ------------------------------------------------------------------ hover
def test_hit_returns_offset_in_block_across_lines():
    page = build_page([hline("日本はロボッ", 100, 100, 40), hline("トの国", 100, 150, 40)], 800, 600)
    hit = page.hit(100 + 3.5 * 40, 120)  # on "ロ"
    assert hit.char.text == "ロ" and hit.text(5) == "ロボットの"
    assert page.hit(100 + 0.2 * 40, 170).char.text == "ト"   # 2nd line
    assert page.hit(700, 500) is None


def test_hit_on_furigana_returns_base_character():
    page = build_page([hline("まほう", 120, 70, 15), hline("魔法を使う", 100, 88, 40)], 800, 600)
    hit = page.hit(150, 77)  # on the furigana (x 120–165), above "法" (x 140–180)
    assert hit is not None and hit.char.text == "法"


def test_origin_offset_is_applied():
    page = build_page([hline("日本", 0, 0, 40)], 200, 100, origin=(1000, 500))
    assert page.hit(1020, 520).char.text == "日"
    assert page.hit(20, 20) is None


def narrow_line(text: str, x: float, y: float, pitch: float, width: float, shift: float = 0.0) -> RawLine:
    """Line whose OCR boxes are narrower than the character pitch (and possibly shifted)."""
    words = [RawWord(ch, Box(x + i * pitch + shift + width / 2, y + 20, width, 40)) for i, ch in enumerate(text)]
    right = x + (len(text) - 1) * pitch + shift + width
    return RawLine(text, Box((x + shift + right) / 2, y + 20, right - x - shift, 40), words)


def test_cells_fill_gaps_and_last_char_gets_a_full_pitch():
    page = build_page([narrow_line("他に。", 100, 100, 40, 26)], 800, 600)
    cells = [c.cell.bounds() for c in page.blocks[0].chars]
    assert [round(c[0]) for c in cells] == [100, 140, 180]
    assert [round(c[2]) for c in cells[:2]] == [140, 180] and cells[2][2] >= 100 + 2 * 40 + 0.95 * 40 - 1
    # hovering the right half of "に" (outside its narrow OCR box): it is indeed "に"
    assert page.hit(100 + 40 + 33, 120).char.text == "に"


def test_cells_snap_to_ink_when_ocr_boxes_are_shifted():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (600, 200), "white")
    d = ImageDraw.Draw(img)
    for i in range(4):  # "glyphs": x = 106–136, 146–176, 186–216, 226–256
        d.rectangle([106 + 40 * i, 105, 136 + 40 * i, 135], fill="black")
    raw = narrow_line("他には何", 100, 100, 40, 26, shift=-2)   # OCR boxes shifted 8 px to the left
    page = build_page([raw], 600, 200, image=img)
    cells = [c.cell.bounds() for c in page.blocks[0].chars]
    for i, (l, _, r, _) in enumerate(cells):
        assert l <= 106 + 40 * i and r >= 136 + 40 * i + 1, (i, l, r)   # each glyph fully covered
    assert page.hit(135, 120).char.text == "他" and page.hit(175, 120).char.text == "に"


def test_a_character_starting_with_the_next_one_keeps_a_small_cell():
    """"13. 39行目…": the OCR (Live Text) returned a space and a "3" starting at the same x. The space's cell
    went to the end of the line, and snapping to the ink pushed all the next ones there: everywhere on
    the line, the mouse found the same character."""
    from PIL import Image
    text = "3. 39行目"
    words = [RawWord("3", Box(110, 120, 20, 40)), RawWord(".", Box(130, 120, 20, 40)),
             RawWord(" ", Box(144, 120, 4, 40)), RawWord("3", Box(146, 120, 4, 40)),   # same start: x = 142–144
             RawWord("9", Box(160, 120, 36, 40))]
    words += [RawWord(ch, Box(200 + 40 * i, 120, 40, 40)) for i, ch in enumerate("行目")]
    raw = RawLine(text, Box(190, 120, 180, 40), words)
    page = build_page([raw], 600, 200, image=Image.new("RGB", (600, 200), "white"))
    assert page.hit(201, 120).char.text == "行" and page.hit(241, 120).char.text == "目"


@pytest.mark.parametrize("rot", [0.02, -0.03])
def test_slightly_rotated_line_still_hit(rot):
    raw = hline("日本語", 100, 100, 40)
    raw = RawLine(raw.text, Box(raw.box.cx, raw.box.cy, raw.box.w, raw.box.h, rot),
                  [RawWord(w.text, Box(w.box.cx, w.box.cy, w.box.w, w.box.h, rot)) for w in raw.words])
    page = build_page([raw], 800, 600)
    assert page.hit(100 + 2.5 * 40, 120).char.text == "語"
