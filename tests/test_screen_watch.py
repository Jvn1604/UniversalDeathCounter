"""Screen watch: every per-look rule, stepped with fake frames and times (no thread, no Qt)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.detection import screen_watch as sw  # noqa: E402
from src.detection.screen_watch import WatchConfig  # noqa: E402
from src.detection.status import FAILED, INTERRUPTED, WAITING, Status  # noqa: E402

GAME = np.full((40, 64, 3), 120, dtype=np.uint8)  # an ordinary lit frame
BLACK = np.zeros((40, 64, 3), dtype=np.uint8)


class Fake:
    """A matcher whose answer the test sets."""

    def __init__(self, hit: bool = False, score: float = 0.1) -> None:
        self.hit, self.score = hit, score

    def match(self, frame: np.ndarray) -> tuple[bool, float]:
        return self.hit, self.score

    def regions(self, aspect: float | None = None) -> list:
        return []


def _watch(**config) -> sw.ScreenWatch:
    config.setdefault("matcher", None)
    return sw.ScreenWatch(WatchConfig(game_id=7, exe_path=r"C:\Games\eldenring.exe", **config),
                          cooldown_seconds=8.0)


# ---------------------------------------------------------------- the game's window
def test_no_window_is_waiting_for_the_game() -> None:
    look = _watch().missing(sw.NOT_RUNNING, 0.0)
    assert look.status == Status(WAITING, "Waiting for eldenring.exe to start…")
    assert look.wait == sw.PROCESS_POLL_SECONDS


def test_not_responding_and_minimized() -> None:
    watch = _watch()
    look = watch.missing(sw.NOT_RESPONDING, 0.0)
    assert look.status == Status(INTERRUPTED, "eldenring.exe is not responding")
    assert look.wait == sw.IDLE_POLL_SECONDS
    look = watch.missing(sw.MINIMIZED, 1.0)
    assert look.status == Status(INTERRUPTED, "eldenring.exe is minimized")


def test_an_obs_error_is_the_status() -> None:
    look = _watch(obs_source="Elgato").missing(sw.OBS_ERROR, 0.0, "OBS isn't running")
    assert look.status == Status(FAILED, "OBS isn't running")
    assert look.wait == sw.PROCESS_POLL_SECONDS


def test_names_and_statuses() -> None:
    assert _watch().seen(GAME, 0.0).status.text.startswith("Watching eldenring.exe: after you die")
    assert _watch(matcher=Fake()).seen(GAME, 0.0).status.text == "Watching eldenring.exe for deaths"
    assert _watch(screen_display=2).name == "Display 2"
    assert _watch(window_title="PS Remote Play").name == "PS Remote Play"
    assert _watch(obs_source="Elgato", window_title="x").name == "Elgato"


# ---------------------------------------------------------------- a black picture
def test_a_black_picture_asks_for_another_capture_then_says_so() -> None:
    watch = _watch(matcher=Fake())
    times = [i * 0.2 for i in range(30)]
    looks = [watch.seen(BLACK, t) for t in times]
    asked = [t for t, look in zip(times, looks, strict=True) if look.try_other_capture]
    assert asked[0] == pytest.approx(sw.DUPLICATION_AFTER_SECONDS)
    hint = [t for t, look in zip(times, looks, strict=True) if "is black" in look.status.text]
    assert hint[0] == pytest.approx(sw.BLACK_SECONDS)
    assert "borderless" in looks[-1].status.text and looks[-1].status.kind == FAILED
    assert not watch.seen(GAME, 7.0).try_other_capture  # a picture again: all clear
    assert watch.seen(GAME, 7.2).status.text == "Watching eldenring.exe for deaths"


def test_the_border_windows_draws_does_not_hide_a_black_picture() -> None:
    from src.detection.game_window import is_black

    frame = np.zeros((540, 960, 3), dtype=np.uint8)
    frame[:2] = frame[-2:] = frame[:, :2] = frame[:, -2:] = 78  # Windows 11's thin border
    frame[-12:, :12] = 78  # and a round corner
    assert is_black(frame)
    frame[260:280, 400:560] = 78  # something in the picture itself
    assert not is_black(frame)
    assert is_black(BLACK) and not is_black(GAME)
    assert is_black(np.zeros((1, 1, 3), dtype=np.uint8))


def test_switching_capture_starts_the_black_count_again() -> None:
    watch = _watch(matcher=Fake())
    for i in range(30):
        watch.seen(BLACK, i * 0.2)
    watch.capture_switched()
    assert not watch.seen(BLACK, 6.0).try_other_capture
    assert "is black" not in watch.seen(BLACK, 6.2).status.text


def test_only_a_whole_frame_judges_black() -> None:
    """Between whole frames only the matched areas are captured: the rest is empty."""
    watch = _watch(matcher=Fake())
    for i in range(40):
        look = watch.seen(BLACK, i * 0.2, whole=i % 10 == 0)  # a whole, lit frame every 2 s
        if i % 10 == 0:
            watch.seen(GAME, i * 0.2)
        assert not look.try_other_capture and "is black" not in look.status.text


def test_black_in_obs_says_check_the_console() -> None:
    watch = _watch(obs_source="Elgato", matcher=Fake())
    for i in range(30):
        look = watch.seen(BLACK, i * 0.2)
    assert look.status.text.startswith("Elgato is black in OBS") and look.status.kind == FAILED


# ---------------------------------------------------------------- deaths and victories
def test_a_death_screen_counts_once_after_the_frames_it_needs() -> None:
    matcher = Fake()
    watch = _watch(matcher=matcher, required_frames=3)
    assert not watch.seen(GAME, 0.0).death
    matcher.hit = True
    deaths = [watch.seen(GAME, 0.2 * i).death for i in range(1, 30)]
    assert deaths.index(True) == 2 and deaths.count(True) == 1  # 3rd frame, then latched


def test_the_score_goes_out_twice_a_second_at_most() -> None:
    watch = _watch(matcher=Fake(score=0.42))
    scores = [watch.seen(GAME, 0.1 * i).score for i in range(10)]
    assert [s for s in scores if s is not None] == [0.42, 0.42]


def test_a_near_miss_is_reported_once() -> None:
    matcher = Fake(score=0.1)
    watch = _watch(matcher=matcher, match_threshold=0.8)
    misses = []
    for i, score in enumerate([0.1, 0.7, 0.75, 0.2, 0.1]):
        matcher.score = score
        misses.append(watch.seen(GAME, i * 0.2).near_miss)
    assert [m for m in misses if m is not None] == [0.75]
    assert all(watch.seen(GAME, 2 + i).near_miss is None for i in range(3))
    assert _watch(matcher=Fake(score=0.75)).seen(GAME, 0.0).near_miss is None  # not asked


def _deaths(looks: list[float], **config) -> int:
    matcher = Fake()
    watch = _watch(matcher=matcher, **config)
    count = 0
    for i, score in enumerate(looks):
        matcher.hit, matcher.score = score >= 0.8, score
        count += watch.seen(GAME, i * 0.2).death
    return count


def test_one_close_look_does_not_break_the_row() -> None:
    assert _deaths([0.9, 0.9, 0.75, 0.9], match_threshold=0.8) == 1
    assert _deaths([0.9, 0.75, 0.9, 0.75, 0.9], match_threshold=0.8) == 0  # two: no
    assert _deaths([0.9, 0.9, 0.5, 0.9, 0.9], match_threshold=0.8) == 0  # not close
    assert _deaths([0.75] * 9 + [0.9, 0.9], match_threshold=0.8) == 0  # still three matches
    assert _deaths([0.9, 0.9, 0.75, 0.9]) == 0  # health bars and Souls: as before
    # Fading out through close looks doesn't count the same screen twice.
    assert _deaths([0.9] * 50 + [0.75, 0.9, 0.9, 0.9], match_threshold=0.8) == 1


def test_a_short_peak_between_two_shown_scores_is_not_lost() -> None:
    matcher = Fake(score=0.1)
    watch = _watch(matcher=matcher)
    shown = []
    for i, score in enumerate([0.1, 0.78, 0.1, 0.1, 0.1, 0.1, 0.1]):
        matcher.score = score
        shown.append(watch.seen(GAME, i * 0.2).score)
    assert [s for s in shown if s is not None] == [0.1, 0.78, 0.1]


def test_a_victory_screen_counts_once() -> None:
    watch = _watch(victory_matcher=Fake(hit=True))
    wins = [watch.seen(GAME, 0.2 * i).victory for i in range(50)]
    assert wins.count(True) == 1


# ---------------------------------------------------------------- how long to wait
def test_waits() -> None:
    assert _watch(matcher=Fake()).seen(GAME, 0.0).wait == pytest.approx(1 / sw.FRAMES_PER_SECOND)
    # Nothing to match: frames are only kept for Capture Screen, once a second.
    assert _watch().seen(GAME, 0.0).wait == sw.RECENT_FRAME_INTERVAL
    assert _watch(victory_matcher=Fake()).seen(GAME, 0.0).wait == pytest.approx(
        1 / sw.FRAMES_PER_SECOND)


def test_the_whole_story_of_one_death() -> None:
    """Game starts, is played, the player dies (once), the game is closed."""
    matcher = Fake()
    watch = _watch(matcher=matcher)
    watch.missing(sw.NOT_RUNNING, 0.0)
    watch.seen(GAME, 2.0)
    matcher.hit = True
    deaths = sum(watch.seen(GAME, 2.2 + 0.2 * i).death for i in range(20))
    matcher.hit = False
    watch.seen(GAME, 7.0)
    assert watch.missing(sw.NOT_RUNNING, 9.0).status.text.startswith("Waiting for")
    assert deaths == 1


def test_it_looks_half_as_often_while_nothing_matches() -> None:
    fast, calm = 1 / sw.FRAMES_PER_SECOND, sw.CALM_SLOWDOWN / sw.FRAMES_PER_SECOND
    death, victory = Fake(), Fake()
    watch = _watch(matcher=death, victory_matcher=victory)
    assert watch.seen(GAME, 0.0).wait == pytest.approx(fast)  # just started: full speed
    assert watch.seen(GAME, 1.9).wait == pytest.approx(fast)
    assert watch.seen(GAME, 2.0).wait == pytest.approx(calm)  # 2 s of nothing
    death.hit = True
    assert watch.seen(GAME, 3.0).wait == pytest.approx(fast)  # a match: quick again at once
    assert watch.seen(GAME, 3.2).wait == pytest.approx(fast)
    assert watch.seen(GAME, 3.4).death  # the third frame in a row still counts
    death.hit = False
    assert watch.seen(GAME, 5.5).wait == pytest.approx(calm)
    victory.hit = True
    assert watch.seen(GAME, 6.0).wait == pytest.approx(fast)  # a victory banner too


def test_a_death_screen_fading_in_is_looked_at_at_full_speed() -> None:
    fast, calm = 1 / sw.FRAMES_PER_SECOND, sw.CALM_SLOWDOWN / sw.FRAMES_PER_SECOND
    matcher = Fake()
    watch = _watch(matcher=matcher, match_threshold=0.8)
    matcher.score = 0.3
    watch.seen(GAME, 0.0)
    assert watch.seen(GAME, 3.0).wait == pytest.approx(calm)
    matcher.score = 0.75  # nearly there
    assert watch.seen(GAME, 3.4).wait == pytest.approx(fast)
