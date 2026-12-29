"""The overlay's effect when a death counts: when it plays, and that nothing stays moved."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.core.counter_manager import CounterSnapshot
from src.core.settings import Settings
from src.overlay.effects import EFFECTS, paint_effect, splash
from src.overlay.overlay_window import OverlayWindow
from src.utils.stream_overlay import PAGE


@pytest.fixture()
def overlay():
    QApplication.instance() or QApplication([])
    window = OverlayWindow()
    window.set_resizable(False)  # its corner grip shows under the mouse
    window.show()
    yield window
    window._end_effect()
    window.close()


def _deaths(total: int, game: str = "Elden Ring", boss: str | None = "Margit") -> CounterSnapshot:
    return CounterSnapshot(game, boss, 1, total)


def _playing(overlay: OverlayWindow) -> bool:
    return overlay._effect_art is not None


def _ends(overlay: OverlayWindow) -> bool:
    for _ in range(150):
        if not _playing(overlay):
            return True
        QTest.qWait(20)
    return False


@pytest.mark.parametrize("design", ["classic", "neon"])
@pytest.mark.parametrize("effect", [name for name, _label in EFFECTS])
def test_it_plays_and_leaves_the_overlay_as_it_was(overlay, design, effect) -> None:
    look = {"overlay_design": design, "overlay_effect_speed": "fast"}
    overlay.update_counters(_deaths(8))
    overlay.apply_display_settings(Settings({**look, "overlay_effect": "none"}))
    overlay.update_counters(_deaths(9))
    still = overlay.grab().toImage()
    overlay.apply_display_settings(Settings({**look, "overlay_effect": effect}))
    overlay.update_counters(_deaths(8))
    assert not _playing(overlay)
    size = overlay.size()
    overlay.update_counters(_deaths(9))
    assert _playing(overlay) == (effect != "none")
    if effect != "none":
        overlay._effect.setCurrentTime(overlay.look.effect_ms // 4)
        assert overlay.grab().toImage() != still
        assert _ends(overlay)
    assert overlay.size() == size
    assert overlay.grab().toImage() == still


def test_only_a_death_plays_it(overlay) -> None:
    overlay.apply_display_settings(Settings())
    for snapshot in (
        _deaths(5),  # the app started
        _deaths(5), _deaths(4),  # nothing new; undone
        _deaths(90, game="Hades"),  # another game
        _deaths(95, game="Hades", boss=None),  # another boss
    ):
        overlay.update_counters(snapshot)
        assert not _playing(overlay), snapshot
    overlay.apply_display_settings(Settings({"overlay_counter_source": "session"}))
    overlay.apply_display_settings(Settings({"overlay_counter_source": "total"}))  # 1 -> 95
    assert not _playing(overlay)
    overlay.update_counters(_deaths(96, game="Hades", boss=None))
    assert _playing(overlay)
    overlay.apply_display_settings(Settings())  # a change in Settings ends it
    assert not _playing(overlay) and overlay._death_label.isVisible()


def test_a_second_death_during_the_effect_counts_and_plays(overlay) -> None:
    overlay.apply_display_settings(Settings({"overlay_effect_speed": "fast"}))
    for total in (5, 6, 7, 8):
        overlay.update_counters(_deaths(total))
    assert _playing(overlay)
    assert _ends(overlay)
    assert overlay.count_text() == "DEATH - 8" and overlay._death_label.isVisible()


def test_a_hidden_overlay_does_no_work(overlay) -> None:
    overlay.apply_display_settings(Settings())
    overlay.update_counters(_deaths(1))
    overlay.hide()
    overlay.update_counters(_deaths(2))
    assert not _playing(overlay)


def test_the_page_knows_every_effect() -> None:
    assert not splash().isNull()
    for name, _label in EFFECTS[1:]:
        assert f"@keyframes {name} " in PAGE and f".{name} {{ animation" in PAGE
        art = QPixmap(40, 20)
        painter = QPainter(art)
        paint_effect(painter, name, QPixmap.fromImage(QImage(40, 20, QImage.Format.Format_RGB32)),
                     QRectF(0, 0, 40, 20), 0.5)
        painter.end()
