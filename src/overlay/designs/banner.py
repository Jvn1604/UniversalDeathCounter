"""Death Banner: a gothic title with ornate swirls over the count."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from src.overlay.designs.drawing import Design, DesignStyle, fit_font, skull_at, text_path
from src.ui.skulls import tier_colors

_GOTHIC = ["Old English Text MT", "UnifrakturMaguntia", "Blackadder ITC", "Georgia", "serif"]
_ACCENT = "#f7f2f2"


_PLACES = {
    "swirls": QRectF(20, 8, 400, 82),
    "skull": QRectF(186, 14, 68, 68),
    "word": QRectF(20, 92, 400, 62),
    "number": QRectF(60, 162, 320, 64),
}


def _scroll(x0: float, direction: int) -> QPainterPath:
    """One ornate swirl, growing out from the middle (``direction`` -1 = left)."""
    d = direction
    path = QPainterPath()
    path.moveTo(x0, 64)
    path.cubicTo(x0 + d * 40, 30, x0 + d * 90, 84, x0 + d * 140, 52)
    path.cubicTo(x0 + d * 162, 38, x0 + d * 184, 52, x0 + d * 176, 66)
    path.cubicTo(x0 + d * 170, 76, x0 + d * 158, 70, x0 + d * 162, 62)
    path.moveTo(x0 + d * 30, 56)
    path.cubicTo(x0 + d * 50, 74, x0 + d * 78, 70, x0 + d * 92, 60)
    path.addEllipse(QPointF(x0 + d * 104, 76), 4, 4)
    path.addEllipse(QPointF(x0 + d * 64, 44), 3, 3)
    return path


def _dark_edge(painter: QPainter, path: QPainterPath) -> None:
    """A dark rim under everything, so white letters hold on a bright scene."""
    painter.setPen(QPen(QColor(0, 0, 0, 215), 11, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def _banner(painter: QPainter, word: str, deaths: int, skull: bool,
            style: DesignStyle) -> None:
    ornament = style.color(style.accent, _ACCENT)
    pen = QPen(ornament, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
               Qt.PenJoinStyle.RoundJoin)
    shadow = QColor(0, 0, 0, 200)
    with style.at(painter, "swirls", _PLACES["swirls"]):
        own = not style.replaced(painter, "swirls", _PLACES["swirls"])
        for path in (_scroll(196, -1), _scroll(244, 1)) if own else ():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(shadow, 7))
            painter.drawPath(path)
            painter.setPen(pen)
            painter.drawPath(path)
    _banner_text(painter, word, deaths, skull, style)


def _banner_text(painter: QPainter, word: str, deaths: int, skull: bool,
                 style: DesignStyle) -> None:
    """The skull, title and count between the swirls."""
    number = str(deaths)
    white = style.color(style.number, "#f7f2f2")
    ornament = style.color(style.accent, _ACCENT)
    title_color = style.color(style.word, "#f7f2f2")
    # The emblem: the evolving skull, with the title's red and blue edges
    # (without the skull, a small diamond joins the swirls).
    place = _PLACES["skull"]
    with style.at(painter, "skull", place):
        if skull and style.replaced(painter, "skull", place):
            emblem = QPainterPath()
        elif skull:
            emblem = skull_at(deaths, place)
        elif style.picture("swirls"):  # no swirls to join
            emblem = QPainterPath()
        else:
            emblem = QPainterPath()
            emblem.moveTo(220, 50)
            emblem.lineTo(232, 64)
            emblem.lineTo(220, 78)
            emblem.lineTo(208, 64)
            emblem.closeSubpath()
        _dark_edge(painter, emblem)
        painter.setPen(Qt.PenStyle.NoPen)
        for dx, color in ((-2.5, QColor(230, 30, 60, 210)), (2.5, QColor(40, 120, 255, 200))):
            painter.setBrush(color)
            painter.drawPath(emblem.translated(dx, 0))
        body, _tier = tier_colors(deaths, ornament.name(), ornament.name())
        painter.setPen(QPen(QColor(0, 0, 0, 110), 2))
        painter.setBrush(body)
        painter.drawPath(emblem)

    def chroma(path: QPainterPath, fill: QColor) -> None:
        """Red and blue edges, slightly apart, under the fill: a glitchy title."""
        _dark_edge(painter, path)
        painter.setPen(Qt.PenStyle.NoPen)
        for dx, color in ((-3.5, QColor(230, 30, 60, 210)), (3.5, QColor(40, 120, 255, 200))):
            painter.setBrush(color)
            painter.drawPath(path.translated(dx, 0))
        painter.setPen(QPen(QColor(0, 0, 0, 90), 2))
        painter.setBrush(fill)
        painter.drawPath(path)

    if word:
        title = fit_font(style.families(_GOTHIC), word, 64, 400, 700, italic=True)
        with style.at(painter, "word", _PLACES["word"]):
            chroma(text_path(title, word, 220, 142), title_color)
    digits = fit_font(style.families(_GOTHIC), number, 76, 320, 800)
    with style.at(painter, "number", _PLACES["number"]):
        chroma(text_path(digits, number, 220, 222), white)


DESIGN = Design(
    name="banner",
    label="Death Banner",
    canvas=(440, 230),
    still=_banner,
    places=_PLACES,
    parts=(("swirls", "Swirls"),),
)
