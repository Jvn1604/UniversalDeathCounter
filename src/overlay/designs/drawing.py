"""What the drawn designs share: the parts of a design, fonts and the evolving skull."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QRectF
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QTransform,
)

from src.ui.skulls import skull_shape

SANS = ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"]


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


# Draws the word, count and skull (if on) in the player's style, on the design's canvas.
Paint = Callable[[QPainter, str, int, bool, DesignStyle], None]


@dataclass(frozen=True)
class Design:
    """Everything one drawn design is made of; its module ends with one of these."""

    name: str  # as saved in the settings
    label: str
    canvas: tuple[int, int]  # width, height: it's scaled to fit, keeping its shape
    still: Paint  # the whole picture


@lru_cache(maxsize=16)
def installed(families: tuple[str, ...]) -> str:
    """The first of ``families`` on this PC ("" for the default font)."""
    here = set(QFontDatabase.families())
    return next((family for family in families if family in here), "")


def make_font(families: list[str], size: float, weight: int = 700, italic: bool = False) -> QFont:
    # One family, not the list: a list makes Qt load every fallback font (~45 MB).
    font = QFont()
    family = installed(tuple(families))
    if family:
        font.setFamily(family)
    font.setPixelSize(max(1, round(size)))
    font.setWeight(QFont.Weight(weight))
    font.setItalic(italic)
    return font


def text_path(font: QFont, text: str, center_x: float, baseline: float) -> QPainterPath:
    path = QPainterPath()
    width = QFontMetricsF(font).horizontalAdvance(text)
    path.addText(center_x - width / 2, baseline, font, text)
    return path


def fit_font(families: list[str], text: str, size: float, max_width: float,
             weight: int = 800, italic: bool = False) -> QFont:
    """``size`` px, smaller if ``text`` would be wider than ``max_width``."""
    font = make_font(families, size, weight, italic)
    width = QFontMetricsF(font).horizontalAdvance(text)
    if width > max_width > 0:
        font = make_font(families, size * max_width / width, weight, italic)
    return font


def skull_at(deaths: int, rect: QRectF) -> QPainterPath:
    """The evolving skull's shape, scaled into ``rect``."""
    transform = QTransform()
    transform.translate(rect.left(), rect.top())
    transform.scale(rect.width() / 100, rect.height() / 100)
    return transform.map(skull_shape(deaths))
