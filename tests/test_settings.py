"""Settings: one typed table of every setting; nothing else touches the stored text."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.settings import ARTWORK_MISSING, ARTWORK_PATH, Settings
from src.utils.constants import (
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_TIMER_PAUSE_BACKGROUND,
    SETTING_TIMER_PAUSE_LOADING,
)

SRC = Path(__file__).resolve().parents[1] / "src"


def test_a_missing_key_gives_the_tables_default() -> None:
    settings = Settings()
    assert settings.get(SETTING_TIMER_PAUSE_LOADING) is True
    assert settings.get(SETTING_TIMER_PAUSE_BACKGROUND) is False
    assert settings.get(SETTING_OVERLAY_FONT_SIZE) == 24
    assert settings.get(SETTING_OVERLAY_OPACITY) == 0.85
    settings.set(SETTING_OVERLAY_FONT_SIZE, 40)
    settings.forget(SETTING_OVERLAY_FONT_SIZE)
    assert settings.get(SETTING_OVERLAY_FONT_SIZE) == 24  # Undo of a first save


def test_a_bad_number_is_pulled_into_range_or_falls_back() -> None:
    settings = Settings({SETTING_OVERLAY_FONT_SIZE: "abc", SETTING_OVERLAY_OPACITY: "7"})
    assert settings.get(SETTING_OVERLAY_FONT_SIZE) == 24
    assert settings.get(SETTING_OVERLAY_OPACITY) == 1.0
    settings.set(SETTING_OVERLAY_FONT_SIZE, "500")
    assert settings.stored()[SETTING_OVERLAY_FONT_SIZE] == "96"


def test_flags_are_stored_as_true_and_false() -> None:
    settings = Settings()
    settings.set(SETTING_OVERLAY_SHOW_GAME, False)
    assert settings.stored()[SETTING_OVERLAY_SHOW_GAME] == "false"
    assert settings.get(SETTING_OVERLAY_SHOW_GAME) is False
    settings.set(SETTING_OVERLAY_SHOW_GAME, "true")  # the text form works too
    assert settings.get(SETTING_OVERLAY_SHOW_GAME) is True
    old = Settings({SETTING_TIMER_PAUSE_BACKGROUND: "True"})  # str(True), from before
    assert old.get(SETTING_TIMER_PAUSE_BACKGROUND) is True


def test_an_unknown_choice_falls_back_to_the_default() -> None:
    assert Settings({SETTING_OVERLAY_BG_MODE: "neon"}).get(SETTING_OVERLAY_BG_MODE) == "dark"
    assert Settings({SETTING_OVERLAY_BG_MODE: "chroma"}).get(SETTING_OVERLAY_BG_MODE) == "chroma"


def test_per_game_keys_take_the_games_id() -> None:
    settings = Settings()
    settings.set(ARTWORK_PATH, "banner.png", 12)
    settings.set(ARTWORK_MISSING, True, 7)
    assert settings.stored() == {"artwork_path_12": "banner.png", "artwork_missing_7": "true"}
    assert settings.get(ARTWORK_PATH, 12) == "banner.png"
    assert settings.get(ARTWORK_MISSING, 12) is False
    with pytest.raises(TypeError):
        settings.get(ARTWORK_PATH)


def test_an_empty_color_means_the_looks_own_where_allowed() -> None:
    settings = Settings({SETTING_OVERLAY_DESIGN_ACCENT: "", SETTING_OVERLAY_TEXT_COLOR: ""})
    assert settings.get(SETTING_OVERLAY_DESIGN_ACCENT) == ""
    assert settings.get(SETTING_OVERLAY_TEXT_COLOR) == "#ff4d4d"  # this one has its own
    assert Settings({SETTING_OVERLAY_DESIGN_ACCENT: "red"}).get(SETTING_OVERLAY_DESIGN_ACCENT) == ""


def test_only_settings_touches_the_stored_settings() -> None:
    raw = re.compile(r"\.(get_setting|set_setting|delete_setting|get_all_settings)\(")
    allowed = {SRC / "core" / "settings.py", SRC / "database" / "database.py"}
    offenders = [
        f"{path.relative_to(SRC)}:{number}"
        for path in SRC.rglob("*.py") if path not in allowed
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if raw.search(line)
    ]
    assert offenders == []


def test_an_endless_number_falls_back_instead_of_crashing() -> None:
    for text in ("inf", "-inf", "1e400"):
        size = Settings({SETTING_OVERLAY_FONT_SIZE: text}).get(SETTING_OVERLAY_FONT_SIZE)
        assert size in (24, 8, 96)
