"""
Core death-counting logic.

:class:`CounterManager` is the single source of truth for "what is the
current game/boss, and what are the live counters". The UI layer and the
hotkey layer both call into this class so that behavior is identical
regardless of whether a death was registered by mouse click or by a
global hotkey while the game is focused.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from src.core.session_manager import SessionManager
from src.core.settings import Settings
from src.database.database import Database, is_locked, utc_now_iso
from src.detection.save_watcher import SaveCount
from src.utils.constants import DEFAULT_COUNTER_SOURCE, SETTING_LAST_BOSS_ID, SETTING_LAST_GAME_ID
from src.utils.logger import get_logger

logger = get_logger(__name__)

# A death in the middle of a fight waits this long for a file another program holds.
_SHORT_WAIT_SECONDS = 0.25

# The big number's caption, by the "Big number shows" setting (the counter source):
# (in the app, short on the overlay and mini window).
COUNTER_CAPTIONS = {
    "session": ("DEATHS THIS SESSION", "THIS SESSION"),
    "boss": ("DEATHS ON THIS BOSS", "THIS BOSS"),
    "total": ("ALL-TIME DEATHS", "ALL-TIME"),
    "save": ("IN-GAME DEATHS (SAVE FILE)", "IN-GAME"),
}


@dataclass(slots=True)
class CounterSnapshot:
    """Immutable snapshot of counter state, used to refresh the UI/overlay."""

    game_name: str | None
    boss_name: str | None
    session_deaths: int
    total_deaths: int
    boss_deaths: int = 0
    save_deaths: int = 0  # the game's own count, from its save file
    save_cycle_only: bool = False  # save_deaths counts this NG+ cycle only

    def count_for(self, source: str) -> int:
        """The big number for a counter source (unknown: the session)."""
        return {
            "session": self.session_deaths,
            "boss": self.boss_deaths,
            "total": self.total_deaths,
            "save": self.save_deaths,
        }.get(source, self.session_deaths)

    def caption_for(self, source: str, short: bool = False) -> str:
        """The big number's caption for a counter source (``short``: overlay, mini window)."""
        if source == "save" and self.save_cycle_only and not short:
            return "IN-GAME DEATHS THIS CYCLE"
        full, brief = COUNTER_CAPTIONS.get(source, COUNTER_CAPTIONS[DEFAULT_COUNTER_SOURCE])
        return brief if short else full


@dataclass(frozen=True, slots=True)
class _Waiting:
    """A +1 or -1 that is counted, but not in the data file yet."""

    game_id: int
    boss_id: int | None
    session_id: int
    delta: int
    timestamp: str  # when it happened, not when it's saved


@dataclass(frozen=True, slots=True)
class Counted:
    """What a +1, -1 or undo did."""

    snapshot: CounterSnapshot
    changed: bool
    reason: str = ""  # why nothing changed (for the player)
    total_change: int = 0


class CounterManager:
    """
    Owns the currently selected game/boss and mediates all death-count
    mutations (increment, decrement, undo, reset).
    """

    def __init__(self, database: Database, session_manager: SessionManager) -> None:
        """
        Args:
            database: Shared :class:`Database` instance.
            session_manager: Shared :class:`SessionManager` instance.
        """
        self._database = database
        self._session_manager = session_manager
        self._current_game_id: int | None = None
        self._current_game_name: str | None = None
        self._current_boss_id: int | None = None
        self._current_boss_name: str | None = None
        self._waiting: list[_Waiting] = []  # oldest first

    # ----------------------------------------------------------------
    # Selection
    # ----------------------------------------------------------------
    def set_current_game(self, game_id: int | None, game_name: str | None) -> None:
        """Select the active game, starting/reusing a session for it."""
        self._current_game_id = game_id
        self._current_game_name = game_name
        self._current_boss_id = None
        self._current_boss_name = None
        if game_id is not None:
            self._session_manager.ensure_session(game_id)
            Settings(self._database).set(SETTING_LAST_GAME_ID, game_id)
        logger.info("Current game set to '%s' (id=%s)", game_name, game_id)

    def set_current_boss(self, boss_id: int | None, boss_name: str | None) -> None:
        """Select the active boss within the current game."""
        self._current_boss_id = boss_id
        self._current_boss_name = boss_name
        if boss_id is not None:
            Settings(self._database).set(SETTING_LAST_BOSS_ID, boss_id)
        logger.info("Current boss set to '%s' (id=%s)", boss_name, boss_id)

    # ----------------------------------------------------------------
    # Counter actions
    # ----------------------------------------------------------------
    def increment(self) -> CounterSnapshot:
        """Register a death (+1) for the current game/boss/session."""
        return self._apply_delta(+1)

    def decrement(self) -> CounterSnapshot:
        """
        Manually remove one death (-1) for the current game/boss/session.

        Ignored when it would take the session, total or boss count below zero.
        """
        snapshot = self.get_snapshot()
        boss_empty = self._current_boss_id is not None and snapshot.boss_deaths <= 0
        if snapshot.session_deaths <= 0 or snapshot.total_deaths <= 0 or boss_empty:
            logger.info("Ignored -1: a counter is already at zero")
            return snapshot
        return self._apply_delta(-1)

    def undo(self) -> CounterSnapshot:
        """
        Remove the most recently recorded death event, if any.

        Undoing a +1 after the total was reset could make the total negative,
        so that is ignored. One still waiting to be saved goes first.

        Raises:
            sqlite3.Error: It couldn't be taken back; nothing changed.
        """
        session_id = self._session_manager.current_session_id
        if session_id is not None and self._current_game_id is not None:
            for waiting in reversed(self._waiting):
                if waiting.session_id == session_id:
                    self._waiting.remove(waiting)
                    return self.get_snapshot()
            last = self._database.get_last_event(session_id)
            total = self._database.get_total_deaths(self._current_game_id)
            if last is not None and last["delta"] > total:
                logger.info("Ignored undo: the total is already at zero")
                return self.get_snapshot()
            with self._database.waiting_at_most(_SHORT_WAIT_SECONDS):
                removed = self._database.remove_last_event(session_id)
            if not removed:
                logger.debug("Undo requested but no events exist for session_id=%s", session_id)
        return self.get_snapshot()

    def count(self, action: str) -> Counted:
        """
        Run ``"increment"``, ``"decrement"`` or ``"undo"`` and say what it did:
        whether anything changed, and if not, why.
        """
        was = self.get_snapshot()
        snapshot = {"increment": self.increment, "decrement": self.decrement,
                    "undo": self.undo}[action]()
        before = (was.session_deaths, was.total_deaths, was.boss_deaths)
        after = (snapshot.session_deaths, snapshot.total_deaths, snapshot.boss_deaths)
        if after != before:
            return Counted(snapshot, True,
                           total_change=snapshot.total_deaths - was.total_deaths)
        if self._current_game_id is None:
            reason = "Pick a game first."
        elif action == "undo":
            reason = "Nothing to undo."
        elif action == "increment":
            reason = "That death couldn't be counted."
        elif was.session_deaths <= 0:
            reason = ("This session is at 0: nothing to take off (Set Exact Count "
                      "changes the all-time total).")
        elif was.total_deaths <= 0:
            reason = "The all-time total is at 0: nothing to take off."
        else:
            reason = (f"{was.boss_name} is at 0 deaths: nothing to take off (pick "
                      "(No Boss) to take one off the session).")
        return Counted(snapshot, False, reason)

    def reset_session(self) -> CounterSnapshot:
        """Start the session count over at zero; the total keeps its deaths."""
        self._session_manager.reset_session()
        return self.get_snapshot()

    def reset_session_with_undo(self) -> tuple[CounterSnapshot, Callable[[], CounterSnapshot]]:
        """
        Reset Session, and the way back: the old session carries on, and the
        new one goes only if nothing was counted in it (so no death is lost or
        counted twice).
        """
        game_id, old = self._current_game_id, self._session_manager.current_session_id
        snapshot = self.reset_session()
        new = self._session_manager.current_session_id

        def undo() -> CounterSnapshot:
            if old is None or game_id is None or self._current_game_id != game_id:
                return self.get_snapshot()  # another game since: leave it be
            self.save_waiting_now()  # the new session isn't empty if one belongs to it
            self._session_manager.continue_session(game_id, old)
            # Only if nothing at all was filed under it (a total correction would go with it).
            if new is not None and new != old and self._database.get_last_event(new) is None:
                self._database.delete_session(new)
            return self.get_snapshot()

        return snapshot, undo

    def reset_total(self) -> CounterSnapshot:
        """Set the current game's total to zero; session and boss counts stay."""
        if self._current_game_id is not None:
            self.save_waiting_now()
            self._database.reset_total(self._current_game_id)
        return self.get_snapshot()

    def set_session_count(self, target: int) -> CounterSnapshot:
        """
        Force the current session's death count to an exact value.

        Args:
            target: The desired session death count (negative values are
                clamped to 0).
        """
        if self._current_game_id is not None:
            session_id = self._session_manager.ensure_session(self._current_game_id)
            self.save_waiting_now()
            self._database.set_session_death_count(
                self._current_game_id, self._current_boss_id, session_id, target
            )
        return self.get_snapshot()

    def set_total_count(self, target: int) -> CounterSnapshot:
        """
        Force the current game's total death count to an exact value.

        Args:
            target: The desired total death count (negative values are
                clamped to 0).
        """
        if self._current_game_id is not None:
            self.save_waiting_now()
            self._database.set_total_death_count(self._current_game_id, target)
        return self.get_snapshot()

    def _apply_delta(self, delta: int) -> CounterSnapshot:
        """
        Save a +1/-1 for the current selection. If another program holds the
        file, it's counted all the same and waits (:meth:`save_waiting`).
        """
        if self._current_game_id is None:
            logger.debug("Cannot record death: no game selected")
            return self.get_snapshot()
        session_id = self._session_manager.ensure_session(self._current_game_id)
        self._waiting.append(_Waiting(
            self._current_game_id, self._current_boss_id, session_id, delta, utc_now_iso()))
        try:
            self._save_waiting(_SHORT_WAIT_SECONDS)
        except sqlite3.Error as exc:
            if not is_locked(exc):
                self._waiting.pop()  # not counted: the caller says so
                raise
            logger.warning("Another program holds the data file; to be saved later: %s",
                           self._waiting[-1])
        return self.get_snapshot()

    # ----------------------------------------------------------------
    # Counted, but not saved yet
    # ----------------------------------------------------------------
    @property
    def waiting(self) -> int:
        """How many +1/-1 are counted but still wait to be saved."""
        return len(self._waiting)

    def save_waiting(self) -> bool:
        """Try to save what waits, without waiting for the file. True: nothing waits any more."""
        try:
            self._save_waiting(0)
        except sqlite3.Error:  # logged; they stay for the next try
            return False
        return True

    def save_waiting_now(self) -> None:
        """
        Save what waits before something that needs it saved, or closes the file.

        Raises:
            sqlite3.Error: It couldn't be, after waiting for the file; they still wait.
        """
        self._save_waiting(None)

    def _save_waiting(self, seconds: float | None) -> None:
        while self._waiting:
            first = self._waiting[0]
            event = dict(game_id=first.game_id, boss_id=first.boss_id,
                         session_id=first.session_id, delta=first.delta,
                         timestamp=first.timestamp)
            try:
                if seconds is None:
                    self._database.add_death_event(**event)
                else:
                    with self._database.waiting_at_most(seconds):
                        self._database.add_death_event(**event)
            except sqlite3.IntegrityError:
                if len(self._waiting) == 1 and seconds == _SHORT_WAIT_SECONDS:
                    raise  # just counted, not one that waited
                logger.error("Dropped a waiting death: its game or session is gone (%s)", first)
            self._waiting.pop(0)

    # ----------------------------------------------------------------
    # Snapshot for UI/overlay refresh
    # ----------------------------------------------------------------
    def get_snapshot(self) -> CounterSnapshot:
        """Build a fresh :class:`CounterSnapshot` reflecting current totals."""
        total = (
            self._database.get_total_deaths(self._current_game_id)
            if self._current_game_id is not None
            else 0
        )
        boss_deaths = (
            self._database.get_boss_deaths(self._current_boss_id)
            if self._current_boss_id is not None
            else 0
        )
        game_id = self._current_game_id
        session_id = self._session_manager.current_session_id
        total += sum(w.delta for w in self._waiting if w.game_id == game_id)
        boss_deaths += sum(w.delta for w in self._waiting
                           if w.boss_id is not None and w.boss_id == self._current_boss_id)
        session = self._session_manager.get_session_deaths() + sum(
            w.delta for w in self._waiting if w.session_id == session_id)
        save = SaveCount(self._database, game_id) if game_id is not None else None
        return CounterSnapshot(
            game_name=self._current_game_name,
            boss_name=self._current_boss_name,
            session_deaths=session,
            total_deaths=total,
            boss_deaths=boss_deaths,
            save_deaths=(save.shown if save is not None else None) or 0,
            save_cycle_only=save is not None and save.cycle_only,
        )

    @property
    def current_game_id(self) -> int | None:
        """The currently selected game's id, if any."""
        return self._current_game_id

    @property
    def current_boss_id(self) -> int | None:
        """The currently selected boss's id, if any."""
        return self._current_boss_id
