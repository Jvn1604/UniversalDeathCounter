"""
Black Myth: Wukong's own death count, read from its save.

The game has no death screen, but it counts every death of the character in
``ArchiveSaveFile.<slot>.sav``: a protobuf message whose payload is XORed with
a fixed key. The count sits at a known spot, so nothing has to be learned.
Only the file is read.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import NamedTuple

from src.utils.platform_info import IS_WINDOWS

GAME = "Black Myth: Wukong"
_KEY = bytes.fromhex("7b5cda913efcda37")
_NAME = re.compile(r"ArchiveSaveFile\.\d+\.sav", re.IGNORECASE)
_SAVES = Path("b1", "Saved", "SaveGames")  # inside the game's folder, then one per account
_PAYLOAD = 2  # the file's field with the save itself
_PERSISTENT = 6  # in the save: the world's state...
_DEATHS = (1, 5)  # ...→ game data → player deaths, whose field 1 is the count
_SHRINES = (2, 3)  # ...→ player data → shrines, whose field 2 is each unlocked one


class WukongSave(NamedTuple):
    """What the app reads from a save."""

    deaths: int
    shrines: frozenset[bytes]  # the unlocked Keeper's Shrines


def is_wukong_save(path: str | Path) -> bool:
    return _NAME.fullmatch(Path(path).name) is not None


def find_saves(exe_path: str | None = None) -> list[Path]:
    """Every character's save: in the Steam libraries, and beside the game's ``.exe``."""
    games = [library / "steamapps/common/BlackMythWukong" for library in _steam_libraries()]
    if exe_path:
        games += list(Path(exe_path).parents)[:4]  # b1.exe, or b1/Binaries/Win64/b1-….exe
    return [path for game in dict.fromkeys(games)
            for path in (game / _SAVES).glob("*/ArchiveSaveFile.*.sav") if is_wukong_save(path)]


@cache  # libraries don't come and go while the app runs
def _steam_libraries() -> tuple[Path, ...]:
    if IS_WINDOWS:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            return ()
    else:
        steam = Path(os.path.expanduser("~/.local/share/Steam"))
    try:
        text = (steam / "steamapps/libraryfolders.vdf").read_text("utf-8", "replace")
    except OSError:
        return ()
    return tuple(Path(found.replace("\\\\", "\\"))
                 for found in re.findall(r'"path"\s+"([^"]+)"', text))


def read(data: bytes) -> WukongSave:
    """
    The deaths and the unlocked shrines in a save's contents.

    Raises:
        ValueError: It isn't a Wukong save, or it's damaged or half written.
    """
    payload = _message(data, _PAYLOAD)
    if not payload:
        raise ValueError("no save data")
    state = _message(_unlock(payload), _PERSISTENT)
    if state is None:
        raise ValueError("no game state")
    deaths = 0
    for field, value in _fields(_inside(state, _DEATHS)):
        if field == 1:
            if not isinstance(value, int):
                raise ValueError("the death count isn't a number")
            deaths = value
    shrines = frozenset(value for field, value in _fields(_inside(state, _SHRINES))
                        if field == 2 and isinstance(value, bytes))
    return WukongSave(deaths, shrines)


def _inside(data: bytes, path: tuple[int, ...]) -> bytes:
    """The message at ``path``; empty if missing: the game leaves out what's still empty."""
    for number in path:
        data = _message(data, number) or b""
    return data


def _unlock(payload: bytes) -> bytes:
    size = len(payload)
    key = (_KEY * (size // len(_KEY) + 1))[:size]
    # As one big number: a save of several MB in milliseconds, without numpy.
    return (int.from_bytes(payload) ^ int.from_bytes(key)).to_bytes(size)


def _message(data: bytes, number: int) -> bytes | None:
    """The contents of field ``number`` (None if it's missing)."""
    found = None
    for field, value in _fields(data):
        if field == number:
            if not isinstance(value, bytes):
                raise ValueError(f"field {number} isn't a message")
            found = value
    return found


def _fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """Each protobuf field as ``(number, value)``; bytes unless it's a varint."""
    at = 0
    while at < len(data):
        tag, at = _varint(data, at)
        kind = tag & 7
        if kind == 0:
            value, at = _varint(data, at)
            yield tag >> 3, value
            continue
        if kind == 2:
            size, at = _varint(data, at)
        elif kind in (1, 5):
            size = 8 if kind == 1 else 4
        else:
            raise ValueError("not a protobuf message")
        if at + size > len(data):
            raise ValueError("the save ends too early")
        yield tag >> 3, data[at: at + size]
        at += size


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = 0
    for shift in range(0, 70, 7):
        if at >= len(data):
            raise ValueError("the save ends too early")
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
    raise ValueError("a number is too long")
