"""The rules that keep the player's data safe, tested without the window."""

from __future__ import annotations

import copy
import json
import sqlite3
from pathlib import Path

import pytest

from src.core.current_run import CurrentRun
from src.core.saved_progress import LoadFailed, SavedProgress
from src.core.session_manager import SessionManager
from src.core.settings import Settings
from src.database.database import Database
from src.utils import save_files


class _Profile:
    """A profile being played: Elden Ring, 3 deaths this session, a run at the 2nd split."""

    def __init__(self, folder: Path, name: str = "Elden Ring", deaths: int = 3) -> None:
        self.db = Database(folder / "death_counter.db")
        self.sessions = SessionManager(self.db)
        self.run = CurrentRun(self.db, Settings(self.db))
        self.progress = SavedProgress(self.db, self.sessions, self.run)
        self.game = self.db.create_game(name)
        self.db.set_speedrun_splits(self.game, ["Margit", "Godrick"])
        session = self.sessions.start_new_session(self.game)
        for _ in range(deaths):
            self.db.add_death_event(self.game, None, session, 1)
        self.run.load(self.game, name)
        self.run.controller.split()  # start
        self.run.controller.split()  # Margit

    def counts(self) -> dict[str, int]:
        return {g["name"]: self.db.get_total_deaths(g["id"]) for g in self.db.get_games()}

    def copies(self) -> list[Path]:
        folder = self.progress.folder
        return [p for p in folder.glob("*.json") if "autosave" not in p.name]


@pytest.fixture()
def mine(tmp_path):
    profile = _Profile(tmp_path / "mine")
    yield profile
    profile.db.close()


@pytest.fixture()
def save(tmp_path) -> dict:
    """Another PC's save: Hades, 7 deaths, a session and a run in progress."""
    other = _Profile(tmp_path / "other", "Hades", 7)
    data = other.progress.data(other.game)
    other.db.close()
    return json.loads(json.dumps(data))


def _no_name(data: dict) -> None:
    data["games"].append({"id": 99})


def _no_delta(data: dict) -> None:
    del data["death_events"][-1]["delta"]  # deep in: games and sessions are in by then


def _not_a_list(data: dict) -> None:
    data["games"] = "x"


def _bad_extras(data: dict) -> None:
    data["speedrun_splits"] = [{"game_id": data["games"][0]["id"]}]


@pytest.mark.parametrize("damage", [_no_name, _no_delta, _not_a_list, _bad_extras])
@pytest.mark.parametrize("replace", [True, False])
def test_a_damaged_save_changes_nothing(mine, save, damage, replace) -> None:
    damage(save)
    before, session = mine.db.export_data(), mine.sessions.current_session_id
    with pytest.raises(LoadFailed):
        mine.progress.load(save, mine.game, replace)
    assert mine.db.export_data() == before
    assert mine.sessions.current_session_id == session
    assert mine.run.running  # still on the clock, not stored as an attempt
    mine.db.add_death_event(mine.game, None, session, 1)  # and it saves again as usual
    other = sqlite3.connect(mine.db.path)
    assert other.execute("SELECT SUM(delta) FROM death_events").fetchone()[0] == 4
    other.close()


def test_replace_keeps_a_copy_and_carries_on(mine, save) -> None:
    loaded = mine.progress.load(save, mine.game, replace=True)
    assert mine.counts() == {"Hades": 7}
    assert loaded.resumed == "Hades" and loaded.run.split_names == ["Margit", "Godrick"]
    assert mine.sessions.current_game_id == loaded.game_id
    assert mine.sessions.get_session_deaths() == 7
    (kept,) = mine.copies()
    data = save_files.read_save(kept)
    assert [g["name"] for g in data["games"]] == ["Elden Ring"]
    assert data[save_files.RESUME_KEY]["run"]  # the run in progress is in the copy


def test_add_keeps_both_and_needs_no_copy(mine, save) -> None:
    mine.progress.load(save, mine.game, replace=False)
    assert mine.counts() == {"Elden Ring": 3, "Hades": 7} and mine.copies() == []


def _full_disk(*_args) -> None:
    raise OSError("disk full")


def test_no_copy_no_replace_and_no_clear(mine, save, monkeypatch) -> None:
    before = mine.db.export_data()
    monkeypatch.setattr(save_files, "write_save", _full_disk)
    with pytest.raises(OSError, match="disk full"):
        mine.progress.load(save, mine.game, replace=True)
    with pytest.raises(OSError, match="disk full"):
        mine.progress.clear(mine.game)
    assert mine.db.export_data() == before and mine.run.running


def test_the_database_failing_midway_puts_the_games_back(mine, save, monkeypatch) -> None:
    real = mine.db.import_data

    def full(data, mode="merge", trial=False):
        if not trial:
            monkeypatch.setattr(mine.db, "_import_extras", _raise_full)
        return real(data, mode, trial)

    def _raise_full(*_args):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(mine.db, "import_data", full)
    with pytest.raises(LoadFailed, match="full"):
        mine.progress.load(save, mine.game, replace=True)
    assert mine.counts() == {"Elden Ring": 3}


@pytest.mark.parametrize("resume", [
    {"game_id": [1], "session_id": {}, "run": 5},
    {"game_id": 1, "game_name": "Hades", "session_id": "x", "run": {"split_names": 3}},
    {"game_id": 1, "game_name": "Hades", "run": {}},
    "nonsense",
])
def test_damaged_progress_still_loads_the_games(mine, save, resume, tmp_path) -> None:
    path = tmp_path / "save.json"
    save_files.write_save(path, {**save, save_files.RESUME_KEY: resume})
    data = save_files.read_save(path)
    assert save_files.describe(data)
    loaded = mine.progress.load(data, mine.game, replace=True)
    assert mine.counts() == {"Hades": 7} and loaded.run is None


def test_clear_keeps_a_copy_that_brings_it_back(mine) -> None:
    before = mine.counts()
    copy_path = mine.progress.clear(mine.game)
    assert mine.counts() == {}
    mine.progress.load(save_files.read_save(copy_path), None, replace=True)
    assert mine.counts() == before
    mine.db.clear_all_data()
    assert mine.progress.clear(None) is None  # nothing to keep a copy of


def test_autosave_skips_when_nothing_changed(mine) -> None:
    first = mine.progress.autosave(mine.game)
    mine.run.controller.timer.toggle_pause()  # a paused clock: nothing moves
    mine.progress.autosave(mine.game)
    assert first.written and not mine.progress.autosave(mine.game).written
    mine.db.add_death_event(mine.game, None, mine.sessions.current_session_id, 1)
    assert mine.progress.autosave(mine.game).written


def test_a_failed_autosave_is_tried_again(mine, monkeypatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(save_files, "write_save", _full_disk)
        with pytest.raises(OSError):
            mine.progress.autosave(mine.game)
    assert mine.progress.autosave(mine.game).written


def test_a_trial_import_leaves_the_data_alone(mine, save) -> None:
    before = mine.db.export_data()
    ids = mine.db.import_data(copy.deepcopy(save), "replace", trial=True)
    assert ids["games"] and mine.db.export_data() == before
