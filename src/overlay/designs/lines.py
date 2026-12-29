"""The small lines of text above and below a drawn design (game, boss, caption, stats)."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from src.overlay.designs.drawing import SANS, make_font

_GAP = 6  # between the lines and the design
_MARGIN = 6  # at the sides, for the text's edge
_SMALLEST = 0.7  # a long line shrinks to this, then ends in "…"


@dataclass(frozen=True)
class Line:
    text: str
    size: int  # px on the design's canvas
    weight: int = 400
    spacing: float = 0
    color: str = ""  # "" = the lines' own

    @property
    def height(self) -> float:
        return self.size * 1.4


@dataclass(frozen=True)
class Lines:
    above: tuple[Line, ...] = ()
    below: tuple[Line, ...] = ()
    color: str = "#dddddd"
    align: str = "left"
    edge: str = "outline"  # "outline", "true" (soft shadow) or "false"
    font: str = ""

    @property
    def height_above(self) -> float:
        return sum(line.height for line in self.above) + (_GAP if self.above else 0)

    @property
    def height_below(self) -> float:
        return sum(line.height for line in self.below) + (_GAP if self.below else 0)

    def paint(self, painter: QPainter, width: float, design_height: float) -> None:
        """Around a design drawn at (0, 0)."""
        y = -self.height_above
        for line in self.above:
            self._draw(painter, line, y, width)
            y += line.height
        y = design_height + (_GAP if self.below else 0)
        for line in self.below:
            self._draw(painter, line, y, width)
            y += line.height

    def _draw(self, painter: QPainter, line: Line, top: float, width: float) -> None:
        room = width - 2 * _MARGIN

        def font_at(scale: float) -> QFont:
            font = make_font([self.font] if self.font else SANS, line.size * scale, line.weight)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, line.spacing * scale)
            return font

        needed = QFontMetricsF(font_at(1)).horizontalAdvance(line.text)
        font = font_at(max(_SMALLEST, min(1.0, room / needed)) if needed else 1.0)
        metrics = QFontMetricsF(font)
        text = metrics.elidedText(line.text, Qt.TextElideMode.ElideRight, room)
        spare = room - metrics.horizontalAdvance(text)
        x = _MARGIN + {"center": spare / 2, "right": spare}.get(self.align, 0)
        path = QPainterPath()
        path.addText(x, top + (line.height + metrics.ascent() - metrics.descent()) / 2, font, text)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for edge_width, alpha in {"outline": ((3.4, 255),), "true": ((6, 50), (4, 80), (2, 130)),
                                  }.get(self.edge, ()):
            painter.setPen(QPen(QColor(0, 0, 0, alpha), edge_width, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)
        painter.fillPath(path, QColor(line.color or self.color))
