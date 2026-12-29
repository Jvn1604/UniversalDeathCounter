"""Tombstone: an R.I.P. gravestone with candles, a pumpkin and a ghost."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from src.overlay.designs.drawing import (
    SANS,
    Design,
    DesignStyle,
    fit_font,
    skull_at,
    text_path,
)
from src.ui.skulls import tier_colors

_LEFT_CANDLE, _RIGHT_CANDLE = QRectF(6, 200, 84, 92), QRectF(290, 200, 84, 92)
_PLACES = {
    "candles": _LEFT_CANDLE.united(_RIGHT_CANDLE),
    "stone": QRectF(90, 52, 200, 240),
    "skull": QRectF(168, 65, 44, 44),
    "text": QRectF(98, 108, 184, 22),
    "word": QRectF(98, 128, 184, 30),
    "number": QRectF(110, 162, 160, 72),
    "pumpkin": QRectF(70, 236, 84, 66),
    "ghost": QRectF(300, 4, 66, 68),
}


def _candle(painter: QPainter, x: float, base: float) -> None:
    glow = QRadialGradient(QPointF(x, base - 66), 46)
    glow.setColorAt(0, QColor(255, 196, 92, 110))
    glow.setColorAt(1, QColor(255, 160, 60, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QPointF(x, base - 66), 46, 46)
    painter.setBrush(QColor("#f6ead8"))
    painter.setPen(QPen(QColor("#d8c4a8"), 1.5))
    painter.drawRoundedRect(QRectF(x - 11, base - 54, 22, 54), 4, 4)
    flame = QPainterPath()
    flame.moveTo(x, base - 84)
    flame.cubicTo(x + 9, base - 70, x + 8, base - 58, x, base - 57)
    flame.cubicTo(x - 8, base - 58, x - 9, base - 70, x, base - 84)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffc94d"))
    painter.drawPath(flame)
    painter.setBrush(QColor("#fff3c4"))
    painter.drawEllipse(QPointF(x, base - 63), 3, 5)


def _pumpkin(painter: QPainter, x: float, y: float) -> None:
    painter.setPen(QPen(QColor("#b44d12"), 1.5))
    for dx, w in ((-22, 34), (22, 34), (0, 40)):
        painter.setBrush(QColor("#f08a24") if dx == 0 else QColor("#e07a1a"))
        painter.drawEllipse(QRectF(x + dx - w / 2, y, w, 52))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#4f7a2a"))
    painter.drawRoundedRect(QRectF(x - 3, y - 9, 7, 12), 2, 2)
    painter.setBrush(QColor("#3b1a07"))
    for eye in (-12, 12):
        triangle = QPainterPath()
        triangle.moveTo(x + eye - 6, y + 25)
        triangle.lineTo(x + eye + 6, y + 25)
        triangle.lineTo(x + eye, y + 15)
        triangle.closeSubpath()
        painter.drawPath(triangle)
    mouth = QPainterPath()
    mouth.moveTo(x - 15, y + 32)
    mouth.quadTo(x, y + 46, x + 15, y + 32)
    mouth.quadTo(x, y + 39, x - 15, y + 32)
    painter.drawPath(mouth)


def _ghost(painter: QPainter, x: float, y: float) -> None:
    body = QPainterPath()
    body.moveTo(x, y + 60)
    body.lineTo(x, y + 26)
    body.cubicTo(x, y - 6, x + 52, y - 6, x + 52, y + 26)
    body.lineTo(x + 52, y + 60)
    for step in range(4):  # a wavy hem
        right = x + 52 - step * 13
        body.quadTo(right - 6.5, y + 52 + (8 if step % 2 == 0 else -2), right - 13, y + 60)
    painter.setPen(QPen(QColor("#a9c9c4"), 1.5))
    painter.setBrush(QColor("#eefcf8"))
    painter.drawPath(body)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2a2340"))
    painter.drawEllipse(QPointF(x + 18, y + 27), 3.4, 4.2)
    painter.drawEllipse(QPointF(x + 34, y + 27), 3.4, 4.2)
    painter.setBrush(QColor(255, 150, 170, 150))
    painter.drawEllipse(QPointF(x + 12, y + 36), 4, 2.6)
    painter.drawEllipse(QPointF(x + 40, y + 36), 4, 2.6)


def _stone_text(painter: QPainter, word: str, deaths: int, skull: bool,
                style: DesignStyle) -> None:
    """What's written on the stone: the skull, R.I.P., the word and the count."""
    number = str(deaths)
    ink = style.color(style.number, "#fff4e0")
    word_ink = style.color(style.word, "#241d38")
    # The evolving skull, carved into the top of the stone: a light edge below
    # the dark cut, like a chiselled groove.
    place = _PLACES["skull"]
    with style.at(painter, "skull", place):
        if skull and not style.replaced(painter, "skull", place):
            carving = skull_at(deaths, place)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 248, 240, 110))
            painter.drawPath(carving.translated(0.9, 1.2))
            _body, tier = tier_colors(deaths, "#3a3157", "#3a3157")
            painter.setBrush(tier)  # the stone's dark ink, or its tier's colour past 100
            painter.drawPath(carving)
    painter.setPen(word_ink)
    line = style.stone_text or "R.I.P."
    rip = fit_font(style.families(SANS), line, 17, 160 - 4 * len(line), 800)
    rip.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
    painter.setFont(rip)
    with style.at(painter, "text", _PLACES["text"]):
        painter.drawText(_PLACES["text"], Qt.AlignmentFlag.AlignCenter, line)
    if word:
        painter.setFont(fit_font(style.families(SANS), word, 24, 160, 800))
        with style.at(painter, "word", _PLACES["word"]):
            painter.drawText(_PLACES["word"], Qt.AlignmentFlag.AlignCenter, word)
    # The count, light with a dark rim: it's what viewers look for.
    digits = text_path(fit_font(style.families(SANS), number, 78, 152, 900), number, 190, 226)
    with style.at(painter, "number", _PLACES["number"]):
        painter.setPen(QPen(QColor("#241d38"), 9, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(digits)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPath(digits)


def _tombstone(painter: QPainter, word: str, deaths: int, skull: bool,
               style: DesignStyle) -> None:
    with style.at(painter, "candles", _PLACES["candles"]):
        if not style.replaced(painter, "candles", _LEFT_CANDLE, _RIGHT_CANDLE):
            _candle(painter, 48, 292)
            _candle(painter, 332, 292)
    with style.at(painter, "stone", _PLACES["stone"]):
        own_stone = not style.replaced(painter, "stone", _PLACES["stone"])
        if own_stone:
            _stone(painter, style)
    _stone_text(painter, word, deaths, skull, style)
    if own_stone:
        with style.at(painter, "stone", _PLACES["stone"]):
            _crack(painter)
    with style.at(painter, "pumpkin", _PLACES["pumpkin"]):
        if not style.replaced(painter, "pumpkin", _PLACES["pumpkin"]):
            _pumpkin(painter, 112, 248)
    with style.at(painter, "ghost", _PLACES["ghost"]):
        if not style.replaced(painter, "ghost", _PLACES["ghost"]):
            _ghost(painter, 306, 8)


def _stone(painter: QPainter, style: DesignStyle) -> None:
    stone = QPainterPath()
    stone.moveTo(98, 284)
    stone.lineTo(98, 120)
    stone.cubicTo(98, 36, 282, 36, 282, 120)
    stone.lineTo(282, 284)
    stone.closeSubpath()
    fill = QLinearGradient(0, 40, 0, 284)
    if style.accent:  # the player's stone colour, lit from above
        stone_color = style.color(style.accent, "#7468a0")
        fill.setColorAt(0, stone_color.lighter(118))
        fill.setColorAt(1, stone_color.darker(125))
    else:
        fill.setColorAt(0, QColor("#8a7fae"))
        fill.setColorAt(1, QColor("#5d527f"))
    painter.setPen(QPen(QColor("#f4ebe1"), 7, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(fill)
    painter.drawPath(stone)
    shine = QPainterPath()  # light along the arch
    shine.moveTo(114, 112)
    shine.cubicTo(118, 70, 150, 58, 172, 56)
    painter.setPen(QPen(QColor(255, 255, 255, 90), 6, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(shine)
    painter.setPen(QPen(QColor("#f4ebe1"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(70, 290), QPointF(310, 290))  # the ground


def _crack(painter: QPainter) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    crack = QPainterPath()
    crack.moveTo(270, 222)
    crack.lineTo(262, 238)
    crack.lineTo(271, 250)
    crack.lineTo(264, 268)
    painter.setPen(QPen(QColor(43, 36, 64, 160), 2.4, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(crack)


DESIGN = Design(
    name="tombstone",
    label="Tombstone",
    canvas=(380, 330),
    still=_tombstone,
    places=_PLACES,
    parts=(("stone", "Gravestone"), ("candles", "Candles"), ("pumpkin", "Pumpkin"),
           ("ghost", "Ghost")),
)
