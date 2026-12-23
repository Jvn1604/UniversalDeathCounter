"""A death screen whose text stays the same while the scene behind it changes (Wuchang)."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.detection.matchers import (  # noqa: E402
    DeathTemplate,
    TemplateMatcher,
    pixel_box,
    resize_area,
)
from src.utils.presets import read_preset  # noqa: E402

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


def _moved(frame: np.ndarray, dx: int, dy: int, size: float) -> np.ndarray:
    """The picture as another window shows it: shifted, and a little bigger or smaller."""
    height, width = frame.shape[:2]
    rows = ((np.arange(height) - height / 2 - dy) / size + height / 2).round().astype(int)
    cols = ((np.arange(width) - width / 2 - dx) / size + width / 2).round().astype(int)
    return frame[np.clip(rows, 0, height - 1)][:, np.clip(cols, 0, width - 1)]


@pytest.mark.parametrize(("dx", "dy", "size"), [
    (0, 9, 1.0), (-10, 0, 1.0), (8, -8, 1.0), (0, 0, 0.94), (0, 0, 1.06), (6, 6, 0.95),
])
def test_moved_or_resized_text_matches_over_any_scene(dx, dy, size) -> None:
    """A setup from another PC, a title bar, or text that grows as it appears."""
    matcher = TemplateMatcher(DeathTemplate.from_frame(_scene(20, 1), REGION))
    for level, seed in ((70, 3), (120, 4), (165, 5), (185, 6)):  # up to a bright sky
        ok, score = matcher.match(_moved(_scene(level, seed), dx, dy, size))
        assert ok, (level, score)


def test_red_scenes_without_the_text_do_not_match() -> None:
    matcher = TemplateMatcher(DeathTemplate.from_frame(_scene(20, 1), REGION))
    rng = np.random.default_rng(9)
    for seed in range(20):
        frame = _scene(60, seed, text=False)
        for _ in range(25):  # blood, fire, banners: blocks of exactly the mark's red
            y, x = int(rng.integers(40, 300)), int(rng.integers(150, 460))
            frame[y:y + int(rng.integers(5, 60)), x:x + int(rng.integers(5, 60))] = RED
        ok, score = matcher.match(frame)
        assert not ok, (seed, score)
    frame[:] = RED  # a full red flash
    frame[::7] = WHITE
    assert not matcher.match(frame)[0]


def test_the_wuchang_setup_finds_its_mark_over_new_scenes() -> None:
    """The real mark (textured, thin strokes) from the ready-made setup, on other scenes."""
    folder = Path(__file__).resolve().parents[1] / "presets"
    (screen,) = read_preset(folder / "wuchang-fallen-feathers.dudc.json")["screens"]
    template = DeathTemplate.from_storage(
        json.dumps(screen["region"]), base64.b64decode(screen["patch"]))
    matcher = TemplateMatcher(template)
    left, top, right, bottom = pixel_box([template.region], 1280, 720)
    mark = resize_area(template.color, bottom - top, right - left)
    red = mark[..., 0] - mark[..., 1:].mean(axis=-1)
    see = np.clip((red - 15) / 90, 0, 1)[..., None]
    for level, seed in ((20, 1), (90, 2), (140, 3), (185, 4)):
        scene = _scene(level, seed, text=False).repeat(2, 0).repeat(2, 1).astype(np.float32)
        assert not matcher.match(scene.astype(np.uint8))[0], level
        scene[top:bottom, left:right] = scene[top:bottom, left:right] * (1 - see) + mark * see
        ok, score = matcher.match(scene.astype(np.uint8))
        assert ok, (level, score)


def test_the_same_red_in_another_capture_still_counts() -> None:
    """Two captures of one WUCHANG screen: a deep red, and a more orange one."""
    def screen(color) -> np.ndarray:
        frame = _scene(20, 1)
        frame[(frame == RED).all(axis=-1)] = color
        return frame

    matcher = TemplateMatcher(DeathTemplate.from_frame(screen((180, 29, 9)), REGION))
    assert matcher.match(screen((204, 73, 42)))[0]
    assert not matcher.match(screen((204, 150, 60)))[0]  # gold: another message
    assert not matcher.match(screen(WHITE))[0]
