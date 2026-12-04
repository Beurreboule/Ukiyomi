"""Fiche courte (HTML pour QTextDocument) à partir des entrées renvoyées par Yomitan.

Ordre voulu, du plus important au moins important :
  1. mot, lecture, niveau JLPT estimé et fréquence (rang BCCWJ, étiquette « news »)
  2. traduction anglaise (quelques sens)
  3. une phrase d'exemple et sa traduction
  4. sens dans une seconde langue (une ligne, facultative)
  5. autres mots possibles (une ligne discrète)
"""
from __future__ import annotations

import html
import re
from typing import Optional

from .i18n import current_language
from .jlpt import JlptIndex, default_index
from .kanji import is_own_kanji, section_html
from .yomitan import Example, Sense, extract_senses, frequency_rank, inflection_rules, word_tags

MAX_SENSES = 3          # sens anglais affichés
MAX_GLOSSES = 3         # traductions par sens
MAX_SECOND = 3          # traductions dans la seconde langue
MAX_ALTERNATIVES = 2    # autres mots possibles
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
# Langue d'un dictionnaire d'après son nom (« JMdict (French) ») : choix automatique de la seconde langue
# (celle de l'interface) et étiquette de sa ligne sur la fiche (« FR »)
LANGUAGE_DICTS = {code: re.compile(pattern, re.I) for code, pattern in {
    "fr": r"french|français|francais|\(fr\)", "de": r"german|deutsch|\(de\)", "es": r"spanish|español|espanol|\(es\)",
    "it": r"italian|italiano|\(it\)", "pt": r"portuguese|português|portugues|\(pt\)", "nl": r"dutch|nederlands|\(nl\)",
    "ru": r"russian|русский|\(ru\)", "sv": r"swedish|svenska|\(sv\)", "hu": r"hungarian|magyar|\(hu\)",
}.items()}


def dictionary_language(name: str) -> str:
    """Code de la langue d'un dictionnaire d'après son nom (« fr »), vide si inconnue."""
    return next((code for code, pattern in LANGUAGE_DICTS.items() if pattern.search(name or "")), "")
JLPT_COLOR = "#7B4FC9"

CSS = """
.hw { font-size: 22px; font-weight: 600; color: #FFFFFF; }
.rd { font-size: 15px; color: #9CC7FF; }
.uk { font-size: 11.5px; color: #6FD1C1; }
.infl { font-size: 12px; color: #9A9A9A; }
.num { color: #8A8A8A; }
.sense { font-size: 14px; color: #ECECEC; }
.more { font-size: 11px; color: #8A8A8A; }
.exjp { font-size: 15px; color: #E6E6E6; }
.kw { color: #7FD38A; }
.exen { font-size: 12px; color: #A8A8A8; }
.fr { font-size: 12.5px; color: #A8A8A8; }
.lbl { font-size: 10.5px; color: #7A7A7A; }
.alt { font-size: 11.5px; color: #8A8A8A; }
.err { font-size: 13px; color: #FF9C8A; }
.ankiok { font-size: 12px; color: #7FD38A; }
.ankiwarn { font-size: 12px; color: #E8C26A; }
"""


# Thème clair : chaque couleur de texte de la fiche (prévue pour un fond sombre) et son équivalent lisible sur un
# fond clair. Les textes posés sur un fond coloré (badges) utilisent #FEFEFE, absent d'ici : ils restent clairs
# dans les deux thèmes. Les boutons ▶ ＋ ↗ sont des images (icon_button), les mêmes dans les deux thèmes.
LIGHT_TEXT = {
    "#FFFFFF": "#1A1A1A", "#ECECEC": "#222222", "#E6E6E6": "#2A2A2A", "#C9C9C9": "#3A3A3A",
    "#9CC7FF": "#1F5FBF", "#6FD1C1": "#13756A", "#A9B6C8": "#44556B", "#A8A8A8": "#5A5A5A",
    "#9A9A9A": "#666666", "#8A8A8A": "#6B6B6B", "#5E5E5E": "#A3A3A3", "#7FD38A": "#1E7B34",
    "#FF9C8A": "#B3261E", "#E8C26A": "#8A5A00",
}
_FONT_PX = re.compile(r"(font-size:\s*)([\d.]+)px")
_ICON_TAG = re.compile(r"<img src='icon:[^>]*>")
_ICON_SIZE = re.compile(r"((?:width|height)=')([\d.]+)'")
_TEXT_COLOR = re.compile(r"(?<![\w-])(color:\s*)(#[0-9A-Fa-f]{6})")


def styled_card(card: str, scale: float = 1.0, theme: str = "dark") -> str:
    """Fiche à la taille (`scale` : 1,15 = 115 %) et au thème (« dark », « light ») choisis dans les réglages :
    toutes les tailles en pixels sont multipliées, et en thème clair les couleurs de texte sont remplacées."""
    if scale != 1.0:
        card = _FONT_PX.sub(lambda m: f"{m.group(1)}{float(m.group(2)) * scale:g}px", card)
        card = _ICON_TAG.sub(lambda t: _ICON_SIZE.sub(   # boutons : en pixels entiers, dessinés nets à cette taille
            lambda m: f"{m.group(1)}{icon_size(scale)}'", t.group(0)), card)
    if theme == "light":
        card = _TEXT_COLOR.sub(lambda m: m.group(1) + LIGHT_TEXT.get(m.group(2).upper(), m.group(2)), card)
    return card


def short_dict(name: str) -> str:
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", name or "").strip()


def rank_color(rank: int) -> str:
    if rank <= 5000:
        return "#2E7D32"   # courant
    if rank <= 20000:
        return "#9A6B00"   # moins courant
    return "#5A5A5A"       # rare


def _badge(text: str, color: str) -> str:
    return (f"<span style='background-color:{color}; color:#FEFEFE; font-size:11px; font-weight:600;'>"
            f"&nbsp;{html.escape(text)}&nbsp;</span>")


def _gloss_line(s: Sense) -> str:
    g = s.glosses[:MAX_GLOSSES]
    text = "; ".join(g) + ("; …" if len(s.glosses) > MAX_GLOSSES else "")
    return html.escape(text)


def _second_test(backup_dict: str):
    """Reconnaît le dictionnaire de la seconde langue : celui choisi, ou (vide) un dictionnaire dans la langue de
    l'interface quand ce n'est pas l'anglais ; « none » : aucun."""
    if backup_dict == "none":
        return lambda name: False
    if backup_dict:
        return lambda name: name == backup_dict
    lang = current_language()
    return lambda name: lang != "en" and dictionary_language(name) == lang


def split_dictionaries(entry: dict, main_dict: str = "", backup_dict: str = "") -> tuple[list[Sense], list[Sense]]:
    """Sens du dictionnaire principal (anglais) et du dictionnaire de la seconde langue (ligne facultative).

    `main_dict` / `backup_dict` : noms choisis dans les réglages (sans version : « Jitendex.org »). Vide : choix
    automatique (le premier dictionnaire dans l'ordre de Yomitan ; pour la seconde langue, un dictionnaire dans
    la langue de l'interface) ; « none » pour la seconde langue : aucune ligne. Un dictionnaire choisi qui n'a
    pas ce mot laisse place au choix automatique (sens principal) ou à rien (seconde langue)."""
    defs = [(short_dict(d.get("dictionary", "")), d) for d in entry.get("definitions", [])]
    is_backup = _second_test(backup_dict)
    backup = [s for name, d in defs if is_backup(name) for s in extract_senses(d.get("entries", []))]
    names = [name for name, _ in defs if not is_backup(name)]
    main_name = main_dict if main_dict in names else (names[0] if names else None)
    main = [s for name, d in defs if name == main_name for s in extract_senses(d.get("entries", []))]
    return main, backup


def dictionary_names(entries: list[dict]) -> list[str]:
    """Noms (sans version) des dictionnaires présents dans des résultats Yomitan, dans leur ordre."""
    return list(dict.fromkeys(short_dict(d.get("dictionary", "")) for e in entries or []
                              for d in e.get("definitions", []) if d.get("dictionary")))


def first_example(senses: list[Sense]) -> Optional[Example]:
    for s in senses:
        if s.examples:
            return s.examples[0]
    return None


ADD_LINK = "anki:add"
OPEN_LINK = "anki:open"
KANJI_LINK = "kanji:toggle"
ALT_LINK = "alt:"   # « alt:3 » : afficher l'entrée n° 3 à la place (autre découpe du texte)
AUDIO_LINK = "audio:play"   # ▶ : écouter la prononciation du mot (JapanesePod101)


# Boutons de la fiche : des images, dessinées par la fenêtre de la fiche (overlay.card_icon) au centre de leur
# cadre. Un symbole de police (▶ ＋ ↗) ne tombe pas au milieu de son cadre, ni au même endroit sous Windows et sur
# Mac (polices différentes).
ICON_SCHEME = "icon:"
ICON_NAMES = ("play", "add", "open", "done", "busy")   # ▶ ＋ ↗ dans un cadre ; ✓ et … sans cadre
ICON_PX = 22   # côté d'un bouton à la taille de texte 100 %


def icon_size(scale: float = 1.0) -> int:
    """Côté d'un bouton, en pixels entiers, à cette taille de texte (réglage)."""
    return max(1, round(ICON_PX * scale))


def icon_image(name: str, alt: str) -> str:
    """Image `name` (ICON_NAMES), centrée sur la ligne de texte ; `alt` : le symbole qu'elle dessine."""
    return (f"<img src='{ICON_SCHEME}{name}' alt='{alt}' width='{ICON_PX}' height='{ICON_PX}' "
            "style='vertical-align: middle;'>")


def icon_button(link: str, name: str, alt: str) -> str:
    """Bouton `name` (ICON_NAMES) qui ouvre le lien `link`."""
    return f"<a href='{link}' style='text-decoration:none;'>{icon_image(name, alt)}</a>"


def audio_button() -> str:
    """Bouton ▶ à gauche de ＋ / ✓ : écouter la prononciation du mot."""
    return icon_button(AUDIO_LINK, "play", "▶")


def headword_html(term: str, links: bool) -> str:
    """Le mot, chaque kanji étant un lien qui ouvre / referme la section des lectures."""
    if not links:
        return html.escape(term)
    out = []
    for c in term:
        if is_own_kanji(c):
            out.append(f"<a href='{KANJI_LINK}' style='text-decoration:none; color:#FFFFFF;'>{html.escape(c)}</a>")
        else:
            out.append(html.escape(c))
    return "".join(out)


def open_button() -> str:
    """Bouton ↗ sous ＋ / ✓ : ouvre dans Anki la carte qui contient déjà le mot."""
    return icon_button(OPEN_LINK, "open", "↗")


def anki_button(status: Optional[str], forceable: bool = False) -> str:
    """Bouton en haut à droite de la fiche : ＋ (ajouter), … (en cours) ou ✓ (déjà dans Anki)."""
    if status in ("present", "added") or (status == "duplicate" and not forceable):
        return icon_image("done", "✓")
    if status == "adding":
        return icon_image("busy", "…")
    return icon_button(ADD_LINK, "add", "＋")


def anki_line(status: Optional[str], message: str = "") -> str:
    """Ligne d'état en bas de la fiche : où se trouve déjà le mot, ajout refusé, ou erreur."""
    if status == "error":
        return f"<div class='err' style='margin-top:6px;'>{html.escape(message)}</div>"
    if status == "duplicate":
        return (f"<div class='ankiwarn' style='margin-top:6px;'>"
                f"{html.escape(message or 'already in Anki — not added again')}</div>")
    if status == "present" and message:
        return f"<div class='ankiok' style='margin-top:6px;'>in Anki · {html.escape(message)}</div>"
    return ""


def card_html(entries: list[dict], jlpt: Optional[JlptIndex] = None,
              anki_status: Optional[str] = None, anki_message: str = "", anki_button_shown: bool = False,
              anki_forceable: bool = False, anki_open_shown: bool = False,
              kanji_links: bool = False, kanji: Optional[dict[str, dict]] = None, alt_links: bool = False,
              dictionaries: tuple[str, str] = ("", ""), audio_link: bool = False) -> str:
    """`kanji_links` : les kanji du mot sont cliquables (lien KANJI_LINK) ; `kanji` : entrées KANJIDIC
    par caractère, pour afficher la section des lectures sous l'en-tête (None : section repliée) ;
    `dictionaries` : (principal, secours) choisis dans les réglages (voir split_dictionaries) ;
    `audio_link` : bouton ▶ (AUDIO_LINK) à côté de ＋ / ✓, pour écouter le mot."""
    if not entries:
        return ""
    e = entries[0]
    hw = (e.get("headwords") or [{}])[0]
    term, reading = hw.get("term", ""), hw.get("reading", "")
    original = ((hw.get("sources") or [{}])[0]).get("originalText", "")
    main, backup = split_dictionaries(e, *dictionaries)
    if not main:  # aucun dictionnaire anglais : la seconde langue devient principale
        main, backup = backup, []
    is_second = _second_test(dictionaries[1] if len(dictionaries) > 1 else "")
    second_names = [short_dict(d.get("dictionary", "")) for d in e.get("definitions", [])
                    if is_second(short_dict(d.get("dictionary", "")))]
    second_label = (dictionary_language(second_names[0]) if second_names else "").upper() or "·"

    parts = [f"<style>{CSS}</style>"]

    # 1. mot, lecture, fréquence
    head = f"<span class='hw'>{headword_html(term, kanji_links)}</span>"
    if reading and reading != term:
        head += f"&nbsp;&nbsp;<span class='rd'>{html.escape(reading)}</span>"
    if reading and reading != term and main and main[0].usually_kana:
        # sens principal habituellement écrit en kana (JMdict « uk »)
        head += "&nbsp;&nbsp;<span class='uk'>usually kana</span>"
    badges = []
    level = (jlpt or default_index()).entry_level(e)
    if level is not None:
        badges.append(_badge(f"JLPT N{level}", JLPT_COLOR))
    news = [t for t in word_tags(e) if t.lower().startswith("news")]
    if news:
        badges.append(_badge(news[0], "#2B6CB0"))
    rank, freq_dict = frequency_rank(e)
    if rank is not None:
        badges.append(_badge(f"{freq_dict} {rank}", rank_color(rank)))
    # colonne de droite : ▶ (écouter) et ＋ / ✓ côte à côte, et dessous ↗ (ouvrir dans Anki) si le mot y est déjà
    side = audio_button() if audio_link else ""
    if anki_button_shown:
        side += ("&nbsp;" if side else "") + anki_button(anki_status, anki_forceable)
        if anki_open_shown:
            side += f"<div style='margin-top:3px;'>{open_button()}</div>"
    right = f"<td valign='middle'>{'&nbsp;'.join(badges)}</td>"
    if side:  # petit tableau imbriqué : les boutons restent collés aux badges
        right += f"<td align='right' valign='top' style='padding-left:4px;'>{side}</td>"
    parts.append("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                 f"<td valign='middle'>{head}</td>"
                 "<td align='right' valign='middle'><table cellspacing='0' cellpadding='0'><tr>"
                 f"{right}</tr></table></td></tr></table>")
    rules = inflection_rules(e)
    if original and original != term:
        chain = " · ".join(rules) if rules else ""
        parts.append(f"<div class='infl'>{html.escape(original)}"
                     f"{' ← ' + html.escape(chain) if chain else ''}</div>")
    if kanji:  # lectures des kanji du mot (ouvertes d'un clic sur un kanji)
        parts.append(section_html(term, reading, kanji))

    # 2. anglais
    rows = []
    for i, s in enumerate(main[:MAX_SENSES]):
        num = f"<span class='num'>{CIRCLED[i]}</span> " if len(main) > 1 else ""
        rows.append(f"<div class='sense' style='margin-top:3px;'>{num}{_gloss_line(s)}</div>")
    if len(main) > MAX_SENSES:
        rows.append(f"<div class='more'>+ {len(main) - MAX_SENSES} more</div>")
    parts.append("".join(rows))

    # 3. exemple
    ex = first_example(main)
    if ex:
        en = f"<div class='exen'>{html.escape(ex.en)}</div>" if ex.en else ""
        parts.append("<table cellspacing='0' cellpadding='0' style='margin-top:7px;'><tr>"
                     "<td width='3' bgcolor='#4A78C2'></td><td width='8'></td>"
                     f"<td><div class='exjp'>{ex.jp_html}</div>{en}</td></tr></table>")

    # 4. seconde langue
    fr = []
    for s in backup:
        for g in s.glosses:
            if g not in fr:
                fr.append(g)
    if fr:
        more = " …" if len(fr) > MAX_SECOND else ""
        parts.append(f"<div class='fr' style='margin-top:7px;'><span class='lbl'>{html.escape(second_label)}"
                     f"&nbsp;&nbsp;</span>{html.escape(' · '.join(fr[:MAX_SECOND]))}{more}</div>")

    # 5. autres mots possibles
    alts: list[tuple[str, int]] = []
    for i, other in enumerate(entries[1:], 1):
        ohw = (other.get("headwords") or [{}])[0]
        t, r = ohw.get("term", ""), ohw.get("reading", "")
        label = t if not r or r == t else f"{t} {r}"
        if t and label not in (a for a, _ in alts) and t != term:
            alts.append((label, i))
        if len(alts) >= MAX_ALTERNATIVES:
            break
    if alts:
        items = [(f"<a href='{ALT_LINK}{i}' style='color:#A9B6C8; text-decoration:none;'>{html.escape(label)}</a>"
                  if alt_links else html.escape(label)) for label, i in alts]
        parts.append(f"<div class='alt' style='margin-top:6px;'>also&nbsp;&nbsp;{' · '.join(items)}</div>")
    parts.append(anki_line(anki_status, anki_message))
    return "".join(parts)


def message_html(text: str, error: bool = False) -> str:
    cls = "err" if error else "infl"
    return f"<style>{CSS}</style><div class='{cls}'>{html.escape(text)}</div>"
