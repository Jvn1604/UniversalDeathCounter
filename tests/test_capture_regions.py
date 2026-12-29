"""Detection captures only what the matchers read, and still detects deaths."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.detection import death_watcher as dw  # noqa: E402
from src.detection import screen_watch  # noqa: E402
from src.detection.matchers import (  # noqa: E402
    AnyMatcher,
    DeathTemplate,
    SoulsPresetMatcher,
    TemplateMatcher,
    crop_region,
    pixel_box,
    pixel_boxes,
)

WINDOW = (100, 50, 640, 360)  # screen x, y, width, height of the game's client area
REGION = (0.30, 0.40, 0.40, 0.15)


def _screen(death: bool) -> np.ndarray:
    """A 1000x600 BGRA desktop with the game window, showing a death screen or not."""
    rng = np.random.default_rng(1)
    screen = (rng.random((600, 1000, 4)) * 40).astype(np.uint8) + 30
    if death:
        x, y, w, h = WINDOW
        game = screen[y : y + h, x : x + w]
        crop = crop_region(game, REGION)
        crop[:, : crop.shape[1] // 2, :3] = 230  # "YOU DIED": half bright, half dark
        crop[:, crop.shape[1] // 2 :, :3] = 10
    return screen


class _FakeCapture:
    """Stands in for mss: grabs from a fake screen and records each grab's size."""

    def __init__(self) -> None:
        self.screen = _screen(death=False)
        self.monitors = [{"left": 0, "top": 0, "width": 1000, "height": 600}]
        self.sizes: list[tuple[int, int]] = []

    def grab(self, area: dict) -> np.ndarray:
        self.sizes.append((area["width"], area["height"]))
        x, y = area["left"], area["top"]
        return self.screen[y : y + area["height"], x : x + area["width"]]


def test_pixel_box_covers_every_crop_exactly() -> None:
    rng = np.random.default_rng(3)
    for _ in range(200):
        width, height = int(rng.integers(50, 3000)), int(rng.integers(50, 2000))
        regions = [
            (*rng.random(2) * 0.8, *(rng.random(2) * 0.2 + 0.001)) for _ in range(3)
        ]
        left, top, right, bottom = pixel_box(regions, width, height)
        frame = np.zeros((height, width), dtype=np.uint8)
        frame[top:bottom, left:right] = 1
        for region in regions:
            assert crop_region(frame, region).min() == 1  # nothing outside the box is read


def test_regions_are_grabbed_in_the_least_time() -> None:
    souls = SoulsPresetMatcher().regions()
    # Band plus top and bottom strips: one 2.2 MP grab beats three (16.5 ms vs ~20 ms).
    assert pixel_boxes(souls, 2560, 1440) == [pixel_box(souls, 2560, 1440)]
    assert pixel_boxes([REGION], 2560, 1440) == [pixel_box([REGION], 2560, 1440)]
    corners = [(0.0, 0.0, 0.05, 0.05), (0.95, 0.95, 0.05, 0.05)]
    assert len(pixel_boxes(corners, 2560, 1440)) == 2  # tiny, opposite corners: one each
    near = [(0.70, 0.85, 0.10, 0.05), (0.82, 0.85, 0.10, 0.05), (0.0, 0.0, 0.05, 0.05)]
    boxes = pixel_boxes(near, 2560, 1440)  # the two side by side merge, the corner doesn't
    assert len(boxes) == 2 and pixel_box(near[:2], 2560, 1440) in boxes
    assert pixel_boxes([], 2560, 1440) == [(0, 0, 2560, 1440)]


def test_matchers_report_what_they_read() -> None:
    frame = (np.random.default_rng(0).random((200, 300, 3)) * 255).astype(np.uint8)
    template = TemplateMatcher(DeathTemplate.from_frame(frame, REGION))
    (x, y, w, h), = template.regions()  # the region and room to look around it
    rx, ry, rw, rh = REGION
    assert x < rx and y < ry and x + w > rx + rw and y + h > ry + rh
    assert w < rw * 1.5 and h < rh * 2.5
    assert len(SoulsPresetMatcher().regions()) == 3
    assert AnyMatcher([template, SoulsPresetMatcher()]).regions()[0] == (x, y, w, h)


@pytest.fixture()
def fake_game(monkeypatch):
    monkeypatch.setattr(dw, "find_process_ids", lambda exe: [1])
    monkeypatch.setattr(dw, "find_main_window", lambda pids, title="": 42)
    monkeypatch.setattr(dw, "window_client_rect", lambda hwnd: WINDOW)
    monkeypatch.setattr(dw, "is_not_responding", lambda hwnd: False)
    monkeypatch.setattr(dw, "is_foreground", lambda hwnd: True)
    monkeypatch.setattr(screen_watch, "FRAMES_PER_SECOND", 50.0)  # a fast test
    return _FakeCapture()


def _run(
    watcher: dw.DeathWatcher, capture: _FakeCapture, seconds: float, min_grabs: int = 0
) -> None:
    """Watch for ``seconds``, then (up to 10 s) until ``min_grabs`` more grabs on a slow CI."""
    watcher._stop_event.clear()
    thread = threading.Thread(target=watcher._watch_loop, args=(capture,), daemon=True)
    target = len(capture.sizes) + min_grabs
    thread.start()
    time.sleep(seconds)
    deadline = time.monotonic() + 10
    while len(capture.sizes) < target and time.monotonic() < deadline:
        time.sleep(0.02)
    watcher._stop_event.set()
    thread.join(2)


def test_watcher_grabs_only_the_death_text_area_and_still_counts(fake_game) -> None:
    from PySide6.QtCore import Qt

    capture = fake_game
    x, y, w, h = WINDOW
    death_frame = np.ascontiguousarray(_screen(death=True)[y : y + h, x : x + w, 2::-1])
    matcher = TemplateMatcher(DeathTemplate.from_frame(death_frame, REGION))
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    deaths: list[int] = []
    watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
    watcher.configure(dw.WatchConfig(game_id=7, exe_path="game.exe", matcher=matcher))

    _run(watcher, capture, 0.4, min_grabs=15)
    assert deaths == []
    capture.screen = _screen(death=True)
    _run(watcher, capture, 0.4, min_grabs=15)
    assert deaths == [7]

    full = (w, h)
    left, top, right, bottom = pixel_box(matcher.regions(), w, h)
    small = (right - left, bottom - top)
    assert set(capture.sizes) == {full, small}
    # The death text plus a little room to look around it, far less than the window.
    text_left, text_top, text_right, text_bottom = pixel_box([REGION], w, h)
    assert left <= text_left and top <= text_top and right >= text_right
    assert bottom >= text_bottom and small[0] * small[1] < full[0] * full[1] / 4
    assert capture.sizes.count(small) > 4 * capture.sizes.count(full)
    assert len(watcher.recent_frames()) >= 1  # whole frames still kept for Capture Screen


def test_a_refused_capture_pauses_detection_instead_of_stopping_it(fake_game, monkeypatch):
    """Windows refuses BitBlt on the lock screen / an admin prompt: carry on after."""
    import contextlib

    import mss.exception
    from PySide6.QtCore import Qt

    capture = fake_game
    refusals = {"left": 3}
    real_grab = capture.grab

    def grab(area):
        if refusals["left"] > 0:
            refusals["left"] -= 1
            raise mss.exception.ScreenShotError("Windows graphics function failed: BitBlt")
        return real_grab(area)

    capture.grab = grab
    monkeypatch.setattr(dw, "open_screen_capture", lambda: contextlib.nullcontext(capture))
    monkeypatch.setattr(dw, "IS_WINDOWS", False)  # the fake stands in for the capture
    monkeypatch.setattr(dw, "_CAPTURE_RETRY_SECONDS", 0.05)
    x, y, w, h = WINDOW
    death_frame = np.ascontiguousarray(_screen(death=True)[y : y + h, x : x + w, 2::-1])
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    deaths: list[int] = []
    watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
    watcher.configure(dw.WatchConfig(
        game_id=7, exe_path="game.exe",
        matcher=TemplateMatcher(DeathTemplate.from_frame(death_frame, REGION)),
    ))
    capture.screen = _screen(death=True)
    thread = threading.Thread(target=watcher._run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not deaths and time.monotonic() < deadline:
        time.sleep(0.05)
    watcher._stop_event.set()
    thread.join(2)
    assert refusals["left"] == 0 and deaths == [7]


def test_health_mode_skips_deaths_while_another_window_is_in_front(fake_game, monkeypatch) -> None:
    from PySide6.QtCore import Qt

    capture = fake_game
    x, y, w, h = WINDOW
    death_frame = np.ascontiguousarray(_screen(death=True)[y : y + h, x : x + w, 2::-1])
    matcher = TemplateMatcher(DeathTemplate.from_frame(death_frame, REGION))
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    deaths: list[int] = []
    watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
    watcher.configure(dw.WatchConfig(game_id=7, exe_path="game.exe", matcher=matcher,
                                     only_in_front=True))
    capture.screen = _screen(death=True)  # stands in for a bar the other window hides

    monkeypatch.setattr(dw, "is_foreground", lambda hwnd: False)
    _run(watcher, capture, 0.4, min_grabs=15)
    assert deaths == []
    monkeypatch.setattr(dw, "is_foreground", lambda hwnd: True)
    _run(watcher, capture, 0.4, min_grabs=15)
    assert deaths == [7]
def _sekiro_screen(color_bgr: tuple[int, int, int]) -> np.ndarray:
    """The desktop with the game showing its death text in one colour (BGRA)."""
    screen = _screen(death=False)
    x, y, w, h = WINDOW
    crop = crop_region(screen[y : y + h, x : x + w], REGION)
    crop[:, : crop.shape[1] // 2, :3] = color_bgr
    crop[:, crop.shape[1] // 2 :, :3] = 10
    return screen


def test_a_taught_screen_counts_only_its_colour_through_the_app(fake_game, tmp_path) -> None:
    """Taught, saved and loaded as the app does; then watched: white 死 no, red 死 once."""
    from PySide6.QtCore import Qt

    from src.database.database import Database
    from src.detection.setup import DetectionSetup
    from src.utils.constants import DETECTION_MODE_TEMPLATE

    db = Database(tmp_path / "t.db")
    try:
        game = db.create_game("Sekiro")
        db.set_game_detection(game, r"C:\Games\sekiro.exe", DETECTION_MODE_TEMPLATE)
        x, y, w, h = WINDOW
        red = _sekiro_screen((25, 25, 200))
        taught = np.ascontiguousarray(red[y : y + h, x : x + w, 2::-1])  # BGRA -> RGB
        DetectionSetup(db, game).teach(DeathTemplate.from_frame(taught, REGION))

        watch = DetectionSetup(db, game).watch()  # read back from the database
        assert watch.screen is not None and watch.screen.matcher is not None
        watcher = dw.DeathWatcher(cooldown_seconds=watch.cooldown)
        deaths: list[int] = []
        watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
        watcher.configure(watch.screen)

        fake_game.screen = _sekiro_screen((230, 230, 230))  # can still resurrect
        _run(watcher, fake_game, 0.4, min_grabs=15)
        assert deaths == []
        fake_game.screen = red  # a real death, shown for a while
        _run(watcher, fake_game, 0.6, min_grabs=25)
        assert deaths == [game]
    finally:
        db.close()


def test_a_16_9_screenshot_counts_on_a_21_9_game_window(fake_game, monkeypatch) -> None:
    """The watcher captures where a wider screen puts the text, not only the saved spot."""
    from PySide6.QtCore import Qt

    taught = (np.random.default_rng(3).random((360, 640, 3)) * 40 + 30).astype(np.uint8)
    taught[144:198, 448:528] = (200, 30, 30)  # off-centre text, 16:9 screenshot
    taught[144:198, 528:608] = 10
    template = DeathTemplate.from_frame(taught, (0.70, 0.40, 0.25, 0.15))
    matcher = TemplateMatcher(DeathTemplate.from_storage(template.region_json(),
                                                         template.patch_bytes()))

    wide = (50, 100, 840, 360)  # 21:9 game window: UI kept in proportion, centred
    monkeypatch.setattr(dw, "window_client_rect", lambda hwnd: wide)
    screen = _screen(death=False)
    game = screen[100:460, 50:890]
    game[144:198, 548:628, :3] = (30, 30, 200)  # BGR: the same red text, 100 px further in
    game[144:198, 628:708, :3] = 10
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    deaths: list[int] = []
    watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
    watcher.configure(dw.WatchConfig(game_id=5, exe_path="game.exe", matcher=matcher))
    fake_game.screen = screen
    _run(watcher, fake_game, 0.4, min_grabs=15)
    assert deaths == [5]
    assert len(set(fake_game.sizes)) > 1  # still region captures, not whole frames


def test_a_slow_capture_is_looked_at_as_often(fake_game, monkeypatch) -> None:
    monkeypatch.setattr(screen_watch, "FRAMES_PER_SECOND", 5.0)
    grab, waits = fake_game.grab, []

    def slow_grab(area: dict) -> np.ndarray:
        time.sleep(0.08)
        return grab(area)

    fake_game.grab = slow_grab
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    wait = watcher._stop_event.wait
    monkeypatch.setattr(watcher._stop_event, "wait",
                        lambda seconds: (waits.append(seconds), wait(seconds))[1])
    matcher = TemplateMatcher(DeathTemplate.from_frame(
        np.ascontiguousarray(_screen(death=True)[..., 2::-1]), REGION))
    watcher.configure(dw.WatchConfig(game_id=7, exe_path="game.exe", matcher=matcher))
    _run(watcher, fake_game, 0.5, min_grabs=2)
    assert waits and max(waits) <= 0.13  # 0.2 s between looks, less the grab
    assert min(waits) >= dw._MIN_WAIT
