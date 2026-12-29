"""
Profile management: multiple independent databases.

A "profile" is simply a separate SQLite database file, letting players keep
e.g. "Main Runs" and "Co-op Nights" completely isolated. The registry lives
in ``saves/profiles.json``; the legacy pre-profiles database is preserved
as the built-in "Default" profile so upgrading users lose nothing.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from src.utils.constants import DATABASE_PATH, SAVES_DIR
from src.utils.logger import get_logger
from src.utils.save_files import write_save

logger = get_logger(__name__)

DEFAULT_PROFILE_NAME = "Default"
_PROFILES_SUBDIR = "profiles"


class ProfileManager:
    """Reads/writes the profile registry and resolves database paths."""

    def __init__(self, saves_dir: Path = SAVES_DIR) -> None:
        """
        Args:
            saves_dir: Directory holding profiles.json and profile DB files.
        """
        self._saves_dir = saves_dir
        self._registry_path = saves_dir / "profiles.json"
        self._registry: dict = self._load_registry()

    # ----------------------------------------------------------------
    # Registry persistence
    # ----------------------------------------------------------------
    def _load_registry(self) -> dict:
        if self._registry_path.exists():
            try:
                data = json.loads(self._registry_path.read_text(encoding="utf-8"))
                if self._is_registry(data):
                    return data
                logger.error("profiles.json isn't a profile list; recreating it")
            # Not JSON, not even text, or nested absurdly deep.
            except (OSError, ValueError, RecursionError):
                logger.exception("Could not read profiles.json; recreating it")
            return self._rebuilt_registry()
        # Fresh registry: Default profile maps to the legacy database path so
        # existing users keep their data after upgrading.
        return {
            "active": DEFAULT_PROFILE_NAME,
            "profiles": {DEFAULT_PROFILE_NAME: DATABASE_PATH.name},
        }

    @staticmethod
    def _is_registry(data: object) -> bool:
        return (
            isinstance(data, dict) and isinstance(data.get("active"), str)
            and isinstance(data.get("profiles"), dict) and bool(data["profiles"])
            and all(isinstance(file, str) for file in data["profiles"].values())
        )

    def _rebuilt_registry(self) -> dict:
        """The damaged list, made again from the databases found (each named after its game)."""
        try:
            self._registry_path.replace(self._registry_path.with_name("profiles.json.damaged"))
        except OSError:
            logger.warning("Couldn't keep a copy of the damaged profiles.json")
        profiles = {DEFAULT_PROFILE_NAME: DATABASE_PATH.name}
        newest = (0.0, DEFAULT_PROFILE_NAME)
        for file in sorted((self._saves_dir / _PROFILES_SUBDIR).glob("*.db")):
            name = file.stem
            try:
                with closing(sqlite3.connect(file)) as database:
                    row = database.execute("SELECT name FROM games ORDER BY id").fetchone()
                name = row[0] if row else name
            except (sqlite3.Error, UnicodeDecodeError):  # damaged
                logger.warning("Couldn't read the game in %s", file.name)
            unique, number = name, 2
            while unique in profiles:
                unique, number = f"{name} ({number})", number + 1
            profiles[unique] = f"{_PROFILES_SUBDIR}/{file.name}"
            newest = max(newest, (file.stat().st_mtime, unique))  # the one played last
        registry = {"active": newest[1], "profiles": profiles}
        try:
            write_save(self._registry_path, registry)
        except OSError:
            logger.exception("Couldn't write the new profiles.json")
        return registry

    def _save_registry(self) -> None:
        write_save(self._registry_path, self._registry)  # never half-written

    # ----------------------------------------------------------------
    # Queries
    # ----------------------------------------------------------------
    def list_profiles(self) -> list[str]:
        """Return all profile names, Default first, rest alphabetical."""
        names = sorted(self._registry["profiles"].keys())
        if DEFAULT_PROFILE_NAME in names:
            names.remove(DEFAULT_PROFILE_NAME)
            names.insert(0, DEFAULT_PROFILE_NAME)
        return names

    @property
    def active_profile(self) -> str:
        """The currently active profile's name."""
        active = self._registry.get("active", DEFAULT_PROFILE_NAME)
        if active not in self._registry["profiles"]:
            active = DEFAULT_PROFILE_NAME
        return active

    @property
    def saves_dir(self) -> Path:
        """The folder holding profiles.json, the Default database and profiles/."""
        return self._saves_dir

    def active_db_path(self) -> Path:
        """Absolute path of the active profile's database file."""
        return self.db_path(self.active_profile)

    def db_path(self, name: str) -> Path:
        """Absolute path of a profile's database file (KeyError if unknown)."""
        return self._saves_dir / self._registry["profiles"][name]

    # ----------------------------------------------------------------
    # Mutations
    # ----------------------------------------------------------------
    def create_profile(self, name: str) -> None:
        """
        Register a new, empty profile.

        Args:
            name: Human-readable profile name (must be unique).

        Raises:
            ValueError: If the name is empty or already exists.
        """
        name = name.strip()
        if not name:
            raise ValueError("Profile name cannot be empty.")
        if name in self._registry["profiles"]:
            raise ValueError(f"A profile named '{name}' already exists.")

        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_").lower() or "profile"
        filename = f"{_PROFILES_SUBDIR}/{slug}.db"
        counter = 2
        existing_files = set(self._registry["profiles"].values())
        while filename in existing_files:
            filename = f"{_PROFILES_SUBDIR}/{slug}_{counter}.db"
            counter += 1

        (self._saves_dir / _PROFILES_SUBDIR).mkdir(parents=True, exist_ok=True)
        self._registry["profiles"][name] = filename
        self._save_registry()
        logger.info("Created profile '%s' -> %s", name, filename)

    def set_active(self, name: str) -> None:
        """Switch the active profile. Raises ``ValueError`` if unknown."""
        if name not in self._registry["profiles"]:
            raise ValueError(f"Unknown profile: {name}")
        self._registry["active"] = name
        self._save_registry()
        logger.info("Active profile set to '%s'", name)

    def rename_profile(self, name: str, new_name: str) -> None:
        """
        Give a profile another name (its database file stays the same one).

        Raises:
            ValueError: The Default profile, an unknown one, or a name in use.
        """
        profiles = self._registry["profiles"]
        if name == DEFAULT_PROFILE_NAME or name not in profiles or new_name in profiles:
            raise ValueError(f"Can't rename the profile '{name}' to '{new_name}'.")
        profiles[new_name] = profiles.pop(name)
        if self._registry.get("active") == name:
            self._registry["active"] = new_name
        self._save_registry()
        logger.info("Renamed profile '%s' to '%s'", name, new_name)

    def delete_profile(self, name: str, delete_file: bool = True) -> None:
        """
        Remove a profile from the registry (optionally deleting its DB file).

        The Default profile cannot be deleted. If the deleted profile was
        active, Default becomes active.

        Raises:
            ValueError: If attempting to delete the Default profile or an
                unknown profile.
        """
        if name == DEFAULT_PROFILE_NAME:
            raise ValueError("The Default profile cannot be deleted.")
        if name not in self._registry["profiles"]:
            raise ValueError(f"Unknown profile: {name}")

        relative = self._registry["profiles"].pop(name)
        if self._registry.get("active") == name:
            self._registry["active"] = DEFAULT_PROFILE_NAME
        self._save_registry()

        if delete_file:
            db_file = self._saves_dir / relative
            try:
                db_file.unlink(missing_ok=True)
                for side in ("-wal", "-shm"):  # SQLite's WAL files beside it
                    db_file.with_name(db_file.name + side).unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not delete profile database %s", db_file)
        logger.info("Deleted profile '%s'", name)
