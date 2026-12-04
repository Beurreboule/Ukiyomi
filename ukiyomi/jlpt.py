"""Estimated JLPT level of a word (lists by Jonathan Waller, see data/jlpt/SOURCE.md).

Matched by JMdict entry number (given by Yomitan), otherwise by written form + reading,
otherwise by written form alone. A word in several lists gets the easiest level.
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
        for level in (5, 4, 3, 2, 1):  # from easiest to hardest: setdefault keeps the easiest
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
        """5 for N5 (the easiest) … 1 for N1; None if the word is in no list."""
        found = [self.by_seq[s] for s in sequences if s in self.by_seq]
        if found:
            return max(found)
        lvl = self.by_pair.get((term, reading or term))
        if lvl is None and reading:
            lvl = self.by_pair.get((term, reading))
        return lvl if lvl is not None else self.by_term.get(term)

    def entry_level(self, entry: dict) -> Optional[int]:
        """Level of an entry returned by the Yomitan API."""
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
