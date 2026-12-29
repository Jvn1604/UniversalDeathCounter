"""
The player's settings: every key's type, default and range, in one table.

Settings reads and writes the stored text through a small store (the profile's
:class:`~src.database.database.Database`, or a plain dict in tests and previews)
and is the only code that touches it. ``get`` always returns a usable value of
the key's type: a missing key gives the table's default, a bad stored value
falls back to the default (numbers are pulled into their range), so one odd
value can never break a window. ``set`` stores the canonical text of whatever
``get`` would return.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, Protocol

from src.utils.constants import (
    ACCENT_COLOR,
    CONTROL_ACTIONS,
    DEFAULT_COUNTER_SOURCE,
    DEFAULT_TEXT_EDGE,
    OVERLAY_LINES,
    OVERLAY_PICTURE_PARTS,
    SETTING_BOSS_AUTO_ADVANCE,
    SETTING_BOSS_DETECTION,
    SETTING_CHECK_UPDATES,
    SETTING_CONFIRM_CLOSE,
    SETTING_DEATHS_TXT_ENABLED,
    SETTING_DEATHS_TXT_PATH,
    SETTING_DEATHS_TXT_TEMPLATE,
    SETTING_DETECT_FLASH,
    SETTING_DETECT_SOUND,
    SETTING_DETECTION_COOLDOWN,
    SETTING_FEATURE_CONSOLE,
    SETTING_FEATURE_MINI,
    SETTING_FEATURE_STATS,
    SETTING_GAME_ARTWORK,
    SETTING_LANGUAGE,
    SETTING_LAST_BOSS_ID,
    SETTING_LAST_GAME_ID,
    SETTING_LAST_PAGE,
    SETTING_LAST_SEEN_VERSION,
    SETTING_MAIN_WINDOW_GEOMETRY,
    SETTING_MINI_GEOMETRY,
    SETTING_MINIMIZE_TO_TRAY,
    SETTING_OBS_HOST,
    SETTING_OBS_PASSWORD,
    SETTING_OBS_PORT,
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_ALWAYS_ON_TOP,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_BORDER,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CLICK_THROUGH,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_COUNT_LABEL,
    SETTING_OVERLAY_COUNTER_SOURCE,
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
    SETTING_OVERLAY_EVER_SHOWN,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_GEOMETRY,
    SETTING_OVERLAY_LETTER_SPACING,
    SETTING_OVERLAY_LINE_COLOR_PREFIX,
    SETTING_OVERLAY_LINE_PLACE_PREFIX,
    SETTING_OVERLAY_LINE_SIZE_PREFIX,
    SETTING_OVERLAY_LOCKED,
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
    SETTING_OVERLAY_STATE,
    SETTING_OVERLAY_STONE_TEXT,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
    SETTING_OVERLAY_USUAL_LOOK,
    SETTING_OVERLAY_WORD_AFTER,
    SETTING_OVERLAY_WORD_COLOR,
    SETTING_OVERLAY_WORD_SIZE,
    SETTING_PHONE_REMOTE,
    SETTING_PHONE_REMOTE_KEY,
    SETTING_QUICK_START_HIDDEN,
    SETTING_SAVE_DEATHS_PREFIX,
    SETTING_SIDEBAR_COLLAPSED,
    SETTING_STREAM_OVERLAY,
    SETTING_THEME,
    SETTING_UI_BG_DIM,
    SETTING_UI_BG_IMAGE,
    SETTING_UI_COUNTER_COLOR,
    SETTING_UI_FONT,
    SETTING_UI_TEXT_COLOR,
    SETTING_WELCOME_SHOWN,
    pad_setting,
)

# Per-game keys: the prefix, then the game's id (``artwork_path_12``).
ARTWORK_PATH = "artwork_path_"
ARTWORK_MISSING = "artwork_missing_"
GAME_LOOK = "overlay_game_look_"  # the overlay look this game always uses ("" = the usual)
SAVE_DEATHS = SETTING_SAVE_DEATHS_PREFIX
PER_GAME_PREFIXES = (SAVE_DEATHS, ARTWORK_PATH, ARTWORK_MISSING, GAME_LOOK)


# ----------------------------------------------------------------
# Kinds of setting
# ----------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Flag:
    default: bool

    def decode(self, text: str) -> bool:
        text = text.strip().lower()  # "True": str() of a bool, from before Settings
        if text in ("true", "false"):
            return text == "true"
        return self.default

    def encode(self, value: Any) -> str:
        if isinstance(value, str):
            value = self.decode(value)
        return "true" if value else "false"


@dataclass(frozen=True, slots=True)
class Number:
    """A whole number (``kind=int``) or a decimal (``kind=float``) kept in [low, high]."""

    default: float
    low: float
    high: float
    kind: type = int

    def decode(self, text: str) -> Any:
        try:
            value = self.kind(float(text)) if self.kind is int else float(text)
        except (TypeError, ValueError, OverflowError):  # "inf": not a number either
            return self.kind(self.default)
        if value != value:  # NaN
            return self.kind(self.default)
        return self.kind(min(max(value, self.low), self.high))

    def encode(self, value: Any) -> str:
        return str(self.decode(str(value)))


@dataclass(frozen=True, slots=True)
class Text:
    default: str = ""

    def decode(self, text: str) -> str:
        return text

    def encode(self, value: Any) -> str:
        return "" if value is None else str(value)


@dataclass(frozen=True, slots=True)
class Choice:
    default: str
    values: tuple[str, ...]

    def decode(self, text: str) -> str:
        return text if text in self.values else self.default

    def encode(self, value: Any) -> str:
        return self.decode(str(value))


@dataclass(frozen=True, slots=True)
class Color:
    """``#rrggbb`` (or ``#rgb``); ``""`` only where the default is ``""`` (the look's own)."""

    default: str = ""

    def decode(self, text: str) -> str:
        text = text.strip()
        if text == "" and self.default == "":
            return ""
        digits = text[1:]
        if (
            text.startswith("#")
            and len(digits) in (3, 6, 8)
            and all(c in "0123456789abcdefABCDEF" for c in digits)
        ):
            return text
        return self.default

    def encode(self, value: Any) -> str:
        return self.decode(str(value))


Kind = Flag | Number | Text | Choice | Color

_ON, _OFF = Flag(True), Flag(False)

# ----------------------------------------------------------------
# Every setting
# ----------------------------------------------------------------
TABLE: dict[str, Kind] = {
    # Look
    SETTING_THEME: Text("dark"),  # downloaded themes add names
    SETTING_LANGUAGE: Text("en"),
    SETTING_UI_TEXT_COLOR: Color(),
    SETTING_UI_COUNTER_COLOR: Color(),
    SETTING_UI_FONT: Text(),
    SETTING_UI_BG_IMAGE: Text(),
    SETTING_UI_BG_DIM: Number(60, 0, 90),
    SETTING_GAME_ARTWORK: _OFF,
    SETTING_SIDEBAR_COLLAPSED: _OFF,
    # Overlay
    SETTING_OVERLAY_STATE: Choice("off", ("on", "behind", "off")),
    SETTING_OVERLAY_EVER_SHOWN: _OFF,
    SETTING_OVERLAY_GEOMETRY: Text(),
    SETTING_OVERLAY_FONT_SIZE: Number(24, 10, 96),
    SETTING_OVERLAY_OPACITY: Number(0.85, 0.1, 1.0, float),
    SETTING_OVERLAY_ALWAYS_ON_TOP: _ON,
    SETTING_OVERLAY_CLICK_THROUGH: _OFF,
    SETTING_OVERLAY_LOCKED: _OFF,
    SETTING_OVERLAY_BG_MODE: Choice("dark", ("dark", "chroma", "transparent", "image")),
    SETTING_OVERLAY_BG_IMAGE: Text(),
    SETTING_OVERLAY_CARD_COLOR: Color(),
    SETTING_OVERLAY_CORNER_RADIUS: Number(12, 0, 60),
    SETTING_OVERLAY_BORDER: _ON,
    SETTING_OVERLAY_TEXT_COLOR: Color(ACCENT_COLOR),
    SETTING_OVERLAY_SECONDARY_COLOR: Color(),
    SETTING_OVERLAY_FONT: Text(),
    SETTING_OVERLAY_TEXT_OUTLINE: Choice(DEFAULT_TEXT_EDGE, ("outline", "true", "false")),
    SETTING_OVERLAY_COUNTER_SOURCE: Choice(
        DEFAULT_COUNTER_SOURCE, ("session", "boss", "total", "save")
    ),
    SETTING_OVERLAY_SHOW_GAME: _ON,
    SETTING_OVERLAY_SHOW_BOSS: _ON,
    SETTING_OVERLAY_SHOW_STATS: _ON,
    SETTING_OVERLAY_SHOW_SKULL: _ON,
    SETTING_OVERLAY_SHOW_CAPTION: _ON,
    SETTING_OVERLAY_COUNT_LABEL: Text("DEATH"),
    SETTING_OVERLAY_SEPARATOR: Text("-"),
    SETTING_OVERLAY_WORD_AFTER: _OFF,
    SETTING_OVERLAY_WORD_COLOR: Color(),
    SETTING_OVERLAY_WORD_SIZE: Number(100, 30, 200),
    SETTING_OVERLAY_NUMBER_BOLD: _ON,
    SETTING_OVERLAY_LETTER_SPACING: Number(0, -4, 20),
    SETTING_OVERLAY_PADDING: Number(16, 0, 60),
    SETTING_OVERLAY_SKULL_SIZE: Number(150, 50, 300),
    SETTING_OVERLAY_ALIGN: Choice("left", ("left", "center", "right")),
    SETTING_OVERLAY_DESIGN: Text("classic"),  # designs are checked where they're drawn
    SETTING_OVERLAY_DESIGN_ACCENT: Color(),
    SETTING_OVERLAY_DESIGN_NUMBER: Color(),
    SETTING_OVERLAY_DESIGN_WORD: Color(),
    SETTING_OVERLAY_DESIGN_FONT: Text(),
    SETTING_OVERLAY_DESIGN_PANEL: Color(),
    SETTING_OVERLAY_DESIGN_BG_MODE: Choice(
        "transparent", ("transparent", "dark", "chroma", "image")
    ),
    SETTING_OVERLAY_DESIGN_LAYOUT: Text(),
    SETTING_OVERLAY_EFFECT: Choice("pop", ("none", "pop", "shake", "glow", "blood")),
    SETTING_OVERLAY_EFFECT_SPEED: Choice("normal", ("slow", "normal", "fast")),
    SETTING_OVERLAY_LOOK: Text(),
    SETTING_OVERLAY_USUAL_LOOK: Text(),
    SETTING_OVERLAY_LOOKS: Text(),  # read by src.overlay.looks
    SETTING_OVERLAY_OWN_LINE: Text(),
    SETTING_OVERLAY_SEAL_TEXT: Text(),
    SETTING_OVERLAY_STONE_TEXT: Text(),
    SETTING_STREAM_OVERLAY: _OFF,
    # Features (all on unless Settings turned one off)
    SETTING_FEATURE_MINI: _ON,
    SETTING_FEATURE_STATS: _ON,
    SETTING_FEATURE_CONSOLE: _ON,
    # Behaviour
    SETTING_MINIMIZE_TO_TRAY: _OFF,
    SETTING_CONFIRM_CLOSE: _ON,
    SETTING_CHECK_UPDATES: _ON,
    SETTING_QUICK_START_HIDDEN: _OFF,
    SETTING_WELCOME_SHOWN: Text(),  # "", "true" or "false": shown, or chosen not to
    SETTING_LAST_SEEN_VERSION: Text(),
    SETTING_LAST_PAGE: Text(),
    SETTING_LAST_GAME_ID: Text(),
    SETTING_LAST_BOSS_ID: Text(),
    SETTING_MAIN_WINDOW_GEOMETRY: Text(),
    SETTING_MINI_GEOMETRY: Text(),
    SETTING_DEATHS_TXT_ENABLED: _OFF,
    SETTING_DEATHS_TXT_PATH: Text(),  # "" = SAVES_DIR/deaths.txt
    SETTING_DEATHS_TXT_TEMPLATE: Text("{game} - {boss}: {deaths}"),
    # Detection
    SETTING_DETECTION_COOLDOWN: Number(8, 1, 120),
    SETTING_DETECT_FLASH: _ON,
    SETTING_DETECT_SOUND: _ON,
    SETTING_BOSS_DETECTION: _ON,
    SETTING_BOSS_AUTO_ADVANCE: _ON,
    SETTING_OBS_HOST: Text(),
    SETTING_OBS_PORT: Text(),  # "" = OBS's default port
    SETTING_OBS_PASSWORD: Text(),
    SETTING_PHONE_REMOTE: _OFF,
    SETTING_PHONE_REMOTE_KEY: Text(),
    # Per-game (prefix + game id)
    SAVE_DEATHS: Text(),  # JSON, decoded by SaveCount
    ARTWORK_PATH: Text(),
    GAME_LOOK: Text(),
    ARTWORK_MISSING: _OFF,
}
for _part in OVERLAY_PICTURE_PARTS:
    TABLE[SETTING_OVERLAY_PICTURE_PREFIX + _part] = Text()
for _line, _place in OVERLAY_LINES:
    TABLE[SETTING_OVERLAY_LINE_COLOR_PREFIX + _line] = Color("")
    TABLE[SETTING_OVERLAY_LINE_SIZE_PREFIX + _line] = Number(100, 50, 250)
    TABLE[SETTING_OVERLAY_LINE_PLACE_PREFIX + _line] = Choice(_place, ("above", "below"))
# Controls: each action's key (with its default) and controller combo.
for _action, _label, _key, _default in CONTROL_ACTIONS:
    TABLE[_key] = Text(_default)
    TABLE[pad_setting(_action)] = Text()


class Store(Protocol):
    """Where the text lives: :class:`Database` has these, :class:`_DictStore` wraps a dict."""

    def get_setting(self, key: str, default: str = "") -> str: ...
    def set_setting(self, key: str, value: Any) -> None: ...
    def delete_setting(self, key: str) -> None: ...
    def get_all_settings(self) -> dict[str, str]: ...


class _DictStore:
    def __init__(self, values: MutableMapping[str, str]) -> None:
        self._values = values

    def get_setting(self, key: str, default: str = "") -> str:
        return self._values.get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        self._values[key] = str(value)

    def delete_setting(self, key: str) -> None:
        self._values.pop(key, None)

    def get_all_settings(self) -> dict[str, str]:
        return dict(self._values)


_MISSING = "\0missing"


class Settings:
    """
    The player's settings, typed.

    ``Settings(database)`` in the app; ``Settings({"overlay_font_size": "30"})``
    in tests and live previews (a dict of stored text: anything not in it is
    its default).
    """

    def __init__(self, store: Store | Mapping[str, str] | None = None) -> None:
        if store is None or isinstance(store, Mapping):
            store = _DictStore(dict(store or {}))
        self._store: Store = store

    @staticmethod
    def _key(key: str, game_id: int | None) -> tuple[str, Kind]:
        kind = TABLE[key]
        if key in PER_GAME_PREFIXES:
            if game_id is None:
                raise TypeError(f"{key!r} is per game: pass the game's id")
            return f"{key}{game_id}", kind
        return key, kind

    def get(self, key: str, game_id: int | None = None) -> Any:
        """The setting's value, of its kind's type; its default if unset or unreadable."""
        full, kind = self._key(key, game_id)
        text = self._store.get_setting(full, _MISSING)
        if text == _MISSING:
            return kind.default if not isinstance(kind, Number) else kind.kind(kind.default)
        return kind.decode(text)

    def set(self, key: str, value: Any, game_id: int | None = None) -> None:
        """Store ``value`` (the kind's type, or its text form) as canonical text."""
        full, kind = self._key(key, game_id)
        self._store.set_setting(full, kind.encode(value))

    def forget(self, key: str, game_id: int | None = None) -> None:
        """Remove a stored value, so the default applies again."""
        full, _kind = self._key(key, game_id)
        self._store.delete_setting(full)

    def stored(self) -> dict[str, str]:
        """Everything stored, as text (for undo, export, previews, copying to a profile)."""
        return self._store.get_all_settings()

    def restore(self, values: Mapping[str, str], drop: Iterable[str] = ()) -> None:
        """Put stored text back as it was, and remove the ``drop`` keys (undo, copying)."""
        for key, text in values.items():
            self._store.set_setting(key, text)
        for key in drop:
            self._store.delete_setting(key)
