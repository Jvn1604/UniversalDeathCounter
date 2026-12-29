"""Deaths counted from a save whose death count the app has learned."""

from __future__ import annotations

import os
import struct
from types import SimpleNamespace

import pytest

from src.database.database import Database
from src.detection import save_watcher as sw
from src.detection.save_deaths import SaveLearner, SaveLocation
from src.detection.setup import DEATH_KEYS, DEATH_SAVE, DetectionSetup
from src.utils.constants import DETECTION_MODE_HEALTH
from tests.test_save_deaths import _Game, window  # noqa: F401 (a fixture)
from tests.test_wukong_save import _NowThread


def _learn(second_number_moves: bool, deaths: int = 8) -> tuple[SaveLocation | None, SaveLearner]:
    """A save where "times loaded" goes up on every death too (and maybe at other times)."""
    game, loads, learner = _Game(deaths=30), 500, SaveLearner()
    for n in range(deaths + 1):
        struct.pack_into("<I", game.slots[1], 0x1800, loads)
        location = learner.observe([bytes(slot) for slot in game.slots], n)
        if location is not None:
            break
        game.die()
        loads += 2 if second_number_moves and n == 4 else 1
    return location, learner


def test_two_numbers_that_go_up_with_each_death_are_not_guessed_between() -> None:
    location, learner = _learn(second_number_moves=False)
    assert location is None and learner.candidate_count == 2
    location, _learner = _learn(second_number_moves=True)
    assert location is not None and location.offset == 0x1235 and location.only


def test_a_count_stored_twice_is_shown_but_not_sure_enough_to_count() -> None:
    game, learner = _Game(deaths=30), SaveLearner()
    for n in range(3):
        struct.pack_into("<I", game.slots[1], 0x1800, game.deaths)
        location = learner.observe([bytes(slot) for slot in game.slots], n)
        game.die()
    assert location is not None and not location.only


def test_a_count_that_moved_to_one_of_several_places_is_not_trusted() -> None:
    location = SaveLocation(entry=0, offset=500, before="00" * 12, after="00" * 12)
    data = [bytes(400) + b"\x07" + bytes(600)]
    data[0] = data[0][:495] + b"\x01" + data[0][496:]  # not where it was any more
    assert SaveLocation(**vars(location)).read(data) is not None
    assert location.read(data, sure=True) is None


@pytest.fixture()
def play(tmp_path, monkeypatch):
    """A learned save the player counts from. ``die()``, ``save()``, ``press(±1)``."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(sw, "threading", SimpleNamespace(Thread=_NowThread))
    app = QApplication.instance() or QApplication([])
    database = Database(tmp_path / "counts.db")
    count = sw.SaveCount(database, database.create_game("Elden Ring"))
    game, path, stamp = _Game(deaths=40), tmp_path / "game.sav", [10**18]
    count.set_path(str(path))
    where = SaveLocation(entry=1, offset=game.offset, only=True)
    slot = game.slots[1]
    where.before = slot[game.offset - 12: game.offset].hex()
    where.after = slot[game.offset + 4: game.offset + 16].hex()
    count.store_reading(40, where.to_json())
    watcher = sw.SaveWatcher()
    total, lost = [0], []

    def press(step: int) -> None:
        total[0] += step
        watcher.note_deaths(total[0])

    watcher.deaths_found.connect(lambda _game, new: [press(+1) for _ in range(new)])
    watcher.count_lost.connect(lost.append)

    def save(data: bytes | None = None) -> None:
        path.write_bytes(game.file() if data is None else data)
        stamp[0] += 10**9
        os.utime(path, ns=(stamp[0], stamp[0]))
        watcher._poll()
        app.processEvents()

    save()
    count.set_counting(True)
    watcher.set_game(count, deaths=0)
    yield SimpleNamespace(game=game, save=save, press=press, total=total, count=count,
                          watcher=watcher, lost=lost, database=database)
    watcher.stop()
    database.close()


def test_deaths_are_added_as_the_game_saves_them(play) -> None:
    assert play.total == [0]  # the 40 from before aren't new
    play.game.die()
    play.save()
    play.save()  # an autosave without a death
    play.game.die()
    play.game.die()
    play.save()
    assert play.total == [3] and play.count.last == 43


def test_a_death_pressed_long_before_it_is_saved_counts_once(play) -> None:
    play.game.die()
    play.press(+1)
    before = _Game(deaths=40)  # the game saves, but not the death yet
    play.save(before.file())
    play.save()
    assert play.total == [1]
    play.press(-1)  # taking one off and putting it back hides nothing later
    play.press(+1)
    play.game.die()
    play.save()
    assert play.total == [2]


def test_set_exact_count_is_not_deaths_the_save_owes(play) -> None:
    play.total[0] = 100
    play.watcher.note_deaths(100)
    play.game.die()
    play.save()
    assert play.total == [101]


def test_another_characters_numbers_add_nothing(play) -> None:
    play.save(_Game(deaths=400).file())
    play.save(_Game(deaths=3).file())
    assert play.total == [0]


def test_a_count_that_is_gone_stops_counting_and_says_so_once(play) -> None:
    play.save(play.game.file()[:300])  # caught halfway through writing: tried again
    assert play.lost == []
    play.game.die()
    play.save()
    assert play.total == [1] and play.lost == []
    play.game.slots[1][:] = os.urandom(len(play.game.slots[1]))  # an update changed the save
    for _ in range(4):
        play.save()
    assert play.lost == [play.count.game_id] and play.total == [1]
    assert not play.count.counts_deaths and not play.count.can_count


def test_only_a_sure_count_can_be_counted_from(play) -> None:
    unsure = SaveLocation(entry=1, offset=5)
    play.count.set_path("other.sav")
    play.count.store_reading(12, unsure.to_json())
    play.count.set_counting(True)
    assert not play.count.counts_deaths and not play.count.offer_counting()
    unsure.only = True
    play.count.store_reading(12, unsure.to_json())
    assert play.count.offer_counting() and not play.count.offer_counting()  # once


def test_nothing_else_counts_meanwhile_and_the_setup_is_kept(play) -> None:
    setup = DetectionSetup(play.database, play.count.game_id)
    setup.set("C:/Games/eldenring.exe", DETECTION_MODE_HEALTH)
    watch = setup.watch()
    assert watch.screen is None and setup.death_method == DEATH_SAVE
    play.count.set_counting(False)
    assert setup.watch().screen is not None
    play.count.set_counting(True)
    setup.apply_method(DEATH_KEYS)  # the player picks another way
    assert not play.count.counts_deaths


@pytest.mark.parametrize("right", [True, False])
def test_the_player_checks_the_number_first(
    window, tmp_path, monkeypatch, right  # noqa: F811
) -> None:
    import src.ui.main_window as mw

    path = tmp_path / "game.sav"
    path.write_bytes(_Game(deaths=47).file())
    window._set_save_file(str(path))
    count = window._save_count()
    assert not window._save_counts_check.isEnabled()
    count.store_reading(47, SaveLocation(entry=1, offset=0x1235, only=True).to_json())
    notes: list[str] = []
    monkeypatch.setattr(window._bell, "add", lambda text, *_: notes.append(text))
    window._offer_save_counting(count.game_id)
    window._offer_save_counting(count.game_id)
    assert len(notes) == 1 and window._save_counts_check.isEnabled()
    asked: list[str] = []
    answer = mw.QMessageBox.StandardButton.Yes if right else mw.QMessageBox.StandardButton.No
    monkeypatch.setattr(mw.QMessageBox, "question",
                        lambda _parent, _title, text: (asked.append(text), answer)[1])
    window._save_counts_check.click()
    assert "died 47 times" in asked[0]
    assert count.counts_deaths is right and window._save_counts_check.isChecked() is right
    if right:
        assert window._detect_status_label.text() == "Watching the game's save file"
        window._save_counts_check.click()
        assert not count.counts_deaths
