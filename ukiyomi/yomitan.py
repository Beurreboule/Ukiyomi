"""Client minimal de l'API locale de Yomitan (composant yomitan-api, port 19633)."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional

from .i18n import tr

DEFAULT_URL = "http://127.0.0.1:19633"


class YomitanError(RuntimeError):
    pass


def listening(url: str, timeout: float = 0.15) -> bool:
    """Vrai si un programme écoute à cette adresse (Anki, l'API de Yomitan…). La réponse est rapide dans les
    deux cas, alors qu'une requête vers un programme fermé fait attendre ~2 s sous Windows, qui réessaie
    avant d'abandonner. Un port local ouvert répond en ~1 ms."""
    try:
        parts = urllib.parse.urlsplit(url)
        if not parts.hostname:                   # pas une adresse : surtout pas le port 80 de ce PC par défaut
            return False
        socket.create_connection((parts.hostname, parts.port or 80), timeout=timeout).close()
        return True
    except (OSError, ValueError):
        return False


def busy(e: BaseException, url: str) -> bool:
    """Vrai si le programme est ouvert mais trop lent à répondre ; faux s'il est fermé. (Sous Windows, un port
    fermé n'est refusé qu'au bout de ~2 s : l'attente peut expirer avant, d'où la vérification du port.)"""
    expired = isinstance(e, (TimeoutError, socket.timeout)) or isinstance(getattr(e, "reason", None),
                                                                           (TimeoutError, socket.timeout))
    return expired and listening(url)


def connection_message(e: BaseException, url: str) -> str:
    if busy(e, url):
        return tr("Yomitan does not answer in time: the browser may be busy. Try again.")
    return tr("The browser is closed, or Yomitan's API is off: open the browser (in Yomitan's settings, "
              "“Enable Yomitan API” must be checked).")


class YomitanClient:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = 3.0) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout

    def _post(self, path: str, body: dict | None = None) -> Any:
        data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/{path}", data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise YomitanError(tr("Yomitan's API answered with an error ({error}).").format(error=e.code)) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise YomitanError(connection_message(e, self.url)) from e
        except ValueError as e:   # réponse tronquée ou qui n'est pas du JSON
            raise YomitanError(tr("Yomitan's API sent an unreadable answer: {error}").format(error=e)) from e

    def listening(self) -> bool:
        """Vrai si l'API de Yomitan écoute (navigateur ouvert), sans attendre si elle est fermée."""
        return listening(self.url)

    def available(self) -> bool:
        try:
            self._post("serverVersion")
            return True
        except YomitanError:
            return False

    def term_entries(self, text: str) -> list[dict]:
        res = self._post("termEntries", {"term": text})
        return res.get("dictionaryEntries", []) if isinstance(res, dict) else []

    def kanji_entries(self, character: str) -> list[dict]:
        """Entrées du dictionnaire de kanji de Yomitan (KANJIDIC : sens, on'yomi, kun'yomi…)."""
        res = self._post("kanjiEntries", {"character": character})
        return res if isinstance(res, list) else []

    def anki_card_formats(self) -> list[dict]:
        """Modèles de carte Anki configurés dans Yomitan (paquet, type de note, champs avec marqueurs)."""
        res = self._post("ankiCardFormats")
        return res if isinstance(res, list) else []

    def anki_fields(self, text: str, markers: list[str], kind: str = "term", max_entries: int = 1,
                    include_media: bool = False) -> dict:
        """Valeurs des marqueurs ({expression}, {glossary}…) calculées par Yomitan pour le texte donné."""
        res = self._post("ankiFields", {"text": text, "type": kind, "markers": markers,
                                        "maxEntries": max_entries, "includeMedia": include_media})
        return res if isinstance(res, dict) else {}


def flatten(node: Any) -> str:
    """Texte brut d'un contenu structuré Yomitan (sans les lectures en furigana des exemples)."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(flatten(n) for n in node)
    if isinstance(node, dict):
        kind = node.get("type")
        if kind == "structured-content":
            return flatten(node.get("content"))
        if kind == "text":
            return node.get("text", "")
        if kind == "image":
            return ""
        tag = node.get("tag")
        if tag in ("rt", "rp"):
            return ""
        inner = flatten(node.get("content"))
        if tag in ("li", "div", "tr"):
            return inner + "; "
        if tag == "br":
            return "; "
        return inner
    return str(node)


@dataclass
class Example:
    jp_html: str   # phrase japonaise (HTML échappé), mot-clé entouré de <span class='kw'>
    en: str        # traduction


@dataclass
class Sense:
    tags: list[str] = field(default_factory=list)      # ex. « 1-dan », « transitive »
    glosses: list[str] = field(default_factory=list)   # traductions
    examples: list[Example] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)     # codes JMdict des étiquettes (ex. « v1 », « uk »)

    @property
    def usually_kana(self) -> bool:
        """JMdict « uk » : mot habituellement écrit en kana seuls."""
        return "uk" in self.codes


def _example_jp_html(node: Any) -> str:
    """Phrase d'exemple en HTML : sans furigana, mot-clé mis en évidence."""
    import html as _html
    if node is None:
        return ""
    if isinstance(node, str):
        return _html.escape(node)
    if isinstance(node, list):
        return "".join(_example_jp_html(n) for n in node)
    if isinstance(node, dict):
        if node.get("tag") in ("rt", "rp"):
            return ""
        inner = _example_jp_html(node.get("content"))
        if (node.get("data") or {}).get("content") == "example-keyword":
            return f"<span class='kw'>{inner}</span>"
        return inner
    return ""


def _find_examples(node: Any, out: list[Example]) -> None:
    if isinstance(node, list):
        for n in node:
            _find_examples(n, out)
        return
    if not isinstance(node, dict):
        return
    if (node.get("data") or {}).get("content") == "example-sentence":
        jp, en = "", ""
        parts = node.get("content")
        for part in parts if isinstance(parts, list) else [parts]:
            kind = ((part or {}).get("data") or {}).get("content") if isinstance(part, dict) else None
            if kind == "example-sentence-a":
                jp = _example_jp_html(part.get("content"))
            elif kind == "example-sentence-b":
                content = part.get("content")
                items = content if isinstance(content, list) else [content]
                en = "".join(flatten(c) for c in items
                             if not (isinstance(c, dict) and (c.get("data") or {}).get("content") == "attribution-footnote"))
        if jp:
            out.append(Example(jp, en.strip()))
        return
    _find_examples(node.get("content"), out)


# parties du contenu structuré inutiles pour une fiche courte (exemples, renvois, sources…)
_SKIP = {"extra-info", "example-sentence", "attribution", "attribution-footnote", "forms",
         "xref", "xref-content", "xref-glossary", "references", "antonyms", "notes", "info-gloss"}


class _Ctx:
    def __init__(self) -> None:
        self.out: list[Sense] = []
        self.sense: Sense | None = None
        self.entry_tags: list[str] = []
        self.entry_codes: list[str] = []
        self.tags_closed = False

    def new_sense(self) -> Sense:
        self.sense = Sense(list(self.entry_tags), [], codes=list(self.entry_codes))
        self.out.append(self.sense)
        self.tags_closed = True
        return self.sense


def _list_items(node: Any) -> list[str]:
    """Textes des <li> d'une liste de traductions (ou le texte entier s'il n'y a pas de liste)."""
    items: list[str] = []

    def walk(n: Any) -> None:
        if isinstance(n, list):
            for x in n:
                walk(x)
        elif isinstance(n, dict) and n.get("tag") == "li":
            t = flatten(n.get("content")).strip(" ;")
            if t:
                items.append(t)
        elif isinstance(n, dict):
            walk(n.get("content"))
    walk(node.get("content"))
    return items or [t for t in [flatten(node.get("content")).strip(" ;")] if t]


def _walk(node: Any, ctx: _Ctx) -> None:
    if isinstance(node, list):
        for n in node:
            _walk(n, ctx)
        return
    if not isinstance(node, dict):
        return
    if node.get("type") == "structured-content":
        _walk(node.get("content"), ctx)
        return
    data = node.get("data") or {}
    kind = data.get("content")
    if kind == "glossary":
        (ctx.sense or ctx.new_sense()).glosses.extend(_list_items(node))
        return
    if kind in ("extra-info", "example-sentence"):  # on n'y garde que les phrases d'exemple
        found: list[Example] = []
        _find_examples(node, found)
        if found and ctx.sense is not None:
            ctx.sense.examples.extend(found)
        elif found and ctx.out:
            ctx.out[-1].examples.extend(found)
        return
    if kind in _SKIP or node.get("tag") in ("rt", "rp", "img"):
        return
    if node.get("tag") == "li" and "sense-number" in data:
        ctx.new_sense()
        _walk(node.get("content"), ctx)
        ctx.sense = None
        return
    if node.get("tag") == "span" and node.get("title"):
        label = flatten(node.get("content")).strip()
        code = str(data.get("code") or "")
        if ctx.sense is not None:
            ctx.sense.tags.append(label)
            ctx.sense.codes.append(code)
        else:
            if ctx.tags_closed:  # nouveau groupe d'étiquettes (autre catégorie grammaticale)
                ctx.entry_tags, ctx.entry_codes, ctx.tags_closed = [], [], False
            ctx.entry_tags.append(label)
            ctx.entry_codes.append(code)
        return
    _walk(node.get("content"), ctx)


def extract_senses(entries: list[Any]) -> list[Sense]:
    """Sens d'une définition Yomitan : étiquettes + traductions, sans les exemples."""
    senses: list[Sense] = []
    for e in entries:
        if isinstance(e, str):
            if e.strip():
                senses.append(Sense([], [e.strip()]))
            continue
        ctx = _Ctx()
        _walk(e, ctx)
        found = [s for s in ctx.out if s.glosses]
        if found:
            senses.extend(found)
        else:
            text = flatten(e).strip(" ;")
            if text:
                senses.append(Sense([], [text]))
    return senses


def frequency_rank(entry: dict) -> tuple[Optional[int], str]:
    """Meilleur rang de fréquence (le plus petit) et nom du dictionnaire de fréquence (ex. BCCWJ)."""
    best: tuple[Optional[int], str] = (None, "")
    for f in entry.get("frequencies") or []:
        if f.get("headwordIndex", 0) != 0:
            continue
        v = f.get("frequency")
        if isinstance(v, (int, float)) and v > 0 and (best[0] is None or v < best[0]):
            best = (int(v), f.get("dictionaryAlias") or f.get("dictionary", ""))
    return best


def word_tags(entry: dict) -> list[str]:
    """Étiquettes du mot lui-même (ex. « news3k », « ichi »)."""
    hw = (entry.get("headwords") or [{}])[0]
    return [t.get("name", "") for t in hw.get("tags", []) if t.get("name")]


def inflection_rules(entry: dict) -> list[str]:
    """Transformations appliquées pour retrouver la forme du dictionnaire (ex. causative, passive, past)."""
    for cand in entry.get("inflectionRuleChainCandidates") or []:
        rules = [r.get("name", "") for r in cand.get("inflectionRules", []) if r.get("name")]
        if rules:
            return rules
    return []


def summarize(entry: dict, max_glosses: int = 3) -> dict:
    hw = (entry.get("headwords") or [{}])[0]
    defs = entry.get("definitions") or [{}]
    first = defs[0]
    senses = extract_senses(first.get("entries", []))
    return {
        "term": hw.get("term", ""),
        "reading": hw.get("reading", ""),
        "length": entry.get("maxOriginalTextLength", 0),
        "dictionary": first.get("dictionary", ""),
        "senses": senses,
        "glosses": ["; ".join(s.glosses) for s in senses][:max_glosses],
        "deinflected_from": ((hw.get("sources") or [{}])[0]).get("originalText", ""),
    }
