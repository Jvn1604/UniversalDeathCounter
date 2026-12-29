"""
The overlay designs as pictures to click (Settings → Overlay → Design).

The choice itself stays in the settings page's combo box: a click picks its
entry, and the pictures follow it, however it was changed.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.designs import DESIGNS, is_design, paint_design
from src.overlay.looks import Look
from src.overlay.overlay_window import OverlayWindow
from src.utils.constants import SETTING_OVERLAY_DESIGN

_WIDTH, _HEIGHT, _COLUMNS = 210, 118, 3
_DEATHS = 47  # what the pictures count
_SNAPSHOT = CounterSnapshot("Elden Ring", "Margit", 12, _DEATHS, 9)


def _scene(ratio: float) -> QPixmap:
    """A plain evening scene for the overlay to lie over."""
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
    painter.end()
    return art


def _picture(design: str, ratio: float) -> QPixmap:
    """The design as it comes, as viewers would see it."""
    art = _scene(ratio)
    painter = QPainter(art)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    inside = QRectF(8, 6, _WIDTH - 16, _HEIGHT - 12)
    if is_design(design):
        paint_design(painter, inside, design, "DEATH", _DEATHS)
    else:
        # No deleteLater(): Python frees a window without a parent; both would crash.
        card = OverlayWindow()
        card.resize(220, 124)
        card.update_counters(_SNAPSHOT)
        painter.drawPixmap(inside, card.grab(), QRectF())
    painter.end()
    return art


def look_picture(look: Look, ratio: float) -> QPixmap:
    """A saved look, as the overlay shows it."""
    window = OverlayWindow()
    window.apply_display_settings(Settings({**look.values, SETTING_OVERLAY_DESIGN: look.design}))
    window.update_counters(_SNAPSHOT)
    if not is_design(look.design):
        window.resize(window.layout().sizeHint())
    art = _scene(ratio)
    painter = QPainter(art)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    size = QSizeF(window.size()).scaled(
        _WIDTH - 16, _HEIGHT - 12, Qt.AspectRatioMode.KeepAspectRatio)
    place = QRectF((_WIDTH - size.width()) / 2, (_HEIGHT - size.height()) / 2,
                   size.width(), size.height())
    painter.drawPixmap(place, window.grab(), QRectF())
    painter.end()
    return art


class _DesignCard(QFrame):
    """One design or saved look: its picture and name."""

    chosen = Signal()

    def __init__(self, picture_of: QPixmap, label: str, parent: QWidget | None = None) -> None:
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
        picture.setPixmap(picture_of)
        name = QLabel()
        name.setTextFormat(Qt.TextFormat.PlainText)  # a saved look's name, as typed
        name.setText(label)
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
    """
    Every design as a picture, then the player's saved looks (:meth:`show_looks`);
    ``combo`` (the same, in the same order) holds the choice.
    """

    def __init__(self, combo: QComboBox, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._combo = combo
        grid = self._grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.cards: list[_DesignCard] = []
        for design, label in DESIGNS:
            self._add(_DesignCard(_picture(design, self.devicePixelRatioF()), label))
        self._shown_looks: list[tuple[str, Look]] = []
        combo.currentIndexChanged.connect(self._show_chosen)
        self._show_chosen(combo.currentIndex())

    def _add(self, card: _DesignCard) -> None:
        index = len(self.cards)
        card.chosen.connect(lambda: self._combo.setCurrentIndex(index))
        self.cards.append(card)
        self._grid.addWidget(card, index // _COLUMNS, index % _COLUMNS)

    def show_looks(self, looks: list[tuple[str, Look]]) -> None:
        """The player's saved looks (name, look), after the designs."""
        if looks != self._shown_looks:
            self._shown_looks = looks
            for card in self.cards[len(DESIGNS):]:
                self._grid.removeWidget(card)
                card.hide()
                card.deleteLater()
            del self.cards[len(DESIGNS):]
            for name, look in looks:
                self._add(_DesignCard(look_picture(look, self.devicePixelRatioF()), name))
        self._show_chosen(self._combo.currentIndex())

    def _show_chosen(self, chosen: int) -> None:
        for index, card in enumerate(self.cards):
            card.set_selected(index == chosen)
