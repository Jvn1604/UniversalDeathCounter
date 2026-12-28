"""
Saves as players use them: several games each in their own profile, switching
between them, Save Progress in one and Load Save in another, and the
auto-save files of each profile.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.utils import save_files  # noqa: E402


@pytest.fixture()
def window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    import src.ui.main_window as mw
    import src.utils.profiles as profiles

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    monkeypatch.setattr(mw.MainWindow, "_suggest_library_setup", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    yield win
    win._quit_app(confirm=False)
    app.processEvents()


def _add(window, name: str, deaths: int) -> int:
    db = window._database
    game = window._own_profile(db.create_game(name))
    window._reload_games(select_game_id=game)
    for _ in range(deaths):
        window._on_increment()
    return window._counter_manager.current_game_id


def _session_deaths(path: Path) -> int:
    return save_files.read_save(path)[save_files.RESUME_KEY]["session_deaths"]


def _total(window, name: str) -> int:
    db = window._database
    game = next(g["id"] for g in db.get_games() if g["name"] == name)
    return db.get_total_deaths(game)


def test_each_profile_keeps_its_own_auto_save(window) -> None:
    _add(window, "Elden Ring", 3)
    elden_profile = window._profile_manager.active_profile
    elden_save = save_files.autosave_path(window._database.path)
    _add(window, "Hades", 5)  # its own profile: Elden Ring's is saved on the way out
    assert window._profile_manager.active_profile != elden_profile
    hades_save = window._write_progress_autosave()
    assert hades_save is not None and hades_save != elden_save
    assert _session_deaths(elden_save) == 3 and _session_deaths(hades_save) == 5


def test_a_profile_named_like_the_default_database_gets_its_own_auto_save(window) -> None:
    # "death_counter" is the Default profile's file name: their auto-saves mustn't clash.
    window._profile_manager.create_profile("Death Counter")
    default = save_files.autosave_path(window._profile_manager.db_path("Default"))
    named = save_files.autosave_path(window._profile_manager.db_path("Death Counter"))
    assert default != named


def test_a_manual_save_loaded_in_another_profile_never_doubles_the_game(window,
                                                                        tmp_path,
                                                                        monkeypatch) -> None:
    import src.ui.main_window as mw

    _add(window, "Elden Ring", 4)
    target = tmp_path / "elden.json"
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(target), "")))
    window._save_progress()
    data = save_files.read_save(target)
    _add(window, "Hades", 2)
    window._apply_save(data, replace=False)  # Load Save → Add Alongside, from Hades
    # Elden Ring goes back to its own profile, with its 4 deaths, not 8 and not twice.
    assert window._database.get_games()[0]["name"] == "Elden Ring"
    assert _total(window, "Elden Ring") == 4
    names = window._profile_manager.list_profiles()
    assert sum(1 for name in names if "elden" in name.casefold()) == 1
    window._switch_profile(next(n for n in names if "hades" in n.casefold()))
    assert [g["name"] for g in window._database.get_games()] == ["Hades"]
    assert _total(window, "Hades") == 2


def test_replace_keeps_a_copy_and_carries_the_session_on(window, tmp_path,
                                                         monkeypatch) -> None:
    import src.ui.main_window as mw

    _add(window, "Elden Ring", 4)
    target = tmp_path / "elden.json"
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(target), "")))
    window._save_progress()
    for _ in range(6):
        window._on_increment()
    window._apply_save(save_files.read_save(target), replace=True)
    assert window._counter_manager.get_snapshot().session_deaths == 4
    window._on_increment()  # carries on in the loaded session
    assert window._counter_manager.get_snapshot().session_deaths == 5
    folder = save_files.saves_folder(window._database.path)
    assert any(p.name.startswith("before loading") for p in folder.iterdir())
