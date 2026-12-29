"""
Ready-made auto-detect setups ("presets"), shared between players.

A preset is one game's detection setup as a small JSON file: the detection
mode, the shareable options (health bar, log text, window title) and the
captured screens (death, boss victory). Screens are stored as
fractions of the window plus a small grey patch, so a preset works at any
resolution. Nothing tied to one PC goes in: no install path, log file path,
OBS source or display number.

The library is a folder of presets in this repository (``presets/``), listed
by ``presets/index.json``. It's only fetched when the player asks for it, or
adds a game (to suggest a preset for it).
"""

from __future__ import annotations

import base64
import json
import re
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from src.database.database import SCREEN_DEATH, SCREEN_VICTORY, Database
from src.detection.matchers import DeathTemplate, HealthBar
from src.detection.setup import DetectionSetup
from src.utils.constants import APP_VERSION, GITHUB_REPO
from src.utils.logger import get_logger

logger = get_logger(__name__)

PRESET_FORMAT = 1
PRESET_SUFFIX = ".dudc.json"
LIBRARY_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/presets/"
_TIMEOUT = 10
_MAX_PRESET_BYTES = 2 * 1024 * 1024
_MAX_INDEX_BYTES = 512 * 1024
_MAX_SCREENS = 40
_MODES = ("template", "souls", "health", "log")
_KINDS = (SCREEN_DEATH, SCREEN_VICTORY)
# Options that mean the same on every PC. Not the log pattern: it's a regular
# expression, and a crafted one can freeze the log watcher (catastrophic backtracking).
_SHARED_OPTIONS = ("health_region", "health_color", "health_full", "window_title")


class PresetError(ValueError):
    """Not a usable preset (wrong format, damaged, too big)."""


# ---------------------------------------------------------------- files
def export_preset(database: Database, game_id: int, author: str = "") -> dict[str, Any]:
    """The game's detection setup as a preset."""
    game = database.get_game(game_id)
    setup = DetectionSetup(database, game_id)
    if game is None or not setup.exists or setup.mode in (None, "off"):
        raise PresetError("This game has no auto-detect setup to share yet.")
    options = setup.options
    screens = [
        {"kind": kind, "region": json.loads(region), **_stored_picture(region, picture)}
        for kind in _KINDS
        for region, picture in setup.screens(kind)
    ]
    exe = PureWindowsPath(setup.exe_path or "").name
    return {
        "format": PRESET_FORMAT,
        "game": game["name"],
        "exe_names": [exe] if exe else [],
        "mode": setup.mode,
        "options": {key: options[key] for key in _SHARED_OPTIONS if key in options},
        "screens": screens,
        "bosses": [boss["name"] for boss in database.get_bosses(game_id)],
        "author": author.strip()[:60],
        "app_version": APP_VERSION,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _stored_picture(region: str, picture: bytes) -> dict[str, str]:
    """
    A screen's picture for a preset: its colors in a field of their own, which
    versions up to 3.0.5 skip (they refuse a ``patch`` with colors in it).
    """
    try:
        color = DeathTemplate.from_storage(region, picture).color
    except ValueError as exc:
        raise PresetError("A saved screen is damaged. Teach it again, then share.") from exc
    split = len(picture) - (0 if color is None else color.size)
    parts = {"patch": picture[:split], "color": picture[split:]}
    return {key: base64.b64encode(part).decode("ascii") for key, part in parts.items() if part}


def preset_file_name(preset: dict[str, Any]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(preset.get("game", "game")).lower()).strip("-")
    return f"{slug or 'game'}{PRESET_SUFFIX}"


def write_preset(path: str | Path, preset: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(preset, indent=1), encoding="utf-8")


def read_preset(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if path.stat().st_size > _MAX_PRESET_BYTES:
        raise PresetError("That file is too big to be a setup.")
    return parse_preset(path.read_bytes())


def parse_preset(data: bytes) -> dict[str, Any]:
    """Check a preset thoroughly: it may come from anyone."""
    if len(data) > _MAX_PRESET_BYTES:
        raise PresetError("That file is too big to be a setup.")
    try:
        preset = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as exc:  # not JSON, not text, or nested too deep
        raise PresetError("That isn't a DUDC setup file.") from exc
    if not isinstance(preset, dict) or preset.get("format") != PRESET_FORMAT:
        raise PresetError("That isn't a DUDC setup file (or it's for a newer app).")
    if preset.get("mode") not in _MODES or not isinstance(preset.get("game"), str):
        raise PresetError("The setup file is damaged.")
    screens = preset.get("screens", [])
    if not isinstance(screens, list) or len(screens) > _MAX_SCREENS:
        raise PresetError("The setup file is damaged.")
    # Older setups can hold pause screens, for the speedrun timer the app had: leave them out.
    screens = preset["screens"] = [
        s for s in screens if not (isinstance(s, dict) and s.get("kind") == "pause")]
    for screen in screens:
        try:
            region = [float(v) for v in screen["region"]]
            patch = base64.b64decode(screen["patch"], validate=True)
            patch += base64.b64decode(screen.pop("color", ""), validate=True)
            screen["patch"] = base64.b64encode(patch).decode("ascii")
            DeathTemplate.from_storage(json.dumps(region), patch)  # format and sizes: matchers'
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise PresetError("The setup file is damaged.") from exc
        if screen.get("kind") not in _KINDS:
            raise PresetError("The setup file is damaged.")
    options = preset.get("options", {})
    if not isinstance(options, dict) or (
            "health_region" in options and HealthBar.from_options(options) is None):
        raise PresetError("The setup file is damaged.")
    preset["options"] = {key: options[key] for key in _SHARED_OPTIONS if key in options}
    preset["bosses"] = [str(b)[:120] for b in preset.get("bosses", []) if str(b).strip()][:200]
    preset["exe_names"] = [str(e)[:80] for e in preset.get("exe_names", [])][:10]
    return preset


def apply_preset(database: Database, game_id: int, preset: dict[str, Any]) -> int:
    """
    Use ``preset`` for a game: its mode, options and screens (replacing the
    game's own screens of the kinds it brings), and any bosses it lists that
    the game doesn't have yet. Returns how many screens it added.
    """
    setup = DetectionSetup(database, game_id)
    setup.set_mode(preset["mode"])
    if preset["options"]:
        setup.set_options(**preset["options"])
    screens = preset.get("screens", [])
    for kind in {screen["kind"] for screen in screens}:
        setup.clear_screens(kind)
    for screen in screens:
        setup.add_stored_screen(json.dumps(screen["region"]),
                                base64.b64decode(screen["patch"]), screen["kind"])
    have = {boss["name"].casefold() for boss in database.get_bosses(game_id)}
    for name in preset.get("bosses", []):
        if name.casefold() not in have:
            database.create_boss(game_id, name)
            have.add(name.casefold())
    return len(screens)


# ---------------------------------------------------------------- the library
@dataclass(frozen=True)
class LibraryEntry:
    game: str
    file: str
    exe_names: tuple[str, ...]
    mode: str
    screens: int
    author: str

    def matches_exe(self, exe_name: str) -> bool:
        name = exe_name.casefold()
        return any(name == exe.casefold() for exe in self.exe_names)


def _download(url: str, limit: int) -> bytes:
    if not url.startswith(LIBRARY_URL):
        raise PresetError("Not from the DUDC library.")
    request = urllib.request.Request(url, headers={"User-Agent": f"DUDC/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:  # noqa: S310
        data = response.read(limit + 1)
    if len(data) > limit:
        raise PresetError("The library sent too much.")
    return data


def fetch_library() -> list[LibraryEntry]:
    """The presets in the online library (raises OSError when it can't be reached)."""
    try:
        index = json.loads(_download(LIBRARY_URL + "index.json", _MAX_INDEX_BYTES))
        return [
            LibraryEntry(
                game=str(item["game"]), file=str(item["file"]),
                exe_names=tuple(str(e) for e in item.get("exe_names", [])),
                mode=str(item.get("mode", "")), screens=int(item.get("screens", 0)),
                author=str(item.get("author", "")),
            )
            for item in index.get("presets", [])
            if re.fullmatch(r"[a-z0-9-]+\.dudc\.json", str(item.get("file", "")))
        ]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise OSError(f"The library's list is damaged: {exc}") from exc


def fetch_preset(entry: LibraryEntry) -> dict[str, Any]:
    return parse_preset(_download(LIBRARY_URL + entry.file, _MAX_PRESET_BYTES))


def library_index(presets: list[dict[str, Any]]) -> dict[str, Any]:
    """The library's index.json for these presets (kept by ``packaging/make_presets.py``)."""
    return {
        "format": PRESET_FORMAT,
        "presets": [
            {"game": p["game"], "file": preset_file_name(p), "exe_names": p["exe_names"],
             "mode": p["mode"], "screens": len(p.get("screens", [])),
             "author": p.get("author", "")}
            for p in sorted(presets, key=lambda p: p["game"].casefold())
        ],
    }
