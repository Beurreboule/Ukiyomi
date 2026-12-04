"""Sélection à la souris de la zone fixe à lire (par ex. la boîte de dialogue d'un jeu)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .i18n import tr

MIN_SIZE = 20  # pixels : en dessous, on considère que c'est un clic, pas une zone


def to_physical(rect: QRect, dpr: float, origin: tuple[int, int]) -> tuple[int, int, int, int]:
    return (int(round(origin[0] + rect.x() * dpr)), int(round(origin[1] + rect.y() * dpr)),
            int(round(rect.width() * dpr)), int(round(rect.height() * dpr)))


class RegionPicker(QWidget):
    """Voile sombre plein écran : on trace un rectangle ; Échap annule."""
    picked = Signal(object)  # (gauche, haut, largeur, hauteur) physiques, ou None si annulé

    def __init__(self, geometry: QRect, dpr: float, phys_origin: tuple[int, int],
                 current: Optional[tuple[int, int, int, int]] = None) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)   # Mac : visible même inactif
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(geometry)
        self._dpr, self._origin = dpr or 1.0, phys_origin
        self._a: Optional[QPoint] = None
        self._b: Optional[QPoint] = None
        self._current = self._from_physical(current) if current else None
        self._done = False

    def _from_physical(self, r) -> QRect:
        return QRect(int((r[0] - self._origin[0]) / self._dpr), int((r[1] - self._origin[1]) / self._dpr),
                     int(r[2] / self._dpr), int(r[3] / self._dpr))

    def selection(self) -> Optional[QRect]:
        if self._a is None or self._b is None:
            return None
        return QRect(self._a, self._b).normalized()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from .native import bring_to_front
        bring_to_front()   # Échap et clic droit pour annuler : la zone à dessiner prend le clavier
        self.activateWindow()
        self.raise_()
        self.setFocus()

    def _finish(self, result) -> None:
        if not self._done:
            self._done = True
            self.picked.emit(result)
        self.close()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.RightButton:
            self._finish(None)
            return
        self._a = self._b = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._a is not None:
            self._b = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        sel = self.selection()
        if sel is not None and sel.width() >= MIN_SIZE and sel.height() >= MIN_SIZE:
            self._finish(to_physical(sel, self._dpr, self._origin))
        else:
            self._a = self._b = None
            self.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self._finish(None)

    def closeEvent(self, e) -> None:  # noqa: N802
        if not self._done:
            self._done = True
            self.picked.emit(None)
        super().closeEvent(e)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 120))
        sel = self.selection() or self._current
        if sel is not None:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(sel, QColor(255, 255, 255, 6))  # quasi transparent mais reçoit encore la souris
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor(255, 196, 0) if self.selection() else QColor(255, 255, 255, 140), 2,
                          Qt.PenStyle.SolidLine if self.selection() else Qt.PenStyle.DashLine))
            p.drawRect(sel)
            if self.selection():
                w, h = int(sel.width() * self._dpr), int(sel.height() * self._dpr)
                p.drawText(sel.bottomRight() + QPoint(-90, 18), f"{w} × {h}")
        f = p.font()
        f.setPointSizeF(13)
        p.setFont(f)
        hint = tr("Draw the area to read (for example the dialogue box) · Esc or right-click to cancel")
        tw = p.fontMetrics().horizontalAdvance(hint)
        box = QRectF((self.width() - tw) / 2 - 16, 24, tw + 32, 36)
        p.fillRect(box, QColor(26, 26, 32, 230))
        p.setPen(QColor(236, 236, 236))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, hint)
        p.end()
