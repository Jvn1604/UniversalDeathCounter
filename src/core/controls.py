"""
Controls: which actions are live, and which keys and controller combos to listen for.

An action is what a key, a controller combo or a phone button does (+1 death,
timer split...). It's live only while its feature is on: the death counter's
actions with the death counter, the timer's with the timer. Keyboard, controller
and phone all ask :meth:`Controls.allowed` before running one.
"""

from __future__ import annotations

from src.core.settings import Settings
from src.utils.constants import (
    CONTROL_ACTIONS,
    SETTING_FEATURE_COUNTER,
    SETTING_FEATURE_TIMER,
    pad_setting,
)

# The death counter's actions (off with it: the app is then a speedrun timer).
# Pause Auto-detect isn't one: auto-detect also feeds a run's deaths and auto-pause.
COUNTER_ACTIONS = frozenset({"increment", "decrement", "undo", "toggle_overlay", "calibrate",
                             "prev_boss", "next_boss", "boss_defeated"})
# Timer keys besides Start/Split are only registered while a run is going:
# a registered hotkey is swallowed system-wide, and these default to number-
# pad digits, which would otherwise stop typing in every other app.
RUN_ONLY_ACTIONS = frozenset({"timer_pause", "timer_reset", "timer_undo", "timer_skip"})


class Controls:
    """The live actions and bindings, from the feature switches in ``settings``."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def allowed(self, action: str) -> bool:
        """Whether ``action`` may run now (its feature is on)."""
        if action.startswith("timer_"):
            return self._settings.get(SETTING_FEATURE_TIMER)
        if action in COUNTER_ACTIONS:
            return self._settings.get(SETTING_FEATURE_COUNTER)
        return True

    def keys(self, run_going: bool) -> dict[str, str]:
        """Keyboard combos to register, as HotkeyManager keyword args ("" = not now)."""
        return {
            f"{action}_key": self._settings.get(key)
            if self.allowed(action) and (run_going or action not in RUN_ONLY_ACTIONS) else ""
            for action, _label, key, _default in CONTROL_ACTIONS
        }

    def pads(self) -> dict[str, str]:
        """Controller combos to listen for, keyed by action ("" = not now)."""
        return {
            action: self._settings.get(pad_setting(action)) if self.allowed(action) else ""
            for action, _label, _key, _default in CONTROL_ACTIONS
        }
