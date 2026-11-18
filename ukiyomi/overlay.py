"""Calque transparent posé sur l'écran (surlignage du mot survolé) et fiche courte interactive.

Le calque laisse passer la souris et le clavier (il ne prend jamais le focus). La fiche, elle, est une
petite fenêtre séparée qui accepte la souris : on peut y sélectionner et copier du texte, et cliquer sur
« ＋ » pour ajouter le mot à Anki. Les deux peuvent être exclus des captures d'écran, ce qui permet de
relire l'écran sans les masquer.

Avec la souris sur le calque (mouse_layer.py), le vrai curseur est figé : un petit pointeur dessiné par
Ukiyomi le remplace, et les clics sur la fiche lui sont transmis par des évènements Qt simulés.
"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPalette, QPen, QPolygonF, QRegion
from PySide6.QtWidgets import QApplication, QFrame, QTextBrowser, QWidget

from .model import Box, Char, Page
from .winapi import exclude_from_capture

POPUP_WIDTH = 420
POPUP_PAD = 10
POPUP_GAP = 8
SPAN_FILL = QColor(255, 196, 0, 70)
SPAN_EDGE = QColor(255, 170, 0, 230)
SELECT_FILL = QColor(80, 160, 255, 70)     # sélection à copier (Alt) : bleu, la recherche (Maj) reste jaune
SELECT_EDGE = QColor(60, 140, 255, 235)
COPIED_FILL = QColor(90, 210, 120, 80)     # bref éclair vert : texte sélectionné copié
COPIED_EDGE = QColor(60, 190, 100, 235)
HOVER_EDGE = QColor(80, 160, 255, 220)
POPUP_BG = QColor(26, 26, 32, 244)
POPUP_EDGE = QColor(255, 255, 255, 40)
POPUP_TEXT = QColor(236, 236, 236)
# fond, bordure et texte de la fiche selon le thème (réglage « Thème de la fiche »)
POPUP_THEMES = {"dark": (POPUP_BG, POPUP_EDGE, POPUP_TEXT),
                "light": (QColor(250, 250, 247, 248), QColor(0, 0, 0, 55), QColor(30, 30, 30))}


def place_popup(anchor: QRectF, size: QSizeF, area: QRectF, vertical: bool) -> QPointF:
    """Position de la fiche : sous le mot (texte horizontal) ou à côté (texte vertical), sans sortir de l'écran."""
    w, h = size.width(), size.height()
    if vertical:
        x = anchor.left() - POPUP_GAP - w
        if x < area.left():
            x = anchor.right() + POPUP_GAP
        y = anchor.top()
    else:
        x = anchor.left()
        y = anchor.bottom() + POPUP_GAP
        if y + h > area.bottom():
            y = anchor.top() - POPUP_GAP - h
    x = min(max(x, area.left() + 4), area.right() - w - 4)
    y = min(max(y, area.top() + 4), area.bottom() - h - 4)
    return QPointF(x, y)


def runs(chars: list[Char]) -> list[list[Char]]:
    """Découpe une suite de caractères en morceaux contigus (un morceau par ligne ou colonne)."""
    out: list[list[Char]] = []
    for c in chars:
        if out:
            p = out[-1][-1]
            a, b = p.area, c.area
            size = max(a.w, a.h, b.w, b.h)
            if math.hypot(b.cx - a.cx, b.cy - a.cy) <= 1.2 * size:
                out[-1].append(c)
                continue
        out.append([c])
    return out


class CardPopup(QWidget):
    """Fiche courte : fenêtre sans bordure, texte sélectionnable (Ctrl+C, clic droit → Copier), liens cliquables."""
    link_clicked = Signal(str)

    def __init__(self, exclude_capture: bool = True) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.exclude_capture = exclude_capture
        self.excluded = False
        self.html: Optional[str] = None
        v = self.view = QTextBrowser(self)
        v.setFrameShape(QFrame.Shape.NoFrame)
        v.setOpenLinks(False)
        v.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                  | Qt.TextInteractionFlag.TextSelectableByKeyboard
                                  | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        v.viewport().setAutoFillBackground(False)
        v.setStyleSheet("QTextBrowser { background: transparent; border: none; }")
        pal = v.palette()
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):  # fiche non active : même bleu
            pal.setColor(group, QPalette.ColorRole.Text, POPUP_TEXT)
            pal.setColor(group, QPalette.ColorRole.Highlight, QColor(74, 120, 194))
            pal.setColor(group, QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
        v.setPalette(pal)
        v.document().setDocumentMargin(0)
        v.anchorClicked.connect(lambda url: self.link_clicked.emit(url.toString()))
        self.scale, self.theme = 1.0, "dark"

    def set_style(self, scale: float = 1.0, theme: str = "dark") -> None:
        """Taille du texte (1,15 = 115 %) et thème (« dark », « light ») de la fiche, choisis dans les réglages."""
        self.scale, self.theme = scale, theme if theme in POPUP_THEMES else "dark"
        pal = self.view.palette()
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            pal.setColor(group, QPalette.ColorRole.Text, POPUP_THEMES[self.theme][2])
        self.view.setPalette(pal)
        self.update()

    def set_card(self, html: Optional[str], width: Optional[int] = None) -> None:
        from .card import styled_card
        self.html = html
        if not html:
            self.hide()
            return
        width = width or round(POPUP_WIDTH * self.scale)
        inner = width - 2 * POPUP_PAD
        self.view.setHtml(styled_card(html, self.scale, self.theme))
        self.view.document().setTextWidth(inner)
        h = int(math.ceil(self.view.document().size().height())) + 2
        self.resize(width, h + 2 * POPUP_PAD)
        self.view.setGeometry(POPUP_PAD, POPUP_PAD, inner, h)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.exclude_capture:
            self.excluded = exclude_from_capture(int(self.winId()), True)

    _MOUSE_EVENTS = {"press": QEvent.Type.MouseButtonPress, "double": QEvent.Type.MouseButtonDblClick,
                     "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}

    def send_mouse(self, kind: str, global_pos: QPointF) -> None:
        """Clic gauche simulé sur le texte de la fiche (souris sur le calque : le vrai curseur est figé) :
        « press », « double », « move » (bouton tenu) ou « release ». Liens et sélection marchent comme avec
        la vraie souris."""
        vp = self.view.viewport()
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        button = none if kind == "move" else left
        buttons = none if kind == "release" else left
        event = QMouseEvent(self._MOUSE_EVENTS[kind], QPointF(vp.mapFromGlobal(global_pos)), global_pos,
                            button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(vp, event)

    def selected_text(self) -> str:
        return self.view.textCursor().selectedText().replace(" ", "\n").replace(" ", "\n")

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        bg, edge, _text = POPUP_THEMES[self.theme]
        p.fillPath(path, bg)
        p.setPen(QPen(edge, 1))
        p.drawPath(path)
        p.end()


# Flèche classique de Windows, pointe en (0, 0), en pixels logiques
ARROW = ((0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12))


class PointerWindow(QWidget):
    """Pointeur d'Ukiyomi quand la souris est sur le calque : une flèche, là où serait la souris."""

    MARGIN = 2

    def __init__(self, exclude_capture: bool = True) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.exclude_capture = exclude_capture
        self.resize(14 + 2 * self.MARGIN, 22 + 2 * self.MARGIN)

    def place(self, tip: QPoint) -> None:
        """Met la pointe de la flèche sur `tip` (coordonnées globales Qt)."""
        self.move(tip - QPoint(self.MARGIN, self.MARGIN))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.exclude_capture:
            exclude_from_capture(int(self.winId()), True)   # ni dans la lecture, ni dans le guet du texte

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.MARGIN + 0.5, self.MARGIN + 0.5)
        p.setPen(QPen(QColor(0, 0, 0), 1.2))
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in ARROW]))
        p.end()


class Overlay(QWidget):
    def __init__(self, exclude_capture: bool = True) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.exclude_capture = exclude_capture
        self.excluded = False          # vrai si Windows a bien exclu le calque des captures
        self.show_boxes = False        # mise au point : dessine tous les cadres OCR
        self.page: Optional[Page] = None
        self._origin = (0, 0)          # origine physique de l'écran couvert
        self._dpr = 1.0
        self.hover: Optional[Char] = None
        self.span: list[Char] = []
        self.vertical = False
        self.copied = False            # surlignage vert : la sélection vient d'être copiée
        self.selecting = False         # surlignage bleu : sélection en cours
        self.popup = CardPopup(exclude_capture)
        self.pointer = PointerWindow(exclude_capture)
        self._banner: Optional[str] = None
        self._banner_timer = QTimer(self, singleShot=True, timeout=self._end_banner)

    # ------------------------------------------------------------ placement
    def cover(self, geometry, dpr: float, phys_origin: tuple[int, int]) -> None:
        """Couvre l'écran donné (géométrie Qt logique) dont l'origine physique est phys_origin."""
        self.setGeometry(geometry)
        self._dpr, self._origin = dpr or 1.0, phys_origin

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.exclude_capture:
            self.excluded = exclude_from_capture(int(self.winId()), True)
        self._sync_popup()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.popup.hide()
        self.pointer.hide()
        super().hideEvent(event)

    def to_widget(self, x: float, y: float) -> QPointF:
        return QPointF((x - self._origin[0]) / self._dpr, (y - self._origin[1]) / self._dpr)

    def global_point(self, x: float, y: float) -> QPointF:
        """Point physique de l'écran -> coordonnées globales de Qt."""
        return QPointF(self.geometry().topLeft()) + self.to_widget(x, y)

    # ------------------------------------------------------------ pointeur (souris sur le calque)
    def show_pointer(self, x: float, y: float) -> None:
        if not self.isVisible():
            return
        self.pointer.place(self.global_point(x, y).toPoint())
        if not self.pointer.isVisible():
            self.pointer.show()
            self.pointer.raise_()

    def hide_pointer(self) -> None:
        self.pointer.hide()

    def on_popup(self, x: float, y: float) -> bool:
        """Vrai si le point physique est sur la fiche affichée."""
        r = self.popup_rect()
        return bool(r is not None and self.popup.isVisible() and r.contains(self.to_widget(x, y)))

    def _poly(self, box: Box, grow: float = 0.0) -> QPolygonF:
        g = Box(box.cx, box.cy, box.w + 2 * grow, box.h + 2 * grow, box.rot)
        return QPolygonF([self.to_widget(x, y) for x, y in g.corners()])

    def _rect(self, chars: list[Char], grow: float = 2.0) -> QRectF:
        xs0, ys0, xs1, ys1 = zip(*(c.area.bounds() for c in chars))
        a = self.to_widget(min(xs0) - grow, min(ys0) - grow)
        b = self.to_widget(max(xs1) + grow, max(ys1) + grow)
        return QRectF(a, b)

    # ------------------------------------------------------------ état
    def set_page(self, page: Optional[Page]) -> None:
        self.page = page
        self.clear_hover()

    def clear_hover(self) -> None:
        self.hover, self.span, self.copied, self.selecting = None, [], False, False
        self.popup.set_card(None)
        self.update()

    def set_hover(self, hover: Optional[Char], span: list[Char], card: Optional[str], vertical: bool) -> None:
        self.hover, self.span, self.vertical = hover, span, vertical
        self.copied = self.selecting = False
        self.popup.set_card(card)
        self._sync_popup()
        self.update()

    def _sync_popup(self) -> None:
        """Place la fenêtre de la fiche à côté du mot (seulement si le calque est affiché)."""
        r = self.popup_rect()
        if r is None or not self.isVisible():
            self.popup.hide()
            return
        self.popup.move(self.mapToGlobal(r.topLeft().toPoint()))
        if not self.popup.isVisible():
            self.popup.show()
        self.popup.raise_()
        if self.pointer.isVisible():
            self.pointer.raise_()   # le pointeur reste au-dessus de la fiche

    def show_selection(self, span: list[Char], vertical: bool) -> None:
        """Surligne en bleu le texte en cours de sélection (sans fiche)."""
        self.set_hover(None, span, None, vertical)
        self.selecting = True
        self.update()

    def flash_copied(self, span: list[Char], vertical: bool) -> None:
        """Surligne en vert le texte qui vient d'être copié (sans fiche)."""
        self.set_hover(None, span, None, vertical)
        self.copied = True
        self.update()

    @property
    def has_popup(self) -> bool:
        return self.popup.html is not None

    def near_hover(self, x: float, y: float, margin_chars: float = 1.0) -> bool:
        """Vrai si le point physique est sur le mot surligné (ou tout près) ou sur la fiche."""
        chars = self.span or ([self.hover] if self.hover else [])
        p = self.to_widget(x, y)
        if chars:
            size = max(max(c.box.w, c.box.h) for c in chars) / self._dpr
            if self._rect(chars).adjusted(-size * margin_chars, -size * margin_chars,
                                          size * margin_chars, size * margin_chars).contains(p):
                return True
        r = self.popup_rect()
        return bool(r and r.adjusted(-6, -6, 6, 6).contains(p))

    def show_banner(self, text: Optional[str], ms: int = 0) -> None:
        self._banner = text
        self._banner_timer.stop()
        if text and ms:
            self._banner_timer.start(ms)
        self.update()

    def _end_banner(self) -> None:
        self._banner = None
        self.update()

    # ------------------------------------------------------------ dessin
    def popup_rect(self) -> Optional[QRectF]:
        """Emplacement de la fiche dans le repère du calque."""
        if self.popup.html is None:
            return None
        anchor_chars = self.span or ([self.hover] if self.hover else [])
        if not anchor_chars:
            return None
        size = QSizeF(self.popup.size())
        pos = place_popup(self._rect(anchor_chars), size, QRectF(self.rect()), self.vertical)
        return QRectF(pos, size)

    def render_all(self, painter: QPainter) -> None:
        """Rendu du calque et de la fiche sur un QPainter (mode démonstration, tests)."""
        flags = QWidget.RenderFlag.DrawChildren
        self.render(painter, QPoint(), QRegion(), flags)
        r = self.popup_rect()
        if r is not None:
            self.popup.render(painter, r.topLeft().toPoint(), QRegion(), flags)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.show_boxes and self.page:
            p.setPen(QPen(QColor(0, 200, 255, 90), 1))
            for b in self.page.blocks:
                for line in b.lines:
                    p.drawPolygon(self._poly(line.box))
        if self.span:
            for run in runs(self.span):
                r = self._rect(run)
                path = QPainterPath()
                path.addRoundedRect(r, 4, 4)
                fill, edge = ((COPIED_FILL, COPIED_EDGE) if self.copied else
                              (SELECT_FILL, SELECT_EDGE) if self.selecting else (SPAN_FILL, SPAN_EDGE))
                p.fillPath(path, fill)
                p.setPen(QPen(edge, 2))
                p.drawPath(path)
        elif self.hover:
            p.setPen(QPen(HOVER_EDGE, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(self._poly(self.hover.area, grow=2))
        if self._banner:
            f = p.font()
            f.setPointSizeF(11)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(self._banner)
            br = QRectF((self.width() - tw) / 2 - 14, 12, tw + 28, 30)
            path = QPainterPath()
            path.addRoundedRect(br, 15, 15)
            p.fillPath(path, QColor(26, 26, 32, 225))
            p.setPen(QColor(236, 236, 236))
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, self._banner)
        p.end()
