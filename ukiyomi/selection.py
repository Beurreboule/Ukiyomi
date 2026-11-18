"""Sélection de texte au survol (touche maintenue, Alt par défaut) pour copier le texte lu par l'OCR.

On maintient la touche au début du passage, on glisse la souris jusqu'à la fin (sans cliquer), on relâche :
le texte est copié. La sélection suit l'ordre de lecture, d'une ligne à l'autre et d'un bloc à l'autre.
Elle ne devient visible qu'une fois la souris passée sur un autre caractère : un raccourci comme Alt+A,
pressé sur le mot affiché, n'est donc pas gêné par la sélection.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .model import Char, Hit, Page

PREVIEW = 24   # caractères montrés dans le message « Copié : … »


@dataclass(frozen=True, order=True)
class Pos:
    block: int    # indice du bloc dans page.blocks (ordre de lecture)
    offset: int   # indice du caractère dans block.chars


def pos_of(page: Page, hit: Optional[Hit]) -> Optional[Pos]:
    if hit is None:
        return None
    for i, b in enumerate(page.blocks):
        if b is hit.block:
            return Pos(i, hit.offset)
    return None


@dataclass
class Selection:
    page: Page
    anchor: Pos
    end: Pos
    active: bool = False       # la souris a quitté le premier caractère : sélection visible
    cancelled: bool = False    # une autre touche a été pressée (Alt+Tab, Alt+A…) : rien à copier

    def move(self, pos: Optional[Pos]) -> bool:
        """Nouvelle position de la souris (None : entre deux lignes, la sélection ne bouge pas).
        Renvoie vrai si la sélection vient de devenir visible."""
        if pos is not None:
            self.end = pos
        if not self.active and self.end != self.anchor:
            self.active = True
            return True
        return False

    @property
    def bounds(self) -> tuple[Pos, Pos]:
        return (self.anchor, self.end) if self.anchor <= self.end else (self.end, self.anchor)

    def _pieces(self) -> list[list[Char]]:
        """Caractères sélectionnés, bloc par bloc."""
        first, last = self.bounds
        out = []
        for bi in range(first.block, last.block + 1):
            chars = self.page.blocks[bi].chars
            start = first.offset if bi == first.block else 0
            stop = last.offset + 1 if bi == last.block else len(chars)
            out.append(chars[start:stop])
        return out

    def chars(self) -> list[Char]:
        """Caractères à surligner (sans les espaces ajoutées par la mise en page)."""
        return [c for piece in self._pieces() for c in piece if not c.synthetic]

    def text(self) -> str:
        """Texte copié : les lignes d'un bloc se suivent sans coupure (une phrase reste entière),
        un bloc par ligne."""
        return "\n".join("".join(c.text for c in piece).strip() for piece in self._pieces())

    @property
    def vertical(self) -> bool:
        return self.page.blocks[self.anchor.block].vertical


def preview(text: str, limit: int = PREVIEW) -> str:
    flat = " / ".join(part for part in text.split("\n") if part)
    return flat if len(flat) <= limit else flat[:limit] + "…"
