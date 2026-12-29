"""
Death-screen matching logic for automatic death detection.

Everything here is pure numpy and framework-agnostic so it can be unit
tested without a game, a screen, or Qt. Frames are ``(H, W, 3)`` uint8
RGB arrays.

Three strategies are provided:

* :class:`TemplateMatcher` — works for ANY game. The player calibrates
  once by selecting the death-screen text (e.g. "YOU DIED") on a
  screenshot; afterwards the same relative region of each live frame is
  compared to that reference with normalized cross-correlation, which is
  insensitive to brightness/contrast changes such as fade-ins. The taught
  colors also give a "mark": the pixels of the color that fills the
  selection but not its edge (the death text or symbol itself). A frame
  whose mark pixels show that color again, and whose surroundings don't,
  matches too, whatever the scene behind the mark looks like. And the text's
  outline (which way the colors change at its edges) finds see-through, dark,
  moved and resized text.
* :class:`SoulsPresetMatcher` — zero-setup heuristic for FromSoftware
  games, whose death screens show red text in the middle of the screen.
* :class:`HealthBarMatcher` — for games with no death screen. The player
  marks their health bar once at full health; a death is the bar running
  out, told apart from a bar that's hidden, covered or changes color.

:class:`DeathDebouncer` turns a stream of per-frame matches into discrete
death events so one death screen is never counted twice.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from src.utils.constants import (
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

if TYPE_CHECKING:
    import numpy as np

# Reference patches are normalized to this width (height keeps aspect).
TEMPLATE_WIDTH: int = 96
_MIN_TEMPLATE_HEIGHT: int = 8
_MAX_TEMPLATE_HEIGHT: int = 96

# Normalized cross-correlation needed for a frame to count as a match.
TEMPLATE_MATCH_THRESHOLD: float = 0.80
# Patches flatter than this (std of gray levels) carry no usable detail.
_MIN_PATCH_STD: float = 4.0

# Executable names that get the Souls preset suggested automatically.
SOULS_PRESET_EXES: frozenset[str] = frozenset(
    {
        "eldenring.exe",
        "darksoulsiii.exe",
        "darksoulsii.exe",
        "darksoulsremastered.exe",
        "darksouls.exe",
        "sekiro.exe",
    }
)

Region = tuple[float, float, float, float]  # x, y, w, h as fractions of the frame


class Matcher(Protocol):
    """Anything that can decide whether a frame shows a death screen."""

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        """Return ``(is_death_screen, score)`` for an RGB frame."""
        ...

    def regions(self, aspect: float | None = None) -> list[Region]:
        """
        The parts of the frame :meth:`match` reads (the watcher captures only these),
        on a frame of this shape (width / height) if known.
        """
        ...


def pixel_box(regions: Iterable[Region], width: int, height: int) -> tuple[int, int, int, int]:
    """
    ``(left, top, right, bottom)`` pixels covering every region of a
    ``width`` x ``height`` frame, exactly as :func:`crop_region` cuts them.
    """
    boxes = []
    for x, y, w, h in regions:
        left = min(max(int(round(x * width)), 0), width - 1)
        top = min(max(int(round(y * height)), 0), height - 1)
        right = min(max(int(round((x + w) * width)), left + 1), width)
        bottom = min(max(int(round((y + h) * height)), top + 1), height)
        boxes.append((left, top, right, bottom))
    if not boxes:
        return 0, 0, width, height
    return _union(boxes)


def _union(boxes: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _area(box: tuple[int, int, int, int]) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


# What one more grab costs, in pixels: on Windows a grab of any size takes about
# 5.5 ms, and each extra megapixel about 4.4 ms more (measured at 2560x1440).
# shortcut: measured on one PC, re-measure if grabs get a different backend.
_GRAB_COST_PIXELS = 1_250_000


def pixel_boxes(regions: list[Region], width: int, height: int) -> list[tuple[int, int, int, int]]:
    """
    Boxes to capture so every region is covered, in the least capture time: a
    box per region, merged while one bigger grab is cheaper than two (each grab
    costs about as much as 1.25 megapixels on top of its size).
    """
    boxes = [pixel_box([region], width, height) for region in regions]
    while len(boxes) > 1:
        best: tuple[int, int, int, tuple[int, int, int, int]] | None = None
        for i, first in enumerate(boxes):
            for j in range(i + 1, len(boxes)):
                merged = _union([first, boxes[j]])
                saving = _area(first) + _area(boxes[j]) + _GRAB_COST_PIXELS - _area(merged)
                if saving > 0 and (best is None or saving > best[0]):
                    best = (saving, i, j, merged)
        if best is None:
            break
        _saving, i, j, merged = best
        boxes = [box for k, box in enumerate(boxes) if k not in (i, j)] + [merged]
    return boxes or [pixel_box([], width, height)]


# ----------------------------------------------------------------
# Image helpers
# ----------------------------------------------------------------
def to_gray(frame: np.ndarray) -> np.ndarray:
    """Convert an RGB uint8 frame to float32 luminance."""
    import numpy as np
    rgb = frame[..., :3].astype(np.float32)
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _channel_max(pixels: np.ndarray) -> np.ndarray:
    """Largest of the first 3 channels: ~13x faster than ``.max(axis=-1)`` over 3 values."""
    import numpy as np
    return np.maximum(np.maximum(pixels[..., 0], pixels[..., 1]), pixels[..., 2])


def to_value(frame: np.ndarray) -> np.ndarray:
    """
    An RGB uint8 frame as float32 brightest-channel values, for comparing screens.

    Unlike luminance, colored text stays distinct from a gray background (a red
    mark on gray ground is about as dark as the ground in luminance): death
    screens drawn over a changing scene still match.
    """
    import numpy as np
    return _channel_max(frame).astype(np.float32)


def resize_area(image: np.ndarray, height: int, width: int) -> np.ndarray:
    """
    Downscale an image (2-D, or with a trailing channel axis) by averaging
    source pixels over each output cell.

    Upscaling falls back to nearest-neighbor sampling of the same cells.
    """
    import numpy as np
    src_h, src_w = image.shape[:2]
    if src_h >= height and src_w >= width:  # every cell has pixels: add them up row- and columnwise
        rows = np.linspace(0, src_h, height + 1).astype(np.int64)
        cols = np.linspace(0, src_w, width + 1).astype(np.int64)
        total = np.add.reduceat(image, rows[:-1], axis=0, dtype=np.float32)
        total = np.add.reduceat(total, cols[:-1], axis=1)
        area = np.outer(np.diff(rows), np.diff(cols)).astype(np.float32)
        return total / area.reshape(height, width, *([1] * (image.ndim - 2)))
    integral = np.zeros((src_h + 1, src_w + 1, *image.shape[2:]), dtype=np.float64)
    integral[1:, 1:] = image.astype(np.float64).cumsum(0).cumsum(1)

    ys = np.linspace(0, src_h, height + 1).astype(np.int64)
    xs = np.linspace(0, src_w, width + 1).astype(np.int64)
    y0, y1 = ys[:-1], np.maximum(ys[1:], ys[:-1] + 1)
    x0, x1 = xs[:-1], np.maximum(xs[1:], xs[:-1] + 1)
    y1 = np.minimum(y1, src_h)
    x1 = np.minimum(x1, src_w)
    y0 = np.minimum(y0, y1 - 1)
    x0 = np.minimum(x0, x1 - 1)

    total = (
        integral[np.ix_(y1, x1)]
        - integral[np.ix_(y0, x1)]
        - integral[np.ix_(y1, x0)]
        + integral[np.ix_(y0, x0)]
    )
    area = np.outer(y1 - y0, x1 - x0).reshape(height, width, *([1] * (image.ndim - 2)))
    return (total / area).astype(np.float32)


def shrink_gray(pixels: np.ndarray, height: int, width: int) -> np.ndarray:
    """
    ``pixels`` (RGB) as a ``height`` x ``width`` image of :func:`to_value`. Big areas are
    first thinned to about 4 source pixels per output pixel (a 1440p crop
    would otherwise cost ~40 ms per frame to convert and average).
    """
    step_y = max(1, pixels.shape[0] // (height * 4))
    step_x = max(1, pixels.shape[1] // (width * 4))
    return resize_area(to_value(pixels[::step_y, ::step_x]), height, width)


def shrink_rgb(pixels: np.ndarray, height: int, width: int) -> np.ndarray:
    """``pixels`` (RGB) as ``height`` x ``width`` x 3 float32, from ~2 source pixels each."""
    step_y = max(1, pixels.shape[0] // (height * 2))
    step_x = max(1, pixels.shape[1] // (width * 2))
    return resize_area(pixels[::step_y, ::step_x, :3], height, width)


def crop_region(frame: np.ndarray, region: Region) -> np.ndarray:
    """Crop a fractional ``(x, y, w, h)`` region out of a frame (at least 1x1 px)."""
    height, width = frame.shape[:2]
    x, y, w, h = region
    left = min(max(int(round(x * width)), 0), width - 1)
    top = min(max(int(round(y * height)), 0), height - 1)
    right = min(max(int(round((x + w) * width)), left + 1), width)
    bottom = min(max(int(round((y + h) * height)), top + 1), height)
    return frame[top:bottom, left:right]


def template_shape(crop_height: int, crop_width: int) -> tuple[int, int]:
    """Normalized ``(height, width)`` for a reference patch of the given crop size."""
    height = round(TEMPLATE_WIDTH * crop_height / max(crop_width, 1))
    return min(max(height, _MIN_TEMPLATE_HEIGHT), _MAX_TEMPLATE_HEIGHT), TEMPLATE_WIDTH


def normalized_correlation(a: np.ndarray, b: np.ndarray) -> float:
    """Zero-mean normalized cross-correlation of two same-shape patches, in [-1, 1]."""
    import numpy as np
    a = a.astype(np.float32) - a.mean()
    b = b.astype(np.float32) - b.mean()
    denominator = float(np.sqrt((a * a).sum() * (b * b).sum()))
    if denominator == 0.0:
        return 0.0
    return float((a * b).sum() / denominator)


# A taught death screen only counts when its text is the same colour too: Sekiro
# shows the same 死 in white while you can still resurrect and in red on a real death.
# The same red differs by 0.15 between captures of one game (WUCHANG); white by 0.3.
_INK_TOLERANCE: float = 0.18  # max difference of each colour share (0-1)

Ink = tuple[float, float, float]


def _ink_color(pixels: np.ndarray) -> Ink | None:
    """
    Colour of the brightest marks in ``pixels`` (the text), as the red, green and
    blue shares of their brightness: a fade-in keeps it. None if nothing stands out.
    """
    import numpy as np
    step = max(1, int((pixels.shape[0] * pixels.shape[1] / 40_000) ** 0.5))
    rgb = pixels[::step, ::step, :3].reshape(-1, 3).astype(np.float32)
    if rgb.size == 0:
        return None
    value = _channel_max(rgb)
    base, top = float(np.median(value)), float(value.max())
    if top - base < 4 * _MIN_PATCH_STD:  # text fills most of a tight box: compare to the ground
        base = float(np.percentile(value, 10))
        if top - base < 4 * _MIN_PATCH_STD:
            return None
    ink = rgb[value >= base + 0.6 * (top - base)]
    share = (ink / (ink[:, 0] + ink[:, 1] + ink[:, 2])[:, None]).mean(axis=0)
    return (float(share[0]), float(share[1]), float(share[2]))


def _same_ink(a: Ink, b: Ink | None) -> bool:
    return b is not None and max(abs(x - y) for x, y in zip(a, b, strict=True)) <= _INK_TOLERANCE


# ----------------------------------------------------------------
# Template (calibrated) matching — any game
# ----------------------------------------------------------------
@dataclass(slots=True)
class DeathTemplate:
    """A calibrated reference: where the death text appears, and what it looks like."""

    region: Region
    patch: np.ndarray  # float32 grayscale, shape == template_shape(...)
    ink: Ink | None = None  # the text's colour; None: taught before colours were kept
    aspect: float | None = None  # width / height of the screenshot; None: taught before that
    # float32 RGB at COLOR_SCALE x the patch size, so thin strokes keep pure
    # pixels (None: taught before whole colours were kept).
    color: np.ndarray | None = None

    @classmethod
    def from_frame(cls, frame: np.ndarray, region: Region) -> DeathTemplate:
        """
        Build a template from a screenshot and the player's selected region.

        Raises:
            ValueError: If the selected area is blank (no detail to match on).
        """
        pixels = crop_region(frame, region)
        crop = to_value(pixels)
        height, width = template_shape(*crop.shape)
        patch = resize_area(crop, height, width)
        if float(patch.std()) < _MIN_PATCH_STD:
            raise ValueError(
                "The selected area is almost a flat color. Select the death text itself."
            )
        aspect = frame.shape[1] / frame.shape[0]
        color = resize_area(pixels[..., :3], height * COLOR_SCALE, width * COLOR_SCALE)
        return cls(region=region, patch=patch, ink=_ink_color(pixels), aspect=aspect, color=color)

    def region_json(self) -> str:
        """Serialize the region for storage (+ the screenshot's width / height)."""
        values = [*self.region, *([self.aspect] if self.aspect else [])]
        return json.dumps([round(v, 6) for v in values])

    def patch_bytes(self) -> bytes:
        """Serialize as ``<height><width>`` header + uint8 pixels (+ text colour, + RGB pixels)."""
        import numpy as np
        height, width = self.patch.shape
        pixels = np.clip(np.round(self.patch), 0, 255).astype(np.uint8)
        data = struct.pack("<HH", height, width) + pixels.tobytes()
        if self.ink:
            data += bytes(round(v * 255) for v in self.ink)
        if self.color is not None:
            data += np.clip(np.round(self.color), 0, 255).astype(np.uint8).tobytes()
        return data

    @classmethod
    def from_storage(cls, region_json: str, patch_bytes: bytes) -> DeathTemplate:
        """
        Inverse of :meth:`region_json` / :meth:`patch_bytes`.

        Raises:
            ValueError: If the bytes aren't a stored screen.
        """
        import numpy as np
        values = [float(v) for v in json.loads(region_json)]
        if len(values) not in (4, 5):
            raise ValueError("Not a stored screen.")
        x, y, w, h = values[:4]
        aspect = values[4] if len(values) == 5 else None
        if aspect is not None and not 0.2 <= aspect <= 10.0:  # NaN fails too
            raise ValueError("Not a stored screen.")
        if len(patch_bytes) < 4:
            raise ValueError("Not a stored screen.")
        height, width = struct.unpack_from("<HH", patch_bytes)
        extra = patch_bytes[4 + height * width:]
        rgb = height * width * 3 * COLOR_SCALE ** 2  # bytes of colour pixels
        # Only sizes from_frame makes: a shared file or damaged database can't make
        # every frame slow, capture the whole screen, or stop detection (0 width).
        if (len(patch_bytes) - 4 - height * width not in (0, 3, rgb, rgb + 3)  # 3: text colour
                or width != TEMPLATE_WIDTH
                or not _MIN_TEMPLATE_HEIGHT <= height <= _MAX_TEMPLATE_HEIGHT
                or not all(0.0 <= v <= 1.0 for v in (x, y, w, h)) or w <= 0 or h <= 0):
            raise ValueError("Not a stored screen.")
        pixels = np.frombuffer(patch_bytes, dtype=np.uint8, count=height * width, offset=4)
        patch = pixels.reshape(height, width).astype(np.float32)
        ink = tuple(b / 255 for b in extra[:3]) if len(extra) % rgb == 3 else None
        color = None
        if len(extra) >= rgb:
            color = np.frombuffer(extra[-rgb:], dtype=np.uint8).reshape(
                height * COLOR_SCALE, width * COLOR_SCALE, 3).astype(np.float32)
        return cls(region=(x, y, w, h), patch=patch, ink=ink, aspect=aspect, color=color)


# A death screen taught from an uploaded screenshot is often framed a little
# differently from the live capture (whole monitor vs. the game window, a title
# bar, another resolution): its text then sits slightly off the saved spot, or
# is slightly bigger or smaller. When the exact spot doesn't match, the matcher
# looks around it (this many template pixels each way, at these sizes).
SEARCH_MARGIN: int = 12
SEARCH_SCALES: tuple[float, ...] = (1.0, 0.92, 1.08)
# A match found off the saved spot must be a bit surer (more places to look
# means more chances of a lookalike).
SHIFTED_MATCH_THRESHOLD: float = 0.82


# Mark matching. Colors are kept at this many times the patch size; the mark
# is the pixels near the one color that fills much more of the selection than
# its edge. A live pixel this close to that color (after matching brightness,
# for fade-ins) shows the mark.
COLOR_SCALE: int = 2
_MARK_DISTANCE: float = 50.0
_MIN_MARK_PIXELS: int = 20
# The mark must stand out from what's around it at least this much, of how much it did when
# taught. Measured on 1,200 made-up screens: 0.30 or more with the text, mostly 0.0 without.
_MARK_CONTRAST: float = 0.25


def _grow(mask: np.ndarray, steps: int) -> np.ndarray:
    """``mask`` widened by ``steps`` pixels (4-neighbor dilation)."""
    out = mask.copy()
    for _ in range(steps):
        grown = out.copy()
        grown[1:] |= out[:-1]
        grown[:-1] |= out[1:]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def _near(pixels: np.ndarray, color: np.ndarray, distance: float = _MARK_DISTANCE) -> np.ndarray:
    import numpy as np
    return np.sqrt(((pixels - color) ** 2).sum(axis=-1)) < distance


def mark_mask(color: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """
    The death mark in a taught color patch: ``(mask, its color)``. The player
    selects around the text, so the selection's edge is scene; the mark's color
    is the one that's commoner inside than on that edge and stands out from it.
    None when there's no such color (text cut by the selection, or the scene
    shares the text's color).
    """
    import numpy as np
    bins = (np.clip(color, 0, 255) // 32).astype(np.int64)
    keys = bins[..., 0] * 64 + bins[..., 1] * 8 + bins[..., 2]
    edge = np.ones(keys.shape, dtype=bool)
    edge[2:-2, 2:-2] = False
    inside = np.bincount(keys[~edge], minlength=512) / max(int((~edge).sum()), 1)
    outside = np.bincount(keys[edge], minlength=512) / max(int(edge.sum()), 1)
    # Weighed by how much each color stands out from the edge: a textured mark
    # is many shades, each rarer than the dark scene between its strokes.
    shades = np.stack([np.arange(512) // 64, np.arange(512) // 8 % 8, np.arange(512) % 8], 1) * 32
    contrast = np.sqrt(((shades + 16 - np.median(color[edge], axis=0)) ** 2).sum(axis=1))
    best = int(np.argmax((inside - outside) * contrast))
    mark_color = color[keys == best].mean(axis=0)
    mark_color = color[_near(color, mark_color)].mean(axis=0)  # the middle of its shades
    # Only near-pure pixels: a stroke's edge pixels are part scene.
    mask = _near(color, mark_color, _MARK_DISTANCE / 2)
    mask[edge] = False
    if (mask.sum() < _MIN_MARK_PIXELS or mask.mean() > 0.6
            or float(_near(color[edge], mark_color).mean()) > 0.15):
        return None
    return mask, mark_color


def _ncc_map(image: np.ndarray, template: np.ndarray, step: int = 1) -> np.ndarray:
    """Normalized correlation of ``template`` at every ``step``-th spot of ``image``."""
    import numpy as np
    th, tw = template.shape
    if image.shape[0] < th or image.shape[1] < tw:
        return np.zeros((0, 0), dtype=np.float32)
    windows = np.lib.stride_tricks.sliding_window_view(image, (th, tw))[::step, ::step]
    t0 = template - template.mean()
    t_norm = float(np.sqrt((t0 * t0).sum()))
    if t_norm == 0.0:
        return np.zeros(windows.shape[:2], dtype=np.float32)
    count = th * tw
    sums = windows.sum(axis=(2, 3))
    squares = np.einsum("ijkl,ijkl->ij", windows, windows)
    variance = np.maximum(squares - sums * sums / count, 0.0)
    numerator = np.einsum("ijkl,kl->ij", windows, t0)
    with np.errstate(divide="ignore", invalid="ignore"):
        scores = numerator / (np.sqrt(variance) * t_norm)
    scores[variance < (_MIN_PATCH_STD ** 2) * count] = 0.0  # flat: nothing to compare
    return np.nan_to_num(scores).astype(np.float32)


def _fitted(region: Region, taught: float, live: float) -> Region:
    """
    Where ``region`` of a ``taught``-shaped screenshot (width / height) lands on a
    ``live``-shaped screen when the game keeps its UI in proportion, scaled to fit
    and centred: on a wider screen the same height, on a narrower one the same width.
    """
    x, y, w, h = region
    sx, sy = (taught / live, 1.0) if live > taught else (1.0, live / taught)
    center_x, center_y = 0.5 + (x + w / 2 - 0.5) * sx, 0.5 + (y + h / 2 - 0.5) * sy
    return center_x - w * sx / 2, center_y - h * sy / 2, w * sx, h * sy


# Outline matching: how surely the text's outline is there, 0-1, at which it counts.
# Measured over 1,400 scenes without the text: 0.18 at most; with it, mostly 0.7 and up.
_OUTLINE_MATCH: float = 0.60
_OUTLINE_PART: float = 0.38  # ... and every part of the text at least this: not "YOU LIVED"
_OUTLINE_NOTHING: float = 0.26  # below this nothing like the text is there: stop looking
_OUTLINE_PARTS: int = 5
_NOT_IT: float = 0.44  # the score of a lookalike: too low to count at any chosen threshold
_OUTLINE_POINTS: int = 300


def _color_steps(colors: np.ndarray) -> np.ndarray:
    """How each colour channel changes across and down every pixel: (H, W, 6)."""
    import numpy as np
    steps = np.zeros((*colors.shape[:2], 6), dtype=np.float32)
    steps[:, 1:-1, :3] = colors[:, 2:] - colors[:, :-2]
    steps[1:-1, :, 3:] = colors[2:] - colors[:-2]
    return steps


def _color_ways(colors: np.ndarray) -> np.ndarray:
    """:func:`_color_steps` without their strength; flat areas and noise: hardly any."""
    import numpy as np
    steps = _color_steps(colors)
    strength = np.sqrt(np.einsum("ijk,ijk->ij", steps, steps))
    steps /= np.maximum(strength, 15.0)[..., None]
    return steps


class _Outline:
    """
    The outline of the taught text: at its strongest edges, which way the colors
    change. That survives another scene behind the text, see-through letters,
    dark letters and a fade-in, which all change the text's brightness.
    """

    def __init__(self, color: np.ndarray) -> None:
        import numpy as np
        steps = _color_steps(color)
        strength = np.sqrt((steps * steps).sum(axis=-1))
        strength[:2] = strength[-2:] = 0
        strength[:, :2] = strength[:, -2:] = 0
        strong = strength >= max(20.0, 0.35 * float(np.percentile(strength, 97)))
        cols, rows = np.nonzero(strong.T)  # left to right, so parts are parts of the text
        if len(rows) > _OUTLINE_POINTS:
            chosen = np.linspace(0, len(rows) - 1, _OUTLINE_POINTS).astype(int)
            rows, cols = rows[chosen], cols[chosen]
        self.usable = len(rows) >= 60
        self._rows, self._cols, self.shape = rows, cols, color.shape[:2]
        self._ways = steps[rows, cols] / strength[rows, cols][:, None]

    def find(self, ways: np.ndarray) -> tuple[float, float]:
        """
        ``(score, weakest part)`` at the best spot in ``ways``: the
        :func:`_color_ways` of a picture at least as big as the taught one.
        """
        import numpy as np
        height, width = ways.shape[0] - self.shape[0] + 1, ways.shape[1] - self.shape[1] + 1
        if height < 1 or width < 1 or not len(self._rows):
            return 0.0, 0.0
        flat, across = ways.reshape(-1, 6), ways.shape[1]

        def fits(offsets: np.ndarray, points: slice) -> np.ndarray:
            at = (self._rows[points] * across + self._cols[points])[:, None] + offsets
            return np.einsum("nkc,nc->nk", flat[at], self._ways[points])

        # Every second spot with a quarter of the points, then all points around the best.
        rows, cols = np.mgrid[0:height:2, 0:width:2]
        offsets = (rows * across + cols).ravel()
        rough = fits(offsets, slice(None, None, 4)).mean(axis=0)
        best = int(rough.argmax())
        if rough[best] < _OUTLINE_NOTHING:
            return max(float(rough[best]), 0.0), 0.0
        row, col = divmod(int(offsets[best]), across)
        rows, cols = np.mgrid[max(row - 1, 0): min(row + 2, height),
                              max(col - 1, 0): min(col + 2, width)]
        exact = fits((rows * across + cols).ravel(), slice(None))
        spot = exact[:, int(exact.mean(axis=0).argmax())]
        parts = [float(part.mean()) for part in np.array_split(spot, _OUTLINE_PARTS)]
        return float(spot.mean()), min(parts)


class TemplateMatcher:
    """
    Compares the calibrated region of each frame with the reference patch,
    and, when that misses, looks for the text's outline and its color a little
    around it and at slightly other sizes.
    On a screen of another shape than the screenshot (21:9 vs 16:9), it also
    looks where games that keep their UI in proportion put the text.
    """

    def __init__(
        self, template: DeathTemplate, threshold: float = TEMPLATE_MATCH_THRESHOLD
    ) -> None:
        self._template = template
        self._threshold = threshold
        self._shifted = threshold + SHIFTED_MATCH_THRESHOLD - TEMPLATE_MATCH_THRESHOLD
        import numpy as np
        height, width = template.patch.shape
        self._half = resize_area(template.patch, max(height // 2, 4), max(width // 2, 4))
        found = mark_mask(template.color) if template.color is not None else None
        outline = _Outline(template.color) if template.color is not None else None
        self._outline = outline if outline is not None and outline.usable else None
        if self._outline is not None:
            self._small_outlines = {
                scale: _Outline(resize_area(
                    template.color, round(height * scale), round(width * scale)))
                for scale in SEARCH_SCALES}
        self._mask = None
        if found is not None:
            mask, self._mark_color = found
            # The mark's inner pixels, so a pixel's shift doesn't miss thin strokes.
            core = mask & ~_grow(~mask, 1)
            self._mask = core if core.sum() >= _MIN_MARK_PIXELS else mask
            # Around the mark (past its blended edge pixels): the scene, which
            # must not share the mark's color.
            self._ring = _grow(mask, 3) & ~_grow(mask, 1)
            self._stands_out = self._contrast(template.color)
            # At the patch's size, to look for the mark around its spot: the
            # share of the mark showing its color, less the share around it.
            on = resize_area(self._mask.astype(np.float32), height, width)
            around = resize_area(self._ring.astype(np.float32), height, width)
            self._mark_kernel = on / on.sum() - around / max(float(around.sum()), 1.0)
            self._half_mark = resize_area(on * 255, *self._half.shape)

    def _spots(self, aspect: float | None) -> list[Region]:
        """Where the text can be on a frame of this shape (width / height)."""
        taught, region = self._template.aspect, self._template.region
        if aspect is None or taught is None or abs(aspect / taught - 1) < 0.02:
            return [region]
        return [region, _fitted(region, taught, aspect)]

    def _search_area(self, region: Region) -> Region:
        """``region`` plus the room the search needs: what's captured."""
        height, width = self._template.patch.shape
        x, y, w, h = region
        grow = SEARCH_MARGIN / width * w + w * (max(SEARCH_SCALES) - 1) / 2
        grow_y = SEARCH_MARGIN / height * h + h * (max(SEARCH_SCALES) - 1) / 2
        left, top = max(x - grow, 0.0), max(y - grow_y, 0.0)
        right, bottom = min(x + w + grow, 1.0), min(y + h + grow_y, 1.0)
        return left, top, right - left, bottom - top

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        frame_h, frame_w = frame.shape[:2]
        best = 0.0
        for region in self._spots(frame_w / frame_h if frame_h else None):
            matched, score = self._match_at(frame, region)
            if matched:
                return True, score
            best = max(best, score)
        return False, best

    def _match_at(self, frame: np.ndarray, region: Region) -> tuple[bool, float]:
        height, width = self._template.patch.shape
        patch = shrink_gray(crop_region(frame, region), height, width)
        if float(patch.std()) < _MIN_PATCH_STD:
            return False, 0.0  # black/loading screen: nothing to compare
        score = normalized_correlation(patch, self._template.patch)
        matched = nothing = False
        if self._outline is not None and score < self._threshold:
            outline, nothing = self._search_outline(frame, region)
            if outline >= self._threshold:
                return True, outline
            score = max(score, outline)
        if not nothing:  # with nothing like its outline there, the shape isn't either
            matched, shape = self._match_shape(frame, region, patch)
            if score >= self._threshold and not self._mark_shows(frame, region):
                # The same view as when it was taught, without the text.
                matched, score, shape = False, 0.0, min(shape, _NOT_IT)
            score = max(score, shape)
        if matched or self._mask is None:
            return matched, score
        # Another scene behind the text changes the shape: look for the text's
        # own pixels, in its own colour.
        mark = self._mark_score(shrink_rgb(crop_region(frame, region), *self._mask.shape))
        if mark >= self._threshold:
            return True, mark
        mark = max(mark, self._search_mark(frame, region))
        return mark >= self._shifted, max(mark, score)

    def _search_outline(self, frame: np.ndarray, region: Region) -> tuple[float, bool]:
        """
        How surely the text's outline is around ``region``, on the threshold's
        scale, and whether nothing there is even remotely like it.
        """
        # A small picture first: quick, and it doesn't mind a slightly other size.
        near, rough = 1.0, 0.0
        for area, _px, _py, out_h, out_w in self._areas(frame, region, (1.0,)):
            ways = _color_ways(shrink_rgb(area, out_h, out_w))
            for scale, outline in self._small_outlines.items():
                score = outline.find(ways)[0]
                if score > rough:
                    near, rough = scale, score
        if rough < _OUTLINE_NOTHING:
            return 0.0, True
        best = 0.0
        sizes = [near * step for step in (1.0, 0.96, 1.04) if near * step <= max(SEARCH_SCALES)]
        for area, _px, _py, out_h, out_w in self._areas(frame, region, sizes):
            score, weakest = self._outline.find(
                _color_ways(shrink_rgb(area, out_h * COLOR_SCALE, out_w * COLOR_SCALE)))
            if weakest < _OUTLINE_PART:
                score = min(score, _NOT_IT)  # part is other text
            best = max(best, score)
            if best >= _OUTLINE_MATCH:
                break
        return min(best / _OUTLINE_MATCH * TEMPLATE_MATCH_THRESHOLD, 1.0), False

    def _match_shape(
        self, frame: np.ndarray, region: Region, patch: np.ndarray
    ) -> tuple[bool, float]:
        score = normalized_correlation(patch, self._template.patch)
        if score < self._threshold:
            shifted = self._search(frame, region)
            if shifted < self._shifted:
                return False, max(score, shifted)
            score = shifted
        ink = self._template.ink  # checked only once the shape matched: no cost otherwise
        if ink is None:
            return True, score
        return _same_ink(ink, _ink_color(crop_region(frame, region))), score

    def _contrast(self, colors: np.ndarray) -> np.ndarray:
        """How the mark's color differs from what's around it."""
        return colors[self._mask].mean(axis=0) - colors[self._ring].mean(axis=0)

    def _mark_shows(self, frame: np.ndarray, region: Region) -> bool:
        """Whether the mark stands out at ``region`` as it was taught (True: can't tell)."""
        if self._mask is None or not self._ring.any():
            return True
        taught = self._stands_out
        live = self._contrast(shrink_rgb(crop_region(frame, region), *self._mask.shape))
        return float(live @ taught) >= _MARK_CONTRAST * float(taught @ taught)

    def _mark_score(self, colors: np.ndarray) -> float:
        """
        How surely the taught mark is there, in [0, 1]: the share of mark pixels
        showing its color, less the share of surrounding pixels showing it too
        (a scene that's all that color is no mark).
        """
        live = colors[self._mask]
        around = colors[self._ring]
        if around.size == 0:
            return 0.0
        # One brightness gain for the whole mark, so a fade-in still matches.
        mark = self._mark_color
        energy = float(mark @ mark)
        gain = min(max(float(live.mean(axis=0) @ mark) / energy, 0.4), 1.3) if energy else 1.0
        hits = float(_near(live, mark * gain).mean())
        return hits * (1.0 - float(_near(around, mark * gain).mean()))

    def _search_mark(self, frame: np.ndarray, region: Region) -> float:
        """Best mark score around ``region`` (0: nowhere its color fits)."""
        import numpy as np
        th, tw = self._template.patch.shape
        mark = self._mark_color
        energy = max(float(mark @ mark), 1.0)
        height, width = self._mask.shape
        best = 0.0
        for area, px, py, out_h, out_w in self._areas(frame, region):
            # Single pixels, not averages: enough to find the spot, and far cheaper.
            rows = np.minimum(((np.arange(out_h) + 0.5) * py).astype(int), area.shape[0] - 1)
            cols = np.minimum(((np.arange(out_w) + 0.5) * px).astype(int), area.shape[1] - 1)
            colors = area[np.ix_(rows, cols)][..., :3].astype(np.float32)
            # Each pixel at its own brightness of the mark's color (a fade-in).
            gain = np.clip(colors @ mark / energy, 0.4, 1.3)[..., None]
            near = _near(colors, mark * gain).astype(np.float32)
            if near.sum() * COLOR_SCALE ** 2 < self._mask.sum() / 2:
                continue  # hardly any of that color here: most frames stop at this
            # Coarse at half size, then exact within two pixels of the best fit.
            half = resize_area(near * 255, out_h // 2, out_w // 2)
            scores = _ncc_map(half, self._half_mark)
            row, col = np.unravel_index(int(scores.argmax()), scores.shape)
            r0, c0 = max(row * 2 - 2, 0), max(col * 2 - 2, 0)
            window = near[r0: r0 + th + 4, c0: c0 + tw + 4]
            fits = np.einsum("ijkl,kl->ij", np.lib.stride_tricks.sliding_window_view(
                window, (th, tw)), self._mark_kernel)
            row, col = np.unravel_index(int(fits.argmax()), fits.shape)
            if float(fits.max()) < self._shifted - 0.25:
                continue  # too far off for the exact score, which costs more
            colors = shrink_rgb(area, out_h * COLOR_SCALE, out_w * COLOR_SCALE)
            top, left = (row + r0) * COLOR_SCALE, (col + c0) * COLOR_SCALE
            for y in range(max(top - 1, 0), min(top + 2, colors.shape[0] - height + 1)):
                for x in range(max(left - 1, 0), min(left + 2, colors.shape[1] - width + 1)):
                    best = max(best, self._mark_score(colors[y: y + height, x: x + width]))
            if best >= self._shifted:
                break
        return best

    def _areas(
        self, frame: np.ndarray, region: Region, scales: Iterable[float] = SEARCH_SCALES
    ) -> Iterator[tuple[np.ndarray, float, float, int, int]]:
        """
        Where to look around ``region``, per size: the pixels, how many of them make
        one template pixel (across, down), and the area's (height, width) in those.
        """
        frame_h, frame_w = frame.shape[:2]
        x, y, w, h = region
        th, tw = self._template.patch.shape
        for scale in scales:
            # Frame pixels per template pixel, at this size.
            px = w * scale * frame_w / tw
            py = h * scale * frame_h / th
            if px <= 0 or py <= 0:
                continue
            center_x, center_y = (x + w / 2) * frame_w, (y + h / 2) * frame_h
            half_w = (tw / 2 + SEARCH_MARGIN) * px
            half_h = (th / 2 + SEARCH_MARGIN) * py
            left = max(int(round(center_x - half_w)), 0)
            top = max(int(round(center_y - half_h)), 0)
            right = min(int(round(center_x + half_w)), frame_w)
            bottom = min(int(round(center_y + half_h)), frame_h)
            out_w, out_h = round((right - left) / px), round((bottom - top) / py)
            if out_w < tw or out_h < th:
                continue
            yield frame[top:bottom, left:right], px, py, out_h, out_w

    def _search(self, frame: np.ndarray, region: Region) -> float:
        """Best score around ``region``: coarse at half size, then exact where it peaks."""
        import numpy as np
        th, tw = self._template.patch.shape
        best = 0.0
        for area, _px, _py, out_h, out_w in self._areas(frame, region):
            # Coarse: half-size template every half-size pixel (2 template pixels).
            coarse = shrink_gray(area, max(out_h // 2, 1), max(out_w // 2, 1))
            scores = _ncc_map(coarse, self._half)
            if scores.size == 0:
                continue
            if float(scores.max()) < self._shifted - 0.1:
                best = max(best, float(scores.max()))
                continue
            row, col = np.unravel_index(int(scores.argmax()), scores.shape)
            # Exact: full-size template within a pixel or two of the peak.
            fine = shrink_gray(area, out_h, out_w)
            r0, c0 = max(row * 2 - 2, 0), max(col * 2 - 2, 0)
            window = fine[r0: r0 + th + 4, c0: c0 + tw + 4]
            exact = _ncc_map(window, self._template.patch)
            if exact.size:
                best = max(best, float(exact.max()))
            if best >= self._shifted:
                break
        return best

    def regions(self, aspect: float | None = None) -> list[Region]:
        return [self._search_area(region) for region in self._spots(aspect)]


# ----------------------------------------------------------------
# Souls preset — red death text in the middle of the screen
# ----------------------------------------------------------------
class SoulsPresetMatcher:
    """
    Heuristic for FromSoftware death screens ("YOU DIED", Sekiro's 死).

    Looks for saturated red pixels concentrated in the central band of the
    screen while the top and bottom edges stay free of red. Requiring the
    edges to be clean keeps red-tinted areas (e.g. Caelid's sky) from
    triggering it.
    """

    # Central band that must contain the red text.
    _BAND: Region = (0.20, 0.30, 0.60, 0.40)
    # Top and bottom strips that must stay (mostly) red-free.
    _EDGES: tuple[Region, Region] = ((0.20, 0.0, 0.60, 0.15), (0.20, 0.85, 0.60, 0.15))
    _MIN_BAND_RED: float = 0.02
    _MAX_EDGE_RED: float = 0.02
    _BAND_TO_EDGE_RATIO: float = 4.0

    @staticmethod
    def _red_fraction(pixels: np.ndarray) -> float:
        import numpy as np
        rgb = pixels[::2, ::2, :3].astype(np.int16)  # half-res is plenty here
        red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        mask = (red >= 90) & (red * 10 >= green * 18) & (red * 10 >= blue * 18)
        return float(mask.mean()) if mask.size else 0.0

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        band = self._red_fraction(crop_region(frame, self._BAND))
        edge = max(self._red_fraction(crop_region(frame, r)) for r in self._EDGES)
        matched = (
            band >= self._MIN_BAND_RED
            and edge <= self._MAX_EDGE_RED
            and band >= edge * self._BAND_TO_EDGE_RATIO
        )
        return matched, band

    def regions(self, aspect: float | None = None) -> list[Region]:
        return [self._BAND, *self._EDGES]


# ----------------------------------------------------------------
# Health bar — for games without a death screen
# ----------------------------------------------------------------
# Max per-channel difference for a pixel to count as the bar's color.
_BAR_COLOR_TOLERANCE: int = 48
# The bar must fill at least this share of the selected box at full health.
_MIN_BAR_COVERAGE: float = 0.25


def color_mask(pixels: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    """Which of ``pixels`` (``(H, W, 3)`` RGB) are within tolerance of ``color``."""
    import numpy as np
    diff = np.abs(pixels[..., :3].astype(np.int16) - np.array(color, dtype=np.int16))
    return _channel_max(diff) <= _BAR_COLOR_TOLERANCE


def color_fraction(pixels: np.ndarray, color: tuple[int, int, int]) -> float:
    """Share of ``pixels`` (``(H, W, 3)`` RGB) within tolerance of ``color``."""
    if pixels.size == 0:
        return 0.0
    return float(color_mask(pixels, color).mean())


@dataclass(slots=True)
class HealthBar:
    """A calibrated health bar: where it is, its fill color, and how full it looked."""

    region: Region
    color: tuple[int, int, int]
    full_fraction: float  # share of the region in the bar color at full health

    @classmethod
    def from_frame(cls, frame: np.ndarray, region: Region) -> HealthBar:
        """
        Learn the bar from a screenshot taken at full health.

        The fill color is the median of the region's most colorful, brightest
        pixels, which picks the bar over its dark background or frame.

        Raises:
            ValueError: If the box doesn't contain a clear bar.
        """
        import numpy as np
        crop = crop_region(frame, region)[..., :3].astype(np.int16)
        pixels = crop.reshape(-1, 3)
        salience = (pixels.max(axis=1) - pixels.min(axis=1)) + pixels.max(axis=1) // 2
        strong = pixels[salience >= np.percentile(salience, 60)]
        color = (int(v) for v in np.median(strong, axis=0))
        r, g, b = color
        if max(r, g, b) < 60:
            raise ValueError("The selected area is too dark. Box the health bar itself.")
        full = color_fraction(crop, (r, g, b))
        if full < _MIN_BAR_COVERAGE:
            raise ValueError(
                "Couldn't find a clear bar there. Box only the health bar, at full health."
            )
        return cls(region=region, color=(r, g, b), full_fraction=full)

    def fill(self, frame: np.ndarray) -> float:
        """How full the bar is in ``frame``, from 0.0 to 1.0."""
        current = color_fraction(crop_region(frame, self.region), self.color)
        return min(current / self.full_fraction, 1.0) if self.full_fraction > 0 else 0.0

    def to_options(self) -> dict[str, object]:
        """Serialize for the game's detection options."""
        return {
            "health_region": [round(v, 6) for v in self.region],
            "health_color": list(self.color),
            "health_full": round(self.full_fraction, 6),
        }

    @classmethod
    def from_options(cls, options: Mapping[str, object]) -> HealthBar | None:
        """Inverse of :meth:`to_options`; None if no bar is saved (or it's corrupt)."""
        try:
            x, y, w, h = (float(v) for v in options["health_region"])  # type: ignore[union-attr]
            r, g, b = (int(v) for v in options["health_color"])  # type: ignore[union-attr]
            full = float(options["health_full"])  # type: ignore[arg-type]
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        # NaN fails every comparison, so it's refused too.
        if (not all(0.0 <= v <= 1.0 for v in (x, y, w, h)) or w <= 0 or h <= 0
                or not all(0 <= c <= 255 for c in (r, g, b)) or not 0.0 < full <= 1.0):
            return None
        return cls(region=(x, y, w, h), color=(r, g, b), full_fraction=full)


def _alike(pixels: np.ndarray, color: np.ndarray, tolerance: int) -> float:
    """Share of ``pixels`` within ``tolerance`` of ``color`` (one color, or one per pixel)."""
    import numpy as np
    return float((_channel_max(np.abs(pixels - color)) <= tolerance).mean()) if len(pixels) else 0.0


class HealthBarMatcher:
    """
    Reports a death while the health bar is empty, not merely out of sight.

    Menus, maps and cutscenes hide the bar too, so losing its color isn't enough:

    * While health goes down the matcher learns what the bar's empty part looks
      like. A solid one must then show along the whole bar; that proves a death
      from any health, one-hit kills too.
    * If the bar was never seen partly empty, an even, dark box that stands out
      from what's around it is the empty bar.
    * A see-through bar leaves only the scene, and a black screen nothing: those
      count only when health was very low (and, see-through, the scene didn't jump).

    A bar that changes color (green to red, a white flash) is still a bar. Unlike
    the other matchers this one is stateful: use one instance per watch session.
    """

    EMPTY_FILL: float = 0.03  # at or below this the bar counts as empty
    VERY_LOW_FILL: float = 0.35  # enough when the picture can't prove the bar is empty
    MEMORY_FRAMES: int = 25  # how long (frames) an empty bar stays a death candidate
    # Empty for this many frames (1 s) makes a death, so a low-health bar
    # that blinks doesn't count.
    REQUIRED_FRAMES: int = 5
    SAME_TOLERANCE: int = 25  # per channel: the bar's empty part looks the same
    SAME_SHARE: float = 0.8  # ... for at least this share of its pixels

    def __init__(self, bar: HealthBar) -> None:
        import numpy as np
        self._bar = bar
        self._color = np.array(bar.color, dtype=np.int16)
        self._forget()

    def _forget(self) -> None:
        self._live = self._color  # the bar's color now: some change as health drops
        self._last_fill: float | None = None
        self._frames_empty = 0
        self._last_full: np.ndarray | None = None  # which pixels were the bar, last time
        self._last_box: np.ndarray | None = None
        self._last_outside: np.ndarray | None = None
        self._jumped = False  # the scene changed as the bar went away
        self._area: np.ndarray | None = None  # the bar's pixels at the fullest seen
        self._area_fill = 0.0
        self._empty: np.ndarray | None = None  # the box where the bar was empty ...
        self._empty_known: np.ndarray | None = None  # ... and for which pixels that's known
        self._steady = self._changing = 0  # looks where the empty part stayed / changed

    def _box(self, frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The bar's box, and the pixels just above and below it."""
        import numpy as np
        x, y, w, h = self._bar.region
        above = crop_region(frame, (x, max(y - h, 0.0), w, min(h, y)))
        below = crop_region(frame, (x, min(y + h, 1.0), w, h))
        outside = np.concatenate([above[..., :3].reshape(-1, 3), below[..., :3].reshape(-1, 3)])
        box = crop_region(frame, self._bar.region)[..., :3]
        return box.astype(np.int16), outside.astype(np.int16)

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        box, outside = self._box(frame)
        if self._last_full is not None and self._last_full.shape != box.shape[:2]:
            self._forget()  # the window was resized
        full = color_mask(box, self._bar.color)
        if self._live is not self._color:
            full |= _channel_max(abs(box - self._live)) <= _BAR_COLOR_TOLERANCE
        fill = self._fill(full)
        if fill <= self.EMPTY_FILL:
            other = self._other_color(box)
            if other is not None:
                self._live = other
                full = _channel_max(abs(box - other)) <= _BAR_COLOR_TOLERANCE
                fill = self._fill(full)
        if fill > self.EMPTY_FILL:
            self._learn(box, full, fill)
            self._last_fill, self._last_full = fill, full
            self._last_box, self._last_outside = box, outside
            self._frames_empty = 0
            return False, fill
        self._frames_empty += 1
        if self._frames_empty == 1:
            self._jumped = self._last_outside is None or (
                _alike(outside, self._last_outside, 40) < 0.5)
        return self._frames_empty <= self.MEMORY_FRAMES and self._emptied(box, outside), fill

    def _fill(self, full: np.ndarray) -> float:
        share = float(full.mean()) if full.size else 0.0
        return min(share / self._bar.full_fraction, 1.0) if self._bar.full_fraction > 0 else 0.0

    def _other_color(self, box: np.ndarray) -> np.ndarray | None:
        """The bar's new color, if it's still there in another one (yellow, a white flash)."""
        import numpy as np
        if self._last_full is None:
            return None
        pixels = box[self._last_full]
        color = np.median(pixels, axis=0).astype(np.int16)
        if (color.max() < 0.6 * self._color.max()
                or _alike(pixels, color, 40) < self.SAME_SHARE
                or (self._empty is not None
                    and _alike(color[None], self._empty_color(), 40) > 0)):
            return None
        return color

    def _empty_color(self) -> np.ndarray:
        import numpy as np
        return np.median(self._empty[self._empty_known], axis=0)

    def _learn(self, box: np.ndarray, full: np.ndarray, fill: float) -> None:
        """What the bar looks like now: its color, its pixels, and its empty part."""
        import numpy as np
        live = np.median(box[full], axis=0).astype(np.int16)
        if live.max() >= 0.6 * self._color.max():  # not a bar fading to black
            self._live = live
        if self._area is None or fill >= self._area_fill:
            self._area, self._area_fill = full, fill
        gone = self._area & ~full
        if gone.sum() < 0.05 * self._area.sum():
            return
        if self._empty is None:
            self._empty, self._empty_known = box.copy(), gone
            return
        # Compared to when each pixel first emptied, so a scene that slowly moves
        # behind a see-through bar shows up too.
        again = gone & self._empty_known
        if again.sum() >= 8:
            if _alike(box[again], self._empty[again], self.SAME_TOLERANCE) >= 0.7:
                self._steady += 1
                gone &= ~again
            else:
                self._changing += 1
        self._empty[gone] = box[gone]
        self._empty_known = self._empty_known | gone

    def _emptied(self, box: np.ndarray, outside: np.ndarray) -> bool:
        """The bar ran out (rather than being hidden, covered or dimmed by a menu)."""
        import numpy as np
        if self._last_fill is None:
            return False  # never seen
        very_low = self._last_fill <= self.VERY_LOW_FILL
        pixels = box[self._area]
        if max(np.percentile(outside, 95), np.percentile(pixels, 95)) < 16:
            return very_low  # a black screen: a death fading out, or a load
        # Where the bar was: still its color, only darker (a dimming overlay)?
        old = box[self._last_full].astype(np.float32)
        color = self._live.astype(np.float32)
        lengths = np.linalg.norm(old, axis=1) * float(np.linalg.norm(color))
        with np.errstate(divide="ignore", invalid="ignore"):
            alike = (old @ color) / lengths > 0.98
        if np.ptp(color) > 60 and float((alike & (old.max(axis=1) >= 24)).mean()) > 0.5:
            return False
        if self._empty is None:  # never seen partly empty
            middle = np.median(pixels, axis=0)
            return (middle.max() < 0.6 * self._color.max()
                    and _alike(pixels, middle, 20) >= self.SAME_SHARE
                    and _alike(outside, middle, 20) < 0.4)
        even = _alike(self._empty[self._empty_known], self._empty_color(), 20)
        if self._changing * 4 > self._steady or even < self.SAME_SHARE:  # a see-through bar
            empty = self._area & ~self._last_full  # already empty: it must still look alike
            return (very_low and not self._jumped
                    and _alike(box[empty], self._last_box[empty], 40) >= 0.6)
        look = np.where(self._empty_known[..., None], self._empty, self._empty_color())
        if _alike(pixels, look[self._area], self.SAME_TOLERANCE) < self.SAME_SHARE:
            return False
        # The same color all around proves nothing (a dark scene, no bar).
        return very_low or _alike(outside, self._empty_color(), self.SAME_TOLERANCE) < 0.6

    def regions(self, aspect: float | None = None) -> list[Region]:
        x, y, w, h = self._bar.region
        top = max(y - h, 0.0)
        return [(x, top, w, min(y + 2 * h, 1.0) - top)]


def _template_matchers(
    templates: Iterable[tuple[str, bytes]], threshold: float
) -> list[Matcher]:
    """Matchers for the stored screens; a damaged one is skipped, not fatal."""
    matchers: list[Matcher] = []
    for region, patch in templates:
        try:
            matchers.append(TemplateMatcher(DeathTemplate.from_storage(region, bytes(patch)),
                                            threshold))
        except (TypeError, ValueError, OverflowError, struct.error):
            logger.warning("Skipped a damaged saved screen")
    return matchers


def build_screen_matcher(templates: Iterable[tuple[str, bytes]]) -> Matcher | None:
    """Any of several saved screens (e.g. boss victory screens), or None."""
    matchers = _template_matchers(templates, TEMPLATE_MATCH_THRESHOLD)
    if not matchers:
        return None
    return matchers[0] if len(matchers) == 1 else AnyMatcher(matchers)


class AnyMatcher:
    """Matches when any of several matchers does (e.g. multiple death screens)."""

    def __init__(self, matchers: list[Matcher]) -> None:
        self._matchers = matchers

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        best = 0.0
        for matcher in self._matchers:
            matched, score = matcher.match(frame)
            if matched:
                return True, score
            best = max(best, score)
        return False, best

    def regions(self, aspect: float | None = None) -> list[Region]:
        return [region for matcher in self._matchers for region in matcher.regions(aspect)]


OPTION_MATCH_THRESHOLD = "match_threshold"  # per game: how alike a death screen must be


def match_threshold(options: Mapping[str, object]) -> float:
    """The game's chosen threshold (0.60-0.95), or the default."""
    try:
        value = float(options.get(OPTION_MATCH_THRESHOLD, TEMPLATE_MATCH_THRESHOLD))
    except (TypeError, ValueError):
        return TEMPLATE_MATCH_THRESHOLD
    return min(max(value, 0.60), 0.95)


def build_matcher(
    mode: str,
    templates: Iterable[tuple[str, bytes]],
    options: Mapping[str, object] | None = None,
) -> Matcher | None:
    """
    Build the matcher for a game's detection mode, death screens and options.

    ``templates`` are stored ``(region_json, patch_bytes)`` pairs. In Souls and
    health-bar mode they supplement the main check (covering anything it
    misses). Returns None when detection is off or there is nothing to match yet.
    """
    if mode not in (DETECTION_MODE_TEMPLATE, DETECTION_MODE_SOULS, DETECTION_MODE_HEALTH):
        return None
    matchers: list[Matcher] = []
    if mode == DETECTION_MODE_HEALTH:
        bar = HealthBar.from_options(options or {})
        if bar is not None:
            # First, so AnyMatcher feeds it every frame and its state stays current.
            matchers.append(HealthBarMatcher(bar))
    threshold = match_threshold(options or {})
    matchers += _template_matchers(templates, threshold)
    if mode == DETECTION_MODE_SOULS:
        matchers.append(SoulsPresetMatcher())
    if not matchers:
        return None
    return matchers[0] if len(matchers) == 1 else AnyMatcher(matchers)


# ----------------------------------------------------------------
# Debouncing
# ----------------------------------------------------------------
class DeathDebouncer:
    """
    Converts per-frame match results into single death events.

    A death fires once the death screen has been visible for
    ``required_frames`` consecutive frames. It then latches until the
    screen has been gone as many frames (one odd frame on a long "Continue?"
    screen isn't the screen going away), and a cooldown blocks re-triggering
    on fade flicker, so each death screen counts exactly once. One look that
    came ``close`` doesn't break the row: a flash or an effect passing over the
    text dims it for a moment.
    """

    def __init__(self, required_frames: int = 3, cooldown_seconds: float = 8.0) -> None:
        self.required_frames = required_frames
        self.cooldown_seconds = cooldown_seconds
        self._streak = 0
        self._forgiven = False  # this row already had its one close look
        self._misses = 0
        self._latched = False
        self._last_fired: float | None = None

    def reset(self) -> None:
        """Forget all state (e.g. when switching games)."""
        self._streak = 0
        self._forgiven = False
        self._misses = 0
        self._latched = False
        self._last_fired = None

    def update(self, matched: bool, now: float, close: bool = False) -> bool:
        """
        Feed one frame's result; return True exactly when a death should be counted.
        ``close``: it didn't match, but nearly did.
        """
        if not matched:
            if close and self._streak and not self._forgiven:
                self._forgiven = True
                return False
            self._streak = 0
            self._forgiven = False
            self._misses += 1
            if self._misses >= self.required_frames:
                self._latched = False
            return False
        self._misses = 0
        self._streak += 1
        if self._latched or self._streak < self.required_frames:
            return False
        if self._last_fired is not None and now - self._last_fired < self.cooldown_seconds:
            return False
        self._latched = True
        self._last_fired = now
        return True


class NearMissLog:
    """
    Spots a death screen that came close to matching but never did.

    The score climbing to within ``margin`` of the threshold and falling away
    without a match is one near miss: :meth:`update` then returns its best
    score once, for the log, so a missed death shows how close it came.
    """

    def __init__(self, threshold: float, margin: float = 0.20) -> None:
        self.threshold = threshold
        self._floor = threshold - margin
        self._best = 0.0
        self._counted = False
        self._pictured = 0.0
        self.closer = False  # the last frame is clearly the closest yet: worth a picture

    def update(self, matched: bool, score: float) -> float | None:
        """Feed one frame's result; return the best score when a near miss ends."""
        self.closer = False
        if matched:
            self._counted = True  # this screen counted: its fade-out is no miss
            return None
        if score >= self._floor:
            self._best = max(self._best, score)
            if not self._counted and score >= self._pictured + 0.02:
                self._pictured, self.closer = score, True
            return None
        self._pictured = 0.0
        best = None if self._counted or self._best == 0.0 else self._best
        self._best, self._counted = 0.0, False
        return best
