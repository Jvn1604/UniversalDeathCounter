"""
Skull evolution: the death count's badge grows meaner every 10 deaths.

0 is a plain skull; each tier adds something you can see at the overlay's size (a
crack, horns, blood, great horns, fangs and a third eye, burning eyes, flames, tusks,
an aura, a high crown). Past 100 each tier has its own colour, on its horns and
crown too, and most have a treasure: floating shards, icicles, a ring and, at 1000,
golden rays.

Everything is drawn with QPainter paths in a 100×100 design space: no image
files, any size stays sharp, and each (tier, size, colour) is drawn once and
cached, so the overlay and Home page pay nothing per death.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)


@dataclass(frozen=True)
class Tier:
    deaths: int  # reached at this many deaths
    name: str
    aura: str = ""  # past 100: the colour that marks the tier
    body: str = ""  # the skull's own colour, if not the theme's


TIERS: tuple[Tier, ...] = (
    Tier(0, "Fresh Spawn"),
    Tier(10, "Bruised"),
    Tier(20, "Horned"),
    Tier(30, "Bloodied"),
    Tier(40, "Hellbound"),
    Tier(50, "Demon"),
    Tier(60, "Fiend"),
    Tier(70, "Infernal"),
    Tier(80, "Archdemon"),
    Tier(90, "Undying"),
    Tier(100, "Death Incarnate"),
    Tier(150, "Gilded Reaper", "#ffc247"),
    Tier(200, "Void Walker", "#a970ff"),
    Tier(300, "Frostbound Lich", "#4fd4ff"),
    Tier(500, "Eternal", "#5dff9a"),
    Tier(1000, "God of Death", "#ff3d55", "#ffd36b"),
)
_FULL_FORM = 10  # TIERS[10]: the whole skull; later tiers have a colour, and treasures


def tier_index(deaths: int) -> int:
    """Which tier a death count has reached."""
    index = 0
    for number, tier in enumerate(TIERS):
        if deaths >= tier.deaths:
            index = number
    return index


def next_tier(deaths: int) -> tuple[Tier | None, float]:
    """The next tier (None at the top) and how far along the way to it (0–1)."""
    index = tier_index(deaths)
    if index + 1 >= len(TIERS):
        return None, 1.0
    low, high = TIERS[index].deaths, TIERS[index + 1].deaths
    return TIERS[index + 1], (max(deaths, 0) - low) / (high - low)


SKULL_BODY = "#ececf1"


def skull_pixmap(
    deaths: int, size: int, color: str = SKULL_BODY, accent: str = "#ff3d55", ratio: float = 1.0
) -> QPixmap:
    """The badge for a death count, ``size`` logical pixels square."""
    return _pixmap(tier_index(deaths), size, color, accent, round(ratio * 4) / 4)


@lru_cache(maxsize=48)
def _pixmap(tier: int, size: int, color: str, accent: str, ratio: float) -> QPixmap:
    pixels = max(1, round(size * ratio))
    image = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(pixels / 100, pixels / 100)
    _draw(painter, tier, QColor(TIERS[tier].body or color), QColor(TIERS[tier].aura or accent))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def skull_shape(deaths: int) -> QPainterPath:
    """
    The skull for a death count as one shape (head, horns, blades, crown, treasures,
    with its eye and nose holes cut out), in a 100 × 100 square: for overlay
    designs that draw it their own way (neon tubes, carved in stone, …).
    """
    tier = tier_index(deaths)
    skull = _body(tier).united(_horns(tier)).united(_crown(tier))
    return skull.subtracted(_holes(tier)).united(_treasure(tier))


def tier_colors(deaths: int, color: str, accent: str) -> tuple[QColor, QColor]:
    """(body, accent) for a count: past 100 each tier has its own colours."""
    tier = TIERS[tier_index(deaths)]
    return QColor(tier.body or color), QColor(tier.aura or accent)


def draw_skull(painter: QPainter, deaths: int, rect: QRectF, color: str, accent: str) -> None:
    """The full skull badge (flames, aura and all) for a count, filling ``rect``."""
    body, glow = tier_colors(deaths, color, accent)
    painter.save()
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / 100, rect.height() / 100)
    _draw(painter, tier_index(deaths), body, glow)
    painter.restore()


# ---------------------------------------------------------------------------
# Drawing (100 × 100 design space, skull centred on x = 50)
# ---------------------------------------------------------------------------
def _mirrored(path: QPainterPath) -> QPainterPath:
    """The path plus its mirror image across the centre line."""
    flip = QTransform(-1, 0, 0, 1, 100, 0)
    return path.united(flip.map(path))


def _polygon(*points: tuple[float, float]) -> QPainterPath:
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    path.closeSubpath()
    return path


def _head() -> QPainterPath:
    head = QPainterPath()
    head.addEllipse(QPointF(50, 46), 26, 25)
    jaw = QPainterPath()
    jaw.addRoundedRect(QRectF(34, 58, 32, 24), 7, 7)
    cheeks = QPainterPath()
    cheeks.addRoundedRect(QRectF(26.5, 46, 47, 18), 9, 9)
    return head.united(jaw).united(cheeks)


def _eyes(angry: bool) -> QPainterPath:
    eye = QPainterPath()
    eye.addEllipse(QPointF(39.5, 53), 8.2, 7.2)
    if angry:  # a slanted brow cuts the top: a scowl
        eye = eye.intersected(_polygon((28, 50), (49, 54.5), (49, 66), (28, 66)))
    return _mirrored(eye)


def _holes(tier: int) -> QPainterPath:
    holes = _eyes(angry=tier >= 1)
    nose = QPainterPath()
    nose.moveTo(50, 59.5)
    nose.cubicTo(52.5, 62, 54, 65, 53, 67.5)
    nose.lineTo(47, 67.5)
    nose.cubicTo(46, 65, 47.5, 62, 50, 59.5)
    holes = holes.united(nose)
    mouth = QPainterPath()
    mouth.addRect(QRectF(37.5, 72.6, 25, 1.7))
    for x in (41.6, 46, 50.4 - 0.4, 54.4, 58.6):
        mouth.addRect(QRectF(x - 0.8, 72.6, 1.6, 9.5))
    holes = holes.united(mouth)
    if tier in (1, 2, 3):  # a crack in the skull (the crown's middle spike covers it later)
        holes = holes.united(_polygon(
            (55, 20), (59, 27), (56, 31), (62, 40), (58.5, 32), (62, 27.5), (59, 20.5)))
    if tier >= 5:
        holes = holes.united(_third_eye())
    if tier >= 6:  # ridges across the horns
        holes = holes.united(_mirrored(
            _stripe((13, 24), (21, 19.5), 1.8).united(_stripe((18, 32), (26, 25), 1.8))))
    return holes


def _third_eye() -> QPainterPath:
    return _polygon((50, 27.5), (54.5, 35), (50, 42.5), (45.5, 35))


def _stripe(start: tuple[float, float], end: tuple[float, float], width: float) -> QPainterPath:
    """A straight cut from ``start`` to ``end``."""
    (x1, y1), (x2, y2) = start, end
    length = math.hypot(x2 - x1, y2 - y1)
    dx, dy = -(y2 - y1) / length * width / 2, (x2 - x1) / length * width / 2
    return _polygon((x1 + dx, y1 + dy), (x2 + dx, y2 + dy), (x2 - dx, y2 - dy), (x1 - dx, y1 - dy))


def _horns(tier: int) -> QPainterPath:
    horn = QPainterPath()
    if tier == 0:
        return horn
    if tier == 1:  # nubs
        horn.moveTo(29.5, 34)
        horn.quadTo(24, 25, 27.5, 16)
        horn.quadTo(31, 24, 37.5, 26.5)
    elif tier in (2, 3):  # proper horns
        horn.moveTo(28.5, 37)
        horn.cubicTo(20, 30, 19, 18, 23, 6)
        horn.cubicTo(26, 17, 30, 23, 38.5, 25.5)
    else:  # great sweeping horns
        horn.moveTo(27.5, 39)
        horn.cubicTo(12, 36, 7, 20, 13, 2)
        horn.cubicTo(16, 15, 23, 23, 38.5, 25)
    horn.closeSubpath()
    return _mirrored(horn)


def _blades(tier: int) -> QPainterPath:
    """Cheek blades (30+), fangs (50+) and great tusks (80+)."""
    blades = QPainterPath()
    if tier >= 3:
        blades = blades.united(_polygon((28, 48), (13, 56), (28.5, 62)))
    if tier >= 5:
        blades = blades.united(_polygon((35, 78), (37.5, 94), (42.5, 80)))
    if tier >= 8:
        tusk = QPainterPath()
        tusk.moveTo(34.5, 63)
        tusk.cubicTo(25, 64, 17, 71, 15, 91)
        tusk.cubicTo(21, 80, 27, 77, 35, 76)
        tusk.closeSubpath()
        blades = blades.united(tusk)
    return _mirrored(blades)


def _crown(tier: int) -> QPainterPath:
    crown = QPainterPath()
    if tier >= 4:  # one spike
        crown = crown.united(_polygon((46, 24), (50, 4 if tier < _FULL_FORM else 1), (54, 24)))
    if tier >= 7:  # three
        top = 11 if tier < _FULL_FORM else 5
        crown = crown.united(_mirrored(_polygon((36.5, 27), (38.5, top), (44, 23.5))))
    if tier >= _FULL_FORM:  # five, on a band
        crown = crown.united(_mirrored(_polygon((29, 32), (27, 11), (36, 27))))
    return crown


def _body(tier: int) -> QPainterPath:
    body = _head().united(_blades(tier))
    if tier >= 2:  # nose ring
        ring = QPainterPath()
        ring.addEllipse(QPointF(50, 86.5), 5.9, 5.9)
        hole = QPainterPath()
        hole.addEllipse(QPointF(50, 86.5), 3.3, 3.3)
        body = body.united(ring).subtracted(hole)
    return body


def _treasure(tier: int) -> QPainterPath:
    """What some tiers past 100 have around the skull."""
    name, treasure = TIERS[tier].name, QPainterPath()
    if name == "Void Walker":  # floating shards
        treasure = _mirrored(_polygon((7, 38), (11.5, 47), (7, 56), (2.5, 47)))
    elif name == "Frostbound Lich":  # icicles under the horns
        for x, top, length in ((13.5, 29, 15), (18.5, 34, 19), (23.5, 37, 10)):
            treasure = treasure.united(
                _polygon((x - 2.6, top), (x, top + length), (x + 2.6, top)))
        treasure = _mirrored(treasure)
    elif name == "Eternal":  # an unbroken ring
        treasure.addEllipse(QPointF(50, 50), 48.5, 48.5)
        inside = QPainterPath()
        inside.addEllipse(QPointF(50, 50), 46, 46)
        treasure = treasure.subtracted(inside)
    return treasure


def _tongue(angle: float, reach: float, width: float, bend: float) -> QPainterPath:
    """A flame from behind the skull: ``angle`` in degrees (90: up), its tip bent upwards."""
    at = math.radians(angle)
    ux, uy = math.cos(at), -math.sin(at)
    nx, ny = -uy, ux

    def spot(along: float, aside: float) -> QPointF:
        return QPointF(50 + ux * along + nx * aside, 50 + uy * along + ny * aside)

    tongue = QPainterPath(spot(14, -width))
    tongue.cubicTo(spot(reach * 0.6, -width * 1.3), spot(reach * 0.75, bend * 0.2),
                   spot(reach, bend))
    tongue.cubicTo(spot(reach * 0.85, bend * 0.8 + width * 0.6), spot(reach * 0.6, width * 1.2),
                   spot(14, width))
    tongue.closeSubpath()
    return tongue


def _flames(size: float = 1.0) -> QPainterPath:
    """Tongues of fire licking out from behind the skull (70+)."""
    fire = QPainterPath()
    for angle, reach, width in ((12, 45, 8), (-14, 47, 9), (-40, 45, 8), (67, 47, 7)):
        fire = fire.united(_tongue(angle, reach * size, width * size, -5 if angle < 60 else 3))
    return _mirrored(fire)


def _rays() -> QPainterPath:
    """The last tier: a sunburst."""
    rays = QPainterPath()
    for number in range(24):
        at, half = math.radians(number * 15 + 7.5), math.radians(2.6)
        rays = rays.united(_polygon((50, 50), *(
            (50 + 50 * math.cos(a), 50 + 50 * math.sin(a)) for a in (at - half, at + half))))
    return rays


def _draw(painter: QPainter, tier: int, color: QColor, accent: QColor) -> None:
    last = tier == len(TIERS) - 1
    if last:
        painter.fillPath(_rays(), QColor(color.red(), color.green(), color.blue(), 90))
    if tier >= 9:  # aura
        glow = QRadialGradient(QPointF(50, 50), 50)
        halo = QColor(accent)
        halo.setAlpha(170)
        glow.setColorAt(0.45, halo)
        glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.fillRect(QRectF(0, 0, 100, 100), glow)
    if tier >= 7:
        painter.fillPath(_flames(), accent.darker(150))
        painter.fillPath(_flames(0.85), accent)

    holes = _holes(tier)
    horns, crown = _horns(tier).subtracted(holes), _crown(tier)
    edge = QPen(accent.darker(260), 1.2)  # sets the skull off from its own flames
    trim = accent.lighter(125)
    if tier > _FULL_FORM:
        painter.fillPath(_treasure(tier), trim)
        painter.strokePath(horns.united(_body(tier)), edge)
    if tier >= _FULL_FORM:  # a crown of its own colour, behind the head
        painter.strokePath(crown, edge)
    painter.fillPath(crown, trim if tier >= _FULL_FORM and not last else color)
    painter.fillPath(horns, trim if tier > _FULL_FORM and not last else color)
    painter.fillPath(_body(tier).subtracted(holes), color)
    if tier >= 3:  # blood
        drop = QPainterPath(QPointF(35, 58))
        drop.cubicTo(34, 66, 32.5, 67, 35, 69.5)
        drop.cubicTo(38, 67, 36.5, 66, 38, 58)
        drop.closeSubpath()
        painter.fillPath(_mirrored(drop) if tier >= 6 else drop, accent)
    if tier >= 6:  # burning eyes
        painter.fillPath(_eyes(angry=True).united(_third_eye()), accent)
