"""Calque transparent posé sur l'écran (surlignage du mot survolé) et fiche courte interactive.

Le calque laisse passer la souris et le clavier (il ne prend jamais le focus). La fiche, elle, est une
petite fenêtre séparée qui accepte la souris : on peut y sélectionner et copier du texte, et cliquer sur
« ＋ » pour ajouter le mot à Anki. Les deux peuvent être exclus des captures d'écran, ce qui permet de
relire l'écran sans les masquer.

Avec la souris sur le calque (mouse_layer.py), le vrai curseur est figé : un petit pointeur dessiné par
Ukiyomi le remplace, et les clics sur la fiche lui sont transmis par des évènements Qt simulés.
"""
from __future__ import annotations

import functools
import math
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QFontMetrics, QGuiApplication, QImage, QMouseEvent, QPainter,
                           QPainterPath, QPalette, QPen, QPolygonF, QRegion, QTextDocument)
from PySide6.QtWidgets import QApplication, QFrame, QTextBrowser, QWidget

from .model import Box, Char, Page
from .native import exclude_from_capture, keep_passive

POPUP_WIDTH = 420
POPUP_PAD = 10
POPUP_GAP = 8
# place à prévoir sous le mot pour la fiche dépliée (section des kanji) : hauteur mesurée × ROOM_FACTOR
# + ROOM_EXTRA pixels (× taille du texte), pour les kanji aux lectures ou aux sens plus longs que prévu
ROOM_FACTOR, ROOM_EXTRA = 1.15, 40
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
BANNER_BG = QColor(26, 26, 32, 225)        # messages : pastille sombre, sobre
BANNER_TEXT = QColor(236, 236, 236)
BANNER_WARN = QColor(255, 170, 0, 210)     # erreur : seulement un liseré ambre
BANNER_TOP = 12                            # sous le haut de la zone utile de l'écran (barre des menus du Mac…)
ICON_BACK = QColor(0x3A, 0x3D, 0x4A)       # cadre des boutons de la fiche, le même dans les deux thèmes
ICON_COLORS = {"play": QColor(0x8F, 0xC1, 0xFF), "add": QColor(0xFE, 0xFE, 0xFE), "open": QColor(0xCF, 0xE0, 0xFF)}
# ✓ (déjà dans Anki) et … (ajout en cours), sans cadre : posés sur le fond de la fiche, selon son thème
ICON_MARKS = {("done", "dark"): QColor(0x7F, 0xD3, 0x8A), ("done", "light"): QColor(0x1E, 0x7B, 0x34),
              ("busy", "dark"): QColor(0x9A, 0x9A, 0x9A), ("busy", "light"): QColor(0x66, 0x66, 0x66)}


def draw_pill(p: QPainter, rect: QRectF, text: str, warn: bool = False, wrap: bool = False) -> None:
    """Message dans une pastille arrondie (bandeau du calque : une ligne ; messages du Mac : `wrap`)."""
    path = QPainterPath()
    radius = min(15.0, rect.height() / 2)
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, BANNER_BG)
    if warn:
        p.setPen(QPen(BANNER_WARN, 1.5))
        p.drawPath(path)
    p.setPen(BANNER_TEXT)
    flags = Qt.AlignmentFlag.AlignCenter | (Qt.TextFlag.TextWordWrap if wrap else Qt.TextFlag.TextSingleLine)
    p.drawText(rect.adjusted(14, 0, -14, 0), flags, text)


@functools.lru_cache(maxsize=32)
def card_icon(name: str, size: int, ratio: float = 1.0, theme: str = "dark") -> QImage:
    """Bouton de la fiche (card.icon_button) : cadre arrondi de `size` pixels de côté, symbole au centre, dessiné
    à la netteté de l'écran (`ratio` : pixels physiques par pixel). ▶ écouter, ＋ ajouter, ↗ ouvrir dans Anki ;
    sans cadre, aux couleurs du thème : ✓ déjà dans Anki, … ajout en cours."""
    px = max(1, round(size * ratio))
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)   # pas de devicePixelRatio : la fiche la pose sur `size` pixels (balise)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(px / 22.0, px / 22.0)            # dessin sur une grille de 22 × 22, centre en (11, 11)
    mark = ICON_MARKS.get((name, theme if theme == "light" else "dark"))
    if mark is None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ICON_BACK)
        p.drawRoundedRect(QRectF(0, 0, 22, 22), 3, 3)
    color = mark or ICON_COLORS[name]
    if name == "done":    # ✓
        p.setPen(QPen(color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(6.0, 11.5), QPointF(9.5, 15.0), QPointF(16.0, 7.5)]))
    elif name == "busy":  # … : trois points
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for x in (6.5, 11.0, 15.5):
            p.drawEllipse(QPointF(x, 11.0), 1.4, 1.4)
    elif name == "play":    # ▶ : un peu à droite du milieu, à mi-chemin du centre de gravité (sinon il paraît à gauche)
        h = 10.0
        w = h * 0.9
        left = 11 - w / 2 + w / 12
        p.setBrush(color)
        p.setPen(QPen(color, 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolygon(QPolygonF([QPointF(left, 11 - h / 2), QPointF(left, 11 + h / 2), QPointF(left + w, 11)]))
    elif name == "add":   # ＋ : deux barres de même épaisseur
        bar, length = 2.2, 11.0
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addRect(QRectF(11 - length / 2, 11 - bar / 2, length, bar))
        path.addRect(QRectF(11 - bar / 2, 11 - length / 2, bar, length))
        p.fillPath(path, color)
    else:                 # ↗ : trait et pointe, centrés sur le cadre
        lo, hi, head = 6.5, 15.5, 5.5        # de (lo, hi) en bas à gauche à (hi, lo) en haut à droite
        p.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(lo, hi), QPointF(hi, lo))
        p.drawPolyline(QPolygonF([QPointF(hi - head, lo), QPointF(hi, lo), QPointF(hi, lo + head)]))
    p.end()
    return img


def place_popup(anchor: QRectF, size: QSizeF, area: QRectF, vertical: bool, room: float = 0.0) -> QPointF:
    """Position de la fiche : sous le mot (texte horizontal) ou à côté (texte vertical), sans sortir de l'écran.
    `room` : hauteur à prévoir sous le mot (fiche avec la section des kanji dépliée). Si elle n'y tient pas, la
    fiche se met d'emblée au-dessus du mot : un clic sur un kanji la fait grandir vers le haut, sans qu'elle saute
    sur le mot (la souris le quitterait et la fiche se fermerait)."""
    w, h = size.width(), size.height()
    if vertical:
        x = anchor.left() - POPUP_GAP - w
        if x < area.left():
            x = anchor.right() + POPUP_GAP
        y = anchor.top()
    else:
        x = anchor.left()
        y = anchor.bottom() + POPUP_GAP
        if y + max(h, room) > area.bottom() - 4:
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
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)   # Mac : visible, Ukiyomi jamais actif
        self.exclude_capture = exclude_capture
        self.excluded = False
        self.html: Optional[str] = None
        self.room = 0   # hauteur à prévoir sous le mot (fiche dépliée), voir set_card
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
        self.icon_ratio: Optional[float] = None   # écran de la fiche (Overlay.cover) : netteté de ses boutons

    def _add_icons(self, doc: QTextDocument) -> None:
        """Images des boutons ▶ ＋ ↗ et des marques ✓ … (card.icon_image), à la taille du texte, à la netteté de
        l'écran et au thème."""
        from .card import ICON_NAMES, ICON_SCHEME, icon_size
        size, ratio = icon_size(self.scale), self.icon_ratio or self.devicePixelRatioF() or 1.0
        for name in ICON_NAMES:
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(ICON_SCHEME + name),
                            card_icon(name, size, float(ratio), self.theme))

    def set_style(self, scale: float = 1.0, theme: str = "dark") -> None:
        """Taille du texte (1,15 = 115 %) et thème (« dark », « light ») de la fiche, choisis dans les réglages."""
        self.scale, self.theme = scale, theme if theme in POPUP_THEMES else "dark"
        pal = self.view.palette()
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            pal.setColor(group, QPalette.ColorRole.Text, POPUP_THEMES[self.theme][2])
        self.view.setPalette(pal)
        self.update()

    def set_card(self, html: Optional[str], width: Optional[int] = None, unfolded: Optional[str] = None) -> None:
        """`unfolded` : la même fiche avec la section des kanji dépliée ; sa hauteur (`room`) sert à placer la
        fiche là où elle tiendra encore une fois dépliée."""
        from .card import styled_card
        self.html = html
        self.room = 0
        if not html:
            self.hide()
            return
        width = width or round(POPUP_WIDTH * self.scale)
        inner = width - 2 * POPUP_PAD
        if unfolded:
            doc = QTextDocument()
            doc.setDocumentMargin(0)
            self._add_icons(doc)
            doc.setHtml(styled_card(unfolded, self.scale, self.theme))
            doc.setTextWidth(inner)
            # marge de sécurité : les vrais kanji ont souvent plus de lectures ou des sens plus longs que les
            # lectures factices mesurées ici (une ligne de plus par kanji, ou « reading of the whole word »)
            measured = math.ceil(doc.size().height()) + 2 + 2 * POPUP_PAD
            self.room = int(measured * ROOM_FACTOR + ROOM_EXTRA * self.scale)
        self._add_icons(self.view.document())
        self.view.setHtml(styled_card(html, self.scale, self.theme))
        self.view.document().setTextWidth(inner)
        h = int(math.ceil(self.view.document().size().height())) + 2
        self.resize(width, h + 2 * POPUP_PAD)
        self.view.setGeometry(POPUP_PAD, POPUP_PAD, inner, h)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        keep_passive(int(self.winId()))   # cliquée, elle ne prend pas la main au logiciel lu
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
        text = self.view.textCursor().selectedText().replace(" ", "\n").replace(" ", "\n")
        return text.replace("\ufffc", "")   # boutons (images) : rien à copier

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
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)   # Mac : visible, Ukiyomi jamais actif
        self.exclude_capture = exclude_capture
        self.resize(14 + 2 * self.MARGIN, 22 + 2 * self.MARGIN)

    def place(self, tip: QPoint) -> None:
        """Met la pointe de la flèche sur `tip` (coordonnées globales Qt)."""
        self.move(tip - QPoint(self.MARGIN, self.MARGIN))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        keep_passive(int(self.winId()))   # cliquée, elle ne prend pas la main au logiciel lu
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
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)   # Mac : visible, Ukiyomi jamais actif
        self.exclude_capture = exclude_capture
        self.excluded = False          # vrai si Windows a bien exclu le calque des captures
        self.show_boxes = False        # mise au point : dessine tous les cadres OCR
        self.page: Optional[Page] = None
        self._origin = (0, 0)          # origine physique de l'écran couvert
        self._dpr = 1.0
        self._top_inset = 0             # haut de l'écran pris par le système (voir cover)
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
        self.popup.icon_ratio = self._dpr   # la fiche s'affiche sur cet écran : ses boutons à sa netteté
        # haut de l'écran pris par le système (barre des menus du Mac, barre des tâches en haut) : le bandeau
        # se met dessous, sinon il serait caché
        screen = QGuiApplication.screenAt(geometry.center())
        self._top_inset = max(0, screen.availableGeometry().top() - geometry.top()) if screen else 0
        # partie de l'écran que la fiche peut occuper : sans la barre des tâches (ni la barre des menus du Mac),
        # qui la cacherait. Dans le repère du calque.
        avail = screen.availableGeometry().intersected(geometry) if screen else geometry
        self._usable = QRectF(avail.translated(-geometry.topLeft())) if not avail.isEmpty() else None

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        keep_passive(int(self.winId()))   # cliquée, elle ne prend pas la main au logiciel lu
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

    def set_hover(self, hover: Optional[Char], span: list[Char], card: Optional[str], vertical: bool,
                  unfolded: Optional[str] = None) -> None:
        """`unfolded` : la fiche avec la section des kanji dépliée (voir CardPopup.set_card)."""
        self.hover, self.span, self.vertical = hover, span, vertical
        self.copied = self.selecting = False
        self.popup.set_card(card, unfolded=unfolded)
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
    def popup_zone(self, margin: float = 6.0) -> Optional[tuple[int, int, int, int]]:
        """La fiche affichée en pixels physiques de l'écran (gauche, haut, largeur, hauteur), un peu agrandie."""
        r = self.popup_rect()
        if r is None or not self.popup.isVisible():
            return None
        r = r.adjusted(-margin, -margin, margin, margin)
        x, y = self._origin[0] + r.left() * self._dpr, self._origin[1] + r.top() * self._dpr
        return int(x), int(y), int(round(r.width() * self._dpr)), int(round(r.height() * self._dpr))

    def popup_rect(self) -> Optional[QRectF]:
        """Emplacement de la fiche dans le repère du calque."""
        if self.popup.html is None:
            return None
        anchor_chars = self.span or ([self.hover] if self.hover else [])
        if not anchor_chars:
            return None
        size = QSizeF(self.popup.size())
        area = QRectF(self.rect())
        usable = getattr(self, "_usable", None)
        if usable is not None and usable.width() >= size.width() + 8 and usable.height() >= size.height() + 8:
            area = usable
        pos = place_popup(self._rect(anchor_chars), size, area, self.vertical, self.popup.room)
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
            draw_pill(p, QRectF((self.width() - tw) / 2 - 15, BANNER_TOP + self._top_inset, tw + 30, 30),
                      self._banner)
        p.end()


class NoticeWindow(QWidget):
    """Message bref et discret en haut de l'écran où est la souris, sous la barre des menus : la même pastille que
    le bandeau du calque, qui s'efface seule. Sert aux messages d'Ukiyomi là où les notifications du système ne
    portent pas son nom (Mac). Ne prend ni la souris ni le focus, absent des captures d'écran."""

    MAX_WIDTH = 560

    def __init__(self) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.text, self.warn = "", False
        self._timer = QTimer(self, singleShot=True, timeout=self.hide)
        f = self.font()
        f.setPointSizeF(11)
        self.setFont(f)

    def show_text(self, text: str, warn: bool = False, ms: int = 3500) -> None:
        self.text, self.warn = text, warn
        fm = QFontMetrics(self.font())
        lines = fm.boundingRect(0, 0, self.MAX_WIDTH - 28, 10_000,
                                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), text)
        w, h = min(lines.width() + 30, self.MAX_WIDTH), max(lines.height() + 14, 30)   # +2 : jamais coupé
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.setGeometry(area.left() + (area.width() - w) // 2, area.top() + BANNER_TOP, w, h)
        self.show()
        self.raise_()
        self.update()
        self._timer.start(ms)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        keep_passive(int(self.winId()))   # cliquée, elle ne prend pas la main au logiciel lu
        exclude_from_capture(int(self.winId()), True)   # jamais lu par l'OCR, ni pris pour un texte changé

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_pill(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.text, self.warn, wrap=True)
        p.end()


_NOTICE: Optional[NoticeWindow] = None


def show_notice(text: str, warn: bool = False, ms: int = 3500) -> None:
    """Affiche un message bref (une seule fenêtre : le nouveau message remplace l'ancien)."""
    global _NOTICE
    if _NOTICE is None:
        _NOTICE = NoticeWindow()
    _NOTICE.show_text(text, warn, ms)
