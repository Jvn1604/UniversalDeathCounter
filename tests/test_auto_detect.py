"""Unit tests for automatic death detection: matchers, debouncing, and
per-game detection config storage."""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.database import Database  # noqa: E402
from src.detection.game_window import exe_display_name  # noqa: E402
from src.detection.matchers import (  # noqa: E402
    AnyMatcher,
    DeathDebouncer,
    DeathTemplate,
    HealthBar,
    SoulsPresetMatcher,
    TemplateMatcher,
    build_matcher,
    pixel_boxes,
    resize_area,
)
from src.utils.constants import (  # noqa: E402
    DETECTION_MODE_OFF,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
)

TEXT_REGION = (0.30, 0.45, 0.40, 0.10)


@pytest.fixture()
def db(tmp_path) -> Database:
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def _gameplay_frame(seed: int, height: int = 360, width: int = 640) -> np.ndarray:
    """A busy, random 'gameplay' frame in muted (non-red) colors."""
    rng = np.random.default_rng(seed)
    gray = rng.integers(30, 160, size=(height // 8, width // 8), dtype=np.uint8)
    gray = np.kron(gray, np.ones((8, 8), dtype=np.uint8))
    return np.stack([gray, gray, gray], axis=-1)


def _draw_death_text(frame: np.ndarray, color=(170, 25, 25)) -> np.ndarray:
    """Paint a fake 'YOU DIED': a dark band with blocky glyphs in the centre."""
    out = frame.copy()
    height, width = out.shape[:2]
    out[int(height * 0.42) : int(height * 0.58), :] //= 4  # dark banner
    top, bottom = int(height * 0.46), int(height * 0.54)
    for i in range(8):  # eight glyphs with gaps between them
        left = int(width * (0.32 + i * 0.045))
        out[top:bottom, left : left + int(width * 0.03)] = color
    return out


# ----------------------------------------------------------------
# Image helpers
# ----------------------------------------------------------------
def test_resize_area_averages_blocks() -> None:
    image = np.array([[0, 0, 100, 100], [0, 0, 100, 100]], dtype=np.float32)
    assert resize_area(image, 1, 2).tolist() == [[0.0, 100.0]]


# ----------------------------------------------------------------
# Template matcher (any game)
# ----------------------------------------------------------------
def test_template_matches_same_death_screen_over_different_backgrounds() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    matcher = TemplateMatcher(template)

    matched, score = matcher.match(_draw_death_text(_gameplay_frame(2)))
    assert matched, score


def test_template_matches_dimmer_fade_in() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    faded = (_draw_death_text(_gameplay_frame(3)).astype(np.float32) * 0.5).astype(np.uint8)
    assert TemplateMatcher(template).match(faded)[0]


def test_template_rejects_plain_gameplay() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    matcher = TemplateMatcher(template)
    for seed in range(10, 20):
        assert not matcher.match(_gameplay_frame(seed))[0]


def test_template_rejects_black_loading_screen() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    black = np.zeros((360, 640, 3), dtype=np.uint8)
    assert TemplateMatcher(template).match(black) == (False, 0.0)


def test_template_works_at_a_different_resolution() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    big = _draw_death_text(_gameplay_frame(4, height=720, width=1280))
    assert TemplateMatcher(template).match(big)[0]


def test_calibrating_a_flat_area_is_rejected() -> None:
    flat = np.full((360, 640, 3), 40, dtype=np.uint8)
    with pytest.raises(ValueError):
        DeathTemplate.from_frame(flat, TEXT_REGION)


def test_template_storage_round_trip() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    restored = DeathTemplate.from_storage(template.region_json(), template.patch_bytes())
    assert restored.region == pytest.approx(template.region)
    assert np.abs(restored.patch - template.patch).max() <= 0.5
    assert np.abs(restored.color - template.color).max() <= 0.5
    assert restored.ink == pytest.approx(template.ink, abs=0.01)


def _colorful_scene(seed: int, height: int = 360, width: int = 640) -> np.ndarray:
    """Bright, many-colored blocks and stripes: a scene nothing like the last one."""
    rng = np.random.default_rng(seed)
    cells = rng.integers(0, 256, size=(height // 16 + 1, width // 16 + 1, 3)).astype(np.float32)
    blocks = np.kron(cells, np.ones((16, 16, 1)))[:height, :width]
    stripes = np.sin(np.arange(width) / rng.uniform(20, 90))[None, :, None] * 60
    return np.clip(blocks * 0.7 + stripes, 0, 255).astype(np.uint8)


def _thin_mark(frame: np.ndarray, color=(200, 30, 30)) -> np.ndarray:
    """Outlined red letters drawn straight on the scene (no dark band behind them)."""
    out = frame.copy()
    height, width = out.shape[:2]
    stroke = max(3, width * 3 // 640)
    top, bottom = int(height * 0.45), int(height * 0.55)
    for i in range(7):
        left = int(width * (0.33 + i * 0.05))
        right = left + int(width * 0.03)
        for rows, cols in ((slice(top, bottom), slice(left, left + stroke)),
                           (slice(top, bottom), slice(right - stroke, right)),
                           (slice(top, top + stroke), slice(left, right)),
                           (slice(bottom - stroke, bottom), slice(left, right))):
            out[rows, cols] = color
    return out


MARK_REGION = (0.30, 0.40, 0.40, 0.20)


def test_mark_matches_over_any_background() -> None:
    template = DeathTemplate.from_frame(_thin_mark(_colorful_scene(1)), MARK_REGION)
    matcher = TemplateMatcher(template)
    for seed in range(100, 120):
        assert matcher.match(_thin_mark(_colorful_scene(seed)))[0], seed
    faded = (_thin_mark(_colorful_scene(5)).astype(np.float32) * 0.6).astype(np.uint8)
    assert matcher.match(faded)[0]
    assert matcher.match(_thin_mark(_colorful_scene(6, 1080, 1920)))[0]


def test_mark_rejects_scenes_without_it() -> None:
    template = DeathTemplate.from_frame(_thin_mark(_colorful_scene(1)), MARK_REGION)
    matcher = TemplateMatcher(template)
    for seed in range(200, 230):
        scene = _colorful_scene(seed)
        assert not matcher.match(scene)[0], seed
        red = scene.copy()
        red[..., 0] = np.clip(red[..., 0].astype(int) + 120, 0, 255)  # a red-lit scene
        assert not matcher.match(red)[0], seed
        assert not matcher.match(_thin_mark(scene, color=(40, 200, 40)))[0], seed


def test_screen_taught_without_colors_still_loads_and_matches() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    height, width = template.patch.shape
    old_bytes = template.patch_bytes()[: 4 + height * width]  # gray only, as stored before
    restored = DeathTemplate.from_storage(template.region_json(), old_bytes)
    assert restored.color is None
    assert TemplateMatcher(restored).match(_draw_death_text(_gameplay_frame(2)))[0]


def test_template_counts_only_the_taught_text_colour() -> None:
    """Sekiro: the same 死 is white while you can resurrect, red on a real death."""
    red = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    stored = DeathTemplate.from_storage(red.region_json(), red.patch_bytes())
    white_screen = _draw_death_text(_gameplay_frame(2), color=(225, 225, 225))
    faded_red = (_draw_death_text(_gameplay_frame(3)).astype(np.float32) * 0.4).astype(np.uint8)
    for template in (red, stored):
        matcher = TemplateMatcher(template)
        assert not matcher.match(white_screen)[0]  # resurrect: not counted
        assert matcher.match(_draw_death_text(_gameplay_frame(2)))[0]
        assert matcher.match(faded_red)[0]  # fading in still counts


@pytest.mark.parametrize("cut", [b"", b"\x01\x00", "tail"])
def test_bytes_that_arent_a_stored_screen_are_refused(cut) -> None:
    good = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    data = good.patch_bytes() + b"\x00\x00" if cut == "tail" else cut  # 2 extra: no colour
    with pytest.raises(ValueError):
        DeathTemplate.from_storage(good.region_json(), data)


@pytest.mark.parametrize("height, width", [(0, 0), (1, 1), (8, 6), (200, 96)])
def test_screen_sizes_the_app_never_makes_are_refused(height, width) -> None:
    data = struct.pack("<HH", height, width) + bytes(height * width)
    with pytest.raises(ValueError):
        DeathTemplate.from_storage(json.dumps(list(TEXT_REGION)), data)


def test_a_damaged_saved_screen_is_skipped_not_fatal() -> None:
    good = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    damaged = (json.dumps(list(TEXT_REGION)), struct.pack("<HH", 0, 0))
    matcher = build_matcher(DETECTION_MODE_TEMPLATE,
                            [damaged, (good.region_json(), good.patch_bytes())])
    assert matcher is not None and matcher.match(_draw_death_text(_gameplay_frame(2)))[0]
    assert build_matcher(DETECTION_MODE_TEMPLATE, [damaged]) is None
    huge = (json.dumps([10**400, 0.1, 0.1, 0.1]), good.patch_bytes())
    assert build_matcher(DETECTION_MODE_TEMPLATE, [huge]) is None


@pytest.mark.parametrize("options", [
    {"health_region": [float("nan"), 0, 0.1, 0.1]},
    {"health_region": [float("inf"), 0, 0.1, 0.1]},
    {"health_region": [0, 0, 0, 0.1]},
    {"health_color": [99999, 0, 0]},
    {"health_full": 0},
])
def test_a_broken_health_bar_setting_is_ignored(options) -> None:
    good = {"health_region": [0.1, 0.9, 0.3, 0.02], "health_color": [200, 30, 30],
            "health_full": 0.9}
    assert HealthBar.from_options(good) is not None
    assert HealthBar.from_options({**good, **options}) is None


def test_a_tight_selection_still_keeps_the_text_colour() -> None:
    """Bold text filling most of the selected box: the colour check stays on."""
    def screen(color) -> np.ndarray:
        frame = np.full((360, 640, 3), 15, dtype=np.uint8)
        box = (slice(162, 198), slice(192, 448))  # TEXT_REGION
        frame[box] = color
        frame[box][:, ::10] = 15  # thin gaps between bold strokes: ~90% text
        return frame

    template = DeathTemplate.from_frame(screen((200, 25, 25)), TEXT_REGION)
    assert template.ink is not None
    matcher = TemplateMatcher(template)
    assert matcher.match(screen((200, 25, 25)))[0]
    assert not matcher.match(screen((225, 225, 225)))[0]


def test_text_found_off_the_saved_spot_is_colour_checked_too() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    matcher = TemplateMatcher(template)
    shift = lambda frame: np.roll(frame, 20, axis=1)  # noqa: E731
    assert matcher.match(shift(_draw_death_text(_gameplay_frame(2))))[0]
    assert not matcher.match(shift(_draw_death_text(_gameplay_frame(2), color=(225, 225, 225))))[0]


@pytest.mark.parametrize("frame", [
    np.zeros((1, 1, 3), dtype=np.uint8),
    np.zeros((2, 2, 4), dtype=np.uint8),
    np.full((360, 640, 4), 200, dtype=np.uint8),
])
def test_odd_frames_never_raise(frame) -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    assert not TemplateMatcher(template).match(frame)[0]


def _centred_text(width: int, height: int, color=(170, 25, 25), seed: int = 1) -> np.ndarray:
    """
    Death text as games draw it on any screen shape: designed for 1280x720, kept in
    proportion, scaled to fit and centred (wider screens: same height, narrower: same width).
    """
    frame = _gameplay_frame(seed, height, width)
    scale = min(width / 1280, height / 720)

    def x(v):
        return round(width / 2 + (v - 640) * scale)

    def y(v):
        return round(height / 2 + (v - 360) * scale)

    frame[y(310):y(410), :] //= 4  # dark banner, full width
    for i in range(8):
        frame[y(335):y(385), x(400 + i * 62):x(400 + i * 62 + 40)] = color
    return frame


_CENTRED_REGION = (380 / 1280, 320 / 720, 520 / 1280, 80 / 720)


@pytest.mark.parametrize("size", [(2560, 1080), (3440, 1440), (960, 720), (1280, 800),
                                  (1920, 1080)])
def test_a_screenshot_from_another_screen_shape_still_counts(size) -> None:
    """Taught on a 16:9 screenshot, played on 21:9, 4:3, 16:10 (and 16:9 at another size)."""
    template = DeathTemplate.from_frame(_centred_text(1280, 720), _CENTRED_REGION)
    matcher = TemplateMatcher(template)
    width, height = size
    assert matcher.match(_centred_text(width, height, seed=2))[0]
    assert not matcher.match(_centred_text(width, height, color=(225, 225, 225), seed=2))[0]
    assert not matcher.match(_gameplay_frame(3, height, width))[0]


def test_the_watcher_captures_where_another_screen_shape_puts_the_text() -> None:
    template = DeathTemplate.from_frame(_centred_text(1280, 720), _CENTRED_REGION)
    stored = DeathTemplate.from_storage(template.region_json(), template.patch_bytes())
    assert stored.aspect == pytest.approx(16 / 9, abs=0.001)
    matcher = TemplateMatcher(stored)
    assert matcher.regions() == matcher.regions(16 / 9)  # same shape: nothing extra
    frame = _centred_text(2560, 1080, seed=2)
    boxes = pixel_boxes(matcher.regions(2560 / 1080), 2560, 1080)
    captured = np.zeros_like(frame)
    for left, top, right, bottom in boxes:
        captured[top:bottom, left:right] = frame[top:bottom, left:right]
    assert matcher.match(captured)[0]  # what the watcher grabs is enough


def test_a_template_taught_before_colours_were_kept_still_matches() -> None:
    red = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    old = DeathTemplate.from_storage(red.region_json(), red.patch_bytes()[:4 + red.patch.size])
    assert old.ink is None
    white = _draw_death_text(_gameplay_frame(2), color=(225, 225, 225))
    assert TemplateMatcher(old).match(white)[0]  # shape only, as before


# ----------------------------------------------------------------
# Souls preset
# ----------------------------------------------------------------
def test_souls_preset_detects_red_death_text() -> None:
    assert SoulsPresetMatcher().match(_draw_death_text(_gameplay_frame(5)))[0]


def test_souls_preset_ignores_normal_gameplay() -> None:
    assert not SoulsPresetMatcher().match(_gameplay_frame(6))[0]


def test_souls_preset_ignores_red_tinted_scenes() -> None:
    # e.g. Caelid: red everywhere, including the top/bottom of the screen.
    frame = _gameplay_frame(7)
    frame[..., 0] = np.maximum(frame[..., 0], 180)
    frame[..., 1] //= 3
    frame[..., 2] //= 3
    assert not SoulsPresetMatcher().match(frame)[0]


def test_souls_preset_ignores_white_text() -> None:
    frame = _draw_death_text(_gameplay_frame(8), color=(230, 230, 230))
    assert not SoulsPresetMatcher().match(frame)[0]


# ----------------------------------------------------------------
# Debouncer
# ----------------------------------------------------------------
def test_debouncer_needs_consecutive_frames() -> None:
    debouncer = DeathDebouncer(required_frames=3, cooldown_seconds=8)
    results = [debouncer.update(m, t) for t, m in enumerate([True, True, False, True, True])]
    assert not any(results)
    assert debouncer.update(True, 5.0)


def test_debouncer_counts_a_long_death_screen_once() -> None:
    debouncer = DeathDebouncer(required_frames=2, cooldown_seconds=1)
    fired = [debouncer.update(True, t * 0.2) for t in range(50)]
    assert fired.count(True) == 1


def test_one_odd_frame_on_a_long_death_screen_does_not_count_twice() -> None:
    """A 12 s "Continue?" screen at 5 fps with one frame that didn't match."""
    debouncer = DeathDebouncer(required_frames=3, cooldown_seconds=8)
    fired = [debouncer.update(i != 10, i * 0.2) for i in range(60)]
    assert fired.count(True) == 1


def test_debouncer_counts_back_to_back_deaths_after_cooldown() -> None:
    debouncer = DeathDebouncer(required_frames=1, cooldown_seconds=8)
    assert debouncer.update(True, 0.0)
    debouncer.update(False, 1.0)
    assert not debouncer.update(True, 2.0)  # within cooldown: flicker, ignored
    debouncer.update(False, 3.0)
    assert debouncer.update(True, 10.0)


# ----------------------------------------------------------------
# build_matcher + multiple death screens
# ----------------------------------------------------------------
def _stored(template: DeathTemplate) -> tuple[str, bytes]:
    return template.region_json(), template.patch_bytes()


def test_build_matcher_by_mode() -> None:
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    assert build_matcher(DETECTION_MODE_OFF, [_stored(template)]) is None
    assert build_matcher(DETECTION_MODE_TEMPLATE, []) is None  # nothing saved yet
    assert isinstance(build_matcher(DETECTION_MODE_SOULS, []), SoulsPresetMatcher)
    assert isinstance(build_matcher(DETECTION_MODE_TEMPLATE, [_stored(template)]), TemplateMatcher)
    assert isinstance(build_matcher(DETECTION_MODE_SOULS, [_stored(template)]), AnyMatcher)


def test_any_saved_death_screen_matches() -> None:
    # Two different death screens: red banner text, and a white "DEFEAT" card elsewhere.
    red = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    card_region = (0.05, 0.05, 0.25, 0.15)
    card_frame = _gameplay_frame(2)
    card_frame[18:72, 32:192] = 0
    card_frame[30:60, 48:176:12] = 255  # bright glyph stripes
    card = DeathTemplate.from_frame(card_frame, card_region)
    matcher = build_matcher(DETECTION_MODE_TEMPLATE, [_stored(red), _stored(card)])

    assert matcher.match(_draw_death_text(_gameplay_frame(3)))[0]
    other_card = _gameplay_frame(4)
    other_card[18:72, 32:192] = 0
    other_card[30:60, 48:176:12] = 255
    assert matcher.match(other_card)[0]
    assert not matcher.match(_gameplay_frame(5))[0]


def test_death_templates_storage(db: Database) -> None:
    game_id = db.create_game("Hollow Knight")
    assert db.get_death_templates(game_id) == []
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    db.add_death_template(game_id, *_stored(template))
    db.add_death_template(game_id, *_stored(template))
    rows = db.get_death_templates(game_id)
    assert len(rows) == 2
    assert bytes(rows[0]["template"]) == template.patch_bytes()

    # Changing the exe/mode keeps saved death screens.
    db.set_game_detection(game_id, r"C:\Games\hollow_knight.exe", DETECTION_MODE_TEMPLATE)
    db.set_game_detection(game_id, r"D:\hk\hollow_knight.exe", DETECTION_MODE_TEMPLATE)
    assert len(db.get_death_templates(game_id)) == 2
    assert db.get_game_detection(game_id)["exe_path"] == r"D:\hk\hollow_knight.exe"

    db.clear_death_templates(game_id)
    assert db.get_death_templates(game_id) == []


def test_all_game_detections_lists_only_active(db: Database) -> None:
    er = db.create_game("Elden Ring")
    hk = db.create_game("Hollow Knight")
    off = db.create_game("Celeste")
    db.set_game_detection(er, r"C:\ER\eldenring.exe", DETECTION_MODE_SOULS)
    db.set_game_detection(hk, r"C:\HK\hollow_knight.exe", DETECTION_MODE_TEMPLATE)
    db.set_game_detection(off, r"C:\Celeste\Celeste.exe", DETECTION_MODE_OFF)
    assert {row["game_id"] for row in db.get_all_game_detections()} == {er, hk}


def test_detection_data_deleted_with_game(db: Database) -> None:
    game_id = db.create_game("Cuphead")
    db.set_game_detection(game_id, r"C:\Games\Cuphead.exe", DETECTION_MODE_TEMPLATE)
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    db.add_death_template(game_id, *_stored(template))
    db.delete_game(game_id)
    assert db.get_game_detection(game_id) is None
    assert db.get_death_templates(game_id) == []


def test_backup_export_stays_json_serializable(db: Database) -> None:
    game_id = db.create_game("Elden Ring")
    template = DeathTemplate.from_frame(_draw_death_text(_gameplay_frame(1)), TEXT_REGION)
    db.add_death_template(game_id, *_stored(template))
    json.dumps(db.export_data())  # must not choke on the template BLOB


# ----------------------------------------------------------------
# Game names from executables
# ----------------------------------------------------------------
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (r"C:\Games\hollow_knight.exe", "Hollow Knight"),
        (r"C:\Games\LOP-Win64-Shipping.exe", "LOP"),
        (r"C:\Games\Cuphead.exe", "Cuphead"),
    ],
)
def test_exe_display_name_falls_back_to_file_name(path: str, expected: str) -> None:
    assert exe_display_name(path) == expected  # files don't exist: no version info
