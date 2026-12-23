"""
Giving idle memory back to Windows, so a game can use it.

Most of what the app loads (every page of its window, the libraries' start-up
code) is rarely touched again. Windows keeps it in RAM anyway until asked.
"""

from __future__ import annotations

import ctypes

import psutil

from src.utils.logger import get_logger
from src.utils.platform_info import IS_WINDOWS

logger = get_logger(__name__)

# Only when it has grown: right after a trim the app holds about 50 MB, and
# each trim makes Windows load what's still in use again.
# shortcut: one fixed limit, raise it if a setup stays above it while idle.
_TRIM_ABOVE_BYTES = 70 * 1024 * 1024


def trim_idle_memory() -> bool:
    """Hand idle memory back if the app holds a lot; whether it did. Nothing is lost."""
    if not IS_WINDOWS or psutil.Process().memory_info().rss < _TRIM_ABOVE_BYTES:
        return False
    this_process = ctypes.c_void_p(-1)
    trimmed = bool(ctypes.WinDLL("kernel32").K32EmptyWorkingSet(this_process))
    logger.debug("Trimmed idle memory: %s", trimmed)
    return trimmed
