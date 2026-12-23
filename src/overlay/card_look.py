"""
The card behind the text, as plain values: its background, colors, font and edges.

The overlay, speedrun timer and mini window all paint their card from this;
:class:`~src.overlay.look.OverlayLook` adds what only the overlay shows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtGui import QImageReader

from src.core.settings import Settings
from src.utils.constants import (
    ACCENT_COLOR,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_BORDER,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
)

DEFAULT_CARD_COLOR = "#141416"
BORDER_COLOR = (255, 77, 77, 120)  # red, green, blue, alpha (0-255)


@dataclass(frozen=True)
class CardLook:
    """How a card looks. ``background`` is what's really behind the text."""

    bg_mode: str = "dark"
    bg_image: str = ""  # a readable picture's path, or ""
    card_color: str = DEFAULT_CARD_COLOR
    opacity: float = 0.85
    corner_radius: int = 12
    border: bool = True
    font: str = ""
    text_color: str = ACCENT_COLOR
    secondary_color: str = ""  # "" = automatic
    text_edge: str = "false"  # "outline", "true" (soft shadow) or "false"

    @classmethod
    def from_settings(cls, settings: Settings) -> CardLook:
        return cls(**cls._card_values(settings))

    @staticmethod
    def _card_values(settings: Settings) -> dict[str, Any]:
        get = settings.get
        image = get(SETTING_OVERLAY_BG_IMAGE)
        return {
            "bg_mode": get(SETTING_OVERLAY_BG_MODE),
            "bg_image": image if image and QImageReader(image).canRead() else "",
            "card_color": get(SETTING_OVERLAY_CARD_COLOR) or DEFAULT_CARD_COLOR,
            "opacity": get(SETTING_OVERLAY_OPACITY),
            "corner_radius": get(SETTING_OVERLAY_CORNER_RADIUS),
            "border": get(SETTING_OVERLAY_BORDER),
            "font": get(SETTING_OVERLAY_FONT),
            "text_color": get(SETTING_OVERLAY_TEXT_COLOR),
            "secondary_color": get(SETTING_OVERLAY_SECONDARY_COLOR),
            "text_edge": get(SETTING_OVERLAY_TEXT_OUTLINE),
        }

    @property
    def background(self) -> str:
        """``dark``, ``chroma``, ``transparent`` or ``image``; a missing image shows the card."""
        return "dark" if self.bg_mode == "image" and not self.bg_image else self.bg_mode

    @property
    def secondary(self) -> str:
        """Color for everything but the main number."""
        # Dark on plain green; with the black edge, dark text would be a black blob.
        plain_green = self.background == "chroma" and self.text_edge == "false"
        return self.secondary_color or ("#101113" if plain_green else "#dddddd")
