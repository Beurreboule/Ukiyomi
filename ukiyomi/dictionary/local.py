"""Dictionnaire intégré : mêmes méthodes et mêmes réponses que YomitanClient, sans navigateur.

Recherche comme Yomitan (ext/js/language/translator.js) : pour chaque début du texte, du plus long au plus court,
variantes d'écriture (hiragana / katakana, demi-chasse), désinflexion, puis recherche dans la base ; les entrées
de même mot et même lecture sont regroupées, une « définition » par entrée de dictionnaire. Voir docs/offline.md.
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Optional

from ..i18n import tr
from ..yomitan import YomitanError
from .deinflect import Deinflector, conditions_match, default_deinflector
from .furigana import furigana_html
from .store import Store, unpack

DB_NAME = "dictionaries.sqlite"
MAX_RESULTS = 32          # comme Yomitan (« Maximum number of results »)


class LocalDictionaryError(YomitanError):
    """Erreur du dictionnaire intégré (même classe de base : app.py et anki.py l'affichent pareil)."""


def default_path() -> Path:
    from ..native import CONFIG_DIR
    return CONFIG_DIR / DB_NAME


def hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def katakana(text: str) -> str:
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def full_width(text: str) -> str:
    """Katakana demi-chasse (ｶﾀｶﾅ) → pleine chasse (カタカナ), comme convertHalfWidthCharacters de Yomitan."""
    if not any("｡" <= c <= "ﾟ" for c in text):
        return text
    return unicodedata.normalize("NFKC", text)


def variants(text: str) -> dict[str, int]:
    """Écritures à essayer et nombre de conversions pour y arriver (tri : le texte tel quel d'abord)."""
    out: dict[str, int] = {text: 0}
    base = full_width(text)
    out.setdefault(base, 1)
    for v in (hiragana(base), katakana(base)):
        out.setdefault(v, out[base] + 1)
    return out


def _split(value: str) -> list[str]:
    return [t for t in (value or "").split() if t]


class LocalDictionary:
    """Source de mots hors ligne. `path` : base SQLite (par défaut dans le dossier des réglages)."""
    builtin = True   # pour distinguer les deux sources (voir source.builtin)

    def __init__(self, path: Optional[Path] = None, deinflector: Optional[Deinflector] = None) -> None:
        self.store = Store(path or default_path())
        self.deinflector = deinflector or default_deinflector()

    # ------------------------------------------------------------ état
    def dictionaries(self, enabled_only: bool = False):
        return self.store.dictionaries(enabled_only)

    def listening(self) -> bool:
        """Prêt dès qu'un dictionnaire de mots est importé (réponse immédiate, comme pour Yomitan)."""
        try:
            return any(d.terms for d in self.store.dictionaries(enabled_only=True))
        except Exception:  # noqa: BLE001 — base illisible : pas prêt
            return False

    def available(self) -> bool:
        return self.listening()

    def _check(self) -> None:
        if not self.listening():
            raise LocalDictionaryError(tr("No dictionary is imported yet: import one in the settings "
                                          "(a Yomitan .zip file, such as Jitendex)."))

    # ------------------------------------------------------------ mots
    def term_entries(self, text: str) -> list[dict]:
        self._check()
        try:
            return self._term_entries(text)
        except LocalDictionaryError:
            raise
        except Exception as e:  # noqa: BLE001 — base abîmée, verrouillée… : message lisible sur la fiche
            raise LocalDictionaryError(tr("The built-in dictionary failed: {error}").format(error=e)) from e

    def _term_entries(self, text: str) -> list[dict]:
        # 1. formes candidates : (texte trouvé à l'écran, variante, forme désinfléchie, conditions, règles, conversions)
        candidates: list[tuple] = []
        for end in range(len(text), 0, -1):
            source = text[:end]
            for variant, steps in variants(source).items():
                for c in self.deinflector.deinflect(variant):
                    candidates.append((source, variant, c.text, c.conditions, c.rules, steps))
        rows = self.store.find_terms({c[2] for c in candidates})
        if not rows:
            return []
        by_text: dict[str, list[tuple]] = {}
        for row in rows:
            by_text.setdefault(row[2], []).append(row)
            if row[3] != row[2]:
                by_text.setdefault(row[3], []).append(row)
        dicts = {d.id: d for d in self.store.dictionaries(enabled_only=True)}
        order = {d_id: i for i, d_id in enumerate(dicts)}

        # 2. pour chaque entrée du dictionnaire : la meilleure façon de l'atteindre (texte le plus long, le moins
        # de conversions et de transformations), avec toutes les chaînes de transformations aussi bonnes
        best: dict[int, dict] = {}
        for source, variant, deinflected, conds, rules, steps in candidates:
            for row in by_text.get(deinflected, ()):
                if not conditions_match(conds, self.deinflector.pos_flags(_split(row[5]))):
                    continue   # forme conjuguée qui ne convient pas à ce mot (食べ → 食べる oui, → 食 non)
                key = (len(source), -steps, -len(rules))
                hit = best.get(row[0])
                if hit is None or key > hit["key"]:
                    best[row[0]] = {"key": key, "row": row, "source": source, "variant": variant,
                                    "deinflected": deinflected, "chains": [rules], "steps": steps,
                                    "exact": deinflected == row[2]}
                elif key == hit["key"] and rules not in hit["chains"]:
                    hit["chains"].append(rules)
                    hit["exact"] = hit["exact"] or deinflected == row[2]

        # 3. regroupement par (mot, lecture), comme le mode « group » de Yomitan
        groups: dict[tuple[str, str], dict] = {}
        for hit in sorted(best.values(), key=lambda h: (order.get(h["row"][1], 999), -(h["row"][6] or 0), h["row"][0])):
            row = hit["row"]
            g = groups.setdefault((row[2], row[3]), {"hits": []})
            g["hits"].append(hit)
        freq = self._frequencies({k[0] for k in groups}, dicts)
        entries = [self._entry(term, reading, g["hits"], dicts, order, freq.get(term, []))
                   for (term, reading), g in groups.items()]
        entries.sort(key=lambda e: e.pop("_sort"))
        return entries[:MAX_RESULTS]

    def _entry(self, term: str, reading: str, hits: list[dict], dicts: dict, order: dict, freqs: list) -> dict:
        top = max(hits, key=lambda h: h["key"])
        chains: list[tuple] = []
        for h in hits:
            if h["key"] == top["key"]:
                chains += [c for c in h["chains"] if c not in chains]
        term_tags = list(dict.fromkeys(t for h in hits for t in _split(h["row"][9])))
        definitions = []
        for i, h in enumerate(hits):
            row = h["row"]
            info = dicts.get(row[1])
            definitions.append({
                "index": i, "headwordIndices": [0], "dictionary": info.title if info else "",
                "dictionaryIndex": order.get(row[1], 0), "dictionaryAlias": info.title if info else "",
                "id": row[0], "score": row[6] or 0, "sequences": [row[8] if row[8] is not None else -1],
                "isPrimary": True, "tags": [{"name": t} for t in _split(row[4])], "entries": unpack(row[7]),
            })
        frequencies = []
        for f_dict, value, display in freqs:
            if value is None or (value["reading"] and value["reading"] != reading):
                continue   # fréquence donnée pour une autre lecture du même mot
            info = dicts.get(f_dict)
            if info is None:
                continue
            frequencies.append({"index": len(frequencies), "headwordIndex": 0, "dictionary": info.title,
                                "dictionaryIndex": order.get(f_dict, 0), "dictionaryAlias": info.title,
                                "hasReading": bool(value["reading"]), "frequency": value["frequency"],
                                "displayValue": display, "displayValueParsed": display is None})
        # ordre de Yomitan (réglages par défaut : sans tri par fréquence, qui n'est qu'affichée) : texte trouvé
        # le plus long, moins de conversions, moins de transformations, mot écrit tel quel, ordre des
        # dictionnaires, score du dictionnaire (Jitendex : les mots courants d'abord)
        sort = (-len(top["source"]), top["steps"], min(len(c) for c in chains),
                0 if any(h["exact"] for h in hits) else 1,
                min(order.get(h["row"][1], 999) for h in hits), -max(h["row"][6] or 0 for h in hits),
                -len(term), term)
        return {
            "type": "term", "isPrimary": True,
            "inflectionRuleChainCandidates": [{"source": "algorithm", "inflectionRules": [{"name": n} for n in c]}
                                              for c in chains],
            "score": max(h["row"][6] or 0 for h in hits),
            "frequencyOrder": 0, "dictionaryIndex": min(order.get(h["row"][1], 999) for h in hits),
            "dictionaryAlias": definitions[0]["dictionary"], "sourceTermExactMatchCount": 1 if top["exact"] else 0,
            "matchPrimaryReading": False, "maxOriginalTextLength": len(top["source"]),
            "headwords": [{
                "index": 0, "term": term, "reading": reading,
                "sources": [{"originalText": top["source"], "transformedText": top["variant"],
                             "deinflectedText": top["deinflected"], "matchType": "exact",
                             "matchSource": "term" if top["exact"] else "reading", "isPrimary": True}],
                "tags": [{"name": t} for t in term_tags], "wordClasses": _split(top["row"][5]),
            }],
            "definitions": definitions, "pronunciations": [], "frequencies": frequencies,
            "_sort": sort,
        }

    def _frequencies(self, terms: set[str], dicts: dict) -> dict[str, list]:
        """Fréquences par mot : [(dictionnaire, {frequency, reading}, texte affiché)]."""
        out: dict[str, list] = {}
        for f_dict, expr, mode, data in self.store.find_meta(terms):
            if mode != "freq":
                continue
            value, display = _frequency(json.loads(data))
            out.setdefault(expr, []).append((f_dict, value, display))
        return out

    # ------------------------------------------------------------ kanji
    def kanji_entries(self, character: str) -> list[dict]:
        self._check_kanji()
        out = []
        for ch, on, kun, tags, meanings, stats, title in self.store.find_kanji(character):
            out.append({"type": "kanji", "character": ch, "dictionary": title, "dictionaryAlias": title,
                        "onyomi": _split(on), "kunyomi": _split(kun),
                        "tags": [{"name": t} for t in _split(tags)], "definitions": json.loads(meanings or "[]"),
                        "stats": json.loads(stats or "{}"), "frequencies": []})
        return out

    def _check_kanji(self) -> None:
        if not self.store.exists():
            raise LocalDictionaryError(tr("No dictionary is imported yet: import one in the settings "
                                          "(a Yomitan .zip file, such as Jitendex)."))

    # ------------------------------------------------------------ Anki
    def anki_card_formats(self) -> list[dict]:
        """Les modèles de carte de Yomitan n'existent pas sans Yomitan : seule la note Ukiyomi est proposée."""
        return []

    def anki_fields(self, text: str, markers: list[str], kind: str = "term", max_entries: int = 1,
                    include_media: bool = False) -> dict:
        """Seul {furigana} (avec {expression} et {reading}) est calculé ; les autres marqueurs restent vides."""
        entries = self.term_entries(text) if kind == "term" else []
        fields = []
        for e in entries[:max_entries]:
            hw = (e.get("headwords") or [{}])[0]
            term, reading = hw.get("term", ""), hw.get("reading", "")
            known = {"expression": term, "reading": reading, "furigana": furigana_html(term, reading),
                     "furigana-plain": furigana_html(term, reading, plain=True)}
            fields.append({m: known.get(m, "") for m in markers})
        return {"fields": fields or [{m: "" for m in markers}], "audioMedia": [], "dictionaryMedia": []}


def _frequency(data) -> tuple[Optional[dict], Optional[str]]:
    """Valeur d'une ligne de fréquence de Yomitan : nombre, texte, {value, displayValue} ou
    {reading, frequency: …}. Renvoie ({frequency, reading}, texte affiché)."""
    reading = ""
    if isinstance(data, dict) and "frequency" in data:
        reading, data = str(data.get("reading") or ""), data["frequency"]
    display = None
    if isinstance(data, dict):
        display = data.get("displayValue")
        data = data.get("value")
    if isinstance(data, str):
        display = display or data
        digits = "".join(c for c in data.split()[0] if c.isdigit()) if data.split() else ""
        data = int(digits) if digits else None
    if not isinstance(data, (int, float)):
        return None, display
    return {"frequency": int(data), "reading": reading}, display
