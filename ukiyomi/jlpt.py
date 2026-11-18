"""Niveau JLPT estimé d'un mot (listes de Jonathan Waller, voir data/jlpt/SOURCE.md).

Correspondance par numéro d'entrée JMdict (fourni par Yomitan), sinon par écriture + lecture,
sinon par écriture seule. Un mot présent dans plusieurs listes prend le niveau le plus facile.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .runtime import resources

DATA_DIR = resources() / "data" / "jlpt"


class JlptIndex:
    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.by_seq: dict[int, int] = {}
        self.by_pair: dict[tuple[str, str], int] = {}
        self.by_term: dict[str, int] = {}
        for level in (5, 4, 3, 2, 1):  # du plus facile au plus difficile : setdefault garde le plus facile
            path = data_dir / f"n{level}.csv"
            if not path.exists():
                continue
            with open(path, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    kana = (row.get("kana") or "").strip()
                    kanji = (row.get("kanji") or "").strip()
                    seq = (row.get("jmdict_seq") or "").strip()
                    if seq.isdigit():
                        self.by_seq.setdefault(int(seq), level)
                    term = kanji or kana
                    if term:
                        self.by_pair.setdefault((term, kana), level)
                        self.by_term.setdefault(term, level)

    def __len__(self) -> int:
        return len(self.by_pair)

    def level(self, term: str, reading: str = "", sequences: tuple[int, ...] = ()) -> Optional[int]:
        """5 pour N5 (le plus facile) … 1 pour N1 ; None si le mot n'est dans aucune liste."""
        found = [self.by_seq[s] for s in sequences if s in self.by_seq]
        if found:
            return max(found)
        lvl = self.by_pair.get((term, reading or term))
        if lvl is None and reading:
            lvl = self.by_pair.get((term, reading))
        return lvl if lvl is not None else self.by_term.get(term)

    def entry_level(self, entry: dict) -> Optional[int]:
        """Niveau d'une entrée renvoyée par l'API Yomitan."""
        hw = (entry.get("headwords") or [{}])[0]
        seqs: list[int] = []
        for d in entry.get("definitions", []):
            for s in d.get("sequences") or []:
                if isinstance(s, int) and s > 0 and s not in seqs:
                    seqs.append(s)
        return self.level(hw.get("term", ""), hw.get("reading", ""), tuple(seqs))


@lru_cache(maxsize=1)
def default_index() -> JlptIndex:
    return JlptIndex()
