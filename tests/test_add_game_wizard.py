"""Adding a game step by step: Store games from their window, games without a death screen."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_STORE_EXE = r"C:\Program Files\WindowsApps\Studio.Game_1.0.0.0_x64__abc\Game.exe"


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
    yield win
    win._quit_app()
    app.processEvents()


def _run_wizard(monkeypatch, steps):
    """Answer the wizard with ``steps(wizard)`` instead of waiting for clicks."""
    import src.ui.main_window as mw

    def run(wizard):
        steps(wizard)
        return wizard.result()

    monkeypatch.setattr(mw.AddGameWizard, "exec", run)


def test_a_store_game_is_added_from_its_window_and_learns_the_death_screen(
        window, monkeypatch) -> None:
    import src.ui.main_window as mw
    from src.detection.game_window import WindowInfo
    from src.ui.add_game_wizard import SOURCE_STORE
    from src.utils.constants import DETECTION_MODE_TEMPLATE

    monkeypatch.setattr(mw, "list_windows",
                        lambda: [WindowInfo("Forza Horizon 5", _STORE_EXE, 1920, 1080)])
    suggested = []
    monkeypatch.setattr(window, "_suggest_library_setup", lambda *a: suggested.append(a))

    def steps(wizard):
        wizard._on_source(SOURCE_STORE)
        assert wizard._pages.currentIndex() == 1 and not wizard._next.isEnabled()
        wizard._running.refresh()
        wizard._running.list.setCurrentRow(0)
        wizard._next.click()  # Use This Game
        assert wizard._name_edit.text() == "Forza Horizon 5"
        wizard._next.click()  # Add Game (a death screen is the default)

    _run_wizard(monkeypatch, steps)
    window._open_add_game_wizard()
    game = window._counter_manager.current_game_id
    db = window._database
    assert db.get_game(game)["name"] == "Forza Horizon 5"
    detection = db.get_game_detection(game)
    assert detection["exe_path"] == _STORE_EXE and detection["mode"] == DETECTION_MODE_TEMPLATE
    assert suggested  # the library or "teach it your death screen" comes next


def test_a_game_without_a_death_screen_counts_with_a_key(window, monkeypatch) -> None:
    import src.ui.main_window as mw
    from src.ui.add_game_wizard import DEATH_KEYS, SOURCE_EXE
    from src.utils.constants import DETECTION_MODE_OFF

    monkeypatch.setattr(mw.QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (r"C:\Games\Hades\Hades.exe", "")))

    def steps(wizard):
        wizard._on_source(SOURCE_EXE)
        assert wizard._name_edit.text()  # named after the .exe
        wizard._name_edit.setText("Hades")
        wizard._picker.set_method(DEATH_KEYS)
        wizard._next.click()

    _run_wizard(monkeypatch, steps)
    window._open_add_game_wizard()
    game = window._counter_manager.current_game_id
    assert window._database.get_game(game)["name"] == "Hades"
    assert window._database.get_game_detection(game)["mode"] == DETECTION_MODE_OFF
    assert window._pages.currentIndex() == mw._PAGE_COUNTER
    assert window._detection(game).death_method == DEATH_KEYS


def test_health_bar_and_save_file_open_their_set_up(window, monkeypatch) -> None:
    import src.ui.main_window as mw
    from src.ui.add_game_wizard import DEATH_HEALTH, DEATH_SAVE, SOURCE_DISPLAY
    from src.utils.constants import DETECTION_MODE_HEALTH

    opened = []
    monkeypatch.setattr(window, "_open_auto_detect_window", lambda: opened.append("detect"))
    monkeypatch.setattr(window, "_choose_save_file", lambda: opened.append("save"))

    def steps(wizard):
        wizard._on_source(SOURCE_DISPLAY)
        wizard._name_edit.setText("Cloud Game")
        wizard._picker.set_method(DEATH_HEALTH)
        wizard._next.click()

    _run_wizard(monkeypatch, steps)
    window._open_add_game_wizard()
    game = window._counter_manager.current_game_id
    assert window._database.get_game_detection(game)["mode"] == DETECTION_MODE_HEALTH
    assert opened == ["detect"] and window._pages.currentIndex() == mw._PAGE_DETECTION
    assert window._detection(game).death_method == DEATH_HEALTH

    window._apply_death_method(game, DEATH_SAVE)  # Detection page → No Death Screen?
    assert opened[-1] == "save"


def test_cancelling_adds_nothing(window, monkeypatch) -> None:
    _run_wizard(monkeypatch, lambda wizard: wizard.reject())
    window._open_add_game_wizard()
    assert window._database.get_games() == []


def test_no_window_is_picked_by_itself(window) -> None:
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication

    from src.detection.game_window import WindowInfo
    from src.ui.add_game_wizard import SOURCE_STORE, AddGameWizard

    wizard = AddGameWizard("F9", lambda: [WindowInfo("Chrome", "C:/chrome.exe", 800, 600)], window)
    wizard._on_source(SOURCE_STORE)
    games = wizard._running
    games.refresh()
    QApplication.sendEvent(games.list, QFocusEvent(QFocusEvent.Type.FocusIn))
    assert games.selected() is None and not wizard._next.isEnabled()
    games.list.setCurrentRow(0)
    assert wizard._next.isEnabled()


def test_the_rarer_ways_wait_behind_a_click(window) -> None:
    from src.ui.add_game_wizard import DEATH_LOG, DEATH_SAVE, DeathMethodPicker

    picker = DeathMethodPicker("F9", window)
    assert picker._buttons[DEATH_LOG].isHidden()
    picker.set_method(DEATH_SAVE)  # a game that already uses one shows it
    assert not picker._buttons[DEATH_SAVE].isHidden() and picker.method() == DEATH_SAVE
