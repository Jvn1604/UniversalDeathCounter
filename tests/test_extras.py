"""Downloadable extras: what's fetched is checked, and refreshed after an update."""

from __future__ import annotations

import http.client
import io
import threading
import time

import pytest
from PySide6.QtWidgets import QApplication

from src.utils import extras


def _good(data: bytes) -> bytes:
    if data != b"good":
        raise ValueError("wrong file")
    return b"saved " + data


@pytest.fixture()
def online(monkeypatch):
    """The installed app, with a pretend repository: {url ending: answer}."""
    answers: dict[str, bytes | Exception] = {}
    asked: list[str] = []

    def urlopen(url, timeout):
        asked.append(url)
        answer = next((a for end, a in answers.items() if url.endswith(end)),
                      OSError("no connection"))
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    monkeypatch.setattr(extras.sys, "frozen", True, raising=False)
    monkeypatch.setattr(extras.urllib.request, "urlopen", urlopen)
    return answers, asked


def test_this_versions_copy_first_then_the_latest(online, tmp_path) -> None:
    answers, asked = online
    answers["main/things/a.bin"] = b"good"
    extras.install("thing", "things", tmp_path, {"a.bin": (4, _good)})
    assert (tmp_path / "a.bin").read_bytes() == b"saved good"
    assert f"/v{extras.APP_VERSION}/things/a.bin" in asked[0] and "/main/" in asked[1]
    assert [p.name for p in tmp_path.iterdir()] == ["a.bin"]  # no .part left


@pytest.mark.parametrize("second", [b"bad", http.client.IncompleteRead(b"go"), OSError("off")])
def test_one_wrong_file_and_nothing_is_saved(online, tmp_path, second) -> None:
    answers, _asked = online
    answers.update({"a.bin": b"good", "b.bin": second})
    (tmp_path / "a.bin").write_bytes(b"older")
    with pytest.raises(OSError, match="Couldn't download the thing"):
        extras.install("thing", "things", tmp_path, {"a.bin": (4, _good), "b.bin": (4, _good)})
    assert (tmp_path / "a.bin").read_bytes() == b"older"
    assert [p.name for p in tmp_path.iterdir()] == ["a.bin"]


def test_two_installs_at_once_dont_clash(online, tmp_path) -> None:
    online[0]["a.bin"] = b"good"
    errors: list[Exception] = []

    def install() -> None:
        try:
            for _ in range(20):
                extras.install("thing", "things", tmp_path, {"a.bin": (4, _good)})
        except Exception as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=install) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors and (tmp_path / "a.bin").read_bytes() == b"saved good"


@pytest.fixture()
def start_app(tmp_path, monkeypatch):
    import src.ui.main_window as mw
    import src.utils.profiles as profiles
    from src.themes import theme_manager

    monkeypatch.setattr(profiles, "SAVES_DIR", tmp_path)
    monkeypatch.setattr(profiles, "DATABASE_PATH", tmp_path / "death_counter.db")
    monkeypatch.setattr(mw.ProfileManager.__init__, "__defaults__", (tmp_path,))
    monkeypatch.setattr(theme_manager, "INSTALLED_THEMES_DIR", tmp_path / "themes")
    made = []

    def start():
        made.append(mw.MainWindow())
        return made[-1]

    yield start
    for window in made:
        window._quit_app()
    QApplication.processEvents()


def _wait_until(done) -> None:
    deadline = time.monotonic() + 10
    while not done() and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)


def test_an_outdated_theme_is_refreshed_after_an_update(start_app, tmp_path) -> None:
    from src.themes import theme_manager

    old = tmp_path / "themes" / "synthwave.qss"
    old.parent.mkdir()
    old.write_text("/* from the last version */")
    start_app()
    _wait_until(lambda: not theme_manager.outdated_themes())
    assert theme_manager.outdated_themes() == []
    assert not theme_manager.is_installed("bonfire")  # never downloaded: left alone


def test_offline_the_old_theme_stays_until_next_time(start_app, online, tmp_path) -> None:
    from src.themes import theme_manager

    old = tmp_path / "themes" / "synthwave.qss"
    old.parent.mkdir()
    old.write_text("/* from the last version */")
    window = start_app()
    (download,) = window._extra_downloads
    done = []
    download.finished.connect(lambda name, error: done.append((name, error)))
    _wait_until(lambda: bool(done))
    assert theme_manager.outdated_themes() == ["synthwave"]  # tried again at the next start
    assert old.read_text() == "/* from the last version */"
