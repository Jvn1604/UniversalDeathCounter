"""Back Up / Restore Everything: one file, moved to another folder (another PC)."""

from __future__ import annotations

import json
import os
import sqlite3
import zipfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog

import src.ui.main_window as mw
from src.core import full_backup
from src.core.full_backup import back_up, finish_restore, prepare_restore
from src.core.settings import Settings
from src.database.database import Database
from src.utils.profiles import ProfileManager


def _saves(folder: Path, game: str, deaths: int) -> ProfileManager:
    """A saves folder with ``game`` in a profile of its own, and a picture."""
    folder.mkdir()
    manager = ProfileManager(folder)
    Database(manager.db_path("Default")).close()
    manager.create_profile(game)
    manager.set_active(game)
    picture = folder / "backgrounds" / "bg-1.jpg"
    picture.parent.mkdir()
    picture.write_bytes(game.encode())
    (folder / "logs").mkdir()
    (folder / "logs" / "app.log").write_text("private")
    database = Database(manager.db_path(game))
    game_id = database.create_game(game)
    session = database.start_session(game_id)
    for _ in range(deaths):
        database.add_death_event(game_id, None, session, 1)
    settings = Settings(database)
    settings.set("ui_background_image", str(picture))
    settings.set("overlay_looks", json.dumps({"seal": {"picture": str(picture)}}))
    settings.set("obs_password", "hunter2hunter2")
    database.close()
    return manager


def _deaths(manager: ProfileManager, name: str) -> int:
    database = Database(manager.db_path(name))
    try:
        return len(database.export_data()["death_events"])
    finally:
        database.close()


@pytest.fixture()
def pcs(tmp_path):
    return _saves(tmp_path / "old pc", "Hades", 3), _saves(tmp_path / "new pc", "Celeste", 7)


def test_everything_arrives_on_another_pc(pcs, tmp_path) -> None:
    old, new = pcs
    old.create_profile("Never opened")
    file = tmp_path / "all.dudcbackup"
    open_now = Database(old.db_path("Hades"))  # as while the app runs
    open_now.add_death_event(1, None, 1, 1)
    back_up(old.saves_dir, file)
    open_now.close()
    with zipfile.ZipFile(file) as packed:
        assert not [n for n in packed.namelist() if "log" in n or n.endswith(("-wal", "-shm"))]
        assert not any(b"hunter2" in packed.read(n) for n in packed.namelist())

    copy = prepare_restore(file, new.saves_dir)
    assert _deaths(new, "Celeste") == 7  # nothing changes before the next start
    assert finish_restore(new.saves_dir) and not finish_restore(new.saves_dir)

    restored = ProfileManager(new.saves_dir)
    assert restored.list_profiles() == ["Default", "Hades", "Never opened"]
    assert restored.active_profile == "Hades" and _deaths(restored, "Hades") == 4
    assert not (new.saves_dir / "profiles" / "celeste.db").exists()
    database = Database(restored.db_path("Hades"))
    settings = Settings(database)
    picture = Path(settings.get("ui_background_image"))
    look = json.loads(settings.get("overlay_looks"))["seal"]["picture"]
    database.close()
    assert picture == Path(look) == new.saves_dir / "backgrounds" / "bg-1.jpg"
    assert picture.read_bytes() == b"Hades"

    # And back again, from the copy that was made first.
    prepare_restore(copy, new.saves_dir)
    finish_restore(new.saves_dir)
    assert _deaths(ProfileManager(new.saves_dir), "Celeste") == 7


def test_a_restore_cut_short_is_finished_at_the_next_start(pcs, tmp_path, monkeypatch) -> None:
    old, new = pcs
    file = tmp_path / "all.dudcbackup"
    back_up(old.saves_dir, file)
    prepare_restore(file, new.saves_dir)
    real, left = os.replace, [2]

    def dies(source, target):
        left[0] -= 1
        if left[0] < 0:
            raise OSError("power cut")
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(full_backup.os, "replace", dies)
        with pytest.raises(OSError, match="power cut"):
            finish_restore(new.saves_dir)
    assert finish_restore(new.saves_dir)
    assert _deaths(ProfileManager(new.saves_dir), "Hades") == 3


def _repack(source: Path, target: Path, change: dict[str, bytes | None]) -> Path:
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w") as new:
        for name in old.namelist():
            if name not in change:
                new.writestr(name, old.read(name))
        for name, content in change.items():
            if content is not None:
                new.writestr(name, content)
    return target


@pytest.mark.parametrize("change", [
    {"../escaped.json": b"x"}, {"C:/escaped.json": b"x"}, {"a\\..\\..\\b.json": b"x"},
    {"/escaped.json": b"x"}, {"profiles.json": None}, {"backup.json": None},
    {"backup.json": b'{"kind": "other"}'}, {"backup.json": b"[]"},
    {"profiles/hades.db": b"SQLite format 3\0" + b"junk" * 900},
    {"profiles.json": b'{"active": "x", "profiles": {"Default": "../../x.db"}}'},
    {"profiles.json": b'{"active": "x", "profiles": {"Default": "death_counter.db", '
                      b'"x": "../../x.db"}}'},
])
def test_a_bad_file_changes_nothing(pcs, tmp_path, change) -> None:
    old, new = pcs
    good = tmp_path / "all.dudcbackup"
    back_up(old.saves_dir, good)
    bad = _repack(good, tmp_path / "bad.dudcbackup", change)
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ValueError, match="isn't a DUDC backup"):
        prepare_restore(bad, new.saves_dir)
    assert sorted(tmp_path.rglob("*")) == before
    assert not finish_restore(new.saves_dir) and _deaths(new, "Celeste") == 7


def test_a_new_install_with_only_the_default_profile(pcs, tmp_path) -> None:
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    Database(fresh / "death_counter.db").close()
    back_up(fresh, tmp_path / "f.dudcbackup")
    prepare_restore(tmp_path / "f.dudcbackup", pcs[1].saves_dir)
    finish_restore(pcs[1].saves_dir)
    assert ProfileManager(pcs[1].saves_dir).list_profiles() == ["Default"]


def test_a_newer_versions_backup_says_so(pcs, tmp_path) -> None:
    old, new = pcs
    good = tmp_path / "all.dudcbackup"
    back_up(old.saves_dir, good)
    info = {"kind": "dudc-backup", "app_version": "99.0.0", "saves_dir": "x"}
    newer = _repack(good, tmp_path / "n.dudcbackup", {"backup.json": json.dumps(info).encode()})
    with pytest.raises(ValueError, match="Update the app first"):
        prepare_restore(newer, new.saves_dir)


def test_a_failed_backup_keeps_the_older_file(pcs, tmp_path, monkeypatch) -> None:
    file = tmp_path / "all.dudcbackup"
    file.write_bytes(b"older")

    def locked(*_args):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(full_backup, "_database_copy", locked)
    with pytest.raises(sqlite3.OperationalError):
        back_up(pcs[0].saves_dir, file)
    assert file.read_bytes() == b"older" and not list(tmp_path.glob("*.tmp"))


def test_from_the_menu(pcs, tmp_path, monkeypatch) -> None:
    folder, file = pcs[0].saves_dir, tmp_path / "all.dudcbackup"
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (folder,))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(file), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a: (str(file), ""))
    window = mw.MainWindow()
    window._back_up_everything()
    window._on_increment()
    monkeypatch.setattr(window, "_confirm", lambda *_a: False)
    window._restore_everything()
    assert not (folder / ".restore").exists() and not window._closed
    monkeypatch.setattr(window, "_confirm", lambda *_a: True)
    window._restore_everything()
    assert window._closed and finish_restore(folder)
    assert _deaths(ProfileManager(folder), "Hades") == 3  # the 4th came after the backup
    window = mw.MainWindow()
    window.say_restored()
    window._quit_app()
