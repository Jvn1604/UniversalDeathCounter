"""Unit tests for the SQLite database access layer."""

from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.database import Database, is_locked  # noqa: E402


@pytest.fixture()
def db(tmp_path) -> Database:
    """Provide a fresh, isolated Database backed by a temp file."""
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def test_create_and_get_game(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    games = db.get_games()
    assert len(games) == 1
    assert games[0]["name"] == "Sekiro"
    assert games[0]["id"] == game_id


def test_duplicate_game_name_raises(db: Database) -> None:
    db.create_game("Sekiro")
    with pytest.raises(sqlite3.IntegrityError):
        db.create_game("Sekiro")


def test_delete_game_cascades_to_bosses(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    db.create_boss(game_id, "Genichiro")
    db.delete_game(game_id)
    assert db.get_games() == []


def test_create_boss_and_list(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    db.create_boss(game_id, "Genichiro")
    db.create_boss(game_id, "Owl")
    bosses = db.get_bosses(game_id)
    assert {b["name"] for b in bosses} == {"Genichiro", "Owl"}


def test_death_event_increment_and_total(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    boss_id = db.create_boss(game_id, "Genichiro")
    session_id = db.start_session(game_id)

    db.add_death_event(game_id, boss_id, session_id, +1)
    db.add_death_event(game_id, boss_id, session_id, +1)
    db.add_death_event(game_id, boss_id, session_id, +1)

    assert db.get_total_deaths(game_id) == 3
    assert db.get_boss_deaths(boss_id) == 3
    assert db.get_session_death_count(session_id) == 3


def test_undo_removes_last_event(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    session_id = db.start_session(game_id)
    db.add_death_event(game_id, None, session_id, +1)
    db.add_death_event(game_id, None, session_id, +1)

    removed = db.remove_last_event(session_id)
    assert removed is True
    assert db.get_total_deaths(game_id) == 1


def test_undo_on_empty_session_returns_false(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    session_id = db.start_session(game_id)
    assert db.remove_last_event(session_id) is False


def test_reset_total(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    session_id = db.start_session(game_id)
    db.add_death_event(game_id, None, session_id, +1)
    db.add_death_event(game_id, None, session_id, +1)

    db.reset_total(game_id)
    assert db.get_total_deaths(game_id) == 0


def test_settings_round_trip(db: Database) -> None:
    db.set_setting("theme", "light")
    assert db.get_setting("theme") == "light"
    assert db.get_setting("nonexistent", "fallback") == "fallback"


def test_boss_death_totals_ordering(db: Database) -> None:
    game_id = db.create_game("Sekiro")
    boss_a = db.create_boss(game_id, "Genichiro")
    boss_b = db.create_boss(game_id, "Owl")
    session_id = db.start_session(game_id)

    db.add_death_event(game_id, boss_a, session_id, +1)
    db.add_death_event(game_id, boss_b, session_id, +1)
    db.add_death_event(game_id, boss_b, session_id, +1)

    totals = db.get_boss_death_totals(game_id)
    assert totals[0]["name"] == "Owl"
    assert totals[0]["total"] == 2


def test_saves_append_to_a_wal_and_survive_reopening(tmp_path) -> None:
    path = tmp_path / "death_counter.db"
    first = Database(path)
    assert first._connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    game = first.create_game("Sekiro")
    first.close()
    assert not path.with_name(path.name + "-wal").exists()  # folded back in on close
    second = Database(path)
    assert second.get_game(game)["name"] == "Sekiro"
    second.close()


def test_a_death_is_tried_again_on_a_new_connection(tmp_path) -> None:
    """The retry never ran: closing the old connection's cursor raised another error."""
    database = Database(tmp_path / "d.db")
    game = database.create_game("Wuchang")
    session = database.start_session(game)
    database._connection.execute("PRAGMA query_only = 1")  # this connection can't write any more
    database.add_death_event(game, None, session, 1)
    assert database.get_total_deaths(game) == 1
    database.close()


def test_a_locked_file_is_waited_for_once_and_only_as_long_as_asked(tmp_path) -> None:
    database = Database(tmp_path / "d.db")
    game = database.create_game("Wuchang")
    session = database.start_session(game)
    other = sqlite3.connect(tmp_path / "d.db")
    other.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    with database.waiting_at_most(0.1), pytest.raises(sqlite3.OperationalError) as error:
        database.add_death_event(game, None, session, 1)
    assert is_locked(error.value)
    assert time.monotonic() - started < 2  # not the usual 5 s, nor twice
    assert database._connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    other.close()
    database.close()


@pytest.mark.parametrize("text", [b"CREATE TABLE games", b"delta INTEGER"])
def test_a_file_damaged_into_unreadable_text_is_set_aside(tmp_path, text) -> None:
    """SQLite names the damaged part in its error; not valid text, it stopped the app opening."""
    path = tmp_path / "d.db"
    database = Database(path)
    database.create_game("Sekiro")
    database.close()
    raw = path.read_bytes()
    assert text in raw
    path.write_bytes(raw.replace(text, text[:7] + b"\xd4\xff" + text[9:]))
    database = Database(path)
    assert database.get_games() == []
    assert Database.damaged.pop(path).exists()  # kept under another name
    database.close()


def test_a_broken_connection_does_not_lose_deaths(tmp_path) -> None:
    """A player's connection failed every write for a minute: 33 counts were lost."""
    class Broken:
        def __init__(self, real) -> None:
            self._real = real

        def __getattr__(self, name):
            return getattr(self._real, name)

        def cursor(self):
            raise sqlite3.OperationalError("cannot open savepoint - SQL statements in progress")

    database = Database(tmp_path / "d.db")
    game = database.create_game("Wuchang")
    session = database.start_session(game)
    database._connection = Broken(database._connection)
    real_cursor = Broken.cursor

    class Cursor:
        def execute(self, *_args):
            real_cursor(None)

        def close(self) -> None:
            pass

    Broken.cursor = lambda self: Cursor()
    database.add_death_event(game, None, session, 1)
    database.add_death_event(game, None, session, 1)
    assert database.get_total_deaths(game) == 2
    database.close()


@pytest.mark.parametrize("damage", [
    lambda data: b"not a database" * 500,
    lambda data: data[: len(data) // 2 // 4096 * 4096],
])
def test_a_damaged_database_is_kept_aside_and_the_app_can_open(tmp_path, damage) -> None:
    path = tmp_path / "d.db"
    database = Database(path)
    database.create_game("Wuchang")
    database.close()
    damaged = damage(path.read_bytes())
    path.write_bytes(damaged)
    database = Database(path)
    try:
        assert database.get_games() == []
        assert Database.damaged.pop(path).read_bytes() == damaged  # nothing thrown away
        database.create_game("Lies of P")
    finally:
        database.close()


def test_a_locked_database_is_not_taken_for_a_damaged_one(tmp_path, monkeypatch) -> None:
    path = tmp_path / "d.db"
    Database(path).close()

    def locked(self) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Database, "_create_schema", locked)
    with pytest.raises(sqlite3.OperationalError):
        Database(path)
    assert [p.name for p in tmp_path.glob("*damaged*")] == []
