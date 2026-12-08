"""
Statistics window: text summary plus three charts of the event-sourced
death data:

* Deaths per Boss   — bar chart
* Deaths over Time  — cumulative line chart
* Sessions          — per-session death counts, oldest to newest

The charts are painted with QPainter like the Home page's week chart (no
chart library: Qt Charts and the OpenGL DLLs it pulls in cost ~4.5 MB).
"""

from __future__ import annotations

from math import floor, log10

from PySide6.QtCore import QDateTime, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QLabel, QSizePolicy, QTabWidget, QVBoxLayout, QWidget

from src.core.statistics import StatisticsService
from src.database.database import Database
from src.ui.dashboard import color
from src.utils.logger import get_logger

logger = get_logger(__name__)

_MAX_BOSSES_IN_CHART = 12
_MAX_SESSIONS_IN_CHART = 20


class StatisticsWindow(QDialog):
    """Tabbed statistics dialog for the currently selected game."""

    def __init__(
        self,
        database: Database,
        statistics_service: StatisticsService,
        game_id: int | None,
        game_name: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._database = database
        self._stats = statistics_service
        self._game_id = game_id
        self._game_name = game_name

        self.setWindowTitle(f"Statistics — {game_name or 'All Games'}")
        self.setMinimumSize(640, 460)
        self._build_ui()

    # ----------------------------------------------------------------
    # UI construction
    # ----------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_summary_tab(), "Summary")
        if self._game_id is not None:
            tabs.addTab(self._build_boss_chart_tab(), "Deaths per Boss")
            tabs.addTab(self._build_timeline_tab(), "Deaths over Time")
            tabs.addTab(self._build_sessions_tab(), "Sessions")
        layout.addWidget(tabs)

    def _build_summary_tab(self) -> QLabel:
        global_stats = self._stats.get_global_statistics()
        lines = [
            f"Total Deaths (All Games): {global_stats.total_deaths_all_games}",
            f"Most Played Game: {global_stats.most_played_game or 'N/A'} "
            f"({global_stats.most_played_game_sessions} sessions)",
            f"Total Play Sessions: {global_stats.total_play_sessions}",
        ]

        if self._game_id is not None:
            game_stats = self._stats.get_game_statistics(self._game_id)
            lines += [
                "",
                f"— {self._game_name} —",
                f"Total Deaths: {game_stats.total_deaths}",
                f"Most Deaths On: {game_stats.most_deaths_boss or 'N/A'} "
                f"({game_stats.most_deaths_count})",
                f"Least Deaths On: {game_stats.least_deaths_boss or 'N/A'} "
                f"({game_stats.least_deaths_count})",
                f"Average Deaths Per Boss: {game_stats.average_deaths_per_boss}",
                f"Total Runs: {game_stats.total_runs}",
            ]

            defeated = [
                boss
                for boss in self._database.get_bosses(self._game_id)
                if boss["defeated"]
            ]
            if defeated:
                lines.append("")
                lines.append("Victories (deaths until victory):")
                for boss in defeated:
                    lines.append(f"  • {boss['name']} — {boss['deaths_at_defeat']} death(s)")

        label = QLabel("\n".join(lines))
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        label.setContentsMargins(16, 16, 16, 16)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    # ----------------------------------------------------------------
    # Charts
    # ----------------------------------------------------------------
    def _build_boss_chart_tab(self) -> _Chart:
        totals = self._database.get_boss_death_totals(self._game_id)[:_MAX_BOSSES_IN_CHART]
        # Truncate long boss names so category labels stay readable.
        labels = [row["name"] if len(row["name"]) <= 14 else row["name"][:12] + "…"
                  for row in totals]
        return _Chart("Deaths per Boss", labels or ["No bosses"],
                      [int(row["total"]) for row in totals] or [0])

    def _build_timeline_tab(self) -> _Chart:
        # One point per change (not per day): with all deaths on one day, a
        # per-day series had a single point, and no line to draw.
        points: list[tuple[float, float]] = []
        cumulative = 0
        for row in self._database.get_total_timeline(self._game_id):
            moment = QDateTime.fromString(row["timestamp"], Qt.DateFormat.ISODate)
            if not moment.isValid():
                continue
            msecs = float(moment.toMSecsSinceEpoch())
            if not points:
                points.append((msecs, 0.0))  # start the line at zero
            cumulative += int(row["delta"])
            points.append((msecs, float(cumulative)))
        title = "Total Deaths over Time" if points else "Total Deaths over Time (no deaths yet)"
        return _Chart(title, points=points)

    def _build_sessions_tab(self) -> _Chart:
        sessions = self._database.get_sessions_with_counts(self._game_id)
        # Newest-first from the DB; show oldest → newest left to right.
        sessions = list(reversed(sessions))[-_MAX_SESSIONS_IN_CHART:]
        return _Chart("Deaths per Session (oldest → newest)",
                      [f"#{index}" for index in range(1, len(sessions) + 1)] or ["No sessions"],
                      [int(row["deaths"]) for row in sessions] or [0])


def _nice_step(peak: float) -> int:
    """A whole 1/2/5×10ⁿ tick step giving about four ticks up to ``peak``."""
    raw = max(1.0, peak / 4)
    magnitude = 10 ** floor(log10(raw))
    return next(int(m * magnitude) for m in (1, 2, 5, 10) if m * magnitude >= raw)


class _Chart(QWidget):
    """A titled bar chart (labels + values) or time line chart (points)."""

    def __init__(self, title: str, labels: list[str] | None = None,
                 values: list[int] | None = None,
                 points: list[tuple[float, float]] | None = None) -> None:
        super().__init__()
        self._title, self._labels, self._values = title, labels or [], values or []
        self._points = points or []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        pairs = zip(self._labels, self._values, strict=True)
        data = ", ".join(f"{label} {value}" for label, value in pairs)
        self.setAccessibleName(f"{title}: {data}" if data else title)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(600, 380)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        text, muted, accent = (QColor(color(n)) for n in ("text", "muted", "accent"))
        grid = QColor(color("track"))

        title_font = QFont(font)
        title_font.setPixelSize(13)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(text)
        painter.drawText(QRectF(0, 8, self.width(), 20), Qt.AlignmentFlag.AlignCenter, self._title)
        painter.setFont(font)

        ys = [y for _, y in self._points] if self._points else self._values
        step = _nice_step(max([1, *ys]) * 1.1)
        top_value = step * -(-max([1, *ys]) * 1.1 // step)  # round up to a whole tick
        plot = QRectF(48, 40, self.width() - 64, self.height() - 40 - 30)

        def y_at(value: float) -> float:
            return plot.bottom() - value / top_value * plot.height()

        for tick in range(0, int(top_value) + 1, step):
            y = y_at(tick)
            painter.setPen(QPen(grid, 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(muted)
            painter.drawText(QRectF(0, y - 8, plot.left() - 6, 16),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(tick))
        painter.setPen(QPen(muted, 1))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())
        painter.drawLine(plot.bottomLeft(), plot.topLeft())
        label_row = QRectF(0, plot.bottom() + 4, 0, 18)

        if self._points:
            first, last = self._points[0][0], self._points[-1][0]
            pad = max((last - first) * 0.05, 60_000.0)  # at least a minute
            start, span = first - pad, last - first + 2 * pad
            hours = (last - first) / 3_600_000
            fmt = "HH:mm:ss" if hours < 1 else "HH:mm" if hours < 24 else "MMM d"
            for index in range(5):
                at = start + span * index / 4
                x = plot.left() + plot.width() * index / 4
                painter.setPen(muted)
                painter.drawText(label_row.adjusted(x - 40, 0, x + 40, 0),
                                 Qt.AlignmentFlag.AlignCenter,
                                 QDateTime.fromMSecsSinceEpoch(int(at)).toString(fmt))
            line = QPolygonF([QPointF(plot.left() + (t - start) / span * plot.width(), y_at(v))
                              for t, v in self._points])
            painter.setPen(QPen(accent, 2))
            painter.drawPolyline(line)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            for point in line:
                painter.drawEllipse(point, 2.5, 2.5)
        elif self._labels:
            slot = plot.width() / len(self._labels)
            bar_width = min(slot * 0.56, 60)
            for index, (label, value) in enumerate(zip(self._labels, self._values, strict=True)):
                x = plot.left() + index * slot
                if value > 0:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(accent)
                    painter.drawRoundedRect(QRectF(x + (slot - bar_width) / 2, y_at(value),
                                                   bar_width, plot.bottom() - y_at(value)), 3, 3)
                painter.setPen(muted)
                painter.drawText(label_row.adjusted(x, 0, x + slot, 0),
                                 Qt.AlignmentFlag.AlignCenter, label)
        painter.end()
