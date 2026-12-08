"""OverlayState: on, behind or off, driven against a fake window."""

from __future__ import annotations

from src.core.settings import Settings
from src.overlay.state import BEHIND, OFF, ON, OverlayState
from src.utils.constants import (
    SETTING_OVERLAY_ALWAYS_ON_TOP,
    SETTING_OVERLAY_CLICK_THROUGH,
    SETTING_OVERLAY_STATE,
)


class FakeWindow:
    def __init__(self) -> None:
        self.visible = False
        self.on_top = False
        self.click_through = False
        self.lowered = False

    def isVisible(self) -> bool:  # noqa: N802
        return self.visible

    def show(self) -> None:
        self.visible = True

    def hide(self) -> None:
        self.visible = False

    def raise_(self) -> None:
        self.lowered = False

    def lower(self) -> None:
        self.lowered = True

    def keep_on_screen(self) -> None:
        pass

    def set_always_on_top(self, enabled: bool) -> None:
        self.on_top = enabled

    def set_click_through(self, enabled: bool) -> None:
        self.click_through = enabled


PLAYER = {SETTING_OVERLAY_ALWAYS_ON_TOP: "true", SETTING_OVERLAY_CLICK_THROUGH: "false"}


def _state(saved: str | None = None) -> tuple[OverlayState, FakeWindow]:
    stored = dict(PLAYER)
    if saved:
        stored[SETTING_OVERLAY_STATE] = saved
    window = FakeWindow()
    return OverlayState(window, Settings(stored)), window


def test_restoring_behind_forces_its_own_flags() -> None:
    state, window = _state(BEHIND)
    state.restore()
    assert state.behind and state.active
    assert window.visible and window.lowered  # shown, so OBS can still capture it
    assert not window.on_top and window.click_through  # not the player's choices


def test_restoring_on_and_off() -> None:
    state, window = _state(ON)
    state.restore()
    assert window.visible and window.on_top and not window.click_through
    state.settings.set(SETTING_OVERLAY_STATE, OFF)  # as another profile has it
    state.restore()
    assert not state.active and not window.visible


def test_a_settings_change_while_behind_keeps_it_behind() -> None:
    state, window = _state()
    state.put_behind()
    state.apply_flags(Settings(PLAYER))  # e.g. the Settings preview
    assert not window.on_top and window.click_through
    state.turn_on()
    assert window.on_top and not window.click_through  # the player's again


def test_toggle_goes_behind_to_on_to_off_to_on() -> None:
    state, window = _state()
    state.put_behind()
    state.toggle()
    assert not state.behind and window.visible and not window.lowered
    state.toggle()
    assert not window.visible
    state.toggle()
    assert window.visible


def test_each_change_is_saved() -> None:
    state, _window = _state()
    for change, saved in ((state.turn_on, ON), (state.put_behind, BEHIND),
                          (state.turn_off, OFF)):
        change()
        assert state.saved == saved
        assert OverlayState(FakeWindow(), state.settings).saved == saved
