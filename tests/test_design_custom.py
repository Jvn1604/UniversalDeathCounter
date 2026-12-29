"""Drawn overlay designs: the ticked lines, the player's own pictures and backgrounds."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import src.ui.main_window as mw
import src.utils.profiles as profiles
from src.core.counter_manager import CounterSnapshot
from src.core.settings import GAME_LOOK, TABLE, Settings
from src.overlay import looks
from src.overlay.designs import PARTS, is_design, part_places, render_png, swappable_parts
from src.overlay.designs.drawing import layout_text, parse_layout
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
    for key in ("overlay_design_bg_mode", "overlay_looks"):  # as saved by 3.0.6
        window._database.delete_setting(key)
    prefs.set("overlay_design", "neon")
    window._apply_saved_settings()
    assert not prefs.get("overlay_show_game") and not prefs.get("overlay_show_stats")
    prefs.set("overlay_show_game", True)
    window._apply_saved_settings()
    assert prefs.get("overlay_show_game")  # only once


def test_each_design_keeps_its_own_look(start, green) -> None:
    window = start()
    prefs, menu = window._prefs, window._set_overlay_setting
    menu("overlay_design", "neon")
    prefs.set("overlay_picture_skull", green)
    prefs.set("overlay_design_accent", "#112233")
    menu("overlay_design", "seal")
    assert prefs.get("overlay_picture_skull") == "" == prefs.get("overlay_design_accent")
    prefs.set("overlay_design_accent", "#445566")
    menu("overlay_design", "neon")
    assert prefs.get("overlay_picture_skull") == green
    assert prefs.get("overlay_design_accent") == "#112233"

    window._show_page(mw._PAGE_SETTINGS)  # and the same in Settings, saved together
    settings = window._settings
    combo = settings._design_combo
    assert settings._design_accent.color() == "#112233"
    combo.setCurrentIndex(combo.findData("seal"))
    assert settings._design_accent.color() == "#445566"
    settings._design_accent.set_color("#778899")
    combo.setCurrentIndex(combo.findData("hud"))
    assert settings._design_accent.color() == ""
    assert settings._apply()
    assert prefs.get("overlay_design") == "hud" and prefs.get("overlay_design_accent") == ""
    menu("overlay_design", "seal")
    assert prefs.get("overlay_design_accent") == "#778899"


def test_an_update_gives_every_design_the_look_the_player_had(start) -> None:
    window = start()
    window._prefs.set("overlay_design_accent", "#abcdef")
    window._database.delete_setting("overlay_looks")
    window._apply_saved_settings()
    window._set_overlay_setting("overlay_design", "banner")
    assert window._prefs.get("overlay_design_accent") == "#abcdef"


def test_damaged_looks_are_ignored() -> None:
    for text in ("{", "[]", '{"seal": 5}', '{"seal": {"design": "gone", "values": {}}}',
                 '{"seal": {"design": "seal", "values": [1]}}'):
        assert looks.remembered(Settings({"overlay_looks": text}))["seal"].design == "seal"


def test_every_overlay_setting_belongs_to_a_look() -> None:
    """A new look setting must not be forgotten: it would leak between designs."""
    of_the_window = {"overlay_always_on_top", "overlay_locked", "overlay_click_through",
                     "overlay_counter_source", "overlay_design", "overlay_looks",
                     "overlay_ever_shown", "overlay_geometry", "overlay_state",
                     "overlay_look", "overlay_usual_look", GAME_LOOK}
    assert {key for key in TABLE if key.startswith("overlay_")} - of_the_window == set(
        looks.LOOK_KEYS)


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


# ----------------------------------------------------------------
# Moving and resizing the parts
# ----------------------------------------------------------------
@pytest.mark.parametrize("design", DRAWN)
def test_every_part_can_be_moved_and_resized(design: str) -> None:
    def drawn(layout: str = "", **settings: str) -> QImage:
        look = _look(design, overlay_design_layout=layout, **NO_LINES, **settings)
        return QImage.fromData(render_png(design, "Deaths", 47, style=look.design_style,
                                          skull=look.show_skull))

    plain = drawn()
    for part in part_places(design):
        assert drawn(json.dumps({part: [12, 8, 1]})) != plain, part
        assert drawn(json.dumps({part: [0, 0, 0.5]})) != plain, part
    # Without the skull as well, where a design may move its number up for it.
    alone = drawn(overlay_show_skull="false")
    assert drawn('{"number": [10, 0, 1]}', overlay_show_skull="false") != alone


def test_a_damaged_layout_is_ignored() -> None:
    for text in ("{", "[1]", '{"skull": 3}', '{"skull": [1, 2]}', '{"skull": ["a", 0, 1]}',
                 '{"skull": [NaN, 0, 1]}', '{"skull": [Infinity, 0, 1]}'):
        assert parse_layout(text) == ()
    assert parse_layout('{"skull": [9999, 0, 50]}') == (("skull", 600, 0, 3.0),)
    assert layout_text((("skull", 0, 0, 1), ("word", 1.234, 0, 1))) == '{"word": [1.2, 0, 1]}'


def test_parts_are_dragged_in_the_settings_preview(start) -> None:
    window = start()
    window._set_overlay_setting("overlay_design", "tombstone")
    window._show_page(mw._PAGE_SETTINGS)
    settings = window._settings
    editor, handles = settings._design_editor, settings._design_editor._handles
    to_window = settings._overlay_preview.design_transform()

    def at(part: str) -> QPoint:
        return to_window.map(editor.boxes()[part].center()).toPoint()

    left, here = Qt.MouseButton.LeftButton, at("skull")  # on the stone: the skull is taken
    QTest.mousePress(handles, left, pos=here)
    QTest.mouseMove(handles, here + QPoint(20, 10))
    QTest.mouseMove(handles, here + QPoint(40, 10))
    QTest.mouseRelease(handles, left, pos=here + QPoint(40, 10))
    assert editor.part() == "skull"
    moved = at("skull") - here
    assert abs(moved.x() - 40) <= 2 and abs(moved.y() - 10) <= 2
    editor._size.setValue(150)
    QTest.keyClick(handles, Qt.Key.Key_Right)
    assert window._overlay.design_style.layout == ()  # until the preview is sent
    settings._send_preview()
    (part, dx, _dy, size), = window._overlay.design_style.layout
    assert part == "skull" and dx > 0 and size == 1.5
    assert settings._apply()
    assert parse_layout(window._prefs.get("overlay_design_layout"))[0][0] == "skull"

    for _ in range(40):  # never out of the picture
        QTest.keyClick(handles, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    assert editor.boxes()["skull"].center().y() == pytest.approx(0)
    editor._reset_all.click()
    assert editor.layout_text() == "" and not editor._reset_all.isEnabled()

    combo = settings._design_combo
    combo.setCurrentIndex(combo.findData("classic"))
    assert not editor.isVisibleTo(settings._overlay_preview.parentWidget())
    assert handles.isHidden()
    settings.reject()


# ----------------------------------------------------------------
# Each line's color, size and place, and the player's own line
# ----------------------------------------------------------------
_OWN = {"overlay_own_line": "{game} - try {deaths}", "overlay_line_place_own": "above",
        "overlay_line_color_own": "#00ff00", "overlay_line_size_own": "200",
        "overlay_line_place_game": "below"}


def test_lines_follow_their_own_settings_in_a_design() -> None:
    lines = _look("neon", **_OWN).lines()
    assert [line.text for line in lines.above] == ["Margit", "Elden Ring - try 47"]
    assert lines.above[1].color == "#00ff00" and lines.above[1].size == 28
    assert lines.below[0].text == "Elden Ring"
    # An own line with nothing to say yet keeps its room, so the overlay doesn't jump.
    look = OverlayLook.from_settings(Settings({"overlay_design": "neon",
                                               "overlay_own_line": "{boss}"}))
    nobody = look.showing(CounterSnapshot("Elden Ring", None, 0, 0))
    assert nobody.design_size == look.showing(SNAPSHOT).design_size
    assert not nobody.shows("own")


def test_lines_follow_their_own_settings_on_the_card() -> None:
    window = OverlayWindow()
    window.apply_display_settings(Settings(_OWN))
    window.update_counters(SNAPSHOT)
    window.resize(400, 260)
    window._layout.activate()
    own, game, count = window._own_label, window._game_label, window._death_label
    assert own.text() == "Elden Ring - try 47" and own.isVisibleTo(window)
    assert own.y() < count.y() < game.y()
    assert "#00ff00" in own.styleSheet() and "24px" in own.styleSheet()
    window.apply_display_settings(Settings())  # and back
    window._layout.activate()
    assert game.y() < count.y() and not own.isVisibleTo(window)


def test_the_stream_page_gets_each_line() -> None:
    state = _look("classic", **_OWN).stream_state(True)
    own = state["lines"][-1]
    assert own == {"id": "own", "above": True, "px": 24, "color": "#00ff00"}
    assert state["own"] == "Elden Ring - try 47" and state["show"]["own"]


def test_line_settings_are_saved(start) -> None:
    window = start()
    window._show_page(mw._PAGE_SETTINGS)
    settings = window._settings
    place, size, color = settings._line_controls["boss"]
    place.setCurrentIndex(place.findData("below"))
    size.setValue(150)
    color.set_color("#123456")
    settings._own_line_edit.setText("  <b>{total}</b> ")
    assert settings._apply()
    prefs = window._prefs
    assert prefs.get("overlay_line_place_boss") == "below"
    assert prefs.get("overlay_line_size_boss") == 150
    assert prefs.get("overlay_line_color_boss") == "#123456"
    assert prefs.get("overlay_own_line") == "<b>{total}</b>"
    assert window._overlay._own_label.text() == "<b>0</b>"  # as typed, not as a web page
