"""
The overlay's look as plain values: what it shows and how, from Settings and a Snapshot.

The overlay window shows it; the stream page (OBS Browser Source) is sent
:meth:`OverlayLook.stream_state`. Both read the same value, so they can't
drift apart, and the stream page can be tested without a window. They differ
on purpose in two things: Green Screen is see-through on the page (it needs no
key), and the red flash of a counted death is only on the player's screen.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.card_look import BORDER_COLOR, CardLook
from src.overlay.count_text import CountStyle
from src.overlay.designs import DesignStyle, design_size, is_design, style_from_settings
from src.overlay.designs.lines import Line, Lines
from src.ui.skulls import TIERS, tier_index
from src.utils.constants import (
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_DESIGN_BG_MODE,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
)


def _rgb(color: str) -> tuple[int, int, int]:
    """``#rgb``, ``#rrggbb`` or ``#aarrggbb`` (Qt's order) as red, green, blue."""
    digits = color.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    digits = digits[-6:]
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


@dataclass(frozen=True)
class OverlayLook(CardLook):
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
    padding: int = 16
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
        card = cls._card_values(settings)
        if is_design(get(SETTING_OVERLAY_DESIGN)):  # a design has its own choice: nothing
            card["bg_mode"] = get(SETTING_OVERLAY_DESIGN_BG_MODE)
        return cls(
            **card,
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
            padding=get(SETTING_OVERLAY_PADDING),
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

    @property
    def small_scale(self) -> float:
        """The small lines grow with a big number, so viewers can read them too."""
        return max(1.0, self.font_size / 24)

    @property
    def design_opacity(self) -> float:
        """A drawn design has its own card, so Opacity fades all of it (never to nothing)."""
        return max(0.1, min(1.0, self.opacity))

    @property
    def art_opacity(self) -> float:
        """Opacity fades what's behind a design, or the design itself if nothing is."""
        return self.design_opacity if self.background == "transparent" else 1.0

    @property
    def art_padding(self) -> int:
        """Space between a design and the edge of the card or picture behind it."""
        return self.padding if self.background in ("dark", "image") else 0

    def lines(self, secondary: str = "") -> Lines:
        """The ticked lines of text, for around a drawn design."""
        above = [Line(self.game, 17, 600)] if self.show_game else []
        if self.show_boss and self.boss:
            above.append(Line(self.boss, 16))
        below = [Line(self.caption, 13, spacing=2)] if self.show_caption else []
        if self.show_stats:
            below.append(Line(self.stats, 14))
        # With nothing behind them they'd be unreadable on a bright scene: always an edge.
        bare = self.background == "transparent" and self.text_edge == "false"
        return Lines(tuple(above), tuple(below), secondary or self.secondary, self.align,
                     "outline" if bare else self.text_edge, self.design_style.font)

    @property
    def design_size(self) -> tuple[int, int]:
        """A drawn design's whole size (with room for a boss line, picked or not)."""
        lines = dataclasses.replace(self, boss=self.boss or "-").lines()
        width, height = design_size(self.design, self.font_size, lines)
        return width + 2 * self.art_padding, height + 2 * self.art_padding

    @property
    def _stream_secondary(self) -> str:
        return "#dddddd" if self.background == "chroma" else self.secondary

    def stream_lines(self) -> Lines:
        """As on the overlay; on the page Green Screen is see-through, so there's always an edge."""
        lines = self.lines(self._stream_secondary)
        if self.background == "chroma" and lines.edge == "false":
            lines = dataclasses.replace(lines, edge="outline")
        return lines

    def stream_state(self, active: bool) -> dict:
        """What the stream page shows; ``skull``, ``frame`` and ``image`` name its pictures."""
        card = border = image = ""
        if self.background == "dark":
            red, green, blue = _rgb(self.card_color)
            card = f"rgba({red},{green},{blue},{self.opacity:.2f})"
            if self.border:
                *rgb, alpha = BORDER_COLOR
                border = f"rgba({','.join(map(str, rgb))},{alpha / 255:.2f})"
        elif self.background == "image":
            image = hashlib.sha1(self.bg_image.encode()).hexdigest()[:12]  # the path stays private
        frame = ""
        if is_design(self.design):
            style = abs(hash((self.count_style.word, self.design_style, self.stream_lines())))
            frame = f"{self.design}-{self.number}-{int(self.show_skull)}-{style}"
        skull = f"{tier_index(self.number)}-{self.skull_px}-{self.text_color.lstrip('#')}"
        if own := self.design_style.picture("skull"):
            skull += "-" + hashlib.sha1(own.encode()).hexdigest()[:12]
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
            "secondary": self._stream_secondary,
            "card": card,
            "border": border,
            "image": image,
            "opacity": self.opacity,
            "art_opacity": self.art_opacity,
            "radius": self.corner_radius,
            "padding": self.art_padding if frame else self.padding,
            "shadow": self.text_edge,
            "skull": skull,
            "skull_px": self.skull_px,
            "small": round(self.small_scale, 3),
            "animate": True,
            "frame": frame,
        }
