"""
What auto-detect is doing now: a kind for the code, and the line the player reads.

Whoever finds something out says which kind it is; the status dot, the bell and Check
Detection go by the kind. Nothing reads the text: it holds names of games, and is
translated when shown.
"""

from __future__ import annotations

from dataclasses import dataclass

OFF = "off"
WAITING = "waiting"  # for the game or log to appear, or paused
WATCHING = "watching"
INTERRUPTED = "interrupted"  # passes by itself: minimized, not responding
FAILED = "failed"  # deaths aren't counted until something is done


@dataclass(frozen=True, slots=True)
class Status:
    kind: str
    text: str


AUTO_DETECT_OFF = Status(OFF, "Auto-detect off")
