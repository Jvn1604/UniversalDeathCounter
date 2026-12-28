"""Idle memory is handed back to Windows, but never while the main window is in use."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.utils import memory  # noqa: E402


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_trim_frees_idle_memory_and_loses_nothing() -> None:
    idle = bytearray(b"x" * (120 * 1024 * 1024))
    before = psutil.Process().memory_info().rss
    assert memory.trim_idle_memory()
    assert psutil.Process().memory_info().rss < before - 80 * 1024 * 1024
    assert idle.count(b"x") == len(idle)


def test_trim_leaves_a_small_app_alone(monkeypatch) -> None:
    monkeypatch.setattr(memory, "_TRIM_ABOVE_BYTES", 1 << 50)
    assert not memory.trim_idle_memory()


def test_window_trims_only_while_not_in_use(monkeypatch) -> None:
    from src.ui import main_window as mw

    trims: list[int] = []
    monkeypatch.setattr(mw, "trim_idle_memory", lambda: trims.append(1))
    mw.MainWindow._trim_when_idle(SimpleNamespace(isActiveWindow=lambda: True))
    assert trims == []
    mw.MainWindow._trim_when_idle(SimpleNamespace(isActiveWindow=lambda: False))
    assert trims == [1]
