"""
Overlay designs: whole looks for the death count, drawn in code.

``classic`` is the regular overlay (card, lines of text, skull). The others
are drawn on a fixed canvas, scaled to fit the overlay window, so they cost no
image files and stay sharp at any size. Each is one module here, ending with its
:class:`Design`; adding or removing a design is that module and its line in
``_DRAWN``.

Each shows the evolving skull (a new look every 10 deaths, new colours past
100: :mod:`src.ui.skulls`) in its own style.

The same drawing makes the picture the OBS Browser Source page shows.
"""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QTransform

from src.core.settings import Settings
from src.overlay.designs import banner, hud, neon, seal, tombstone
from src.overlay.designs.drawing import Design, DesignStyle, parse_layout
from src.overlay.designs.lines import Lines
from src.utils.constants import (
    OVERLAY_PICTURE_PARTS,
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_DESIGN_FONT,
    SETTING_OVERLAY_DESIGN_LAYOUT,
    SETTING_OVERLAY_DESIGN_NUMBER,
    SETTING_OVERLAY_DESIGN_PANEL,
    SETTING_OVERLAY_DESIGN_WORD,
    SETTING_OVERLAY_PICTURE_PREFIX,
    SETTING_OVERLAY_SEAL_TEXT,
    SETTING_OVERLAY_STONE_TEXT,
)

# In the order Settings lists them.
_DRAWN: dict[str, Design] = {
    module.DESIGN.name: module.DESIGN for module in (seal, neon, tombstone, banner, hud)
}
DESIGNS: tuple[tuple[str, str], ...] = (
    ("classic", "Classic card"),
    *((design.name, design.label) for design in _DRAWN.values()),
)


def style_from_settings(settings: Settings) -> DesignStyle:
    """The player's design touches from the settings."""
    pictures = ((part, settings.get(SETTING_OVERLAY_PICTURE_PREFIX + part))
                for part in OVERLAY_PICTURE_PARTS)
    return DesignStyle(
        accent=settings.get(SETTING_OVERLAY_DESIGN_ACCENT),
        number=settings.get(SETTING_OVERLAY_DESIGN_NUMBER),
        word=settings.get(SETTING_OVERLAY_DESIGN_WORD),
        font=settings.get(SETTING_OVERLAY_DESIGN_FONT),
        panel=settings.get(SETTING_OVERLAY_DESIGN_PANEL),
        seal_text=settings.get(SETTING_OVERLAY_SEAL_TEXT).strip(),
        stone_text=settings.get(SETTING_OVERLAY_STONE_TEXT).strip(),
        pictures=tuple((part, value) for part, value in pictures if value),
        layout=parse_layout(settings.get(SETTING_OVERLAY_DESIGN_LAYOUT)),
    )


def swappable_parts(name: str) -> tuple[str, ...]:
    """The parts of this design (besides the skull) that can be the player's own picture."""
    return tuple(part for part, _label in _DRAWN[name].parts) if is_design(name) else ()


def has_panel(name: str) -> bool:
    return is_design(name) and _DRAWN[name].has_panel


# (part, label) of every design, for Settings.
PARTS: tuple[tuple[str, str], ...] = tuple(
    part for design in _DRAWN.values() for part in design.parts
)


_PART_LABELS = dict(PARTS) | {
    "skull": "Skull", "number": "Number", "word": "Word", "text": "Text on the stone",
}


def part_places(name: str, skull: bool = True) -> dict[str, tuple[str, QRectF]]:
    """The label and place of every part that can be moved, back to front."""
    if not is_design(name):
        return {}
    design = _DRAWN[name]
    places = design.places if skull else design.places_without_skull or design.places
    return {part: (_PART_LABELS[part], place) for part, place in places.items()
            if skull or part != "skull"}


def canvas_size(name: str) -> tuple[int, int]:
    return _DRAWN[name].canvas


def is_design(name: str) -> bool:
    return name in _DRAWN


def _whole(name: str, lines: Lines) -> tuple[float, float]:
    """The canvas with the lines above and below it."""
    width, height = _DRAWN[name].canvas
    return width, height + lines.height_above + lines.height_below


def design_size(name: str, number_size: int, lines: Lines | None = None) -> tuple[int, int]:
    """A design's size for the overlay's Number size setting (24, the default: 3/4 size)."""
    width, height = _whole(name, lines or Lines())
    scale = max(number_size, 1) / 32
    return round(width * scale), round(height * scale)


def word_for(word: str) -> str:
    """The word a design shows: "DEATH" (the default) reads "Deaths" there."""
    return "Deaths" if word.strip().upper() == "DEATH" else word.strip()


def design_transform(rect: QRectF, design: str, lines: Lines) -> QTransform:
    """From the design's canvas to where :func:`paint_design` draws it in ``rect``."""
    width, height = _whole(design, lines)
    scale = min(rect.width() / width, rect.height() / height)
    return (QTransform.fromTranslate(rect.center().x() - width * scale / 2,
                                     rect.center().y() - height * scale / 2)
            .scale(scale, scale).translate(0, lines.height_above))


def paint_design(
    painter: QPainter, rect: QRectF, design: str, word: str, number: int, skull: bool = True,
    style: DesignStyle | None = None, lines: Lines | None = None,
) -> None:
    """Draw ``design`` centered in ``rect``, as large as fits (``skull``: with the skull)."""
    lines = lines or Lines()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setTransform(design_transform(rect, design, lines), True)
    painter.save()
    _DRAWN[design].still(painter, word_for(word), number, skull, style or DesignStyle())
    painter.restore()
    lines.paint(painter, *_DRAWN[design].canvas)
    painter.restore()


def render_png(
    design: str, word: str, number: int, width: int = 760, skull: bool = True,
    style: DesignStyle | None = None, lines: Lines | None = None,
) -> bytes:
    """The design as a transparent PNG (for the OBS Browser Source page)."""
    canvas_w, canvas_h = _whole(design, lines or Lines())
    image = QImage(width, round(width * canvas_h / canvas_w), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    paint_design(painter, QRectF(image.rect()), design, word, number, skull, style, lines)
    painter.end()
    return png_bytes(image)


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)
