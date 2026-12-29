"""
What the overlay does for a moment when a death counts: pop, shake, glow or a
splash of blood. Only the text and pictures move, never the card or green
screen behind them. The stream page does the same with CSS.
"""

from __future__ import annotations

import math
import random
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap

EFFECTS: tuple[tuple[str, str], ...] = (
    ("none", "None"), ("pop", "Pop"), ("shake", "Shake"), ("glow", "Glow"),
    ("blood", "Blood splash"),
)
SPEEDS: tuple[tuple[str, str], ...] = (("slow", "Slow"), ("normal", "Normal"), ("fast", "Fast"))
DURATION_MS = {"slow": 900, "normal": 600, "fast": 350}
_GLOW = QColor("#ff5468")


def paint_effect(painter: QPainter, effect: str, content: QPixmap, rect: QRectF, t: float) -> None:
    """Draw ``content`` (as big as ``rect``) at moment ``t`` (0 to 1) of ``effect``."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    swell = math.sin(math.pi * t)
    if effect == "pop":  # smaller and back: bigger would be cut off at the window's edge
        middle = rect.center()
        painter.translate(middle)
        painter.scale(1 - 0.18 * swell, 1 - 0.18 * swell)
        painter.translate(-middle)
    elif effect == "shake":
        painter.translate(rect.width() * 0.03 * math.sin(6 * math.pi * t) * (1 - t), 0)
    painter.drawPixmap(rect.topLeft(), content)
    if effect == "glow":
        painter.setOpacity(painter.opacity() * 0.8 * swell)
        painter.drawPixmap(rect.topLeft(), _tinted(content))
    elif effect == "blood":
        painter.setOpacity(min(1.0, 2 * (1 - t)))
        size = min(rect.width(), rect.height() * 2) * min(1.0, 0.5 + 2 * t)
        place = QRectF(0, 0, size, size / 2)
        place.moveCenter(rect.center() + QPointF(0, rect.height() * 0.06 * t))
        painter.drawImage(place, splash())
    painter.restore()


def _tinted(content: QPixmap) -> QPixmap:
    """``content``'s shape in the glow's color."""
    tinted = QPixmap(content)
    painter = QPainter(tinted)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(QRectF(QPointF(), content.deviceIndependentSize()), _GLOW)
    painter.end()
    return tinted


@lru_cache(maxsize=1)
def splash() -> QImage:
    """The blood, twice as wide as high: always the same, drawn once."""
    chance = random.Random(4)
    image = QImage(640, 320, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    middle = QPointF(320, 150)
    path.addEllipse(middle, 74, 46)
    for _ in range(46):  # drops thrown outwards, smaller the farther they get
        angle, far = chance.uniform(0, 2 * math.pi), chance.uniform(0.2, 1)
        size = 5 + 21 * (1 - far) * chance.uniform(0.6, 1.3)
        spot = middle + QPointF(math.cos(angle) * 290 * far, math.sin(angle) * 135 * far)
        path.addEllipse(spot, size, size * chance.uniform(0.6, 1))
    for _ in range(7):  # and some running down
        x, top = chance.uniform(255, 385), chance.uniform(150, 180)
        width, length = chance.uniform(5, 11), chance.uniform(40, 120)
        path.addRoundedRect(QRectF(x, top, width, length), width / 2, width / 2)
        path.addEllipse(QPointF(x + width / 2, top + length), width * 0.75, width * 0.9)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(70, 0, 6))  # a dark rim below, for depth
    painter.drawPath(path.translated(2, 4))
    painter.setBrush(QColor(168, 8, 20))
    painter.drawPath(path)
    painter.end()
    return image
