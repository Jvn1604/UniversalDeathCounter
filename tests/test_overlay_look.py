"""The overlay's look as plain values: the stream page's state without any window."""

from __future__ import annotations

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.look import OverlayLook
from src.utils.constants import (
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SKULL_SIZE,
    SETTING_OVERLAY_TEXT_COLOR,
)

SNAPSHOT = CounterSnapshot("Elden Ring", "Margit", 7, 120, boss_deaths=33, save_deaths=55,
                           save_cycle_only=True)


def _state(stored: dict, snapshot: CounterSnapshot = SNAPSHOT) -> dict:
    return OverlayLook.from_settings(Settings(stored)).showing(snapshot).stream_state(True)


def test_the_stream_page_shows_the_counts_and_look() -> None:
    state = _state({
        SETTING_OVERLAY_COUNTER_SOURCE: "boss",
        SETTING_OVERLAY_CARD_COLOR: "#abc",
        SETTING_OVERLAY_OPACITY: "0.5",
        SETTING_OVERLAY_ALIGN: "right",
        SETTING_OVERLAY_FONT_SIZE: "40",
        SETTING_OVERLAY_SKULL_SIZE: "80",
        SETTING_OVERLAY_TEXT_COLOR: "#ff0000",
    })
    assert state["number"] == 33
    assert (state["game"], state["boss"]) == ("Elden Ring", "Margit")
    assert state["caption"] == "THIS BOSS  ·  BLOODIED"  # 33 deaths: the skull's tier
    assert state["stats"] == "Session 7  •  All-time 120"
    assert state["card"] == "rgba(170,187,204,0.50)"
    assert state["align"] == "right"
    assert (state["skull"], state["skull_px"]) == ("3-32-ff0000", 32)
    assert state["frame"] == ""  # the classic look draws no picture


def test_chroma_has_no_card_and_light_text() -> None:
    state = _state({SETTING_OVERLAY_BG_MODE: "chroma", SETTING_OVERLAY_SECONDARY_COLOR: "#123456",
                    SETTING_OVERLAY_SHOW_SKULL: "false"})
    assert state["card"] == ""
    assert state["lines"][0]["color"] == "#dddddd"
    assert state["show"]["skull"] is False
    assert "·" not in state["caption"]  # no tier without the skull
    assert _state({SETTING_OVERLAY_SECONDARY_COLOR: "#123456"})["lines"][0]["color"] == "#123456"


def test_a_design_names_its_picture_by_count() -> None:
    stored = {SETTING_OVERLAY_DESIGN: "neon", SETTING_OVERLAY_COUNTER_SOURCE: "save"}
    state = _state(stored)
    assert state["frame"].startswith("neon-55-1-")
    assert state["caption"].startswith("IN-GAME")  # short: no "this cycle" on the overlay
    more = _state(stored, CounterSnapshot("Elden Ring", None, 7, 120, save_deaths=56))
    assert more["frame"] != state["frame"]  # a new count: a new picture


def test_one_caption_table_for_app_and_overlay() -> None:
    assert SNAPSHOT.caption_for("total") == "ALL-TIME DEATHS"
    assert SNAPSHOT.caption_for("total", short=True) == "ALL-TIME"
    assert SNAPSHOT.caption_for("save") == "IN-GAME DEATHS THIS CYCLE"
