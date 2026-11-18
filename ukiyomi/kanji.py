"""Lectures des kanji du mot affiché (KANJIDIC via Yomitan), avec la lecture utilisée dans ce mot.

Le découpage de la lecture du mot entre ses kanji (食べ物 たべもの → 食 た, 物 もの) se fait en essayant
les lectures on / kun de chaque kanji, avec les sons qui changent dans les mots composés : sonorisation
(人々 ひとびと), consonne doublée (学校 がっこう). Une lecture propre au mot entier (今年 ことし) n'est pas
découpée : elle est signalée telle quelle.
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Optional

from .textutil import is_kanji

MAX_ON = 3        # lectures on affichées par kanji
MAX_KUN = 3       # lectures kun affichées par kanji (une par radical)
MAX_MEANINGS = 3
REPEAT = "々"
NOT_OWN = "々ヵヶ"   # marques et petits ヶ : pas des kanji à expliquer

_VOICED = dict(zip("かきくけこさしすせそたちつてとはひふへほ", "がぎぐげござじずぜぞだぢづでどばびぶべぼ"))
_SEMI = dict(zip("はひふへほ", "ぱぴぷぺぽ"))
_EXTRA = {"ち": "じ", "つ": "ず"}   # 鼻血 はなぢ / はなじ


def to_hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def is_kana_char(c: str) -> bool:
    return "ぁ" <= c <= "ゖ" or "ァ" <= c <= "ヺ" or c == "ー"


@dataclass
class Reading:
    text: str        # tel que dans KANJIDIC : « ショク » ou « た.べる »
    kind: str        # « on » ou « kun »
    base: str        # en hiragana, sans okurigana : しょく, た

    @property
    def okurigana(self) -> str:
        return self.text.split(".", 1)[1] if "." in self.text else ""

    @property
    def full(self) -> str:
        return self.text.replace(".", "")

    def same(self, other: Optional["Reading"]) -> bool:
        """Même lecture, quel que soit le découpage de l'okurigana (と.り et とり)."""
        return other is not None and self.kind == other.kind and self.full == other.full


def readings_of(entry: dict) -> list[Reading]:
    """Lectures utilisables d'une entrée KANJIDIC (les formes d'affixe « -び », « なま- » sont écartées)."""
    out = [Reading(r, "on", to_hiragana(r)) for r in entry.get("onyomi") or [] if r]
    for r in entry.get("kunyomi") or []:
        if r and not r.startswith("-") and not r.endswith("-"):
            out.append(Reading(r, "kun", r.split(".", 1)[0]))
    return out


def sound_variants(base: str) -> list[str]:
    """La lecture et ses formes dans un mot composé (sonorisation, consonne doublée)."""
    found = [base]
    if base and base[0] in _VOICED:
        found.append(_VOICED[base[0]] + base[1:])
        if base[0] in _SEMI:
            found.append(_SEMI[base[0]] + base[1:])
    if base and base[0] in _EXTRA:
        found.append(_EXTRA[base[0]] + base[1:])
    for v in list(found):
        if len(v) > 1 and v[-1] in "くきちつ":
            found.append(v[:-1] + "っ")
    return found


def _split_run(chars: str, seg: str, entries: dict[str, dict], after: str) -> Optional[list[Optional[Reading]]]:
    """Découpe la lecture `seg` d'une suite de kanji, un morceau par kanji (None : impossible)."""
    if not chars:
        return [] if not seg else None
    ch = chars[0]
    options = readings_of(entries.get(ch) or {})
    if ch in "ヵヶ":  # 一ヶ月 いっかげつ, 三ヶ所 さんかしょ
        options = [Reading("か", "on", "か"), Reading("こ", "on", "こ")]
    if ch == REPEAT:
        return None  # traité par l'appelant (même lecture que le kanji précédent)
    last = len(chars) == 1
    # okurigana du mot (食べる → « べる ») : la lecture kun qui l'annonce passe d'abord, puis les lectures
    # sans okurigana (来 « き » dans 出来る plutôt que « き.たす »)
    def rank(r: Reading) -> tuple[int, int]:
        if last and r.okurigana and after.startswith(r.okurigana):
            return 0, -len(r.base)
        return (1 if not r.okurigana else 2), -len(r.base)
    options.sort(key=rank)
    for r in options:
        for v in sound_variants(r.base):
            if v and seg.startswith(v):
                rest_chars = chars[1:]
                rest_seg = seg[len(v):]
                repeat = []
                while rest_chars[:1] == REPEAT:  # 々 : la lecture du kanji précédent, souvent sonorisée
                    hit = next((w for w in sound_variants(r.base) if w and rest_seg.startswith(w)), None)
                    if hit is None:
                        break
                    repeat.append(None)
                    rest_chars, rest_seg = rest_chars[1:], rest_seg[len(hit):]
                rest = _split_run(rest_chars, rest_seg, entries, after)
                if rest is not None:
                    return [r] + repeat + rest
    return None


@dataclass
class Split:
    used: dict[str, Reading]                 # kanji -> lecture utilisée dans ce mot
    whole: list[tuple[str, str]]             # suites de kanji lues d'un bloc : (今年, ことし)


def split_reading(term: str, reading: str, entries: dict[str, dict]) -> Split:
    """Attribue à chaque kanji de `term` la lecture qu'il a dans ce mot."""
    reading = to_hiragana(reading or "")
    runs: list[tuple[bool, str]] = []
    for c in term:
        kanji = is_kanji(c) or c == REPEAT
        if runs and runs[-1][0] == kanji:
            runs[-1] = (kanji, runs[-1][1] + c)
        else:
            runs.append((kanji, c))

    def walk(k: int, pos: int, strict: bool) -> Optional[list]:
        if k == len(runs):
            return [] if pos == len(reading) else None
        kanji, text = runs[k]
        if not kanji:
            t = to_hiragana(text)
            if not reading.startswith(t, pos):
                return None
            rest = walk(k + 1, pos + len(t), strict)
            return None if rest is None else [(text, None, None)] + rest
        after = to_hiragana(runs[k + 1][1]) if k + 1 < len(runs) else ""
        for end in range(pos + 1, len(reading) + 1):
            seg = reading[pos:end]
            parts = _split_run(text, seg, entries, after)
            if strict and parts is None:
                continue
            rest = walk(k + 1, end, strict)
            if rest is not None:
                return [(text, seg, parts)] + rest
        return None

    path = (walk(0, 0, True) or walk(0, 0, False)) if reading and reading != term else None
    used: dict[str, Reading] = {}
    whole: list[tuple[str, str]] = []
    for text, seg, parts in path or []:
        if seg is None:
            continue
        if parts is None:
            whole.append((text, seg))
            continue
        for ch, r in zip(text, parts):
            if r is not None and ch not in NOT_OWN:
                used.setdefault(ch, r)
    return Split(used, whole)


def main_readings(entry: dict, used: Optional[Reading] = None) -> list[Reading]:
    """Principales lectures : quelques on, puis une kun par radical ; celle du mot est toujours gardée."""
    on: list[Reading] = []
    kun: list[Reading] = []
    for r in readings_of(entry):
        if r.kind == "on":
            if len(on) < MAX_ON:
                on.append(r)
            continue
        if len(kun) < MAX_KUN and not any(
                k.base == r.base or k.full.startswith(r.full) or r.full.startswith(k.full) for k in kun):
            kun.append(r)
    out = on + kun
    if used is not None and not any(r.same(used) for r in out):
        out.append(used)
    return out


# ---------------------------------------------------------------- HTML (fiche)
CSS = """
.kc { font-size: 20px; color: #FFFFFF; }
.kon { font-size: 13.5px; color: #C9C9C9; }
.kun { font-size: 13.5px; color: #C9C9C9; }
.kok { color: #7A7A7A; }
.kuse { color: #9CC7FF; font-weight: 600; }
.ksep { color: #5E5E5E; }
.kmean { font-size: 11.5px; color: #8A8A8A; }
.kwhole { font-size: 11.5px; color: #8A8A8A; }
"""


def _reading_html(r: Reading, used: bool) -> str:
    stem, _, oku = r.text.partition(".")
    body = html.escape(stem) + (f"<span class='kok'>{html.escape(oku)}</span>" if oku else "")
    return f"<span class='kuse'>{body}</span>" if used else body


def is_own_kanji(c: str) -> bool:
    """Kanji qui a ses propres lectures (ni 々, ni le ヶ de 一ヶ月)."""
    return is_kanji(c) and c not in NOT_OWN


def kanji_chars(term: str) -> list[str]:
    return list(dict.fromkeys(c for c in term if is_own_kanji(c)))


def section_html(term: str, reading: str, entries: dict[str, dict]) -> str:
    """Une ligne par kanji : caractère, lectures (celle du mot en bleu, comme la lecture du mot), sens."""
    chars = [c for c in kanji_chars(term) if entries.get(c)]
    if not chars:
        return ""
    split = split_reading(term, reading, entries)
    rows = []
    for ch in chars:
        entry, used = entries[ch], split.used.get(ch)
        rs = main_readings(entry, used)
        on = " · ".join(_reading_html(r, r.same(used)) for r in rs if r.kind == "on")
        kun = " · ".join(_reading_html(r, r.same(used)) for r in rs if r.kind == "kun")
        sep = "&nbsp;&nbsp;<span class='ksep'>|</span>&nbsp;&nbsp;" if on and kun else ""
        meaning = ", ".join((entry.get("definitions") or [])[:MAX_MEANINGS])
        rows.append("<tr>"
                    f"<td valign='middle' width='30'><span class='kc'>{html.escape(ch)}</span></td>"
                    f"<td valign='middle'><span class='kon'>{on}</span>{sep}<span class='kun'>{kun}</span>"
                    + (f"<br><span class='kmean'>{html.escape(meaning)}</span>" if meaning else "")
                    + "</td></tr>")
    whole = "".join(f"<div class='kwhole' style='margin-top:2px;'>{html.escape(t)} → {html.escape(s)}"
                    " · reading of the whole word</div>" for t, s in split.whole)
    return (f"<style>{CSS}</style>"
            "<table cellspacing='0' cellpadding='1' style='margin-top:6px; margin-bottom:3px;'>" + "".join(rows) + "</table>" + whole)
