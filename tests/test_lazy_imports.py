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
