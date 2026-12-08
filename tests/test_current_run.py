"""CurrentRun: the speedrun run in progress, driven on a temp database and a fake clock."""

from __future__ import annotations

import pytest

from src.core.current_run import CurrentRun
from src.core.settings import Settings
from src.core.speedrun import IDLE, PAUSED, RUNNING
from src.database.database import Database
from src.utils.constants import (
    ACTIVITY_CLOSED,
    ACTIVITY_LOADING,
    ACTIVITY_PLAYING,
    SETTING_TIMER_AUTOSAVE,
)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture()
def clock() -> Clock:
    return Clock()


def _run(db, clock) -> tuple[CurrentRun, int]:
    game_id = db.create_game("Elden Ring")
    db.set_speedrun_splits(game_id, ["Margit", "Godrick"])
    run = CurrentRun(db, Settings(db), clock)
    run.load(game_id, "Elden Ring")
    return run, game_id


def _crash(db, clock) -> tuple[CurrentRun, int]:
    """A run left mid-way in the settings, then the app opened again."""
    run, game_id = _run(db, clock)
    run.act("split", game_id)  # start
    clock.now += 30
    run.add_deaths(game_id, 3)
    return CurrentRun(db, Settings(db), clock), game_id


def test_resume_brings_a_crashed_run_back_paused(db, clock) -> None:
    run, game_id = _crash(db, clock)
    recovery = run.recovery()
    assert recovery.game_id == game_id and recovery.game_name == "Elden Ring"
    run.resume(recovery.game_id, recovery.game_name, recovery.timer)
    timer = run.controller.timer
    assert timer.state == PAUSED and timer.deaths == 3
    assert timer.elapsed_ms() == 30_000


def test_save_as_attempt_stores_it_and_clears_the_snapshot(db, clock) -> None:
    run, game_id = _crash(db, clock)
    run.load(game_id, "Elden Ring")
    before = db.count_speedrun_attempts(game_id)
    run.settle(run.recovery(), keep=True)
    assert db.count_speedrun_attempts(game_id) == before + 1
    assert run.controller.attempts == before + 1  # reloaded with the new count
    assert run.recovery() is None


def test_discard_drops_the_snapshot(db, clock) -> None:
    run, game_id = _crash(db, clock)
    run.settle(run.recovery(), keep=False)
    assert run.recovery() is None
    assert db.count_speedrun_attempts(game_id) == 0


def test_an_unreadable_or_orphaned_snapshot_is_dropped(db, clock) -> None:
    settings = Settings(db)
    settings.set(SETTING_TIMER_AUTOSAVE, "{not json")
    assert CurrentRun(db, settings, clock).recovery() is None
    assert settings.get(SETTING_TIMER_AUTOSAVE) == ""

    run, game_id = _crash(db, clock)
    db.delete_game(game_id)
    assert run.recovery() is None
    assert Settings(db).get(SETTING_TIMER_AUTOSAVE) == ""


def test_a_run_going_survives_a_game_switch(db, clock) -> None:
    run, game_id = _run(db, clock)
    other = db.create_game("Sekiro")
    run.act("split", game_id)
    assert not run.load(other, "Sekiro")  # kept
    assert run.controller.game_id == game_id
    run.act("pause", other)
    acted = run.act("reset", other)
    assert acted.other_game_ended  # the window then follows the selected game
    assert run.load(other, "Sekiro")
    assert run.controller.game_id == other


def test_a_deleted_games_run_is_dropped_on_the_next_load(db, clock) -> None:
    run, game_id = _run(db, clock)
    run.act("split", game_id)
    db.delete_game(game_id)
    assert run.load(None, "")
    assert run.controller.game_id is None
    assert db.count_speedrun_attempts(game_id) == 0  # nothing stored for a gone game


def test_loading_pauses_game_time_and_closing_pauses_the_timer(db, clock) -> None:
    run, game_id = _run(db, clock)
    run.act("split", game_id)
    assert run.needs_watching(game_id)  # Pause on Loading is on by default
    assert not run.on_game_activity(game_id, ACTIVITY_LOADING)
    assert run.controller.timer.game_paused
    assert not run.on_game_activity(game_id, ACTIVITY_PLAYING)
    assert not run.controller.timer.game_paused
    assert run.on_game_activity(game_id, ACTIVITY_CLOSED)  # "the game closed" note
    assert run.controller.timer.state == PAUSED


def test_a_boss_kill_splits_only_a_running_run_of_that_game(db, clock) -> None:
    run, game_id = _run(db, clock)
    assert run.split_on_boss_kill(game_id) is None  # not started
    run.act("split", game_id)
    assert run.split_on_boss_kill(game_id + 1) is None
    assert run.split_on_boss_kill(game_id) is not None
    assert run.controller.timer.split_times[0] is not None
    assert run.controller.timer.state == RUNNING


def test_end_stores_the_attempt_and_clears_the_snapshot(db, clock) -> None:
    run, game_id = _run(db, clock)
    run.act("split", game_id)
    clock.now += 5
    run.end()
    assert run.controller is None
    assert db.count_speedrun_attempts(game_id) == 1
    assert Settings(db).get(SETTING_TIMER_AUTOSAVE) == ""
    assert run.load(game_id, "Elden Ring") and run.controller.timer.state == IDLE


def test_the_window_asks_the_run_not_its_timer(db, clock) -> None:
    run, game_id = _run(db, clock)
    assert run.game_id == game_id and not run.running and not run.going()
    run.act("split", game_id)
    assert run.running and run.going(game_id)
    run.act("reset", game_id)
    assert not run.running and run.game_id == game_id


def test_continuing_an_old_attempt_keeps_a_finished_run(db, clock) -> None:
    run, game_id = _run(db, clock)
    run.act("split", game_id)  # start
    clock.now += 10
    run.act("split", game_id)
    run.act("split", game_id)  # last split: finished, not stored until reset
    old = run.controller.timer.__class__(["Margit", "Godrick"], clock)
    run.resume(game_id, "Elden Ring", old)
    assert db.count_speedrun_attempts(game_id) == 1  # the finished run was stored first
