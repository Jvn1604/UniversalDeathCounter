"""
The current run: the speedrun timer of the game being played, from start to end.

:class:`CurrentRun` keeps one :class:`SpeedrunController` for the profile: it
loads the selected game's splits and attempts (keeping a run that's going),
stores attempts, autosaves a crash snapshot, offers it back after a crash,
pauses game time from what the game is doing, and splits on a boss kill. The
window only asks the player and shows what changed. Plain Python: tests run it
on a temporary database and a fake clock.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.core.controls import Controls
from src.core.settings import Settings
from src.core.speedrun import FINISHED, IDLE, RUNNING, SpeedrunController, SpeedrunTimer
from src.database.database import Database
from src.utils.constants import (
    ACTIVITY_BACKGROUND,
    ACTIVITY_CLOSED,
    ACTIVITY_LOADING,
    ACTIVITY_NOT_RESPONDING,
    ACTIVITY_PAUSE_SCREEN,
    SETTING_BOSS_AUTO_SPLIT,
    SETTING_TIMER_AUTOSAVE,
    SETTING_TIMER_COMPARISON,
    SETTING_TIMER_DIGITS,
    SETTING_TIMER_METHOD,
    SETTING_TIMER_PAUSE_BACKGROUND,
    SETTING_TIMER_PAUSE_LOADING,
    SETTING_TIMER_PAUSE_NOT_RESPONDING,
    SETTING_TIMER_PAUSE_ON_CLOSE,
    SETTING_TIMER_PAUSE_SCREENS,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

# What stops game time: (reason shown, setting).
GAME_TIME_PAUSES = {
    ACTIVITY_LOADING: ("Loading", SETTING_TIMER_PAUSE_LOADING),
    ACTIVITY_PAUSE_SCREEN: ("Game paused", SETTING_TIMER_PAUSE_SCREENS),
    ACTIVITY_NOT_RESPONDING: ("Game not responding", SETTING_TIMER_PAUSE_NOT_RESPONDING),
    ACTIVITY_BACKGROUND: ("Game in background", SETTING_TIMER_PAUSE_BACKGROUND),
}


@dataclass(frozen=True)
class Recovery:
    """A run that was going when the app last closed unexpectedly."""

    game_id: int
    game_name: str
    timer: SpeedrunTimer


@dataclass(frozen=True)
class Acted:
    """What a timer action changed, for the window to show."""

    new_pb_ms: int | None = None  # the finished run's time, when it's a new personal best
    started_or_stopped: bool = False  # watch (or stop watching) the game for auto-pause
    other_game_ended: bool = False  # a run of a game no longer selected was just stored


class CurrentRun:
    """The profile's speedrun run in progress (``controller`` is None before a load)."""

    def __init__(
        self, database: Database, settings: Settings, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._db = database
        self._settings = settings
        self._clock = clock
        self._controller: SpeedrunController | None = None
        self._autosaved = False

    # Loading -----------------------------------------------------------
    def load(self, game_id: int | None, game_name: str, force: bool = False) -> bool:
        """
        Point the timer at ``game_id``'s splits and attempts; True if it changed.

        A run already going for this game is kept (picking the game again
        mustn't reset it), and so is one for another game, so switching games
        mid-run doesn't lose it, unless that game was deleted. ``force``
        reloads anyway (new splits, cleared history).
        """
        current = self._controller
        if current is not None and not force:
            orphaned = current.game_id is not None and self._db.get_game(current.game_id) is None
            if not orphaned and (current.game_id == game_id or current.running):
                return False
        self.end()
        controller = SpeedrunController(
            game_id=game_id,
            game_name=game_name if game_id else "",
            split_names=self._db.get_speedrun_splits(game_id) if game_id else [],
            runs=[],
            attempts=self._db.count_speedrun_attempts(game_id) if game_id else 0,
            store=self._store,
            clock=self._clock,
        )
        if game_id is not None:  # the same split names as the controller resolved
            controller.set_runs(self._db.get_speedrun_runs(game_id, controller.timer.split_names))
        self._controller = controller
        self.apply_options()
        return True

    def apply_options(self) -> None:
        """Timing method, comparison and precision from Settings."""
        if self._controller is not None:
            self._controller.set_options(
                self._settings.get(SETTING_TIMER_METHOD),
                self._settings.get(SETTING_TIMER_COMPARISON),
                self._settings.get(SETTING_TIMER_DIGITS),
            )

    def end(self) -> None:
        """Store the attempt in progress (if any), e.g. before closing or switching."""
        if self._controller is not None:
            self._controller.reset()
            self._controller = None
        self._clear_autosave()

    def _store(self, game_id: int, run) -> None:
        if self._db.get_game(game_id) is None:
            logger.info("Not saving a run of deleted game id=%s", game_id)
            return
        self._db.add_speedrun_run(game_id, run)

    # What's going on -----------------------------------------------------
    @property
    def controller(self) -> SpeedrunController | None:
        """The timer, splits and records, to show (None before a load). Change it through here."""
        return self._controller

    @property
    def game_id(self) -> int | None:
        """The game the timer is loaded for (None: no game)."""
        return self._controller.game_id if self._controller is not None else None

    @property
    def running(self) -> bool:
        """The clock is going or paused (not idle, not finished)."""
        return self._controller is not None and self._controller.running

    def going(self, game_id: int | None = None) -> bool:
        """A run started and not reset (``game_id``: of that game)."""
        controller = self._controller
        return (
            controller is not None
            and controller.timer.state != IDLE
            and (game_id is None or controller.game_id == game_id)
        )

    def deaths_in(self, game_id: int) -> int:
        """Deaths in ``game_id``'s run in progress (0 when none is going)."""
        return self._controller.timer.deaths if self.going(game_id) else 0

    def snapshot_of(self, game_id: int) -> dict[str, Any] | None:
        """``game_id``'s unfinished run, to carry it on (save files, moving profile)."""
        if self.going(game_id) and self._controller.timer.state != FINISHED:
            return self._controller.timer.snapshot()
        return None

    def add_deaths(self, game_id: int | None, delta: int) -> None:
        if self._controller is not None:
            self._controller.add_deaths(game_id, delta)
            if self._controller.running:
                self.autosave()

    # Timer actions -------------------------------------------------------
    def act(self, action: str, selected_game_id: int | None) -> Acted | None:
        """Split, pause, reset, undo or skip; None if there's nothing to act on."""
        controller = self._controller
        if (controller is None or controller.game_id is None
                or not Controls(self._settings).allowed(f"timer_{action}")):
            return None
        timer = controller.timer
        handlers = {
            "split": controller.split,
            "pause": timer.toggle_pause,
            "reset": controller.reset,
            "undo": timer.undo_split,
            "skip": timer.skip_split,
        }
        was_running = controller.running
        handlers[action]()
        new_pb = (
            controller.timer.elapsed_ms(controller.method)
            if action == "split" and controller.is_new_pb() else None
        )
        other_ended = action == "reset" and controller.game_id != selected_game_id
        self.autosave()
        return Acted(new_pb, controller.running != was_running, other_ended)

    def split_on_boss_kill(self, game_id: int) -> Acted | None:
        """A boss of ``game_id`` beaten: split, if auto-split is on and its run is going."""
        controller = self._controller
        if (
            self._settings.get(SETTING_BOSS_AUTO_SPLIT)
            and controller is not None
            and controller.game_id == game_id
            and controller.timer.state == RUNNING
        ):
            return self.act("split", game_id)
        return None

    # Auto-pause ------------------------------------------------------------
    def needs_watching(self, game_id: int) -> bool:
        """Whether ``game_id``'s run wants the game watched (an auto-pause is on)."""
        controller = self._controller
        if controller is None or not controller.running or controller.game_id != game_id:
            return False
        keys = [key for _reason, key in GAME_TIME_PAUSES.values()]
        return any(self._settings.get(key) for key in (*keys, SETTING_TIMER_PAUSE_ON_CLOSE))

    def on_game_activity(self, game_id: int, activity: str) -> bool:
        """Pause game time from what the game is doing; True: say the game closed."""
        controller = self._controller
        if controller is None or controller.game_id != game_id or not controller.running:
            return False
        closed_paused = False
        if activity == ACTIVITY_CLOSED:
            controller.set_game_paused("")
            if (self._settings.get(SETTING_TIMER_PAUSE_ON_CLOSE)
                    and controller.timer.state == RUNNING):
                controller.timer.toggle_pause()
                closed_paused = True
        else:
            reason, key = GAME_TIME_PAUSES.get(activity, ("", ""))
            controller.set_game_paused(reason if key and self._settings.get(key) else "")
        self.autosave()
        return closed_paused

    # Crash snapshot and recovery ------------------------------------------
    def autosave(self) -> None:
        """Save a snapshot of the run in progress (cleared once it's stored)."""
        controller = self._controller
        if controller is not None and controller.timer.state != IDLE:
            data = {
                "game_id": controller.game_id,
                "game_name": controller.game_name,
                "saved_at": time.time(),
                **controller.timer.snapshot(),
            }
            self._settings.set(SETTING_TIMER_AUTOSAVE, json.dumps(data))
            self._autosaved = True
        else:
            self._clear_autosave()

    def _clear_autosave(self) -> None:
        if self._autosaved:
            self._settings.set(SETTING_TIMER_AUTOSAVE, "")
            self._autosaved = False

    def recovery(self) -> Recovery | None:
        """The run left by a crash, or None (an unreadable one, or its game's gone, is dropped)."""
        raw = self._settings.get(SETTING_TIMER_AUTOSAVE)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            game_id = int(data["game_id"])
            timer = SpeedrunTimer.restore(data, self._clock)
        except (ValueError, KeyError, TypeError):
            logger.warning("Discarding an unreadable auto-saved run")
            self._settings.set(SETTING_TIMER_AUTOSAVE, "")
            return None
        game = self._db.get_game(game_id)
        if game is None:
            self._settings.set(SETTING_TIMER_AUTOSAVE, "")
            return None
        return Recovery(game_id, str(game["name"]), timer)

    def settle(self, recovery: Recovery, keep: bool) -> None:
        """Not resumed: store it as an attempt (``keep``) or drop it."""
        if keep:
            record = recovery.timer.reset()
            if record is not None:
                self._db.add_speedrun_run(recovery.game_id, record)
        self._settings.set(SETTING_TIMER_AUTOSAVE, "")
        if self.game_id == recovery.game_id:
            self.load(recovery.game_id, recovery.game_name, force=True)  # new attempt count

    def resume(self, game_id: int, game_name: str, timer: SpeedrunTimer) -> None:
        """Carry on ``timer`` (it comes back paused): after a crash, a save, a profile move."""
        if self._controller is None or self._controller.game_id != game_id:
            self.load(game_id, game_name, force=True)
        controller = self._controller
        controller.reset()  # the attempt on the clock (e.g. a finished run) is stored first
        controller.set_runs(self._db.get_speedrun_runs(game_id, timer.split_names))
        controller.restore_timer(timer)
        self.autosave()
