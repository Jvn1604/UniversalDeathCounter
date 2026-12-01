"""
Screenshots of every page and the main pop-ups, dark and light, for a UI
review: python packaging/ui_review_shots.py OUT_DIR

Uses a throwaway profile folder (never your real data) and the real Windows
platform, so fonts and icons render as players see them.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "ui_review")
OUT.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="dudc_review_"))

import src.utils.profiles as profiles  # noqa: E402

profiles.SAVES_DIR, profiles.DATABASE_PATH = TMP, TMP / "death_counter.db"
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication([])
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
import src.ui.main_window as mw  # noqa: E402

mw.ProfileManager.__init__.__defaults__ = (TMP,)
mw.UpdateChecker.check_async = lambda self: None
mw.MainWindow.maybe_show_welcome = lambda self, force=False: None
mw.MainWindow._confirm_close = lambda self: True
mw.HotkeyManager.start = lambda self: None


def settle(seconds: float = 0.8) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


w = mw.MainWindow()
w.resize(1280, 860)
w.show()
db = w._database
game = db.create_game("Elden Ring")
db.set_game_detection(game, "C:/Games/eldenring.exe", "template")
for name in ("Margit", "Godrick", "Rennala"):
    db.create_boss(game, name)
w._reload_games(select_game_id=game)
for _ in range(7):
    w._on_increment()
w._note("Version 2.21.0 is out.", "circle-arrow-up", "Update", lambda: None)
w._note("Another app is using F9 (+1 Death). DUDC keeps trying.", "keyboard", "Change Keys",
        lambda: None)

pages = {"home": mw._PAGE_HOME, "counter": mw._PAGE_COUNTER, "timer": mw._PAGE_TIMER,
         "stats": mw._PAGE_STATS, "detection": mw._PAGE_DETECTION,
         "console": mw._PAGE_CONSOLE}
for theme in ("dark", "light"):
    db.set_setting("theme", theme)
    w._apply_appearance(db.get_all_settings())
    for name, index in pages.items():
        w._show_page(index)
        settle()
        w.grab().save(str(OUT / f"{theme}_{name}.png"))
    w._show_page(mw._PAGE_SETTINGS)
    settings = w._ensure_settings()
    for tab, label in enumerate(("general", "appearance", "overlay", "speedrun", "controls")):
        settings.set_tab(tab)
        settle()
        w.grab().save(str(OUT / f"{theme}_settings_{label}.png"))
    w._show_page(mw._PAGE_HOME)
    settle()
    w._bell.open_panel()
    app.processEvents()
    w._bell._panel.grab().save(str(OUT / f"{theme}_bell.png"))
    w._bell._panel.close()
    w._toggle_overlay()
    settle()
    w._overlay.grab().save(str(OUT / f"{theme}_overlay.png"))
    w._toggle_overlay()
    from src.ui.whats_new_window import WhatsNewWindow

    news = WhatsNewWindow(parent=w)
    news.show()
    settle(0.4)
    news.grab().save(str(OUT / f"{theme}_whats_new.png"))
    news.close()
w._quit_app()
print(f"Saved {len(list(OUT.glob('*.png')))} screenshots in {OUT}")
