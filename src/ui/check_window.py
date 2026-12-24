"""
Check Detection (Detection page): why a death wasn't counted, and a button that fixes it.

Shows the :class:`~src.detection.checkup.Finding` over a small graph of how alike the
screen was to the saved death screen in the last minutes. It follows along while open.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from src.detection.checkup import (
    ACTION_CAPTURE,
    ACTION_RESUME,
    ACTION_SETUP,
    KEEP_SECONDS,
    Finding,
    ScoreHistory,
)
from src.ui import icons
from src.ui.dashboard import color

ACTION_LOWER = "lower"
_BUTTONS = {
    ACTION_SETUP: (" Set Up Detection…", "wand-sparkles"),
    ACTION_CAPTURE: (" Capture Screen", "camera"),
    ACTION_RESUME: (" Resume Auto-detect", "play"),
}
_REFRESH_MS = 1000


class CheckDetectionDialog(QDialog):
    """One finding, the graph behind it and what to do; ``choice`` is the button clicked."""

    def __init__(self, look: Callable[[], tuple[Finding, str, float | None]],
                 history: ScoreHistory, parent: QWidget | None = None) -> None:
        """
        Args:
            look: The finding now, auto-detect's status line, and the threshold
                (None: this way of counting has no likeness to draw).
        """
        super().__init__(parent)
        self.setWindowTitle("Check Detection")
        self.setMinimumWidth(560)
        self.choice = ""  # ``ACTION_*``
        self.finding = Finding("", "")
        self._look = look

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        self._title = QLabel()
        self._title.setObjectName("TitleLabel")
        self._title.setWordWrap(True)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._status = QLabel()
        self._status.setObjectName("Muted")
        self._status.setWordWrap(True)
        self._graph = ScoreGraph(history)
        for widget in (self._title, self._text, self._graph, self._status):
            layout.addWidget(widget)
        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()
        self._lower_button = QPushButton()
        self._lower_button.clicked.connect(lambda: self._choose(ACTION_LOWER))
        self._action_button = QPushButton()
        self._action_button.setObjectName("AccentButton")
        self._action_button.clicked.connect(lambda: self._choose(self.finding.action))
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        for button in (close, self._lower_button, self._action_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)

        self.refresh()
        timer = QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(_REFRESH_MS)

    def refresh(self) -> None:
        finding, status, needed = self._look()
        if finding != self.finding:  # unchanged: leave a button being clicked alone
            self.finding = finding
            self._title.setText(finding.title)
            self._text.setText(finding.text)
            text, icon = _BUTTONS.get(finding.action, ("", ""))
            self._action_button.setVisible(bool(text))
            if text:
                self._action_button.setText(text)
                icons.set_icon(self._action_button, icon, icons.ACCENT, size=16)
            self._lower_button.setVisible(finding.lower_to is not None)
            if finding.lower_to is not None:
                self._lower_button.setText(f"Count From {round(finding.lower_to * 100)}%")
        self._status.setText(f"Status: {status}")
        self._graph.setVisible(needed is not None)
        if needed is not None:
            self._graph.show_scores(needed)

    def _choose(self, action: str) -> None:
        self.choice = action
        self.accept()


class ScoreGraph(QWidget):
    """The scores of the last minutes, the line they must reach, and the counted deaths."""

    def __init__(self, history: ScoreHistory) -> None:
        super().__init__()
        self._history = history
        self._needed = 0.0
        self.setMinimumHeight(170)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(560, 170)

    def show_scores(self, needed: float) -> None:
        self._needed = needed
        best = max((score for _at, score in self._history.scores), default=0.0)
        self.setAccessibleName(
            f"Match over the last 10 minutes: best {int(best * 100)}%, "
            f"counts at {round(needed * 100)}%, {len(self._history.deaths)} counted")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        muted, accent = QColor(color("muted")), QColor(color("accent"))
        green = QColor("#157a41" if color("light") else "#3ad07a")
        plot = QRectF(38, 8, self.width() - 46, self.height() - 34)
        now = time.monotonic()

        def spot(at: float, score: float) -> QPointF:
            age = min(max((now - at) / KEEP_SECONDS, 0.0), 1.0)
            return QPointF(plot.right() - age * plot.width(),
                           plot.bottom() - min(max(score, 0.0), 1.0) * plot.height())

        painter.setPen(QPen(QColor(color("track")), 1))
        for level in (0.0, 0.5, 1.0):
            painter.drawLine(spot(now - KEEP_SECONDS, level), spot(now, level))
        painter.setPen(QPen(green, 1, Qt.PenStyle.DashLine))
        line = spot(now, self._needed).y()
        painter.drawLine(QPointF(plot.left(), line), QPointF(plot.right(), line))
        painter.drawText(QRectF(0, line - 8, plot.left() - 5, 16),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         f"{round(self._needed * 100)}%")
        painter.setPen(muted)
        labels = QRectF(plot.left(), plot.bottom() + 6, plot.width(), 16)
        painter.drawText(labels, Qt.AlignmentFlag.AlignLeft, "10 minutes ago")
        painter.drawText(labels, Qt.AlignmentFlag.AlignRight, "now")
        painter.drawText(labels, Qt.AlignmentFlag.AlignCenter, "Green dots: counted deaths")

        painter.setPen(QPen(accent, 1.5))
        stretch: list[QPointF] = []
        before = None
        for at, score in self._history.scores:
            if before is not None and at - before > 5:  # not watching in between
                painter.drawPolyline(QPolygonF(stretch))
                stretch = []
            stretch.append(spot(at, score))
            before = at
        painter.drawPolyline(QPolygonF(stretch))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(green)
        for at in self._history.deaths:
            painter.drawEllipse(spot(at, self._needed), 4, 4)
        painter.end()
