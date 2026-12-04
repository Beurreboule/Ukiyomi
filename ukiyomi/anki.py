"""Ajout de cartes Anki (via AnkiConnect) selon les modèles de carte configurés dans Yomitan.

Yomitan remplit les marqueurs du mot ({expression}, {furigana}, {glossary}…) ; la phrase vient de l'écran
({sentence}, {cloze-prefix}, {cloze-body}, {cloze-suffix}), car Yomitan ne voit pas le texte lu par l'OCR.
"""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Optional

from .i18n import tr
from .model import Block
from .yomitan import YomitanClient, YomitanError, busy, listening

ANKI_URL = "http://127.0.0.1:8765"
MARKER = re.compile(r"\{([A-Za-z0-9_-]+)\}")
SENTENCE_MARKERS = {"sentence", "cloze-prefix", "cloze-body", "cloze-suffix"}
SENTENCE_END = set("。！？!?")   # un retour à la ligne ne coupe jamais la phrase
CLOSERS = set("」』）)】〕")
MAX_SIDE = 50                  # caractères gardés au plus de part et d'autre du mot
SENTENCE_REACH = MAX_SIDE + 10  # on lit un peu plus loin : début de phrase (puce, « 姉: ») et « … » si elle continue
DEFAULT_TAGS = ["ukiyomi"]

log = logging.getLogger(__name__)


class AnkiError(RuntimeError):
    pass


class AnkiClient:
    def __init__(self, url: str = ANKI_URL, timeout: float = 5.0) -> None:
        self.url, self.timeout = url, timeout

    def listening(self) -> bool:
        """Vrai si AnkiConnect écoute (Anki ouvert), sans attendre si Anki est fermé."""
        return listening(self.url)

    def invoke(self, action: str, **params):
        return self.invoke_slow(action, self.timeout, **params)

    def invoke_slow(self, action: str, timeout: float, **params):
        """Comme invoke(), avec un autre délai : pour une action où Anki peut poser une question à l'utilisateur."""
        data = json.dumps({"action": action, "version": 6, "params": params}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                reply = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if busy(e, self.url):
                raise AnkiError(
                    tr("Anki does not answer in time: a window open in Anki may be blocking it.")) from e
            raise AnkiError(tr("Anki is closed: open Anki (with the AnkiConnect add-on) to add cards.")) from e
        except ValueError as e:   # réponse tronquée ou qui n'est pas du JSON
            raise AnkiError(tr("Anki: {error}").format(error=e)) from e
        if not isinstance(reply, dict):
            raise AnkiError(tr("Anki: {error}").format(error=reply))
        if reply.get("error"):
            raise AnkiError(tr("Anki: {error}").format(error=reply["error"]))
        return reply.get("result")

    def can_add(self, note: dict) -> bool:
        """Vrai si la note peut être ajoutée, faux si c'est un doublon ; AnkiError pour toute autre raison
        (paquet introuvable, type de note inconnu…), qui ne doit pas passer pour un doublon."""
        try:
            detail = (self.invoke("canAddNotesWithErrorDetail", notes=[note]) or [{}])[0]
        except AnkiError as e:
            if "unsupported" not in str(e).lower():
                raise
            return bool((self.invoke("canAddNotes", notes=[note]) or [False])[0])  # ancien AnkiConnect
        if detail.get("canAdd"):
            return True
        error = str(detail.get("error") or "")
        if not error or "duplicate" in error:
            return False
        if "deck was not found" in error:
            raise AnkiError(tr("Anki deck not found: {deck} — choose the deck in Settings (lantern icon).")
                            .format(deck=note.get("deckName", "")))
        raise AnkiError(tr("Anki: {error}").format(error=error))

    def add_note(self, note: dict) -> int:
        return int(self.invoke("addNote", note=note))

    def store_media(self, filename: str, b64: str) -> None:
        self.invoke("storeMediaFile", filename=filename, data=b64)

    def browse(self, note_ids: list[int]) -> int:
        """Ouvre le navigateur d'Anki sur ces notes et sélectionne la première carte ; renvoie le nombre de cartes."""
        cards = self.invoke("guiBrowse", query="nid:" + ",".join(str(int(i)) for i in note_ids)) or []
        if cards:
            try:
                self.invoke("guiSelectCard", card=cards[0])
            except AnkiError:
                pass  # ancienne version d'AnkiConnect : la recherche suffit
        return len(cards)


def search_text(text: str) -> str:
    """Échappe un texte pour une recherche Anki entre guillemets."""
    return re.sub(r'([\\"*_])', r"\\\1", text)


_ONE_DECK = [re.compile(r'^\s*deck:([^\s"*()]+)\s*$'),      # deck:Japanese::Vocab
             re.compile(r'^\s*"deck:([^"*]+)"\s*$'),         # "deck:Japanese::Workbook 文法"
             re.compile(r'^\s*deck:"([^"*]+)"\s*$')]         # deck:"Japanese::Workbook 文法"


def scope_deck(query: str) -> Optional[str]:
    """Paquet unique d'une recherche « deck:Japanese::Vocab » (sous-paquets compris) ; None pour toute la
    collection (« deck:* ») ou une recherche plus complexe."""
    for pattern in _ONE_DECK:
        m = pattern.match(query or "")
        if m:
            return m.group(1).strip()
    return None


# ---------------------------------------------------------------- note
def markers_in(fields: dict) -> list[str]:
    found: list[str] = []
    for spec in fields.values():
        template = spec.get("value", "") if isinstance(spec, dict) else str(spec)
        for m in MARKER.findall(template):
            if m not in found:
                found.append(m)
    return found


def render(template: str, values: dict) -> str:
    return MARKER.sub(lambda m: str(values.get(m.group(1), "")), template)


BULLETS = set("・·•※◆◇■□●○▶►")
SPEAKER = re.compile(r"^\s*[^\s、。:：「」『』]{1,8}\s*[:：]\s*")


def _hard_breaks(block: Block) -> set[int]:
    """Débuts de ligne qui commencent une nouvelle entrée (puce, numéro « 1. ») : jamais dans la même phrase."""
    breaks = set()
    for start in block.line_starts:
        head = "".join(c.text for c in block.chars[start:start + 3])
        if head[:1] in BULLETS or re.match(r"^\d{1,2}[.．)]", head):
            breaks.add(start)
    return breaks


def _trim(prefix: str, suffix: str) -> tuple[str, str]:
    """Raccourcit une phrase trop longue à la virgule (、) la plus proche du mot."""
    if len(prefix) > MAX_SIDE:
        cuts = [i for i, ch in enumerate(prefix) if ch in "、，," and len(prefix) - i - 1 <= MAX_SIDE]
        prefix = "…" + (prefix[cuts[0] + 1:] if cuts else prefix[-MAX_SIDE:])
    if len(suffix) > MAX_SIDE:
        cut = next((i for i, ch in enumerate(suffix[:MAX_SIDE]) if ch in "、，," and i >= 4), None)
        suffix = (suffix[:cut + 1] if cut is not None else suffix[:MAX_SIDE]) + "…"
    return prefix, suffix


def sentence_parts(block: Block, offset: int, length: int) -> tuple[str, str, str]:
    """Phrase de l'écran autour du mot : (avant, mot, après).

    Coupée aux fins de phrase (。！？), aux puces et numéros de liste, aux renvois 【…】, jamais aux retours à
    la ligne ; le nom du locuteur en tête (« 姉: ») est retiré et une phrase de plus de MAX_SIDE caractères
    d'un côté du mot est raccourcie. Pour une phrase répartie sur plusieurs blocs, passer le bloc élargi par
    layout.sentence_context()."""
    chars = [c.text for c in block.chars]
    breaks = _hard_breaks(block)
    start = offset
    while (start > 0 and start not in breaks and chars[start - 1] not in SENTENCE_END
           and chars[start - 1] != "】" and offset - start < SENTENCE_REACH):
        start -= 1
    while start < offset and chars[start] in CLOSERS:   # « 」 » qui ferme la phrase précédente
        start += 1
    end = offset + length
    while end < len(chars) and end not in breaks and chars[end] != "【" and end - offset < SENTENCE_REACH:
        end += 1
        if chars[end - 1] in SENTENCE_END:
            while end < len(chars) and chars[end] in CLOSERS:
                end += 1
            break
    prefix = "".join(chars[start:offset]).lstrip()
    if prefix[:1] in BULLETS:
        prefix = prefix[1:].lstrip()
    prefix = SPEAKER.sub("", prefix, count=1)
    body = "".join(chars[offset:offset + length])
    suffix = "".join(chars[offset + length:end]).rstrip()
    prefix, suffix = _trim(prefix, suffix)
    return prefix, body, suffix


def build_note(fmt: dict, values: dict, tags: Optional[list[str]] = None, allow_duplicate: bool = False) -> dict:
    fields = {}
    for name, spec in (fmt.get("fields") or {}).items():
        template = spec.get("value", "") if isinstance(spec, dict) else str(spec)
        fields[name] = render(template, values)
    return {"deckName": fmt.get("deck", ""), "modelName": fmt.get("model", ""), "fields": fields,
            "tags": list(tags if tags is not None else DEFAULT_TAGS),
            "options": {"allowDuplicate": allow_duplicate, "duplicateScope": "collection"}}


@dataclass
class AnkiResult:
    status: str        # "added", "duplicate", "present", "absent" ou "error"
    message: str = ""
    deck: str = ""
    source: str = ""          # type de note où le mot a été trouvé (ex. « Genki Decks »)
    forceable: bool = False   # doublon signalé par l'index : un nouvel appui ajoute quand même
    note_ids: list[int] = field(default_factory=list)  # notes Anki qui contiennent déjà le mot (bouton « ouvrir »)


# ---------------------------------------------------------------- mots déjà présents dans Anki
# Types de note qui ne sont pas du vocabulaire (kanji isolés, kana, grammaire) : ignorés par l'index.
SKIP_MODELS = re.compile(r"hiragana|katakana|rtk|primitive|grammar|grammaire|grammary|cloze|\bkana\b|kanji$", re.I)
MAX_WORD_LEN = 16
MAX_FIELD_TEXT = 40     # un champ « mot » est court ; au-delà c'est une définition, une phrase…
_SPLIT = re.compile(r"[、,，/／;；・\n|]|\s{2,}")
# Rôle d'un champ d'après son nom (exclusions d'abord) : lecture, mot, ou rien
_EXCLUDE_FIELD = re.compile(r"sent|example|exemple|phrase|meaning|sens|eng|def|back|verso|note|audio|sound|son\b|"
                            r"pitch|image|img|reverse|focus|production|uid|sort|type|url|png|gif|fran|anglais|gloss",
                            re.I)
_READING_FIELD = re.compile(r"reading|kana|yomi|lecture", re.I)
_WORD_FIELD = re.compile(r"word|mot|expression|front|recto|vocab|kanji|japan|japon|term|headword|target|lemma|"
                         r"furigana", re.I)


def field_role(name: str) -> Optional[str]:
    """« reading », « word » ou None (champ ignoré)."""
    if _EXCLUDE_FIELD.search(name):
        return None
    if _READING_FIELD.search(name):
        return "reading"
    if _WORD_FIELD.search(name):
        return "word"
    return None


def _field_text(value: str) -> str:
    v = re.sub(r"<(rt|rp)>.*?</\1>", "", value or "", flags=re.S)  # furigana <ruby> : on garde la base
    v = html.unescape(re.sub(r"<[^>]+>", " ", v))
    v = re.sub(r"\[sound:[^\]]*\]", "", v)
    return re.sub(r"\s*\[[^\]]*\]", "", v)                        # furigana au format Anki 厳[きび]しい


def field_words(value: str) -> list[str]:
    """Mots japonais d'un champ Anki : sans HTML, sans furigana « 厳[きび]しい », sans parenthèses, listes éclatées."""
    from .textutil import is_japanese
    v = _field_text(value)
    if len(v.strip()) > MAX_FIELD_TEXT:
        return []
    v = re.sub(r"[（(][^）)]*[）)]", "", v)                    # (〜を)運ぶ -> 運ぶ
    words = []
    for part in _SPLIT.split(v):
        w = re.sub(r"[\s　~〜～｛｝{}「」『』]", "", part)
        w = w.strip("。、．.！？!?…・:：")
        w = re.sub(r"^[A-Za-z0-9]+(?=[^A-Za-z0-9])|(?<=[^A-Za-z0-9])[A-Za-z0-9]+$", "", w)  # 〜N, Nの〜
        if 0 < len(w) <= MAX_WORD_LEN and any(is_japanese(c) for c in w) and w not in words:
            words.append(w)
    return words


class KnownWords:
    """Index des mots déjà présents dans la collection Anki, quel que soit le type de note."""

    def __init__(self, anki: "AnkiClient", query: str = "deck:*") -> None:
        self.anki, self.query = anki, query
        self.words: dict[str, str] = {}      # écriture du mot -> type de note où il apparaît
        self.readings: dict[str, str] = {}   # lecture (kana) -> type de note
        self.word_ids: dict[str, list[int]] = {}     # écriture -> notes qui la contiennent
        self.reading_ids: dict[str, list[int]] = {}  # lecture -> notes
        self.notes = 0
        self.loaded = False
        self.last_try = 0.0
        self.last_full = 0.0                 # heure de la dernière relecture complète
        self.seen: set[int] = set()          # notes déjà lues (relecture partielle : seulement les nouvelles)
        self._roles: dict[tuple[str, str], Optional[str]] = {}

    FULL_EVERY_S = 3600.0   # relecture partielle entre deux relectures complètes (notes modifiées ou supprimées)

    def refresh(self) -> int:
        """Relit toute la collection (findNotes + notesInfo) ; renvoie le nombre de mots indexés."""
        import time
        self.last_try = time.monotonic()
        ids = [int(i) for i in self.anki.invoke("findNotes", query=self.query) or []]
        words: dict[str, str] = {}
        readings: dict[str, str] = {}
        word_ids: dict[str, list[int]] = {}
        reading_ids: dict[str, list[int]] = {}
        self._roles = {}
        self._read_notes(ids, words, readings, word_ids, reading_ids)
        self.words, self.readings, self.notes, self.loaded = words, readings, len(ids), True
        self.word_ids, self.reading_ids = word_ids, reading_ids
        self.seen, self.last_full = set(ids), time.monotonic()
        return len(words)

    def update(self) -> int:
        """Relecture partielle : seulement les notes apparues depuis (findNotes, puis notesInfo des nouvelles).
        Anki ne relit plus toute la collection à chaque fois ; une relecture complète reste faite si l'index
        manque ou date de plus d'une heure (notes modifiées ou supprimées entre-temps)."""
        import time
        if not self.loaded or time.monotonic() - self.last_full > self.FULL_EVERY_S:
            return self.refresh()
        self.last_try = time.monotonic()
        ids = [int(i) for i in self.anki.invoke("findNotes", query=self.query) or []]
        new = [i for i in ids if i not in self.seen]
        self._read_notes(new, self.words, self.readings, self.word_ids, self.reading_ids)
        self.seen.update(new)
        self.notes = len(ids)
        return len(self.words)

    def _read_notes(self, ids: list[int], words: dict[str, str], readings: dict[str, str],
                    word_ids: dict[str, list[int]], reading_ids: dict[str, list[int]]) -> None:
        roles = self._roles
        for i in range(0, len(ids), 1000):
            chunk = ids[i:i + 1000]
            for nid, note in zip(chunk, self.anki.invoke("notesInfo", notes=chunk) or []):
                nid = int(note.get("noteId") or nid)
                model = note.get("modelName", "")
                if SKIP_MODELS.search(model):
                    continue
                fields = sorted((note.get("fields") or {}).items(), key=lambda kv: kv[1].get("order", 0))
                chosen = [(n, f) for n, f in fields
                          if roles.setdefault((model, n), field_role(n)) is not None]
                if not chosen and fields:  # aucun nom reconnu : le premier champ (champ de tri habituel)
                    roles[(model, fields[0][0])] = "word"
                    chosen = fields[:1]
                for name, f in chosen:
                    is_reading = roles[(model, name)] == "reading"
                    target, target_ids = (readings, reading_ids) if is_reading else (words, word_ids)
                    for w in field_words(f.get("value", "")):
                        target.setdefault(w, model)
                        _remember(target_ids, w, nid)

    def add(self, word: str, model: str, reading: str = "", note_id: Optional[int] = None) -> None:
        self.words.setdefault(word, model)
        if note_id:
            self.seen.add(note_id)
            _remember(self.word_ids, word, note_id)
        if reading:
            self.readings.setdefault(reading, model)
            if note_id:
                _remember(self.reading_ids, reading, note_id)

    def match(self, term: str, reading: str = "", usually_kana: bool = False) -> Optional[tuple[str, list[int]]]:
        """(type de note, notes) qui contiennent déjà ce mot, ou None. Une lecture seule ne suffit que pour
        un mot écrit en kana ou habituellement écrit en kana (sinon かみ trouverait aussi bien 紙 que 神)."""
        from .textutil import is_kana
        if term in self.words:
            return self.words[term], list(self.word_ids.get(term, []))
        keys = []
        if term and all(is_kana(c) or c == "ー" for c in term):
            keys.append((self.readings, self.reading_ids, term))
        if usually_kana and reading:
            keys += [(self.words, self.word_ids, reading), (self.readings, self.reading_ids, reading)]
        for models, note_ids, key in keys:
            if key in models:
                return models[key], list(note_ids.get(key, []))
        return None

    def find(self, term: str, reading: str = "", usually_kana: bool = False) -> Optional[str]:
        """Type de note qui contient déjà ce mot, ou None (voir `match`)."""
        found = self.match(term, reading, usually_kana)
        return found[0] if found else None


MAX_NOTE_IDS = 20   # notes gardées par mot (le bouton « ouvrir » les montre toutes dans le navigateur d'Anki)


def _remember(index: dict[str, list[int]], key: str, note_id: int) -> None:
    ids = index.setdefault(key, [])
    if note_id not in ids and len(ids) < MAX_NOTE_IDS:
        ids.append(note_id)


def _esc(text: str) -> str:
    """Échappe <, > et & (les apostrophes restent lisibles dans le HTML stocké par Anki)."""
    return html.escape(text, quote=False)


OCR_FORMAT = "ukiyomi"            # notre type de note minimaliste (voir anki_model.py)
FALLBACK_DECK = "Ukiyomi"


# ---------------------------------------------------------------- champs du type de note Ukiyomi
def meaning_html(senses, max_senses: int = 3, max_glosses: int = 3) -> str:
    rows = []
    for s in senses[:max_senses]:
        g = s.glosses[:max_glosses]
        rows.append(_esc("; ".join(g) + ("; …" if len(s.glosses) > max_glosses else "")))
    if not rows:
        return ""
    if len(rows) == 1:
        return rows[0]
    return "<ol>" + "".join(f"<li>{r}</li>" for r in rows) + "</ol>"


def second_text(senses, limit: int = 3) -> str:
    out: list[str] = []
    for s in senses:
        for g in s.glosses:
            if g not in out:
                out.append(g)
    return " · ".join(out[:limit])


def kanji_html(kanji: list[dict], max_meanings: int = 3) -> str:
    """Une tuile par kanji : caractère, sens (KANJIDIC), lectures on / kun."""
    tiles = []
    for k in kanji:
        ch = k.get("character", "")
        meanings = ", ".join((k.get("definitions") or [])[:max_meanings])
        kun = [r for r in (k.get("kunyomi") or []) if not r.startswith("-") and not r.endswith("-")]
        readings = " · ".join(dict.fromkeys((k.get("onyomi") or [])[:2] + kun[:2]))
        tiles.append(f"<div class='k'><div class='kc'>{_esc(ch)}</div>"
                     f"<div class='km'>{_esc(meanings)}</div>"
                     + (f"<div class='kr'>{_esc(readings)}</div>" if readings else "") + "</div>")
    return "".join(tiles)


def ocr_fields(entry: dict, furigana: str, sentence: tuple[str, str, str], kanji: list[dict],
               jlpt_level: Optional[int], dictionaries: tuple[str, str] = ("", "")) -> dict[str, str]:
    """Champs d'une note Ukiyomi à partir de l'entrée Yomitan affichée et de la phrase lue à l'écran.
    `dictionaries` : (principal, secours) choisis dans les réglages, comme sur la fiche."""
    from .card import first_example, split_dictionaries
    from .yomitan import frequency_rank
    hw = (entry.get("headwords") or [{}])[0]
    term, reading = hw.get("term", ""), hw.get("reading", "")
    main, backup = split_dictionaries(entry, *dictionaries)
    if not main:
        main, backup = backup, []
    prefix, body, suffix = sentence
    ex = first_example(main)
    rank, freq_dict = frequency_rank(entry)
    # tout texte venu d'un dictionnaire importé ou de l'écran est échappé : Anki affiche les champs en HTML
    return {
        "Word": _esc(term),
        "Reading": _esc(reading) if reading != term else "",
        "Furigana": furigana or _esc(term),
        "Meaning": meaning_html(main),
        "Meaning2": _esc(second_text(backup)),
        "Sentence": (_esc(prefix) + f"<b>{_esc(body)}</b>" + _esc(suffix)) if body else "",
        "Example": (f"<div class='ex-jp'>{ex.jp_html}</div>"
                    + (f"<div class='ex-en'>{_esc(ex.en)}</div>" if ex.en else "")) if ex else "",
        "Kanji": kanji_html(kanji),
        "JLPT": f"JLPT N{jlpt_level}" if jlpt_level else "",
        "Frequency": _esc(f"{freq_dict} {rank}") if rank else "",
        "Info": "usually kana" if main and main[0].usually_kana and reading != term else "",
    }


class AnkiAdder:
    """Construit et ajoute la carte du mot affiché : type de note Ukiyomi (par défaut) ou modèle de Yomitan."""

    def __init__(self, yomitan: YomitanClient, anki: Optional[AnkiClient] = None,
                 format_name: str = OCR_FORMAT, deck: str = "", known_query: str = "deck:*") -> None:
        self.yomitan = yomitan
        self.anki = anki or AnkiClient()
        self.format_name = format_name
        self.deck = deck
        self.dictionaries: tuple[str, str] = ("", "")   # dictionnaires de la fiche (réglages)
        self.known = KnownWords(self.anki, known_query)
        self._formats: Optional[list[dict]] = None
        self._model_ready = False
        self._decks_ready: set[str] = set()
        self.second_field = "Meaning2"   # champ de la seconde langue du type de note (ancien nom : MeaningFR)
        self._model_names: Optional[tuple[float, list[str]]] = None   # (heure, types de note d'Anki)
        from .anki_model import MODEL_NAME
        self.model_name = MODEL_NAME  # nom du type de note dans Anki (ancien nom tant qu'il n'est pas renommé)
        self._audio = False           # prononciation (JapanesePod101) dans le champ Audio de la note Ukiyomi
        self._audio_refused = False   # Anki n'a pas ajouté le champ Audio (question refusée) : pas de nouvel essai
        self.has_audio_field = False
        # message pour l'utilisateur pendant un ajout (appelé depuis le fil d'Anki) : Anki pose une question…
        self.notice: Optional[Callable[[str], None]] = None

    @property
    def audio(self) -> bool:
        return self._audio

    @audio.setter
    def audio(self, on: bool) -> None:
        if on and not self._audio:
            self._model_ready = False        # le champ Audio sera ajouté (ou vérifié) au prochain ajout
            self._audio_refused = False
        self._audio = bool(on)

    MODEL_NAMES_TTL = 300.0   # liste des types de note gardée 5 min (sinon redemandée à chaque mot survolé)

    def _find_model(self, names: Optional[list[str]] = None, cached: bool = False) -> list[str]:
        """Met à jour self.model_name d'après les types de note d'Anki ; renvoie leur liste. Avec `cached`, la
        liste lue il y a moins de 5 minutes sert encore."""
        import time
        from .anki_model import model_name
        if names is None and cached and self._model_names is not None \
                and time.monotonic() - self._model_names[0] < self.MODEL_NAMES_TTL:
            names = self._model_names[1]
        elif names is None:
            names = list(self.anki.invoke("modelNames") or [])
            self._model_names = (time.monotonic(), names)
        self.model_name = model_name(names)
        return list(names)

    # -------------------------------------------------------- mots déjà présents (tous types de note)
    def refresh_known(self, force: bool = False, partial: bool = False) -> Optional[int]:
        """(Re)construit l'index des mots connus ; sans `force`, seulement s'il manque (nouvel essai après 60 s).
        `partial` : seulement les notes apparues depuis la dernière lecture (voir KnownWords.update)."""
        import time
        if not force and (self.known.loaded or time.monotonic() - self.known.last_try < 60):
            return None
        try:
            return self.known.update() if partial else self.known.refresh()
        except Exception:  # noqa: BLE001 — Anki fermé, réponse inattendue… : l'index reste facultatif
            return None

    @staticmethod
    def word_of(entries: Optional[list[dict]]) -> tuple[str, str, bool]:
        """(mot, lecture, habituellement en kana) de la première entrée Yomitan."""
        if not entries:
            return "", "", False
        from .card import split_dictionaries
        hw = (entries[0].get("headwords") or [{}])[0]
        main, _ = split_dictionaries(entries[0])
        return hw.get("term", ""), hw.get("reading", ""), bool(main and main[0].usually_kana)

    def known_match(self, term: str, reading: str = "", usually_kana: bool = False) -> Optional[tuple[str, list[int]]]:
        """(type de note, notes) si le mot est déjà dans les paquets surveillés (réglage « mots déjà connus »)."""
        self.refresh_known()
        return self.known.match(term, reading, usually_kana) if self.known.loaded and term else None

    @property
    def duplicate_deck(self) -> Optional[str]:
        """Paquet où chercher les doublons : celui des mots déjà connus s'il n'y en a qu'un (sinon la collection)."""
        return scope_deck(self.known.query)

    def note_options(self) -> dict:
        """Options d'ajout : pas de doublon, cherché dans le même paquet que les mots déjà connus."""
        deck = self.duplicate_deck
        if not deck:
            return {"allowDuplicate": False, "duplicateScope": "collection"}
        return {"allowDuplicate": False, "duplicateScope": "deck",
                "duplicateScopeOptions": {"deckName": deck, "checkChildren": True, "checkAllModels": False}}

    def find_note_ids(self, model: str, field_name: str, value: str) -> list[int]:
        """Notes d'un type donné dont un champ vaut exactement `value` (pour le bouton « ouvrir dans Anki »)."""
        if not value or not field_name:
            return []
        query = f'"note:{search_text(model)}" "{search_text(field_name)}:{search_text(value)}"'
        if self.duplicate_deck:
            query += f' "deck:{search_text(self.duplicate_deck)}"'
        try:
            return [int(i) for i in (self.anki.invoke("findNotes", query=query) or [])][:MAX_NOTE_IDS]
        except Exception:  # noqa: BLE001 — Anki fermé, faux client des tests… : pas de bouton, rien de plus
            return []

    def open_in_anki(self, note_ids: list[int]) -> int:
        """Montre ces notes dans le navigateur d'Anki ; renvoie le nombre de cartes trouvées (0 : note supprimée)."""
        return self.anki.browse(note_ids)

    @property
    def own_model(self) -> bool:
        """Type de note Ukiyomi : choisi dans les réglages, ou toujours avec le dictionnaire intégré (les
        modèles de carte de Yomitan n'existent pas sans Yomitan)."""
        return self.format_name == OCR_FORMAT or bool(getattr(self.yomitan, "builtin", False))

    def forget_formats(self) -> None:
        """Source du dictionnaire changée : modèles de carte à relire."""
        self._formats = None

    def formats(self, refresh: bool = False) -> list[dict]:
        if self._formats is None or refresh:
            self._formats = [f for f in self.yomitan.anki_card_formats() if f.get("type", "term") == "term"]
        return self._formats

    def current_format(self) -> dict:
        fmts = self.formats()
        if not fmts:
            raise AnkiError(tr("No Anki card model is set up in Yomitan."))
        return next((f for f in fmts if f.get("name") == self.format_name), fmts[0])

    def target_deck(self) -> str:
        if self.deck:
            return self.deck
        try:
            return self.current_format().get("deck") or FALLBACK_DECK
        except (AnkiError, YomitanError):
            return FALLBACK_DECK

    def _ocr_note(self, fields: dict[str, str]) -> dict:
        from .anki_model import SECOND_FIELD
        if self.second_field != SECOND_FIELD and SECOND_FIELD in fields:   # ancien nom « MeaningFR »
            fields = {(self.second_field if k == SECOND_FIELD else k): v for k, v in fields.items()}
        return {"deckName": self.target_deck(), "modelName": self.model_name, "fields": fields,
                "tags": list(DEFAULT_TAGS), "options": self.note_options()}

    def ensure_model(self) -> None:
        if not self._model_ready:
            from .anki_model import AUDIO_FIELD, ensure_model, second_field
            self._find_model()
            audio = self.audio and not self._audio_refused
            try:
                ensure_model(self.anki, self.model_name, audio=audio, before_audio_field=self._before_audio_field)
            except AnkiError as e:
                if not audio:
                    raise
                # question d'Anki refusée ou restée sans réponse : la note reste telle quelle, sans audio
                log.warning("champ Audio non ajouté au type de note : %s", e)
                self._audio_refused = True
                self._tell(tr("Anki did not add the Audio field to the Ukiyomi note type: cards are added without "
                              "audio. Turn the audio option off and on again to retry."))
                ensure_model(self.anki, self.model_name)
            have = self.anki.invoke("modelFieldNames", modelName=self.model_name) or []
            self.second_field = second_field(have)
            self.has_audio_field = AUDIO_FIELD in have
            self._model_names = None   # le type de note vient peut-être d'être créé : liste à relire
            self._model_ready = True

    def _tell(self, text: str) -> None:
        if self.notice is not None:
            try:
                self.notice(text)
            except Exception:  # noqa: BLE001 — un message manqué n'empêche pas l'ajout
                pass

    def _before_audio_field(self) -> None:
        self._tell(tr("For the audio, Ukiyomi adds an Audio field to the Ukiyomi note type. Anki may ask you to "
                      "confirm it (a full sync follows): answer in the Anki window."))

    def add_word_audio(self, fields: dict[str, str]) -> None:
        """Prononciation du mot (JapanesePod101) dans le champ Audio, si le type de note l'a ; rien si le mot n'a pas
        d'enregistrement ou si Internet ne répond pas."""
        if not (self.audio and self.has_audio_field):
            return
        from .anki_model import AUDIO_FIELD
        from .audio import media_filename, word_audio
        term = fields.get("Word", "")
        reading = fields.get("Reading", "") or term
        data = word_audio(term, reading)[1]   # déjà écouté avec ▶ : pas de second téléchargement
        if data is None:
            return
        name = media_filename(term, reading)
        self.anki.store_media(name, base64.b64encode(data).decode("ascii"))
        fields[AUDIO_FIELD] = f"[sound:{name}]"

    def probe(self, term: str, reading: str, usually_kana: bool = False) -> AnkiResult:
        """Le mot est-il déjà dans Anki ? D'abord l'index de toute la collection (tous types de note),
        puis le contrôle de doublon d'Anki sur le premier champ du type de note utilisé."""
        found = self.known_match(term, reading, usually_kana)
        if found:
            return AnkiResult("present", source=found[0], note_ids=found[1])
        if self.own_model:
            try:
                if self.model_name not in self._find_model(cached=True):
                    return AnkiResult("absent")
                if self.anki.can_add(self._ocr_note({"Word": term})):
                    return AnkiResult("absent")
                return AnkiResult("present", deck=self.target_deck(),
                                  note_ids=self.find_note_ids(self.model_name, "Word", term))
            except (AnkiError, YomitanError) as e:
                return AnkiResult("error", str(e))
        try:
            fmt = self.current_format()
            fields = fmt.get("fields") or {}
            first = next(iter(fields.values()), "")
            template = first.get("value", "") if isinstance(first, dict) else str(first)
            if set(MARKER.findall(template)) - {"expression", "reading"}:
                return AnkiResult("absent")  # premier champ trop complexe pour un contrôle rapide
            values = {"expression": term, "reading": reading}
            note = build_note({**fmt, "fields": {k: (template if i == 0 else "") for i, k in enumerate(fields)}}, values)
            note["options"] = self.note_options()
            if self.anki.can_add(note):
                return AnkiResult("absent")
            return AnkiResult("present", deck=fmt.get("deck", ""), note_ids=self._first_field_ids(note))
        except (AnkiError, YomitanError) as e:
            return AnkiResult("error", str(e))

    def _first_field_ids(self, note: dict) -> list[int]:
        """Notes qui ont déjà le même premier champ que `note` (le doublon qu'Anki a refusé)."""
        name, value = next(iter((note.get("fields") or {}).items()), ("", ""))
        return self.find_note_ids(note.get("modelName", ""), name, value)

    def add(self, lookup_text: str, block: Block, offset: int, length: int,
            entries: Optional[list[dict]] = None, force: bool = False) -> AnkiResult:
        """Ajoute la carte. Sans `force`, refuse un mot déjà présent dans la collection (résultat « duplicate »
        avec forceable=True : un second appel avec force=True l'ajoute quand même)."""
        term, reading, uk = self.word_of(entries)
        if not force:
            found = self.known_match(term, reading, uk)
            if found:
                return AnkiResult("duplicate", source=found[0], forceable=True, note_ids=found[1])
        result = (self._add_own(lookup_text, block, offset, length, entries) if self.own_model
                  else self._add_yomitan(lookup_text, block, offset, length))
        if result.status == "added" and term:
            self.known.add(term, self.model_name if self.own_model else self.format_name, reading,
                           result.note_ids[0] if result.note_ids else None)
        return result

    def _add_yomitan(self, lookup_text: str, block: Block, offset: int, length: int) -> AnkiResult:
        try:
            fmt = self.current_format()
            markers = markers_in(fmt.get("fields") or {})
            asked = [m for m in markers if m not in SENTENCE_MARKERS]
            media = any(m == "audio" or m.startswith("dictionary-media") for m in asked)
            res = self.yomitan.anki_fields(lookup_text, asked, include_media=media) if asked else {"fields": [{}]}
            values = dict((res.get("fields") or [{}])[0])
            prefix, body, suffix = sentence_parts(block, offset, length)
            # texte lu à l'écran, échappé comme Yomitan le fait pour ses propres marqueurs
            values.update({"cloze-prefix": _esc(prefix), "cloze-body": _esc(body), "cloze-suffix": _esc(suffix),
                           "sentence": _esc(prefix + body + suffix)})
            for m in (res.get("audioMedia") or []) + (res.get("dictionaryMedia") or []):
                if m.get("ankiFilename") and m.get("content"):
                    self.anki.store_media(m["ankiFilename"], m["content"])
            note = build_note(fmt, values)
            note["options"] = self.note_options()
            if not self.anki.can_add(note):
                return AnkiResult("duplicate", deck=fmt.get("deck", ""), note_ids=self._first_field_ids(note))
            nid = self.anki.add_note(note)
            return AnkiResult("added", deck=fmt.get("deck", ""), note_ids=[nid] if nid else [])
        except (AnkiError, YomitanError) as e:
            return AnkiResult("error", str(e))

    def build_own_fields(self, lookup_text: str, block: Block, offset: int, length: int,
                         entries: Optional[list[dict]] = None) -> dict[str, str]:
        from .jlpt import default_index
        from .textutil import is_kanji
        entries = entries or self.yomitan.term_entries(lookup_text)
        if not entries:
            raise AnkiError(tr("The built-in dictionary does not find this word.")
                            if getattr(self.yomitan, "builtin", False) else tr("Yomitan does not find this word."))
        entry = entries[0]
        res = self.yomitan.anki_fields(lookup_text, ["furigana"])
        furigana = ((res.get("fields") or [{}])[0]).get("furigana", "")
        term = ((entry.get("headwords") or [{}])[0]).get("term", "")
        kanji = []
        for ch in dict.fromkeys(c for c in term if is_kanji(c)):
            found = self.yomitan.kanji_entries(ch)
            if found:
                kanji.append(found[0])
        return ocr_fields(entry, furigana, sentence_parts(block, offset, length), kanji,
                          default_index().entry_level(entry), self.dictionaries)

    def _add_own(self, lookup_text: str, block: Block, offset: int, length: int,
                 entries: Optional[list[dict]]) -> AnkiResult:
        try:
            self.ensure_model()
            note = self._ocr_note(self.build_own_fields(lookup_text, block, offset, length, entries))
            if note["deckName"] not in self._decks_ready:   # paquet « Ukiyomi » d'un nouvel utilisateur : créé
                self.anki.invoke("createDeck", deck=note["deckName"])   # (sans effet s'il existe déjà)
                self._decks_ready.add(note["deckName"])
            if not self.anki.can_add(note):
                return AnkiResult("duplicate", deck=note["deckName"], note_ids=self._first_field_ids(note))
            self.add_word_audio(note["fields"])   # seulement pour une carte qui va vraiment être ajoutée
            nid = self.anki.add_note(note)
            return AnkiResult("added", deck=note["deckName"], note_ids=[nid] if nid else [])
        except (AnkiError, YomitanError) as e:
            return AnkiResult("error", str(e))
