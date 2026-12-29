"""Kanji Seal: a red seal with 死 ("death"), the word and the count."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen

from src.overlay.designs.drawing import SANS, Design, DesignStyle, fit_font, installed, make_font
from src.ui.skulls import draw_skull

_KANJI = ["Yu Mincho", "MS Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
          "Yu Gothic", "Noto Sans CJK JP"]
_ACCENT = "#c4161c"


_PLACES = {
    "seal": QRectF(14, 13, 74, 74),
    "word": QRectF(102, 19, 134, 22),
    "number": QRectF(100, 42, 134, 50),
    "skull": QRectF(240, 17, 66, 66),
}


def _seal(painter: QPainter, word: str, deaths: int, skull: bool,
          style: DesignStyle) -> None:
    strip = QLinearGradient(0, 0, 320, 0)
    strip.setColorAt(0, style.panel_color(QColor(10, 10, 12, 215)))
    strip.setColorAt(0.93, style.panel_color(QColor(10, 10, 12, 190)))  # behind the skull too
    strip.setColorAt(1, style.panel_color(QColor(10, 10, 12, 0)))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(strip)
    painter.drawRect(QRectF(0, 6, 320, 88))
    seal = _PLACES["seal"]
    with style.at(painter, "seal", seal):
        if not style.replaced(painter, "seal", seal):
            _stamp(painter, seal, style)
    _seal_text(painter, word, deaths, skull, style)


def _stamp(painter: QPainter, seal: QRectF, style: DesignStyle) -> None:
    """The seal: a red square with a thin inner frame, 死 (or the player's text) in white."""
    accent = style.color(style.accent, _ACCENT)
    painter.setBrush(accent)
    painter.drawRect(seal)
    painter.setPen(QPen(QColor(255, 235, 230, 170), 1.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(seal.adjusted(5, 5, -5, -5))
    painter.setPen(QColor("#fbf3ee"))
    if style.seal_text:
        painter.setFont(fit_font([*_KANJI, *SANS], style.seal_text, 50, 58, 700))
        painter.drawText(seal, Qt.AlignmentFlag.AlignCenter, style.seal_text)
    elif installed(tuple(_KANJI)):
        painter.setFont(make_font(_KANJI, 50, 700))
        painter.drawText(seal, Qt.AlignmentFlag.AlignCenter, "死")
    else:  # no Japanese font here: a cross instead
        painter.setFont(make_font(SANS, 44, 800))
        painter.drawText(seal, Qt.AlignmentFlag.AlignCenter, "†")


def _seal_text(painter: QPainter, word: str, deaths: int, skull: bool,
               style: DesignStyle) -> None:
    """The word, count and skull beside the seal."""
    number = str(deaths)
    if word:
        label = make_font(style.families(SANS), 15, 800)
        label.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4.5)
        painter.setFont(label)
        painter.setPen(style.color(style.word, "#d9d4cf"))
        with style.at(painter, "word", _PLACES["word"]):
            painter.drawText(QPointF(104, 36), word.upper())
    painter.setFont(fit_font(style.families(SANS), number, 52, 128))
    painter.setPen(style.color(style.number, "#ffffff"))
    with style.at(painter, "number", _PLACES["number"]):
        painter.drawText(QPointF(102, 86), number)
    place = _PLACES["skull"]
    with style.at(painter, "skull", place):
        if skull and not style.replaced(painter, "skull", place):  # white with the seal's red
            draw_skull(painter, deaths, place, "#f4efea",
                       style.color(style.accent, "#e0262e").name())


DESIGN = Design(
    name="seal",
    label="Kanji Seal",
    canvas=(320, 100),
    still=_seal,
    places=_PLACES,
    parts=(("seal", "Seal"),),
    has_panel=True,
)
