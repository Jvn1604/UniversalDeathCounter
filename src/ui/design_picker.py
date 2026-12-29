"""
The overlay designs as pictures to click (Settings → Overlay → Design).

The choice itself stays in the settings page's combo box: a click picks its
entry, and the pictures follow it, however it was changed.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from src.core.counter_manager import CounterSnapshot
from src.overlay.designs import DESIGNS, is_design, paint_design
from src.overlay.overlay_window import OverlayWindow

_WIDTH, _HEIGHT, _COLUMNS = 210, 118, 3
_DEATHS = 47  # what the pictures count


def _picture(design: str, ratio: float) -> QPixmap:
    """The design over a plain evening scene, as viewers would see it."""
    art = QPixmap(round(_WIDTH * ratio), round(_HEIGHT * ratio))
    art.setDevicePixelRatio(ratio)
    art.fill(Qt.GlobalColor.transparent)
    painter = QPainter(art)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, _WIDTH, _HEIGHT), 9, 9)
    painter.setClipPath(shape)
    sky = QLinearGradient(0, 0, _WIDTH, _HEIGHT)
    sky.setColorAt(0, QColor("#33415c"))
    sky.setColorAt(1, QColor("#6d5a63"))
    painter.fillRect(QRectF(0, 0, _WIDTH, _HEIGHT), sky)
    inside = QRectF(8, 6, _WIDTH - 16, _HEIGHT - 12)
    if is_design(design):
        paint_design(painter, inside, design, "DEATH", _DEATHS)
    else:
        # No deleteLater(): Python frees a window without a parent; both would crash.
        card = OverlayWindow()
        card.resize(220, 124)
        card.update_counters(CounterSnapshot("Elden Ring", "Margit", 12, _DEATHS, 9))
        painter.drawPixmap(inside, card.grab(), QRectF())
    painter.end()
    return art


class _DesignCard(QFrame):
    """One design: its picture and name."""

    chosen = Signal()

    def __init__(self, design: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ThemeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # Tab reaches it; Enter picks it
        self.setAccessibleName(f"{label} overlay design")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        picture = QLabel()
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        picture.setPixmap(_picture(design, self.devicePixelRatioF()))
        name = QLabel(label)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setStyleSheet("font-weight: 700;")
        layout.addWidget(picture)
        layout.addWidget(name)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit()
            return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.chosen.emit()
        super().mouseReleaseEvent(event)


class DesignPicker(QWidget):
    """Every design as a picture; ``combo`` (the designs, in order) holds the choice."""

    def __init__(self, combo: QComboBox, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.cards: list[_DesignCard] = []
        for index, (design, label) in enumerate(DESIGNS):
            card = _DesignCard(design, label)
            card.chosen.connect(lambda i=index: combo.setCurrentIndex(i))
            self.cards.append(card)
            grid.addWidget(card, index // _COLUMNS, index % _COLUMNS)
        combo.currentIndexChanged.connect(self._show_chosen)
        self._show_chosen(combo.currentIndex())

    def _show_chosen(self, chosen: int) -> None:
        for index, card in enumerate(self.cards):
            card.set_selected(index == chosen)
