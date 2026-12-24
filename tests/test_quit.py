"""Closing the app ends the process cleanly (players' crash logs: crashes after a clean close)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """
import sys, threading, time
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QMenu
from src.app import _quit_now
app = QApplication([])
windows = [QMainWindow() for _ in range(4)]
for window in windows:
    window.setCentralWidget(QComboBox())
    window.winId()
    QMenu(window).winId()
threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
app.processEvents()
_quit_now(int(sys.argv[1]))
"""


def test_quitting_with_windows_alive_does_not_crash() -> None:
    platform = "windows" if sys.platform == "win32" else "offscreen"
    for code in (0, 3):
        done = subprocess.run(
            [sys.executable, "-c", SCRIPT, str(code)], cwd=ROOT, timeout=60,
            capture_output=True, text=True, env={**os.environ, "QT_QPA_PLATFORM": platform},
        )
        assert done.returncode == code, done.stderr
