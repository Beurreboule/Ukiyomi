"""Text selection by hovering (key held, Alt by default) to copy the text read by the OCR.

Hold the key at the start of the passage, slide the mouse to its end (without clicking), release:
the text is copied. The selection follows the reading order, from one line to the next and one block to the next.
It only becomes visible once the mouse has moved over another character: so a shortcut like Alt+A,
pressed on the displayed word, is not disturbed by the selection.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .model import Char, Hit, Page

PREVIEW = 24   # characters shown in the "Copied: …" message


@dataclass(frozen=True, order=True)
class Pos:
    block: int    # index of the block in page.blocks (reading order)
    offset: int   # index of the character in block.chars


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
    active: bool = False       # the mouse has left the first character: selection visible
    cancelled: bool = False    # another key was pressed (Alt+Tab, Alt+A…): nothing to copy

    def move(self, pos: Optional[Pos]) -> bool:
        """New mouse position (None: between two lines, the selection does not move).
        Returns true if the selection has just become visible."""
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
        """Selected characters, block by block."""
        first, last = self.bounds
        out = []
        for bi in range(first.block, last.block + 1):
            chars = self.page.blocks[bi].chars
            start = first.offset if bi == first.block else 0
            stop = last.offset + 1 if bi == last.block else len(chars)
            out.append(chars[start:stop])
        return out

    def chars(self) -> list[Char]:
        """Characters to highlight (without the spaces added by the layout)."""
        return [c for piece in self._pieces() for c in piece if not c.synthetic]

    def text(self) -> str:
        """Copied text: the lines of a block follow each other without a break (a sentence stays whole),
        one block per line."""
        return "\n".join("".join(c.text for c in piece).strip() for piece in self._pieces())

    @property
    def vertical(self) -> bool:
        return self.page.blocks[self.anchor.block].vertical


def preview(text: str, limit: int = PREVIEW) -> str:
    flat = " / ".join(part for part in text.split("\n") if part)
    return flat if len(flat) <= limit else flat[:limit] + "…"
