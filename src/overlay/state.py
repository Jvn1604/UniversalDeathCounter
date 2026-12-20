"""
The overlay's state: on, behind the other windows, or off, and what each forces.

On: shown in front, with the player's own Always on Top and Click-Through.
Behind: still shown (so OBS's Window Capture keeps capturing it; a hidden
window can't be), but under every other window, never on top, and letting
clicks through, whatever the player chose. Off: hidden. The state is saved,
so the next start (or profile) comes back the same.
"""

from __future__ import annotations

from typing import Protocol

from src.core.settings import Settings
from src.utils.constants import (
    SETTING_OVERLAY_ALWAYS_ON_TOP,
    SETTING_OVERLAY_CLICK_THROUGH,
    SETTING_OVERLAY_STATE,
)

ON, BEHIND, OFF = "on", "behind", "off"


class Window(Protocol):
    """What the state needs of the overlay window (``OverlayWindow`` has it)."""

    def isVisible(self) -> bool: ...  # noqa: N802
    def show(self) -> None: ...
    def hide(self) -> None: ...
    def raise_(self) -> None: ...
    def lower(self) -> None: ...
    def keep_on_screen(self) -> None: ...
    def set_always_on_top(self, enabled: bool) -> None: ...
    def set_click_through(self, enabled: bool) -> None: ...


class OverlayState:
    """The overlay on, behind or off. ``settings``: the open profile's (swap on a switch)."""

    def __init__(self, window: Window, settings: Settings) -> None:
        self._window = window
        self.settings = settings
        self._behind = False

    @property
    def behind(self) -> bool:
        return self._behind

    @property
    def active(self) -> bool:
        """On or behind: live on stream."""
        return self._behind or self._window.isVisible()

    @property
    def saved(self) -> str:
        return self.settings.get(SETTING_OVERLAY_STATE)

    def turn_on(self) -> None:
        self._front()
        self._window.keep_on_screen()
        self.settings.set(SETTING_OVERLAY_STATE, ON)

    def put_behind(self) -> None:
        window = self._window
        if not window.isVisible():
            window.show()
        self._behind = True
        window.set_always_on_top(False)
        window.set_click_through(True)
        window.lower()
        self.settings.set(SETTING_OVERLAY_STATE, BEHIND)

    def turn_off(self) -> None:
        self._behind = False
        self._window.hide()
        self.settings.set(SETTING_OVERLAY_STATE, OFF)

    def toggle(self) -> None:
        """Behind: back in front. On: off. Off: on."""
        if not self._behind and self._window.isVisible():
            self.turn_off()
        else:
            self.turn_on()

    def restore(self) -> None:
        """As the profile left it (on start, or after switching profiles)."""
        saved = self.saved
        if saved == BEHIND and not self._behind:
            self.put_behind()
        elif saved == ON and (self._behind or not self._window.isVisible()):
            self._front()
        elif saved == OFF and self.active:
            self.turn_off()

    def apply_flags(self, settings: Settings | None = None) -> None:
        """The player's Always on Top and Click-Through (``settings``: e.g. a preview)."""
        if not self._behind:  # behind forces its own
            settings = settings or self.settings
            self._window.set_always_on_top(settings.get(SETTING_OVERLAY_ALWAYS_ON_TOP))
            self._window.set_click_through(settings.get(SETTING_OVERLAY_CLICK_THROUGH))

    def _front(self) -> None:
        self._behind = False
        self.apply_flags()
        self._window.show()
        self._window.raise_()
