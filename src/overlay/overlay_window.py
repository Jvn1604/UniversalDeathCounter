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
window behavior and background are shared with the speedrun timer through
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
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from src.core.counter_manager import CounterSnapshot
from src.overlay.capture_window import (
    CHROMA_GREEN,
    DEFAULT_CARD_COLOR,
    CaptureWindow,
    available_screen_rects,
)
from src.overlay.count_text import CountStyle
from src.overlay.designs import (
    DesignStyle,
    design_size,
    is_design,
    paint_design,
    style_from_settings,
)
from src.ui.skulls import TIERS, skull_pixmap, tier_index
from src.utils.constants import (
    DEFAULT_COUNTER_SOURCE,
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

# Re-exported for existing importers.
__all__ = ["CHROMA_GREEN", "DEFAULT_CARD_COLOR", "OverlayWindow", "available_screen_rects"]

_CAPTIONS = {
    "session": "THIS SESSION", "boss": "THIS BOSS", "total": "ALL-TIME", "run": "THIS RUN",
    "save": "IN-GAME",
}
_SKULL_BODY = "#ececf1"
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

        # Overlay-only configuration (updated via apply_display_settings)
        self._font_size = 24
        self._counter_source = "session"
        self._show_game = True
        self._show_boss = True
        self._show_stats = True
        self._show_skull = True
        self._show_caption = True
        self._count_style = CountStyle()
        self._padding = 16
        self._skull_size = 150  # % of the number's size
        self._align = "left"
        self._design = "classic"  # or a drawn design (src/overlay/designs.py)
        self._design_style = DesignStyle()
        self._design_key: tuple = ()
        self._design_art: QPixmap | None = None
        self._sized_for: tuple = ()  # (design, number size) the window was last sized for
        self._flashing = False
        self._skull_art: QPixmap | None = None

        self._last_snapshot: CounterSnapshot | None = None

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

    def _restyle(self) -> None:
        """Re-apply all label styles for the current config (background: paintEvent)."""
        secondary = self.secondary_color()
        font = self.font_css()
        self.update()

        self._game_label.setStyleSheet(
            f"color: {secondary}; font-size: 13px; font-weight: 500; {font}"
        )
        self._boss_label.setStyleSheet(f"color: {secondary}; font-size: 12px; {font}")
        style = self._count_style
        self._death_label.setTextFormat(
            Qt.TextFormat.RichText if style.needs_html() else Qt.TextFormat.PlainText
        )
        self._death_label.setStyleSheet(
            f"color: {self._text_color}; font-size: {self._font_size}px; "
            f"font-weight: {800 if style.bold else 500}; "
            f"letter-spacing: {style.letter_spacing}px; {font}"
        )
        pad = self._padding
        self._layout.setContentsMargins(pad, max(4, pad * 3 // 4), pad, max(4, pad * 3 // 4))
        self._caption_label.setStyleSheet(
            f"color: {secondary}; font-size: 10px; letter-spacing: 2px; {font}"
        )
        self._stats_label.setStyleSheet(f"color: {secondary}; font-size: 11px; {font}")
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

        self._game_label.setVisible(self._show_game)
        self._boss_label.setVisible(self._show_boss)
        self._stats_label.setVisible(self._show_stats)
        self._skull_label.setVisible(self._show_skull)
        self._caption_label.setVisible(self._show_caption)
        self._death_label.setVisible(True)  # a drawn design hides it
        align = _ALIGNMENTS.get(self._align, Qt.AlignmentFlag.AlignLeft)
        for label in (self._game_label, self._boss_label, self._caption_label, self._stats_label):
            label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        # The skull + number row: stretch on the side(s) away from the alignment.
        row = self._count_row
        while row.count():
            row.takeAt(0)
        if self._align in ("center", "right"):
            row.addStretch(1)
        row.addWidget(self._skull_label)
        row.addWidget(self._death_label)
        if self._align in ("center", "left"):
            row.addStretch(1)
        if is_design(self._design):  # the design draws everything itself
            for label in (self._game_label, self._boss_label, self._skull_label,
                          self._death_label, self._caption_label, self._stats_label):
                label.setVisible(False)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not is_design(self._design):
            super().paintEvent(event)
        else:
            painter = QPainter(self)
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

    def _design_pixmap(self) -> QPixmap:
        """
        The drawn design, painted once per change (count, size, look) and then
        only copied: repaints from moving or other windows cost next to nothing.
        """
        ratio = self.devicePixelRatioF()
        opacity = max(0.1, min(1.0, self._opacity))
        key = (self._design, self._count_style.word, getattr(self, "_big_number", 0),
               self._show_skull, self._design_style, self.width(), self.height(), ratio, opacity)
        if key != self._design_key or self._design_art is None:
            art = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            art.setDevicePixelRatio(ratio)
            # Alpha 1, not 0: fully clear pixels would let clicks fall through.
            art.fill(QColor(0, 0, 0, 1))
            painter = QPainter(art)
            painter.setOpacity(opacity)  # a design draws its own card: Opacity fades all of it
            paint_design(painter, QRectF(0, 0, self.width(), self.height()), self._design,
                         self._count_style.word, getattr(self, "_big_number", 0),
                         skull=self._show_skull, style=self._design_style)
            painter.end()
            self._design_key, self._design_art = key, art
        return self._design_art

    @property
    def design(self) -> str:
        return self._design

    @property
    def design_style(self) -> DesignStyle:
        return self._design_style

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.menu_requested.emit(event.globalPos())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.settings_requested.emit()
        super().mouseDoubleClickEvent(event)

    # ----------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------
    def apply_display_settings(self, settings: dict[str, str]) -> None:
        """
        Apply overlay-related settings (from the settings table) live.

        Args:
            settings: Full settings dict from ``Database.get_all_settings``.
        """
        self.apply_style_settings(settings)
        self._font_size = int(settings.get(SETTING_OVERLAY_FONT_SIZE, "24"))
        self._counter_source = settings.get(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE)
        self._show_game = settings.get(SETTING_OVERLAY_SHOW_GAME, "true") == "true"
        self._show_boss = settings.get(SETTING_OVERLAY_SHOW_BOSS, "true") == "true"
        self._show_stats = settings.get(SETTING_OVERLAY_SHOW_STATS, "true") == "true"
        self._show_skull = settings.get(SETTING_OVERLAY_SHOW_SKULL, "true") == "true"
        self._show_caption = settings.get(SETTING_OVERLAY_SHOW_CAPTION, "true") == "true"
        self._count_style = CountStyle.from_settings(settings)
        try:
            self._padding = min(max(int(settings.get(SETTING_OVERLAY_PADDING, "16")), 0), 60)
            self._skull_size = min(
                max(int(settings.get(SETTING_OVERLAY_SKULL_SIZE, "150")), 50), 300
            )
        except ValueError:
            self._padding, self._skull_size = 16, 150
        self._align = settings.get(SETTING_OVERLAY_ALIGN, "left")
        self._design = settings.get(SETTING_OVERLAY_DESIGN, "classic")
        self._design_style = style_from_settings(settings)
        self._fit_design()
        self._restyle()
        if self._last_snapshot is not None:
            self.update_counters(self._last_snapshot)

    def _fit_design(self) -> None:
        """
        A design's size follows Number size. Only when that or the design changes,
        so a size the player dragged to stays until then.
        """
        if not is_design(self._design):
            self.setMinimumSize(220, 110)
            self._sized_for = ()
            return
        self.setMinimumSize(60, 24)
        if self._sized_for != (self._design, self._font_size):
            self._sized_for = (self._design, self._font_size)
            self.resize(*design_size(self._design, self._font_size))

    def count_text(self) -> str:
        """The count as shown, as plain text (e.g. ``DEATH - 12``)."""
        return self._count_style.plain(getattr(self, "_big_number", 0))

    def update_counters(self, snapshot: CounterSnapshot) -> None:
        """
        Refresh the overlay's displayed text from a counter snapshot.

        Args:
            snapshot: The latest counter state.
        """
        self._last_snapshot = snapshot
        big_number = snapshot.count_for(self._counter_source)

        self._game_label.setText(snapshot.game_name or "No Game Selected")
        self._boss_label.setText(snapshot.boss_name or "")
        self._big_number = big_number
        style = self._count_style
        self._death_label.setText(
            style.html(big_number, self._font_size) if style.needs_html()
            else style.plain(big_number)
        )
        caption = _CAPTIONS.get(self._counter_source, "DEATHS")
        if self._show_skull:
            caption += f"  ·  {TIERS[tier_index(big_number)].name.upper()}"
            art = skull_pixmap(
                big_number,
                round(self._font_size * self._skull_size / 100),
                _SKULL_BODY,
                self._text_color,
                self.devicePixelRatioF(),
            )
            if art is not self._skull_art:  # only when the tier, size or color changes
                self._skull_art = art
                self._skull_label.setPixmap(art)
        self._caption_label.setText(caption)
        self._stats_label.setText(
            f"Session {snapshot.session_deaths}  •  All-time {snapshot.total_deaths}"
        )
        if is_design(self._design):
            self.update()
