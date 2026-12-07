"""A death screen that came close but never matched is logged once, with its best score."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.detection.matchers import NearMissLog  # noqa: E402


def _feed(log: NearMissLog, frames: list[tuple[bool, float]]) -> list[float]:
    return [best for m, s in frames if (best := log.update(m, s)) is not None]


def test_a_near_miss_is_logged_once_with_its_best_score() -> None:
    log = NearMissLog(0.80)
    assert _feed(log, [(False, 0.3), (False, 0.65), (False, 0.74), (False, 0.70),
                       (False, 0.2), (False, 0.1)]) == [0.74]


def test_a_counted_death_and_plain_play_log_nothing() -> None:
    log = NearMissLog(0.80)
    assert _feed(log, [(False, 0.7), (True, 0.9), (False, 0.72), (False, 0.2)]) == []
    assert _feed(log, [(False, 0.1), (False, 0.5), (False, 0.3)]) == []
    assert _feed(log, [(False, 0.75), (False, 0.1)]) == [0.75]  # the next screen is judged afresh
