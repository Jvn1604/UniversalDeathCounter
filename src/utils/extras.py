"""
Downloadable extras: themes.

They don't ship with the app, so the install stays small: the player downloads
one into ``saves/`` and can remove it again. Downloads come only from this
project's GitHub repository. Each kind (:mod:`src.themes.theme_manager`) brings
its own check of what was downloaded.
"""

from __future__ import annotations

import http.client
import os
import sys
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from src.utils.constants import APP_VERSION, GITHUB_REPO, PROJECT_ROOT

_DOWNLOAD_TIMEOUT = 30

# Turns a downloaded file into what's saved; ValueError if it isn't the right file.
Check = Callable[[bytes], bytes]

# A refresh after an update and the player's own click may install the same extra.
_saving = threading.Lock()


def install(what: str, source: str, folder: Path, files: dict[str, tuple[int, Check]]) -> None:
    """
    Download ``files`` (name: size limit, check) from the repository's ``source``
    folder into ``folder`` (call off the UI thread). Nothing is saved unless all
    of them are right. ``what`` names the extra in an error.

    Raises:
        OSError: No connection, a wrong file, or it couldn't be saved.
    """
    ready = {name: _fetch(what, f"{source}/{name}", *file) for name, file in files.items()}
    with _saving:
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in ready.items():
            partial = folder / f"{name}.part"
            partial.write_bytes(data)
            os.replace(partial, folder / name)


def _fetch(what: str, path: str, max_bytes: int, check: Check) -> bytes:
    """One checked file: this version's copy first, then the latest one."""
    local = PROJECT_ROOT / path
    if not getattr(sys, "frozen", False) and local.is_file():  # running from source
        try:
            return check(local.read_bytes())
        except ValueError:
            pass  # not the released file: download that
    last_error: Exception | None = None
    for ref in (f"v{APP_VERSION}", "main"):
        url = f"https://raw.githubusercontent.com/{GITHUB_REPO}/{ref}/{path}"
        try:
            with urllib.request.urlopen(url, timeout=_DOWNLOAD_TIMEOUT) as response:
                return check(response.read(max_bytes + 1))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            last_error = exc
    raise OSError(f"Couldn't download the {what}: {last_error}")


class ExtraDownload(QObject):
    """Runs ``install(name)`` off the UI thread; ``finished(name, error)`` ("" = ok)."""

    finished = Signal(str, str)

    def __init__(self, name: str, install: Callable[[str], object]) -> None:
        super().__init__()
        self._name = name
        self._install = install

    def start(self) -> None:
        threading.Thread(target=self._run, name="ExtraDownload", daemon=True).start()

    def _run(self) -> None:
        try:
            self._install(self._name)
        except (OSError, ValueError) as exc:
            self.finished.emit(self._name, str(exc))
            return
        self.finished.emit(self._name, "")
