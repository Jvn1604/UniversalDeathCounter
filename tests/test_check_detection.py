"""Check Detection: what it says for each reason a death isn't counted."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.database import Database  # noqa: E402
from src.detection import checkup, status  # noqa: E402
from src.detection.checkup import Finding, ScoreHistory, check  # noqa: E402
from src.detection.matchers import DeathTemplate  # noqa: E402
from src.detection.setup import DetectionSetup  # noqa: E402
from src.detection.status import AUTO_DETECT_OFF, Status  # noqa: E402
from src.utils.constants import (  # noqa: E402
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
)

WATCHING = Status(status.WATCHING, "Watching game.exe for deaths")


@pytest.fixture()
def setup(tmp_path):
    database = Database(tmp_path / "t.db")
    yield DetectionSetup(database, database.create_game("Game"))
    database.close()


def _teach(setup: DetectionSetup) -> None:
    frame = np.random.default_rng(1).integers(0, 255, (90, 160, 3), dtype=np.uint8)
    setup.set(r"C:\Games\game.exe", DETECTION_MODE_TEMPLATE)
    setup.teach(DeathTemplate.from_frame(frame, (0.3, 0.3, 0.4, 0.4)))


def _history(scores: list[float], deaths: tuple[float, ...] = ()) -> ScoreHistory:
    history = ScoreHistory()
    for i, score in enumerate(scores):
        history.add(score, i * 0.5)
    for at in deaths:
        history.count(at)
    return history


def test_what_is_missing_in_the_setup_comes_first(setup) -> None:
    empty = ScoreHistory()
    assert check(None, empty, AUTO_DETECT_OFF).title == "No game selected"
    assert "off" in check(setup, empty, AUTO_DETECT_OFF).title
    setup.set(None, DETECTION_MODE_TEMPLATE)
    assert "which game" in check(setup, empty, AUTO_DETECT_OFF).title
    setup.set(r"C:\Games\game.exe", DETECTION_MODE_TEMPLATE)
    assert check(setup, empty, WATCHING).action == checkup.ACTION_CAPTURE  # no death screen yet
    assert check(setup, empty, WATCHING, paused=True).action == checkup.ACTION_RESUME
    assert "can't be read" in check(setup, empty, WATCHING, can_capture=False).title
    setup.set_mode(DETECTION_MODE_HEALTH)
    assert "health bar isn't marked" in check(setup, empty, WATCHING).title
    setup.set_mode(DETECTION_MODE_SOULS)
    assert check(setup, empty, WATCHING).good
    setup.set_mode(DETECTION_MODE_LOG)
    assert "isn't set up yet" in check(setup, empty, AUTO_DETECT_OFF).title
    setup.set_options(log_path="log.txt", log_pattern="died")
    assert "log file" in check(setup, empty, WATCHING).title


def test_a_game_that_is_not_read(setup) -> None:
    _teach(setup)
    waiting = Status(status.WAITING, "Waiting for blackgame.exe to start…")
    assert check(setup, ScoreHistory(), waiting).text == waiting.text
    # Closed after playing: what was seen matters more. A black capture always comes first.
    assert "Nothing looked" in check(setup, _history([0.3]), waiting).title
    black = Status(status.FAILED, "Capture of game is black.")
    assert "isn't being read" in check(setup, _history([0.0]), black).title


def test_what_the_scores_say(setup) -> None:
    _teach(setup)
    assert "Nothing to judge" in check(setup, ScoreHistory(), WATCHING).title

    far = check(setup, _history([0.1, 0.32, 0.2]), WATCHING)
    assert "Nothing looked" in far.title and "32%" in far.text and far.lower_to is None

    near = check(setup, _history([0.1, 0.7, 0.78, 0.1]), WATCHING)
    assert "almost" in near.title and "78%" in near.text and near.lower_to == 0.76

    further = check(setup, _history([0.1, 0.65, 0.1]), WATCHING)
    assert "almost" in further.title and further.lower_to is None  # too far to lower to

    often = check(setup, _history([0.1, 0.75] * 6), WATCHING)
    assert often.lower_to is None  # ordinary scenes come this near: they would count

    assert "79%" in check(setup, _history([0.798]), WATCHING).text  # not "80% of 80%"
    assert "too briefly" in check(setup, _history([0.1, 0.9, 0.1]), WATCHING).title


def test_a_counted_death_is_no_missed_one(setup) -> None:
    _teach(setup)
    fade = [0.1, 0.7, 0.9, 0.95, 0.9, 0.7, 0.1]
    assert check(setup, _history(fade, deaths=(1.6,)), WATCHING).title == "It's working"
    # An older near miss doesn't matter once a later death counted; a newer one does.
    assert check(setup, _history([0.75, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, *fade],
                                 deaths=(5.0,)), WATCHING).good
    assert "almost" in check(setup, _history([*fade, *[0.1] * 8, 0.75],
                                             deaths=(1.6,)), WATCHING).title


def test_the_history_keeps_ten_minutes_of_one_setup() -> None:
    history = _history([0.5] * 2000, deaths=(1.0, 900.0))
    assert len(history.scores) <= 1201
    assert list(history.deaths) == [900.0]
    history.follow("one")
    history.add(0.5, 1000.0)
    history.follow("one")
    assert history.scores
    history.follow("taught again")
    assert not history.scores and not history.deaths


@pytest.fixture()
def window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    import src.ui.main_window as mw
    import src.utils.profiles as profiles

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    yield win
    win._quit_app()
    app.processEvents()


def test_the_dialog_offers_the_fix_and_the_window_does_it(window, monkeypatch) -> None:
    import src.ui.main_window as mw

    game_id = window._database.create_game("Game")
    window._counter_manager.set_current_game(game_id, "Game")
    _teach(window._detection(game_id))
    monkeypatch.setattr(mw, "detection_available", lambda: True)
    window._configure_detection()
    window._detect_status_label.show_status(WATCHING)
    for score in (0.1, 0.78, 0.1):
        window._show_match_score(score)
    seen: list[Finding] = []

    def lower(dialog):
        seen.append(dialog.finding)
        assert not dialog._lower_button.isHidden() and not dialog._action_button.isHidden()
        assert not dialog.grab().isNull()  # the graph draws
        dialog._lower_button.click()
        return dialog.result()

    monkeypatch.setattr(mw.CheckDetectionDialog, "exec", lower)
    window._open_check_dialog()
    assert "almost" in seen[0].title
    assert window._detection(game_id).threshold == pytest.approx(0.76)
    assert not window._score_history.scores  # judged afresh with the new setting
