"""Design review round: every click shows something, resets can be undone, no duplicates."""

from __future__ import annotations

import pytest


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
    win._reload_games(select_game_id=game)
    said: list[str] = []
    monkeypatch.setattr(win, "_notify", lambda text, *_a: said.append(text))
    win.said = said
    yield win
    win._quit_app()
    app.processEvents()


def test_a_press_that_changes_nothing_says_why(window) -> None:
    window._on_undo()
    window._on_decrement()
    assert window.said[0] == "Nothing to undo." and "nothing to take off" in window.said[1]


def test_the_big_number_lights_up_when_it_changes(window) -> None:
    window._on_increment()
    assert window._counter_label.property("bump") == "up"
    window._on_undo()
    assert window._counter_label.property("bump") == "down"


def test_a_reset_can_be_undone_and_needs_its_own_button(window, monkeypatch) -> None:
    for _ in range(3):
        window._on_increment()
    asked = []
    monkeypatch.setattr(window, "_confirm", lambda *a: asked.append(a[2]) or True)
    window._on_reset_total()
    assert asked == ["Reset Total"]
    assert window._counter_manager.get_snapshot().total_deaths == 0
    window._toast._act()  # Undo
    assert window._counter_manager.get_snapshot().total_deaths == 3


def test_the_tile_the_big_number_shows_is_hidden(window) -> None:
    window._set_overlay_setting("overlay_counter_source", "total")
    window._on_increment()
    assert window._tile_total.isHidden() and not window._tile_session.isHidden()
    window._set_overlay_setting("overlay_counter_source", "session")
    window._refresh_counters()
    assert window._tile_session.isHidden() and not window._tile_total.isHidden()


def test_a_taken_key_shows_on_its_button(window) -> None:
    window._on_hotkeys_failed([("increment", "f9")])
    assert window._plus_btn._key.property("taken") is True
    assert "another app" in window._plus_btn._key.toolTip()
    window._on_hotkeys_recovered([("increment", "f9")])
    assert window._plus_btn._key.property("taken") is False


def test_icon_buttons_have_names_and_the_game_box_can_add_a_game(window) -> None:
    from PySide6.QtWidgets import QAbstractButton

    unnamed = [b for b in window.findChildren(QAbstractButton)
               if not b.text().strip() and b.toolTip() and not b.accessibleName()]
    assert unnamed == []
    box = window._profile_combo
    assert box.itemText(box.count() - 1) == "Add a game…"
    assert window._game_combo.isHidden()  # the top box is the only game picker


def test_undo_after_reset_session_doesnt_count_deaths_twice(window, monkeypatch) -> None:
    for _ in range(7):
        window._on_increment()
    game = window._counter_manager.current_game_id
    sessions = len(window._database.get_sessions_with_counts(game))
    monkeypatch.setattr(window, "_confirm", lambda *a: True)
    window._on_reset_session()
    assert window._counter_manager.get_snapshot().session_deaths == 0
    window._toast._act()  # Undo
    snapshot = window._counter_manager.get_snapshot()
    assert (snapshot.session_deaths, snapshot.total_deaths) == (7, 7)
    game = window._counter_manager.current_game_id
    assert len(window._database.get_sessions_with_counts(game)) == sessions  # no empty extra


def test_minus_one_says_the_real_reason(window) -> None:
    db = window._database
    game = window._counter_manager.current_game_id
    boss = db.create_boss(game, "Margit")
    window._reload_bosses(game)
    window._boss_combo.setCurrentIndex(window._boss_combo.findData(boss))
    window._on_increment()
    window._boss_combo.setCurrentIndex(0)
    window._on_increment()  # session 2, Margit 1
    window._boss_combo.setCurrentIndex(window._boss_combo.findData(boss))
    window._on_decrement()
    window._on_decrement()  # Margit at 0 now
    assert "Margit is at 0 deaths" in window.said[-1]


def test_a_new_key_starts_unmarked(window) -> None:
    window._on_hotkeys_failed([("increment", "f9")])
    window._on_settings_changed_hotkeys()  # the player picked another key
    assert window._plus_btn._key.property("taken") is False


def test_a_ready_made_boss_list_game_gets_its_own_profile(window) -> None:
    from src.utils.game_templates import get_template_names

    name = get_template_names()[0]
    window._add_template_game(name)
    assert window._profile_manager.active_profile not in ("Default", "Lies of P")
    assert len(window._database.get_games()) == 1
