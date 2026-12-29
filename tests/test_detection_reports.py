"""The pictures behind auto-detect's decisions, and the report made from one."""

from __future__ import annotations

import base64
import json
import time
import zipfile
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

import src.detection.death_watcher as dw
import src.ui.detection_report_window as report
from src.database.database import Database
from src.detection.matchers import DeathTemplate, NearMissLog, TemplateMatcher
from src.detection.moments import BY_HAND, COUNTED, NEAR_MISS, Moment, Moments, jpeg
from src.detection.setup import DetectionSetup
from src.ui.auto_detect_window import qimage_to_frame
from src.utils import presets
from tests.test_capture_regions import REGION, WINDOW, _run, _screen, fake_game  # noqa: F401
from tests.test_save_deaths import window  # noqa: F401 (a fixture)


def _frame(death: bool) -> np.ndarray:
    x, y, w, h = WINDOW
    return np.ascontiguousarray(_screen(death=death)[y: y + h, x: x + w, 2::-1])


def _opened(picture: bytes) -> np.ndarray:
    return qimage_to_frame(QImage.fromData(picture))


def _moment(kind: str = COUNTED, game: int = 1, score: float = 0.9) -> Moment:
    return Moment(game, kind, datetime(2026, 12, 29, 14, 5, 9), jpeg(_frame(death=True)),
                  score, 0.8)


@pytest.fixture()
def watcher(fake_game):  # noqa: F811
    matcher = TemplateMatcher(DeathTemplate.from_frame(_frame(death=True), REGION))
    watcher = dw.DeathWatcher(cooldown_seconds=0.0)
    kept: list[Moment] = []
    watcher.moment_kept.connect(kept.append, Qt.ConnectionType.DirectConnection)
    watcher.configure(dw.WatchConfig(game_id=7, exe_path="game.exe", matcher=matcher,
                                     match_threshold=0.8))
    return SimpleNamespace(watcher=watcher, kept=kept, screen=fake_game, matcher=matcher)


def test_a_counted_death_keeps_the_whole_screen_that_counted(watcher) -> None:
    deaths: list[int] = []
    watcher.watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)
    watcher.screen.screen = _screen(death=True)
    _run(watcher.watcher, watcher.screen, 0.5, min_grabs=5)
    assert deaths == [7]
    (moment,) = watcher.kept
    assert (moment.game_id, moment.kind, moment.needed) == (7, COUNTED, 0.8)
    picture = _opened(moment.picture)
    assert picture.shape == _frame(death=True).shape  # all of it, not only the text's area
    assert watcher.matcher.match(picture)[0]  # it gives the same decision again


def test_a_failed_picture_never_costs_or_repeats_a_death(watcher, monkeypatch) -> None:
    deaths: list[int] = []
    watcher.watcher.death_detected.connect(deaths.append, Qt.ConnectionType.DirectConnection)

    def broken(_frame) -> bytes:
        raise OSError("BitBlt failed")

    monkeypatch.setattr(dw, "jpeg", broken)
    watcher.screen.screen = _screen(death=True)
    _run(watcher.watcher, watcher.screen, 0.5, min_grabs=5)
    assert deaths == [7] and watcher.kept == []


def test_a_death_added_by_hand_keeps_the_frame_most_like_the_death_screen(watcher) -> None:
    config = watcher.watcher.config
    plain, death = _frame(death=False), _frame(death=True)
    now = time.monotonic()
    watcher.watcher._recent_frames.extend(
        [(now - 6, plain), (now - 4, death), (now - 2, plain)])
    watcher.watcher._keep_by_hand(config)
    (moment,) = watcher.kept
    assert moment.kind == BY_HAND and moment.score > 0.8
    assert watcher.matcher.match(_opened(moment.picture))[0]
    watcher.watcher._last_counted = now - 3  # that one counted by itself: it's another death
    watcher.watcher._keep_by_hand(config)
    assert not watcher.matcher.match(_opened(watcher.kept[-1].picture))[0]
    watcher.watcher._recent_frames.clear()
    watcher.watcher._recent_frames.append((now - 300, death))  # minimized since then
    watcher.watcher._keep_by_hand(config)
    assert len(watcher.kept) == 2
    watcher.watcher.configure(None)
    watcher.watcher.keep_by_hand()  # nothing is watched: nothing to keep
    assert not watcher.watcher._by_hand.is_set()


def test_a_near_miss_is_pictured_at_its_closest() -> None:
    log = NearMissLog(0.8)
    pictured = []
    for score in (0.3, 0.62, 0.63, 0.7, 0.65, 0.7):
        assert log.update(False, score) is None
        pictured.append(log.closer)
    assert pictured == [False, True, False, True, False, False]
    assert log.update(False, 0.2) == 0.7 and not log.closer
    log.update(True, 0.9)
    log.update(False, 0.75)  # a counted screen fading out is no near miss
    assert not log.closer


def test_many_near_misses_dont_push_the_deaths_out() -> None:
    moments, death = Moments(), _moment(COUNTED)
    moments.add(death)
    for _ in range(20):
        moments.add(_moment(NEAR_MISS))
    assert len(moments) == 10 and death in list(moments)
    for _ in range(20):
        moments.add(_moment(BY_HAND))
    assert len(moments) == 10


def test_big_pictures_are_made_smaller() -> None:
    assert _opened(jpeg(np.zeros((2160, 3840, 3), np.uint8))).shape == (1080, 1920, 3)


@pytest.mark.parametrize(("text", "clean"), [
    (r"Can't read D:\My Games\Elden Ring\ER0000.sl2: gone", "Can't read …/ER0000.sl2: gone"),
    (r'File "C:\Users\pat\app\src\x.py", line 3', 'File "…/x.py", line 3'),
    (r"\\nas\pat\saves\a.db is locked", "…/a.db is locked"),
    ("/home/pat/games/log.txt and and/or", "…/log.txt and and/or"),
    (r"D:\Pat's games\a.sav and and/or", "…/a.sav and and/or"),
    ("C:/Users/pat/a.db, see https://github.com/x/y", "…/a.db, see https://github.com/x/y"),
    ("Match 0.63 at 14:05:09, 3/4", "Match 0.63 at 14:05:09, 3/4"),
])
def test_folders_are_left_out(text, clean) -> None:
    assert report.without_folders(text) == clean


def test_the_report_repeats_the_decision_and_holds_nothing_private(tmp_path) -> None:
    database = Database(tmp_path / "d.db")
    game = database.create_game("Elden: Ring")
    setup = DetectionSetup(database, game)
    setup.set(r"D:\Ulrike's games\eldenring.exe", "template")
    setup.teach(DeathTemplate.from_frame(_frame(death=True), REGION))
    setup.set_options(window_title="Ulrike's stream", obs_source="Ulrike's console")
    path = report.write_report(
        tmp_path / "Reports", _moment(), "Elden: Ring", "template", "I was in the menu.",
        presets.export_preset(database, game), r"ERROR | C:\Users\Ulrike\x\save.db is locked")
    database.close()
    assert path.name == "DUDC report Elden Ring 2026-12-29 140509.zip"
    with zipfile.ZipFile(path) as file:
        everything = file.read("setup.dudc.json") + file.read("report.md")
        assert b"ulrike" not in everything.lower()
        text = file.read("report.md").decode()
        assert "This wasn't a death" in text and "0.900, needed 0.800" in text
        assert "I was in the menu." in text and "save.db is locked" in text
        # What a developer does with it: the saved screen against the picture.
        stored = presets.parse_preset(file.read("setup.dudc.json"))["screens"][0]
        template = DeathTemplate.from_storage(
            json.dumps(stored["region"]), base64.b64decode(stored["patch"]))
        assert TemplateMatcher(template).match(_opened(file.read("picture.jpg")))[0]


def test_reporting_from_check_detection(window, tmp_path, monkeypatch) -> None:  # noqa: F811
    from src.ui.check_window import ACTION_MOMENT, CheckDetectionDialog

    opened: list[str] = []
    monkeypatch.setattr(report.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()))
    game = window._counter_manager.current_game_id
    window._detection(game).set("C:/Games/eldenring.exe", "template")
    window._on_moment_kept(_moment(COUNTED, game + 1))  # another game's
    window._on_moment_kept(_moment(COUNTED, game))
    window._on_moment_kept(_moment(NEAR_MISS, game))
    assert len(window._score_history.moments) == 2

    def pick(dialog) -> int:
        """The player clicks "Not a Death", then saves the report and opens GitHub."""
        if isinstance(dialog, CheckDetectionDialog):
            dialog._report(dialog._shown[-1])
            assert dialog.choice == ACTION_MOMENT
        else:
            dialog.github_button.click()
        return dialog.result()

    monkeypatch.setattr(CheckDetectionDialog, "exec", pick)
    monkeypatch.setattr(report.DetectionReportDialog, "exec", pick)
    before = window._counter_manager.get_snapshot().total_deaths
    window._open_check_dialog()
    (saved,) = (tmp_path / "Reports").glob("*.zip")
    assert len(opened) == 2 and "github.com" in opened[1] and "Elden" in opened[1]
    assert "Drag" in opened[1] and saved.name.split()[2] == "Elden"
    assert window._counter_manager.get_snapshot().total_deaths == before
    window._detection(game).set("C:/Games/eldenring.exe", "souls")  # another way of judging
    assert len(window._score_history.moments) == 0


@pytest.mark.parametrize("late", [False, True])
def test_the_buttons_dont_cover_the_pictures(late) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from src.detection.checkup import Finding, ScoreHistory
    from src.ui.check_window import CheckDetectionDialog

    app = QApplication.instance() or QApplication([])
    history, finding = ScoreHistory(), Finding("Almost recognized", "word " * 60, "capture")
    if not late:
        history.moments.add(_moment())
    dialog = CheckDetectionDialog(lambda: (finding, "Watching", 0.8), history)
    dialog.show()
    app.processEvents()
    if late:  # a death while it's open
        history.moments.add(_moment())
        dialog.refresh()
        app.processEvents()
    row, button = dialog._moments, dialog._action_button
    assert row.mapTo(dialog, QPoint(0, row.height())).y() <= button.mapTo(dialog, QPoint()).y()
    dialog.close()


def test_a_report_that_cant_be_saved_says_so(tmp_path, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    told: list[str] = []
    monkeypatch.setattr(report.QMessageBox, "warning", lambda *args: told.append(args[2]))
    monkeypatch.setattr(report.QDesktopServices, "openUrl", lambda _url: told.append("opened"))
    (tmp_path / "Reports").write_text("a file where the folder should be")
    dialog = report.DetectionReportDialog(_moment(), "Sekiro", "souls", None,
                                          tmp_path / "Reports")
    dialog.github_button.click()
    assert dialog.saved is None and len(told) == 1 and "couldn't be saved" in told[0]
