"""Neon Sign: a glowing neon-tube sign, script word, neon skull and count."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from src.overlay.designs.drawing import SANS, Design, DesignStyle, fit_font, skull_at, text_path
from src.ui.skulls import tier_colors

_SCRIPT = ["Segoe Script", "Brush Script MT", "Snell Roundhand", "URW Chancery L"]
_ACCENT = "#ff4fd8"


_PLACES = {
    "frame": QRectF(12, 30, 356, 160),
    "word": QRectF(75, 20, 230, 56),
    "number": QRectF(160, 88, 180, 68),
    "skull": QRectF(62, 72, 92, 92),
}
_NUMBER_ALONE = QRectF(45, 85, 290, 72)


def _glow(painter: QPainter, path: QPainterPath, color: QColor, width: float,
          fill: bool = False) -> None:
    """Neon: wide faint strokes under a bright core."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for spread, alpha in ((7.0, 22), (4.5, 40), (2.6, 80)):
        glow = QColor(color)
        glow.setAlpha(alpha)
        painter.setPen(QPen(glow, width * spread, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)
    core = QColor(color).lighter(150)
    painter.setPen(QPen(core, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    if fill:
        painter.setBrush(core)
    painter.drawPath(path)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _neon(painter: QPainter, word: str, deaths: int, skull: bool,
          style: DesignStyle) -> None:
    panel = QRectF(8, 26, 364, 168)
    painter.setPen(QPen(QColor(255, 255, 255, 30), 1.5))
    painter.setBrush(style.panel_color(QColor(28, 14, 38, 225)))
    painter.drawRoundedRect(panel, 24, 24)
    pink = style.color(style.accent, _ACCENT)
    with style.at(painter, "frame", _PLACES["frame"]):
        if not style.replaced(painter, "frame", _PLACES["frame"]):
            _frame(painter, word, pink, style)
    _neon_text(painter, word, deaths, skull, style)


def _frame(painter: QPainter, word: str, pink: QColor, style: DesignStyle) -> None:
    """The neon tube, open where the word crosses it."""
    tube = QPainterPath()
    tube.addRoundedRect(QRectF(26, 50, 328, 124), 14, 14)
    _glow(painter, tube, pink, 2.4)
    if word and style.moved("word")[:2] == (0, 0):  # moved away, it leaves no gap
        gap = _neon_word(word, style).boundingRect().adjusted(-16, -4, 16, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.panel_color(QColor(28, 14, 38, 255)))
        painter.drawRect(QRectF(gap.left(), 42, gap.width(), 16))  # a gap in the tube
        for x in (gap.left(), gap.right()):  # the tube's mounts
            painter.setBrush(QColor("#0d0710"))
            painter.drawEllipse(QPointF(x, 50), 4.2, 4.2)


def _neon_word(word: str, style: DesignStyle) -> QPainterPath:
    script = fit_font(style.families(_SCRIPT), word, 46, 230, 400)
    return text_path(script, word, 190, 64)


def _neon_text(painter: QPainter, word: str, deaths: int, skull: bool,
               style: DesignStyle) -> None:
    number = str(deaths)
    if word:
        pink = style.color(style.accent, _ACCENT)
        word_glow = pink.lighter(130) if style.accent else QColor("#ff9ff0")
        with style.at(painter, "word", _PLACES["word"]):
            _glow(painter, _neon_word(word, style), style.color(style.word, word_glow.name()),
                  1.0, fill=True)
    cyan = style.color(style.number, "#4ee6ff")
    if skull:  # the evolving skull as neon tubes: cyan, or its tier's colour past 100
        _body, tier = tier_colors(deaths, cyan.name(), cyan.name())
        place = _PLACES["skull"]
        with style.at(painter, "skull", place):
            if not style.replaced(painter, "skull", place):
                _glow(painter, skull_at(deaths, place), tier, 1.8)
        digits = fit_font(style.families(SANS), number, 78, 172, 600)
        with style.at(painter, "number", _PLACES["number"]):
            _glow(painter, text_path(digits, number, 250, 150), cyan, 1.2, fill=True)
    else:  # the number alone, in the middle
        digits = fit_font(style.families(SANS), number, 84, 290, 600)
        with style.at(painter, "number", _NUMBER_ALONE):
            _glow(painter, text_path(digits, number, 190, 150), cyan, 1.2, fill=True)


DESIGN = Design(
    name="neon",
    label="Neon Sign",
    canvas=(380, 200),
    still=_neon,
    places=_PLACES,
    places_without_skull={**_PLACES, "number": _NUMBER_ALONE},
    parts=(("frame", "Neon frame"),),
    has_panel=True,
)
