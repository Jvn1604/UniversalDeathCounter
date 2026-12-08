"""A death screen whose text stays the same while the scene behind it changes (Wuchang)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.detection.matchers import DeathTemplate, TemplateMatcher  # noqa: E402

REGION = (0.3, 0.2, 0.4, 0.6)
RED, WHITE = (225, 60, 40), (235, 235, 230)


def _scene(level: int, seed: int, text: bool = True) -> np.ndarray:
    """A 640×360 frame: a textured scene, and (if ``text``) a red mark over white words."""
    rng = np.random.default_rng(seed)
    frame = np.clip(level + rng.normal(0, 18, (360, 640, 1)), 0, 255).repeat(3, axis=2)
    frame = frame.astype(np.uint8)
    if text:
        for x in range(270, 370, 20):  # the red mark: thick vertical strokes
            frame[90:230, x:x + 9] = RED
        frame[95:105, 262:378] = RED
        for x in range(262, 380, 9):  # the white words underneath
            frame[245:262, x:x + 4] = WHITE
    return frame


def test_colored_text_matches_over_any_scene() -> None:
    matcher = TemplateMatcher(DeathTemplate.from_frame(_scene(20, 1), REGION))  # taught at night
    for level, seed in ((20, 2), (70, 3), (120, 4), (165, 5)):  # dusk, gray ground, bright fog
        ok, score = matcher.match(_scene(level, seed))
        assert ok, (level, score)
    for level, seed in ((20, 6), (120, 7), (200, 8)):  # the same scenes without the text
        ok, score = matcher.match(_scene(level, seed, text=False))
        assert not ok, (level, score)
