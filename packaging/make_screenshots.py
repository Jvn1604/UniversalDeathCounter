"""
Regenerate the README screenshots in docs/screenshots/ from the real UI.

Run from the project root (Windows, so real fonts are used):
    python packaging/make_screenshots.py

Uses a throwaway data folder filled with demo data, so your own saves are
never touched.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
sys.path.insert(0, str(ROOT))

import src.utils.constants as constants  # noqa: E402

_tmp = Path(tempfile.mkdtemp())
constants.SAVES_DIR = _tmp
constants.DATABASE_PATH = _tmp / "death_counter.db"
constants.LOG_DIR = _tmp / "logs"
constants.LOG_FILE = _tmp / "logs" / "app.log"

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

import src.utils.profiles as profiles  # noqa: E402

profiles.SAVES_DIR, profiles.DATABASE_PATH = _tmp, _tmp / "death_counter.db"
profiles.ProfileManager.__init__.__defaults__ = (_tmp,)

from src.detection.checkup import Finding, ScoreHistory  # noqa: E402
from src.detection.moments import BY_HAND, COUNTED, NEAR_MISS, Moment, jpeg  # noqa: E402
from src.detection.status import WATCHING, Status  # noqa: E402
from src.overlay import designs  # noqa: E402
from src.themes.theme_manager import apply_theme  # noqa: E402
from src.ui import main_window as mw  # noqa: E402
from src.ui.auto_detect_window import AutoDetectWindow, qimage_to_frame  # noqa: E402
from src.ui.check_window import CheckDetectionDialog  # noqa: E402
from src.ui.obs_guide_window import ObsGuideWindow  # noqa: E402
from src.ui.settings_window import SettingsWindow  # noqa: E402
from src.ui.skulls import TIERS, skull_pixmap  # noqa: E402
from src.ui.statistics_window import StatisticsWindow  # noqa: E402

DEMO_BOSSES = [  # (boss, deaths, defeated, days ago)
    ("Margit, the Fell Omen", 14, True, 6),
    ("Godrick the Grafted", 9, True, 5),
    ("Rennala, Queen of the Full Moon", 6, True, 4),
    ("Starscourge Radahn", 22, True, 2),
    ("Malenia, Blade of Miquella", 57, False, 1),
]


# Enough deaths this session for an evolved skull (Demon: horns, blades, crown).
SESSION_DEATHS = 52


def _seed(db) -> tuple[int, int]:
    game = db.create_game("Elden Ring")
    malenia, played = None, []
    for name, deaths, defeated, days in DEMO_BOSSES:
        boss = db.create_boss(game, name)
        session = db.start_session(game)
        for _ in range(deaths):
            db.add_death_event(game, boss, session, +1)
        db.end_session(session)
        played.append((session, days, deaths))
        if defeated:
            db.set_boss_defeated(boss, True)
        else:
            malenia = boss
    with sqlite3.connect(db.path) as file:  # as if played over the last week
        for session, days, deaths in played:
            start = datetime.now(UTC) - timedelta(days=days)
            end = start + timedelta(minutes=30 + 2 * deaths)
            file.execute("UPDATE sessions SET started_at = ?, ended_at = ? WHERE id = ?",
                         (start.isoformat(), end.isoformat(), session))
            file.execute("UPDATE death_events SET timestamp = ? WHERE session_id = ?",
                         (start.isoformat(), session))
    file.close()
    db.create_game("Hollow Knight")
    db.set_game_detection(game, r"C:\Games\ELDEN RING\Game\eldenring.exe", "souls")
    db.set_setting("last_game_id", game)
    db.set_setting("last_boss_id", malenia)
    db.set_setting("pad_increment", "back+dpad_up")
    db.set_setting("pad_undo", "back+dpad_down")
    db.set_setting("quick_start_hidden", "true")  # a set-up player's Home
    return game, malenia


def _settle() -> None:
    """Let freshly shown pages finish laying out before grabbing them."""
    for _ in range(5):
        QApplication.processEvents()
        time.sleep(0.05)


def _save(widget, name: str) -> None:
    _settle()
    widget.grab().save(str(OUT / name))
    print("saved", name)


def _save_on_backdrop(widget, name: str) -> None:
    """The overlay is translucent: show it over a dark, game-like backdrop."""
    QApplication.processEvents()
    shot = widget.grab()
    shot.setDevicePixelRatio(1)  # every pixel as it is: a scaled screen's shot stays sharp
    canvas = QPixmap(shot.width() + 80, shot.height() + 80)
    painter = QPainter(canvas)
    gradient = QLinearGradient(0, 0, canvas.width(), canvas.height())
    gradient.setColorAt(0, QColor("#2b1a12"))
    gradient.setColorAt(0.5, QColor("#3a2a1c"))
    gradient.setColorAt(1, QColor("#121a24"))
    painter.fillRect(canvas.rect(), gradient)
    painter.drawPixmap(40, 40, shot)
    painter.end()
    canvas.save(str(OUT / name))
    print("saved", name)


def _save_skull_tiers(name: str) -> None:
    """Every skull tier in a grid, with the death count where it appears."""
    size, cell_w, cell_h, columns = 96, 132, 150, 8
    rows = (len(TIERS) + columns - 1) // columns
    canvas = QPixmap(columns * cell_w + 24, rows * cell_h + 24)
    canvas.fill(QColor("#0b0c10"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for index, tier in enumerate(TIERS):
        x = 12 + (index % columns) * cell_w
        y = 12 + (index // columns) * cell_h
        painter.drawPixmap(x + (cell_w - size) // 2, y + 4, skull_pixmap(tier.deaths, size))
        label = QRect(x, y + size + 8, cell_w, 40)
        painter.setPen(QColor("#ff3d55"))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(label, Qt.AlignmentFlag.AlignHCenter, str(tier.deaths))
        painter.setPen(QColor("#c9ccd6"))
        painter.setFont(QFont("Segoe UI", 9))
        painter.drawText(label.adjusted(0, 18, 0, 0), Qt.AlignmentFlag.AlignHCenter, tier.name)
    painter.end()
    canvas.save(str(OUT / name))
    print("saved", name)


def _save_designs(name: str) -> None:
    """The five drawn overlay designs, on a dark backdrop."""
    shown = (("Kanji Seal", "seal"), ("Neon Sign", "neon"), ("Tombstone", "tombstone"),
             ("Death Banner", "banner"), ("HUD Panel", "hud"))
    canvas = QPixmap(1080, 470)
    canvas.fill(QColor("#1d2027"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for index, (label, design) in enumerate(shown):
        row = index // 3
        x = 20 + (index % 3) * 350 + (175 if row else 0)
        picture = QPixmap()
        picture.loadFromData(designs.render_png(design, "DEATH", 52, 640))
        picture = picture.scaled(330, 180, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        y = 10 + row * 230
        painter.drawPixmap(x + (330 - picture.width()) // 2, y + (180 - picture.height()) // 2,
                           picture)
        painter.setPen(QColor("#c9ccd6"))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(QRect(x, y + 184, 330, 24), Qt.AlignmentFlag.AlignHCenter, label)
    painter.end()
    canvas.save(str(OUT / name))
    print("saved", name)


def _scene(text: str) -> bytes:
    """A made-up game picture (no real game's), with ``text`` over it."""
    image = QPixmap(960, 540)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky = QLinearGradient(0, 0, 0, 540)
    sky.setColorAt(0, QColor("#26324a"))
    sky.setColorAt(0.65, QColor("#a8644a"))
    sky.setColorAt(1, QColor("#1c1a20"))
    painter.fillRect(image.rect(), sky)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#15151b"))
    for x, top in ((60, 250), (130, 180), (210, 290), (640, 210), (720, 150), (800, 260)):
        painter.drawRect(x, top, 64, 540 - top)
    painter.drawEllipse(-100, 420, 1200, 300)
    if text:
        painter.fillRect(image.rect(), QColor(0, 0, 0, 120))
        painter.setPen(QColor("#b3201c"))
        painter.setFont(QFont("Georgia", 66, QFont.Weight.Bold))
        painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return jpeg(qimage_to_frame(image.toImage()))


def _save_check(parent, name: str) -> None:
    """Check Detection with made-up scores and decisions."""
    history, now, clock = ScoreHistory(), time.monotonic(), datetime(2026, 1, 1, 21, 4, 12)
    history.scores.extend(
        (now - 600 + second, 0.18 + 0.04 * (second % 7) / 7) for second in range(600))
    for ago, peak in ((430, 0.97), (190, 0.72), (60, 0.95)):
        for step in range(6):
            history.scores[600 - ago + step] = (now - ago + step, peak)
        if peak > 0.8:
            history.deaths.append(now - ago)
    for kind, text, score, ago in (
        (COUNTED, "YOU DIED", 0.97, 430), (NEAR_MISS, "YOU DINED", 0.72, 190),
        (BY_HAND, "", 0.24, 120), (COUNTED, "YOU DIED", 0.95, 60),
    ):
        history.moments.add(
            Moment(1, kind, clock - timedelta(seconds=ago), _scene(text), score, 0.8))
    finding = Finding("Deaths are being counted",
                      "The last death screen matched 95%, and it counts at 80%.", good=True)
    dialog = CheckDetectionDialog(
        lambda: (finding, "Watching game.exe for deaths", 0.8), history, parent)
    apply_theme(dialog, "dark")
    dialog.resize(740, dialog.height())
    dialog.show()
    _save(dialog, name)
    dialog.close()


def main() -> int:
    app = QApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)

    mw.UpdateChecker.check_async = lambda self: None  # never online
    mw.find_known_saves = lambda **_: []  # nor your own games' saves
    mw.HotkeyManager.start = lambda self: None  # no warning about keys the real app holds
    window = mw.MainWindow()
    window._death_watcher.status_changed.disconnect()  # the game isn't running here
    game, _ = _seed(window._database)
    game = window._own_profile(game)  # each game in its own profile, as in the app
    db = window._database
    window._toast.hide()
    window._update_card.set_state("current")
    window._session_manager.start_new_session(game)
    for _ in range(SESSION_DEATHS):
        window._on_increment()
    window._detect_status_label.show_status(
        Status(WATCHING, "Watching eldenring.exe for deaths"))
    window._detect_last_label.setText("Death auto-counted at 21:04:12 (F11 to undo)")
    window.resize(1000, 900)  # tall enough for the week chart and boss progress
    window.show()
    _save(window, "main-window.png")
    window._show_page(mw._PAGE_COUNTER)
    _save(window, "death-counter.png")
    window._show_page(mw._PAGE_STATS)
    _save(window, "dashboard-stats.png")
    window._show_page(mw._PAGE_HOME)

    overlay = window._overlay
    overlay.resize(300, 170)
    overlay.show()
    _save_on_backdrop(overlay, "overlay-dark.png")
    db.set_setting("overlay_bg_mode", "chroma")
    window._apply_saved_settings()
    _save(overlay, "overlay-chroma.png")
    db.set_setting("overlay_bg_mode", "dark")
    window._apply_saved_settings()
    overlay.hide()

    stats = StatisticsWindow(db, window._statistics_service, game, "Elden Ring", parent=window)
    apply_theme(stats, "dark")
    stats.resize(820, 560)
    stats.show()
    stats.findChild(QTabWidget).setCurrentIndex(1)
    _save(stats, "statistics.png")
    stats.close()

    setup = AutoDetectWindow(db, game, "Elden Ring", parent=window)
    apply_theme(setup, "dark")
    setup.show()
    _save(setup, "auto-detect.png")
    setup.close()

    settings = SettingsWindow(db, gamepad=None, hotkeys=None, parent=window)
    apply_theme(settings, "dark")
    settings.show()
    settings.resize(720, 720)
    settings.findChild(QTabWidget).setCurrentIndex(SettingsWindow.TAB_CONTROLS)
    _save(settings, "controls.png")
    settings.close()

    guide = ObsGuideWindow(
        "Ctrl+F12", Path(r"C:\Program Files\DUDC\saves\deaths.txt"), lambda: None, lambda: None,
        lambda: "", parent=window,
    )
    apply_theme(guide, "dark")
    guide.show()
    _save(guide, "obs-guide.png")
    guide.close()

    _save_check(window, "check-detection.png")
    _save_designs("overlay-designs.png")
    _save_skull_tiers("skull-tiers.png")
    window._quit_app(confirm=False)
    app.processEvents()
    return 0


if __name__ == "__main__":
    sys.exit(main())
