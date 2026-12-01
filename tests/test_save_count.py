"""SaveCount: one game's save-file count as stored, with no window."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.database import Database  # noqa: E402
from src.detection.save_watcher import SaveCount  # noqa: E402
from src.utils.constants import SETTING_SAVE_DEATHS_PREFIX  # noqa: E402

SAVE = r"C:\Users\me\AppData\Roaming\EldenRing\ER0000.sl2"


@pytest.fixture()
def count(tmp_path):
    database = Database(tmp_path / "test.db")
    yield SaveCount(database, database.create_game("Elden Ring"))
    database.close()


def test_picking_and_forgetting_a_file(count) -> None:
    assert count.path == "" and count.shown is None
    assert count.set_path(SAVE) and count.path == SAVE
    assert not count.set_path(SAVE)  # already that file
    count.store_reading(900, '{"spot": 1}')
    assert count.set_path("") and count.config == {}  # forgotten, learned afresh next time


def test_the_number_shown_with_and_without_cycle_only(count) -> None:
    count.set_path(SAVE)
    count.store_reading(900, None)
    assert count.shown == 900 and count.caption == "IN-GAME DEATHS (SAVE FILE)"
    count.set_cycle_only(True)  # the cycle starts where the count is
    count.store_reading(950, None)
    assert count.shown == 50 and count.caption == "IN-GAME DEATHS THIS CYCLE"
    count.set_cycle_only(False)
    assert count.shown == 950


def test_starting_a_new_cycle(count) -> None:
    count.set_path(SAVE)
    count.store_reading(1200, None)
    assert count.start_cycle() == 1200 and count.cycle_only
    count.store_reading(1203, None)
    assert count.shown == 3


def test_the_watchers_reading_keeps_the_players_cycle_choice(count) -> None:
    count.set_path(SAVE)
    count.store_reading(100, None)
    count.start_cycle()
    count.store_reading(104, '{"spot": 2}')  # only the count and its spot change
    config = count.config
    assert config["cycle_only"] and config["cycle_base"] == 100
    assert config["location"] == '{"spot": 2}' and count.shown == 4


def test_a_reading_after_stop_is_dropped(count) -> None:
    count.set_path(SAVE)
    count.set_path("")
    count.store_reading(500, None)  # the read finished after the player pressed Stop
    assert count.config == {}


def test_a_damaged_setting_falls_back_safely(count) -> None:
    db = count._db
    db.set_setting(f"{SETTING_SAVE_DEATHS_PREFIX}{count.game_id}", "{not json")
    assert count.config == {} and count.shown is None and count.path == ""
    db.set_setting(f"{SETTING_SAVE_DEATHS_PREFIX}{count.game_id}",
                   '{"path": 5, "last": "many", "cycle_base": [1]}')
    assert count.path == "" and count.last is None and count.cycle_base is None
