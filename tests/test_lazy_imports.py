"""numpy (~75 ms, +15 MB) loads only once screen or save-file detection is used."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_opening_the_app_does_not_load_numpy() -> None:
    code = "import sys, src.ui.main_window; print('numpy' in sys.modules)"
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
        text=True, timeout=120, check=True,
    )
    assert result.stdout.strip() == "False"


def test_opening_the_window_does_not_load_numpy(tmp_path) -> None:
    code = (
        "import sys, time, pathlib, src.utils.constants as constants\n"
        # Before the app is imported: conftest's guard for the real saves isn't in here.
        "tmp = pathlib.Path(sys.argv[1]); constants.SAVES_DIR = tmp\n"
        "constants.DATABASE_PATH = tmp / 'db.db'\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "import src.ui.main_window as mw\n"
        "mw.ProfileManager.__init__.__defaults__ = (tmp,)\n"
        "mw.UpdateChecker.check_async = lambda self: None\n"
        "mw.QMessageBox.warning = lambda *a: None\n"  # hotkeys taken: the app is open too
        "window = mw.MainWindow(); app.processEvents(); time.sleep(1.5); app.processEvents()\n"
        "print('numpy' in sys.modules, flush=True)\n"
        # Quick, and the app's own way: os._exit sometimes crashed with the window alive.
        "from src.app import _quit_now; _quit_now(0)\n"
    )
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, env=env, capture_output=True,
        text=True, timeout=120, check=True,
    )
    assert result.stdout.strip().splitlines()[-1] == "False"
