"""Adding Anki cards (through AnkiConnect), with the card formats set up in Yomitan.

Yomitan fills in the word's markers ({expression}, {furigana}, {glossary}…); the sentence comes from the screen
({sentence}, {cloze-prefix}, {cloze-body}, {cloze-suffix}), since Yomitan does not see the text read by OCR.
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
SENTENCE_END = set("。！？!?")   # a line break never ends the sentence
CLOSERS = set("」』）)】〕")
MAX_SIDE = 50                  # characters kept at most on each side of the word
SENTENCE_REACH = MAX_SIDE + 10  # read a little further: start of a sentence (bullet, "姉: ") and "…" if it goes on
DEFAULT_TAGS = ["ukiyomi"]

log = logging.getLogger(__name__)


class AnkiError(RuntimeError):
    pass


class AnkiClient:
    def __init__(self, url: str = ANKI_URL, timeout: float = 5.0) -> None:
        self.url, self.timeout = url, timeout

    def listening(self) -> bool:
        """True if AnkiConnect is listening (Anki open), without waiting when Anki is closed."""
        return listening(self.url)

    def connected(self) -> bool:
        if not self.listening():
            return False
        try:
            version = self.invoke_slow("version", 0.75)
            return type(version) is int and version >= 6
        except AnkiError:
            return False

    def invoke(self, action: str, **params):
        return self.invoke_slow(action, self.timeout, **params)

    def invoke_slow(self, action: str, timeout: float, **params):
        """Like invoke(), with another timeout: for an action where Anki may ask the user a question."""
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
        except ValueError as e:   # truncated answer, or not JSON
            raise AnkiError(tr("Anki: {error}").format(error=e)) from e
        if not isinstance(reply, dict):
            raise AnkiError(tr("Anki: {error}").format(error=reply))
        if reply.get("error"):
            raise AnkiError(tr("Anki: {error}").format(error=reply["error"]))
        return reply.get("result")

    def can_add(self, note: dict) -> bool:
        """True if the note can be added, False if it is a duplicate; AnkiError for any other reason
        (deck not found, unknown note type…), which must not pass for a duplicate."""
        try:
            detail = (self.invoke("canAddNotesWithErrorDetail", notes=[note]) or [{}])[0]
        except AnkiError as e:
            if "unsupported" not in str(e).lower():
                raise
            return bool((self.invoke("canAddNotes", notes=[note]) or [False])[0])  # older AnkiConnect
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
        """Opens Anki's browser on these notes and selects the first card; returns the number of cards."""
        cards = self.invoke("guiBrowse", query="nid:" + ",".join(str(int(i)) for i in note_ids)) or []
        if cards:
            try:
                self.invoke("guiSelectCard", card=cards[0])
            except AnkiError:
                pass  # old AnkiConnect version: the search is enough
        return len(cards)


def search_text(text: str) -> str:
    """Escapes a text for a quoted Anki search."""
    return re.sub(r'([\\"*_])', r"\\\1", text)


_ONE_DECK = [re.compile(r'^\s*deck:([^\s"*()]+)\s*$'),      # deck:Japanese::Vocab
             re.compile(r'^\s*"deck:([^"*]+)"\s*$'),         # "deck:Japanese::Workbook 文法"
             re.compile(r'^\s*deck:"([^"*]+)"\s*$')]         # deck:"Japanese::Workbook 文法"


def scope_deck(query: str) -> Optional[str]:
    """Single deck of a "deck:Japanese::Vocab" search (subdecks included); None for the whole
    collection ("deck:*") or a more complex search."""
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
    """Line starts that begin a new item (bullet, number "1."): never in the same sentence."""
    breaks = set()
    for start in block.line_starts:
        head = "".join(c.text for c in block.chars[start:start + 3])
        if head[:1] in BULLETS or re.match(r"^\d{1,2}[.．)]", head):
            breaks.add(start)
    return breaks


def _trim(prefix: str, suffix: str) -> tuple[str, str]:
    """Shortens a sentence that is too long at the comma (、) closest to the word."""
    if len(prefix) > MAX_SIDE:
        cuts = [i for i, ch in enumerate(prefix) if ch in "、，," and len(prefix) - i - 1 <= MAX_SIDE]
        prefix = "…" + (prefix[cuts[0] + 1:] if cuts else prefix[-MAX_SIDE:])
    if len(suffix) > MAX_SIDE:
        cut = next((i for i, ch in enumerate(suffix[:MAX_SIDE]) if ch in "、，," and i >= 4), None)
        suffix = (suffix[:cut + 1] if cut is not None else suffix[:MAX_SIDE]) + "…"
    return prefix, suffix


def sentence_parts(block: Block, offset: int, length: int) -> tuple[str, str, str]:
    """Sentence of the screen around the word: (before, word, after).

    Cut at sentence ends (。！？), list bullets and numbers, references 【…】, never at line breaks; the speaker's
    name at the start ("姉: ") is removed, and a sentence longer than MAX_SIDE characters on one side of the word
    is shortened. For a sentence spread over several blocks, pass the enlarged block from
    layout.sentence_context()."""
    chars = [c.text for c in block.chars]
    breaks = _hard_breaks(block)
    start = offset
    while (start > 0 and start not in breaks and chars[start - 1] not in SENTENCE_END
           and chars[start - 1] != "】" and offset - start < SENTENCE_REACH):
        start -= 1
    while start < offset and chars[start] in CLOSERS:   # "」" closing the previous sentence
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
    status: str        # "added", "duplicate", "present", "absent" or "error"
    message: str = ""
    deck: str = ""
    source: str = ""          # note type where the word was found (e.g. "Genki Decks")
    forceable: bool = False   # duplicate reported by the index: pressing again adds it anyway
    note_ids: list[int] = field(default_factory=list)  # Anki notes that already contain the word ("open" button)


# ---------------------------------------------------------------- words already in Anki
# Note types that are not vocabulary (single kanji, kana, grammar): ignored by the index.
SKIP_MODELS = re.compile(r"hiragana|katakana|rtk|primitive|grammar|grammaire|grammary|cloze|\bkana\b|kanji$", re.I)
MAX_WORD_LEN = 16
MAX_FIELD_TEXT = 40     # a "word" field is short; longer, it is a definition, a sentence…
_SPLIT = re.compile(r"[、,，/／;；・\n|]|\s{2,}")
# Role of a field from its name (exclusions first): reading, word, or nothing
_EXCLUDE_FIELD = re.compile(r"sent|example|exemple|phrase|meaning|sens|eng|def|back|verso|note|audio|sound|son\b|"
                            r"pitch|image|img|reverse|focus|production|uid|sort|type|url|png|gif|fran|anglais|gloss",
                            re.I)
_READING_FIELD = re.compile(r"reading|kana|yomi|lecture", re.I)
_WORD_FIELD = re.compile(r"word|mot|expression|front|recto|vocab|kanji|japan|japon|term|headword|target|lemma|"
                         r"furigana", re.I)


def field_role(name: str) -> Optional[str]:
    """"reading", "word" or None (field ignored)."""
    if _EXCLUDE_FIELD.search(name):
        return None
    if _READING_FIELD.search(name):
        return "reading"
    if _WORD_FIELD.search(name):
        return "word"
    return None


def _field_text(value: str) -> str:
    v = re.sub(r"<(rt|rp)>.*?</\1>", "", value or "", flags=re.S)  # <ruby> furigana: keep the base
    v = html.unescape(re.sub(r"<[^>]+>", " ", v))
    v = re.sub(r"\[sound:[^\]]*\]", "", v)
    return re.sub(r"\s*\[[^\]]*\]", "", v)                        # furigana in Anki's format 厳[きび]しい


def field_words(value: str) -> list[str]:
    """Japanese words of an Anki field: no HTML, no "厳[きび]しい" furigana, no parentheses, lists split."""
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
    """Index of the words already in the Anki collection, whatever the note type."""

    def __init__(self, anki: "AnkiClient", query: str = "deck:*") -> None:
        self.anki, self.query = anki, query
        self.words: dict[str, str] = {}      # written form -> note type it appears in
        self.readings: dict[str, str] = {}   # reading (kana) -> note type
        self.word_ids: dict[str, list[int]] = {}     # written form -> notes that contain it
        self.reading_ids: dict[str, list[int]] = {}  # reading -> notes
        self.notes = 0
        self.loaded = False
        self.last_try = 0.0
        self.last_full = 0.0                 # time of the last full read
        self.seen: set[int] = set()          # notes already read (partial read: only the new ones)
        self._roles: dict[tuple[str, str], Optional[str]] = {}

    FULL_EVERY_S = 3600.0   # partial read between two full reads (changed or deleted notes)

    def refresh(self) -> int:
        """Reads the whole collection (findNotes + notesInfo); returns the number of indexed words."""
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
        """Partial read: only the notes added since (findNotes, then notesInfo of the new ones).
        Anki no longer reads the whole collection every time; a full read is still done if the index
        is missing or older than an hour (notes changed or deleted in the meantime)."""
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
                if not chosen and fields:  # no known name: the first field (the usual sort field)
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
        """(note type, notes) that already contain this word, or None. A reading alone is enough only for
        a word written in kana or usually written in kana (otherwise かみ would match 紙 as well as 神)."""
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
        """Note type that already contains this word, or None (see `match`)."""
        found = self.match(term, reading, usually_kana)
        return found[0] if found else None


MAX_NOTE_IDS = 20   # notes kept per word (the "open" button shows them all in Anki's browser)


def _remember(index: dict[str, list[int]], key: str, note_id: int) -> None:
    ids = index.setdefault(key, [])
    if note_id not in ids and len(ids) < MAX_NOTE_IDS:
        ids.append(note_id)


def _esc(text: str) -> str:
    """Escapes <, > and & (apostrophes stay readable in the HTML Anki stores)."""
    return html.escape(text, quote=False)


OCR_FORMAT = "ukiyomi"            # our minimal note type (see anki_model.py)
FALLBACK_DECK = "Ukiyomi"


# ---------------------------------------------------------------- fields of the Ukiyomi note type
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
    """One tile per kanji: character, meanings (KANJIDIC), on / kun readings."""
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
    """Fields of an Ukiyomi note from the Yomitan entry shown and the sentence read on screen.
    `dictionaries`: (main, backup) chosen in the settings, as on the card."""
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
    # all text from an imported dictionary or from the screen is escaped: Anki shows fields as HTML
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
    """Builds and adds the card of the word shown: Ukiyomi note type (default) or a Yomitan card format."""

    def __init__(self, yomitan: YomitanClient, anki: Optional[AnkiClient] = None,
                 format_name: str = OCR_FORMAT, deck: str = "", known_query: str = "deck:*") -> None:
        self.yomitan = yomitan
        self.anki = anki or AnkiClient()
        self.format_name = format_name
        self.deck = deck
        self.dictionaries: tuple[str, str] = ("", "")   # card dictionaries (settings)
        self.known = KnownWords(self.anki, known_query)
        self._formats: Optional[list[dict]] = None
        self._model_ready = False
        self._decks_ready: set[str] = set()
        self.second_field = "Meaning2"   # second-language field of the note type (old name: MeaningFR)
        self._model_names: Optional[tuple[float, list[str]]] = None   # (time, Anki note types)
        from .anki_model import MODEL_NAME
        self.model_name = MODEL_NAME  # name of the note type in Anki (the old name until it is renamed)
        self._audio = False           # pronunciation (JapanesePod101) in the Audio field of the Ukiyomi note
        self._audio_refused = False   # Anki did not add the Audio field (question declined): no new attempt
        self.has_audio_field = False
        # message for the user during an addition (called from Anki's thread): Anki asks a question…
        self.notice: Optional[Callable[[str], None]] = None

    @property
    def audio(self) -> bool:
        return self._audio

    @audio.setter
    def audio(self, on: bool) -> None:
        if on and not self._audio:
            self._model_ready = False        # the Audio field will be added (or checked) at the next addition
            self._audio_refused = False
        self._audio = bool(on)

    MODEL_NAMES_TTL = 300.0   # list of note types kept 5 min (otherwise asked again for each hovered word)

    def _find_model(self, names: Optional[list[str]] = None, cached: bool = False) -> list[str]:
        """Updates self.model_name from Anki's note types; returns their list. With `cached`, the
        list read less than 5 minutes ago is reused."""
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

    # -------------------------------------------------------- words already there (any note type)
    def refresh_known(self, force: bool = False, partial: bool = False) -> Optional[int]:
        """(Re)builds the index of known words; without `force`, only if it is missing (new attempt after 60 s).
        `partial`: only the notes added since the last read (see KnownWords.update)."""
        import time
        if not force and (self.known.loaded or time.monotonic() - self.known.last_try < 60):
            return None
        try:
            return self.known.update() if partial else self.known.refresh()
        except Exception:  # noqa: BLE001 — Anki closed, unexpected answer…: the index stays optional
            return None

    @staticmethod
    def word_of(entries: Optional[list[dict]]) -> tuple[str, str, bool]:
        """(word, reading, usually in kana) of the first Yomitan entry."""
        if not entries:
            return "", "", False
        from .card import split_dictionaries
        hw = (entries[0].get("headwords") or [{}])[0]
        main, _ = split_dictionaries(entries[0])
        return hw.get("term", ""), hw.get("reading", ""), bool(main and main[0].usually_kana)

    def known_match(self, term: str, reading: str = "", usually_kana: bool = False) -> Optional[tuple[str, list[int]]]:
        """(note type, notes) if the word is already in the watched decks ("already known words" setting)."""
        self.refresh_known()
        return self.known.match(term, reading, usually_kana) if self.known.loaded and term else None

    @property
    def duplicate_deck(self) -> Optional[str]:
        """Deck to search for duplicates: the one of the known words if there is only one (otherwise the collection)."""
        return scope_deck(self.known.query)

    def note_options(self) -> dict:
        """Adding options: no duplicate, searched in the same deck as the known words."""
        deck = self.duplicate_deck
        if not deck:
            return {"allowDuplicate": False, "duplicateScope": "collection"}
        return {"allowDuplicate": False, "duplicateScope": "deck",
                "duplicateScopeOptions": {"deckName": deck, "checkChildren": True, "checkAllModels": False}}

    def find_note_ids(self, model: str, field_name: str, value: str) -> list[int]:
        """Notes of a given type with a field equal to `value` (for the "open in Anki" button)."""
        if not value or not field_name:
            return []
        query = f'"note:{search_text(model)}" "{search_text(field_name)}:{search_text(value)}"'
        if self.duplicate_deck:
            query += f' "deck:{search_text(self.duplicate_deck)}"'
        try:
            return [int(i) for i in (self.anki.invoke("findNotes", query=query) or [])][:MAX_NOTE_IDS]
        except Exception:  # noqa: BLE001 — Anki closed, fake test client…: no button, nothing more
            return []

    def open_in_anki(self, note_ids: list[int]) -> int:
        """Shows these notes in Anki's browser; returns the number of cards found (0: note deleted)."""
        return self.anki.browse(note_ids)

    @property
    def own_model(self) -> bool:
        """Ukiyomi note type: chosen in the settings, or always with the built-in dictionary (Yomitan's
        card formats do not exist without Yomitan)."""
        return self.format_name == OCR_FORMAT or bool(getattr(self.yomitan, "builtin", False))

    def forget_formats(self) -> None:
        """Dictionary source changed: card formats to read again."""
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
        if self.second_field != SECOND_FIELD and SECOND_FIELD in fields:   # old name "MeaningFR"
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
                # Anki's question declined or left unanswered: the note stays as it is, without audio
                log.warning("Audio field not added to the note type: %s", e)
                self._audio_refused = True
                self._tell(tr("Anki did not add the Audio field to the Ukiyomi note type: cards are added without "
                              "audio. Turn the audio option off and on again to retry."))
                ensure_model(self.anki, self.model_name)
            have = self.anki.invoke("modelFieldNames", modelName=self.model_name) or []
            self.second_field = second_field(have)
            self.has_audio_field = AUDIO_FIELD in have
            self._model_names = None   # the note type may have just been created: list to read again
            self._model_ready = True

    def _tell(self, text: str) -> None:
        if self.notice is not None:
            try:
                self.notice(text)
            except Exception:  # noqa: BLE001 — a missed message does not prevent the add
                pass

    def _before_audio_field(self) -> None:
        self._tell(tr("For the audio, Ukiyomi adds an Audio field to the Ukiyomi note type. Anki may ask you to "
                      "confirm it (a full sync follows): answer in the Anki window."))

    def add_word_audio(self, fields: dict[str, str]) -> None:
        """Pronunciation of the word (JapanesePod101) in the Audio field, if the note type has it; nothing if the word has
        no recording or if the internet does not answer."""
        if not (self.audio and self.has_audio_field):
            return
        from .anki_model import AUDIO_FIELD
        from .audio import media_filename, word_audio
        term = fields.get("Word", "")
        reading = fields.get("Reading", "") or term
        data = word_audio(term, reading)[1]   # already heard with ▶: no second download
        if data is None:
            return
        name = media_filename(term, reading)
        self.anki.store_media(name, base64.b64encode(data).decode("ascii"))
        fields[AUDIO_FIELD] = f"[sound:{name}]"

    def probe(self, term: str, reading: str, usually_kana: bool = False) -> AnkiResult:
        """Is the word already in Anki? First the index of the whole collection (all note types),
        then Anki's duplicate check on the first field of the note type used."""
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
                return AnkiResult("absent")  # first field too complex for a quick check
            values = {"expression": term, "reading": reading}
            note = build_note({**fmt, "fields": {k: (template if i == 0 else "") for i, k in enumerate(fields)}}, values)
            note["options"] = self.note_options()
            if self.anki.can_add(note):
                return AnkiResult("absent")
            return AnkiResult("present", deck=fmt.get("deck", ""), note_ids=self._first_field_ids(note))
        except (AnkiError, YomitanError) as e:
            return AnkiResult("error", str(e))

    def _first_field_ids(self, note: dict) -> list[int]:
        """Notes that already have the same first field as `note` (the duplicate Anki refused)."""
        name, value = next(iter((note.get("fields") or {}).items()), ("", ""))
        return self.find_note_ids(note.get("modelName", ""), name, value)

    def add(self, lookup_text: str, block: Block, offset: int, length: int,
            entries: Optional[list[dict]] = None, force: bool = False) -> AnkiResult:
        """Adds the card. Without `force`, refuses a word already in the collection (result "duplicate"
        with forceable=True: a second call with force=True adds it anyway)."""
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
            # text read on screen, escaped as Yomitan does for its own markers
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
            if note["deckName"] not in self._decks_ready:   # "Ukiyomi" deck of a new user: created
                self.anki.invoke("createDeck", deck=note["deckName"])   # (no effect if it already exists)
                self._decks_ready.add(note["deckName"])
            if not self.anki.can_add(note):
                return AnkiResult("duplicate", deck=note["deckName"], note_ids=self._first_field_ids(note))
            self.add_word_audio(note["fields"])   # only for a card that will really be added
            nid = self.anki.add_note(note)
            return AnkiResult("added", deck=note["deckName"], note_ids=[nid] if nid else [])
        except (AnkiError, YomitanError) as e:
            return AnkiResult("error", str(e))
