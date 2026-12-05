"""Classification of Japanese characters."""
from __future__ import annotations

import unicodedata


def is_kanji(ch: str) -> bool:
    o = ord(ch)
    return (0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF
            or 0x20000 <= o <= 0x2FA1F or ch in "々〆ヵヶ")


def is_hiragana(ch: str) -> bool:
    return 0x3041 <= ord(ch) <= 0x309F


def is_katakana(ch: str) -> bool:
    o = ord(ch)
    return 0x30A0 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF or 0xFF66 <= o <= 0xFF9D


def is_kana(ch: str) -> bool:
    return is_hiragana(ch) or is_katakana(ch)


def to_hiragana(text: str) -> str:
    """Katakana -> hiragana (ー and the other characters unchanged)."""
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def to_katakana(text: str) -> str:
    """Hiragana -> katakana."""
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def is_japanese(ch: str) -> bool:
    return is_kanji(ch) or is_kana(ch)


def is_fullwidth(ch: str) -> bool:
    """Character that takes a whole cell: kanji, kana, Japanese punctuation, full-width forms."""
    o = ord(ch) if ch else 0
    return is_japanese(ch) or 0x3000 <= o <= 0x303F or 0xFF01 <= o <= 0xFF60


def is_punct(ch: str) -> bool:
    return ch.isspace() or unicodedata.category(ch)[0] in "PSZ"


def is_latin_alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def kana_ratio(text: str) -> float:
    """Share of kana among the characters that are not punctuation."""
    letters = [c for c in text if not is_punct(c)]
    if not letters:
        return 0.0
    return sum(is_kana(c) for c in letters) / len(letters)


def has_kanji(text: str) -> bool:
    return any(is_kanji(c) for c in text)
