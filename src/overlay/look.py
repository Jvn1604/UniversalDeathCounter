"""
The overlay's look as plain values: what it shows and how, from Settings and a Snapshot.

The overlay window shows it; the stream page (OBS Browser Source) is sent
:meth:`OverlayLook.stream_state`. Both read the same value, so they can't
drift apart, and the stream page can be tested without a window.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.capture_window import DEFAULT_CARD_COLOR
from src.overlay.count_text import CountStyle
from src.overlay.designs import DesignStyle, is_design, style_from_settings
from src.ui.skulls import TIERS, tier_index
from src.utils.constants import (
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
)


def _rgb(color: str) -> tuple[int, int, int]:
    """``#rgb``, ``#rrggbb`` or ``#aarrggbb`` (Qt's order) as red, green, blue."""
    digits = color.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    digits = digits[-6:]
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


@dataclass(frozen=True)
class OverlayLook:
    """What the overlay shows and how. Build with :meth:`from_settings`, then :meth:`showing`."""

    # From Settings
    counter_source: str = "session"
    font_size: int = 24
    count_style: CountStyle = CountStyle()
    show_game: bool = True
    show_boss: bool = True
    show_caption: bool = True
    show_stats: bool = True
    show_skull: bool = True
    skull_size: int = 150  # % of the number's size
    align: str = "left"
    font: str = ""
    text_color: str = ""
    secondary_color: str = ""  # "" = automatic
    bg_mode: str = "dark"
    card_color: str = DEFAULT_CARD_COLOR
    opacity: float = 0.85
    corner_radius: int = 12
    padding: int = 16
    text_edge: str = ""
    design: str = "classic"
    design_style: DesignStyle = DesignStyle()
    # From the Snapshot
    number: int = 0
    game: str = "No Game Selected"
    boss: str = ""
    caption: str = ""
    stats: str = ""

    @classmethod
    def from_settings(cls, settings: Settings) -> OverlayLook:
        get = settings.get
        return cls(
            counter_source=get(SETTING_OVERLAY_COUNTER_SOURCE),
            font_size=get(SETTING_OVERLAY_FONT_SIZE),
            count_style=CountStyle.from_settings(settings),
            show_game=get(SETTING_OVERLAY_SHOW_GAME),
            show_boss=get(SETTING_OVERLAY_SHOW_BOSS),
            show_caption=get(SETTING_OVERLAY_SHOW_CAPTION),
            show_stats=get(SETTING_OVERLAY_SHOW_STATS),
            show_skull=get(SETTING_OVERLAY_SHOW_SKULL),
            skull_size=get(SETTING_OVERLAY_SKULL_SIZE),
            align=get(SETTING_OVERLAY_ALIGN),
            font=get(SETTING_OVERLAY_FONT),
            text_color=get(SETTING_OVERLAY_TEXT_COLOR),
            secondary_color=get(SETTING_OVERLAY_SECONDARY_COLOR),
            bg_mode=get(SETTING_OVERLAY_BG_MODE),
            card_color=get(SETTING_OVERLAY_CARD_COLOR) or DEFAULT_CARD_COLOR,
            opacity=get(SETTING_OVERLAY_OPACITY),
            corner_radius=get(SETTING_OVERLAY_CORNER_RADIUS),
            padding=get(SETTING_OVERLAY_PADDING),
            text_edge=get(SETTING_OVERLAY_TEXT_OUTLINE),
            design=get(SETTING_OVERLAY_DESIGN),
            design_style=style_from_settings(settings),
        )

    def showing(self, snapshot: CounterSnapshot) -> OverlayLook:
        """This look with ``snapshot``'s counts."""
        number = snapshot.count_for(self.counter_source)
        caption = snapshot.caption_for(self.counter_source, short=True)
        if self.show_skull:
            caption += f"  ·  {TIERS[tier_index(number)].name.upper()}"
        return dataclasses.replace(
            self,
            number=number,
            game=snapshot.game_name or "No Game Selected",
            boss=snapshot.boss_name or "",
            caption=caption,
            stats=f"Session {snapshot.session_deaths}  •  All-time {snapshot.total_deaths}",
        )

    @property
    def skull_px(self) -> int:
        return round(self.font_size * self.skull_size / 100)

    def stream_state(self, active: bool) -> dict:
        """What the stream page shows. ``skull`` and ``frame`` name the pictures it needs."""
        card = ""
        if self.bg_mode == "dark":
            red, green, blue = _rgb(self.card_color)
            card = f"rgba({red},{green},{blue},{self.opacity:.2f})"
        automatic = "#101113" if self.bg_mode == "chroma" else "#dddddd"
        frame = ""
        if is_design(self.design):
            style = abs(hash((self.count_style.word, self.design_style)))
            frame = f"{self.design}-{self.number}-{int(self.show_skull)}-{style}"
        return {
            "active": active,
            "number": self.number,
            "count_html": self.count_style.html(self.number, self.font_size),
            "game": self.game,
            "boss": self.boss,
            "caption": self.caption,
            "stats": self.stats,
            "show": {
                "game": self.show_game,
                "boss": self.show_boss,
                "caption": self.show_caption,
                "stats": self.show_stats,
                "skull": self.show_skull,
            },
            "align": self.align,
            "font": self.font,
            "bold": self.count_style.bold,
            "spacing": self.count_style.letter_spacing,
            "secondary": "#dddddd" if self.bg_mode == "chroma"
            else self.secondary_color or automatic,
            "card": card,
            "radius": self.corner_radius,
            "padding": self.padding,
            "shadow": self.text_edge,
            "skull": f"{tier_index(self.number)}-{self.skull_px}-{self.text_color.lstrip('#')}",
            "skull_px": self.skull_px,
            "animate": True,
            "frame": frame,
        }
