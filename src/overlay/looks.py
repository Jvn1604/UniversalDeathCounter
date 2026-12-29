"""
Looks: everything about how the overlay looks, as one bundle per design.

The settings the overlay reads (:data:`LOOK_KEYS`) are the look shown now. Each
design keeps its own bundle: :func:`wear` puts the current one away in its
slot and takes out the other's, so a picture or colour chosen for one
design never shows up in another.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass

from src.core.settings import GAME_LOOK, TABLE, Settings
from src.overlay.designs import DESIGNS
from src.utils.constants import (
    OVERLAY_LINES,
    OVERLAY_PICTURE_PARTS,
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_BORDER,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_COUNT_LABEL,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_DESIGN_BG_MODE,
    SETTING_OVERLAY_DESIGN_FONT,
    SETTING_OVERLAY_DESIGN_LAYOUT,
    SETTING_OVERLAY_DESIGN_NUMBER,
    SETTING_OVERLAY_DESIGN_PANEL,
    SETTING_OVERLAY_DESIGN_WORD,
    SETTING_OVERLAY_EFFECT,
    SETTING_OVERLAY_EFFECT_SPEED,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_LETTER_SPACING,
    SETTING_OVERLAY_LINE_COLOR_PREFIX,
    SETTING_OVERLAY_LINE_PLACE_PREFIX,
    SETTING_OVERLAY_LINE_SIZE_PREFIX,
    SETTING_OVERLAY_LOOK,
    SETTING_OVERLAY_LOOKS,
    SETTING_OVERLAY_NUMBER_BOLD,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_OWN_LINE,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_PICTURE_PREFIX,
    SETTING_OVERLAY_SEAL_TEXT,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_SEPARATOR,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
    SETTING_OVERLAY_STONE_TEXT,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
    SETTING_OVERLAY_USUAL_LOOK,
    SETTING_OVERLAY_WORD_AFTER,
    SETTING_OVERLAY_WORD_COLOR,
    SETTING_OVERLAY_WORD_SIZE,
)

_SAVED = "look:"
_DESIGN_NAMES = tuple(name for name, _label in DESIGNS)
PICTURE_KEYS: tuple[str, ...] = tuple(
    SETTING_OVERLAY_PICTURE_PREFIX + part for part in OVERLAY_PICTURE_PARTS
)
LINE_KEYS: tuple[str, ...] = tuple(
    prefix + line
    for prefix in (SETTING_OVERLAY_LINE_COLOR_PREFIX, SETTING_OVERLAY_LINE_SIZE_PREFIX,
                   SETTING_OVERLAY_LINE_PLACE_PREFIX)
    for line, _place in OVERLAY_LINES
)
# All of Settings → Overlay but the window's own switches (on top, locked, click-through).
LOOK_KEYS: tuple[str, ...] = (
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_BORDER,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_COUNT_LABEL,
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_DESIGN_BG_MODE,
    SETTING_OVERLAY_DESIGN_FONT,
    SETTING_OVERLAY_DESIGN_LAYOUT,
    SETTING_OVERLAY_DESIGN_NUMBER,
    SETTING_OVERLAY_DESIGN_PANEL,
    SETTING_OVERLAY_DESIGN_WORD,
    SETTING_OVERLAY_EFFECT,
    SETTING_OVERLAY_EFFECT_SPEED,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_LETTER_SPACING,
    SETTING_OVERLAY_NUMBER_BOLD,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_OWN_LINE,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_SEAL_TEXT,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_SEPARATOR,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
    SETTING_OVERLAY_STONE_TEXT,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
    SETTING_OVERLAY_WORD_AFTER,
    SETTING_OVERLAY_WORD_COLOR,
    SETTING_OVERLAY_WORD_SIZE,
    *PICTURE_KEYS,
    *LINE_KEYS,
)


def whole(values: Mapping[str, object]) -> dict[str, str]:
    """Every look setting, as canonical text: ``values`` where they're good, else the default."""
    settings = Settings({key: str(value) for key, value in values.items() if key in TABLE})
    return {key: TABLE[key].encode(settings.get(key)) for key in LOOK_KEYS}


_DEFAULTS = whole({})


@dataclass(frozen=True)
class Look:
    """A design and every look setting's value for it."""

    design: str
    values: dict[str, str]

    @classmethod
    def checked(cls, design: object, values: dict[str, str]) -> Look | None:
        """A look from outside, or None if this version doesn't have its design."""
        return cls(design, values) if design in _DESIGN_NAMES else None


def current(settings: Settings) -> Look:
    """The look the overlay has now."""
    return Look(settings.get(SETTING_OVERLAY_DESIGN), whole(settings.stored()))


def dump(looks: Mapping[str, Look]) -> str:
    """Every slot's look as the text of its setting: only what isn't the default."""
    return json.dumps({
        slot: {"design": look.design,
               "values": {k: v for k, v in look.values.items() if v != _DEFAULTS.get(k)}}
        for slot, look in looks.items()
    }, ensure_ascii=False)


def _parse(text: str) -> dict[str, Look]:
    try:
        stored = json.loads(text or "{}")
    except ValueError:
        return {}
    looks = {}
    for slot, entry in stored.items() if isinstance(stored, dict) else ():
        if isinstance(entry, dict) and isinstance(entry.get("values"), dict):
            look = Look.checked(entry.get("design"), whole(entry["values"]))
            if look is not None:
                looks[slot] = look
    return looks


def slot(settings: Settings) -> str:
    """Whose look is shown now: a saved one's, or the design's own."""
    return settings.get(SETTING_OVERLAY_LOOK) or settings.get(SETTING_OVERLAY_DESIGN)


def clean_name(name: str) -> str:
    """A saved look's name as kept and shown."""
    return " ".join("".join(c if c.isprintable() else " " for c in name).split())[:30].strip()


def saved_slot(name: str) -> str:
    """The slot of the player's look ``name`` (never a design's: those have no prefix)."""
    return _SAVED + name


def saved_name(slot: str) -> str:
    """The name of a saved look's slot, "" for a design's."""
    return slot.removeprefix(_SAVED) if slot.startswith(_SAVED) else ""


def remembered(settings: Settings) -> dict[str, Look]:
    """Every slot's look, designs first; the slot shown now has the current one."""
    stored = _parse(settings.get(SETTING_OVERLAY_LOOKS))
    looks = {name: stored.pop(name, None) or Look(name, whole({})) for name in _DESIGN_NAMES}
    return {**looks, **stored, slot(settings): current(settings)}


def wear(settings: Settings, wanted: str) -> None:
    """Show slot ``wanted``, keeping the current look for later. Unknown: nothing happens."""
    looks = remembered(settings)
    if wanted == slot(settings) or wanted not in looks:
        return
    settings.set(SETTING_OVERLAY_LOOKS, dump(looks))
    before, look = current(settings).values, looks[wanted]
    for key, value in look.values.items():
        if value != before[key]:
            settings.set(key, value)
    settings.set(SETTING_OVERLAY_DESIGN, look.design)
    settings.set(SETTING_OVERLAY_LOOK, wanted if saved_name(wanted) else "")


def wear_for_game(settings: Settings, game_id: int | None) -> bool:
    """
    A game was picked: show the look it always uses, or go back to the usual one.
    Returns whether the look changed.
    """
    before, usual = slot(settings), settings.get(SETTING_OVERLAY_USUAL_LOOK)
    wanted = settings.get(GAME_LOOK, game_id) if game_id is not None else ""
    if wanted in remembered(settings):
        if not usual:
            settings.set(SETTING_OVERLAY_USUAL_LOOK, before)
        wear(settings, wanted)
    elif usual:
        wear(settings, usual)
        settings.set(SETTING_OVERLAY_USUAL_LOOK, "")
    return slot(settings) != before


def start(settings: Settings) -> None:
    """
    Once, after the update that gave each design its own look: every design starts
    with what the player had, so nothing changes until they change it.
    """
    if settings.get(SETTING_OVERLAY_LOOKS):
        return
    design, values = settings.get(SETTING_OVERLAY_DESIGN), current(settings).values
    looks = {name: Look(name, dict(values)) for name in _DESIGN_NAMES}
    if design != "classic" and SETTING_OVERLAY_DESIGN_BG_MODE not in settings.stored():
        # Designs show the ticked lines now. One that's already on a stream keeps
        # looking as it did until the player ticks them.
        for key in (SETTING_OVERLAY_SHOW_GAME, SETTING_OVERLAY_SHOW_BOSS,
                    SETTING_OVERLAY_SHOW_CAPTION, SETTING_OVERLAY_SHOW_STATS):
            settings.set(key, False)
            for name in _DESIGN_NAMES[1:]:  # not the Classic card
                looks[name].values[key] = "false"
    settings.set(SETTING_OVERLAY_LOOKS, dump(looks))
