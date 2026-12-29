"""
A look as one file to share (.dudclook): its settings and its pictures, zipped.

A file from someone else is checked before anything of it is used: only look
settings are taken, each through its own kind, and every picture is decoded and
saved again under the app's own name.
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

from src.overlay.looks import PICTURE_KEYS, Look, clean_name, whole
from src.utils.backgrounds import import_background
from src.utils.constants import (
    BACKGROUNDS_DIR,
    OVERLAY_PICTURE_HIDDEN,
    SETTING_OVERLAY_BG_IMAGE,
)

FILE_FILTER = "DUDC Look (*.dudclook)"
_KIND = "dudc-look"
_MAX_TEXT = 200_000  # bytes of settings
_MAX_PICTURE = 40_000_000  # bytes, each
_MAX_VALUE = 2_000  # characters
_IMAGE_KEYS = (SETTING_OVERLAY_BG_IMAGE, *PICTURE_KEYS)


def save_look(path: Path, name: str, look: Look) -> None:
    """Write the look and its pictures. Raises OSError."""
    values, pictures = dict(look.values), {}
    for key in _IMAGE_KEYS:
        if values[key] not in ("", OVERLAY_PICTURE_HIDDEN):
            picture = Path(values.pop(key))  # its path says who the player is: not shared
            if picture.is_file():
                pictures[key] = picture
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        file.writestr("look.json", json.dumps({
            "kind": _KIND, "name": name, "design": look.design, "values": values,
            "pictures": sorted(pictures),
        }, ensure_ascii=False, indent=1))
        for key, picture in pictures.items():
            file.write(picture, key)


def open_look(path: Path, pictures_dir: Path = BACKGROUNDS_DIR) -> tuple[str, Look]:
    """The look's name and the look, its pictures saved here. Raises ValueError or OSError."""
    try:
        with zipfile.ZipFile(path) as file:
            data = json.loads(_read(file, "look.json", _MAX_TEXT))
            if not isinstance(data, dict) or data.get("kind") != _KIND:
                raise ValueError("not a look")
            values, names = data.get("values"), data.get("pictures")
            if not isinstance(values, dict) or not isinstance(names, list):
                raise ValueError("not a look")
            values = {
                key: str(value)[:_MAX_VALUE] for key, value in values.items()
                if key not in _IMAGE_KEYS or value == OVERLAY_PICTURE_HIDDEN
            }
            for key in _IMAGE_KEYS:
                if key in names:
                    values[key] = _keep_picture(_read(file, key, _MAX_PICTURE), pictures_dir)
    except (KeyError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise ValueError("This isn't a look file this app can read.") from exc
    look = Look.checked(data.get("design"), whole(values))
    if look is None:
        raise ValueError("This look uses a design this version doesn't have. Update the app first.")
    return clean_name(str(data.get("name", ""))) or "Shared Look", look


def _read(file: zipfile.ZipFile, name: str, limit: int) -> bytes:
    with file.open(name) as entry:
        content = entry.read(limit + 1)  # never trusts the size the file claims
    if len(content) > limit:
        raise ValueError(f"{name} is too big")
    return content


def _keep_picture(content: bytes, folder: Path) -> str:
    with tempfile.TemporaryDirectory() as temporary:
        picture = Path(temporary) / "picture"
        picture.write_bytes(content)
        return str(import_background(picture, folder))
