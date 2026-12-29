"""Black Myth: Wukong: deaths counted from the game's own save."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.detection.save_watcher as sw  # noqa: E402
from src.database.database import Database  # noqa: E402
from src.detection import save_deaths, wukong_save  # noqa: E402
from src.detection.checkup import ScoreHistory, check  # noqa: E402
from src.detection.setup import DEATH_SAVE, DetectionSetup  # noqa: E402
from src.utils.constants import DETECTION_MODE_HEALTH  # noqa: E402

NAME = "ArchiveSaveFile.1.sav"


def _varint(value: int) -> bytes:
    out = b""
    while value > 0x7F:
        out += bytes([value & 0x7F | 0x80])
        value >>= 7
    return out + bytes([value])


def _field(number: int, value: int | bytes) -> bytes:
    if isinstance(value, int):
        return _varint(number << 3) + _varint(value)
    return _varint(number << 3 | 2) + _varint(len(value)) + value


def _save(deaths: int | None, shrines: int = 2) -> bytes:
    """A save as the game writes it (None: a character that never died)."""
    game = _field(1, b"groups") + _field(4, b"guide")
    if deaths is not None:
        game += _field(5, _field(1, deaths) + _field(2, _field(1, 1) + _field(2, deaths)))
    places = b"".join(_field(2, _field(1, 100 + n)) for n in range(shrines))
    world = _field(1, game) + _field(2, _field(3, places)) + _field(3, b"level" * 500)
    data = _field(1, _field(1, b"role")) + b"\x1d\0\0\0\0" + _field(5, 7) + _field(6, world)
    key = (4024806562674138235).to_bytes(8, "little")
    locked = bytes(byte ^ key[i % 8] for i, byte in enumerate(data))
    return _field(1, 3) + _field(2, locked)


@pytest.mark.parametrize("deaths", [0, 1, 127, 128, 300, 54_321])
def test_the_death_count_is_read(deaths) -> None:
    save = wukong_save.read(_save(deaths, shrines=5))
    assert save.deaths == deaths and len(save.shrines) == 5


def test_a_character_that_never_died_has_none() -> None:
    assert wukong_save.read(_save(None, shrines=0)) == (0, frozenset())


def test_a_damaged_or_other_file_is_refused_not_guessed(tmp_path) -> None:
    good = _save(300)
    for bad in (b"", b"\0" * 100, b"not a save at all", good[:40], good[: len(good) // 2]):
        with pytest.raises(ValueError):
            wukong_save.read(bad)
    path = tmp_path / NAME
    path.write_bytes(good[:40])
    with pytest.raises(save_deaths.SaveReadError, match="death count"):
        save_deaths.read_known_save(path)


def test_saves_are_found_beside_the_game_and_in_steam(tmp_path, monkeypatch) -> None:
    def install(folder: Path) -> Path:
        saves = folder / "b1/Saved/SaveGames/7656"
        saves.mkdir(parents=True)
        (saves / NAME).write_bytes(_save(1))
        (saves / "SystemSaveFile.sav").write_bytes(b"settings")
        return saves / NAME

    library = tmp_path / "library"
    steam = install(library / "steamapps/common/BlackMythWukong")
    monkeypatch.setattr(wukong_save, "_steam_libraries", lambda: (library,))
    assert wukong_save.find_saves() == [steam]
    epic = install(tmp_path / "Epic/BlackMythWukong")
    game = tmp_path / "Epic/BlackMythWukong"
    for exe in (game / "b1.exe", game / "b1/Binaries/Win64/b1-Win64-Shipping.exe"):
        assert wukong_save.find_saves(str(exe)) == [steam, epic]
    found = save_deaths.find_known_saves(str(tmp_path / "appdata"), str(game / "b1.exe"))
    assert {name for name, _path in found} == {"Black Myth: Wukong"} and len(found) == 2


class _NowThread:  # reads right away: no waiting on the event loop's timing
    def __init__(self, target, **_kwargs) -> None:
        self._target = target

    def start(self) -> None:
        self._target()


@pytest.fixture()
def play(tmp_path, monkeypatch):
    """The watcher on a save: ``play.write(deaths)`` saves; ``play.found`` is what it counted."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(sw, "threading", SimpleNamespace(Thread=_NowThread))
    app = QApplication.instance() or QApplication([])
    database = Database(tmp_path / "counts.db")
    count = sw.SaveCount(database, database.create_game("Wukong"))
    path = tmp_path / NAME
    count.set_path(str(path))
    watcher = sw.SaveWatcher()
    found: list[int] = []
    watcher.deaths_found.connect(lambda _game, deaths: found.append(deaths))
    stamp = [1_700_000_000_000_000_000]

    def write(data: int | bytes) -> None:
        path.write_bytes(_save(data) if isinstance(data, int) else data)
        stamp[0] += 1_000_000_000
        os.utime(path, ns=(stamp[0], stamp[0]))
        watcher._poll()
        app.processEvents()

    write(40)
    watcher.set_game(count, deaths=0)
    yield SimpleNamespace(write=write, found=found, watcher=watcher, count=count)
    watcher.stop()
    database.close()


def test_each_new_death_counts_once(play) -> None:
    assert play.found == [] and play.count.last == 40  # the old ones aren't new
    assert not play.watcher.learning
    play.watcher.deaths_found.connect(  # the window counts them, one by one
        lambda _game, _new: [play.watcher.note_deaths(n + 1) for n in range(sum(play.found))])
    play.write(41)
    play.write(41)  # an autosave without a death
    play.write(43)
    assert play.found == [1, 2] and play.count.last == 43


def test_a_death_also_added_by_hand_counts_once(play) -> None:
    play.watcher.note_deaths(1)  # F9 as you die, before the game saves
    play.write(41)
    assert play.found == []
    play.watcher.note_deaths(0)  # an undo doesn't bring one back
    play.write(42)
    assert play.found == [1]


def test_unlocking_a_shrine_is_not_a_death(play, monkeypatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(sw.time, "monotonic", lambda: clock[0])
    play.write(_save(41, shrines=3))  # the number rises with the new shrine
    clock[0] += 3
    play.write(_save(42, shrines=3))  # or in a save right after it
    assert play.found == [] and play.count.last == 42
    clock[0] += 30
    play.write(_save(43, shrines=3))  # a real death afterwards
    assert play.found == [1]
    play.write(_save(44, shrines=3))  # dying, then...
    clock[0] += 30
    play.write(_save(44, shrines=4))  # ...a shrine: the death stays counted
    assert play.found == [1, 1]


def test_another_characters_save_is_not_new_deaths(play) -> None:
    play.write(400)  # an old save put back, or another character in the slot
    play.write(3)
    assert play.found == []
    play.write(4)
    assert play.found == [1]


def test_a_half_written_save_waits_for_the_next(play) -> None:
    play.write(_save(41)[:60])
    assert play.found == [] and "Can't find the death count" in play.watcher.status
    play.write(41)
    assert play.found == [1]


def test_the_screen_is_not_watched_as_well(tmp_path) -> None:
    database = Database(tmp_path / "test.db")
    game = database.create_game("Black Myth: Wukong")
    setup = DetectionSetup(database, game)
    setup.set("C:/Games/b1.exe", DETECTION_MODE_HEALTH)
    count = sw.SaveCount(database, game)
    count.set_path(str(tmp_path / "ER0000.sl2"))  # a learned save only shows its number
    assert setup.watch().screen is not None
    count.set_path(str(tmp_path / NAME))
    watch = setup.watch()
    assert watch.screen is None and watch.status.text == "Watching the game's save file"
    assert setup.watch(paused=True).status.text == "Auto-detect paused"
    assert setup.death_method == DEATH_SAVE
    assert "save file" in check(setup, ScoreHistory(), watch.status).title
    database.close()


def test_the_window_counts_them(tmp_path, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    import src.ui.main_window as mw
    import src.utils.profiles as profiles

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    monkeypatch.setattr(mw.UpdateChecker, "check_async", lambda self: None)
    monkeypatch.setattr(mw, "find_known_saves", lambda **_: [])
    monkeypatch.setattr(sw, "threading", SimpleNamespace(Thread=_NowThread))
    app = QApplication.instance() or QApplication([])
    path = tmp_path / NAME
    path.write_bytes(_save(40))
    window = mw.MainWindow()
    try:
        game = window._database.create_game("Black Myth: Wukong")
        window._reload_games(select_game_id=game)
        window._set_save_file(str(path))
        app.processEvents()
        assert window._detect_status_label.text() == "Watching the game's save file"

        def die(total: int) -> int:
            path.write_bytes(_save(total))
            os.utime(path, ns=(total * 10**9, total * 10**9))
            window._save_watcher._poll()
            app.processEvents()
            return window._counter_manager.get_snapshot().session_deaths

        assert die(41) == 1 and die(42) == 2 and die(42) == 2
        window._toggle_detection_pause()
        assert die(43) == 2  # paused: not counted, now or after resuming
        window._toggle_detection_pause()
        assert die(44) == 3
        window._show_page(mw._PAGE_DETECTION)
        assert "Save file" in window._detect_page_info.text()

        window._profiles.create("Empty")  # no games: nothing may read on into the closed profile
        window._switch_profile("Empty")
        assert window._save_watcher._count is None and not window._save_watcher._timer.isActive()
    finally:
        window._quit_app()
        app.processEvents()
