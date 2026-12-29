"""What the drawn designs share: the parts of a design, fonts and the evolving skull."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QImage,
    QImageReader,
    QPainter,
    QPainterPath,
    QPixmap,
    QTransform,
)

from src.ui.skulls import skull_shape
from src.utils.constants import OVERLAY_PICTURE_HIDDEN

SANS = ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"]


# (part, right, down, size) for each part the player moved, in the canvas's units.
Layout = tuple[tuple[str, float, float, float], ...]
SMALLEST_PART, BIGGEST_PART = 0.3, 3.0
_FARTHEST = 600  # wider than any canvas


def parse_layout(text: str) -> Layout:
    """The stored layout ({part: [right, down, size]}); anything unreadable is left out."""
    try:
        stored = json.loads(text or "{}")
    except ValueError:
        return ()
    layout = []
    for part, place in stored.items() if isinstance(stored, dict) else ():
        try:
            dx, dy, size = (float(value) for value in place)
        except (TypeError, ValueError):
            continue
        if not all(map(math.isfinite, (dx, dy, size))):
            continue
        layout.append((part, min(max(dx, -_FARTHEST), _FARTHEST),
                       min(max(dy, -_FARTHEST), _FARTHEST),
                       min(max(size, SMALLEST_PART), BIGGEST_PART)))
    return tuple(layout)


def layout_text(layout: Layout) -> str:
    """As stored, without the parts that are where the design has them ("" for none)."""
    moved = {part: [round(dx, 1), round(dy, 1), round(size, 2)]
             for part, dx, dy, size in layout if (dx, dy, size) != (0, 0, 1)}
    return json.dumps(moved, sort_keys=True) if moved else ""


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
    panel: str = ""  # the dark panel behind the text
    seal_text: str = ""
    stone_text: str = ""
    pictures: tuple[tuple[str, str], ...] = ()  # (part, path or "hidden")
    layout: Layout = ()

    def color(self, value: str, default: str) -> QColor:
        color = QColor(value) if value else QColor()
        return color if color.isValid() else QColor(default)

    def families(self, default: list[str]) -> list[str]:
        return [self.font] if self.font else default

    def panel_color(self, default: QColor) -> QColor:
        """The player's panel colour, as see-through as the design's own."""
        color = self.color(self.panel, default.name())
        color.setAlpha(default.alpha())
        return color

    def picture(self, part: str) -> str:
        return dict(self.pictures).get(part, "")

    def replaced(self, painter: QPainter, part: str, *rects: QRectF) -> bool:
        """
        Draw the player's picture for ``part`` in each of ``rects``. False if the
        design should draw its own: nothing chosen, or the picture is gone.
        """
        path = self.picture(part)
        if path in ("", OVERLAY_PICTURE_HIDDEN):
            return bool(path)
        image = load_picture(path)
        if image.isNull():
            return False
        for rect in rects:
            draw_picture(painter, image, rect)
        return True

    def moved(self, part: str) -> tuple[float, float, float]:
        """How far right and down the player moved ``part``, and its size (1 = the design's)."""
        return next((tuple(place) for name, *place in self.layout if name == part), (0, 0, 1))

    @contextmanager
    def at(self, painter: QPainter, part: str, place: QRectF) -> Iterator[None]:
        """Draw ``part`` (at ``place`` in the design) where and as big as the player put it."""
        dx, dy, size = self.moved(part)
        if (dx, dy, size) == (0, 0, 1):
            yield
            return
        painter.save()
        middle = place.center()
        painter.translate(middle.x() + dx, middle.y() + dy)
        painter.scale(size, size)
        painter.translate(-middle.x(), -middle.y())
        yield
        painter.restore()


# Draws the word, count and skull (if on) in the player's style, on the design's canvas.
Paint = Callable[[QPainter, str, int, bool, DesignStyle], None]


@dataclass(frozen=True)
class Design:
    """Everything one drawn design is made of; its module ends with one of these."""

    name: str  # as saved in the settings
    label: str
    canvas: tuple[int, int]  # width, height: it's scaled to fit, keeping its shape
    still: Paint  # the whole picture
    # Where each part is drawn, back to front: every one can be moved and resized.
    places: dict[str, QRectF]
    parts: tuple[tuple[str, str], ...] = ()  # (part, label) the player can swap or hide
    places_without_skull: dict[str, QRectF] | None = None  # if the others move up for it
    has_panel: bool = False  # a dark panel, whose colour can be changed


@lru_cache(maxsize=12)
def load_picture(path: str) -> QImage:
    """The player's picture, made small enough to keep (null if it can't be read)."""
    reader = QImageReader(path)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 768:
        reader.setScaledSize(size.scaled(768, 768, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


def draw_picture(painter: QPainter, image: QImage, rect: QRectF) -> None:
    """The whole ``image``, centered in ``rect`` as large as fits."""
    scale = min(rect.width() / image.width(), rect.height() / image.height())
    width, height = image.width() * scale, image.height() * scale
    target = QRectF(rect.center().x() - width / 2, rect.center().y() - height / 2, width, height)
    # Scaled to the real pixels first: the painter alone makes a big picture jagged.
    pixels = painter.deviceTransform().mapRect(target).size().toSize()
    painter.drawImage(target, image.scaled(
        pixels.expandedTo(QSize(1, 1)), Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation))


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


def picture_pixmap(path: str, size: int, ratio: float = 1.0) -> QPixmap | None:
    """The player's picture on a ``size`` px square, or None if it can't be read."""
    image = load_picture(path) if path else QImage()
    if image.isNull():
        return None
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    draw_picture(painter, image, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def skull_at(deaths: int, rect: QRectF) -> QPainterPath:
    """The evolving skull's shape, scaled into ``rect``."""
    transform = QTransform()
    transform.translate(rect.left(), rect.top())
    transform.scale(rect.width() / 100, rect.height() / 100)
    return transform.map(skull_shape(deaths))
