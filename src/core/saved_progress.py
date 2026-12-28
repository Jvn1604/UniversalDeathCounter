"""
Saved progress: writing the player's data to save files, and loading it back.

:class:`SavedProgress` owns the rules that keep a profile's data safe: what goes
into a save, skipping an auto-save when nothing changed, a copy before anything
is replaced or deleted, and a load that either works completely or changes
nothing. The window only asks the player and shows the result. The file itself
is :mod:`src.utils.save_files`. Plain Python: tests run it on a temporary database.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.current_run import CurrentRun
from src.core.session_manager import SessionManager
from src.core.speedrun import SpeedrunTimer
from src.database.database import Database
from src.utils import save_files
from src.utils.logger import get_logger

logger = get_logger(__name__)


class LoadFailed(Exception):
    """The save couldn't be loaded. The player's games are as they were."""


@dataclass(frozen=True)
class AutoSave:
    path: Path
    written: bool  # False: already up to date


@dataclass(frozen=True)
class Loaded:
    """What a load brought back, for the window to show."""

    game_id: int | None  # the game to show (None: the save has no games)
    resumed: str = ""  # the game that was being played, "" if nothing was in progress
    run: SpeedrunTimer | None = None  # its speedrun run, to carry on


def _new_id(ids: dict[int, int], saved: object) -> int | None:
    return ids.get(saved) if isinstance(saved, int) else None


class SavedProgress:
    """One profile's save files."""

    def __init__(self, database: Database, sessions: SessionManager, run: CurrentRun) -> None:
        self._db = database
        self._sessions = sessions
        self._run = run
        self._last_autosave = ""  # skip rewriting an unchanged auto-save

    @property
    def folder(self) -> Path:
        return save_files.saves_folder(self._db.path)

    def data(self, game_id: int | None) -> dict[str, Any]:
        """Everything (a full backup) plus ``game_id``'s session and run in progress."""
        data = self._db.export_data()
        game = self._db.get_game(game_id) if game_id is not None else None
        if game is not None:
            data[save_files.RESUME_KEY] = {
                "game_id": game_id,
                "game_name": game["name"],
                "session_id": self._sessions.current_session_id,
                "session_deaths": self._sessions.get_session_deaths(),
                "run": self._run.snapshot_of(game_id),
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
        return data

    # Saving --------------------------------------------------------------
    def autosave(self, game_id: int | None) -> AutoSave | None:
        """
        Rewrite the profile's auto-save, unless nothing changed. None: no games yet.

        Raises:
            OSError: It couldn't be written; the previous one is intact.
        """
        if not self._db.get_games():
            return None
        path = save_files.autosave_path(self._db.path)
        data = self.data(game_id)
        resume = data.get(save_files.RESUME_KEY)
        stamp = json.dumps({**data, save_files.RESUME_KEY: {**resume, "saved_at": ""}}
                           if resume else data, sort_keys=True)
        if stamp == self._last_autosave and path.exists():
            return AutoSave(path, written=False)
        save_files.write_save(path, data)
        self._last_autosave = stamp
        return AutoSave(path, written=True)

    def save(self, path: Path, game_id: int | None) -> None:
        """A save file the player asked for. Raises OSError."""
        save_files.write_save(path, self.data(game_id))

    def _keep_copy(self, why: str, game_id: int | None) -> Path | None:
        """A copy in the saves folder (None: nothing to copy). Raises OSError."""
        if not self._db.get_games():
            return None
        path = self.folder / f"{why} {datetime.now():%Y-%m-%d %H%M%S}.json"
        self.save(path, game_id)
        return path

    # Loading and clearing ------------------------------------------------
    def load(self, data: dict[str, Any], game_id: int | None, replace: bool) -> Loaded:
        """
        Bring a save's games in: instead of what's here (``replace``, after keeping
        a copy) or next to it. The save's session is carried on; its run is returned.
        ``game_id`` is the game selected now, for that copy.

        Raises:
            LoadFailed: The save is damaged, and nothing changed, not even the run
                or session in progress. Or the database couldn't be written (a full
                disk): the games are as they were, the run is stored as an attempt.
            OSError: The copy couldn't be written. Nothing changed.
        """
        mode = "replace" if replace else "merge"
        try:
            self._db.import_data(data, mode, trial=True)
        except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as exc:
            logger.warning("The save can't be loaded: %r", exc)
            raise LoadFailed("This save is damaged, so it can't be loaded.") from exc
        if replace:
            self._keep_copy("before loading", game_id)
        # Whatever is going on now belongs to the data being replaced or set aside.
        self._run.end()
        self._sessions.end_current_session()
        try:
            ids = self._db.import_data(data, mode)
        except sqlite3.Error as exc:
            raise LoadFailed(f"The save couldn't be written to your data ({exc}).") from exc

        resume = data.get(save_files.RESUME_KEY) or {}
        resumed_id = _new_id(ids["games"], resume.get("game_id"))
        if resumed_id is None:
            return Loaded(min(ids["games"].values(), default=None))
        session_id = _new_id(ids["sessions"], resume.get("session_id"))
        if session_id is not None:
            self._sessions.continue_session(resumed_id, session_id)
        run = None
        if resume.get("run"):
            try:
                run = SpeedrunTimer.restore(resume["run"])
            except (ValueError, KeyError, TypeError, AttributeError):
                logger.warning("The save's speedrun run couldn't be restored")
        return Loaded(resumed_id, str(resume.get("game_name") or "the game"), run)

    def clear(self, game_id: int | None) -> Path | None:
        """
        Delete every game of the profile, after keeping a copy (returned, if there
        was anything to keep). Raises OSError if it can't be written: nothing is deleted.
        """
        copy = self._keep_copy("Before clearing", game_id)
        self._db.clear_all_data()
        return copy
