"""Furigana d'un mot à partir de son écriture et de sa lecture (食べる + たべる → 食[た]べる), comme le marqueur
{furigana} de Yomitan : chaque groupe de kanji reçoit la partie de la lecture que laissent les kana du mot."""
from __future__ import annotations

import html
import re


def _hira(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def _is_kana(c: str) -> bool:
    return "ぁ" <= c <= "ゖ" or "ァ" <= c <= "ヺ" or c in "ーゝゞヽヾ"


def segments(term: str, reading: str) -> list[tuple[str, str]]:
    """[(texte, lecture)] : lecture vide pour les kana du mot. Si la lecture ne colle pas aux kana du mot, un seul
    segment pour tout le mot."""
    if not term or not reading or _hira(term) == _hira(reading):
        return [(term, "")]
    runs: list[list] = []   # [texte, est en kana]
    for c in term:
        kana = _is_kana(c)
        if runs and runs[-1][1] == kana:
            runs[-1][0] += c
        else:
            runs.append([c, kana])
    pattern = "".join(re.escape(_hira(text)) if kana else "(.+?)" for text, kana in runs)
    m = re.fullmatch(pattern, _hira(reading))
    if not m:
        return [(term, reading)]
    out, groups = [], iter(m.groups())
    for text, kana in runs:
        out.append((text, "" if kana else next(groups)))
    return out


def furigana_html(term: str, reading: str, plain: bool = False) -> str:
    """HTML <ruby> (marqueur {furigana}) ou, avec `plain`, le format d'Anki « 食[た]べる » ({furigana-plain})."""
    parts = []
    for i, (text, rd) in enumerate(segments(term, reading)):
        if not rd:
            parts.append(text if plain else html.escape(text))
        elif plain:
            parts.append(f"{' ' if i else ''}{text}[{rd}]")
        else:
            parts.append(f"<ruby>{html.escape(text)}<rt>{html.escape(rd)}</rt></ruby>")
    return "".join(parts)
