"""
Overlay designs: whole looks for the death count, drawn in code.

``classic`` is the regular overlay (card, lines of text, skull). The others
are drawn here on a fixed canvas, scaled to fit the overlay window, so they
cost no image files and stay sharp at any size:

* ``seal``: a red seal with 死 ("death"), the word and the count
* ``neon``: a glowing neon-tube sign, script word, neon skull and count
* ``tombstone``: an R.I.P. gravestone with candles, a pumpkin and a ghost
* ``banner``: a gothic title with ornate swirls over the count

Each shows the evolving skull (a new look every 10 deaths, new colours past
100: :mod:`src.ui.skulls`) in its own style.

The same drawing makes the picture the OBS Browser Source page shows.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTransform,
)

from src.core.settings import Settings
from src.ui.skulls import draw_skull, skull_shape, tier_colors
from src.utils.constants import (
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_DESIGN_FONT,
    SETTING_OVERLAY_DESIGN_NUMBER,
    SETTING_OVERLAY_DESIGN_WORD,
)

DESIGNS: tuple[tuple[str, str], ...] = (
    ("classic", "Classic card"),
    ("seal", "Kanji Seal"),
    ("neon", "Neon Sign"),
    ("tombstone", "Tombstone"),
    ("banner", "Death Banner"),
    ("hud", "HUD Panel"),
    ("ghost", "Ghost"),
)
# Each design's canvas (width, height); it's scaled to fit, keeping its shape.
_CANVAS = {
    "seal": (320, 100),
    "neon": (380, 200),
    "tombstone": (380, 330),
    "banner": (440, 230),
    "hud": (560, 112),
    "ghost": (500, 190),
}
_SANS = ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"]
_SQUARE = ["Bahnschrift", "DIN Alternate", "Arial", "DejaVu Sans"]  # the HUD's blocky digits
_SCRIPT = ["Segoe Script", "Brush Script MT", "Snell Roundhand", "URW Chancery L"]
_GOTHIC = ["Old English Text MT", "UnifrakturMaguntia", "Blackadder ITC", "Georgia", "serif"]
_KANJI = ["Yu Mincho", "MS Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
          "Yu Gothic", "Noto Sans CJK JP"]


@dataclass(frozen=True)
class DesignStyle:
    """
    The player's touches on a design (Settings → Overlay → Design). Empty
    means the design's own: its accent (seal, neon frame, stone, swirls), the
    number's and the word's colours, and the font (the overlay's font).
    """

    accent: str = ""
    number: str = ""
    word: str = ""
    font: str = ""

    def color(self, value: str, default: str) -> QColor:
        color = QColor(value) if value else QColor()
        return color if color.isValid() else QColor(default)

    def families(self, default: list[str]) -> list[str]:
        return [self.font] if self.font else default


def style_from_settings(settings: Settings) -> DesignStyle:
    """The player's design touches from the settings."""
    return DesignStyle(
        accent=settings.get(SETTING_OVERLAY_DESIGN_ACCENT),
        number=settings.get(SETTING_OVERLAY_DESIGN_NUMBER),
        word=settings.get(SETTING_OVERLAY_DESIGN_WORD),
        font=settings.get(SETTING_OVERLAY_DESIGN_FONT),
    )


def is_design(name: str) -> bool:
    return name in _CANVAS


def design_size(name: str, number_size: int) -> tuple[int, int]:
    """A design's size for the overlay's Number size setting (24, the default: 3/4 size)."""
    width, height = _CANVAS[name]
    scale = max(number_size, 1) / 32
    return round(width * scale), round(height * scale)


def word_for(word: str) -> str:
    """The word a design shows: "DEATH" (the default) reads "Deaths" there."""
    return "Deaths" if word.strip().upper() == "DEATH" else word.strip()


@lru_cache(maxsize=16)
def _installed(families: tuple[str, ...]) -> str:
    """The first of ``families`` on this PC ("" for the default font)."""
    installed = set(QFontDatabase.families())
    return next((family for family in families if family in installed), "")


def _font(families: list[str], size: float, weight: int = 700, italic: bool = False) -> QFont:
    # One family, not the list: a list makes Qt load every fallback font (~45 MB).
    font = QFont()
    family = _installed(tuple(families))
    if family:
        font.setFamily(family)
    font.setPixelSize(max(1, round(size)))
    font.setWeight(QFont.Weight(weight))
    font.setItalic(italic)
    return font


def _text_path(font: QFont, text: str, center_x: float, baseline: float) -> QPainterPath:
    path = QPainterPath()
    width = QFontMetricsF(font).horizontalAdvance(text)
    path.addText(center_x - width / 2, baseline, font, text)
    return path


def _fit_font(families: list[str], text: str, size: float, max_width: float,
              weight: int = 800, italic: bool = False) -> QFont:
    """``size`` px, smaller if ``text`` would be wider than ``max_width``."""
    font = _font(families, size, weight, italic)
    width = QFontMetricsF(font).horizontalAdvance(text)
    if width > max_width > 0:
        font = _font(families, size * max_width / width, weight, italic)
    return font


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


def paint_design(
    painter: QPainter, rect: QRectF, design: str, word: str, number: int, skull: bool = True,
    style: DesignStyle | None = None,
) -> None:
    """Draw ``design`` centered in ``rect``, as large as fits (``skull``: with the skull)."""
    width, height = _CANVAS[design]
    scale = min(rect.width() / width, rect.height() / height)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.translate(rect.center().x() - width * scale / 2,
                      rect.center().y() - height * scale / 2)
    painter.scale(scale, scale)
    {"seal": _seal, "neon": _neon, "tombstone": _tombstone, "banner": _banner,
     "hud": _hud, "ghost": _ghost_panel}[design](
        painter, word_for(word), number, skull, style or DesignStyle()
    )
    painter.restore()


def render_png(
    design: str, word: str, number: int, width: int = 760, skull: bool = True,
    style: DesignStyle | None = None,
) -> bytes:
    """The design as a transparent PNG (for the OBS Browser Source page)."""
    canvas_w, canvas_h = _CANVAS[design]
    image = QImage(width, round(width * canvas_h / canvas_w), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    paint_design(painter, QRectF(image.rect()), design, word, number, skull, style)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def _skull_at(deaths: int, rect: QRectF) -> QPainterPath:
    """The evolving skull's shape, scaled into ``rect``."""
    transform = QTransform()
    transform.translate(rect.left(), rect.top())
    transform.scale(rect.width() / 100, rect.height() / 100)
    return transform.map(skull_shape(deaths))


# ---------------------------------------------------------------- Kanji Seal
def _seal(painter: QPainter, word: str, deaths: int, skull: bool,
          style: DesignStyle) -> None:
    number = str(deaths)
    strip = QLinearGradient(0, 0, 320, 0)
    strip.setColorAt(0, QColor(10, 10, 12, 215))
    strip.setColorAt(0.75, QColor(10, 10, 12, 170))
    strip.setColorAt(1, QColor(10, 10, 12, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(strip)
    painter.drawRect(QRectF(0, 6, 320, 88))
    # The seal: a red square with a thin inner frame, 死 in white.
    seal = QRectF(14, 13, 74, 74)
    accent = style.color(style.accent, "#c4161c")
    painter.setBrush(accent)
    painter.drawRect(seal)
    painter.setPen(QPen(QColor(255, 235, 230, 170), 1.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(seal.adjusted(5, 5, -5, -5))
    kanji = _font(_KANJI, 50, 700)
    painter.setPen(QColor("#fbf3ee"))
    if _installed(tuple(_KANJI)):
        painter.setFont(kanji)
        painter.drawText(seal, Qt.AlignmentFlag.AlignCenter, "死")
    else:  # no Japanese font here: a cross instead
        painter.setFont(_font(_SANS, 44, 800))
        painter.drawText(seal, Qt.AlignmentFlag.AlignCenter, "†")
    if word:
        label = _font(style.families(_SANS), 15, 800)
        label.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4.5)
        painter.setFont(label)
        painter.setPen(style.color(style.word, "#d9d4cf"))
        painter.drawText(QPointF(104, 36), word.upper())
    painter.setFont(_fit_font(style.families(_SANS), number, 52, 128))
    painter.setPen(style.color(style.number, "#ffffff"))
    painter.drawText(QPointF(102, 86), number)
    if skull:  # the evolving skull on the right, white with the seal's red
        draw_skull(painter, deaths, QRectF(240, 17, 66, 66), "#f4efea",
                   accent.name() if style.accent else "#e0262e")


# ---------------------------------------------------------------- Neon Sign
def _neon(painter: QPainter, word: str, deaths: int, skull: bool,
          style: DesignStyle) -> None:
    number = str(deaths)
    panel = QRectF(8, 26, 364, 168)
    painter.setPen(QPen(QColor(255, 255, 255, 30), 1.5))
    painter.setBrush(QColor(28, 14, 38, 225))
    painter.drawRoundedRect(panel, 24, 24)
    pink = style.color(style.accent, "#ff4fd8")
    tube = QPainterPath()
    tube.addRoundedRect(QRectF(26, 50, 328, 124), 14, 14)
    _glow(painter, tube, pink, 2.4)
    if word:
        script = _fit_font(style.families(_SCRIPT), word, 46, 230, 400)
        text = _text_path(script, word, 190, 64)
        gap = text.boundingRect().adjusted(-16, -4, 16, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(28, 14, 38, 255))
        painter.drawRect(QRectF(gap.left(), 42, gap.width(), 16))  # a gap in the tube
        for x in (gap.left(), gap.right()):  # the tube's mounts
            painter.setBrush(QColor("#0d0710"))
            painter.drawEllipse(QPointF(x, 50), 4.2, 4.2)
        word_glow = pink.lighter(130) if style.accent else QColor("#ff9ff0")
        _glow(painter, text, style.color(style.word, word_glow.name()), 1.0, fill=True)
    cyan = style.color(style.number, "#4ee6ff")
    if skull:  # the evolving skull as neon tubes: cyan, or its tier's colour past 100
        _body, tier = tier_colors(deaths, cyan.name(), cyan.name())
        _glow(painter, _skull_at(deaths, QRectF(62, 72, 92, 92)), tier, 1.8)
        digits = _fit_font(style.families(_SANS), number, 78, 190, 600)
        _glow(painter, _text_path(digits, number, 250, 150), cyan, 1.2, fill=True)
    else:  # the number alone, in the middle
        digits = _fit_font(style.families(_SANS), number, 84, 290, 600)
        _glow(painter, _text_path(digits, number, 190, 150), cyan, 1.2, fill=True)


# ---------------------------------------------------------------- Tombstone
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


def _tombstone(painter: QPainter, word: str, deaths: int, skull: bool,
               style: DesignStyle) -> None:
    number = str(deaths)
    _candle(painter, 48, 292)
    _candle(painter, 332, 292)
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
    ink = style.color(style.number, "#2b2440")
    word_ink = style.color(style.word, ink.name())
    # The evolving skull, carved into the top of the stone: a light edge below
    # the dark cut, like a chiselled groove.
    if skull:
        carving = _skull_at(deaths, QRectF(171, 55, 38, 38))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 248, 240, 110))
        painter.drawPath(carving.translated(0.9, 1.2))
        _body, tier = tier_colors(deaths, "#3a3157", "#3a3157")
        painter.setBrush(tier)  # the stone's dark ink, or its tier's colour past 100
        painter.drawPath(carving)
    painter.setPen(word_ink)
    rip = _font(style.families(_SANS), 15, 800)
    rip.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
    painter.setFont(rip)
    painter.drawText(QRectF(98, 92, 184, 22), Qt.AlignmentFlag.AlignCenter, "R.I.P.")
    if word:
        painter.setFont(_fit_font(style.families(_SANS), word, 21, 160, 700))
        painter.drawText(QRectF(98, 118, 184, 30), Qt.AlignmentFlag.AlignCenter, word)
    painter.setPen(ink)
    painter.setFont(_fit_font(style.families(_SANS), number, 60, 140, 900))
    painter.drawText(QRectF(98, 150, 184, 80), Qt.AlignmentFlag.AlignCenter, number)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    crack = QPainterPath()
    crack.moveTo(270, 222)
    crack.lineTo(262, 238)
    crack.lineTo(271, 250)
    crack.lineTo(264, 268)
    painter.setPen(QPen(QColor(43, 36, 64, 160), 2.4, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(crack)
    _pumpkin(painter, 112, 248)
    _ghost(painter, 306, 8)


# ---------------------------------------------------------------- Death Banner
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


def _banner(painter: QPainter, word: str, deaths: int, skull: bool,
            style: DesignStyle) -> None:
    number = str(deaths)
    white = style.color(style.number, "#f7f2f2")
    ornament = style.color(style.accent, "#f7f2f2")
    title_color = style.color(style.word, "#f7f2f2")
    pen = QPen(ornament, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
               Qt.PenJoinStyle.RoundJoin)
    shadow = QColor(0, 0, 0, 120)
    for path in (_scroll(196, -1), _scroll(244, 1)):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(shadow, 6))
        painter.drawPath(path)
        painter.setPen(pen)
        painter.drawPath(path)
    # The emblem: the evolving skull, with the title's red and blue edges
    # (without the skull, a small diamond joins the swirls).
    if skull:
        emblem = _skull_at(deaths, QRectF(186, 14, 68, 68))
    else:
        emblem = QPainterPath()
        emblem.moveTo(220, 50)
        emblem.lineTo(232, 64)
        emblem.lineTo(220, 78)
        emblem.lineTo(208, 64)
        emblem.closeSubpath()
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
        painter.setPen(Qt.PenStyle.NoPen)
        for dx, color in ((-3.5, QColor(230, 30, 60, 210)), (3.5, QColor(40, 120, 255, 200))):
            painter.setBrush(color)
            painter.drawPath(path.translated(dx, 0))
        painter.setPen(QPen(QColor(0, 0, 0, 90), 2))
        painter.setBrush(fill)
        painter.drawPath(path)

    if word:
        title = _fit_font(style.families(_GOTHIC), word, 64, 400, 700, italic=True)
        chroma(_text_path(title, word, 220, 142), title_color)
    digits = _fit_font(style.families(_GOTHIC), number, 76, 320, 800)
    chroma(_text_path(digits, number, 220, 222), white)


def _counter_title(word: str) -> str:
    """The HUD and Ghost headings: "DEATH COUNTER" for the default word, else the player's."""
    return "DEATH COUNTER" if word in ("", "Deaths") else word.upper()


def _polygon(points: list[tuple[float, float]]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    return path


# ---------------------------------------------------------------- HUD Panel
def _hud(painter: QPainter, word: str, deaths: int, skull: bool,
         style: DesignStyle) -> None:
    """A game HUD: an angular black panel, white lines, the skull in its own tall box."""
    number = str(deaths)
    line = style.color(style.accent, "#f2f2f2")
    faint = QColor(line)
    faint.setAlpha(150)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(line)
    for left in (4, 28):  # the two slanted stripes on the left
        painter.drawPath(_polygon([(left, 77), (left + 16, 77), (left + 64, 27),
                                   (left + 48, 27)]))
    outline = _polygon([(108, 24), (228, 24), (238, 15), (404, 15), (413, 6), (535, 6),
                        (551, 22), (551, 90), (537, 105), (413, 105), (404, 96), (238, 96),
                        (228, 89), (80, 89), (63, 72)])
    painter.setPen(QPen(line, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(QColor(8, 8, 10, 240))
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
        x = 414 + step * 8
        painter.drawPath(_polygon([(x + 3, 86), (x + 7, 86), (x + 4, 93), (x, 93)]))
    label = _font(style.families(_SANS), 14, 600, italic=True)
    label.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 6)
    painter.setFont(label)
    painter.setPen(style.color(style.word, "#f2f2f2"))
    first, _space, rest = _counter_title(word).partition(" ")
    painter.drawText(QPointF(104, 52 if rest else 62), first)
    if rest:  # the second line steps left, along the slanted end
        painter.drawText(QPointF(96, 74), rest)
    painter.setPen(style.color(style.number, "#ffffff"))
    painter.save()  # wide, blocky digits: the font drawn stretched sideways
    painter.translate(351, 0)
    painter.scale(1.25, 1)
    painter.setFont(_fit_font(style.families(_SQUARE), number, 72, 196 / 1.25, 700))
    painter.drawText(QRectF(-84, 14, 168, 84), Qt.AlignmentFlag.AlignCenter, number)
    painter.restore()
    if skull:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(line)
        painter.drawPath(_skull_at(deaths, QRectF(472, 18, 72, 74)))


# ---------------------------------------------------------------- Ghost
def _sparkle(center: QPointF, size: float) -> QPainterPath:
    """A four-pointed star."""
    x, y, s, w = center.x(), center.y(), size, size * 0.22
    return _polygon([(x, y - s), (x + w, y - w), (x + s, y), (x + w, y + w), (x, y + s),
                     (x - w, y + w), (x - s, y), (x - w, y - w)])


def _flame(width: float, height: float) -> QPainterPath:
    """A flame tongue standing on (0, 0), its tip curling right."""
    w, h = width, height
    path = QPainterPath(QPointF(-w / 2, 0))
    path.cubicTo(-w * 0.62, -h * 0.35, -w * 0.02, -h * 0.42, -w * 0.18, -h * 0.68)
    path.cubicTo(-w * 0.26, -h * 0.82, 0, -h * 0.9, w * 0.22, -h)
    path.cubicTo(w * 0.08, -h * 0.8, w * 0.3, -h * 0.66, w * 0.42, -h * 0.5)
    path.cubicTo(w * 0.56, -h * 0.32, w * 0.5, -h * 0.1, w / 2, 0)
    path.cubicTo(w / 2, w * 0.5, -w / 2, w * 0.5, -w / 2, 0)
    return path


def _ghost_panel(painter: QPainter, word: str, deaths: int, skull: bool,
                 style: DesignStyle) -> None:
    """A cute ghost in purple flames beside a notched panel; a small skull by the number."""
    number = str(deaths)
    purple = style.color(style.accent, "#a77bff")
    ink = QColor("#160f20")
    panel = _polygon([(204, 41), (458, 41), (472, 55), (472, 92), (466, 98), (466, 150),
                      (453, 163), (190, 163), (190, 55)])
    painter.setPen(QPen(purple.darker(170), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(QColor(14, 10, 20, 242))
    painter.drawPath(panel)
    painter.setPen(QPen(purple.lighter(115), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(panel)
    wisp = QPainterPath(QPointF(468, 112))  # the smoke curling off the right side
    wisp.cubicTo(486, 102, 498, 116, 487, 124)
    wisp.cubicTo(476, 132, 478, 146, 494, 146)
    wisp.cubicTo(494, 158, 480, 162, 468, 156)
    for colour, width in ((ink, 10), (purple, 6), (purple.lighter(140), 2)):
        painter.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(wisp)

    painter.setPen(QPen(ink, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    # The flames behind the ghost's head: (x, base, width, height, lean).
    for x, base, width, height, lean in ((112, 70, 40, 70, 2), (142, 60, 28, 46, 14),
                                         (84, 90, 36, 64, -14), (64, 124, 30, 50, -28)):
        painter.save()
        painter.translate(x, base)
        painter.rotate(lean)
        painter.setBrush(purple)
        painter.drawPath(_flame(width, height))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(purple.lighter(140))
        painter.drawPath(_flame(width * 0.5, height * 0.6))
        painter.restore()
        painter.setPen(QPen(ink, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))

    body = QPainterPath(QPointF(54, 160))  # a round head, a little arm, a wavy trailing hem
    body.cubicTo(72, 142, 84, 128, 90, 104)
    body.cubicTo(96, 52, 152, 34, 182, 54)
    body.cubicTo(202, 66, 202, 92, 197, 106)
    body.cubicTo(204, 108, 212, 114, 211, 121)
    body.cubicTo(206, 127, 197, 127, 190, 125)
    body.cubicTo(186, 141, 176, 151, 164, 153)
    body.cubicTo(152, 163, 140, 151, 128, 161)
    body.cubicTo(114, 171, 104, 157, 92, 167)
    body.cubicTo(80, 173, 64, 168, 54, 160)
    body.closeSubpath()
    sheet = QLinearGradient(150, 50, 100, 170)
    sheet.setColorAt(0, QColor("#fbf8ff"))
    sheet.setColorAt(0.55, QColor("#efe8fb"))
    sheet.setColorAt(1, purple.lighter(150))
    painter.setPen(QPen(ink, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(sheet)
    painter.drawPath(body)
    painter.save()  # a little bow on top of the head
    painter.translate(130, 55)
    painter.rotate(-22)
    painter.scale(1.5, 1.5)
    painter.setPen(QPen(ink, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(purple)
    for side in (-1, 1):
        loop = QPainterPath(QPointF(0, 0))
        loop.cubicTo(side * 6, -9, side * 15, -9, side * 15, -1)
        loop.cubicTo(side * 15, 7, side * 6, 8, 0, 0)
        painter.drawPath(loop)
    painter.setBrush(purple.darker(140))
    painter.drawEllipse(QRectF(-3.5, -3.5, 7, 7))
    painter.restore()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    for x, y, angle in ((129, 96, -8), (166, 92, -6)):  # big oval eyes
        painter.save()
        painter.translate(x, y)
        painter.rotate(angle)
        painter.drawEllipse(QRectF(-9, -14, 18, 28))
        painter.restore()
    painter.drawEllipse(QRectF(145, 112, 7, 8))
    painter.setBrush(QColor(255, 255, 255, 210))
    painter.drawEllipse(QRectF(126, 86, 5, 7))  # a glint in each eye
    painter.drawEllipse(QRectF(163, 82, 5, 7))

    painter.setPen(QPen(ink, 2))
    painter.setBrush(QColor("#ffffff"))
    painter.drawPath(_sparkle(QPointF(188, 30), 13))
    painter.drawPath(_sparkle(QPointF(214, 140), 7))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(purple.lighter(130))
    painter.drawPath(_sparkle(QPointF(432, 64), 6))

    title = _font(style.families(_SANS), 20, 800, italic=True)
    title.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
    painter.setFont(title)
    painter.setPen(style.color(style.word, purple.lighter(112).name()))
    painter.drawText(QRectF(214, 48, 214, 30), Qt.AlignmentFlag.AlignCenter,
                     _counter_title(word))
    digits = _fit_font(style.families(_SANS), number, 86, 196 if skull else 240, 900,
                       italic=True)
    width = QFontMetricsF(digits).horizontalAdvance(number)
    icon = 36 if skull else 0
    left = 330 - (width + (10 + icon if skull else 0)) / 2
    painter.setFont(digits)
    painter.setPen(style.color(style.number, purple.lighter(118).name()))
    painter.drawText(QPointF(left, 150), number)
    if skull:  # the small evolving skull right of the number
        draw_skull(painter, deaths, QRectF(left + width + 10, 108, icon, icon),
                   "#f1ebff", purple.name())
