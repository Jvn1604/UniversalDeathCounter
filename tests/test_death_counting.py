"""Counting a death, with no window: snapshot, big number, results, reset and undo."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.counter_manager import CounterManager, CounterSnapshot  # noqa: E402
from src.core.session_manager import SessionManager  # noqa: E402
from src.database.database import Database  # noqa: E402
from src.detection.save_watcher import SaveCount  # noqa: E402

SAVE = r"C:\saves\ER0000.sl2"


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def _counter(db, run_deaths=None, name: str = "Elden Ring") -> CounterManager:
    manager = CounterManager(db, SessionManager(db), run_deaths)
    manager.set_current_game(db.create_game(name), name)
    return manager


def test_every_counter_source_has_its_number_and_caption() -> None:
    snapshot = CounterSnapshot("Game", "Boss", session_deaths=3, total_deaths=40,
                               boss_deaths=7, run_deaths=2, save_deaths=900)
    numbers = {source: snapshot.count_for(source)
               for source in ("session", "boss", "total", "run", "save")}
    assert numbers == {"session": 3, "boss": 7, "total": 40, "run": 2, "save": 900}
    assert snapshot.count_for("nonsense") == 3  # an unknown setting shows the session
    assert snapshot.caption_for("total") == "ALL-TIME DEATHS"
    assert snapshot.caption_for("save") == "IN-GAME DEATHS (SAVE FILE)"
    assert snapshot.caption_for("nonsense") == "ALL-TIME DEATHS"  # the default source
    snapshot.save_cycle_only = True
    assert snapshot.caption_for("save") == "IN-GAME DEATHS THIS CYCLE"


def test_the_snapshot_brings_the_run_and_the_save_file_count(db) -> None:
    manager = _counter(db, run_deaths=lambda game_id: 5)
    game = manager.current_game_id
    save = SaveCount(db, game)
    save.set_path(SAVE)
    save.store_reading(1200, None)
    save.start_cycle()
    save.store_reading(1204, None)
    snapshot = manager.increment()
    assert snapshot.run_deaths == 5 and snapshot.save_deaths == 4
    assert snapshot.save_cycle_only and snapshot.caption_for("save").endswith("THIS CYCLE")
    assert _counter(db, name="Hades").get_snapshot().run_deaths == 0  # no timer: no run


def test_a_death_says_how_much_the_session_moved(db) -> None:
    manager = _counter(db)
    counted = manager.count("increment")
    assert counted.changed and counted.session_change == 1 and counted.total_change == 1
    assert counted.snapshot.session_deaths == 1
    counted = manager.count("undo")
    assert counted.changed and counted.session_change == -1


def test_each_nothing_changed_reason(db) -> None:
    manager = _counter(db)
    assert manager.count("undo").reason == "Nothing to undo."
    assert manager.count("decrement").reason.startswith("This session is at 0")
    manager.increment()
    manager.reset_total()  # the session has 1, the total 0
    assert manager.count("decrement").reason.startswith("The all-time total is at 0")
    manager.set_total_count(5)
    boss = db.create_boss(manager.current_game_id, "Margit")
    manager.set_current_boss(boss, "Margit")
    counted = manager.count("decrement")
    assert not counted.changed and counted.reason.startswith("Margit is at 0 deaths")
    assert counted.session_change == 0


def test_undoing_a_session_reset_never_doubles_or_loses_deaths(db) -> None:
    manager = _counter(db)
    for _ in range(3):
        manager.increment()
    snapshot, undo = manager.reset_session_with_undo()
    assert snapshot.session_deaths == 0 and snapshot.total_deaths == 3
    back = undo()
    assert back.session_deaths == 3 and back.total_deaths == 3  # not 6, not 0
    assert db.get_total_sessions(manager.current_game_id) == 1  # the empty one is gone


def test_deaths_after_the_reset_survive_its_undo(db) -> None:
    manager = _counter(db)
    manager.increment()
    _snapshot, undo = manager.reset_session_with_undo()
    manager.increment()  # counted in the new session before Undo was clicked
    back = undo()
    assert back.total_deaths == 2  # nothing lost
    assert back.session_deaths == 1  # the old session carries on
    assert db.get_total_sessions(manager.current_game_id) == 2  # the new one kept its death


def test_undo_after_switching_game_changes_nothing(db) -> None:
    manager = _counter(db)
    manager.increment()
    _snapshot, undo = manager.reset_session_with_undo()
    other = db.create_game("Hades")
    manager.set_current_game(other, "Hades")
    assert undo().game_name == "Hades" and manager.current_game_id == other
