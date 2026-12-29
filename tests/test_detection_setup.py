"""DetectionSetup: a game's detection setup and what the watchers get, with no window."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.database import SCREEN_VICTORY, Database  # noqa: E402
from src.detection.matchers import DeathTemplate, HealthBar  # noqa: E402
from src.detection.obs_client import DEFAULT_PORT, ObsError  # noqa: E402
from src.detection.save_watcher import SaveCount  # noqa: E402
from src.detection.setup import (  # noqa: E402
    DEATH_HEALTH,
    DEATH_KEYS,
    DEATH_LOG,
    DEATH_SAVE,
    DEATH_SCREEN,
    NEEDS_DEATH_SCREEN,
    NEEDS_HEALTH_BAR,
    NEEDS_LOG,
    NEEDS_METHOD,
    NEEDS_SOURCE,
    READY,
    DetectionSetup,
)
from src.detection.status import AUTO_DETECT_OFF  # noqa: E402
from src.utils.constants import (  # noqa: E402
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_OFF,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
    OPTION_SCREEN_DISPLAY,
    OPTION_WINDOW_TITLE,
    SETTING_DETECTION_COOLDOWN,
    SETTING_HOTKEY_CALIBRATE,
    SETTING_OBS_PORT,
    SETTING_SAVE_DEATHS_PREFIX,
)

EXE = r"C:\Games\ELDEN RING\eldenring.exe"


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture()
def game(db):
    return db.create_game("Elden Ring")


def _screen(db, game, kind=None):
    frame = (np.random.default_rng(1).random((270, 480, 3)) * 255).astype("uint8")
    template = DeathTemplate.from_frame(frame, (0.3, 0.4, 0.4, 0.2))
    if kind is None:
        db.add_death_template(game, template.region_json(), template.patch_bytes())
    else:
        db.add_death_template(game, template.region_json(), template.patch_bytes(), kind)


def test_a_new_game_watches_nothing(db, game) -> None:
    setup = DetectionSetup(db, game)
    assert not setup.exists and not setup.has_source
    watch = setup.watch()
    assert watch.screen is None and watch.log is None and watch.status == AUTO_DETECT_OFF
    assert setup.death_method == DEATH_KEYS


def test_a_death_screen_game_watches_its_window(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_TEMPLATE)
    setup = DetectionSetup(db, game)
    watch = setup.watch()
    # No saved screen yet: still watched (for Capture Screen), nothing matched.
    assert watch.screen is not None and watch.screen.matcher is None
    assert watch.screen.exe_path == EXE and watch.status is None
    assert watch.ask_capture_permission
    _screen(db, game)
    assert setup.watch().screen.matcher is not None
    assert setup.death_method == DEATH_SCREEN


def test_watching_a_whole_display_needs_no_exe(db, game) -> None:
    db.set_game_detection(game, None, DETECTION_MODE_TEMPLATE)
    db.update_detection_options(game, **{OPTION_SCREEN_DISPLAY: 2})
    watch = DetectionSetup(db, game).watch()
    assert watch.screen is not None and watch.screen.screen_display == 2
    assert watch.screen.exe_path is None and watch.ask_capture_permission


def test_nothing_to_watch_says_off(db, game) -> None:
    db.set_game_detection(game, None, DETECTION_MODE_TEMPLATE)
    watch = DetectionSetup(db, game).watch()
    assert watch.screen is None and watch.status == AUTO_DETECT_OFF


def test_paused_and_no_capture_say_why(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_TEMPLATE)
    setup = DetectionSetup(db, game)
    assert setup.watch(paused=True).status.text == "Auto-detect paused"
    assert setup.watch(paused=True).screen is None
    assert setup.watch(can_capture=False).status.text == "Auto-detect can't run here"


def test_the_log_file_needs_a_path_and_a_death_text(db, game) -> None:
    db.set_game_detection(game, None, DETECTION_MODE_LOG)
    setup = DetectionSetup(db, game)
    assert setup.watch().log is None and "choose the game's log file" in setup.watch().status.text
    db.update_detection_options(game, log_path="C:/game/latest.log", log_pattern="")
    assert "type the death text" in setup.watch().status.text
    db.update_detection_options(game, log_pattern="was slain")
    watch = setup.watch()
    assert watch.log is not None and watch.log.log_path == "C:/game/latest.log"
    assert watch.status is None and watch.screen is None
    assert setup.death_method == DEATH_LOG


def test_the_health_bar_waits_for_full_health(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_HEALTH)
    db.set_setting(SETTING_HOTKEY_CALIBRATE, "f7")
    screen = DetectionSetup(db, game).watch().screen
    assert screen.required_frames > 1 and "press F7" in screen.setup_hint
    assert DetectionSetup(db, game).death_method == DEATH_HEALTH


def test_the_save_file_counts_as_a_death_method(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_SOULS)
    db.set_setting(f"{SETTING_SAVE_DEATHS_PREFIX}{game}", json.dumps({"path": "C:/save.sl2"}))
    assert DetectionSetup(db, game).death_method == DEATH_SAVE


def test_the_victory_screen_is_watched_only_for_an_undefeated_boss(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_TEMPLATE)
    boss = db.create_boss(game, "Margit")
    setup = DetectionSetup(db, game)
    assert setup.watch(boss_id=boss).screen.victory_matcher is None  # no victory screen yet
    _screen(db, game, SCREEN_VICTORY)
    assert setup.watch(boss_id=boss).screen.victory_matcher is not None
    assert setup.watch(boss_id=None).screen.victory_matcher is None
    db.set_boss_defeated(boss, True)
    assert setup.watch(boss_id=boss).screen.victory_matcher is None


def test_broken_options_and_settings_fall_back_safely(db, game) -> None:
    db.set_game_detection(game, EXE, DETECTION_MODE_TEMPLATE)
    db.update_detection_options(game, **{OPTION_SCREEN_DISPLAY: "two", OPTION_WINDOW_TITLE: 5})
    db.set_setting(SETTING_OBS_PORT, "not a port")
    db.set_setting(SETTING_DETECTION_COOLDOWN, "soon")
    setup = DetectionSetup(db, game)
    assert setup.screen_display == 0 and setup.window_title == ""
    assert setup.obs_settings()[1] == DEFAULT_PORT
    watch = setup.watch()
    assert watch.cooldown == 8.0 and watch.screen.obs_port == DEFAULT_PORT


def test_choosing_what_to_watch(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.watch_display(2)  # a new game: watching a display turns detection on
    assert setup.screen_display == 2 and setup.mode == DETECTION_MODE_TEMPLATE
    setup.watch_game_window()
    assert setup.screen_display == 0
    setup.set_exe(EXE)
    assert setup.exe_path == EXE and setup.mode == DETECTION_MODE_TEMPLATE
    setup.watch_console_window(r"C:\PS Remote Play\RemotePlay.exe", "PS Remote Play")
    assert setup.window_title == "PS Remote Play" and setup.exe_path.endswith("RemotePlay.exe")
    setup.watch_obs("Capture Card")
    assert setup.obs_source == "Capture Card" and setup.window_title == ""
    assert setup.exe_path is None
    setup.stop_console()
    assert setup.obs_source == "" and not setup.has_source


def test_a_new_souls_game_uses_the_preset(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.add_game_exe(EXE, souls_preset=True)
    assert setup.mode == DETECTION_MODE_SOULS and setup.exe_path == EXE


def test_teaching_a_death_screen_turns_detection_on(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.set(EXE, "off")
    frame = (np.random.default_rng(2).random((270, 480, 3)) * 255).astype("uint8")
    setup.teach(DeathTemplate.from_frame(frame, (0.3, 0.4, 0.4, 0.2)))
    assert setup.screen_count() == 1 and setup.mode == DETECTION_MODE_TEMPLATE
    setup.clear_screens()
    assert setup.screen_count() == 0


def test_teaching_a_victory_screen_leaves_detection_off(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.set(EXE, "off")
    frame = (np.random.default_rng(3).random((270, 480, 3)) * 255).astype("uint8")
    setup.teach(DeathTemplate.from_frame(frame, (0.3, 0.4, 0.4, 0.2)), SCREEN_VICTORY)
    assert setup.screen_count(SCREEN_VICTORY) == 1
    assert setup.mode == "off" and setup.screen_count() == 0


def test_marking_the_health_bar_is_kept(db, game) -> None:
    setup = DetectionSetup(db, game)
    bar = HealthBar(region=(0.1, 0.9, 0.3, 0.02), color=(200, 30, 30), full_fraction=0.9)
    setup.mark_health_bar(bar)
    assert HealthBar.from_options(setup.options) == bar


def test_the_guides_choices_round_trip(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.set(EXE, DETECTION_MODE_TEMPLATE)
    for method in (DEATH_HEALTH, DEATH_LOG, DEATH_KEYS, DEATH_SCREEN):
        setup.apply_method(method)
        assert setup.death_method == method
    assert setup.exe_path == EXE  # the game's .exe stays through every change
    setup.apply_method(DEATH_SAVE)  # the save file is picked separately
    assert setup.mode == DETECTION_MODE_TEMPLATE


def test_the_threshold_saves_only_a_real_change(db, game) -> None:
    setup = DetectionSetup(db, game)
    assert not setup.set_threshold(0.7)  # no setup yet
    setup.set(EXE, DETECTION_MODE_TEMPLATE)
    assert setup.set_threshold(0.7) and setup.threshold == pytest.approx(0.7)
    assert not setup.set_threshold(0.701)


# ---------------------------------------------------------------- announcing changes
def test_every_write_announces_once_and_reads_never(db, game) -> None:
    heard: list[int] = []
    db.detection_listeners.append(heard.append)
    setup = DetectionSetup(db, game)
    frame = (np.random.default_rng(4).random((270, 480, 3)) * 255).astype("uint8")
    template = DeathTemplate.from_frame(frame, (0.3, 0.4, 0.4, 0.2))
    bar = HealthBar(region=(0.1, 0.9, 0.3, 0.02), color=(200, 30, 30), full_fraction=0.9)
    writes = [
        lambda: setup.set(EXE, "off"),
        lambda: setup.set_mode(DETECTION_MODE_TEMPLATE),
        lambda: setup.set_options(log_path="x.log"),
        lambda: setup.set_exe(EXE),
        lambda: setup.add_game_exe(EXE, souls_preset=False),
        lambda: setup.set_threshold(0.7),
        lambda: setup.teach(template),  # saves, and may turn detection on: once
        lambda: setup.mark_health_bar(bar),
        lambda: setup.add_stored_screen(template.region_json(), template.patch_bytes()),
        lambda: setup.clear_screens(),
        lambda: setup.apply_method(DEATH_SCREEN),
        lambda: setup.watch_display(2),  # two writes inside: one announcement
        lambda: setup.watch_game_window(),
        lambda: setup.watch_console_window(EXE, "PS Remote Play"),
        lambda: setup.watch_obs("Elgato"),
        lambda: setup.stop_console(),
    ]
    for write in writes:
        heard.clear()
        write()
        assert heard == [game]
    heard.clear()
    setup.set_threshold(0.7)  # unchanged: nothing to tell
    reads = (setup.mode, setup.exe_path, setup.options, setup.has_source, setup.screens(),
             setup.screen_count(), setup.watch(), setup.cooldown())
    assert reads and heard == []


def test_a_new_setup_is_told_about_too(db, game) -> None:
    """Setups are made fresh everywhere: the database's listeners hear them all."""
    heard: list[int] = []
    db.detection_listeners.append(heard.append)
    DetectionSetup(db, game).set_mode(DETECTION_MODE_SOULS)
    DetectionSetup(db, game).set_mode(DETECTION_MODE_TEMPLATE)
    assert heard == [game, game]


class _FakeObs:
    def __init__(self, *_settings, fail: bool = False) -> None:
        self.fail, self.closed = fail, False

    def screenshot(self, source: str):
        if self.fail:
            raise ObsError("OBS isn't running")
        return np.full((9, 16, 3), 7, dtype=np.uint8)

    def close(self) -> None:
        self.closed = True


def test_a_picture_is_taken_through_obs(db, game, monkeypatch) -> None:
    import src.detection.setup as setup_module

    monkeypatch.setattr(setup_module, "detection_available", lambda: True)
    clients: list[_FakeObs] = []
    monkeypatch.setattr(setup_module, "ObsClient",
                        lambda *a: clients.append(_FakeObs(*a)) or clients[-1])
    setup = DetectionSetup(db, game)
    setup.watch_obs("Capture Card")
    assert setup.capture_frame().shape == (9, 16, 3)
    clients.clear()
    monkeypatch.setattr(setup_module, "ObsClient",
                        lambda *a: clients.append(_FakeObs(fail=True)) or clients[-1])
    with pytest.raises(ObsError):
        setup.capture_frame()
    assert clients[-1].closed


def test_no_picture_where_capture_cant_run(db, game, monkeypatch) -> None:
    import src.detection.setup as setup_module

    monkeypatch.setattr(setup_module, "detection_available", lambda: False)
    assert DetectionSetup(db, game).capture_frame() is None


def test_quick_deaths_count_on_a_health_bar_without_a_death_screen(db, game) -> None:
    setup = DetectionSetup(db, game)
    setup.set(EXE, DETECTION_MODE_HEALTH)
    setup.mark_health_bar(HealthBar((0.1, 0.9, 0.3, 0.02), (200, 30, 30), 0.9))
    assert setup.watch().cooldown < setup.cooldown()
    _screen(db, game)  # the bar and the screen: one death, not two
    assert setup.watch().cooldown == setup.cooldown()


BAR = HealthBar((0.1, 0.1, 0.2, 0.05), (200, 30, 30), 0.9).to_options()
LOG = {"log_path": "game.log", "log_pattern": "died"}


@pytest.mark.parametrize(("exe", "mode", "options", "screen", "save", "expected"), [
    (None, DETECTION_MODE_OFF, {}, False, "", NEEDS_METHOD),
    (EXE, DETECTION_MODE_OFF, {}, True, "", NEEDS_METHOD),
    (None, DETECTION_MODE_TEMPLATE, {}, True, "", NEEDS_SOURCE),
    (EXE, DETECTION_MODE_TEMPLATE, {}, False, "", NEEDS_DEATH_SCREEN),
    (EXE, DETECTION_MODE_TEMPLATE, {}, True, "", READY),
    (None, DETECTION_MODE_TEMPLATE, {OPTION_SCREEN_DISPLAY: 1}, True, "", READY),
    (None, DETECTION_MODE_SOULS, {}, False, "", NEEDS_SOURCE),
    (EXE, DETECTION_MODE_SOULS, {}, False, "", READY),
    (None, DETECTION_MODE_HEALTH, BAR, False, "", NEEDS_SOURCE),
    (EXE, DETECTION_MODE_HEALTH, {}, False, "", NEEDS_HEALTH_BAR),
    (EXE, DETECTION_MODE_HEALTH, {}, True, "", NEEDS_HEALTH_BAR),  # the player chose the bar
    (EXE, DETECTION_MODE_HEALTH, BAR, False, "", READY),
    (None, DETECTION_MODE_LOG, {}, False, "", NEEDS_LOG),
    (None, DETECTION_MODE_LOG, {"log_path": "game.log"}, False, "", NEEDS_LOG),
    (None, DETECTION_MODE_LOG, LOG, False, "", READY),  # a log needs no .exe
    (None, DETECTION_MODE_OFF, {}, False, "ArchiveSaveFile.1.sav", READY),  # Wukong's counts
    (None, DETECTION_MODE_OFF, {}, False, "ER0000.sl2", NEEDS_METHOD),  # only shows its number
])
def test_readiness_is_ready_or_the_first_thing_missing(
        db, game, exe, mode, options, screen, save, expected) -> None:
    setup = DetectionSetup(db, game)
    setup.set(exe, mode)
    setup.set_options(**options)
    if screen:
        _screen(db, game)
    SaveCount(db, game).set_path(save)
    assert setup.readiness == expected
