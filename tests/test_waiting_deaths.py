"""Deaths counted while another program holds the data file: shown at once, saved later."""

from __future__ import annotations

import sqlite3
import time

import pytest

import src.core.counter_manager as counter_manager
from src.core.counter_manager import CounterManager
from src.core.session_manager import SessionManager
from src.database.database import Database
from tests.test_main_window import window  # noqa: F401 (a fixture)


@pytest.fixture()
def counter(tmp_path):
    database = Database(tmp_path / "d.db")
    counter = CounterManager(database, SessionManager(database))
    counter.set_current_game(database.create_game("Sekiro"), "Sekiro")
    yield counter
    database.close()


@pytest.fixture()
def lock(tmp_path):
    """Another program holding a data file until it lets go."""
    opened = []

    def hold(path) -> sqlite3.Connection:
        other = sqlite3.connect(path)
        other.execute("BEGIN IMMEDIATE")
        opened.append(other)
        return other

    yield hold
    for other in opened:
        other.close()


def _saved(database: Database) -> list[tuple]:
    rows = database._connection.execute(
        "SELECT game_id, boss_id, delta, timestamp FROM death_events ORDER BY id")
    return [tuple(row) for row in rows]


def test_deaths_on_a_locked_file_count_at_once_and_are_saved_in_order(
    counter, lock, monkeypatch
) -> None:
    database = counter._database
    sekiro = counter.current_game_id
    boss = database.create_boss(sekiro, "Genichiro")
    counter.set_current_boss(boss, "Genichiro")
    times = iter(["2026-01-01T10:00:00+00:00", "2026-01-01T10:00:05+00:00",
                  "2026-01-01T10:00:09+00:00"])
    monkeypatch.setattr(counter_manager, "utc_now_iso", lambda: next(times))
    other = lock(database.path)

    started = time.monotonic()
    snapshot = counter.increment()
    assert time.monotonic() - started < 2  # it was 11 seconds
    assert (snapshot.session_deaths, snapshot.total_deaths, snapshot.boss_deaths) == (1, 1, 1)
    counter.increment()
    assert counter.decrement().total_deaths == 1
    assert counter.waiting == 3
    assert not counter.save_waiting()

    other.rollback()
    assert counter.save_waiting()
    assert counter.waiting == 0
    assert _saved(database) == [(sekiro, boss, 1, "2026-01-01T10:00:00+00:00"),
                                (sekiro, boss, 1, "2026-01-01T10:00:05+00:00"),
                                (sekiro, boss, -1, "2026-01-01T10:00:09+00:00")]
    assert counter.get_snapshot().total_deaths == 1


def test_undo_takes_back_a_waiting_death_first(counter, lock) -> None:
    counter.increment()  # saved
    other = lock(counter._database.path)
    counter.increment()
    assert counter.undo().total_deaths == 1
    assert counter.waiting == 0
    with pytest.raises(sqlite3.OperationalError):
        counter.undo()  # the saved one can't be taken back now
    assert counter.get_snapshot().total_deaths == 1
    other.rollback()
    assert counter.undo().total_deaths == 0


def test_waiting_deaths_stay_with_their_own_game(counter, lock) -> None:
    database, sekiro = counter._database, counter.current_game_id
    other = lock(database.path)
    counter.increment()
    other.rollback()
    counter.set_current_game(database.create_game("Nioh"), "Nioh")  # before the next try
    assert counter.get_snapshot().total_deaths == 0
    counter.increment()  # saves the older one too
    assert counter.waiting == 0
    assert (database.get_total_deaths(sekiro), counter.get_snapshot().total_deaths) == (1, 1)


def test_setting_an_exact_count_includes_waiting_deaths(counter, lock) -> None:
    other = lock(counter._database.path)
    counter.increment()
    other.rollback()
    assert counter.set_total_count(10).total_deaths == 10
    assert counter.waiting == 0


def test_a_waiting_death_whose_game_was_deleted_blocks_nothing(counter, lock) -> None:
    database = counter._database
    other = lock(database.path)
    counter.increment()
    other.rollback()
    database.delete_game(counter.current_game_id)
    assert counter.save_waiting()
    assert _saved(database) == []


def _deaths_in(path) -> list[tuple]:
    file = sqlite3.connect(path)
    rows = file.execute("SELECT game_id, delta FROM death_events").fetchall()
    file.close()
    return rows


def _play(window) -> int:  # noqa: F811
    game = window._database.create_game("Sekiro")
    window._reload_games()
    assert window._counter_manager.current_game_id == game
    return game


def test_the_window_shows_a_waiting_death_and_saves_it(window, lock) -> None:  # noqa: F811
    game = _play(window)
    window._bell.add = lambda text, *_: notes.append(text)
    notes: list[str] = []
    other = lock(window._database.path)
    window._on_death_detected(game)
    assert window._counter_label.text() == "1"
    assert "auto-counted" in window._detect_last_label.text()
    assert window._waiting_timer.isActive()
    window._save_waiting_deaths()
    assert notes == []
    window._waiting_since -= 30
    window._save_waiting_deaths()
    window._save_waiting_deaths()
    assert len(notes) == 1 and "1 count isn't saved yet" in notes[0]
    other.rollback()
    window._save_waiting_deaths()
    assert not window._waiting_timer.isActive()
    assert window._database.get_total_deaths(game) == 1


def test_a_detected_death_that_cant_be_counted_gives_no_sign_that_it_was(
    window, monkeypatch  # noqa: F811
) -> None:
    game = _play(window)
    signs: list[int] = []
    monkeypatch.setattr(window, "_death_feedback", lambda: signs.append(1))

    def broken(**_event) -> None:
        raise sqlite3.DatabaseError("disk full")

    monkeypatch.setattr(window._database, "add_death_event", broken)
    window._on_death_detected(game)
    assert signs == [] and "auto-counted" not in window._detect_last_label.text()
    assert window._counter_manager.waiting == 0


def test_switching_profiles_saves_what_waits_or_stays(window, lock) -> None:  # noqa: F811
    game = _play(window)
    first = window._database.path
    window._profiles.create("Nioh")
    other = lock(first)
    window._on_increment()
    with window._database.waiting_at_most(0.05), pytest.raises(sqlite3.OperationalError):
        window._switch_profile("Nioh")
    assert window._database.path == first and window._counter_manager.waiting == 1
    other.rollback()
    window._switch_profile("Nioh")
    assert window._database.path != first
    assert _deaths_in(first) == [(game, 1)]


@pytest.mark.parametrize("freed", [True, False])
def test_closing_saves_what_waits_or_says_it_isnt_saved(
    window, lock, monkeypatch, freed  # noqa: F811
) -> None:
    import src.ui.main_window as mw

    game, path = _play(window), window._database.path
    told: list[str] = []
    other = lock(path)
    monkeypatch.setattr(mw.QMessageBox, "warning",
                        lambda _parent, _title, text: told.append(text))
    window._on_increment()
    if freed:
        other.rollback()
    with window._database.waiting_at_most(0.05):
        window._quit_app(confirm=False)
        assert window._closed
        window._database._connect()  # for the fixture and waiting_at_most, after the close
    assert _deaths_in(path) == ([(game, 1)] if freed else [])
    assert [t[:19] for t in told] == ([] if freed else ["1 count isn't saved"])
