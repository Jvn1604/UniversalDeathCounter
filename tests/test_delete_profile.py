"""Deleting a profile from the GAME box: asked first, and a copy is kept."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QInputDialog

import src.ui.main_window as mw
import src.utils.profiles as profiles


@pytest.fixture()
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    window = mw.MainWindow()
    yield window
    window._quit_app()


def _choose_delete(window, monkeypatch, name: str, *answers: bool) -> list[str]:
    """Pick the box's delete entry and ``name``; returns what was offered first."""
    offered, left = [], list(answers)

    def pick(_parent, _title, _label, names, current, _editable):
        offered.append(names[current])
        return name, True

    monkeypatch.setattr(QInputDialog, "getItem", pick)
    monkeypatch.setattr(window, "_confirm", lambda *_a: left.pop(0))
    box = window._profile_combo
    window._on_profile_box(box.findData(mw._DELETE_PROFILE_SENTINEL))
    assert not left
    return offered


def _play(window, name: str) -> None:
    window._profiles.create(name)
    window._switch_profile(name)
    window._reload_games(window._database.create_game(name))
    window._on_increment()


def test_the_open_profile_is_deleted_and_a_copy_kept(window, tmp_path, monkeypatch) -> None:
    box = window._profile_combo
    assert box.findData(mw._DELETE_PROFILE_SENTINEL) == -1  # nothing to delete yet
    _play(window, "Hades")
    file = window._profile_manager.db_path("Hades")

    assert _choose_delete(window, monkeypatch, "Hades", False) == ["Hades"]
    assert file.exists() and window._profile_manager.active_profile == "Hades"  # cancelled

    _choose_delete(window, monkeypatch, "Hades", True)
    assert not file.exists() and window._profile_manager.active_profile == "Default"
    assert box.findData("Hades") == -1 == box.findData(mw._DELETE_PROFILE_SENTINEL)
    copy, = (tmp_path / "Saved Progress").glob("Before deleting hades *.json")
    data = json.loads(copy.read_text(encoding="utf-8"))
    assert data["games"][0]["name"] == "Hades" and len(data["death_events"]) == 1


def test_no_copy_no_delete(window, monkeypatch) -> None:
    _play(window, "Hades")
    file = window._profile_manager.db_path("Hades")
    said = []
    monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a, **_k: said.append(a[2]))

    def full(*_args):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("src.core.game_profiles.save_files.write_save", full)
        _choose_delete(window, monkeypatch, "Hades", True)
    assert file.exists() and "Hades" in window._profile_manager.list_profiles()
    assert "disk full" in said[-1]


def test_a_damaged_profile_can_be_deleted(window, monkeypatch) -> None:
    window._profiles.create("Broken")
    window._rebuild_profile_menu()
    file = window._profile_manager.db_path("Broken")
    file.write_bytes(b"not a database" * 500)
    _choose_delete(window, monkeypatch, "Broken", True)
    assert not file.exists() and "Broken" not in window._profile_manager.list_profiles()
