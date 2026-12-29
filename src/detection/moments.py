"""
Moments: the pictures behind auto-detect's last decisions, for a detection report.

A moment is a counted death, a near miss, or a death the player added themselves while
the screen was watched (auto-detect probably missed it). They stay in memory; nothing is
written until the player saves a report.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QImage

if TYPE_CHECKING:
    import numpy as np

COUNTED = "counted"
NEAR_MISS = "near miss"
BY_HAND = "by hand"

KEEP_MOMENTS = 10
_KEEP_NEAR_MISSES = 5  # of those, while there are other moments to keep
# As tall as this, a picture gives the same decision again nearly always (half: 9 in 10).
_PICTURE_HEIGHT = 1080
_JPEG_QUALITY = 85


@dataclass(slots=True, frozen=True, eq=False)
class Moment:
    """One decision: what it was, when, and the screen then."""

    game_id: int
    kind: str  # COUNTED, NEAR_MISS or BY_HAND
    at: datetime
    picture: bytes  # JPEG
    score: float = 0.0  # how alike the death screen was (0-1)
    needed: float = 0.0  # what it had to reach; 0: this way of counting has no likeness


def jpeg(frame: np.ndarray) -> bytes:
    """An RGB frame as a JPEG, at most 1080 pixels tall."""
    import numpy as np

    data = np.ascontiguousarray(frame[..., :3])
    height, width = data.shape[:2]
    image = QImage(data.data, width, height, width * 3, QImage.Format.Format_RGB888)
    if height > _PICTURE_HEIGHT:
        image = image.scaledToHeight(
            _PICTURE_HEIGHT, Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", _JPEG_QUALITY)
    return bytes(buffer.data())


class Moments:
    """The last moments, oldest first. Many near misses don't push the deaths out."""

    def __init__(self) -> None:
        self._kept: deque[Moment] = deque()

    def __iter__(self):
        return iter(tuple(self._kept))

    def __len__(self) -> int:
        return len(self._kept)

    def add(self, moment: Moment) -> None:
        self._kept.append(moment)
        if len(self._kept) <= KEEP_MOMENTS:
            return
        near = [kept for kept in self._kept if kept.kind == NEAR_MISS]
        self._kept.remove(near[0] if len(near) > _KEEP_NEAR_MISSES else self._kept[0])

    def clear(self) -> None:
        self._kept.clear()
