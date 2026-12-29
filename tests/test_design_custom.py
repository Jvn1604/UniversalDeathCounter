"""Drawn overlay designs: the ticked lines, the player's own pictures and backgrounds."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

import src.ui.main_window as mw
import src.utils.profiles as profiles
from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.designs import PARTS, is_design, render_png, swappable_parts
from src.overlay.look import OverlayLook
from src.overlay.overlay_window import OverlayWindow

DRAWN = ("seal", "neon", "tombstone", "banner", "hud")
SNAPSHOT = CounterSnapshot("Elden Ring", "Margit", 7, 47)
NO_LINES = {f"overlay_show_{line}": "false" for line in ("game", "boss", "caption", "stats")}


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def green(tmp_path) -> str:
    image = QImage(60, 60, QImage.Format.Format_ARGB32)
    image.fill(QColor("#00ff00"))
    path = tmp_path / "green.png"
    image.save(str(path))
    return str(path)


def _look(design: str, **settings: str) -> OverlayLook:
    return OverlayLook.from_settings(
        Settings({"overlay_design": design, **settings})).showing(SNAPSHOT)


def _window(design: str, **settings: str) -> QImage:
    overlay = OverlayWindow()
    overlay.apply_display_settings(Settings({"overlay_design": design, **settings}))
    overlay.update_counters(SNAPSHOT)
    return overlay.grab().toImage()


def _page(look: OverlayLook) -> QImage:
    return QImage.fromData(render_png(
        look.design, look.count_style.word, look.number, skull=look.show_skull,
        style=look.design_style, lines=look.stream_lines()))


def _greens(image: QImage) -> int:
    return sum(image.pixelColor(x, y) == QColor("#00ff00")
               for x in range(0, image.width(), 3) for y in range(0, image.height(), 3))


@pytest.mark.parametrize("design", DRAWN)
def test_every_show_option_works_in_every_design(design) -> None:
    for line in ("game", "boss", "caption", "stats"):
        shown = {**NO_LINES, f"overlay_show_{line}": "true"}
        assert _window(design, **shown).size() != _window(design, **NO_LINES).size(), line
        with_line, without = _look(design, **shown), _look(design, **NO_LINES)
        assert _page(with_line).height() > _page(without).height(), line  # OBS too
        assert with_line.stream_state(True)["frame"] != without.stream_state(True)["frame"], line


@pytest.mark.parametrize("design", DRAWN)
def test_every_part_can_be_your_picture_or_hidden(design, green) -> None:
    own = _page(_look(design, **NO_LINES))
    for part in ("skull", *swappable_parts(design)):
        key = f"overlay_picture_{part}"
        assert _greens(_page(_look(design, **NO_LINES, **{key: green}))) > 20, part
        gone = _page(_look(design, **NO_LINES, **{key: green + "-deleted"}))
        assert gone == own, part  # a missing picture: the design's own again
        if part != "skull":
            assert _page(_look(design, **NO_LINES, **{key: "hidden"})) != own, part


def test_the_classic_card_takes_a_skull_picture_too(green) -> None:
    assert _greens(_window("classic", overlay_picture_skull=green)) > 20
    assert _greens(_window("classic")) == 0
    changed = _look("classic", overlay_picture_skull=green).stream_state(True)["skull"]
    assert changed != _look("classic").stream_state(True)["skull"]
    assert "green" not in changed  # the file's name stays private


@pytest.mark.parametrize("design", DRAWN)
def test_a_picture_behind_every_design(design, green) -> None:
    behind = {"overlay_design_bg_mode": "image", "overlay_background_image": green,
              "overlay_opacity": "1.0", **NO_LINES}
    assert _greens(_window(design)) == 0  # nothing behind unless chosen
    assert _greens(_window(design, **behind)) > 50
    state = _look(design, **behind).stream_state(True)
    assert state["image"] and state["frame"]
    # The picture fades, not the design on it.
    assert _look(design, **{**behind, "overlay_opacity": "0.4"}).art_opacity == 1.0
    # The classic card's own background isn't put behind a design.
    assert _look(design, overlay_bg_mode="chroma").background == "transparent"


def test_own_text_on_the_seal_and_the_stone() -> None:
    assert _page(_look("seal", overlay_seal_text="RIP")) != _page(_look("seal"))
    assert _page(_look("tombstone", overlay_stone_text="Git gud")) != _page(_look("tombstone"))


def test_a_long_name_stays_inside_the_picture() -> None:
    look = _look("seal").showing(CounterSnapshot("A Very Long Game Name " * 6, "Boss " * 40, 1, 1))
    image = _page(look)
    assert image.width() == 760
    assert all(image.pixelColor(x, y).alpha() == 0
               for x in (0, 759) for y in range(0, 90, 3))


@pytest.fixture()
def start(tmp_path, monkeypatch, app):
    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    monkeypatch.setattr(mw.UpdateChecker, "check_async", lambda self: None)
    windows = []

    def _start():
        windows.append(mw.MainWindow())
        return windows[-1]

    yield _start
    for window in windows:
        window._quit_app()
    app.processEvents()


def test_a_design_already_on_a_stream_keeps_its_look_after_the_update(start) -> None:
    window = start()
    prefs = window._prefs
    assert prefs.get("overlay_show_game")  # a new player: all lines
    window._database.delete_setting("overlay_design_bg_mode")  # as saved by 3.0.6
    prefs.set("overlay_design", "neon")
    window._apply_saved_settings()
    assert not prefs.get("overlay_show_game") and not prefs.get("overlay_show_stats")
    prefs.set("overlay_show_game", True)
    window._apply_saved_settings()
    assert prefs.get("overlay_show_game")  # only once


def test_settings_show_only_what_the_design_uses(start, green) -> None:
    window = start()
    window._show_page(mw._PAGE_SETTINGS)
    settings = window._settings
    combo, images = settings._design_combo, settings._part_images
    for index in range(combo.count()):
        combo.setCurrentIndex(index)
        design = combo.currentData()
        page = settings._look_forms[0].parentWidget()
        behind = settings._look_forms[1].parentWidget()
        for part, _label in PARTS:
            assert images[part].isVisibleTo(page) == (part in swappable_parts(design))
        assert images["skull"].isVisibleTo(page)
        assert settings._bg_mode_combo.isVisibleTo(behind) != is_design(design)
        assert settings._design_bg_combo.isVisibleTo(behind) == is_design(design)
    combo.setCurrentIndex(combo.findData("seal"))
    images["seal"].set_path(green)
    settings._opacity_spin.setValue(1.0)
    assert settings._design_bg_combo.currentData() == "transparent"
    settings._overlay_image.set_path(green)  # choosing an image shows it
    assert settings._design_bg_combo.currentData() == "image"
    settings.reject()
    assert settings._design_bg_combo.currentData() == "transparent"
    combo.setCurrentIndex(combo.findData("seal"))
    images["seal"].set_path(green)
    settings._opacity_spin.setValue(1.0)
    assert settings.has_changes()
    settings._save()
    assert window._overlay.design_style.picture("seal") == green
    assert _greens(window._overlay.grab().toImage()) > 20
