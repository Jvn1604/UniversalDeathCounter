"""
Everything in one file (.dudcbackup): every profile with its deaths and settings,
looks, pictures, artwork, themes and saves, to move to another PC in one step.

Restoring has two halves, because the databases are open while the app runs:
:func:`prepare_restore` checks the file and unpacks it next to the data, and
:func:`finish_restore` puts it in place at the next start, before anything is
opened. If that is cut short, the next start carries on with it.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath

from src.utils.constants import APP_VERSION, SETTING_OBS_PASSWORD
from src.utils.logger import get_logger
from src.utils.profiles import DEFAULT_PROFILE_NAME

logger = get_logger(__name__)

SUFFIX = ".dudcbackup"
FILE_FILTER = f"DUDC Backup (*{SUFFIX})"
_KIND = "dudc-backup"
_INFO = "backup.json"
_REGISTRY = "profiles.json"
_DEFAULT_DB = "death_counter.db"
_READY = ".restore"  # unpacked and checked, waiting for the next start
_SKIPPED_FOLDERS = {"logs"}
_SKIPPED_ENDINGS = ("-wal", "-shm", "-journal", ".tmp", SUFFIX)
_MAX_FILES = 20_000
_MAX_BYTES = 8_000_000_000  # unpacked; a file claiming more isn't a backup


def file_name(now: datetime | None = None) -> str:
    return f"DUDC backup {(now or datetime.now()):%Y-%m-%d %H%M}{SUFFIX}"


def _wanted(relative: PurePosixPath) -> bool:
    return not (
        any(part.startswith(".") for part in relative.parts)
        or relative.parts[0] in _SKIPPED_FOLDERS
        or relative.name.endswith(_SKIPPED_ENDINGS) or ".damaged" in relative.name
    )


def back_up(saves_dir: Path, path: Path) -> None:
    """Write the backup. Raises OSError or sqlite3.Error; an older file there stays then."""
    unfinished = path.with_name(path.name + ".tmp")
    try:
        with (tempfile.TemporaryDirectory() as folder,
              zipfile.ZipFile(unfinished, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as file):
            file.writestr(_INFO, json.dumps({
                "kind": _KIND, "app_version": APP_VERSION, "saves_dir": str(saves_dir)}))
            for source in sorted(saves_dir.rglob("*")):
                relative = PurePosixPath(source.relative_to(saves_dir).as_posix())
                if not source.is_file() or not _wanted(relative):
                    continue
                if source.suffix == ".db":
                    source = _database_copy(source, Path(folder) / "copy.db")
                file.write(source, str(relative))
        os.replace(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)


def _database_copy(source: Path, copy: Path) -> Path:
    """The database as it is now, even while it's open; without the OBS password."""
    copy.unlink(missing_ok=True)
    with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(copy)) as target:
        live.backup(target)
        target.execute("PRAGMA journal_mode = DELETE")  # one file, nothing beside it
        if _has_settings(target):
            target.execute("DELETE FROM settings WHERE key = ?", (SETTING_OBS_PASSWORD,))
            target.commit()
            target.execute("VACUUM")  # deleted text would still be in the file
    return copy


def _has_settings(database: sqlite3.Connection) -> bool:
    return database.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'settings'").fetchone() is not None


def prepare_restore(path: Path, saves_dir: Path) -> Path:
    """
    Check a backup and get it ready for the next start. Returns the copy made
    of the data there is now.

    Raises:
        ValueError: Not a backup, damaged, or from a newer version.
        OSError, sqlite3.Error: The disk is full, or the copy couldn't be made.
        Nothing has changed after any of them.
    """
    unpacked = saves_dir / f"{_READY}.unfinished"
    shutil.rmtree(unpacked, ignore_errors=True)
    try:
        try:
            _unpack(path, unpacked, saves_dir)
        except (KeyError, ValueError, TypeError, zipfile.BadZipFile, NotImplementedError,
                RuntimeError, EOFError, sqlite3.Error) as exc:
            if isinstance(exc, _TooNew):
                raise
            logger.warning("Not a usable backup: %r", exc)
            raise ValueError("This file isn't a DUDC backup, or it's damaged.") from exc
        copy = saves_dir / "Saved Progress" / f"Before restoring {file_name()}"
        copy.parent.mkdir(parents=True, exist_ok=True)
        back_up(saves_dir, copy)
        shutil.rmtree(saves_dir / _READY, ignore_errors=True)
        os.replace(unpacked, saves_dir / _READY)
        return copy
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)


class _TooNew(ValueError):
    pass


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _unpack(path: Path, folder: Path, saves_dir: Path) -> None:
    with zipfile.ZipFile(path) as file:
        info = json.loads(file.read(_INFO))
        if info["kind"] != _KIND:
            raise ValueError("another kind of file")
        if _version(info["app_version"]) > _version(APP_VERSION):
            raise _TooNew(f"This backup is from version {info['app_version']}. "
                          "Update the app first.")
        entries = [entry for entry in file.infolist() if entry.filename != _INFO]
        if len(entries) > _MAX_FILES or sum(entry.file_size for entry in entries) > _MAX_BYTES:
            raise ValueError("too big")
        for entry in entries:
            target = folder / _safe(entry.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with file.open(entry) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out)
    listed = folder / _REGISTRY
    if not listed.exists():  # the app writes the list with the first extra profile
        if any((folder / "profiles").glob("*.db")):
            raise ValueError("no list of profiles")
        listed.write_text(json.dumps({"active": DEFAULT_PROFILE_NAME, "profiles": {
            DEFAULT_PROFILE_NAME: _DEFAULT_DB}}), encoding="utf-8")
    registry = json.loads(listed.read_text(encoding="utf-8"))
    names = set(registry["profiles"].values())
    if registry["profiles"].get(DEFAULT_PROFILE_NAME) != _DEFAULT_DB:
        raise ValueError("no Default profile")
    for name in names:
        database = folder / _safe(name)
        if database.suffix != ".db":
            raise ValueError(f"not a profile's data: {name!r}")
        database.parent.mkdir(exist_ok=True)
        database.touch()  # a profile that was never opened has none: an empty one
    for database in folder.rglob("*.db"):
        _check_database(database, str(info["saves_dir"]), str(saves_dir))


def _safe(name: str) -> PurePosixPath:
    """A file's place in the saves folder; ValueError if it would land anywhere else."""
    relative = PurePosixPath(name)
    if (relative.is_absolute() or not relative.parts or not _wanted(relative)
            or any(sign in name for sign in "\\:")):
        raise ValueError(f"unexpected file {name!r}")
    return relative


def _check_database(database: Path, old: str, new: str) -> None:
    """Raises sqlite3.Error if it's damaged. Its pictures' paths then lead to this folder."""
    with closing(sqlite3.connect(database)) as opened:
        if opened.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("damaged")
        if not _has_settings(opened):
            return
        # As they are, with forward slashes, and inside JSON (the saved looks).
        # shortcut: a backup from Windows restored on a Mac or Linux loses its pictures'
        # places (the slashes differ), until someone moves between those.
        for change in (str, lambda text: text.replace("\\", "/"),
                       lambda text: json.dumps(text)[1:-1]):
            opened.execute("UPDATE settings SET value = replace(value, ?, ?)",
                           (change(old), change(new)))
        opened.commit()


def finish_restore(saves_dir: Path) -> bool:
    """
    At start, before any data is opened: put a prepared backup in place. Returns
    whether there was one. Raises OSError if a file is held; the next start goes on.
    """
    ready = saves_dir / _READY
    if not ready.is_dir():
        return False
    registry = ready / _REGISTRY  # goes last: while it's here, there's more to do
    if registry.exists():
        kept = set(json.loads(registry.read_text(encoding="utf-8"))["profiles"].values())
        for old in [saves_dir / _DEFAULT_DB, *(saves_dir / "profiles").glob("*.db")]:
            for side in ("-wal", "-shm"):  # the old database's: they'd ruin the new one
                _retry(old.with_name(old.name + side).unlink, True)
            if old.relative_to(saves_dir).as_posix() not in kept:
                _retry(old.unlink, True)  # it's in the copy made before
        for source in sorted(ready.rglob("*")):
            if source.is_file() and source != registry:
                target = saves_dir / source.relative_to(ready)
                target.parent.mkdir(parents=True, exist_ok=True)
                _retry(os.replace, source, target)
        _retry(os.replace, registry, saves_dir / _REGISTRY)
    shutil.rmtree(ready, ignore_errors=True)
    logger.info("A backup was restored")
    return True


def _retry(action: Callable[..., object], *args: object) -> None:
    """OneDrive or an antivirus may hold a file for a moment."""
    for attempt in range(5):
        try:
            action(*args)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.2)
