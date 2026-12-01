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
