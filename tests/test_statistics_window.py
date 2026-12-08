"""Statistics charts are painted by hand: they render with and without data."""

from __future__ import annotations

from src.core.statistics import StatisticsService
from src.database.database import Database
from src.ui.statistics_window import StatisticsWindow, _Chart, _nice_step


def test_nice_step_gives_whole_ticks():
    assert [_nice_step(p) for p in (1, 4.4, 7.7, 11, 30, 330)] == [1, 2, 2, 5, 10, 100]


def test_charts_paint_empty_and_full(tmp_path):
    database = Database(tmp_path / "test.db")
    game = database.create_game("Test")
    window = StatisticsWindow(database, StatisticsService(database), game, "Test")
    session = database.start_session(game)
    boss = database.create_boss(game, "A boss with a rather long name")
    for _ in range(3):
        database.add_death_event(game, boss, session, 1)
    full = StatisticsWindow(database, StatisticsService(database), game, "Test")
    for dialog in (window, full):
        charts = dialog.findChildren(_Chart)
        assert len(charts) == 3
        for chart in charts:
            chart.resize(400, 300)
            assert not chart.grab().isNull()
    assert "3" in full.findChildren(_Chart)[0].accessibleName()
