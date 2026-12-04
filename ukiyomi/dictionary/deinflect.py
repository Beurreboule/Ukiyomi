"""Désinflexion japonaise : d'une forme conjuguée (食べさせられなかった) aux formes du dictionnaire possibles.

Même moteur que celui de Yomitan (ext/js/language/language-transformer.js, GPL-3.0-or-later) et mêmes règles
(ja_transforms.json, converties de japanese-transforms.js par tools/yomitan_transforms.py) : chaque règle
remplace une fin de mot (ou un mot entier) et n'est essayée que si la forme obtenue jusque-là le permet
(« conditions » : v1, v5, adj-i, -て…, codées en bits comme dans Yomitan).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

RULES_FILE = Path(__file__).with_name("ja_transforms.json")


@dataclass(frozen=True)
class Rule:
    kind: str            # « suffix », « prefix » ou « wholeWord »
    inflected: str
    deinflected: str
    conditions_in: int
    conditions_out: int

    def matches(self, text: str) -> bool:
        if self.kind == "suffix":
            return text.endswith(self.inflected)
        if self.kind == "prefix":
            return text.startswith(self.inflected)
        return text == self.inflected

    def apply(self, text: str) -> str:
        if self.kind == "suffix":
            return text[:len(text) - len(self.inflected)] + self.deinflected
        if self.kind == "prefix":
            return self.deinflected + text[len(self.inflected):]
        return self.deinflected


@dataclass(frozen=True)
class Transform:
    id: str
    name: str
    rules: tuple[Rule, ...]


@dataclass(frozen=True)
class Candidate:
    """Une forme possible du dictionnaire. `rules` : noms des transformations, de la forme du dictionnaire vers
    le texte lu (食べさせられなかった : causative, passive, negative, -た), comme les affiche Yomitan."""
    text: str
    conditions: int
    rules: tuple[str, ...]


def conditions_match(current: int, required: int) -> bool:
    """Comme Yomitan : une forme sans condition (le texte lu tel quel) accepte toutes les règles."""
    return current == 0 or (current & required) != 0


class Deinflector:
    def __init__(self, data: dict) -> None:
        self.flags: dict[str, int] = {}
        self.dictionary_forms: dict[str, int] = {}
        pending = list(data["conditions"].items())
        index = 0
        while pending:   # les conditions composées (v = v1|v5|…) une fois leurs parties connues
            waiting = []
            for name, cond in pending:
                subs = cond.get("subConditions")
                if subs is None:
                    self.flags[name] = 1 << index
                    index += 1
                elif all(s in self.flags for s in subs):
                    self.flags[name] = self._flags(subs)
                else:
                    waiting.append((name, cond))
            if len(waiting) == len(pending):
                raise ValueError("conditions en boucle dans les règles de désinflexion")
            pending = waiting
        for name, cond in data["conditions"].items():
            if cond.get("isDictionaryForm"):
                self.dictionary_forms[name] = self.flags[name]
        self.transforms = [Transform(t["id"], t["name"], tuple(
            Rule(kind, a, b, self._flags(cin), self._flags(cout)) for kind, a, b, cin, cout in t["rules"]))
            for t in data["transforms"]]

    def _flags(self, names) -> int:
        out = 0
        for n in names:
            out |= self.flags[n]
        return out

    def pos_flags(self, parts_of_speech) -> int:
        """Conditions d'une entrée du dictionnaire d'après ses règles (« v1 », « v5 », « adj-i »…) ; 0 : aucune
        (nom, adverbe…), qui n'accepte que le texte non transformé."""
        out = 0
        for p in parts_of_speech:
            out |= self.dictionary_forms.get(p, 0)
        return out

    def deinflect(self, text: str) -> list[Candidate]:
        """Toutes les formes atteignables, le texte lui-même d'abord (ordre de Yomitan)."""
        results = [(text, 0, ())]   # (texte, conditions, trace : (id de transformation, n° de règle, texte))
        i = 0
        while i < len(results):
            current, conds, trace = results[i]
            i += 1
            for t in self.transforms:
                for j, rule in enumerate(t.rules):
                    if not conditions_match(conds, rule.conditions_in) or not rule.matches(current):
                        continue
                    if any(f == (t.id, j, current) for f in trace):   # boucle : Yomitan l'ignore aussi
                        continue
                    results.append((rule.apply(current), rule.conditions_out, ((t.id, j, current),) + trace))
        names = {t.id: t.name for t in self.transforms}
        return [Candidate(txt, conds, tuple(names[f[0]] for f in trace)) for txt, conds, trace in results]


@lru_cache(maxsize=1)
def default_deinflector() -> Deinflector:
    return Deinflector(json.loads(RULES_FILE.read_text(encoding="utf-8")))
