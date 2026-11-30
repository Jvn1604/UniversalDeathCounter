"""Auto-detect proof (sound, flash), its sensitivity and live score, time played."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.statistics import MAX_GAP_SECONDS, play_time
from src.detection.matchers import (
    OPTION_MATCH_THRESHOLD,
    TEMPLATE_MATCH_THRESHOLD,
    build_matcher,
    match_threshold,
)


def _iso(base: datetime, minutes: float) -> str:
    return (base + timedelta(minutes=minutes)).isoformat()


def test_play_time_counts_gaps_up_to_a_limit() -> None:
    base = datetime(2026, 11, 1, 20, 0, tzinfo=UTC)
    sessions = [
        {"id": 1, "started_at": _iso(base, 0), "ended_at": _iso(base, 60)},
        # Reopened two days later: the two days don't count.
        {"id": 2, "started_at": _iso(base, 120), "ended_at": _iso(base, 3 * 24 * 60)},
    ]
    deaths = [{"session_id": 1, "timestamp": _iso(base, m)} for m in (10, 20, 30)]
    deaths += [{"session_id": 2, "timestamp": _iso(base, 2 * 24 * 60)}]
    seconds, counted = play_time(sessions, deaths)
    assert counted == 4
    assert seconds == 60 * 60 + 2 * MAX_GAP_SECONDS  # session 1 whole, session 2 capped


def test_an_open_session_counts_until_now() -> None:
    base = datetime(2026, 11, 1, 20, 0, tzinfo=UTC)
    sessions = [{"id": 1, "started_at": _iso(base, 0), "ended_at": None}]
    seconds, _deaths = play_time(sessions, [], now=(base + timedelta(minutes=10)).timestamp())
    assert seconds == 600


def test_the_games_threshold_reaches_its_screens() -> None:
    assert match_threshold({}) == TEMPLATE_MATCH_THRESHOLD
    assert match_threshold({OPTION_MATCH_THRESHOLD: 0.7}) == 0.7
    assert match_threshold({OPTION_MATCH_THRESHOLD: 0.1}) == 0.60  # kept sensible
    assert match_threshold({OPTION_MATCH_THRESHOLD: "x"}) == TEMPLATE_MATCH_THRESHOLD
    patch = b"\x01\x00\x02\x00\x00\xff"
    matcher = build_matcher("template", [("[0, 0, 1, 1]", patch)], {OPTION_MATCH_THRESHOLD: 0.7})
    assert matcher._threshold == 0.7 and matcher._shifted == pytest.approx(0.72)


@pytest.fixture()
def window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    import src.ui.main_window as mw
    import src.utils.profiles as profiles

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    monkeypatch.setattr(mw.UpdateChecker, "check_async", lambda self: None)
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    game = win._database.create_game("Lies of P")
    win._database.set_game_detection(game, "C:/Games/LOP.exe", "template")
    win._reload_games(select_game_id=game)
    yield win
    win._quit_app()
    app.processEvents()


def test_an_auto_counted_death_sounds_and_flashes(window, monkeypatch) -> None:
    import src.ui.main_window as mw

    sounds, flashes = [], []
    monkeypatch.setattr(mw, "IS_WINDOWS", False)
    monkeypatch.setattr(mw.QApplication, "beep", staticmethod(lambda: sounds.append(1)))
    monkeypatch.setattr(window._overlay, "flash", lambda: flashes.append(1))
    window._on_death_detected(window._counter_manager.current_game_id)
    assert sounds == [1] and flashes  # (the overlay itself shows one ring per moment)
    before = len(flashes)
    window._detect_sound_check.setChecked(False)
    window._detect_flash_check.setChecked(False)
    window._on_death_detected(window._counter_manager.current_game_id)
    assert sounds == [1] and len(flashes) == before  # both off now
    assert window._counter_manager.get_snapshot().total_deaths == 2


def test_the_slider_saves_the_games_threshold_and_the_score_shows(window) -> None:
    game = window._counter_manager.current_game_id
    window._refresh_detection_page()
    assert window._threshold_slider.value() == 80
    window._threshold_slider.setValue(70)
    assert window._database.get_detection_options(game)[OPTION_MATCH_THRESHOLD] == 0.7
    window._show_match_score(0.74)
    assert "74%" in window._match_label.text() and "counts at 70%" in window._match_label.text()


def test_the_overlay_flashes_only_when_shown(window) -> None:
    overlay = window._overlay
    overlay.flash()
    assert not overlay._flashing  # hidden: nothing to flash
    overlay.show()
    overlay.flash()
    assert overlay._flashing
    overlay._end_flash()
    assert not overlay._flashing
    overlay.hide()


def test_stats_show_time_played_and_deaths_per_hour(window) -> None:
    window._on_increment()
    window._refresh_stats_page()
    assert window._stat_tiles["played"].value.text().endswith("min")
    assert window._stat_tiles["rate"].value.text() in ("–",) or float(
        window._stat_tiles["rate"].value.text()) > 0


_STORE_EXE = r"C:\Program Files\WindowsApps\Studio.Game_1.0.0.0_x64__abc\Game.exe"


def _one_running_game(monkeypatch):
    import src.ui.main_window as mw
    from src.detection.game_window import WindowInfo

    monkeypatch.setattr(mw, "list_windows",
                        lambda: [WindowInfo("Forza Horizon 5", _STORE_EXE, 1920, 1080)])
    monkeypatch.setattr(mw.QInputDialog, "getItem",
                        staticmethod(lambda _p, _t, _l, items, *_a: (items[0], True)))


def test_a_store_game_is_set_from_its_running_window(window, monkeypatch) -> None:
    _one_running_game(monkeypatch)
    game = window._counter_manager.current_game_id
    window._pick_running_game_exe(game)
    assert window._database.get_game_detection(game)["exe_path"] == _STORE_EXE


def test_a_store_game_can_be_added_from_its_running_window(window, monkeypatch) -> None:
    import src.ui.main_window as mw

    _one_running_game(monkeypatch)
    names = []
    monkeypatch.setattr(mw.QInputDialog, "getText", staticmethod(
        lambda _p, _t, _l, text="": (names.append(text) or text, True)))
    monkeypatch.setattr(window, "_suggest_library_setup", lambda *_a: None)
    window._add_running_game()
    assert names == ["Forza Horizon 5"]  # the window's title as the name
    game = window._counter_manager.current_game_id
    assert window._database.get_game(game)["name"] == "Forza Horizon 5"
    assert window._database.get_game_detection(game)["exe_path"] == _STORE_EXE


def test_no_running_game_says_what_to_do(window, monkeypatch) -> None:
    import src.ui.main_window as mw

    said = []
    monkeypatch.setattr(mw, "list_windows", lambda: [])
    monkeypatch.setattr(mw.QMessageBox, "information",
                        staticmethod(lambda _p, _t, text: said.append(text)))
    assert window._choose_running_game() is None and "Start the game" in said[0]
