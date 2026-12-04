"""Le pointeur d'Ukiyomi quand la souris est « sur le calque » : ce que le crochet du système retient (mouvements,
clics, molette) et où va le pointeur virtuel. Partagé par les calques souris de Windows (crochet bas niveau) et du
Mac (event tap de Quartz), sans rien du système : testable partout.

Les évènements y portent les codes des messages souris de Windows (WM_MOUSEMOVE…), vocabulaire commun : le Mac
traduit les siens avant de les passer à PointerState.handle().
"""
from __future__ import annotations

import collections
from typing import Callable, Optional

WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x0200, 0x020A, 0x020E
BUTTON_MSGS = {0x0201: ("left", True), 0x0202: ("left", False), 0x0204: ("right", True),
               0x0205: ("right", False), 0x0207: ("middle", True), 0x0208: ("middle", False),
               0x020B: ("x", True), 0x020C: ("x", False)}
Rect = tuple[int, int, int, int]   # gauche, haut, largeur, hauteur en pixels physiques
Point = tuple[int, int]
Edge = Callable[[Point, int, int], bool]


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


class PointerState:
    """Décisions du crochet, sans Windows (testable) : ce qui est retenu et où va le pointeur virtuel."""

    def __init__(self) -> None:
        self.engaged = False       # le crochet retient la souris
        self.draining = False      # calque fermé : on retient encore le relâchement des boutons appuyés dessus
        self.x = self.y = 0.0
        self.bounds: Rect = (0, 0, 1, 1)
        self.gain = 1.0            # pixels par unité brute de la souris (au bord de l'écran)
        self.held: set[str] = set()                                  # boutons appuyés sur le calque
        self.events: collections.deque = collections.deque(maxlen=64)  # (« down »/« up », bouton, x, y)
        # Sortie naturelle : un clic hors de la fiche, ou la molette hors du mot, termine le calque et va au logiciel
        # dessous, là où est le pointeur. Désactivé par défaut. Mac : `pass_wheel` reste coupé ici, la molette y est
        # décidée par geste dans le crochet (native/macos/mouse_layer.py).
        self.pass_clicks = False
        self.pass_wheel = False
        self.keep: list[Rect] = []    # zones où les clics restent à Ukiyomi (la fiche)
        self.wheel_zone = False       # ici, la molette sert au mot (rallonger, raccourcir)
        self.left = False             # calque terminé par un clic ou un cran de molette laissé passer
        # clic de sortie à rejouer sous le pointeur (message, mouseData) : Windows enverrait l'original là où le
        # vrai curseur était figé, il est donc retenu puis renvoyé une fois le curseur déplacé
        self.replay: Optional[tuple[int, int]] = None

    def engage(self, start: Point, bounds: Rect, gain: float = 1.0) -> None:
        self.engaged, self.draining, self.left, self.replay = True, False, False, None
        self.held.clear()
        self.events.clear()
        self.bounds, self.gain = bounds, gain
        l, t, w, h = bounds
        if not (l <= start[0] < l + w and t <= start[1] < t + h):   # souris sur un autre écran : au milieu
            start = (l + w // 2, t + h // 2)
        self.x, self.y = float(start[0]), float(start[1])

    def set_bounds(self, bounds: Rect) -> None:
        self.bounds = bounds
        self._clamp()

    def release(self) -> None:
        """Fin du calque : tout repasse, sauf le relâchement des boutons appuyés pendant le calque."""
        self.events.clear()
        if self.held and self.engaged:
            self.draining = True
        else:
            self.engaged = self.draining = False

    @property
    def active(self) -> bool:
        return self.engaged and not self.draining

    @property
    def pos(self) -> Point:
        return int(round(self.x)), int(round(self.y))

    def handle(self, msg: int, pt: Point, data: int = 0, real: Optional[Point] = None,
               raw: Optional[tuple[int, int, bool]] = None, edge: Optional[Edge] = None) -> bool:
        """Un évènement souris vu par le crochet ; vrai s'il faut le retenir.
        `pt` : où Windows mettrait le curseur ; `real` : où il est (figé) ; `raw` : mouvement brut
        (dx, dy, absolu) reçu depuis le dernier mouvement ; `edge(point, sx, sy)` : vrai si le curseur ne
        peut pas aller plus loin dans cette direction (bord de l'écran ou zone imposée par le jeu)."""
        if not self.engaged:
            return False
        if msg == WM_MOUSEMOVE:
            if self.draining:
                return False
            self._move(pt, real if real is not None else pt, raw, edge)
            return True
        if msg in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
            if self.draining:
                return False
            if self.pass_wheel and not self.held and (msg == WM_MOUSEHWHEEL or not self.wheel_zone):
                return self.leave()
            if msg == WM_MOUSEWHEEL:   # molette verticale : signalée (+120 par cran vers le haut)
                delta = (data >> 16) & 0xFFFF
                self.events.append(("wheel", delta - 0x10000 if delta >= 0x8000 else delta, *self.pos))
            return True
        kind = BUTTON_MSGS.get(msg)
        if kind is None:
            return False
        button, down = kind
        if button == "x":
            button = "x1" if (data >> 16) & 0xFFFF == 1 else "x2"
        if down:
            if self.draining:
                return False
            if self.pass_clicks and not self.held and not self._kept():
                self.leave()
                self.replay = (msg, data)
                return True
            self.held.add(button)
        elif button in self.held:
            self.held.discard(button)
            if self.draining:
                if not self.held:
                    self.engaged = self.draining = False
                return True
        else:
            return False   # relâchement d'un appui commencé avant Alt+S : il revient au logiciel dessous
        self.events.append(("down" if down else "up", button, *self.pos))
        return True

    def _kept(self) -> bool:
        x, y = self.pos
        return any(l <= x < l + w and t <= y < t + h for l, t, w, h in self.keep)

    def leave(self) -> bool:
        """Le calque se termine sur cet évènement, qui va au logiciel dessous (un clic : via `replay`). Mac : aussi
        appelé par le crochet pour un geste de molette hors du mot (décidé par geste, voir native/macos)."""
        self.engaged = self.draining = False
        self.left = True
        self.events.clear()
        return False

    def _move(self, pt: Point, real: Point, raw, edge: Optional[Edge]) -> None:
        if raw is not None and raw[2]:   # périphérique absolu (tablette, bureau à distance) : position directe
            self.x, self.y = float(pt[0]), float(pt[1])
            self._clamp()
            return
        dx, dy = pt[0] - real[0], pt[1] - real[1]
        rx, ry = (raw[0], raw[1]) if raw is not None else (0, 0)
        # curseur figé contre le bord de l'écran : Windows ne compte plus le mouvement vers ce bord,
        # on prend alors le mouvement brut de la souris (à la vitesse réglée dans Windows)
        if dx == 0 and rx and edge is not None and edge(real, _sign(rx), 0):
            dx = rx * self.gain
        if dy == 0 and ry and edge is not None and edge(real, 0, _sign(ry)):
            dy = ry * self.gain
        self.x += dx
        self.y += dy
        self._clamp()

    def _clamp(self) -> None:
        l, t, w, h = self.bounds
        self.x = min(max(self.x, float(l)), float(l + w - 1))
        self.y = min(max(self.y, float(t)), float(t + h - 1))
