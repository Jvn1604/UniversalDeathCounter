"""The player's saved looks: kept, shared as a file, and one per game."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

import src.ui.main_window as mw
import src.utils.profiles as profiles
from src.core.settings import GAME_LOOK, Settings
from src.overlay import look_file, looks
from src.overlay.looks import Look


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "d.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    window = mw.MainWindow()
    yield window
    if window._settings is not None:
        window._settings.reject()
    window._quit_app()


@pytest.fixture()
def picture(tmp_path) -> Path:
    image = QImage(40, 30, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 255, 0, 120))
    image.save(str(tmp_path / "my face.png"))
    return tmp_path / "my face.png"


def _look(**values: str) -> Look:
    return Look("neon", looks.whole(values))


def _settings_page(window):
    window._show_page(mw._PAGE_SETTINGS)
    return window._settings


def test_a_look_is_saved_worn_and_deleted(window, monkeypatch) -> None:
    prefs, settings = window._prefs, _settings_page(window)
    combo = settings._design_combo
    combo.setCurrentIndex(combo.findData("neon"))
    settings._design_accent.set_color("#112233")
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("  Red & \n Blue ", True))
    settings._save_as_look()
    slot = looks.saved_slot("Red & Blue")
    assert combo.currentData() == slot and settings.has_changes()
    assert len(settings._design_picker.cards) == combo.count() == 7
    settings._design_accent.set_color("#445566")  # a change to the look, not to Neon Sign
    assert settings._apply()
    assert (prefs.get("overlay_look"), prefs.get("overlay_design")) == (slot, "neon")

    window._set_overlay_setting("overlay_design", "neon")  # right-click menu
    assert prefs.get("overlay_design_accent") == "#112233" and prefs.get("overlay_look") == ""
    window._set_overlay_setting("overlay_design", slot)
    assert prefs.get("overlay_design_accent") == "#445566"

    settings.reload_if_changed()
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    settings._remove_look()
    assert settings._apply()
    assert slot not in looks.remembered(prefs) and prefs.get("overlay_look") == ""
    assert prefs.get("overlay_design_accent") == "#112233"


def test_a_shared_look_keeps_its_pictures_and_no_paths(tmp_path, picture) -> None:
    look = _look(overlay_picture_skull=str(picture), overlay_picture_frame="hidden",
                 overlay_own_line="try {deaths}", overlay_background_image="C:/gone.png")
    file = tmp_path / "x.dudclook"
    look_file.save_look(file, "Mine", look)
    with zipfile.ZipFile(file) as content:
        assert str(tmp_path) not in content.read("look.json").decode().replace("\\\\", "\\")
        assert "face" not in " ".join(content.namelist()) + content.read("look.json").decode()
    name, opened = look_file.open_look(file, tmp_path / "pictures")
    assert name == "Mine" and opened.design == "neon"
    kept = Path(opened.values.pop("overlay_picture_skull"))
    assert kept.parent == tmp_path / "pictures" and QImage(str(kept)).width() == 40
    assert opened.values["overlay_background_image"] == ""
    assert opened.values["overlay_picture_frame"] == "hidden"
    assert opened.values["overlay_own_line"] == "try {deaths}"


def _file(path: Path, data: object, **entries: bytes) -> Path:
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("look.json", data if isinstance(data, str) else json.dumps(data))
        for name, content in entries.items():
            file.writestr(name, content)
    return path


def test_bad_look_files_are_refused(tmp_path) -> None:
    good = {"kind": "dudc-look", "name": "x", "design": "neon", "values": {}, "pictures": []}
    bad = [
        "{", "[]", {**good, "kind": "other"}, {**good, "design": "gone"},
        {**good, "design": ["neon"]}, {**good, "values": 3}, {**good, "pictures": None},
        {**good, "pictures": ["overlay_picture_skull"]},  # it isn't in the file
        {**good, "name": "x" * 300_000},
    ]
    for number, data in enumerate(bad):
        with pytest.raises(ValueError):
            look_file.open_look(_file(tmp_path / f"{number}.dudclook", data), tmp_path)
    broken = _file(tmp_path / "p.dudclook", {**good, "pictures": ["overlay_picture_skull"]},
                   overlay_picture_skull=b"not a picture")
    with pytest.raises(ValueError):
        look_file.open_look(broken, tmp_path)
    (tmp_path / "text.dudclook").write_text("hello")
    with pytest.raises(ValueError):
        look_file.open_look(tmp_path / "text.dudclook", tmp_path)


def test_a_look_file_cant_reach_other_settings_or_files(tmp_path) -> None:
    file = _file(tmp_path / "x.dudclook", {
        "kind": "dudc-look", "name": "\n", "design": "neon", "pictures": ["../../evil", "theme"],
        "values": {"theme": "light", "overlay_locked": "true", "overlay_opacity": "99",
                   "overlay_picture_skull": "C:/Users/someone/secret.png",
                   "overlay_background_image": "\\\\server\\share\\x.png"},
    })
    name, look = look_file.open_look(file, tmp_path)
    assert name == "Shared Look" and set(look.values) == set(looks.LOOK_KEYS)
    assert look.values["overlay_picture_skull"] == look.values["overlay_background_image"] == ""
    assert float(look.values["overlay_opacity"]) <= 1


def test_adding_a_file_never_replaces_a_look(window, tmp_path, monkeypatch) -> None:
    file = tmp_path / "x.dudclook"
    look_file.save_look(file, "Mine", _look())
    settings = _settings_page(window)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(file), ""))
    settings._add_look()
    settings._add_look()
    assert [looks.saved_name(slot) for slot in settings._looks][-2:] == ["Mine", "Mine 2"]


def test_a_game_uses_its_own_look_and_the_others_the_usual() -> None:
    settings = Settings({"overlay_design": "seal", "overlay_design_accent": "#111111"})
    mine = looks.saved_slot("Mine")
    settings.set("overlay_looks", looks.dump({mine: _look(overlay_design_accent="#222222")}))
    settings.set(GAME_LOOK, mine, 1)
    settings.set(GAME_LOOK, looks.saved_slot("deleted"), 3)
    assert not looks.wear_for_game(settings, 2)
    assert looks.wear_for_game(settings, 1)
    assert settings.get("overlay_design_accent") == "#222222"
    assert not looks.wear_for_game(settings, 1)  # again: nothing to do
    assert looks.wear_for_game(settings, 3)  # its look is gone: the usual one
    assert looks.slot(settings) == "seal"
    assert settings.get("overlay_design_accent") == "#111111"
    assert not looks.wear_for_game(settings, None)


def test_choosing_a_look_for_the_game_in_settings(window) -> None:
    database = window._database
    first, second = database.create_game("Hades & Co"), database.create_game("Celeste")
    window._reload_games(first)
    settings, prefs = _settings_page(window), window._prefs
    settings.reload()
    assert settings._game_look_check.text() == "Always use this look for Hades && Co"
    combo = settings._design_combo
    combo.setCurrentIndex(combo.findData("banner"))
    settings._game_look_check.click()
    assert settings.has_changes() and settings._apply()
    window._reload_games(second)
    assert prefs.get("overlay_design") == "classic" == window._overlay.design
    assert not settings._game_look_check.isChecked()
    window._reload_games(first)
    assert prefs.get("overlay_design") == "banner" == window._overlay.design
    assert settings._game_look_check.isChecked()  # the open page follows
