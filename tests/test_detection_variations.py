"""
1,000 variations of a death screen: does detection find it, and only it?

Each variation puts the taught mark over another scene, moves it 1-5 pixels, and
changes brightness, contrast and noise, the way games, captures and PCs do. The
limits are what the matchers reach today: a change that finds fewer fails here.
"""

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

WIDTH, HEIGHT = 640, 360
VARIATIONS = 250  # in each of the four parts


def _spread(count: int, points: int) -> np.ndarray:
    """Weights that stretch ``points`` values smoothly over ``count`` pixels."""
    at = np.linspace(0, points - 1, count)[:, None]
    return np.clip(1 - np.abs(at - np.arange(points)), 0, 1).astype(np.float32)


_ROWS, _COLS = _spread(HEIGHT, 6), _spread(WIDTH, 10)
# Bigger than a picture: each one takes its noise from another corner of it.
_NOISE = np.random.default_rng(0).standard_normal((HEIGHT + 100, WIDTH + 100, 1), np.float32)


def scene(rng: np.random.Generator) -> np.ndarray:
    """Game-like background: soft light and dark areas in muted colors, hard-edged objects."""
    level = rng.uniform(5, 170)
    tint = rng.normal(0, level * 0.12, 3)  # night blue, warm torches, green woods
    soft = (rng.normal(level, level * 0.35 + 5, (6, 10, 1)) + tint
            + rng.normal(0, level * 0.08, (6, 10, 3))).astype(np.float32)
    picture = np.stack([_ROWS @ soft[..., c] @ _COLS.T for c in range(3)], axis=-1)
    for _ in range(int(rng.integers(0, 25))):
        y, x = int(rng.integers(0, HEIGHT)), int(rng.integers(0, WIDTH))
        h, w = (int(v) for v in rng.integers(5, 90, 2))
        picture[y:y + h, x:x + w] = rng.uniform(0, 230) + rng.normal(0, 20, 3)
    return picture


class Screen:
    """A taught screen, and its mark cut out: ``color`` with ``alpha`` over any scene."""

    def __init__(self, template: DeathTemplate, color: np.ndarray, alpha: np.ndarray) -> None:
        self.matcher = TemplateMatcher(template)
        rows, cols = (np.flatnonzero(alpha[..., 0].any(axis=axis)) for axis in (1, 0))
        self._top, self._left = int(rows[0]), int(cols[0])
        box = np.s_[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        self._color, self._alpha = color[box], alpha[box]

    def over(self, picture: np.ndarray, dx: int, dy: int, shown: float) -> np.ndarray:
        top, left = self._top + dy, self._left + dx
        height, width = self._alpha.shape[:2]
        alpha, result = self._alpha * shown, picture.copy()
        under = result[top:top + height, left:left + width]
        under[:] = under * (1 - alpha) + self._color * alpha
        return result


def wuchang() -> Screen:
    """The real mark from the ready-made setup: rough, dark red, thin strokes."""
    path = Path(__file__).resolve().parents[1] / "presets/wuchang-fallen-feathers.dudc.json"
    (stored,) = read_preset(path)["screens"]
    template = DeathTemplate.from_storage(
        json.dumps(stored["region"]), base64.b64decode(stored["patch"]))
    left, top, right, bottom = pixel_box([template.region], WIDTH, HEIGHT)
    mark = resize_area(template.color, bottom - top, right - left)
    color = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    color[top:bottom, left:right] = mark
    redness = color[..., 0] - color[..., 1:].mean(axis=-1)
    return Screen(template, color, np.clip((redness - 15) / 90, 0, 1)[..., None])


def you_died(ink=(170, 25, 20), behind=12, shown=1.0, letters=4, step=34) -> Screen:
    """Wide letters (red), taught over an even scene (dark), ``shown`` so solidly."""
    alpha = np.zeros((HEIGHT, WIDTH, 1), np.float32)
    rng = np.random.default_rng(letters)
    for x in range(190, 450, step):  # letters: a stem and two or three bars each
        alpha[155:205, x:x + 7] = 1
        for y in rng.choice([155, 176, 198], int(rng.integers(2, 4)), replace=False):
            alpha[y:y + 7, x:x + 24] = 1
    color = np.full((HEIGHT, WIDTH, 3), ink, np.float32)
    alpha *= shown
    taught = behind * (1 - alpha) + color * alpha + rng.normal(0, 3, (HEIGHT, WIDTH, 1))
    region = (0.27, 0.40, 0.46, 0.20)
    template = DeathTemplate.from_frame(np.clip(taught, 0, 255).astype(np.uint8), region)
    return Screen(template, color, alpha)


SCREENS = {"wuchang": wuchang, "you died": you_died}


def captured(picture: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """What a capture makes of it: brightness and contrast +/-30%, and noise."""
    contrast, brightness = rng.uniform(0.7, 1.3), rng.uniform(0.7, 1.3)
    middle = float(picture.mean())
    picture = ((picture - middle) * contrast + middle) * brightness
    y, x = (int(v) for v in rng.integers(0, 100, 2))
    picture += _NOISE[y:y + HEIGHT, x:x + WIDTH] * np.float32(rng.uniform(0, 12))
    return np.clip(picture, 0, 255).astype(np.uint8)


def variation(screen: Screen, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """One scene, captured with the mark on it and without."""
    picture = scene(rng)
    dx, dy = (int(v) for v in rng.integers(-5, 6, 2))
    with_mark = screen.over(picture, dx, dy, shown=rng.uniform(0.85, 1.0))
    return captured(with_mark, rng), captured(picture, rng)


# At least this many of 250 are found (today 220-230 and 224-236). No plain scene may count.
@pytest.mark.parametrize("part", [1, 2])
@pytest.mark.parametrize(("name", "found"), [("wuchang", 212), ("you died", 216)])
def test_variations_are_found_and_plain_scenes_never_are(name, found, part) -> None:
    screen, rng = SCREENS[name](), np.random.default_rng(part)
    hits, wrong = 0, []
    for number in range(VARIATIONS):
        with_mark, without = variation(screen, rng)
        hits += screen.matcher.match(with_mark)[0]
        if screen.matcher.match(without)[0]:
            wrong.append(number)
    print(f"{name} {part}: {hits} of {VARIATIONS} found")
    assert not wrong
    assert hits >= found, f"{hits} of {VARIATIONS} found"


def test_the_same_view_without_the_text_isnt_a_death() -> None:
    """A fixed camera, and a game that doesn't darken the scene behind its death text."""
    rng, found, wrong = np.random.default_rng(5), 0, 0
    text = you_died()
    for _ in range(60):
        picture = scene(rng)
        taught = np.clip(text.over(picture, 0, 0, 1.0), 0, 255).astype(np.uint8)
        matcher = TemplateMatcher(DeathTemplate.from_frame(taught, (0.27, 0.40, 0.46, 0.20)))
        found += matcher.match(captured(text.over(picture, 1, -1, 0.8), rng))[0]
        wrong += matcher.match(captured(picture, rng))[0]
    print(f"{found} of 60 found, {wrong} wrong")
    assert found >= 58 and wrong <= 2


@pytest.mark.parametrize("look", [
    {"ink": (240, 240, 240), "behind": 60, "shown": 0.55},  # see-through white
    {"ink": (15, 15, 20), "behind": 130},  # dark letters
])
def test_the_outline_finds_see_through_and_dark_text_but_not_other_words(look) -> None:
    screen, other = you_died(**look), you_died(**look, letters=9, step=43)
    rng, hits = np.random.default_rng(3), 0
    for _ in range(40):
        picture = rng.uniform(60, 130) + 0.3 * scene(rng)
        hits += screen.matcher.match(captured(screen.over(picture, 3, -2, 1.0), rng))[0]
        assert not screen.matcher.match(captured(other.over(picture, 0, 0, 1.0), rng))[0]
        assert not screen.matcher.match(captured(picture, rng))[0]
    assert hits >= 34, f"{hits} of 40 found"
