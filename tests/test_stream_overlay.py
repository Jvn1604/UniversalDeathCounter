"""The OBS page shows the overlay's whole look, tested without the main window."""

from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.core.settings import Settings  # noqa: E402
from src.overlay.look import OverlayLook  # noqa: E402
from src.utils import stream_overlay  # noqa: E402


@pytest.fixture()
def stream():
    QApplication.instance() or QApplication([])
    page = stream_overlay.StreamOverlay()
    page.start(port=18790)
    yield page
    page.stop()


def _get(stream, name: str) -> tuple[bytes, str]:
    with urllib.request.urlopen(stream.url() + name, timeout=5) as reply:
        return reply.read(), reply.headers["Content-Type"]


def _look(**stored: str) -> OverlayLook:
    return OverlayLook.from_settings(Settings(stored))


def _picture(path: Path) -> Path:
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    assert image.save(str(path))
    return path


def test_the_background_image_reaches_the_page(stream, tmp_path) -> None:
    picture = _picture(tmp_path / "bg.jpg")
    stream.show(_look(overlay_bg_mode="image", overlay_background_image=str(picture),
                      overlay_opacity="0.4"), True)
    state = stream.state()
    assert state["image"] and str(tmp_path) not in str(state)  # a name, not the path
    assert (state["card"], state["border"], state["opacity"]) == ("", "", 0.4)
    assert _get(stream, "image") == (picture.read_bytes(), "image/jpeg")

    stream.show(_look(overlay_bg_mode="dark", overlay_background_image=str(picture)), True)
    with pytest.raises(urllib.error.HTTPError):  # not in use: not served
        _get(stream, "image")


def test_a_missing_image_shows_the_card_like_the_window(stream, tmp_path) -> None:
    gone = str(tmp_path / "gone.png")
    stream.show(_look(overlay_bg_mode="image", overlay_background_image=gone), True)
    assert stream.state()["image"] == "" and stream.state()["card"].startswith("rgba(20,20,22")


def test_the_border_follows_its_setting_and_only_a_card_has_one() -> None:
    assert _look().stream_state(True)["border"] == "rgba(255,77,77,0.47)"
    assert _look(overlay_border="false").stream_state(True)["border"] == ""
    for mode in ("chroma", "transparent"):
        state = _look(overlay_bg_mode=mode).stream_state(True)
        assert (state["border"], state["card"]) == ("", "")  # see-through in OBS, on purpose


def test_a_design_fades_with_opacity_but_never_disappears() -> None:
    assert _look(overlay_design="seal", overlay_opacity="0.6").stream_state(True)["opacity"] == 0.6
    assert OverlayLook(design="seal", opacity=0.0).design_opacity == 0.1


def test_the_window_fades_a_design_like_the_page() -> None:
    from src.overlay.overlay_window import OverlayWindow

    QApplication.instance() or QApplication([])
    pictures = []
    for opacity in ("1.0", "0.5"):
        window = OverlayWindow()
        window.apply_display_settings(Settings({
            "overlay_design": "neon",
            "overlay_opacity": opacity}))
        pictures.append(window.grab().toImage())
    solid, faded = pictures
    for x in range(0, solid.width(), 7):  # every shape, wherever they overlap
        for y in range(0, solid.height(), 7):
            half = solid.pixelColor(x, y).alpha() / 2
            assert abs(faded.pixelColor(x, y).alpha() - half) <= 3, (x, y)


def test_pictures_are_made_only_when_they_change(stream, monkeypatch) -> None:
    made: list[int] = []
    real = stream_overlay.render_png
    monkeypatch.setattr(stream_overlay, "render_png",
                        lambda *a, **k: made.append(a[2]) or real(*a, **k))
    for number in (1, 1, 2):
        stream.show(OverlayLook(design="neon", number=number), True)
    stream.show(OverlayLook(number=3), True)  # the classic card draws no picture
    assert made == [1, 2]
    assert _get(stream, "frame.png")[0].startswith(b"\x89PNG")
    assert _get(stream, "skull.png")[0].startswith(b"\x89PNG")


def test_nothing_is_made_while_the_page_is_off(monkeypatch) -> None:
    monkeypatch.setattr(stream_overlay, "render_png", lambda *_a, **_k: 1 / 0)
    stream_overlay.StreamOverlay().show(OverlayLook(design="neon"), True)
