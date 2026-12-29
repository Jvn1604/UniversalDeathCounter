"""
Transparent, always-on-top overlay window for OBS capture.

The overlay is a frameless, drag-movable widget showing the game name,
boss name, the count as "DEATH - 12" beside a skull badge that evolves every
10 deaths, and a "Session • Total" stats line. It supports four background modes:

* ``dark``   — semi-transparent card in the player's color (default near-black)
* ``chroma`` — solid chroma-key green (#00ff00) for OBS color-key filters
* ``image``  — the player's own picture, filling the card
* ``transparent`` — no background, just the text

Every visual aspect (colors, font, counter source, which lines are shown,
font size, opacity, corner roundness, text outline) is user-configurable
via Settings and applied live through :meth:`apply_display_settings`. The
window behavior and background come from
:class:`~src.overlay.capture_window.CaptureWindow`.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.capture_window import CaptureWindow
from src.overlay.designs import (
    DesignStyle,
    design_transform,
    is_design,
    paint_design,
)
from src.overlay.designs.drawing import picture_pixmap
from src.overlay.look import OverlayLook
from src.ui.skulls import SKULL_BODY, skull_pixmap
from src.utils.logger import get_logger

logger = get_logger(__name__)

_ALIGNMENTS = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
}
OVERLAY_WINDOW_TITLE = "DUDC Overlay"


class OverlayWindow(CaptureWindow):
    """
    A movable, resizable, OBS-friendly death counter overlay.

    Signals:
        menu_requested: Right-click at this screen position; the main window
            shows the overlay's menu (counting, look, position, settings).
            The menu is its own window, so OBS never captures it.
        settings_requested: Double-click: open the overlay's settings.
    """

    menu_requested = Signal(QPoint)
    settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(OVERLAY_WINDOW_TITLE, parent)

        self._design_key: tuple = ()
        self._design_art: QPixmap | None = None
        self._sized_for: tuple = ()  # (design, size) the window was last sized for
        self._flashing = False
        self._skull_art: QPixmap | None = None

        self._last_snapshot: CounterSnapshot | None = None
        # What's shown and how; the card's part of it goes to CaptureWindow.
        self._look = OverlayLook.from_settings(Settings())  # the defaults, until applied

        self.setMinimumSize(220, 110)
        self.resize(300, 160)

        self._build_ui()
        self._restyle()

    # ----------------------------------------------------------------
    # UI construction
    # ----------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = self._layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(2)

        self._game_label = QLabel("No Game Selected")
        self._boss_label = QLabel("")
        self._skull_label = QLabel()
        self._death_label = QLabel("DEATH - 0")
        self._caption_label = QLabel("THIS SESSION")
        self._stats_label = QLabel("")

        layout.addStretch(1)  # spare height goes around the lines, not between them
        layout.addWidget(self._game_label)
        layout.addWidget(self._boss_label)
        count_row = self._count_row = QHBoxLayout()
        count_row.setSpacing(10)
        count_row.addWidget(self._skull_label)
        count_row.addWidget(self._death_label)
        count_row.addStretch(1)
        layout.addLayout(count_row)
        layout.addWidget(self._caption_label)
        layout.addWidget(self._stats_label)
        layout.addStretch(1)

    def _restyle(self) -> None:
        """Re-apply all label styles for the current config (background: paintEvent)."""
        look = self._look
        secondary = look.secondary
        font = self.font_css()
        self.update()

        def small(size: int) -> str:
            return f"color: {secondary}; font-size: {round(size * look.small_scale)}px; {font}"

        self._game_label.setStyleSheet(f"font-weight: 600; {small(14)}")
        self._boss_label.setStyleSheet(small(13))
        style = look.count_style
        self._death_label.setTextFormat(
            Qt.TextFormat.RichText if style.needs_html() else Qt.TextFormat.PlainText
        )
        self._death_label.setStyleSheet(
            f"color: {look.text_color}; font-size: {look.font_size}px; "
            f"font-weight: {800 if style.bold else 500}; "
            f"letter-spacing: {style.letter_spacing}px; {font}"
        )
        pad = look.padding
        self._layout.setContentsMargins(pad, max(4, pad * 3 // 4), pad, max(4, pad * 3 // 4))
        self._caption_label.setStyleSheet(f"letter-spacing: 2px; {small(11)}")
        self._stats_label.setStyleSheet(small(12))
        self.apply_outline(
            (
                self._game_label,
                self._boss_label,
                self._death_label,
                self._caption_label,
                self._stats_label,
                self._skull_label,
            )
        )

        self._game_label.setVisible(look.show_game)
        self._boss_label.setVisible(look.show_boss and bool(look.boss))
        self._stats_label.setVisible(look.show_stats)
        self._skull_label.setVisible(look.show_skull)
        self._caption_label.setVisible(look.show_caption)
        self._death_label.setVisible(True)  # a drawn design hides it
        align = _ALIGNMENTS.get(look.align, Qt.AlignmentFlag.AlignLeft)
        for label in (self._game_label, self._boss_label, self._caption_label, self._stats_label):
            label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        # The skull + number row: stretch on the side(s) away from the alignment.
        row = self._count_row
        while row.count():
            row.takeAt(0)
        if look.align in ("center", "right"):
            row.addStretch(1)
        row.addWidget(self._skull_label)
        row.addWidget(self._death_label)
        if look.align in ("center", "left"):
            row.addStretch(1)
        if is_design(look.design):  # the design draws everything itself
            for label in (self._game_label, self._boss_label, self._skull_label,
                          self._death_label, self._caption_label, self._stats_label):
                label.setVisible(False)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)  # the card, picture or nothing behind
        if is_design(self._look.design):
            painter = QPainter(self)
            # The finished pictures fade, as on the stream page: fading each
            # shape as it's drawn would let the ones under it show through.
            painter.setOpacity(self._look.art_opacity)
            painter.drawPixmap(0, 0, self._design_pixmap())
            painter.end()
        if self._flashing:  # an auto-counted death: a red ring for a moment
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#ff3d55"), 5))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 14, 14)
            painter.end()

    def flash(self) -> None:
        """Show that an auto-counted death landed (a red ring, briefly)."""
        if not self.isVisible() or self._flashing:
            return
        self._flashing = True
        self.update()
        QTimer.singleShot(700, self._end_flash)

    def _end_flash(self) -> None:
        self._flashing = False
        self.update()

    def _design_rect(self) -> QRectF:
        """Inside the card. A window made very small keeps most of its room for the design."""
        pad = min(self._look.art_padding, self.width() // 6, self.height() // 6)
        return QRectF(self.rect()).adjusted(pad, pad, -pad, -pad)

    def design_transform(self) -> QTransform:
        """From the drawn design's canvas to this window."""
        return design_transform(self._design_rect(), self._look.design, self._look.lines())

    def _design_pixmap(self) -> QPixmap:
        """
        The drawn design, painted once per change (count, size, look) and then
        only copied: repaints from moving or other windows cost next to nothing.
        """
        ratio = self.devicePixelRatioF()
        look = self._look
        lines, inside = look.lines(), self._design_rect()
        key = (look.design, look.count_style.word, look.number, look.show_skull,
               look.design_style, lines, inside.x(), self.width(), self.height(), ratio)
        if key != self._design_key or self._design_art is None:
            art = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            art.setDevicePixelRatio(ratio)
            art.fill(Qt.GlobalColor.transparent)
            painter = QPainter(art)
            paint_design(painter, inside, look.design, look.count_style.word, look.number,
                         skull=look.show_skull, style=look.design_style, lines=lines)
            painter.end()
            self._design_key, self._design_art = key, art
        return self._design_art

    @property
    def look(self) -> OverlayLook:
        """What the overlay shows now, as plain values."""
        return self._look

    @property
    def design(self) -> str:
        return self._look.design

    @property
    def design_style(self) -> DesignStyle:
        return self._look.design_style

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.menu_requested.emit(event.globalPos())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.settings_requested.emit()
        super().mouseDoubleClickEvent(event)

    # ----------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------
    def apply_display_settings(self, settings: Settings) -> None:
        """Apply the overlay's settings live."""
        self._look = look = OverlayLook.from_settings(settings)  # counts: update_counters below
        self.apply_card(look)
        grow = self._fit_design()
        self._restyle()
        if self._last_snapshot is not None:
            self.update_counters(self._last_snapshot)
        if grow:
            self._grow_to_fit()

    def _fit_design(self) -> bool:
        """
        A design's size follows Number size, its lines and background. Only when one of
        those changes, so a size the player dragged to stays until then. True if the card should
        grow to fit its text (once that's in place).
        """
        design, size = self._look.design, self._look.font_size
        if not is_design(design):
            self.setMinimumSize(220, 110)
            before, self._sized_for = self._sized_for, ("classic", size)
            return bool(before) and before != self._sized_for
        self.setMinimumSize(60, 24)
        wanted = (design, self._look.design_size)
        if self._sized_for != wanted:
            self._sized_for = wanted
            self.resize(*self._look.design_size)
        return False

    def count_text(self) -> str:
        """The count as shown, as plain text (e.g. ``DEATH - 12``)."""
        return self._look.count_style.plain(self._look.number)

    def update_counters(self, snapshot: CounterSnapshot) -> None:
        """
        Refresh the overlay's displayed text from a counter snapshot.

        Args:
            snapshot: The latest counter state.
        """
        self._last_snapshot = snapshot
        look = self._look = self._look.showing(snapshot)
        self._game_label.setText(look.game)
        self._boss_label.setText(look.boss)
        style = look.count_style
        self._death_label.setText(
            style.html(look.number, look.font_size) if style.needs_html()
            else style.plain(look.number)
        )
        if look.show_skull:
            art = self._own_skull(look) or skull_pixmap(
                look.number, look.skull_px, SKULL_BODY, look.text_color,
                self.devicePixelRatioF(),
            )
            if art is not self._skull_art:  # only when the tier, size or color changes
                self._skull_art = art
                self._skull_label.setPixmap(art)
        self._caption_label.setText(look.caption)
        self._stats_label.setText(look.stats)
        if is_design(look.design):
            self.update()
            return
        self._boss_label.setVisible(look.show_boss and bool(look.boss))  # no empty line

    def _own_skull(self, look: OverlayLook) -> QPixmap | None:
        """The player's picture in place of the skull (classic card), if they chose one."""
        if is_design(look.design):
            return None
        return picture_pixmap(
            look.design_style.picture("skull"), look.skull_px, self.devicePixelRatioF())

    def _grow_to_fit(self) -> None:
        """
        Wide or tall enough for what's shown; never smaller than the player made it.
        Only after they changed the size or design: on a start or a death it would
        move an overlay that's already placed in OBS.
        """
        self._layout.activate()
        needed = self._layout.sizeHint()
        if needed.width() > self.width() or needed.height() > self.height():
            self.resize(self.size().expandedTo(needed))
