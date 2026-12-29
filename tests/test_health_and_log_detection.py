"""Tests for the health-bar and log-file detection modes."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.database.database import Database  # noqa: E402
from src.detection.log_watcher import LogTail, compile_death_pattern, scan_log  # noqa: E402
from src.detection.matchers import (  # noqa: E402
    AnyMatcher,
    DeathDebouncer,
    HealthBar,
    HealthBarMatcher,
    build_matcher,
)
from src.utils.constants import (  # noqa: E402
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_TEMPLATE,
)

BAR_REGION = (0.05, 0.05, 0.30, 0.04)  # top-left health bar
BAR_COLOR = (200, 30, 40)


@pytest.fixture()
def db(tmp_path) -> Database:
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def _frame_with_bar(fill: float | None, seed: int = 0) -> np.ndarray:
    """Gameplay frame with the health bar ``fill`` full (None = HUD hidden)."""
    rng = np.random.default_rng(seed)
    frame = rng.integers(40, 160, size=(360, 640, 3), dtype=np.uint8)
    frame[..., 0] //= 2  # keep the background from looking like the red bar
    if fill is None:
        return frame
    x, y, w, h = (int(round(v * s)) for v, s in zip(BAR_REGION, (640, 360, 640, 360), strict=True))
    frame[y : y + h, x : x + w] = (25, 25, 25)  # empty bar track
    frame[y : y + h, x : x + int(w * fill)] = BAR_COLOR
    return frame


def _bar() -> HealthBar:
    return HealthBar.from_frame(_frame_with_bar(1.0), BAR_REGION)


# ----------------------------------------------------------------
# Health bar
# ----------------------------------------------------------------
def test_health_bar_learns_color_and_reads_fill() -> None:
    bar = _bar()
    assert max(abs(a - b) for a, b in zip(bar.color, BAR_COLOR, strict=True)) <= 10
    assert bar.fill(_frame_with_bar(1.0, seed=3)) == pytest.approx(1.0, abs=0.03)
    assert bar.fill(_frame_with_bar(0.5, seed=4)) == pytest.approx(0.5, abs=0.05)
    assert bar.fill(_frame_with_bar(0.0, seed=5)) < HealthBarMatcher.EMPTY_FILL


def test_health_bar_rejects_dark_or_empty_selection() -> None:
    with pytest.raises(ValueError):
        HealthBar.from_frame(np.zeros((360, 640, 3), dtype=np.uint8), BAR_REGION)
    with pytest.raises(ValueError):  # mostly background, hardly any bar
        HealthBar.from_frame(_frame_with_bar(0.1), BAR_REGION)


def test_health_bar_options_round_trip() -> None:
    bar = _bar()
    restored = HealthBar.from_options(bar.to_options())
    assert restored is not None
    assert restored.color == bar.color
    assert restored.region == pytest.approx(bar.region)
    assert HealthBar.from_options({}) is None
    assert HealthBar.from_options({"health_region": "junk"}) is None


def _run(matcher: HealthBarMatcher, fills: list[float | None]) -> int:
    """Feed one frame per fill at 5 fps through the debouncer; return deaths counted."""
    debouncer = DeathDebouncer(required_frames=HealthBarMatcher.REQUIRED_FRAMES)
    deaths = 0
    for index, fill in enumerate(fills):
        matched, _ = matcher.match(_frame_with_bar(fill, seed=index))
        deaths += debouncer.update(matched, index / 5)
    return deaths


def test_bar_draining_to_empty_counts_one_death() -> None:
    fills = [1.0] * 5 + [0.7, 0.45, 0.2, 0.05] + [0.0] * 20 + [1.0] * 5
    assert _run(HealthBarMatcher(_bar()), fills) == 1


def test_menu_hiding_hud_at_high_health_does_not_count() -> None:
    fills = [1.0] * 5 + [None] * 30 + [1.0] * 5
    assert _run(HealthBarMatcher(_bar()), fills) == 0


def test_brief_low_health_blink_does_not_count() -> None:
    # Low-health bars often flash; a few empty frames are not a death.
    fills = [0.3, 0.3] + [0.3, 0.0, 0.0, 0.3] * 6
    assert _run(HealthBarMatcher(_bar()), fills) == 0


def test_two_deaths_with_respawn_count_twice() -> None:
    life = [1.0] * 5 + [0.4, 0.1] + [0.0] * 8
    respawn = [1.0] * 45  # 9 s, longer than the cooldown
    assert _run(HealthBarMatcher(_bar()), life + respawn + life) == 2


def _paused(fill: float, how: str, seed: int) -> np.ndarray:
    """A frame at ``fill`` health with a pause menu over it."""
    frame = _frame_with_bar(fill, seed=seed)
    if how == "dimmed":
        return (frame // 2).astype(np.uint8)  # a dark overlay over everything
    if how == "covered":
        frame[10:200, 20:300] = (60, 70, 90)  # an opaque menu panel
        return frame
    return _frame_with_bar(None, seed=seed)  # "hidden": the HUD disappears


@pytest.mark.parametrize("how", ["hidden", "dimmed", "covered"])
def test_pausing_at_low_health_does_not_count(how: str) -> None:
    matcher = HealthBarMatcher(_bar())
    debouncer = DeathDebouncer(required_frames=HealthBarMatcher.REQUIRED_FRAMES)
    frames = [_frame_with_bar(fill, seed=i) for i, fill in enumerate([1.0, 0.6, 0.3, 0.3])]
    frames += [_paused(0.3, how, seed) for seed in range(10, 40)]
    deaths = sum(debouncer.update(matcher.match(frame)[0], i / 5) for i, frame in enumerate(frames))
    assert deaths == 0


def test_death_that_fades_to_black_counts() -> None:
    matcher = HealthBarMatcher(_bar())
    debouncer = DeathDebouncer(required_frames=HealthBarMatcher.REQUIRED_FRAMES)
    frames = [_frame_with_bar(fill, seed=i) for i, fill in enumerate([1.0, 0.5, 0.2])]
    frames += [np.zeros((360, 640, 3), dtype=np.uint8)] * 10
    deaths = sum(debouncer.update(matcher.match(frame)[0], i / 5) for i, frame in enumerate(frames))
    assert deaths == 1


# ---------------------------------------------------------------- bars of all kinds
def _traffic(health: float) -> tuple[int, int, int]:
    return (60, 200, 60) if health > 0.5 else (230, 200, 40) if health > 0.25 else (210, 40, 40)


def _shaded(health: float) -> tuple[int, ...]:
    return tuple(int(a * health + b * (1 - health))
                 for a, b in zip((50, 210, 50), (220, 30, 30), strict=True))


def _story(steps: list[tuple], color=lambda health: BAR_COLOR) -> int:
    """
    Deaths counted over ``steps``: (seconds, health at the start, at the end[, what
    happens to the picture]) of a game whose scene keeps moving, watched as the app does.
    """
    from src.detection.screen_watch import ScreenWatch, WatchConfig
    from src.detection.setup import HEALTH_COOLDOWN_SECONDS

    rng = np.random.default_rng(1)
    # Soft hills of light, brighter than the bar's dark track.
    hills = 110 + 45 * np.sin(np.arange(640) / 25)[None, :] * np.cos(np.arange(360) / 20)[:, None]
    scene = hills[..., None] * np.array([0.8, 1.0, 0.9]) + rng.normal(0, 6, (360, 640, 3))

    def draw(health: float, how: str = "") -> np.ndarray:
        frame = scene.copy()
        if how == "black":
            return np.zeros((360, 640, 3), dtype=np.uint8)
        if how != "hidden":
            frame[18:32, 32:224] = 25
            frame[18:32, 32:32 + round(192 * health)] = (
                (255, 255, 255) if how == "flash" else color(health))
        return np.clip(frame * (0.3 if how == "dimmed" else 1), 0, 255).astype(np.uint8)

    matcher = HealthBarMatcher(HealthBar.from_frame(draw(1.0), (0.045, 0.04, 0.31, 0.06)))
    watch = ScreenWatch(WatchConfig(1, "g.exe", matcher, only_in_front=True,
                                    required_frames=HealthBarMatcher.REQUIRED_FRAMES),
                        HEALTH_COOLDOWN_SECONDS)
    now, deaths = 0.0, 0
    for seconds, start, end, *how in steps:
        began = now
        while now < began + seconds:
            scene = np.roll(scene, (2, 6), (0, 1))
            look = watch.seen(draw(start + (end - start) * (now - began) / seconds, *how), now)
            deaths += look.death
            now += look.wait
    return deaths


_ALIVE, _DEAD = (5, 1, 1), (4, 0, 0)


@pytest.mark.parametrize(("steps", "deaths"), [
    ([_ALIVE, _DEAD, _ALIVE], 1),  # one hit from full health
    ([_ALIVE, (3, 0.8, 0.8), _DEAD, _ALIVE], 1),  # a big last hit
    ([_ALIVE, (1, 0.3, 0.3), (2, 0, 0), (2, 1, 1), (1, 0.3, 0.3), (2, 0, 0), _ALIVE], 2),
    ([_ALIVE, (3, 0.4, 0.4), (5, 0.4, 0.4, "hidden"), _ALIVE], 0),  # a map or a cutscene
    ([_ALIVE, (3, 0.4, 0.4), (5, 0.4, 0.4, "dimmed"), _ALIVE], 0),
    ([_ALIVE, (3, 0.4, 0.4), (5, 0.4, 0.4, "black"), _ALIVE], 0),  # a loading screen
    ([_ALIVE, (5, 1, 1, "hidden"), _ALIVE], 0),
    ([_ALIVE, (3, 0.5, 0.5), (1, 0.4, 0.4, "flash"), (4, 0.4, 0.4)], 0),
])
def test_an_empty_bar_is_a_death_and_a_hidden_one_isnt(steps, deaths) -> None:
    assert _story(steps) == deaths


@pytest.mark.parametrize("color", [_traffic, _shaded])
def test_a_bar_that_changes_color_is_still_the_bar(color) -> None:
    drain = (6, 1, 0.12)
    assert _story([_ALIVE, drain, (3, 0.12, 0.12), _ALIVE], color) == 0
    assert _story([_ALIVE, drain, _DEAD, _ALIVE], color) == 1


def test_build_matcher_health_mode() -> None:
    options = _bar().to_options()
    assert isinstance(build_matcher(DETECTION_MODE_HEALTH, [], options), HealthBarMatcher)
    assert build_matcher(DETECTION_MODE_HEALTH, [], {}) is None  # bar not marked yet
    assert build_matcher(DETECTION_MODE_TEMPLATE, [], options) is None
    assert build_matcher(DETECTION_MODE_LOG, [], options) is None


def test_build_matcher_health_mode_includes_death_screens() -> None:
    from src.detection.matchers import DeathTemplate

    frame = _frame_with_bar(1.0)
    frame[150:200, 200:440] = 255
    frame[165:185, 220:420] = 0
    template = DeathTemplate.from_frame(frame, (0.3, 0.4, 0.4, 0.17))
    stored = [(template.region_json(), template.patch_bytes())]
    matcher = build_matcher(DETECTION_MODE_HEALTH, stored, _bar().to_options())
    assert isinstance(matcher, AnyMatcher)
    assert matcher.match(frame)[0]


# ----------------------------------------------------------------
# Detection options storage
# ----------------------------------------------------------------
def test_detection_options_merge_and_survive_mode_changes(db: Database) -> None:
    game_id = db.create_game("Minecraft")
    assert db.get_detection_options(game_id) == {}
    db.update_detection_options(game_id, log_path="C:/latest.log", log_pattern="died")
    db.set_game_detection(game_id, "C:/javaw.exe", DETECTION_MODE_LOG)
    db.update_detection_options(game_id, log_pattern="was slain")
    assert db.get_detection_options(game_id) == {
        "log_path": "C:/latest.log",
        "log_pattern": "was slain",
    }
    db.update_detection_options(game_id, log_path=None)
    assert db.get_detection_options(game_id) == {"log_pattern": "was slain"}
    assert db.get_game_detection(game_id)["mode"] == DETECTION_MODE_LOG


def test_old_database_gets_options_column(tmp_path) -> None:
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE game_detection (game_id INTEGER PRIMARY KEY, exe_path TEXT, "
        "mode TEXT NOT NULL DEFAULT 'off')"
    )
    connection.commit()
    connection.close()
    database = Database(path)
    try:
        game_id = database.create_game("Hollow Knight")
        database.update_detection_options(game_id, log_pattern="x")
        assert database.get_detection_options(game_id) == {"log_pattern": "x"}
    finally:
        database.close()


# ----------------------------------------------------------------
# Log files
# ----------------------------------------------------------------
def _append(path: Path, text: str) -> None:
    with open(path, "a", encoding="utf-8", newline="") as handle:
        handle.write(text)


def test_log_tail_skips_existing_lines_then_reads_new_ones(tmp_path) -> None:
    log = tmp_path / "latest.log"
    log.write_text("Steve was slain by Zombie\n", encoding="utf-8")
    tail = LogTail(log)
    assert tail.poll() == []  # old deaths are not recounted
    _append(log, "Steve fell from a high place\r\nAlex joined\n")
    assert tail.poll() == ["Steve fell from a high place", "Alex joined"]
    assert tail.poll() == []


def test_log_tail_holds_partial_lines(tmp_path) -> None:
    log = tmp_path / "latest.log"
    log.write_text("", encoding="utf-8")
    tail = LogTail(log)
    tail.poll()
    _append(log, "Steve was sl")
    assert tail.poll() == []
    _append(log, "ain by Zombie\n")
    assert tail.poll() == ["Steve was slain by Zombie"]


def test_log_tail_follows_a_new_log_file(tmp_path) -> None:
    log = tmp_path / "latest.log"
    log.write_text("old session line\n" * 50, encoding="utf-8")
    tail = LogTail(log)
    tail.poll()
    # The game starts a new, shorter log on its next launch.
    log.write_text("Steve died\n", encoding="utf-8")
    assert tail.poll() == ["Steve died"]


def test_log_tail_reads_a_file_created_later_from_the_start(tmp_path) -> None:
    log = tmp_path / "latest.log"
    tail = LogTail(log)
    assert tail.poll() is None
    log.write_text("Steve died\n", encoding="utf-8")
    assert tail.poll() == ["Steve died"]


def test_log_tail_survives_invalid_utf8(tmp_path) -> None:
    log = tmp_path / "game.log"
    log.write_bytes(b"")
    tail = LogTail(log)
    tail.poll()
    with open(log, "ab") as handle:
        handle.write(b"Player died \xff\xfe\n")
    lines = tail.poll()
    assert lines is not None and lines[0].startswith("Player died")


def test_death_pattern_is_case_insensitive_and_validated() -> None:
    pattern = compile_death_pattern("steve was slain|steve died")
    assert pattern.search("[12:00:01] [CHAT] Steve was slain by Zombie")
    assert pattern.search("STEVE DIED")
    assert not pattern.search("Alex was slain by Zombie")
    for bad in ("", "   ", "(unclosed", "a{99999999999}", "(" * 5000 + ")" * 5000):
        with pytest.raises(ValueError):
            compile_death_pattern(bad)


def test_a_death_pattern_that_could_freeze_the_app_is_refused() -> None:
    for slow in ("(a+)+$", "(a*)*b", "((x|y+)z?)+", "(a?){25}", "(?:died.*)+by", "(?=(a+)+b)"):
        with pytest.raises(ValueError, match="repeat"):
            compile_death_pattern(slow)
    for fine in ("died", ".*died.*by.*", "(steve )?died", "(ha)+", "(died|slain)+",
                 r"\d+:\d+ you died", r"(\d{2}:){2}", "[a-z]+ was (killed|slain)( by .+)?"):
        compile_death_pattern(fine)


def test_scan_log_counts_matches(tmp_path) -> None:
    log = tmp_path / "latest.log"
    log.write_text("Steve died\nAlex joined\nSteve was slain\n", encoding="utf-8")
    count, last = scan_log(log, compile_death_pattern("steve (died|was slain)"))
    assert count == 2
    assert last == "Steve was slain"


def test_log_watcher_emits_death_for_new_lines(tmp_path) -> None:
    from PySide6.QtCore import QCoreApplication

    from src.detection.log_watcher import LogWatchConfig, LogWatcher

    app = QCoreApplication.instance()
    log = tmp_path / "latest.log"
    log.write_text("Steve died long ago\n", encoding="utf-8")
    watcher = LogWatcher()
    deaths: list[int] = []
    watcher.death_detected.connect(deaths.append)
    watcher.configure(
        LogWatchConfig(game_id=7, log_path=str(log), pattern=compile_death_pattern("died"))
    )
    try:
        import time

        time.sleep(0.8)  # first poll skips the existing line
        _append(log, "Steve died\n")
        deadline = time.monotonic() + 5
        while not deaths and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.05)
    finally:
        watcher.stop()
    assert deaths == [7]
