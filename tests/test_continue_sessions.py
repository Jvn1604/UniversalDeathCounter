"""Picking up where you left off: continuing an earlier session."""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.core.session_manager import RESUME_WITHIN  # noqa: E402


@pytest.fixture()
def window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    import src.ui.main_window as mw
    import src.utils.profiles as profiles

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    yield win
    win._quit_app()
    app.processEvents()


def _game(window) -> int:
    db = window._database
    game_id = db.create_game("Elden Ring")
    window._reload_games(select_game_id=game_id)
    return game_id


def test_a_break_of_up_to_16_hours_continues_the_session() -> None:
    assert RESUME_WITHIN == timedelta(hours=16)


# ---------------------------------------------------------------- past sessions
def test_continue_a_past_session_from_home(window, monkeypatch) -> None:
    from src.ui import session_history_window as history

    game = _game(window)
    for _ in range(4):
        window._on_increment()
    old_session = window._session_manager.current_session_id
    window._counter_manager.reset_session()  # a new session at 0
    window._on_increment()
    assert window._counter_manager.get_snapshot().session_deaths == 1

    shown: list[str] = []

    def pick_old(dialog):
        rows = [dialog._sessions_list.item(i) for i in range(dialog._sessions_list.count())]
        shown.extend(item.text() for item in rows)
        ids = [item.data(history._USER_ROLE) for item in rows]
        dialog._sessions_list.setCurrentRow(ids.index(old_session))
        dialog._continue_selected()
        return 1

    monkeypatch.setattr(history.SessionHistoryWindow, "exec", pick_old)
    window._sessions_btn.click()  # the Sessions button next to Undo

    assert window._session_manager.current_session_id == old_session
    snapshot = window._counter_manager.get_snapshot()
    assert (snapshot.session_deaths, snapshot.total_deaths) == (4, 5)
    assert any("now" in text for text in shown)  # the current session is marked
    assert any("4 deaths" in text for text in shown)
    window._on_increment()  # new deaths go into the continued session
    assert window._database.get_session_death_count(old_session) == 5
    assert game == window._counter_manager.current_game_id


def test_the_caption_under_the_big_number_isnt_clipped(window) -> None:
    window.resize(1100, 900)
    window.show()
    caption = window._counter_caption
    assert caption.height() >= caption.fontMetrics().height() + 8
    window.hide()


def test_the_current_session_cant_be_continued_or_deleted(window) -> None:
    from src.ui.session_history_window import SessionHistoryWindow

    game = _game(window)
    window._on_increment()
    current = window._session_manager.current_session_id
    dialog = SessionHistoryWindow(
        window._database, game, parent=window, can_continue=True, current_session_id=current
    )
    dialog._sessions_list.setCurrentRow(0)  # newest first: the current one
    assert not dialog._continue_btn.isEnabled()
    assert not dialog._delete_btn.isEnabled()
    dialog.close()
