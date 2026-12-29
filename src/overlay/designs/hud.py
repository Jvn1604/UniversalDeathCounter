"""HUD Panel: an angular game panel, the skull in its own box."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from src.overlay.designs.drawing import SANS, Design, DesignStyle, fit_font, make_font, skull_at

_SQUARE = ["Bahnschrift", "DIN Alternate", "Arial", "DejaVu Sans"]  # the HUD's blocky digits
_ACCENT = "#f2f2f2"


_PLACES = {
    "stripes": QRectF(2, 26, 74, 52),
    "word": QRectF(92, 34, 138, 48),
    "number": QRectF(250, 18, 202, 76),
    "skull": QRectF(472, 18, 72, 74),
}


def _counter_title(word: str) -> str:
    """The HUD's heading: "DEATH COUNTER" for the default word, else the player's."""
    return "DEATH COUNTER" if word in ("", "Deaths") else word.upper()


def _polygon(points: list[tuple[float, float]]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    return path


def _hud(painter: QPainter, word: str, deaths: int, skull: bool,
         style: DesignStyle) -> None:
    """A game HUD: an angular black panel, white lines, the skull in its own tall box."""
    line = style.color(style.accent, _ACCENT)
    faint = QColor(line)
    faint.setAlpha(150)
    painter.setPen(QPen(QColor(8, 8, 10, 200), 2))  # a dark rim: seen on bright scenes too
    painter.setBrush(line)
    with style.at(painter, "stripes", _PLACES["stripes"]):
        own = not style.replaced(painter, "stripes", _PLACES["stripes"])
        for left in (4, 28) if own else ():  # the two slanted stripes on the left
            painter.drawPath(_polygon([(left, 77), (left + 16, 77), (left + 64, 27),
                                       (left + 48, 27)]))
    outline = _polygon([(108, 24), (228, 24), (238, 15), (404, 15), (413, 6), (535, 6),
                        (551, 22), (551, 90), (537, 105), (413, 105), (404, 96), (238, 96),
                        (228, 89), (80, 89), (63, 72)])
    painter.setPen(QPen(line, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(style.panel_color(QColor(8, 8, 10, 240)))
    painter.drawPath(outline)
    painter.setPen(Qt.PenStyle.NoPen)  # faint diagonal sheen behind the number
    painter.setBrush(QColor(255, 255, 255, 12))
    painter.drawPath(_polygon([(300, 16), (350, 16), (300, 95), (250, 95)]))
    painter.drawPath(_polygon([(372, 16), (392, 16), (342, 95), (322, 95)]))
    painter.setPen(QPen(line, 1.3))
    painter.drawLine(QPointF(96, 17), QPointF(226, 17))  # trim lines above and below
    painter.drawLine(QPointF(92, 94), QPointF(226, 94))
    painter.setPen(QPen(line, 2))
    painter.drawLine(QPointF(462, 7), QPointF(462, 104))  # the skull box's own wall
    painter.setPen(QPen(line, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline([QPointF(420, 2), QPointF(538, 2), QPointF(557, 21),
                          QPointF(557, 50)])  # the doubled corner
    painter.setPen(QPen(faint, 1.4))
    painter.drawLine(QPointF(242, 38), QPointF(242, 74))  # divider by the number
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(line)
    for step in range(5):  # tick marks by the skull box
        x = 416 + step * 8
        painter.drawPath(_polygon([(x + 3, 94), (x + 7, 94), (x + 4, 101), (x, 101)]))
    _hud_text(painter, word, deaths, skull, style)


def _hud_text(painter: QPainter, word: str, deaths: int, skull: bool,
              style: DesignStyle) -> None:
    """The label, count and skull in their boxes."""
    number = str(deaths)
    label = make_font(style.families(SANS), 18, 700, italic=True)
    label.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
    painter.setFont(label)
    painter.setPen(style.color(style.word, "#f2f2f2"))
    first, _space, rest = _counter_title(word).partition(" ")
    with style.at(painter, "word", _PLACES["word"]):
        painter.drawText(QPointF(106, 53 if rest else 63), first)
        if rest:  # the second line steps left, along the slanted end
            painter.drawText(QPointF(96, 77), rest)
    painter.setPen(style.color(style.number, "#ffffff"))
    with style.at(painter, "number", _PLACES["number"]):
        painter.save()  # wide, blocky digits: the font drawn stretched sideways
        painter.translate(351, 0)
        painter.scale(1.25, 1)
        painter.setFont(fit_font(style.families(_SQUARE), number, 72, 196 / 1.25, 700))
        painter.drawText(QRectF(-84, 14, 168, 84), Qt.AlignmentFlag.AlignCenter, number)
        painter.restore()
    place = _PLACES["skull"]
    with style.at(painter, "skull", place):
        if skull and not style.replaced(painter, "skull", place):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(style.color(style.accent, _ACCENT))
            painter.drawPath(skull_at(deaths, place))


DESIGN = Design(
    name="hud",
    label="HUD Panel",
    canvas=(560, 112),
    still=_hud,
    places=_PLACES,
    parts=(("stripes", "Stripes"),),
    has_panel=True,
)
