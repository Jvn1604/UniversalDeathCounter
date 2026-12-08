"""Controls: an action is live only while its feature is on, from every input."""

from __future__ import annotations

from src.core.controls import Controls
from src.core.settings import Settings
from src.utils.constants import (
    SETTING_FEATURE_COUNTER,
    SETTING_FEATURE_TIMER,
    SETTING_HOTKEY_TIMER_PAUSE,
    pad_setting,
)


def _controls(**stored: str) -> Controls:
    return Controls(Settings(stored))


def test_each_feature_gates_its_own_actions() -> None:
    everything = _controls()
    assert all(everything.allowed(a) for a in ("increment", "timer_split", "pause_detection"))
    timer_only = _controls(**{SETTING_FEATURE_COUNTER: "false"})
    assert not timer_only.allowed("increment") and not timer_only.allowed("boss_defeated")
    assert timer_only.allowed("timer_split")
    assert timer_only.allowed("pause_detection")  # auto-detect still feeds the run
    counter_only = _controls(**{SETTING_FEATURE_TIMER: "false"})
    assert not counter_only.allowed("timer_split") and counter_only.allowed("increment")


def test_run_only_keys_are_registered_only_during_a_run() -> None:
    controls = _controls(**{SETTING_HOTKEY_TIMER_PAUSE: "num+2"})
    assert controls.keys(run_going=False)["timer_pause_key"] == ""
    assert controls.keys(run_going=True)["timer_pause_key"] == "num+2"
    assert controls.keys(run_going=False)["increment_key"] == "f9"


def test_switched_off_features_free_their_keys_and_combos() -> None:
    controls = _controls(**{SETTING_FEATURE_COUNTER: "false",
                            pad_setting("increment"): "back+dpad_up"})
    assert controls.keys(run_going=True)["increment_key"] == ""
    assert controls.pads()["increment"] == ""
    assert _controls(**{pad_setting("increment"): "back+dpad_up"}).pads()["increment"]

