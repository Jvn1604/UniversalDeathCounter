"""
One game per profile.

Every game lives in a profile of its own, named after it (the profile list
top right is then the game list). A profile that holds more than one game,
and the Default profile holding any, hands each extra game to its own
profile: games added later, games from a loaded save, and (once, after the
update) games already there.

Moving a game is careful: the profile is backed up first (Saved Progress),
the game is copied with everything it has (bosses, sessions, deaths, death
screens, speedrun splits and runs, its own settings), and it's only removed
from the old profile once the new one has every death.

Settings (keys, theme, overlay look...) are the player's, not a game's: a new
profile gets a copy, and switching profiles carries them along
(:func:`shared_settings`), so changing a key in one game's profile changes
it for all of them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.counter_manager import CounterManager
from src.core.session_manager import SessionManager
from src.core.settings import PER_GAME_PREFIXES, Settings
from src.core.statistics import StatisticsService
from src.database.database import Database
from src.utils import save_files
from src.utils.constants import (
    SETTING_LAST_BOSS_ID,
    SETTING_LAST_GAME_ID,
    SETTING_TIMER_AUTOSAVE,
)
from src.utils.logger import get_logger
from src.utils.profiles import DEFAULT_PROFILE_NAME, ProfileManager

logger = get_logger(__name__)

# Settings about what this profile was doing: never carried to another one.
_PROFILE_STATE = {SETTING_LAST_GAME_ID, SETTING_LAST_BOSS_ID, SETTING_TIMER_AUTOSAVE}

_GAME_TABLES = ("bosses", "sessions", "death_events", "game_detection", "screens",
                "speedrun_splits", "speedrun_runs")


def shared_settings(database: Database) -> dict[str, str]:
    """The player's settings in this profile, without any game's or profile's own."""
    return {
        key: value for key, value in Settings(database).stored().items()
        if key not in _PROFILE_STATE and not key.startswith(PER_GAME_PREFIXES)
    }


def apply_settings(database: Database, settings: dict[str, str]) -> None:
    """Make this profile's shared settings exactly ``settings`` (unset ones: the defaults)."""
    stale = shared_settings(database).keys() - settings.keys()
    Settings(database).restore(settings, drop=stale)


def game_export(database: Database, game_id: int) -> dict[str, Any]:
    """:meth:`Database.export_data` with only this game."""
    data = database.export_data()
    data["games"] = [g for g in data["games"] if g["id"] == game_id]
    for table in _GAME_TABLES:
        data[table] = [row for row in data.get(table, []) if row["game_id"] == game_id]
    return data


def gather_saves(saves_dir: Path) -> int:
    """
    Saves made in a profile before all profiles shared one Saved Progress
    folder (they were in profiles/Saved Progress): moved to the shared one,
    never over a file of the same name. Returns how many moved.
    """
    old = saves_dir / "profiles" / "Saved Progress"
    if not old.is_dir():
        return 0
    new = saves_dir / "Saved Progress"
    new.mkdir(parents=True, exist_ok=True)
    moved = 0
    for file in sorted(old.iterdir()):
        if not file.is_file() or file.suffix == ".tmp":
            continue
        target, number = new / file.name, 2
        while target.exists():
            target = new / f"{file.stem} ({number}){file.suffix}"
            number += 1
        try:
            file.replace(target)
            moved += 1
        except OSError:
            logger.exception("Couldn't move the save %s", file)
    try:
        old.rmdir()  # only if it's empty now
    except OSError:
        pass
    if moved:
        logger.info("Moved %d save(s) to the shared Saved Progress folder", moved)
    return moved


def _run_snapshot_of(database: Database, game_id: int) -> dict[str, Any] | None:
    """The crash snapshot of a run in progress, if it's this game's."""
    try:
        data = json.loads(Settings(database).get(SETTING_TIMER_AUTOSAVE) or "null")
    except ValueError:
        return None
    if isinstance(data, dict) and data.get("game_id") == game_id:
        return data
    return None


def _profile_for(profiles: ProfileManager, name: str) -> tuple[str, bool]:
    """
    The profile a game called ``name`` goes to: one named after it that's
    empty or holds only that game, else ``name (2)``, ``name (3)``...
    Returns ``(profile name, created)``.
    """
    candidate, number = name, 1
    while True:
        if candidate == DEFAULT_PROFILE_NAME:
            pass  # never the Default profile
        elif candidate not in profiles.list_profiles():
            profiles.create_profile(candidate)
            return candidate, True
        else:
            database = Database(profiles.db_path(candidate))
            try:
                names = {g["name"] for g in database.get_games()}
            finally:
                database.close()
            if names <= {name}:
                return candidate, False
        number += 1
        candidate = f"{name} ({number})"


def move_game(
    profiles: ProfileManager, source: Database, game_id: int, settings: dict[str, str]
) -> str | None:
    """
    Move one game out of ``source`` into its own profile; returns that
    profile's name (None if it couldn't be moved: then nothing changed).
    """
    game = source.get_game(game_id)
    if game is None:
        return None
    name = str(game["name"])
    profile, created = _profile_for(profiles, name)
    target = Database(profiles.db_path(profile))
    old, new = Settings(source), Settings(target)
    try:
        if created:
            apply_settings(target, settings)
        ids = target.import_data(game_export(source, game_id), mode="merge")
        new_id = ids["games"][game_id]
        # The game's own settings (its save-file count, its artwork), under its new id.
        stored = old.stored()
        for prefix in PER_GAME_PREFIXES:
            if f"{prefix}{game_id}" in stored and not new.get(prefix, new_id):
                new.set(prefix, old.get(prefix, game_id), new_id)
        new.set(SETTING_LAST_GAME_ID, new_id)
        # The boss picked last, if it's this game's (bosses get new ids too).
        try:
            last_boss = int(old.get(SETTING_LAST_BOSS_ID) or 0)
        except ValueError:
            last_boss = 0
        new_boss = ids["bosses"].get(last_boss)
        if new_boss is not None:
            new.set(SETTING_LAST_BOSS_ID, new_boss)
        elif created:
            new.set(SETTING_LAST_BOSS_ID, "")
        run = _run_snapshot_of(source, game_id)
        if run is not None:  # a run in progress (crash recovery) goes with its game
            new.set(SETTING_TIMER_AUTOSAVE, json.dumps({**run, "game_id": new_id}))
        if target.get_total_deaths(new_id) < source.get_total_deaths(game_id):
            logger.error("Moving %r to its profile lost deaths; left where it was", name)
            return None
    except Exception:  # noqa: BLE001 - the game stays where it is, nothing lost
        logger.exception("Couldn't move %r to its own profile", name)
        return None
    finally:
        target.close()
    if _run_snapshot_of(source, game_id) is not None:
        old.set(SETTING_TIMER_AUTOSAVE, "")
    source.delete_game(game_id)
    logger.info("Moved %r to its own profile %r", name, profile)
    return profile


def _named_after(profile: str, game: str) -> bool:
    """Whether a profile has this game's name, or ``name (2)``, ``name (3)``..."""
    return profile == game or bool(re.fullmatch(re.escape(game) + r" \(\d+\)", profile))


def _keeper(profile: str, games: list) -> int | None:
    """The game a profile keeps: the one named like it, else its first; none for Default."""
    if profile == DEFAULT_PROFILE_NAME or not games:
        return None
    named = [g for g in games if g["name"] == profile] or [
        g for g in games if _named_after(profile, g["name"])]
    return int((named or games)[0]["id"])


def split_profile(
    profiles: ProfileManager, profile: str, database: Database
) -> dict[int, str]:
    """
    Give every extra game of ``profile`` (open as ``database``) its own
    profile. Returns ``{old game id: profile it went to}``.
    """
    games = list(database.get_games())
    keep = _keeper(profile, games)
    leaving = [int(g["id"]) for g in games if int(g["id"]) != keep]
    if not leaving:
        return {}
    backup = save_files.saves_folder(database.path) / (
        f"Before one profile per game {datetime.now():%Y-%m-%d %H%M%S}.json"
    )
    try:
        save_files.write_save(backup, database.export_data())
    except OSError:
        logger.exception("Couldn't back up %r first; its games stay together", profile)
        return {}
    settings = shared_settings(database)
    moved = {}
    for game_id in leaving:
        target = move_game(profiles, database, game_id, settings)
        if target is not None:
            moved[game_id] = target
    return moved


def split_all(profiles: ProfileManager, skip: str | None = None) -> dict[tuple[str, int], str]:
    """
    Every profile (except ``skip``, open elsewhere): one game each.
    Returns ``{(old profile, old game id): new profile}``.
    """
    moved: dict[tuple[str, int], str] = {}
    for profile in list(profiles.list_profiles()):
        if profile == skip:
            continue
        database = Database(profiles.db_path(profile))
        try:
            for game_id, target in split_profile(profiles, profile, database).items():
                moved[(profile, game_id)] = target
        finally:
            database.close()
    return moved


@dataclass(frozen=True)
class ProfileServices:
    """An open profile: its database and the services built on it."""

    database: Database
    sessions: SessionManager
    counter: CounterManager
    statistics: StatisticsService
    settings: Settings


class GameProfiles:
    """
    The player's profiles, one game each: which opens, giving a new game its
    own, adding and removing them, and which other profile owns a running .exe.

    The .exe lookup reads every other profile's database, so it's kept until
    the profiles change (a game moved, one created or deleted, another opened).
    """

    def __init__(self, manager: ProfileManager) -> None:
        self.manager = manager
        self._exes: tuple[str, dict[str, str]] | None = None  # (opened from, {exe: profile})

    @property
    def active(self) -> str:
        return self.manager.active_profile

    def names(self) -> list[str]:
        return self.manager.list_profiles()

    def set_active(self, name: str) -> None:
        self.manager.set_active(name)

    def create(self, name: str) -> None:
        """A new, empty profile (ValueError: no name, or taken)."""
        self.manager.create_profile(name)
        self._exes = None

    def delete(self, name: str) -> None:
        """Remove a profile and its file (ValueError: Default, or unknown)."""
        self.manager.delete_profile(name)
        self._exes = None  # its games mustn't switch to it any more

    def start(self) -> int:
        """
        At start: every game in a profile of its own (moving any that share one,
        after a backup), then open the profile of the game played last.
        Returns how many games moved.
        """
        active = self.active
        try:
            database = Database(self.manager.db_path(active))
            try:
                last = int(Settings(database).get(SETTING_LAST_GAME_ID) or 0)
            finally:
                database.close()
            gather_saves(self.manager.saves_dir)
            moved = split_all(self.manager)
        except Exception:  # noqa: BLE001 - never stop the app from starting
            logger.exception("Couldn't give each game its own profile")
            return 0
        if (active, last) in moved:
            self.set_active(moved[(active, last)])
        elif any(profile == active for profile, _game in moved):
            self.set_active(next(v for (k, _g), v in moved.items() if k == active))
        self._exes = None
        return len(moved)

    def give_own_profile(self, database: Database) -> dict[int, str]:
        """
        The open profile's extra games (one just added) go to profiles of their
        own. Returns ``{old game id: profile it went to}`` ({} if none moved).
        """
        try:
            moved = split_profile(self.manager, self.active, database)
        except Exception:  # noqa: BLE001 - the game stays where it is
            logger.exception("Couldn't give the game its own profile")
            return {}
        if moved:
            self._exes = None
        return moved

    def follow_game(self, database: Database, before: set[str], game_id: int | None) -> bool:
        """
        After a rename or a loaded save: the open profile takes its game's name
        (``game_id``'s, else its first game's). ``before``: the names its games
        had. A profile the player named themselves keeps its name. Returns
        whether it was renamed.
        """
        active = self.active
        names = {int(g["id"]): str(g["name"]) for g in database.get_games()}
        if (active == DEFAULT_PROFILE_NAME or not names or active in names.values()
                or not any(_named_after(active, name) for name in before)):
            return False
        name = names.get(game_id) or next(iter(names.values()))
        candidate, number = name, 1
        while candidate != active and candidate in self.names():
            number += 1
            candidate = f"{name} ({number})"
        if candidate == active:
            return False
        try:
            self.manager.rename_profile(active, candidate)
        except OSError:
            logger.exception("Couldn't save the profile's new name")
        self._exes = None
        return True

    def exes_elsewhere(self) -> dict[str, str]:
        """``{game .exe: profile}`` for the other profiles (read once, then kept)."""
        if self._exes is not None and self._exes[0] == self.active:
            return self._exes[1]
        found: dict[str, str] = {}
        for profile in self.names():
            if profile == self.active:
                continue
            try:
                database = Database(self.manager.db_path(profile))
                try:
                    for row in database.get_all_game_detections():
                        if row["exe_path"]:
                            found.setdefault(row["exe_path"], profile)
                finally:
                    database.close()
            except Exception:  # noqa: BLE001 - a broken profile file: skip it
                logger.exception("Couldn't read profile %r", profile)
        self._exes = (self.active, found)
        return found

    def open(self, run_deaths: Callable[[int], int] | None = None) -> ProfileServices:
        """Open the active profile: its database, sessions, counter and statistics."""
        database = Database(self.manager.active_db_path())
        sessions = SessionManager(database)
        return ProfileServices(database, sessions, CounterManager(database, sessions, run_deaths),
                               StatisticsService(database), Settings(database))

    def artwork_folder(self) -> Path:
        """Where the open profile keeps game pictures (game numbers repeat between profiles)."""
        path = self.manager.active_db_path()
        return path.parent / "artwork" / path.stem

    @staticmethod
    def session_start(database: Database, game_id: int, session_id: int | None) -> str | None:
        """When a session started: how it's found again after the game moves profile."""
        if session_id is None:
            return None
        return next((s["started_at"] for s in database.get_sessions_with_counts(game_id)
                     if s["id"] == session_id), None)

    @staticmethod
    def session_started_at(database: Database, game_id: int, started: str | None) -> int | None:
        """The session that started at ``started``, in the game's (new) profile."""
        if started is None:
            return None
        return next((s["id"] for s in database.get_sessions_with_counts(game_id)
                     if s["started_at"] == started), None)
