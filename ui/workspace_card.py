"""Paint a card and its shadow without compositing the live editor or PTY."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget


class WorkspaceCard(QWidget):
    def set_surface(self, surface, border, dark):
        self.surface = QColor(surface)
        self.border = QColor(border)
        self.shadow_alpha = 15 if dark else 7
        self.update()

    def paintEvent(self, event):
        if not hasattr(self, "surface"):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = QRectF(self.rect()).adjusted(4.5, 1.5, -4.5, -6.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, self.shadow_alpha))
        for spread in (4, 3, 2, 1):
            shadow = face.translated(0, 2).adjusted(-spread, -spread / 2, spread, spread)
            painter.drawRoundedRect(shadow, 13 + spread, 13 + spread)
        painter.setBrush(self.surface)
        painter.setPen(QPen(self.border, 1))
        painter.drawRoundedRect(face, 13, 13)
