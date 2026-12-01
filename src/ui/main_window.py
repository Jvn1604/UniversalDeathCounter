"""
Main application window.

Wires together the database (per active profile), core managers, hotkeys,
overlay, system tray, deaths.txt stream output, update checker, and theme
system into the primary user-facing UI.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPixmap,
    QRadialGradient,
    QScreen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from src.core import game_profiles
from src.core.counter_manager import CounterManager, CounterSnapshot
from src.core.session_manager import SessionManager
from src.core.speedrun import (
    AHEAD,
    BEHIND,
    FINISHED,
    GOLD,
    IDLE,
    RUNNING,
    RunRecord,
    SpeedrunController,
    SpeedrunTimer,
    format_time,
)
from src.core.statistics import StatisticsService
from src.database.database import SCREEN_DEATH, SCREEN_PAUSE, SCREEN_VICTORY, Database
from src.detection.death_watcher import (
    ACTIVITY_BACKGROUND,
    ACTIVITY_CLOSED,
    ACTIVITY_LOADING,
    ACTIVITY_NOT_RESPONDING,
    ACTIVITY_PAUSE_SCREEN,
    DeathWatcher,
    WatchConfig,
)
from src.detection.game_window import (
    capture_game_frame,
    detection_available,
    display_of_front_window,
    exe_display_name,
    list_displays,
    list_windows,
    request_capture_permission,
    running_exe_paths,
)
from src.detection.log_watcher import LogWatchConfig, LogWatcher, compile_death_pattern
from src.detection.matchers import (
    OPTION_MATCH_THRESHOLD,
    SOULS_PRESET_EXES,
    DeathTemplate,
    HealthBarMatcher,
    build_matcher,
    build_screen_matcher,
    match_threshold,
)
from src.detection.obs_client import DEFAULT_HOST as OBS_DEFAULT_HOST
from src.detection.obs_client import DEFAULT_PORT as OBS_DEFAULT_PORT
from src.detection.obs_client import ObsClient, ObsError
from src.detection.save_deaths import find_known_saves
from src.detection.save_watcher import SaveWatcher, load_config, shown_count
from src.hotkeys.gamepad import GamepadManager, combo_label
from src.hotkeys.hotkey_manager import HotkeyManager
from src.overlay.designs import DESIGNS, is_design
from src.overlay.designs import render_png as render_design_png
from src.overlay.overlay_window import OverlayWindow, available_screen_rects
from src.themes.theme_manager import active_theme, apply_theme, outdated_themes, theme_info
from src.ui import dashboard, icons
from src.ui.about_window import AboutWindow
from src.ui.add_game_wizard import (
    DEATH_HEALTH,
    DEATH_KEYS,
    DEATH_LOG,
    DEATH_SAVE,
    DEATH_SCREEN,
    SOURCE_DISPLAY,
    AddGameWizard,
    DeathMethodDialog,
    RunningGameDialog,
)
from src.ui.auto_detect_window import (
    AutoDetectWindow,
    CalibrationDialog,
    DeathScreenDialog,
    HealthBarDialog,
    first_death_hint,
)
from src.ui.boss_window import BossWindow
from src.ui.dashboard import BossRanking, ProgressRing, SkullBadge, StartBanner, WeekChart
from src.ui.death_log_window import DeathLogWindow
from src.ui.guide_dialog import (
    ACTION_ADD_EXE,
    ACTION_APPEARANCE,
    ACTION_BOSSES,
    ACTION_CONSOLE,
    ACTION_CONTROLS,
    ACTION_COUNTER,
    ACTION_DETECTION,
    ACTION_OBS,
    ACTION_OVERLAY,
    ACTION_REPORT,
    ACTION_SAVE,
    ACTION_TEMPLATE,
    ACTION_TIMER,
    STEPS,
    GuideDialog,
)
from src.ui.library_window import Fetcher, LibraryDialog
from src.ui.mini_window import MiniWindow
from src.ui.notifications import NotificationBell
from src.ui.obs_guide_window import ObsGuideWindow
from src.ui.report_window import ErrorLogWindow, ProblemCounter, ReportBugDialog
from src.ui.session_history_window import SessionHistoryWindow
from src.ui.settings_window import SettingsWindow
from src.ui.skulls import skull_pixmap, tier_index
from src.ui.statistics_window import StatisticsWindow
from src.ui.theme_picker import ThemeDownload
from src.ui.timer_window import RunHistoryDialog, SplitsDialog, TimerWindow
from src.ui.whats_new_window import WhatsNewWindow
from src.ui.widgets import (
    ActionButton,
    AutoHideLabel,
    BentoGrid,
    CreditCard,
    HeroCard,
    NavToggle,
    ResponsiveGrid,
    StatTile,
    StatusPill,
    Toast,
    UpdateCard,
    card,
    drawable,
    field,
    glow,
    guard_wheel,
    nav_button,
    page_header,
    row,
    section_title,
)
from src.utils import artwork, changelog, presets, save_files
from src.utils.backgrounds import cover, load_background
from src.utils.constants import (
    APP_BRAND,
    APP_NAME,
    APP_SHORT_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    BUG_SHEET_URL,
    CONTROL_ACTIONS,
    CREATOR_CHANNEL_URL,
    CREATOR_NAME,
    DEFAULT_COUNTER_SOURCE,
    DEFAULT_HOTKEY_INCREMENT,
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_OFF,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
    EDITIONS,
    FEATURES,
    ICONS_DIR,
    OPTION_OBS_SOURCE,
    OPTION_SCREEN_DISPLAY,
    OPTION_WINDOW_TITLE,
    SAVES_DIR,
    SETTING_BOSS_AUTO_ADVANCE,
    SETTING_BOSS_AUTO_SPLIT,
    SETTING_BOSS_DETECTION,
    SETTING_CHECK_UPDATES,
    SETTING_CONFIRM_CLOSE,
    SETTING_DEATHS_TXT_ENABLED,
    SETTING_DEATHS_TXT_PATH,
    SETTING_DEATHS_TXT_TEMPLATE,
    SETTING_DETECT_FLASH,
    SETTING_DETECT_SOUND,
    SETTING_DETECTION_COOLDOWN,
    SETTING_EDITION_APPLIED,
    SETTING_FEATURE_CONSOLE,
    SETTING_FEATURE_COUNTER,
    SETTING_FEATURE_MINI,
    SETTING_FEATURE_STATS,
    SETTING_FEATURE_TIMER,
    SETTING_GAME_ARTWORK,
    SETTING_HOTKEY_CALIBRATE,
    SETTING_HOTKEY_INCREMENT,
    SETTING_HOTKEY_UNDO,
    SETTING_LAST_BOSS_ID,
    SETTING_LAST_GAME_ID,
    SETTING_LAST_PAGE,
    SETTING_LAST_SEEN_VERSION,
    SETTING_MAIN_WINDOW_GEOMETRY,
    SETTING_MINI_GEOMETRY,
    SETTING_MINIMIZE_TO_TRAY,
    SETTING_OBS_HOST,
    SETTING_OBS_PASSWORD,
    SETTING_OBS_PORT,
    SETTING_OVERLAY_ALWAYS_ON_TOP,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_CLICK_THROUGH,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_EVER_SHOWN,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_GEOMETRY,
    SETTING_OVERLAY_LOCKED,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_STATE,
    SETTING_PHONE_REMOTE,
    SETTING_PHONE_REMOTE_KEY,
    SETTING_QUICK_START_HIDDEN,
    SETTING_SAVE_DEATHS_PREFIX,
    SETTING_SIDEBAR_COLLAPSED,
    SETTING_STREAM_OVERLAY,
    SETTING_THEME,
    SETTING_TIMER_AUTOSAVE,
    SETTING_TIMER_COMPARISON,
    SETTING_TIMER_DIGITS,
    SETTING_TIMER_GEOMETRY,
    SETTING_TIMER_METHOD,
    SETTING_TIMER_PAUSE_BACKGROUND,
    SETTING_TIMER_PAUSE_LOADING,
    SETTING_TIMER_PAUSE_NOT_RESPONDING,
    SETTING_TIMER_PAUSE_ON_CLOSE,
    SETTING_TIMER_PAUSE_SCREENS,
    SETTING_TIMER_VISIBLE,
    SETTING_UI_BG_DIM,
    SETTING_UI_BG_IMAGE,
    SETTING_UI_COUNTER_COLOR,
    SETTING_UI_FONT,
    SETTING_UI_TEXT_COLOR,
    SETTING_WELCOME_SHOWN,
    pad_setting,
)
from src.utils.exporters import write_csv_summary
from src.utils.game_templates import add_template_bosses, get_template, get_template_names
from src.utils.logger import get_logger
from src.utils.phone_remote import ACTIONS as PHONE_ACTIONS
from src.utils.phone_remote import PhoneRemote, new_key
from src.utils.platform_info import IS_WINDOWS, program_file_filter
from src.utils.profiles import DEFAULT_PROFILE_NAME, ProfileManager
from src.utils.screens import display_name, fit_to_screens, screen_index_at
from src.utils.stream_overlay import StreamOverlay
from src.utils.stream_writer import render_template, write_deaths_file
from src.utils.update_checker import UpdateChecker, earlier_releases
from src.utils.updater import (
    INSTALLER_ARGS,
    INSTALLER_NAME,
    ROLLBACK_ARGS,
    UpdateError,
    download_installer,
    edition_file,
    is_installed_copy,
    launch_installer,
)

logger = get_logger(__name__)

# Last entry of the Game dropdown, which opens the add-game-from-.exe flow.
_ADD_GAME_SENTINEL = "__add_game_from_exe__"
_ADD_GAME_LABEL = "+ Add a game…"
_GAME_LAUNCH_POLL_MS = 3000
_AUTOSAVE_MS = 10_000  # a run in progress is saved this often (crash recovery)
_PROGRESS_SAVE_MS = 5 * 60_000  # the auto-save file (save_files) is rewritten this often
_UPDATE_RECHECK_MS = 6 * 60 * 60 * 1000  # while open, look for a new version this often
# What makes the speedrun timer's game time stop: (reason shown, setting).
_GAME_TIME_PAUSES = {
    ACTIVITY_LOADING: ("Loading", SETTING_TIMER_PAUSE_LOADING),
    ACTIVITY_PAUSE_SCREEN: ("Game paused", SETTING_TIMER_PAUSE_SCREENS),
    ACTIVITY_NOT_RESPONDING: ("Game not responding", SETTING_TIMER_PAUSE_NOT_RESPONDING),
    ACTIVITY_BACKGROUND: ("Game in background", SETTING_TIMER_PAUSE_BACKGROUND),
}
# Timer keys besides Start/Split are only registered while a run is going:
# a registered hotkey is swallowed system-wide, and these default to number-
# pad digits, which would otherwise stop typing in every other app.
_RUN_ONLY_ACTIONS = ("timer_pause", "timer_reset", "timer_undo", "timer_skip")
# Keys of the death counter (freed when it's switched off: a speedrun timer only).
_COUNTER_ACTIONS = ("increment", "decrement", "undo", "toggle_overlay", "calibrate",
                    "prev_boss", "next_boss", "boss_defeated")
# Timer page buttons: (label, icon).
_TIMER_BUTTONS = {
    "split": ("Start / Split", "flag"),
    "pause": ("Pause", "pause"),
    "undo": ("Undo", "undo-2"),
    "skip": ("Skip", "skip-forward"),
    "reset": ("Reset", "rotate-ccw"),
}


class _UpdateDownload(QObject):
    """Downloads the update installer on a worker thread and reports back by signal."""

    progress = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, url: str, size: int, destination: Path) -> None:
        super().__init__()
        self._url, self._size, self._destination = url, size, destination
        self.cancelled = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="UpdateDownload", daemon=True).start()

    def _run(self) -> None:
        try:
            path = download_installer(
                self._url, self._destination, self._size, self.progress.emit, self.cancelled
            )
        except UpdateError as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(str(path))


# Sidebar pages, in stack order: (name, icon).
(
    _PAGE_HOME,
    _PAGE_COUNTER,
    _PAGE_TIMER,
    _PAGE_STATS,
    _PAGE_DETECTION,
    _PAGE_CONSOLE,
    _PAGE_SETTINGS,
) = range(7)
_PAGES = (
    ("Home", "house"),
    ("Death Counter", "skull"),
    ("Timer", "timer"),
    ("Stats", "chart-column"),
    ("Detection", "scan-eye"),
    ("Console", "gamepad-2"),
)
_PAGE_NAMES = [name for name, _icon in _PAGES] + ["Settings"]  # Settings sits under Tools
_COMPACT_BELOW = 820  # page width (px) under which rows rearrange to fit
_SIDEBAR_WIDTH, _SIDEBAR_COLLAPSED_WIDTH = 214, 68
_TIMER_STATUS_COLORS = {AHEAD: "#3ad07a", BEHIND: "#ff5c5c", GOLD: "#ffd24a"}
_MODE_NAMES = {
    DETECTION_MODE_OFF: "Off",
    DETECTION_MODE_TEMPLATE: "Death screen",
    DETECTION_MODE_SOULS: "Souls preset",
    DETECTION_MODE_HEALTH: "Health bar",
    DETECTION_MODE_LOG: "Log file",
}
# Caption under the big number, by the "Big number shows" setting.
_COUNTER_CAPTIONS = {
    "session": "DEATHS THIS SESSION",
    "boss": "DEATHS ON THIS BOSS",
    "total": "ALL-TIME DEATHS",
    "run": "DEATHS THIS RUN",
    "save": "IN-GAME DEATHS (SAVE FILE)",
}


class _BackgroundHost(QWidget):
    """
    Central widget that paints what's behind the see-through panels: the
    player's background image, or the theme's soft colored glow (Glass, Clay).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image: QPixmap | None = None
        self._scaled: QPixmap | None = None  # cache: redrawn only on resize or change
        self._dim = QColor(0, 0, 0, 0)
        self._base = QColor(0, 0, 0)
        self._backdrop: tuple = ()

    def set_background(
        self,
        image: QPixmap | None,
        dim_color: QColor,
        base: str = "#000000",
        backdrop: tuple = (),
    ) -> None:
        """
        ``image`` (None for none) under a ``dim_color`` layer that keeps text
        readable; without an image, the theme's ``backdrop`` glow on ``base``.
        """
        self._image, self._scaled, self._dim = image, None, dim_color
        self._base, self._backdrop = QColor(base), backdrop if image is None else ()
        self.update()

    def has_image(self) -> bool:
        return self._image is not None

    def _render_backdrop(self) -> QPixmap:
        pixmap = QPixmap(self.size())
        pixmap.fill(self._base)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        span = max(self.width(), self.height())
        for x, y, radius, color, alpha in self._backdrop:
            center = QPointF(x * self.width(), y * self.height())
            gradient = QRadialGradient(center, radius * span)
            glow = QColor(color)
            glow.setAlpha(alpha)
            gradient.setColorAt(0.0, glow)
            glow.setAlpha(alpha * 3 // 5)  # a wide, soft falloff, like a blur
            gradient.setColorAt(0.5, glow)
            glow.setAlpha(0)
            gradient.setColorAt(1.0, glow)
            painter.setBrush(gradient)
            painter.drawEllipse(center, radius * span, radius * span)
        painter.end()
        return pixmap

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._image is not None or self._backdrop:
            if self._scaled is None or self._scaled.size() != self.size():
                self._scaled = (
                    cover(self._image, self.size())
                    if self._image is not None
                    else self._render_backdrop()
                )
            painter = QPainter(self)
            painter.drawPixmap(0, 0, self._scaled)
            if self._image is not None:
                painter.fillRect(self.rect(), self._dim)
            painter.end()
        super().paintEvent(event)


class MainWindow(QMainWindow):
    """The application's primary window."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(820, 600)
        self.resize(1000, 700)

        icon_path = ICONS_DIR / "app_icon.ico"  # multi-size: crisp in title bar and tray
        self._app_icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()
        self.setWindowIcon(self._app_icon)

        # --- Profile + core wiring ---
        self._profile_manager = ProfileManager()
        self._moved_on_start = self._games_into_own_profiles()
        self._database = Database(self._profile_manager.active_db_path())
        self._session_manager = SessionManager(self._database)
        self._counter_manager = CounterManager(self._database, self._session_manager)
        self._statistics_service = StatisticsService(self._database)
        self._overlay = OverlayWindow()
        self._overlay.menu_requested.connect(self._overlay_context_menu)
        # "Hide From My Screen": the window is hidden but the overlay stays ON,
        # so the stream page (OBS Browser Source) keeps showing it.
        self._overlay_hidden_local = False
        self._stream = StreamOverlay(self)
        self._stream_skull_key: tuple = ()
        self._wanted_places: dict = {}  # window -> its saved place, while that display is away
        self._app_placed: dict = {}  # window -> geometry the app gave it (not the player)
        self._place_save = QTimer(self)
        self._place_save.setSingleShot(True)
        self._place_save.setInterval(800)
        self._place_save.timeout.connect(self._remember_window_places)
        self._stream_frame_key = ""  # the drawn design last sent to the stream page
        self._last_snapshot: CounterSnapshot | None = None
        self._overlay.settings_requested.connect(self._open_overlay_settings)
        self._mini = MiniWindow()
        self._phone_remote = PhoneRemote(self)
        self._phone_remote.action_requested.connect(self._on_phone_action)
        self._phone_remote.phone_seen.connect(self._on_phone_seen)
        self._mini.action_requested.connect(self._on_mini_action)
        self._timer_window = TimerWindow()
        self._timer_window.action_requested.connect(self._on_timer_window_action)
        self._timer_window.geometry_changed.connect(lambda: self._place_save.start())
        self._speedrun: SpeedrunController | None = None
        self._death_watcher = DeathWatcher(parent=self)
        self._save_watcher = SaveWatcher(self)
        self._save_watcher.config_changed.connect(self._on_save_config_changed)
        self._save_watcher.status_changed.connect(self._on_save_status)
        self._log_watcher = LogWatcher(parent=self)
        self._detection_paused = False  # not persisted: every launch starts active
        self._quitting = False
        self._closed = False  # cleanup ran; a second close must not touch the database
        self._run_keys_active = False  # see _RUN_ONLY_ACTIONS
        self._update_page_url = ""
        self._update_version = ""
        # True once this session has written a crash-recovery snapshot. Until
        # then a snapshot in the settings belongs to a crashed earlier run,
        # waiting for the recovery prompt, and must not be cleared.
        self._autosave_written = False
        self._menu_icons: list[tuple[QAction, str]] = []  # re-tinted with the theme
        self._guide: GuideDialog | None = None
        # Home's charts and the guide's checklist: refreshed once after a burst of changes.
        self._home_refresh = QTimer(self)
        self._home_refresh.setSingleShot(True)
        self._home_refresh.setInterval(150)
        self._home_refresh.timeout.connect(self._refresh_home)
        self._overlay.visibility_changed.connect(self._on_overlay_visibility)

        self._artwork: dict[int, QPixmap] = {}  # loaded banners, per game
        self._artwork_wanted = False  # the player asked: say so if none is found
        # Errors logged this session turn the bug button red.
        self._problems = ProblemCounter(self)
        self._artwork_fetcher = artwork.ArtworkFetcher(self)
        self._artwork_fetcher.finished.connect(self._on_artwork_found)
        self._update_window_title()
        self._build_menu()
        self._build_ui()
        self._problems.problem_logged.connect(self._on_problem_logged)
        self._toast = Toast(self.centralWidget())
        guard_wheel(self)  # scrolling a page never changes a drop-down or number box
        self._set_sidebar_collapsed(
            self._database.get_setting(SETTING_SIDEBAR_COLLAPSED, "false") == "true", save=False
        )
        self._rebuild_profile_menu()  # again, now that the header's profile box exists
        self._detect_status_label.add_mirror(self._detect_status_label_mirror)
        self._detect_status_label.add_mirror(self._home_detect)
        self._build_tray()
        self._setup_hotkeys()
        self._setup_death_watcher()
        self._apply_saved_settings()
        self._restore_main_geometry()
        QGuiApplication.instance().screenRemoved.connect(self._on_screen_removed)
        QGuiApplication.instance().screenAdded.connect(self._on_screen_added)
        self._reload_games()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(_AUTOSAVE_MS)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()
        self._last_progress_save = ""  # skip rewriting an unchanged auto-save
        # A full save file shortly after any change (deaths are saved instantly anyway).
        self._progress_soon = QTimer(self)
        self._progress_soon.setSingleShot(True)
        self._progress_soon.setInterval(15_000)
        self._progress_soon.timeout.connect(self._write_progress_autosave)
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(_PROGRESS_SAVE_MS)
        self._progress_timer.timeout.connect(self._write_progress_autosave)
        self._progress_timer.start()
        # Windows shutting down or logging off (the app in the tray): save first.
        QGuiApplication.instance().commitDataRequest.connect(
            lambda _manager: self._write_progress_autosave()
        )
        QShortcut(QKeySequence.StandardKey.Save, self, self._save_progress)
        # Once the window is up; a QTimer (not singleShot) so closing can cancel it.
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setSingleShot(True)
        self._recovery_timer.timeout.connect(self._offer_run_recovery)
        icons.name_icon_buttons(self)
        # Buttons take focus from Tab only: a mouse click leaves no focus ring behind.
        for button in self.findChildren(QPushButton):
            if button.focusPolicy() == Qt.FocusPolicy.StrongFocus:
                button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        QTimer.singleShot(2500, self._whats_new_after_update)
        if self._moved_on_start:
            self._note(
                "Each game has its own profile now (top right). A copy of your data from "
                "before is in Saved Progress.", "users", "Open Folder", self._open_saves_folder,
            )
            QTimer.singleShot(1500, lambda: self._toast.show_message(
                "Each game has its own profile now: pick a game top right. A copy of your "
                "data from before is in Saved Progress.", "OK", lambda: None,
                seconds=10, icon="users",
            ))
        self._recovery_timer.start(0)
        self._maybe_check_updates()
        self._refresh_downloaded_themes()
        if (self._database.get_setting(SETTING_PHONE_REMOTE, "false") == "true"
                and self._feature_on(SETTING_FEATURE_CONSOLE)):
            self._set_phone_remote(True)
        if self._database.get_setting(SETTING_STREAM_OVERLAY, "false") == "true":
            self._set_stream_overlay(True)

    def _update_window_title(self) -> None:
        profile = self._profile_manager.active_profile
        suffix = "" if profile == DEFAULT_PROFILE_NAME else f"  —  {profile}"
        self.setWindowTitle(f"{APP_NAME}{suffix}")

    def _profile_has_games(self, name: str) -> bool:
        if name == self._profile_manager.active_profile and hasattr(self, "_database"):
            return bool(self._database.get_games())
        try:
            database = Database(self._profile_manager.db_path(name))
            try:
                return bool(database.get_games())
            finally:
                database.close()
        except Exception:  # noqa: BLE001 - a broken profile file: call it empty
            return False

    # ----------------------------------------------------------------
    # Menu
    # ----------------------------------------------------------------
    def _build_menu(self) -> None:
        """
        The top bar's menus: profiles, and the "more" menu (backups, about, quit).

        Everything else has one home: pages in the sidebar, the overlay and
        tools under Tools, the timer window and splits on the Timer page.
        """
        self._profile_menu = QMenu(self)
        self._rebuild_profile_menu()
        menu = self._more_menu = QMenu(self)
        save = self._menu_action(menu, "save", "Save Progress…", self._save_progress)
        save.setShortcut(QKeySequence.StandardKey.Save)  # shown; the QShortcut fires it
        save.setShortcutVisibleInContextMenu(True)
        self._menu_action(menu, "upload", "Load Save…", self._load_save)
        menu.addSeparator()
        self._menu_action(menu, "scroll-text", "Error Log…", self._open_error_log)
        self._menu_action(
            menu, "bug", "Bug Sheet (report or see known bugs)",
            lambda: QDesktopServices.openUrl(QUrl(BUG_SHEET_URL)),
        )
        menu.addSeparator()
        self._menu_action(menu, "sparkles", "What's New", self._open_whats_new)
        self._menu_action(menu, "info", "About", self._open_about_window)
        self._menu_action(menu, "rotate-ccw", "Roll Back to an Earlier Version…", self._roll_back)
        menu.addSeparator()
        self._menu_action(menu, "trash-2", "Clear All Data…", self._clear_all_data)
        self._menu_action(menu, "power", "Quit", self._quit_app)

    def _menu_action(
        self, menu: QMenu, icon_name: str, text: str, handler: Callable[[], object]
    ) -> QAction:
        """A menu entry with a themed icon."""
        action = menu.addAction(icons.icon(icon_name, icons.color(icons.NORMAL), size=16), text)
        action.triggered.connect(lambda _=False: handler())
        self._menu_icons.append((action, icon_name))
        return action

    def _rebuild_profile_menu(self) -> None:
        self._profile_menu.clear()
        active = self._profile_manager.active_profile
        combo = getattr(self, "_profile_combo", None)  # built after the menu
        if combo is not None:
            combo.blockSignals(True)
            combo.clear()
            game_icon = icons.icon("gamepad-2", icons.color(icons.NORMAL), size=16)
            for name in self._profile_manager.list_profiles():
                label = name
                if name == DEFAULT_PROFILE_NAME and not self._profile_has_games(name):
                    label = f"{name} (no game)"
                combo.addItem(game_icon, label, userData=name)
            combo.addItem(icons.icon("plus", icons.color(icons.NORMAL), size=16),
                          "Add a game…", userData=_ADD_GAME_SENTINEL)
            combo.setCurrentIndex(max(combo.findData(active), 0))
            combo.blockSignals(False)
        for name in self._profile_manager.list_profiles():
            action = self._profile_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == active)
            action.triggered.connect(lambda _=False, n=name: self._switch_profile(n))
        self._profile_menu.addSeparator()
        add_action = self._profile_menu.addAction("Add a Game…")
        add_action.triggered.connect(lambda: self._show_add_game_menu(self._profile_combo))
        new_action = self._profile_menu.addAction("New Empty Profile…")
        new_action.triggered.connect(self._create_profile)
        delete_action = self._profile_menu.addAction("Delete a Game's Profile…")
        delete_action.triggered.connect(self._delete_profile)

    # ----------------------------------------------------------------
    # Central UI
    # ----------------------------------------------------------------
    def _build_ui(self) -> None:
        """Top bar, sidebar navigation, and a stack of pages (Home, Timer, Stats, Detection)."""
        central = self._background = _BackgroundHost()
        self.setCentralWidget(central)
        shell = QVBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self._build_top_bar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._pages = QStackedWidget()
        self._responsive: list[ResponsiveGrid] = []  # rows that rearrange when narrow
        self._sidebar = self._build_sidebar()
        body.addWidget(self._sidebar)
        body.addWidget(self._pages, 1)
        shell.addLayout(body, 1)

        for builder in (
            self._build_home_page,
            self._build_counter_page,
            self._build_timer_page,
            self._build_stats_page,
            self._build_detection_page,
            self._build_console_page,
        ):
            page = builder()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            self._pages.addWidget(scroll)
        # Settings is built the first time it's opened (it's big; startup stays quick).
        self._settings: SettingsWindow | None = None
        self._settings_host = QWidget()
        QVBoxLayout(self._settings_host).setContentsMargins(10, 8, 10, 4)
        self._pages.addWidget(self._settings_host)
        self._pages.installEventFilter(self)  # resizes: see _fit_to_width
        self._pages.currentChanged.connect(self._on_page_changed)
        self._page_timer = QTimer(self)  # live Timer page while it's showing
        self._page_timer.timeout.connect(self._refresh_timer_page)
        last_page = self._database.get_setting(SETTING_LAST_PAGE, "")
        self._show_page(
            int(last_page) if last_page.isdigit() and int(last_page) < _PAGE_SETTINGS
            else _PAGE_HOME
        )

    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 10, 14, 10)
        layout.setSpacing(8)
        logo_label = QLabel()
        logo = QPixmap(str(ICONS_DIR / "app_icon_128.png"))
        if not logo.isNull():
            logo.setDevicePixelRatio(logo.width() / 40)
            logo_label.setPixmap(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title_label = QLabel(APP_BRAND)
        title_label.setObjectName("TitleLabel")
        subtitle_label = QLabel(APP_SUBTITLE.upper())
        subtitle_label.setObjectName("Subtitle")
        titles.addWidget(title_label)
        titles.addWidget(subtitle_label)
        layout.addWidget(logo_label)
        layout.addSpacing(4)
        layout.addLayout(titles)
        layout.addSpacing(14)
        self._page_badge = QLabel()
        self._page_badge.setObjectName("PageBadge")
        layout.addWidget(self._page_badge)
        self._saved_label = QLabel()
        self._saved_label.setObjectName("Muted")
        self._saved_label.setToolTip(
            "Everything saves by itself: each death the moment it happens, and a full save "
            "file shortly after any change and when you close.\n"
            "Menu (top right) → Save Progress makes an extra copy wherever you like."
        )
        layout.addSpacing(12)
        layout.addWidget(self._saved_label)
        layout.addStretch(1)

        # The game being played: each game has a profile of its own.
        game_caption = QLabel("GAME")
        game_caption.setObjectName("ProfileCaption")
        self._profile_combo = QComboBox()
        self._profile_combo.setObjectName("ProfileCombo")
        self._profile_combo.setToolTip(
            "The game you're playing. Each game has its own profile: its deaths, bosses "
            "and detection setup. Your keys and look are the same in all of them."
        )
        self._profile_combo.setMinimumWidth(210)
        self._profile_combo.activated.connect(self._on_profile_box)
        profile_button = self._top_button("users", "Games and profiles: switch, add or delete")
        profile_button.setMenu(self._profile_menu)
        self._bell = NotificationBell()
        for text, icon, label, action in getattr(self, "_early_notes", []):
            self._bell.add(text, icon, label, action)  # from before the bar existed
        self._bug_button = self._top_button("bug", "Report a bug or glitch")
        self._bug_button.clicked.connect(self._open_report_bug)
        help_button = self._top_button("circle-help", "Guide: how everything works")
        help_button.clicked.connect(lambda: self.maybe_show_welcome(force=True))
        more_button = self._top_button("ellipsis-vertical", "Backups, About, Quit")
        more_button.setMenu(self._more_menu)
        layout.addWidget(game_caption)
        layout.addSpacing(6)
        layout.addWidget(self._profile_combo)
        layout.addWidget(profile_button)
        layout.addSpacing(4)
        layout.addWidget(self._bell)
        layout.addWidget(self._bug_button)
        layout.addWidget(help_button)
        layout.addWidget(more_button)
        return bar

    @staticmethod
    def _top_button(icon_name: str, tooltip: str) -> QPushButton:
        button = QPushButton()
        button.setObjectName("TopIconButton")
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        icons.set_icon(button, icon_name, size=19)
        return button

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(_SIDEBAR_WIDTH)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 8, 0, 12)
        layout.setSpacing(1)
        menu_title = QLabel("MENU")
        menu_title.setObjectName("NavSection")
        self._collapse_btn = QPushButton()
        self._collapse_btn.setObjectName("TopIconButton")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.clicked.connect(
            lambda: self._set_sidebar_collapsed(not self._sidebar_collapsed)
        )
        header = self._sidebar_header = QHBoxLayout()
        header.setContentsMargins(0, 0, 12, 0)
        header.addWidget(menu_title, 1)
        header.addWidget(self._collapse_btn, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(header)
        self._nav_titles = [(menu_title, "MENU")]
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []
        for index, (text, icon_name) in enumerate(_PAGES):
            button = nav_button(text, icon_name)
            button.clicked.connect(lambda _=False, i=index: self._show_page(i))
            self._nav_group.addButton(button, index)
            self._nav_buttons.append(button)
            layout.addWidget(button)

        tools_title = QLabel("TOOLS")
        tools_title.setObjectName("NavSection")
        layout.addWidget(tools_title)
        self._nav_titles.append((tools_title, "TOOLS"))
        self._nav_texts: dict[QPushButton, str] = {
            button: text for button, (text, _icon) in zip(self._nav_buttons, _PAGES, strict=True)
        }
        self._overlay_nav = NavToggle("Overlay", "layers")
        self._overlay_nav.setToolTip(
            "Show or hide the overlay for OBS. Right-click the overlay for its options."
        )
        self._overlay_nav.clicked.connect(self._toggle_overlay)
        self._overlay.visibility_changed.connect(self._on_overlay_shown)
        self._overlay.geometry_changed.connect(lambda: self._place_save.start())
        layout.addWidget(self._overlay_nav)
        self._nav_texts[self._overlay_nav] = "Overlay"
        for text, icon_name, handler, tip in (
            ("Mini Mode", "picture-in-picture-2", self._toggle_mini_mode,
             "A tiny always-on-top counter instead of this window"),
            ("OBS Setup", "radio", self._open_obs_guide, "Put the counter on your stream"),
        ):
            button = nav_button(text, icon_name, checkable=False)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            layout.addWidget(button)
            self._nav_texts[button] = text
            if text == "Mini Mode":
                self._mini_nav = button
        settings_button = nav_button("Settings", "settings")
        settings_button.setToolTip("Look, themes, overlay, timer and controls")
        settings_button.clicked.connect(lambda: self._show_page(_PAGE_SETTINGS))
        self._nav_group.addButton(settings_button, _PAGE_SETTINGS)
        self._nav_buttons.append(settings_button)  # index == _PAGE_SETTINGS
        self._nav_texts[settings_button] = "Settings"
        layout.addWidget(settings_button)
        layout.addStretch()

        self._update_card = UpdateCard(APP_VERSION)
        self._update_btn = self._update_card.button
        self._update_btn.clicked.connect(self._start_update)
        self._update_card.check_requested.connect(self._check_updates)
        update_row = QHBoxLayout()
        update_row.setContentsMargins(12, 0, 12, 8)
        update_row.addWidget(self._update_card)
        layout.addLayout(update_row)

        credit = self._credit = CreditCard(
            QPixmap(str(ICONS_DIR / "channel_logo.png")), CREATOR_NAME, CREATOR_CHANNEL_URL
        )
        credit_row = QHBoxLayout()
        credit_row.setContentsMargins(12, 0, 12, 0)
        credit_row.addWidget(credit)
        credit_row.setContentsMargins(12, 0, 12, 4)
        layout.addLayout(credit_row)
        self._sidebar_rows = (update_row, credit_row)
        self._sidebar_collapsed = False
        return sidebar

    def _set_sidebar_collapsed(self, collapsed: bool, save: bool = True) -> None:
        """Icons only (68 px) or icons with names; the choice is remembered."""
        self._sidebar_collapsed = collapsed
        self._sidebar.setFixedWidth(_SIDEBAR_COLLAPSED_WIDTH if collapsed else _SIDEBAR_WIDTH)
        for title, text in self._nav_titles:
            title.setText("" if collapsed else text)
        menu_title = self._nav_titles[0][0]
        menu_title.setVisible(not collapsed)  # the collapse button sits alone, centered
        self._sidebar_header.setContentsMargins(*((0, 6, 0, 2) if collapsed else (0, 0, 12, 0)))
        self._sidebar_header.setAlignment(
            self._collapse_btn,
            Qt.AlignmentFlag.AlignHCenter if collapsed else Qt.AlignmentFlag.AlignBottom,
        )
        for button, text in self._nav_texts.items():
            button.setText("" if collapsed else f"  {text}")
            button.setAccessibleName(text)  # the name a screen reader says, text or not
            button.setProperty("collapsed", "true" if collapsed else "false")
            button.style().unpolish(button)
            button.style().polish(button)
            if not button.toolTip():
                button.setToolTip(text)  # the only name left when collapsed
        self._overlay_nav.set_compact(collapsed)
        self._update_card.set_compact(collapsed)
        self._credit.set_compact(collapsed)
        for row_ in self._sidebar_rows:
            row_.setContentsMargins(*((8, 0, 8, 6) if collapsed else (12, 0, 12, 6)))
        icons.set_icon(
            self._collapse_btn, "panel-left-open" if collapsed else "panel-left-close", size=17
        )
        self._collapse_btn.setAccessibleName("Expand sidebar" if collapsed else "Collapse sidebar")
        self._collapse_btn.setToolTip("Show the menu names" if collapsed else "Collapse the menu")
        if save:
            self._database.set_setting(SETTING_SIDEBAR_COLLAPSED, "true" if collapsed else "false")

    @staticmethod
    def _page_layout() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(16)
        return page, layout

    # Home: the dashboard --------------------------------------------
    def _build_home_page(self) -> QWidget:
        page, layout = self._page_layout()

        greeting = QHBoxLayout()
        greeting_titles = QVBoxLayout()
        greeting_titles.setSpacing(2)
        self._greeting = QLabel()
        self._greeting.setObjectName("PageTitle")
        self._greeting_line = QLabel()
        self._greeting_line.setObjectName("PageSubtitle")
        greeting_titles.addWidget(self._greeting)
        greeting_titles.addWidget(self._greeting_line)
        self._date_chip = QLabel()
        self._date_chip.setObjectName("DateChip")
        greeting.addLayout(greeting_titles, 1)
        greeting.addWidget(self._date_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(greeting)
        self._start_banner = StartBanner()
        self._start_banner.clicked.connect(lambda: self.maybe_show_welcome(force=True))
        self._start_banner.dismissed.connect(self._hide_start_banner)
        self._start_banner.hide()
        layout.addWidget(self._start_banner)

        # Now playing: the selected game at a glance, one click from counting.
        now = self._now_card = HeroCard(watermark="")
        now_layout = QVBoxLayout(now)
        now_layout.setContentsMargins(20, 20, 20, 20)
        now_row = QHBoxLayout()
        now_row.setSpacing(16)
        now_texts = QVBoxLayout()
        now_texts.setSpacing(2)
        now_texts.addWidget(section_title("Now playing"))
        self._home_game = QLabel()
        self._home_game.setObjectName("PageTitle")
        self._home_game.setWordWrap(True)
        self._home_boss = QLabel()
        self._home_boss.setObjectName("PageSubtitle")
        self._home_boss.setWordWrap(True)
        now_texts.addWidget(self._home_game)
        now_texts.addWidget(self._home_boss)
        now_texts.addStretch()
        now_row.addLayout(now_texts, 1)
        count_box = QVBoxLayout()
        count_box.setSpacing(0)
        self._home_count = QLabel("0")
        self._home_count.setObjectName("HomeCount")
        self._home_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._home_count_caption = QLabel()
        self._home_count_caption.setObjectName("StatLabel")
        self._home_count_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        count_box.addWidget(self._home_count)
        count_box.addWidget(self._home_count_caption)
        now_row.addLayout(count_box)
        now_layout.addLayout(now_row)
        self._home_open_btn = QPushButton(" Open Death Counter")
        self._home_open_btn.setObjectName("AccentButton")
        self._home_open_btn.setMinimumHeight(42)
        self._home_open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icons.set_icon(self._home_open_btn, "skull", icons.ACCENT, size=17)
        self._home_open_btn.clicked.connect(self._open_counter_or_add_game)
        now_layout.addSpacing(6)
        now_layout.addWidget(self._home_open_btn)
        now_layout.addStretch()

        self._home_today = StatTile("Today")
        self._home_session = StatTile("This session")
        self._home_total = StatTile("All-time")
        for tile in (self._home_today, self._home_session, self._home_total):
            # Bento style: label at the top, a big number at the bottom.
            tile.layout().insertStretch(1)
            tile.value.setObjectName("BentoValue")

        week, week_layout = card(margins=16)
        week_layout.setSpacing(4)
        week_top = QHBoxLayout()
        week_top.addWidget(section_title("This week"))
        week_top.addStretch()
        self._week_delta = QLabel()
        self._week_delta.setObjectName("DeltaChip")
        week_top.addWidget(self._week_delta)
        week_layout.addLayout(week_top)
        self._week_total = QLabel()
        self._week_total.setObjectName("InsightValue")
        week_layout.addWidget(self._week_total)
        self._week_chart = WeekChart()
        week_layout.addWidget(self._week_chart, 1)

        # Bosses beaten: the ring shows the count (the tile's own value would repeat it).
        self._home_bosses = StatTile("Bosses defeated")
        self._home_bosses.value.hide()
        self._boss_ring = ProgressRing(diameter=96)
        self._home_bosses.layout().addStretch()
        self._home_bosses.layout().addWidget(self._boss_ring, 0, Qt.AlignmentFlag.AlignHCenter)
        self._home_bosses.layout().addStretch()

        bosses, bosses_layout = card(margins=16)
        self._toughest = BossRanking()  # has its own heading
        bosses_layout.addWidget(self._toughest, 1)

        detect, detect_layout = card(margins=16)
        detect_layout.addWidget(section_title("Auto-detect"))
        self._home_detect = StatusPill("Auto-detect off")
        self._home_detect.setWordWrap(True)
        detect_layout.addWidget(self._home_detect)  # no alignment: long text wraps
        detect_layout.addStretch()
        detect_button = QPushButton(" Open Detection")
        detect_button.setObjectName("GhostButton")
        icons.set_icon(detect_button, "scan-eye", size=16)
        detect_button.clicked.connect(lambda: self._show_page(_PAGE_DETECTION))
        detect_layout.addWidget(detect_button, 0, Qt.AlignmentFlag.AlignLeft)

        # A bento grid: four columns, cards one to three wide, two columns
        # when the window is narrow.
        bento = BentoGrid([
            (now, 2), (self._home_today, 1), (self._home_total, 1),
            (self._home_session, 1), (week, 2), (self._home_bosses, 1),
            (bosses, 3), (detect, 1),
        ])
        self._responsive.append(bento)
        self._home_bento = bento
        layout.addWidget(bento)
        layout.addWidget(self._build_home_welcome())
        layout.addStretch()
        return page

    def _build_home_welcome(self) -> QWidget:
        """Home before the first game: how to add one, instead of empty cards."""
        welcome = self._home_welcome = HeroCard(watermark="")
        welcome_layout = QVBoxLayout(welcome)
        welcome_layout.setContentsMargins(24, 24, 24, 24)
        welcome_layout.setSpacing(10)
        welcome_layout.addWidget(section_title("Start here"))
        title = QLabel("Add the game you're playing")
        title.setObjectName("PageTitle")
        welcome_layout.addWidget(title)
        text = QLabel(
            "Then die as usual: press F9 (or +1 Death) for each death, or let the app "
            "spot your death screen. Your stats fill this page as you play."
        )
        text.setObjectName("PageSubtitle")
        text.setWordWrap(True)
        welcome_layout.addWidget(text)
        welcome_layout.addSpacing(6)
        from_exe = QPushButton(" Add a Game…")
        from_exe.setObjectName("AccentButton")
        icons.set_icon(from_exe, "plus", icons.ACCENT, size=17)
        from_exe.setToolTip("Step by step: Steam and other PC games, Microsoft Store and "
                            "Game Pass, emulators and cloud gaming.")
        from_exe.clicked.connect(self._open_add_game_wizard)
        ready = QComboBox()
        ready.addItems(get_template_names())
        add_ready = QPushButton(" Add Boss List")
        icons.set_icon(add_ready, "library", size=17)
        add_ready.setToolTip("A game with its bosses already listed.")
        add_ready.clicked.connect(lambda: self._add_template_game(ready.currentText()))
        for button in (from_exe, add_ready):
            button.setMinimumHeight(42)
        welcome_layout.addLayout(row(from_exe))
        ready_row = QHBoxLayout()
        ready_label = QLabel("Or a ready-made boss list:")
        ready_label.setObjectName("Muted")
        ready_row.addWidget(ready_label)
        ready_row.addWidget(ready, 1)
        ready_row.addWidget(add_ready)
        welcome_layout.addLayout(ready_row)
        welcome.hide()
        return welcome

    def _open_counter_or_add_game(self) -> None:
        if self._counter_manager.current_game_id is not None:
            self._show_page(_PAGE_COUNTER)
        else:
            self._show_add_game_menu(self._home_open_btn)

    def _show_add_game_menu(self, anchor: QWidget) -> None:
        """The ways to add a game, under the button that asked."""
        menu = QMenu(self)
        menu.addAction(
            icons.icon("plus", icons.color(icons.NORMAL), size=16),
            "Add a game, step by step…  (Steam, Microsoft Store, emulator…)",
            self._open_add_game_wizard,
        )
        ready = menu.addMenu(
            icons.icon("library", icons.color(icons.NORMAL), size=16), "Ready-made boss list"
        )
        for name in get_template_names():
            ready.addAction(name, lambda n=name: self._add_template_game(n))
        menu.addSeparator()
        menu.addAction("Open the Guide", lambda: self.maybe_show_welcome(force=True))
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height() + 4)))

    # Death Counter ----------------------------------------------------
    def _build_counter_page(self) -> QWidget:
        page, layout = self._page_layout()
        layout.addWidget(
            page_header(
                "Death Counter",
                "Every death, per session and per boss. The hotkeys work while you play.",
            )
        )
        self._game_combo = QComboBox()
        self._game_combo.setPlaceholderText("Add a game: pick its .exe")
        self._game_combo.currentIndexChanged.connect(self._on_game_changed)
        self._boss_combo = QComboBox()
        self._boss_combo.currentIndexChanged.connect(self._on_boss_changed)
        for combo, handler in (
            (self._game_combo, self._game_context_menu),
            (self._boss_combo, self._boss_context_menu),
        ):
            combo.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            combo.customContextMenuRequested.connect(handler)
            combo.setToolTip("Right-click to rename")
            # Long boss names mustn't widen the page (the list still shows them in full).
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(10)
        self._prev_boss_btn = QPushButton()
        self._prev_boss_btn.clicked.connect(lambda: self._select_adjacent_boss(-1))
        self._next_boss_btn = QPushButton()
        self._next_boss_btn.clicked.connect(lambda: self._select_adjacent_boss(+1))
        self._defeated_btn = QPushButton()
        self._defeated_btn.setToolTip("Boss defeated: mark it beaten and move to the next boss")
        self._defeated_btn.clicked.connect(lambda: self._defeat_current_boss(detected=False))
        for button, icon_name in (
            (self._prev_boss_btn, "chevron-left"),
            (self._next_boss_btn, "chevron-right"),
            (self._defeated_btn, "trophy"),
        ):
            button.setObjectName("IconButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            icons.set_icon(button, icon_name)
        manage_button = QPushButton(" Games && Bosses…")
        manage_button.setObjectName("GhostButton")
        manage_button.setToolTip("Add, rename and delete games and bosses; boss lists")
        icons.set_icon(manage_button, "library", size=17)
        manage_button.clicked.connect(self._open_boss_window)

        boss_row = QWidget()
        boss_layout = QHBoxLayout(boss_row)
        boss_layout.setContentsMargins(0, 0, 0, 0)
        boss_layout.setSpacing(6)
        boss_layout.addWidget(self._boss_combo, 1)
        for button in (self._prev_boss_btn, self._next_boss_btn, self._defeated_btn):
            boss_layout.addWidget(button)
        # The game is picked in the top bar (each game has its own profile);
        # _game_combo stays as hidden state for the rest of the window.
        self._game_combo.setParent(self)
        self._game_combo.hide()
        boss_field = field("Boss", boss_row)
        selectors = ResponsiveGrid(
            [boss_field, manage_button],
            stretch=(5, 0),
            spacing=14,
            align={manage_button: Qt.AlignmentFlag.AlignBottom},
        )
        self._responsive.append(selectors)
        layout.addWidget(selectors)

        hero = self._hero_card = HeroCard(watermark="")
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(24, 18, 22, 18)
        hero_row.setSpacing(24)
        self._skull_badge = SkullBadge()
        hero_row.addWidget(self._skull_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        hero_layout = QVBoxLayout()
        hero_layout.setSpacing(0)
        hero_row.addLayout(hero_layout, 1)
        self._counter_label = QLabel("0")
        self._counter_label.setObjectName("CounterLabel")
        self._counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The caption doubles as the switch for what the big number counts.
        self._counter_caption = QPushButton(_COUNTER_CAPTIONS[DEFAULT_COUNTER_SOURCE])
        self._counter_caption.setObjectName("CounterCaption")
        self._counter_caption.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after
        self._counter_caption.setCursor(Qt.CursorShape.PointingHandCursor)
        self._counter_caption.setToolTip(
            "Choose what the big number counts (here, on the overlay and in mini mode)."
        )
        icons.set_icon(self._counter_caption, "chevron-down", size=14)
        self._counter_caption.clicked.connect(self._show_counter_source_menu)
        hero_layout.addWidget(self._counter_label)
        hero_layout.addWidget(self._counter_caption, 0, Qt.AlignmentFlag.AlignHCenter)
        # Empty state: one obvious first step instead of a lonely 0.
        self._first_game_btn = QPushButton(" Add Your First Game")
        self._first_game_btn.setObjectName("AccentButton")
        self._first_game_btn.setMinimumHeight(44)
        icons.set_icon(self._first_game_btn, "plus", icons.ACCENT)
        self._first_game_btn.clicked.connect(
            lambda: self._show_add_game_menu(self._first_game_btn)
        )
        self._first_game_btn.hide()
        hero_layout.addSpacing(10)
        hero_layout.addWidget(self._first_game_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        hero_layout.addSpacing(14)
        self._tile_session = StatTile("This session")
        self._tile_boss = StatTile("This boss")
        self._tile_total = StatTile("All-time")
        self._tile_session.setToolTip(
            "Deaths since the game was started or the session was reset."
        )
        self._tile_total.setToolTip("Every death in this game, with or without a boss selected.")
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        for tile in (self._tile_session, self._tile_boss, self._tile_total):
            tiles.addWidget(tile, 1)
        hero_layout.addLayout(tiles)
        layout.addWidget(hero)

        # Keys come from _update_hotkey_labels(); so do the tooltips.
        self._plus_btn = ActionButton("+1 Death", "skull", icons.ACCENT)
        self._plus_btn.setObjectName("AccentButton")
        self._plus_btn.clicked.connect(self._on_increment)
        self._minus_btn = ActionButton("−1 Death", "skull")
        self._minus_btn.clicked.connect(self._on_decrement)
        self._undo_btn = ActionButton("Undo", "undo-2")
        self._undo_btn.clicked.connect(self._on_undo)
        self._sessions_btn = ActionButton("Sessions", "history")
        self._sessions_btn.setToolTip("Continue a past session of this game")
        self._sessions_btn.clicked.connect(self._continue_past_session)
        for button in (self._plus_btn, self._minus_btn, self._undo_btn, self._sessions_btn):
            button.setFixedHeight(58)  # one height for the whole row
        # Narrow: +1 on its own row, the two corrections (−1, Undo) side by side.
        actions = ResponsiveGrid(
            [self._plus_btn, self._minus_btn, self._undo_btn, self._sessions_btn],
            stretch=(2, 1, 1, 1),
            columns=2,
            full_width=(self._plus_btn, self._sessions_btn),
        )
        self._responsive.append(actions)
        layout.addWidget(actions)

        status, status_layout = card(margins=14)
        self._detect_status_label = StatusPill("Auto-detect off")
        self._detect_last_label = AutoHideLabel()
        self._detect_last_label.setObjectName("Muted")
        self._detect_last_label.setWordWrap(True)
        self._detect_last_label.hide()
        self._pause_btn = QPushButton(" Pause")
        icons.set_icon(self._pause_btn, "pause", size=16)
        self._pause_btn.clicked.connect(self._toggle_detection_pause)
        open_detection = QPushButton("Detection ")
        open_detection.setObjectName("GhostButton")
        open_detection.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after text
        open_detection.setToolTip("Set up detection, or pick a missed death screen")
        icons.set_icon(open_detection, "chevron-right", size=16)
        open_detection.clicked.connect(lambda: self._show_page(_PAGE_DETECTION))
        status_layout.setSpacing(8)
        status_top = QHBoxLayout()
        status_top.setSpacing(10)
        status_top.addWidget(section_title("Auto-detect"))
        status_top.addWidget(self._detect_status_label, 1)
        status_top.addWidget(self._pause_btn)
        status_top.addWidget(open_detection)
        status_layout.addLayout(status_top)
        status_layout.addWidget(self._detect_last_label)
        layout.addWidget(status)

        set_count_btn = QPushButton(" Set Exact Count…")
        set_count_btn.setObjectName("GhostButton")
        icons.set_icon(set_count_btn, "pencil", size=16)
        set_count_btn.clicked.connect(self._on_set_count)
        reset_session_btn = QPushButton(" Reset Session")
        reset_session_btn.setObjectName("DangerButton")
        icons.set_icon(reset_session_btn, "rotate-ccw", icons.DANGER, size=16)
        reset_session_btn.clicked.connect(self._on_reset_session)
        reset_total_btn = QPushButton(" Reset Total")
        reset_total_btn.setObjectName("DangerButton")
        icons.set_icon(reset_total_btn, "trash-2", icons.DANGER, size=16)
        reset_total_btn.clicked.connect(self._on_reset_total)
        self._needs_game: list[QWidget] = [
            self._plus_btn, self._minus_btn, self._undo_btn, self._sessions_btn,
            set_count_btn, reset_session_btn, reset_total_btn,
        ]
        footer = QHBoxLayout()
        footer.addWidget(set_count_btn)
        footer.addStretch()
        footer.addWidget(reset_session_btn)
        footer.addWidget(reset_total_btn)
        layout.addLayout(footer)
        layout.addStretch()
        return page

    # Timer ------------------------------------------------------------
    def _build_timer_page(self) -> QWidget:
        page, layout = self._page_layout()
        layout.addWidget(
            page_header(
                "Speedrun Timer",
                "Splits, personal best and game time. The hotkeys work while you play.",
            )
        )
        hero, hero_layout = card("HeroCard", margins=22)
        self._timer_page_time = QLabel("0:00.00")
        self._timer_page_time.setObjectName("TimerValue")
        self._timer_page_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._timer_page_info = QLabel("")
        self._timer_page_info.setObjectName("Muted")
        self._timer_page_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._timer_page_split = QLabel("")
        self._timer_page_split.setObjectName("CounterCaption")
        self._timer_page_split.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_layout.addWidget(self._timer_page_split)
        hero_layout.addWidget(self._timer_page_time)
        hero_layout.addWidget(self._timer_page_info)
        layout.addWidget(hero)

        # Keys come from _update_hotkey_labels().
        self._timer_buttons: dict[str, ActionButton] = {}
        for action, (text, icon_name) in _TIMER_BUTTONS.items():
            split = action == "split"
            role = icons.ACCENT if split else icons.DANGER if action == "reset" else icons.NORMAL
            button = ActionButton(text, icon_name, role)
            if split:
                button.setObjectName("AccentButton")
            elif action == "reset":
                button.setObjectName("DangerButton")
            button.clicked.connect(lambda _=False, a=action: self._timer_action(a))
            self._timer_buttons[action] = button
        self._timer_buttons["split"].setMinimumHeight(58)
        layout.addWidget(self._timer_buttons["split"])
        layout.addLayout(
            row(*(self._timer_buttons[a] for a in ("pause", "undo", "skip", "reset")))
        )

        self._timer_tiles = {
            "pb": StatTile("Personal best"),
            "sob": StatTile("Sum of best"),
            "attempts": StatTile("Attempts"),
            "deaths": StatTile("Deaths this run"),
        }
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        for tile in self._timer_tiles.values():
            tiles.addWidget(tile, 1)
        layout.addLayout(tiles)

        self._timer_window_btn = NavToggle("Timer Window", "app-window", object_name="")
        self._timer_window_btn.setToolTip(
            "The timer's own window: what you capture in OBS. Right-click it for options."
        )
        self._timer_window_btn.clicked.connect(self._toggle_timer_window)
        self._timer_window.visibility_changed.connect(self._timer_window_btn.set_on)
        splits_button = QPushButton(" Edit Splits…")
        icons.set_icon(splits_button, "list-ordered", size=16)
        splits_button.clicked.connect(self._open_splits_dialog)
        history_button = QPushButton(" Run History && Records…")
        icons.set_icon(history_button, "history", size=16)
        history_button.clicked.connect(self._open_run_history)
        layout.addLayout(row(self._timer_window_btn, splits_button, history_button))
        hint = QLabel(
            "Timing method, comparison, precision and auto-pause are in "
            "Settings → Speedrun. Splits can come from your boss list."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()
        return page

    # Stats ------------------------------------------------------------
    def _build_stats_page(self) -> QWidget:
        page, layout = self._page_layout()
        layout.addWidget(page_header("Stats", "How it's going in the selected game."))
        self._stat_tiles = {
            "total": StatTile("All-time deaths"),
            "today": StatTile("Deaths today"),
            "sessions": StatTile("Sessions"),
            "bosses": StatTile("Bosses defeated"),
            "worst": StatTile("Most deaths on"),
            "played": StatTile("Time played"),
            "rate": StatTile("Deaths per hour"),
            "everything": StatTile("Deaths, all games"),
        }
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, tile in enumerate(self._stat_tiles.values()):
            grid.addWidget(tile, index // 4, index % 4)
        layout.addLayout(grid)

        layout.addWidget(section_title("Recent deaths"))
        self._recent_list = QListWidget()
        self._recent_list.setMinimumHeight(180)
        layout.addWidget(self._recent_list, 1)

        buttons = []
        for text, icon_name, handler in (
            (" Graphs", "chart-column", self._show_statistics),
            (" Death Log", "scroll-text", self._open_death_log),
            (" Export CSV", "file-down", self._export_csv),
        ):
            button = QPushButton(text)
            icons.set_icon(button, icon_name, size=16)
            button.clicked.connect(handler)
            buttons.append(button)
        layout.addLayout(row(*buttons))
        return page

    # Detection --------------------------------------------------------
    def _build_counting_card(self) -> QWidget:
        """How alike a death screen must be (live score beside it), and proof it counted."""
        counting, counting_layout = card(margins=18)
        self._counting_card = counting
        counting_layout.addWidget(section_title("Counting"))
        self._match_label = QLabel("Live match: shows here while DUDC watches the game.")
        self._match_label.setTextFormat(Qt.TextFormat.RichText)
        counting_layout.addWidget(self._match_label)
        row = QHBoxLayout()
        row.addWidget(QLabel("Counts when the screen matches at least"))
        self._threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self._threshold_slider.setRange(60, 95)
        self._threshold_slider.setToolTip(
            "Lower: counts even if the death screen looks a bit different (risk: a "
            "lookalike screen counts). Higher: only a near-exact match counts."
        )
        self._threshold_value = QLabel()
        self._threshold_value.setMinimumWidth(40)
        self._threshold_slider.valueChanged.connect(
            lambda v: self._threshold_value.setText(f"{v}%")
        )
        self._threshold_slider.sliderReleased.connect(self._save_threshold)
        self._threshold_slider.valueChanged.connect(
            lambda _v: None if self._threshold_slider.isSliderDown() else self._save_threshold()
        )
        row.addWidget(self._threshold_slider, 1)
        row.addWidget(self._threshold_value)
        counting_layout.addLayout(row)
        hint = QLabel("For saved death screens. Missing deaths? Lower it a little. "
                      "Counting the wrong screens? Raise it.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        counting_layout.addWidget(hint)
        feedback = QHBoxLayout()
        for key, text in ((SETTING_DETECT_SOUND,
                           "Play a sound when a death is counted automatically"),
                          (SETTING_DETECT_FLASH, "Flash the overlay")):
            check = QCheckBox(text)
            check.setChecked(self._database.get_setting(key, "true") == "true")
            check.toggled.connect(
                lambda on, k=key: self._database.set_setting(k, "true" if on else "false")
            )
            feedback.addWidget(check)
            setattr(self, f"_{key}_check", check)
        feedback.addStretch()
        counting_layout.addLayout(feedback)
        return counting

    def _save_threshold(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None or self._database.get_game_detection(game_id) is None:
            return
        value = self._threshold_slider.value() / 100
        if abs(match_threshold(self._database.get_detection_options(game_id)) - value) < 0.005:
            return
        self._database.update_detection_options(game_id, **{OPTION_MATCH_THRESHOLD: value})
        self._configure_detection()

    def _show_match_score(self, score: float) -> None:
        needed = self._threshold_slider.value()
        percent = max(0, round(score * 100))
        ok = percent >= needed
        green = "#157a41" if dashboard.color("light") else "#3ad07a"
        color = green if ok else dashboard.color("muted")
        self._match_label.setText(
            f"Live match: <b style='color: {color};'>{percent}%</b>"
            f"{' (would count)' if ok else ''} &nbsp;·&nbsp; counts at {needed}%"
        )

    def _build_detection_page(self) -> QWidget:
        page, layout = self._page_layout()
        layout.addWidget(
            page_header(
                "Detection",
                "Deaths, boss kills and loads are read from the screen or a log file: "
                "nothing is injected, so it's safe with anti-cheat.",
            )
        )
        status, status_layout = card(margins=18)
        pill = StatusPill()
        self._detect_status_label_mirror = pill
        status_layout.addWidget(section_title("Status"))
        status_layout.addWidget(pill)
        self._detect_page_info = QLabel("")
        self._detect_page_info.setObjectName("Muted")
        # Short fixed lines: word-wrapped rich text inside a scroll area gets
        # squeezed by Qt's height-for-width layout, cutting the card off.
        self._detect_page_info.setTextFormat(Qt.TextFormat.RichText)
        status_layout.addWidget(self._detect_page_info)
        layout.addWidget(status)
        layout.addWidget(self._build_counting_card())

        watch, watch_layout = card(margins=18)
        watch_layout.addWidget(section_title("What to watch"))
        self._watch_buttons = QButtonGroup(self)
        watch_row = QHBoxLayout()
        watch_row.setSpacing(8)
        for button_id, (text, icon_name, tip) in enumerate((
            (" The game's window (.exe)", "app-window",
             "Reads only the game's window. Pick its .exe."),
            (" A whole display (no .exe)", "monitor",
             "For launchers, emulators, cloud gaming, or when the .exe isn't found: "
             "the display the game is on is watched instead."),
        )):
            choice = QPushButton(text)
            choice.setCheckable(True)
            choice.setToolTip(tip)
            choice.setMinimumHeight(40)
            icons.set_icon(choice, icon_name, size=16)
            self._watch_buttons.addButton(choice, button_id)
            watch_row.addWidget(choice, 1)
        self._watch_buttons.idClicked.connect(self._on_watch_source_changed)
        watch_layout.addLayout(watch_row)
        display_row = QHBoxLayout()
        self._watch_display_combo = QComboBox()  # filled when the page first shows
        self._watch_display_combo.activated.connect(self._on_watch_display_picked)
        self._watch_exe_btn = QPushButton(" Change .exe…")
        self._watch_exe_btn.setObjectName("GhostButton")
        icons.set_icon(self._watch_exe_btn, "folder-open", size=16)
        self._watch_exe_btn.clicked.connect(
            lambda: self._counter_manager.current_game_id is not None
            and self._pick_game_exe(self._counter_manager.current_game_id)
        )
        self._watch_running_btn = QPushButton(" Pick a Running Game…")
        self._watch_running_btn.setObjectName("GhostButton")
        self._watch_running_btn.setToolTip(
            "Microsoft Store and Game Pass games: start the game, then pick its window."
        )
        icons.set_icon(self._watch_running_btn, "app-window", size=16)
        self._watch_running_btn.clicked.connect(
            lambda: self._counter_manager.current_game_id is not None
            and self._pick_running_game_exe(self._counter_manager.current_game_id)
        )
        display_row.addWidget(self._watch_display_combo, 1)
        display_row.addWidget(self._watch_exe_btn)
        display_row.addWidget(self._watch_running_btn)
        display_row.addStretch()
        watch_layout.addLayout(display_row)
        self._watch_hint = QLabel()
        self._watch_hint.setObjectName("Muted")
        self._watch_hint.setWordWrap(True)
        watch_layout.addWidget(self._watch_hint)
        self._watch_card = watch
        layout.addWidget(watch)

        setup_button = QPushButton(" Set Up Detection…")
        setup_button.setObjectName("AccentButton")
        icons.set_icon(setup_button, "wand-sparkles", icons.ACCENT, size=16)
        setup_button.clicked.connect(self._open_auto_detect_window)
        capture_button = QPushButton(" Capture Screen")
        icons.set_icon(capture_button, "camera", size=16)
        capture_button.setToolTip(
            "A death wasn't counted, or teach a boss victory banner: pick the screen "
            "from the last few seconds (or a screenshot)."
        )
        capture_button.clicked.connect(self._open_death_screen_dialog)
        self._pause_btn_detect = QPushButton(" Pause Auto-detect")
        icons.set_icon(self._pause_btn_detect, "pause", size=16)
        self._pause_btn_detect.clicked.connect(self._toggle_detection_pause)
        library_button = QPushButton(" Setups Library…")
        icons.set_icon(library_button, "library", size=16)
        library_button.setToolTip(
            "Ready-made setups from other players: deaths count with no calibrating. "
            "Share yours there too."
        )
        library_button.clicked.connect(self._open_library)
        no_screen_button = QPushButton(" No Death Screen?")
        icons.set_icon(no_screen_button, "circle-help", size=16)
        no_screen_button.setToolTip(
            "Health bar, log file, the game's own death count, or a key: pick how deaths "
            "count for this game."
        )
        no_screen_button.clicked.connect(self._open_death_method_dialog)
        for button in (setup_button, capture_button, self._pause_btn_detect, library_button,
                       no_screen_button):
            button.setMinimumHeight(42)
        self._needs_game += [setup_button, library_button, capture_button,
                             self._pause_btn_detect, no_screen_button]
        layout.addLayout(
            row(setup_button, library_button, capture_button, no_screen_button,
                self._pause_btn_detect)
        )
        layout.addWidget(self._build_save_card())

        tips, tips_layout = card(margins=18)
        tips_layout.addWidget(section_title("How it learns"))
        tip = QLabel(
            "• <b>Death screen</b>: press the calibrate key (F8) on it, or pick it "
            "afterwards with Capture Screen.<br>"
            "• <b>Boss victory</b>: after a boss, Capture Screen → \"A boss victory "
            "screen\". Kills then mark the boss defeated and can split the timer.<br>"
            "• <b>No death screen?</b> Click No Death Screen? and pick the health bar, "
            "the game's log file, its own death count, or a key.<br>"
            "• <b>Speedruns</b>: mark pause and loading screens there too, so game time "
            "leaves them out."
        )
        tip.setWordWrap(True)
        tip.setTextFormat(Qt.TextFormat.RichText)
        tips_layout.addWidget(tip)
        layout.addWidget(tips)
        layout.addStretch()
        return page

    def _build_save_card(self) -> QWidget:
        """The game's own death count, read from its save file."""
        save, save_layout = card(margins=18)
        save_layout.addWidget(section_title("In-game death count (save file) · Experimental"))
        intro = QLabel(
            "<b>Experimental:</b> it works for many games, but some save formats can't be "
            "read yet; keep counting with the keys or auto-detect too. "
            "Shows the death total the game itself keeps in your save: every death of "
            "that character, from before you used this app too, and from earlier NG+ "
            "cycles. Pick the save, then play: after your next 2 deaths it knows where "
            "the count is. Only the file is read."
        )
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        save_layout.addWidget(intro)
        self._save_combo = QComboBox()
        # Long paths mustn't widen the page: the full path is in each item's tooltip.
        self._save_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._save_combo.setMinimumContentsLength(24)
        self._save_combo.activated.connect(self._on_save_picked)
        choose = QPushButton(" Choose File…")
        icons.set_icon(choose, "folder-open", size=16)
        choose.clicked.connect(self._choose_save_file)
        self._save_forget_btn = QPushButton(" Stop")
        self._save_forget_btn.setObjectName("GhostButton")
        self._save_forget_btn.setToolTip(
            "Stop reading this game's save (and forget what it learned)."
        )
        self._save_forget_btn.clicked.connect(self._forget_save_file)
        save_layout.addLayout(
            row(self._save_combo, choose, self._save_forget_btn, stretch=(1, 0, 0))
        )
        self._save_status = QLabel()
        self._save_status.setWordWrap(True)
        save_layout.addWidget(self._save_status)
        self._save_cycle_check = QCheckBox("Count this cycle only (NG+)")
        self._save_cycle_check.setToolTip(
            "Show the deaths since the cycle started, instead of the save's whole total."
        )
        self._save_cycle_check.toggled.connect(self._on_save_cycle_toggled)
        self._save_cycle_btn = QPushButton(" New Cycle Starts Now")
        icons.set_icon(self._save_cycle_btn, "refresh-cw", size=16)
        self._save_cycle_btn.clicked.connect(self._start_save_cycle)
        self._save_show_btn = QPushButton(" Show as the Big Number")
        icons.set_icon(self._save_show_btn, "skull", size=16)
        self._save_show_btn.clicked.connect(
            lambda: self._set_overlay_setting(SETTING_OVERLAY_COUNTER_SOURCE, "save")
        )
        cycle_row = QHBoxLayout()
        cycle_row.addWidget(self._save_cycle_check)
        cycle_row.addWidget(self._save_cycle_btn)
        cycle_row.addStretch()
        cycle_row.addWidget(self._save_show_btn)
        save_layout.addLayout(cycle_row)
        self._save_card = save
        return save

    # Save-file death count -------------------------------------------
    def _save_config(self, game_id: int | None = None) -> dict:
        game_id = self._counter_manager.current_game_id if game_id is None else game_id
        if game_id is None:
            return {}
        return load_config(
            self._database.get_setting(f"{SETTING_SAVE_DEATHS_PREFIX}{game_id}", "")
        )

    def _write_save_config(self, game_id: int, config: dict) -> None:
        self._database.set_setting(
            f"{SETTING_SAVE_DEATHS_PREFIX}{game_id}",
            json.dumps(config) if config.get("path") else "",
        )

    def _configure_save_watcher(self) -> None:
        game_id = self._counter_manager.current_game_id
        total = self._counter_manager.get_snapshot().total_deaths if game_id is not None else 0
        self._save_watcher.set_game(game_id, self._save_config(), total)
        self._refresh_save_card()

    def _on_save_config_changed(self, game_id: int, config: dict) -> None:
        stored = self._save_config(game_id)
        # The player's own choices win over the watcher's copy.
        config.update({k: stored[k] for k in ("cycle_only", "cycle_base") if k in stored})
        self._write_save_config(game_id, config)
        if game_id == self._counter_manager.current_game_id:
            self._refresh_counters()
            self._refresh_save_card()

    def _on_save_status(self, _text: str) -> None:
        self._refresh_save_card()

    def _refresh_save_card(self) -> None:
        if not hasattr(self, "_save_combo"):
            return
        game_id = self._counter_manager.current_game_id
        self._save_card.setVisible(game_id is not None)
        config = self._save_config()
        path = config.get("path", "")
        self._save_combo.blockSignals(True)
        self._save_combo.clear()
        self._save_combo.addItem("Choose this game's save…", userData="")
        for game, found in find_known_saves():
            self._save_combo.addItem(f"{game} ({found.name})", userData=str(found))
        if path and self._save_combo.findData(path) < 0:
            self._save_combo.addItem(Path(path).name, userData=path)
        for index in range(1, self._save_combo.count()):
            self._save_combo.setItemData(
                index, self._save_combo.itemData(index), Qt.ItemDataRole.ToolTipRole
            )
        self._save_combo.setCurrentIndex(max(0, self._save_combo.findData(path)))
        self._save_combo.blockSignals(False)
        self._save_forget_btn.setVisible(bool(path))
        status = self._save_watcher.status if path else ""
        self._save_status.setText(status or (
            "Not set up. Elden Ring, Sekiro and Dark Souls II/III saves are listed when "
            "found; for other games choose the save file."
        ))
        has_count = config.get("last") is not None
        for widget in (self._save_cycle_check, self._save_cycle_btn, self._save_show_btn):
            widget.setEnabled(has_count)
        self._save_cycle_check.blockSignals(True)
        self._save_cycle_check.setChecked(bool(config.get("cycle_only")))
        self._save_cycle_check.blockSignals(False)
        base = config.get("cycle_base")
        self._save_cycle_btn.setToolTip(
            "You just started a new cycle (NG+): count from here."
            + (f" This cycle started at {base:,} deaths." if base is not None else "")
        )

    def _set_save_file(self, path: str) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None or path == self._save_config().get("path", ""):
            return
        self._write_save_config(game_id, {"path": path} if path else {})
        self._configure_save_watcher()
        self._refresh_counters()
        if path:
            self._toast.show_message(
                f"Reading {Path(path).name}. Die as usual: after 2 deaths the game's "
                "own count appears.", seconds=6, icon="save",
            )

    def _on_save_picked(self, index: int) -> None:
        path = self._save_combo.itemData(index) or ""
        if path:
            self._set_save_file(path)
        else:
            self._choose_save_file()

    def _choose_save_file(self) -> None:
        if self._counter_manager.current_game_id is None:
            return
        start = self._save_config().get("path") or os.environ.get("APPDATA", "")
        path, _ = QFileDialog.getOpenFileName(
            self, "The Game's Save File", start, "All files (*)"
        )
        if path:
            self._set_save_file(path)
        else:
            self._refresh_save_card()

    def _forget_save_file(self) -> None:
        self._set_save_file("")
        self._toast.say("Stopped reading the save")

    def _on_save_cycle_toggled(self, on: bool) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        config = self._save_config()
        config["cycle_only"] = on
        if on and config.get("cycle_base") is None:
            config["cycle_base"] = config.get("last") or 0
        self._write_save_config(game_id, config)
        self._refresh_counters()
        self._refresh_save_card()

    def _start_save_cycle(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        config = self._save_config()
        config["cycle_base"] = config.get("last") or 0
        config["cycle_only"] = True
        self._write_save_config(game_id, config)
        self._refresh_counters()
        self._refresh_save_card()
        self._toast.say(f"New cycle: counting from {config['cycle_base']:,} deaths")

    # Console ----------------------------------------------------------
    def _build_console_page(self) -> QWidget:
        page, layout = self._page_layout()
        layout.addWidget(
            page_header(
                "Console",
                "Playing on PlayStation or Xbox? Count from your phone, and let auto-detect "
                "watch your capture card or Remote Play on this PC.",
            )
        )

        phone, phone_layout = card(margins=18)
        phone_top = QHBoxLayout()
        phone_top.addWidget(section_title("1 · Phone remote"))
        phone_top.addStretch()
        self._phone_toggle = NavToggle("Phone Remote", "smartphone", object_name="")
        self._phone_toggle.setMinimumWidth(190)
        self._phone_toggle.setToolTip("Turn the phone page on or off")
        self._phone_toggle.clicked.connect(
            lambda: self._set_phone_remote(not self._phone_remote.running)
        )
        phone_top.addWidget(self._phone_toggle)
        phone_layout.addLayout(phone_top)
        phone_intro = QLabel(
            "Your controller talks to the console, so the PC's hotkeys can't hear it. "
            "Switch this on and open the link on your phone (same Wi-Fi): big +1, Undo, "
            "boss and timer buttons, no app to install."
        )
        phone_intro.setObjectName("Muted")
        phone_intro.setWordWrap(True)
        phone_layout.addWidget(phone_intro)
        self._phone_link = QLabel()
        self._phone_link.setObjectName("PhoneLink")
        self._phone_link.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._phone_link.setWordWrap(True)
        copy_link = QPushButton(" Copy Link")
        icons.set_icon(copy_link, "copy", size=16)
        copy_link.clicked.connect(lambda: (
            QGuiApplication.clipboard().setText(self._phone_remote.url()),
            self._toast.say("Link copied: open it on your phone", icon="copy"),
        ))
        new_link = QPushButton(" New Link")
        new_link.setObjectName("GhostButton")
        new_link.setToolTip("Make a new link: phones with the old one stop working")
        icons.set_icon(new_link, "refresh-cw", size=16)
        new_link.clicked.connect(self._new_phone_link)
        self._phone_link_box = QWidget()
        self._phone_link_box.setObjectName("PhoneLinkBox")
        self._phone_link_box.setStyleSheet("QWidget#PhoneLinkBox { background: transparent; }")
        link_layout = QVBoxLayout(self._phone_link_box)
        link_layout.setContentsMargins(0, 4, 0, 0)
        link_layout.setSpacing(8)
        link_layout.addWidget(self._phone_link)
        link_buttons = QHBoxLayout()
        link_buttons.addWidget(copy_link)
        link_buttons.addWidget(new_link)
        link_buttons.addStretch()
        link_layout.addLayout(link_buttons)
        self._phone_status = QLabel()
        self._phone_status.setObjectName("Muted")
        self._phone_status.setWordWrap(True)
        link_layout.addWidget(self._phone_status)
        phone_layout.addWidget(self._phone_link_box)
        layout.addWidget(phone)

        capture, capture_layout = card(margins=18)
        capture_layout.addWidget(section_title("2 · Auto-detect from a window"))
        capture_intro = QLabel(
            "Show the game on this PC, then pick its window below: <b>PS Remote Play</b>, "
            "the <b>Xbox app</b>, your capture card's app (e.g. Elgato 4K Capture Utility), "
            "or in <b>OBS</b>: right-click the capture card source → Windowed Projector. "
            "Deaths, boss kills and timer pauses are then read from that window."
        )
        capture_intro.setObjectName("Muted")
        capture_intro.setWordWrap(True)
        capture_intro.setTextFormat(Qt.TextFormat.RichText)
        capture_layout.addWidget(capture_intro)
        self._console_source = QLabel()
        self._console_source.setWordWrap(True)
        self._console_source.setTextFormat(Qt.TextFormat.RichText)
        capture_layout.addWidget(self._console_source)
        self._window_combo = QComboBox()
        self._window_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._window_combo.setMinimumContentsLength(20)
        refresh_windows = QPushButton()
        refresh_windows.setObjectName("IconButton")
        refresh_windows.setToolTip("Look for windows again")
        icons.set_icon(refresh_windows, "refresh-cw", size=16)
        refresh_windows.clicked.connect(self._refresh_console_page)
        capture_layout.addLayout(row(self._window_combo, refresh_windows, stretch=(1, 0)))
        use_window = QPushButton(" Use This Window")
        use_window.setObjectName("AccentButton")
        icons.set_icon(use_window, "monitor-play", icons.ACCENT, size=16)
        use_window.clicked.connect(self._use_console_window)
        self._stop_window_btn = QPushButton(" Stop Using It")
        self._stop_window_btn.setObjectName("GhostButton")
        icons.set_icon(self._stop_window_btn, "x", size=16)
        self._stop_window_btn.clicked.connect(self._stop_console_window)
        setup = QPushButton(" Set Up Detection…")
        icons.set_icon(setup, "wand-sparkles", size=16)
        setup.clicked.connect(self._open_auto_detect_window)
        capture_layout.addLayout(row(use_window, setup, self._stop_window_btn))
        keep_visible = QLabel(
            "Keep that window open and visible (another screen is ideal): detection reads "
            "what's on screen, so a minimized or covered window can't be read."
        )
        keep_visible.setObjectName("Muted")
        keep_visible.setWordWrap(True)
        capture_layout.addWidget(keep_visible)
        layout.addWidget(capture)

        obs, obs_layout = card(margins=18)
        obs_layout.addWidget(section_title("3 · Or read the capture card from OBS"))
        obs_intro = QLabel(
            "Best with a capture card: nothing to keep visible, and OBS keeps the card. "
            "In OBS: <b>Tools → WebSocket Server Settings</b> → tick <b>Enable WebSocket "
            "server</b>, then <b>Show Connect Info</b> for the port and password."
        )
        obs_intro.setObjectName("Muted")
        obs_intro.setWordWrap(True)
        obs_intro.setTextFormat(Qt.TextFormat.RichText)
        obs_layout.addWidget(obs_intro)
        host, port, password = self._obs_settings()
        self._obs_host = QLineEdit(host)
        self._obs_port = QSpinBox()
        self._obs_port.setRange(1, 65535)
        self._obs_port.setValue(port)
        self._obs_password = QLineEdit(password)
        self._obs_password.setEchoMode(QLineEdit.EchoMode.Password)
        self._obs_password.setPlaceholderText("Leave empty if OBS has no password")
        connect_obs = QPushButton(" Connect")
        icons.set_icon(connect_obs, "radio", size=16)
        connect_obs.clicked.connect(self._connect_obs)
        obs_layout.addLayout(
            row(
                field("Address", self._obs_host),
                field("Port", self._obs_port),
                field("Password", self._obs_password),
                stretch=(2, 1, 3),
            )
        )
        self._obs_status = AutoHideLabel()
        self._obs_status.setObjectName("Muted")
        self._obs_status.hide()
        self._obs_status.setWordWrap(True)
        self._obs_source_combo = QComboBox()
        self._obs_source_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._obs_source_combo.setMinimumContentsLength(16)
        self._obs_source_combo.setPlaceholderText("Connect to list OBS's sources")
        use_source = QPushButton(" Use This Source")
        use_source.setObjectName("AccentButton")
        icons.set_icon(use_source, "monitor-play", icons.ACCENT, size=16)
        use_source.clicked.connect(self._use_obs_source)
        obs_layout.addLayout(row(connect_obs, self._obs_source_combo, use_source,
                                 stretch=(0, 1, 0)))
        obs_layout.addWidget(self._obs_status)
        layout.addWidget(obs)
        layout.addStretch()
        self._set_phone_ui()
        return page

    def _refresh_console_page(self) -> None:
        """List the windows that could be watched, and what the game uses now."""
        windows = list_windows()
        current = self._window_combo.currentData()
        self._window_combo.clear()
        for window in windows:
            # Titles come from other programs: no emoji the font can't draw.
            self._window_combo.addItem(
                drawable(window.label), userData=(window.exe_path, window.title)
            )
        if not windows:
            self._window_combo.addItem("No windows found: start Remote Play or your capture app")
        index = self._window_combo.findData(current) if current else -1
        self._window_combo.setCurrentIndex(max(index, 0))

        game_id = self._counter_manager.current_game_id
        title = self._capture_window_title(game_id) if game_id is not None else ""
        source = self._obs_source(game_id) if game_id is not None else ""
        row_ = self._database.get_game_detection(game_id) if game_id is not None else None
        if game_id is None:
            text = "Select or add your game on the Home page first."
        elif source:
            text = (
                f"<b>{escape(self._game_combo.currentText())}</b> reads "
                f"<b>{escape(source)}</b> from OBS."
            )
        elif title and row_ is not None and row_["exe_path"]:
            text = (
                f"<b>{escape(self._game_combo.currentText())}</b> is watching "
                f"<b>{escape(title)}</b> ({escape(Path(row_['exe_path']).name)})."
            )
        else:
            text = (
                f"<b>{escape(self._game_combo.currentText())}</b>: no window picked yet."
            )
        self._console_source.setText(text)
        self._stop_window_btn.setVisible(bool(title or source))

    def _use_console_window(self) -> None:
        game_id = self._counter_manager.current_game_id
        choice = self._window_combo.currentData()
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        if not choice:
            return
        exe_path, title = choice
        row_ = self._database.get_game_detection(game_id)
        mode = row_["mode"] if row_ is not None else DETECTION_MODE_OFF
        if mode in (DETECTION_MODE_OFF, DETECTION_MODE_LOG):
            mode = DETECTION_MODE_TEMPLATE  # a console game's screen, not a log file
        self._database.set_game_detection(game_id, exe_path, mode)
        self._database.update_detection_options(
            game_id, **{OPTION_WINDOW_TITLE: title, OPTION_OBS_SOURCE: None}
        )
        self._configure_detection()
        self._refresh_console_page()
        self._explain_next_step(f"Auto-detect now watches \"{title}\".")

    def _explain_next_step(self, done: str) -> None:
        hotkey = self._database.get_setting(SETTING_HOTKEY_CALIBRATE, "f8").upper()
        QMessageBox.information(
            self,
            "Ready",
            f"{done}\n\nNext, teach it the death screen: when you die, click Capture Screen "
            f"on the Detection page and pick it (or press {hotkey} on the PC). Souls games "
            "can use the Souls preset in Set Up Detection.",
        )

    def _save_obs_settings(self) -> None:
        self._database.set_setting(SETTING_OBS_HOST, self._obs_host.text().strip())
        self._database.set_setting(SETTING_OBS_PORT, self._obs_port.value())
        self._database.set_setting(SETTING_OBS_PASSWORD, self._obs_password.text())

    def _connect_obs(self) -> None:
        """Log in to OBS and list its sources (capture devices first)."""
        self._save_obs_settings()
        self._obs_status.setText("Connecting…")
        QGuiApplication.processEvents()
        client = ObsClient(*self._obs_settings(), timeout=2.0)
        try:
            sources = client.video_sources()
        except ObsError as exc:
            self._obs_status.setText(f"Problem: {exc}")
            return
        finally:
            client.close()
        current = self._obs_source(self._counter_manager.current_game_id or -1)
        self._obs_source_combo.clear()
        self._obs_source_combo.addItems(sources)
        # A combo with placeholder text stays unselected unless told otherwise.
        self._obs_source_combo.setCurrentIndex(sources.index(current) if current in sources else 0)
        self._obs_status.setText(
            f"Connected to OBS. Pick the source that shows your console "
            f"({len(sources)} found)." if sources else "Connected, but OBS has no sources yet."
        )
        self._configure_detection()  # a game already using OBS picks up new settings

    def _use_obs_source(self) -> None:
        game_id = self._counter_manager.current_game_id
        source = self._obs_source_combo.currentText()
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        if not source:
            QMessageBox.information(self, "Connect First", "Connect to OBS, then pick a source.")
            return
        self._save_obs_settings()
        row_ = self._database.get_game_detection(game_id)
        mode = row_["mode"] if row_ is not None else DETECTION_MODE_OFF
        if mode in (DETECTION_MODE_OFF, DETECTION_MODE_LOG):
            mode = DETECTION_MODE_TEMPLATE
        self._database.set_game_detection(game_id, None, mode)
        self._database.update_detection_options(
            game_id, **{OPTION_OBS_SOURCE: source, OPTION_WINDOW_TITLE: None}
        )
        self._configure_detection()
        self._refresh_console_page()
        self._explain_next_step(f"Auto-detect now reads \"{source}\" from OBS.")

    def _stop_console_window(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        row_ = self._database.get_game_detection(game_id)
        mode = row_["mode"] if row_ is not None else DETECTION_MODE_OFF
        self._database.set_game_detection(game_id, None, mode)
        self._database.update_detection_options(
            game_id, **{OPTION_WINDOW_TITLE: None, OPTION_OBS_SOURCE: None}
        )
        self._configure_detection()
        self._refresh_console_page()

    # Phone remote ------------------------------------------------------
    def _set_phone_remote(self, on: bool) -> None:
        if on:
            key = self._database.get_setting(SETTING_PHONE_REMOTE_KEY, "")
            if not key:
                key = new_key()
                self._database.set_setting(SETTING_PHONE_REMOTE_KEY, key)
            try:
                self._phone_remote.start(key)
            except OSError as exc:
                QMessageBox.warning(
                    self, "Phone Remote", f"Couldn't start the phone page: {exc}"
                )
                on = False
            self._refresh_counters()  # the page shows the current count right away
        else:
            self._phone_remote.stop()
        self._database.set_setting(SETTING_PHONE_REMOTE, "true" if on else "false")
        self._set_phone_ui()

    def _new_phone_link(self) -> None:
        self._database.set_setting(SETTING_PHONE_REMOTE_KEY, new_key())
        if self._phone_remote.running:
            self._set_phone_remote(True)

    def _set_phone_ui(self) -> None:
        on = self._phone_remote.running
        self._phone_toggle.set_on(on)
        self._phone_link_box.setVisible(on)
        if on:
            self._phone_link.setText(self._phone_remote.url())
            self._phone_status.setText(
                "Open it in your phone's browser and add it to the home screen. "
                "If Windows asks whether this app may use the network, allow private networks."
            )

    def _on_phone_seen(self) -> None:
        self._phone_status.setText(f"Phone connected (last seen {datetime.now():%H:%M})")

    def _on_phone_action(self, action: str) -> None:
        if action in PHONE_ACTIONS:  # the server already refuses anything else
            self._action_handlers[action]()

    # Page switching and refresh --------------------------------------
    def _show_page(self, index: int) -> None:
        current = self._pages.currentIndex()
        if current == _PAGE_SETTINGS and index != current and not self._leave_settings():
            self._nav_buttons[current].setChecked(True)
            return
        self._pages.setCurrentIndex(index)
        self._nav_buttons[index].setChecked(True)
        self._page_badge.setText(_PAGE_NAMES[index])

    def _apply_edition(self) -> None:
        """
        The installer's choice (everything, death counter only, speedrun timer
        only), applied once: changing the features in Settings afterwards sticks,
        silent updates write the same choice again.
        """
        path = edition_file()
        try:
            edition = path.read_text(encoding="utf-8").strip() if path is not None else ""
        except OSError:
            return
        if edition not in EDITIONS:
            return
        if self._database.get_setting(SETTING_EDITION_APPLIED, "") == edition:
            return
        for key, value in EDITIONS[edition].items():
            self._database.set_setting(key, value)
        self._database.set_setting(SETTING_EDITION_APPLIED, edition)
        logger.info("Installed as %r: features set to match", edition)

    def _feature_on(self, key: str) -> bool:
        return self._database.get_setting(key, "true") == "true"

    def _show_feature_pages(self, states: dict[str, bool]) -> None:
        """Sidebar entries for the features ticked (live while ticking in Settings)."""
        counter = states.get(SETTING_FEATURE_COUNTER, True)
        for key, index in ((SETTING_FEATURE_TIMER, _PAGE_TIMER),
                           (SETTING_FEATURE_STATS, _PAGE_STATS),
                           (SETTING_FEATURE_CONSOLE, _PAGE_CONSOLE)):
            self._nav_buttons[index].setVisible(states.get(key, True))
        # A speedrun timer only: no death counter pages, overlay or mini mode.
        for index in (_PAGE_HOME, _PAGE_COUNTER):
            self._nav_buttons[index].setVisible(counter)
        if not counter:
            self._nav_buttons[_PAGE_STATS].setVisible(False)
        self._overlay_nav.setVisible(counter)
        self._mini_nav.setVisible(counter and states.get(SETTING_FEATURE_MINI, True))

    def _apply_features(self) -> None:
        """Show what's switched on; hide what's off, free its keys, stop its work."""
        if not hasattr(self, "_mini_nav"):
            return
        timer = self._feature_on(SETTING_FEATURE_TIMER)
        counter = self._feature_on(SETTING_FEATURE_COUNTER)
        console = self._feature_on(SETTING_FEATURE_CONSOLE)
        mini = self._feature_on(SETTING_FEATURE_MINI) and counter
        states = {key: self._feature_on(key) for key, _label, _tip in FEATURES}
        self._show_feature_pages(states)
        if not self._nav_buttons[self._pages.currentIndex()].isVisibleTo(self):
            self._show_page(_PAGE_HOME if counter else _PAGE_TIMER)
        for key, actions in self._tray_feature_actions.items():
            for action in actions:
                action.setVisible(self._feature_on(key))
        if not counter and self._overlay_active():
            self._turn_overlay_off()
        if not timer:
            self._timer_window.hide()
            source = self._database.get_setting(
                SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE
            )
            if source == "run":  # nothing to count without the timer
                self._database.set_setting(SETTING_OVERLAY_COUNTER_SOURCE, "total")
        if not mini and self._mini.isVisible():
            self._exit_mini_mode()
        if not console and self._phone_remote.running:
            self._phone_remote.stop()  # the setting stays: it's back with the feature
            self._set_phone_ui()
        elif (console and not self._phone_remote.running
              and self._database.get_setting(SETTING_PHONE_REMOTE, "false") == "true"
              and hasattr(self, "_autosave_timer")):  # not during startup: it starts then
            self._set_phone_remote(True)

    def _on_settings_saved(self, before: dict[str, str]) -> None:
        self._toast.show_message(
            "Your settings are saved", "Undo", lambda: self._undo_settings(before)
        )

    def _undo_settings(self, before: dict[str, str]) -> None:
        """Put back the settings from before the last save."""
        db = self._database
        now = db.get_all_settings()
        for key, value in before.items():
            if now.get(key) != value:
                db.set_setting(key, value)
        for key in now.keys() - before.keys():  # saved for the first time: back to default
            db.delete_setting(key)
        self._on_settings_changed()
        if self._settings is not None:
            self._settings.reload()
        self._toast.show_message("Settings put back as they were", seconds=3, icon="undo-2")

    def resizeEvent(self, event) -> None:  # noqa: N802 - keep the toast at the bottom
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._toast._place()

    def _leave_settings(self) -> bool:
        """Unsaved settings: save them, drop them, or stay (False)."""
        settings = self._settings
        if settings is None:
            return True
        settings.stop_recording()
        if not settings.has_changes():
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved Settings")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("Save your changes to Settings?")
        save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        save.setObjectName("AccentButton")
        discard = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(save)
        box.exec()
        if box.clickedButton() is save:
            return settings._apply()
        if box.clickedButton() is discard:
            settings.reload()
            return True
        return False

    def _ensure_settings(self) -> SettingsWindow:
        if self._settings is None:
            self._settings = SettingsWindow(
                self._database,
                gamepad=self._gamepad_manager,
                hotkeys=self._hotkey_manager,
                parent=self._settings_host,
                embedded=True,
            )
            self._settings.settings_changed.connect(self._on_settings_changed)
            self._settings.preview_changed.connect(self._preview_appearance)
            self._settings.saved.connect(self._on_settings_saved)
            self._settings.features_previewed.connect(self._show_feature_pages)
            self._settings_host.layout().addWidget(self._settings)
        return self._settings

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._pages and event.type() == QEvent.Type.Resize:
            self._fit_to_width(event.size().width())
        return super().eventFilter(watched, event)

    def _fit_to_width(self, width: int) -> None:
        """Rearrange rows so every page fits the window instead of being cut off."""
        compact = width < _COMPACT_BELOW
        for grid in self._responsive:
            grid.set_compact(compact)
        self._skull_badge.setVisible(width >= 600)

    def _on_page_changed(self, index: int) -> None:
        if index == _PAGE_SETTINGS:
            settings = self._ensure_settings()
            if not settings.has_changes():
                settings.reload_if_changed()  # e.g. changed from the overlay's menu meanwhile
        if index == _PAGE_TIMER:
            self._refresh_timer_page()
        else:
            self._page_timer.stop()
        if index == _PAGE_HOME:
            self._refresh_home()
        elif index == _PAGE_STATS:
            self._refresh_stats_page()
        elif index == _PAGE_DETECTION:
            self._refresh_detection_page()
        elif index == _PAGE_CONSOLE:
            self._refresh_console_page()

    def _refresh_timer_page(self) -> None:
        """Mirror the timer onto its page (ticks only while the page shows a running run)."""
        if self._pages.currentIndex() != _PAGE_TIMER:
            self._page_timer.stop()
            return
        controller = self._speedrun
        if controller is None or controller.game_id is None:
            self._timer_page_time.setText("0:00.00")
            self._timer_page_split.setText("SELECT A GAME")
            self._timer_page_info.setText("")
            self._page_timer.stop()
            return
        view = controller.view(max_rows=len(controller.timer.split_names))
        color = _TIMER_STATUS_COLORS.get(view.time_status, "")
        self._timer_page_time.setStyleSheet(f"color: {color};" if color else "")
        self._timer_page_time.setText(view.time)
        current = next((r.name for r in view.rows if r.current), "")
        if view.state == IDLE:
            first = controller.timer.split_names[0]
            self._timer_page_split.setText(f"READY  ·  FIRST SPLIT: {first.upper()}")
        elif view.state == FINISHED:
            self._timer_page_split.setText("FINISHED")
        else:
            self._timer_page_split.setText(f"NOW: {current.upper()}" if current else "")
        info = [part for part in (view.paused_reason, view.other_time) if part]
        if view.previous_segment:
            info.append(f"Previous segment {view.previous_segment}")
        info.append(f"vs {view.comparison}")
        self._timer_page_info.setText("   ·   ".join(info))
        self._timer_tiles["pb"].set_value(view.pb)
        self._timer_tiles["sob"].set_value(view.sum_of_best)
        self._timer_tiles["attempts"].set_value(str(view.attempts))
        self._timer_tiles["deaths"].set_value(str(view.deaths))
        # Fast while the clock moves, slow otherwise (to catch hotkeys and auto-pause).
        interval = 50 if view.state == RUNNING else 500
        if not self._page_timer.isActive() or self._page_timer.interval() != interval:
            self._page_timer.start(interval)

    def _refresh_stats_page(self) -> None:
        game_id = self._counter_manager.current_game_id
        db = self._database
        tiles = self._stat_tiles
        tiles["everything"].set_value(str(db.get_total_deaths()))
        self._recent_list.clear()
        if game_id is None:
            for key in ("total", "today", "sessions", "bosses", "worst", "played", "rate"):
                tiles[key].set_value("–")
            return
        seconds, played_deaths = self._statistics_service.play_time(game_id)
        hours = seconds / 3600
        tiles["played"].set_value(f"{int(hours)} h {int(seconds % 3600 // 60)} min")
        tiles["rate"].set_value(f"{played_deaths / hours:.1f}" if hours >= 0.05 else "–")
        tiles["total"].set_value(str(db.get_total_deaths(game_id)))
        today = datetime.now().date().isoformat()  # local, like the per-day query
        per_day = {row["day"]: row["deaths"] for row in db.get_deaths_per_day(game_id)}
        tiles["today"].set_value(str(per_day.get(today, 0)))
        tiles["sessions"].set_value(str(db.get_total_sessions(game_id)))
        bosses = db.get_bosses(game_id)
        beaten = sum(1 for boss in bosses if boss["defeated"])
        tiles["bosses"].set_value(f"{beaten}/{len(bosses)}" if bosses else "–")
        totals = [row for row in db.get_boss_death_totals(game_id) if row["total"] > 0]
        if totals:
            worst = max(totals, key=lambda row: row["total"])
            tiles["worst"].set_value(f"{worst['total']}", tooltip=worst["name"])
            tiles["worst"].caption.setText(f"MOST DEATHS: {worst['name'].upper()[:22]}")
        else:
            tiles["worst"].set_value("–")
            tiles["worst"].caption.setText("MOST DEATHS ON")
        for event in db.get_recent_events(game_id, limit=40):
            if event["delta"] <= 0:
                continue
            when = datetime.fromisoformat(event["timestamp"]).astimezone()
            where = event["boss_name"] or "No boss"
            text = f"{when:%a %H:%M}   ·   {where}"
            if event["note"]:
                text += f"   ·   {event['note']}"
            self._recent_list.addItem(
                QListWidgetItem(icons.icon("skull", icons.color(icons.NORMAL), size=14), text)
            )
            if self._recent_list.count() >= 15:
                break
        if self._recent_list.count() == 0:
            self._recent_list.addItem("No deaths yet. Go get 'em.")

    def _refresh_detection_page(self) -> None:
        game_id = self._counter_manager.current_game_id
        self._watch_card.setVisible(game_id is not None)
        self._counting_card.setVisible(game_id is not None)
        self._refresh_save_card()  # hidden without a game; saves found since are listed
        if game_id is None:
            self._detect_page_info.setText(
                "Add a game first: in the game list on the Death Counter page, choose "
                "<b>+ Add game from .exe…</b> or <b>+ Add game without .exe…</b>"
            )
            return
        if not self._watch_display_combo.count():  # listing displays takes a moment
            for number, label in list_displays():
                self._watch_display_combo.addItem(label, userData=number)
        display = self._screen_display(game_id)
        detection = self._database.get_game_detection(game_id)
        has_exe = detection is not None and bool(detection["exe_path"])
        self._watch_buttons.button(1 if display else 0).setChecked(True)
        self._watch_display_combo.setVisible(bool(display))
        self._watch_exe_btn.setVisible(not display)
        self._watch_running_btn.setVisible(not display)
        self._watch_exe_btn.setText(" Change .exe…" if has_exe else " Pick the .exe…")
        if display:
            index = self._watch_display_combo.findData(display)
            if index >= 0:
                self._watch_display_combo.setCurrentIndex(index)
            self._watch_hint.setText(
                "Keep the game on this display. Press F8 while your death screen shows "
                "(or use Capture Screen after a death): the same screen there counts."
            )
        else:
            self._watch_hint.setText(
                f"Watching {Path(detection['exe_path']).name}. If it keeps saying "
                "\"Waiting for … to start\" while you play, choose A whole display."
                if has_exe
                else "Pick the game's .exe. Microsoft Store / Game Pass game? Start it and "
                "use Pick a Running Game. Or choose A whole display."
            )
        row_ = self._database.get_game_detection(game_id)
        mode = row_["mode"] if row_ is not None else DETECTION_MODE_OFF
        self._threshold_slider.blockSignals(True)
        self._threshold_slider.setValue(
            round(match_threshold(self._database.get_detection_options(game_id)) * 100)
        )
        self._threshold_slider.blockSignals(False)
        self._threshold_value.setText(f"{self._threshold_slider.value()}%")
        exe = Path(row_["exe_path"]).name if row_ is not None and row_["exe_path"] else "not set"
        display = self._screen_display(game_id)
        watched = f"Display {display} (no .exe)" if display else exe
        counts = {
            kind: len(self._database.get_death_templates(game_id, kind))
            for kind in (SCREEN_DEATH, SCREEN_VICTORY, SCREEN_PAUSE)
        }
        self._detect_page_info.setText(
            f"{self._detection_next_step(game_id, mode, counts[SCREEN_DEATH])}"
            f"<b>Method:</b> {_MODE_NAMES.get(mode, mode)} &nbsp; · &nbsp; "
            f"<b>Watching:</b> {watched}<br>"
            f"<b>Saved screens:</b> death {counts[SCREEN_DEATH]} · "
            f"boss victory {counts[SCREEN_VICTORY]} · pause/loading {counts[SCREEN_PAUSE]}"
        )

    def _detection_next_step(self, game_id: int, mode: str, death_screens: int) -> str:
        """Setting up auto-detect, in three steps: which one is next (a line of HTML)."""
        row_ = self._database.get_game_detection(game_id)
        source = (bool(row_ is not None and row_["exe_path"]) or bool(self._screen_display(game_id))
                  or bool(self._obs_source(game_id)))
        calibrate = self._database.get_setting(SETTING_HOTKEY_CALIBRATE, "f8").upper()
        undo = self._database.get_setting(SETTING_HOTKEY_UNDO, "f11").upper()
        reads_itself = mode in (DETECTION_MODE_SOULS, DETECTION_MODE_LOG, DETECTION_MODE_HEALTH)
        if not source and mode != DETECTION_MODE_LOG:
            step = ("Step 1 of 3: tell it what to watch. Pick the game's .exe below, or "
                    "choose A whole display.")
        elif not death_screens and not reads_itself:
            step = (f"Step 2 of 3: teach it your death screen. In the game, when the death "
                    f"screen shows, press <b>{calibrate}</b> and drag a box around the death "
                    "text. Or click Set Up Detection.")
        elif mode == DETECTION_MODE_OFF:
            step = "Last step: turn it on with Set Up Detection."
        else:
            step = (f"Step 3 of 3: ready. Die once: the count goes up by itself "
                    f"(<b>{undo}</b> takes back a wrong one).")
        number, _colon, rest = step.partition(":")
        return f"<b>{number}:</b>{rest}<br>"

    # ----------------------------------------------------------------
    # System tray
    # ----------------------------------------------------------------
    def _build_tray(self) -> None:
        self._tray_feature_actions: dict[str, tuple[QAction, ...]] = {}
        self._tray: QSystemTrayIcon | None = None
        self._tray_overlay_action: QAction | None = None
        self._click_through_action: QAction | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            logger.info("System tray unavailable on this platform")
            return

        self._tray = QSystemTrayIcon(self._app_icon, self)
        self._tray.setToolTip(APP_NAME)

        menu = QMenu()
        show_action = menu.addAction("Show / Hide Window")
        show_action.triggered.connect(self._toggle_main_window)
        menu.addSeparator()
        plus_action = menu.addAction("+1 Death")
        plus_action.triggered.connect(self._on_increment)
        minus_action = menu.addAction("−1 Death")
        minus_action.triggered.connect(self._on_decrement)
        undo_action = menu.addAction("Undo")
        undo_action.triggered.connect(self._on_undo)
        defeated_action = menu.addAction("Boss Defeated")
        defeated_action.triggered.connect(lambda: self._defeat_current_boss(detected=False))
        pause_action = menu.addAction("Pause / Resume Auto-detect")
        pause_action.triggered.connect(self._toggle_detection_pause)
        menu.addSeparator()
        split_action = menu.addAction("Timer: Start / Split")
        split_action.triggered.connect(lambda: self._timer_action("split"))
        timer_window_action = menu.addAction("Show / Hide Timer Window")
        timer_window_action.triggered.connect(self._toggle_timer_window)
        mini_action = menu.addAction("Mini Mode")
        mini_action.triggered.connect(self._toggle_mini_mode)
        self._tray_feature_actions = {
            SETTING_FEATURE_TIMER: (split_action, timer_window_action),
            SETTING_FEATURE_MINI: (mini_action,),
            SETTING_FEATURE_COUNTER: (plus_action, minus_action, undo_action, defeated_action),
        }
        menu.addSeparator()
        overlay_action = menu.addAction("Overlay")
        overlay_action.setCheckable(True)
        overlay_action.triggered.connect(lambda _=False: self._toggle_overlay())
        self._tray_overlay_action = overlay_action
        self._add_display_menu(menu)
        # The overlay can't be right-clicked while click-through is on: turn it off here.
        self._click_through_action = menu.addAction("Overlay Click-Through")
        self._click_through_action.setCheckable(True)
        self._click_through_action.triggered.connect(
            lambda on: self._set_overlay_setting(
                SETTING_OVERLAY_CLICK_THROUGH, "true" if on else "false"
            )
        )
        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self._quit_app)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_main_window()

    def _toggle_main_window(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.bring_to_front()

    def bring_to_front(self) -> None:
        """Show the window (from the tray, too) and give it focus."""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    # ----------------------------------------------------------------
    # Hotkeys / settings
    # ----------------------------------------------------------------
    def _hotkey_bindings(self) -> dict[str, str]:
        """Keyboard combos from settings, as HotkeyManager keyword args ("" = unbound)."""
        settings = self._database.get_all_settings()
        return {
            f"{action}_key": settings.get(setting_key, default)
            for action, _label, setting_key, default in CONTROL_ACTIONS
        }

    def _registered_bindings(self) -> dict[str, str]:
        """The keyboard combos to register now: run-only timer keys only during a run."""
        bindings = self._hotkey_bindings()
        if not self._run_keys_active:
            for action in _RUN_ONLY_ACTIONS:
                bindings[f"{action}_key"] = ""
        if not self._feature_on(SETTING_FEATURE_TIMER):
            for action in list(bindings):
                if action.startswith("timer_"):
                    bindings[action] = ""
        if not self._feature_on(SETTING_FEATURE_COUNTER):
            for action in _COUNTER_ACTIONS:
                bindings[f"{action}_key"] = ""
        return bindings

    def _sync_run_hotkeys(self) -> None:
        """Register the run-only timer keys while a run is going (or just finished)."""
        controller = self._speedrun
        active = controller is not None and controller.timer.state != IDLE
        if active != self._run_keys_active:
            self._run_keys_active = active
            self._hotkey_manager.update_bindings(**self._registered_bindings())

    def _pad_bindings(self) -> dict[str, str]:
        """Controller combos from settings, keyed by action ("" = unbound)."""
        settings = self._database.get_all_settings()
        timer = settings.get(SETTING_FEATURE_TIMER, "true") == "true"
        counter = settings.get(SETTING_FEATURE_COUNTER, "true") == "true"
        return {
            action: settings.get(pad_setting(action), "")
            if (timer or not action.startswith("timer_"))
            and (counter or action not in _COUNTER_ACTIONS) else ""
            for action, _label, _setting, _default in CONTROL_ACTIONS
        }

    def _update_hotkey_labels(self, bindings: dict[str, str], pads: dict[str, str]) -> None:
        """Keyboard key on each button; keyboard + controller bindings in its tooltip."""
        self._mark_taken_keys({"increment", "decrement", "undo"}, False)

        def key(action: str) -> str:
            return QKeySequence(bindings[f"{action}_key"]).toString(
                QKeySequence.SequenceFormat.NativeText
            )

        def tooltip(action: str, what: str) -> str:
            lines = [what]
            if key(action):
                lines.append(f"Keyboard: {key(action)}")
            if pads.get(action):
                lines.append(f"Controller: {combo_label(pads[action])}")
            return "\n".join(lines)

        for button, action, text in (
            (self._plus_btn, "increment", "+1 Death"),
            (self._minus_btn, "decrement",
             "−1 Death: take one death off, e.g. one counted by mistake.\n"
             "It goes in the death log as a −1 (Undo can take it back)."),
            (self._undo_btn, "undo",
             "Undo: take back the last +1 or −1, as if it never happened.\n"
             "Nothing goes in the log."),
        ):
            button.set_key(key(action))
            button.setToolTip(tooltip(action, text))
        for pause in (self._pause_btn, self._pause_btn_detect):
            pause.setToolTip(
                tooltip("pause_detection", "Pause/resume auto-detect (cutscenes, co-op…)")
            )
        self._prev_boss_btn.setToolTip(tooltip("prev_boss", "Previous boss"))
        QTimer.singleShot(0, lambda: icons.name_icon_buttons(self))  # tooltips just changed
        self._next_boss_btn.setToolTip(tooltip("next_boss", "Next boss not yet defeated"))
        self._defeated_btn.setToolTip(
            tooltip("boss_defeated", "Boss defeated: mark it beaten and move to the next boss")
        )
        for action, button in self._timer_buttons.items():
            button.set_key(key(f"timer_{action}"))
            what = _TIMER_BUTTONS[action][0]
            if f"timer_{action}" in _RUN_ONLY_ACTIONS:
                what += "\nThe key works in-game while a run is going."
            button.setToolTip(tooltip(f"timer_{action}", what))

    def _setup_hotkeys(self) -> None:
        self._action_handlers = {
            "increment": self._on_increment,
            "decrement": self._on_decrement,
            "undo": self._on_undo,
            "toggle_overlay": self._toggle_overlay,
            "calibrate": self._on_calibrate_hotkey,
            "pause_detection": self._toggle_detection_pause,
            "prev_boss": lambda: self._select_adjacent_boss(-1),
            "next_boss": lambda: self._select_adjacent_boss(+1),
            "boss_defeated": lambda: self._defeat_current_boss(detected=False),
            "timer_split": lambda: self._timer_action("split"),
            "timer_pause": lambda: self._timer_action("pause"),
            "timer_reset": lambda: self._timer_action("reset"),
            "timer_undo": lambda: self._timer_action("undo"),
            "timer_skip": lambda: self._timer_action("skip"),
        }
        bindings = self._hotkey_bindings()
        self._hotkey_manager = HotkeyManager(**self._registered_bindings(), parent=self)
        self._hotkey_manager.action_triggered.connect(
            lambda action: self._action_handlers[action]()
        )
        self._hotkey_manager.action_triggered.connect(self._note_key_received)
        self._hotkey_manager.registration_failed.connect(self._on_hotkeys_failed)
        self._hotkey_manager.registration_recovered.connect(self._on_hotkeys_recovered)
        self._hotkey_manager.start()

        pads = self._pad_bindings()
        self._gamepad_manager = GamepadManager(pads, parent=self)
        self._gamepad_manager.action_triggered.connect(
            lambda action: self._action_handlers[action]()
        )
        self._gamepad_manager.start()
        self._update_hotkey_labels(bindings, pads)

    def _note_key_received(self, action: str) -> None:
        """Log each key press, and show it on Settings → Controls (the key check)."""
        label = next((name for key, name, _s, _d in CONTROL_ACTIONS if key == action), action)
        logger.info("Hotkey received: %s", action)
        if self._settings is not None:
            self._settings.show_key_received(
                f"Key check: received {label} at {datetime.now():%H:%M:%S}. "
                "Your keys reach the app."
            )

    def nativeEvent(self, event_type, message):  # noqa: N802 - Qt override
        """After the PC wakes from sleep, take the keys back (Windows may have dropped them)."""
        if IS_WINDOWS and event_type == b"windows_generic_MSG":
            from ctypes import wintypes  # Windows only

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0218 and msg.wParam in (0x7, 0x12):  # WM_POWERBROADCAST, resume
                logger.info("Woke from sleep: registering the hotkeys again")
                QTimer.singleShot(3000, self._on_settings_changed_hotkeys)
        return super().nativeEvent(event_type, message)

    def _on_hotkeys_recovered(self, freed: list) -> None:
        keys = ", ".join(key.upper() for _action, key in freed)
        self._mark_taken_keys({action for action, _key in freed}, False)
        self._toast.say(f"{keys} works now: the other program let go of it", icon="keyboard")
        self._note(f"{keys} works again: the other program let go of it.", "keyboard")

    def _mark_taken_keys(self, actions: set[str], taken: bool) -> None:
        """Warning-coloured key chips for keys another program holds (cleared once free)."""
        buttons = {"increment": getattr(self, "_plus_btn", None),
                   "decrement": getattr(self, "_minus_btn", None),
                   "undo": getattr(self, "_undo_btn", None)}
        for action in actions:
            button = buttons.get(action)
            if button is not None:
                button.mark_key_taken(taken)

    def _note_detection_trouble(self, status: str) -> None:
        """Auto-detect statuses worth keeping in the bell (the rest only show on the page)."""
        if status.startswith(("Auto-detect stopped", "Screen capture blocked", "Capture of ")):
            self._note(status, "scan-eye", "Detection", lambda: self._go_to(_PAGE_DETECTION))

    def _on_hotkeys_failed(self, failures: list) -> None:
        labels = {action: label for action, label, _key, _default in CONTROL_ACTIONS}
        keys = ", ".join(
            # A no-break space keeps "(+1 Death)" on one line in the bell.
            f"{key.upper()} ({labels.get(action, action).replace(' ', chr(0xA0))})"
            for action, key in failures
        )
        message = (
            f"Hotkey unavailable: {keys}. Another program (an overlay, recorder or "
            f"launcher) is using it. {APP_SHORT_NAME} keeps trying and tells you when it "
            "works, or pick a different key in Settings → Controls."
        )
        self._mark_taken_keys({action for action, _key in failures}, True)
        self._note(f"Another app is using {keys}. {APP_SHORT_NAME} keeps trying.",
                   "keyboard", "Change Keys",
                   lambda: self._open_settings_window(SettingsWindow.TAB_CONTROLS))
        if self._tray is not None:
            self._tray.showMessage(
                APP_NAME, message, QSystemTrayIcon.MessageIcon.Warning, 10000
            )
        else:
            QMessageBox.warning(self, "Hotkey Unavailable", message)

    # ----------------------------------------------------------------
    # Auto death detection
    # ----------------------------------------------------------------
    def _setup_death_watcher(self) -> None:
        self._death_watcher.status_changed.connect(self._detect_status_label.setText)
        self._death_watcher.score_changed.connect(self._show_match_score)
        self._death_watcher.status_changed.connect(self._note_detection_trouble)
        self._death_watcher.death_detected.connect(self._on_death_detected)
        self._death_watcher.activity_changed.connect(self._on_game_activity)
        self._death_watcher.boss_defeated.connect(self._on_boss_victory_detected)
        self._log_watcher.status_changed.connect(self._detect_status_label.setText)
        self._log_watcher.death_detected.connect(self._on_death_detected)
        self._death_watcher.start()
        # Switch to a configured game automatically when its exe starts.
        self._running_game_ids: set[int] = set()
        self._game_launch_timer = QTimer(self)
        self._game_launch_timer.setInterval(_GAME_LAUNCH_POLL_MS)
        self._game_launch_timer.timeout.connect(self._check_game_launches)
        if detection_available():
            self._game_launch_timer.start()

    def _configure_detection(self) -> None:
        """Point the screen and log watchers at the current game's detection config."""
        game_id = self._counter_manager.current_game_id
        row = self._database.get_game_detection(game_id) if game_id is not None else None
        mode = row["mode"] if row is not None else DETECTION_MODE_OFF
        screen_config: WatchConfig | None = None
        log_config: LogWatchConfig | None = None
        status: str | None = None  # shown when neither watcher reports its own
        if game_id is None or mode == DETECTION_MODE_OFF:
            status = "Auto-detect off"
        elif self._detection_paused:
            status = "Auto-detect paused"
        elif mode == DETECTION_MODE_LOG:
            log_config, status = self._log_watch_config(game_id)
        elif not detection_available():
            status = "Auto-detect can't run here"
        elif (
            not row["exe_path"]
            and not self._obs_source(game_id)
            and not self._screen_display(game_id)
        ):
            status = "Auto-detect off"
        else:
            screen_config = self._screen_watch_config(game_id, mode, row["exe_path"])
            if row["exe_path"] or self._screen_display(game_id):
                request_capture_permission()  # macOS asks once for Screen Recording
        if self._timer_needs_watching(game_id, row):
            # A run is going: also watch for loads, pauses and crashes, even
            # if death detection itself is off or uses the log file.
            if screen_config is None:
                screen_config = WatchConfig(
                    game_id=game_id,
                    exe_path=row["exe_path"],
                    matcher=None,
                    setup_hint="watching loads and pauses for the timer",
                )
            pause_screens = [
                (t["region"], t["template"])
                for t in self._database.get_death_templates(game_id, SCREEN_PAUSE)
            ]
            screen_config = dataclasses.replace(
                screen_config,
                watch_activity=True,
                pause_matcher=build_screen_matcher(pause_screens),
            )
        victory = self._victory_matcher(game_id, row)
        if victory is not None:
            if screen_config is None:
                screen_config = WatchConfig(
                    game_id=game_id,
                    exe_path=row["exe_path"],
                    matcher=None,
                    setup_hint="watching for the boss victory screen",
                )
            screen_config = dataclasses.replace(screen_config, victory_matcher=victory)
        if screen_config is not None and game_id is not None:
            host, port, password = self._obs_settings()
            screen_config = dataclasses.replace(
                screen_config,
                window_title=self._capture_window_title(game_id),
                screen_display=self._screen_display(game_id),
                obs_source=self._obs_source(game_id),
                obs_host=host,
                obs_port=port,
                obs_password=password,
            )
        cooldown = float(self._database.get_setting(SETTING_DETECTION_COOLDOWN, "8") or 8)
        self._death_watcher.configure(screen_config, cooldown_seconds=cooldown)
        self._log_watcher.configure(log_config)
        if status is not None:
            self._detect_status_label.setText(status)
        if self._pages.currentIndex() == _PAGE_DETECTION:
            self._refresh_detection_page()

    def _capture_window_title(self, game_id: int) -> str:
        """Console games: the title of the window to watch ("" = the game's own window)."""
        title = self._database.get_detection_options(game_id).get(OPTION_WINDOW_TITLE, "")
        return title if isinstance(title, str) else ""

    def _screen_display(self, game_id: int) -> int:
        """Games watched without their .exe: the display to watch (0 = the game's window)."""
        display = self._database.get_detection_options(game_id).get(OPTION_SCREEN_DISPLAY, 0)
        return display if isinstance(display, int) and display > 0 else 0

    def _obs_source(self, game_id: int) -> str:
        """Console games with a capture card: the OBS source to read ("" = none)."""
        source = self._database.get_detection_options(game_id).get(OPTION_OBS_SOURCE, "")
        return source if isinstance(source, str) else ""

    def _obs_settings(self) -> tuple[str, int, str]:
        settings = self._database.get_all_settings()
        try:
            port = int(settings.get(SETTING_OBS_PORT, "") or OBS_DEFAULT_PORT)
        except ValueError:
            port = OBS_DEFAULT_PORT
        host = settings.get(SETTING_OBS_HOST, "").strip() or OBS_DEFAULT_HOST
        return host, port, settings.get(SETTING_OBS_PASSWORD, "")

    def _victory_matcher(self, game_id: int | None, row):
        """The saved victory screens to watch for, while an undefeated boss is selected."""
        boss_id = self._counter_manager.current_boss_id
        if (
            game_id is None
            or boss_id is None
            or row is None
            or not row["exe_path"]
            or self._detection_paused
            or not detection_available()
            or self._database.get_setting(SETTING_BOSS_DETECTION, "true") != "true"
        ):
            return None
        boss = self._database.get_boss(boss_id)
        if boss is None or boss["defeated"]:
            return None
        screens = self._database.get_death_templates(game_id, SCREEN_VICTORY)
        return build_screen_matcher([(t["region"], t["template"]) for t in screens])

    def _on_boss_victory_detected(self, game_id: int) -> None:
        if game_id == self._counter_manager.current_game_id:
            self._defeat_current_boss(detected=True)

    def _defeat_current_boss(self, detected: bool) -> None:
        """
        Mark the selected boss defeated (saving its deaths until victory), then
        optionally split a running speedrun and select the next boss.
        """
        game_id = self._counter_manager.current_game_id
        boss_id = self._counter_manager.current_boss_id
        if game_id is None or boss_id is None:
            if not detected:
                self._notify("Select the boss you're fighting first.")
            return
        boss = self._database.get_boss(boss_id)
        if boss is None or boss["defeated"]:
            return
        self._database.set_boss_defeated(boss_id, True)
        deaths = self._database.get_boss_deaths(boss_id)
        settings = self._database.get_all_settings()

        split = (
            settings.get(SETTING_BOSS_AUTO_SPLIT, "true") == "true"
            and self._speedrun is not None
            and self._speedrun.game_id == game_id
            and self._speedrun.timer.state == RUNNING
        )
        if split:
            self._timer_action("split")

        self._reload_bosses(game_id)  # show it beaten, still on this boss
        if settings.get(SETTING_BOSS_AUTO_ADVANCE, "true") == "true":
            self._select_adjacent_boss(+1, say=False)

        plural = "" if deaths == 1 else "s"
        message = f"{boss['name']} defeated after {deaths} death{plural}!"
        if split:
            message += " Split recorded."
        self._detect_last_label.setText(
            message
            + (" Wrong? Unmark it in Games & Bosses on the Death Counter page."
               if detected else "")
        )
        self._notify(message, 6000)
        self._configure_detection()  # watch for the next boss's victory instead

    def _screen_watch_config(self, game_id: int, mode: str, exe_path: str) -> WatchConfig:
        templates = [
            (t["region"], t["template"]) for t in self._database.get_death_templates(game_id)
        ]
        # A None matcher still watches the window, buffering recent frames so
        # the player can pick their first death screen with Capture Screen.
        matcher = build_matcher(mode, templates, self._database.get_detection_options(game_id))
        if mode != DETECTION_MODE_HEALTH:
            return WatchConfig(game_id=game_id, exe_path=exe_path, matcher=matcher)
        hotkey = self._database.get_setting(SETTING_HOTKEY_CALIBRATE, "f8").upper()
        return WatchConfig(
            game_id=game_id,
            exe_path=exe_path,
            matcher=matcher,
            required_frames=HealthBarMatcher.REQUIRED_FRAMES,
            setup_hint=f"at full health, press {hotkey} to mark your health bar",
        )

    def _log_watch_config(self, game_id: int) -> tuple[LogWatchConfig | None, str | None]:
        """The log watcher's config, or ``(None, status)`` explaining what's missing."""
        options = self._database.get_detection_options(game_id)
        log_path = str(options.get("log_path") or "")
        if not log_path:
            return None, "Log detection: choose the game's log file in Set Up Detection."
        try:
            pattern = compile_death_pattern(str(options.get("log_pattern") or ""))
        except ValueError:
            return None, "Log detection: type the death text in Set Up Detection."
        return LogWatchConfig(game_id=game_id, log_path=log_path, pattern=pattern), None

    def _toggle_detection_pause(self) -> None:
        self._detection_paused = not self._detection_paused
        for button in (self._pause_btn, self._pause_btn_detect):
            button.setText(" Resume" if self._detection_paused else " Pause")
            icons.set_icon(button, "play" if self._detection_paused else "pause", size=16)
        self._pause_btn_detect.setText(
            " Resume Auto-detect" if self._detection_paused else " Pause Auto-detect"
        )
        self._configure_detection()
        # The hotkey is usually pressed in the game: the window, else the tray.
        self._notify("Auto-detect paused" if self._detection_paused else "Auto-detect resumed",
                     2000)

    def _check_game_launches(self) -> None:
        """
        Follow configured games starting and stopping (polled every few seconds).

        A game launching gets selected (unless the current game is running)
        and starts a fresh session; the current game exiting ends its session,
        so "Session" deaths always mean this play session.
        """
        configs = {
            row["exe_path"]: row["game_id"] for row in self._database.get_all_game_detections()
        }
        others = self._exes_of_other_profiles()
        running_paths = set(running_exe_paths(list(configs) + list(others)))
        if self._counter_manager.current_game_id not in {
            configs[path] for path in running_paths if path in configs
        }:
            started = [others[path] for path in running_paths if path in others]
            if started and started[0] != self._profile_manager.active_profile:
                profile = started[0]
                self._switch_profile(profile)
                if self._tray is not None:
                    self._tray.showMessage(
                        APP_BRAND, f"{profile} started: switched to its profile.",
                        QSystemTrayIcon.MessageIcon.Information, 4000,
                    )
                return  # the next look follows it in its own profile
        running = {configs[path] for path in running_paths if path in configs}
        newly_started = running - self._running_game_ids
        stopped = self._running_game_ids - running
        self._running_game_ids = running
        current = self._counter_manager.current_game_id

        if current in stopped:
            self._session_manager.end_current_session()
            self._refresh_counters()
        if not newly_started:
            return
        if current not in running:
            index = self._game_combo.findData(min(newly_started))
            if index >= 0:
                self._game_combo.setCurrentIndex(index)
                if self._tray is not None:
                    self._tray.showMessage(
                        APP_BRAND,
                        f"{self._game_combo.itemText(index)} started: now counting its deaths.",
                        QSystemTrayIcon.MessageIcon.Information,
                        4000,
                    )
            current = self._counter_manager.current_game_id
        if current in newly_started:
            self._start_play_session(current)

    def _exes_of_other_profiles(self) -> dict[str, str]:
        """``{game .exe: profile}`` for the other profiles (read once, then cached)."""
        cached = getattr(self, "_other_profile_exes", None)
        if cached is not None and cached[0] == self._profile_manager.active_profile:
            return cached[1]
        found: dict[str, str] = {}
        for profile in self._profile_manager.list_profiles():
            if profile == self._profile_manager.active_profile:
                continue
            try:
                database = Database(self._profile_manager.db_path(profile))
                try:
                    for row in database.get_all_game_detections():
                        if row["exe_path"]:
                            found.setdefault(row["exe_path"], profile)
                finally:
                    database.close()
            except Exception:  # noqa: BLE001 - a broken profile file: skip it
                logger.exception("Couldn't read profile %r", profile)
        self._other_profile_exes = (self._profile_manager.active_profile, found)
        return found

    def _start_play_session(self, game_id: int) -> None:
        """
        A game launched: continue its session after a short break (or when the
        app itself just restarted, e.g. for an update), else start a fresh one.
        """
        self._session_manager.continue_or_start(game_id)
        self._refresh_counters()

    def _save_death_template(self, game_id: int, template: DeathTemplate) -> None:
        """Store a new death screen and turn detection on for the game if needed."""
        self._database.add_death_template(game_id, template.region_json(), template.patch_bytes())
        self._toast.say("Death screen saved: it counts deaths from now on", icon="camera")
        row = self._database.get_game_detection(game_id)
        exe_path = row["exe_path"] if row is not None else None
        if row is None or row["mode"] == DETECTION_MODE_OFF:
            self._database.set_game_detection(game_id, exe_path, DETECTION_MODE_TEMPLATE)
        self._configure_detection()
        # Watching a display or an OBS source needs no .exe: don't ask for one.
        if not exe_path and not self._screen_display(game_id) and not self._obs_source(game_id):
            QMessageBox.information(
                self, "Select the Game", "Death screen saved. Now pick the game's .exe."
            )
            self._open_auto_detect_window()

    def _on_death_detected(self, game_id: int) -> None:
        if game_id != self._counter_manager.current_game_id:
            return  # game switched while the frame was being processed
        self._on_increment()
        self._death_feedback()
        undo_key = self._database.get_setting(SETTING_HOTKEY_UNDO, "f11").upper()
        self._detect_last_label.setText(
            f"Death auto-counted at {datetime.now():%H:%M:%S} ({undo_key} to undo)"
        )

    def _death_feedback(self) -> None:
        """Proof an auto-counted death landed, even in fullscreen: a sound, an overlay flash."""
        if self._database.get_setting(SETTING_DETECT_SOUND, "true") == "true":
            if IS_WINDOWS:
                import winsound  # standard library: Windows' own sound, nothing bundled

                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            else:
                QApplication.beep()
        if self._database.get_setting(SETTING_DETECT_FLASH, "true") == "true":
            self._overlay.flash()

    def _on_calibrate_hotkey(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None or not detection_available():
            return
        row = self._database.get_game_detection(game_id)
        exe_path = row["exe_path"] if row is not None else None
        source = self._obs_source(game_id)
        if source:
            client = ObsClient(*self._obs_settings())
            try:
                frame = client.screenshot(source)
            except ObsError as exc:
                QMessageBox.warning(self, "Couldn't Read OBS", str(exc))
                return
            finally:
                client.close()
        else:
            display = self._screen_display(game_id)
            front = display_of_front_window() if display else None
            if front is not None and front != display:
                # Two monitors: watch the one the game is on, not the one picked before.
                self._database.update_detection_options(game_id, **{OPTION_SCREEN_DISPLAY: front})
                self._configure_detection()
                self._toast.say(f"Watching Display {front}, where your game is", icon="monitor")
                display = front
            frame = capture_game_frame(exe_path, self._capture_window_title(game_id), display)
        if frame is None:
            return
        self.show()
        self.raise_()
        self.activateWindow()
        if row is not None and row["mode"] == DETECTION_MODE_HEALTH:
            bar_dialog = HealthBarDialog(frame, parent=self)
            accepted = bar_dialog.exec() == HealthBarDialog.DialogCode.Accepted
            if accepted and bar_dialog.health_bar is not None:
                self._database.update_detection_options(
                    game_id, **bar_dialog.health_bar.to_options()
                )
                self._configure_detection()
            return
        dialog = CalibrationDialog(frame, parent=self)
        if dialog.exec() != CalibrationDialog.DialogCode.Accepted or dialog.template is None:
            return
        self._save_death_template(game_id, dialog.template)

    def _open_death_screen_dialog(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        dialog = DeathScreenDialog(self._death_watcher.recent_frames(), parent=self)
        if dialog.exec() != DeathScreenDialog.DialogCode.Accepted or dialog.template is None:
            return
        if dialog.kind == SCREEN_VICTORY:
            template = dialog.template
            self._database.add_death_template(
                game_id, template.region_json(), template.patch_bytes(), SCREEN_VICTORY
            )
            if dialog.count_death:
                self._defeat_current_boss(detected=False)
            self._configure_detection()
            return
        self._save_death_template(game_id, dialog.template)
        if dialog.count_death:
            self._on_increment()

    def _choose_running_game(self) -> RunningGameDialog | None:
        """
        A running game picked from its window (``.window``), or "watch the whole
        display" (``.use_display``). For Microsoft Store / Game Pass games, whose
        folder can't be browsed: the list waits for the game to start.
        """
        dialog = RunningGameDialog(lambda: list_windows(), self)
        return dialog if dialog.exec() == QDialog.DialogCode.Accepted else None

    def _increment_key(self) -> str:
        return self._database.get_setting(
            SETTING_HOTKEY_INCREMENT, DEFAULT_HOTKEY_INCREMENT).upper()

    def _open_add_game_wizard(self) -> None:
        """Add a game step by step: where it comes from, then how a death shows."""
        wizard = AddGameWizard(self._increment_key(), lambda: list_windows(), self)
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        hints = wizard.death == DEATH_SCREEN
        if wizard.source == SOURCE_DISPLAY:
            self._add_game_without_exe(wizard.name, hints=hints)
        else:
            self._add_game_from_exe(wizard.exe_path, name=wizard.name, hints=hints)
        game_id = self._counter_manager.current_game_id
        if game_id is not None and not hints:
            self._apply_death_method(game_id, wizard.death)

    def _death_method(self, game_id: int) -> str:
        """How deaths count for a game now, as the death-method choices name it."""
        row = self._database.get_game_detection(game_id)
        mode = row["mode"] if row is not None else DETECTION_MODE_OFF
        if mode == DETECTION_MODE_HEALTH:
            return DEATH_HEALTH
        if mode == DETECTION_MODE_LOG:
            return DEATH_LOG
        if self._save_config(game_id).get("path"):
            return DEATH_SAVE
        return DEATH_KEYS if mode == DETECTION_MODE_OFF else DEATH_SCREEN

    def _open_death_method_dialog(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        dialog = DeathMethodDialog(self._game_combo.currentText(), self._increment_key(),
                                   self._death_method(game_id), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_death_method(game_id, dialog.picker.method())

    def _apply_death_method(self, game_id: int, method: str) -> None:
        """Set a game up for the way its deaths show, and open the next step."""
        row = self._database.get_game_detection(game_id)
        exe_path = row["exe_path"] if row is not None else None
        mode = {DEATH_HEALTH: DETECTION_MODE_HEALTH, DEATH_LOG: DETECTION_MODE_LOG,
                DEATH_KEYS: DETECTION_MODE_OFF}.get(method)
        if mode is None and (row is None or row["mode"] == DETECTION_MODE_OFF):
            mode = DETECTION_MODE_TEMPLATE  # back to watching for a death screen
        if mode is not None:
            self._database.set_game_detection(game_id, exe_path, mode)
        self._configure_detection()
        if method == DEATH_KEYS:
            self._show_page(_PAGE_COUNTER)
            self._toast.say(f"Press {self._increment_key()} (or your controller button) "
                            "for each death", icon="keyboard", seconds=8)
        elif method == DEATH_SAVE:
            self._show_page(_PAGE_DETECTION)
            self._choose_save_file()
        elif method in (DEATH_HEALTH, DEATH_LOG):
            self._show_page(_PAGE_DETECTION)
            self._open_auto_detect_window()
        else:
            self._show_page(_PAGE_DETECTION)
            if not self._database.get_death_templates(game_id):
                self._show_first_death_hint()

    def _add_game_from_exe(self, path: str = "", title: str = "", name: str = "",
                           hints: bool = True) -> None:
        """Create (or reuse) a game from its .exe and set up detection in one go."""
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Select the Game", "", program_file_filter()
            )
        if not path:
            return
        path = str(Path(path))
        if not name:
            name, ok = QInputDialog.getText(
                self, "Add Game", "Game name:", text=title or exe_display_name(path)
            )
            if not ok or not name.strip():
                return
        existing = {g["name"].casefold(): g["id"] for g in self._database.get_games()}
        game_id = existing.get(name.strip().casefold())
        if game_id is None:
            game_id = self._database.create_game(name.strip())
        has_templates = bool(self._database.get_death_templates(game_id))
        preset = Path(path).name.lower() in SOULS_PRESET_EXES and not has_templates
        self._database.set_game_detection(
            game_id, path, DETECTION_MODE_SOULS if preset else DETECTION_MODE_TEMPLATE
        )
        game_id = self._own_profile(game_id)
        self._reload_games(select_game_id=game_id)
        if hints and not preset and not has_templates:
            self._suggest_library_setup(game_id, Path(path).name)

    def _show_first_death_hint(self) -> None:
        hotkey = self._database.get_setting(SETTING_HOTKEY_CALIBRATE, "f8").upper()
        QMessageBox.information(self, "Teach It Your Death Screen", first_death_hint(hotkey))

    def _suggest_library_setup(self, game_id: int, exe_name: str) -> None:
        """
        A new game: if the library has a setup for its .exe, offer it; else how
        to teach it the death screen. The library is only asked when update
        checks are allowed (the app's network switch).
        """
        if self._database.get_setting(SETTING_CHECK_UPDATES, "true") != "true":
            self._show_first_death_hint()
            return

        def found(entries, error: str) -> None:
            match = next((e for e in entries or [] if e.matches_exe(exe_name)), None)
            if error or match is None:
                self._show_first_death_hint()
                return
            self._toast.show_message(
                f"The library has a ready-made setup for {match.game}", "Use It",
                lambda: self._use_library_setup(game_id, match), seconds=15, icon="library",
            )

        fetcher = Fetcher(self)
        fetcher.done.connect(found)
        fetcher.run(presets.fetch_library)

    def _use_library_setup(self, game_id: int, entry) -> None:
        def got(preset, error: str) -> None:
            if error or preset is None:
                self._toast.say(f"Couldn't get the setup: {error}", icon="circle-alert")
                return
            presets.apply_preset(self._database, game_id, preset)
            self._on_setup_applied(preset["game"])

        fetcher = Fetcher(self)
        fetcher.done.connect(got)
        fetcher.run(lambda: presets.fetch_preset(entry))

    def _open_library(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        dialog = LibraryDialog(self._database, game_id, self._game_combo.currentText(), self)
        dialog.applied.connect(self._on_setup_applied)
        dialog.exec()

    def _on_setup_applied(self, game: str) -> None:
        self._reload_bosses(self._counter_manager.current_game_id)
        self._configure_detection()
        self._refresh_detection_page()
        self._toast.show_message(
            f"Using the {game} setup: deaths count by themselves now", seconds=6, icon="check"
        )

    def _add_game_without_exe(self, name: str = "", hints: bool = True) -> None:
        """A game whose .exe isn't known (or isn't found): watch the display it's on."""
        if not name:
            name, ok = QInputDialog.getText(self, "Add Game", "Game name:")
            if not ok or not name.strip():
                return
        existing = {g["name"].casefold(): g["id"] for g in self._database.get_games()}
        game_id = existing.get(name.strip().casefold())
        if game_id is None:
            game_id = self._database.create_game(name.strip())
        self._watch_display(game_id, self._main_display())
        game_id = self._own_profile(game_id)
        self._reload_games(select_game_id=game_id)
        self._show_page(_PAGE_DETECTION)
        if hints and not self._database.get_death_templates(game_id):
            hotkey = self._database.get_setting(SETTING_HOTKEY_CALIBRATE, "f8").upper()
            QMessageBox.information(self, "Teach It Your Death Screen", first_death_hint(hotkey))

    def _main_display(self) -> int:
        """The display this window is on, numbered like the capture's displays (1 = first)."""
        displays = list_displays()
        if not displays:
            return 1
        screens = QGuiApplication.screens()
        screen = self.screen()
        index = screens.index(screen) + 1 if screen in screens else 1
        return index if any(number == index for number, _label in displays) else displays[0][0]

    def _watch_display(self, game_id: int, display: int) -> None:
        """Watch ``display`` instead of the game's window; detection on if it was off."""
        self._database.update_detection_options(game_id, **{OPTION_SCREEN_DISPLAY: display})
        row = self._database.get_game_detection(game_id)
        mode = row["mode"] if row is not None else DETECTION_MODE_OFF
        exe_path = row["exe_path"] if row is not None else None
        if mode in (DETECTION_MODE_OFF, DETECTION_MODE_LOG):
            self._database.set_game_detection(game_id, exe_path, DETECTION_MODE_TEMPLATE)

    def _on_watch_source_changed(self, button_id: int) -> None:
        """The Detection page's "What to watch" choice."""
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        if button_id == 1:  # a whole display
            self._watch_display(game_id, self._watch_display_combo.currentData() or 1)
        else:
            self._database.update_detection_options(game_id, **{OPTION_SCREEN_DISPLAY: None})
            row = self._database.get_game_detection(game_id)
            if row is None or not row["exe_path"]:
                self._pick_game_exe(game_id)
        self._configure_detection()

    def _on_watch_display_picked(self, _index: int) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is not None and self._watch_buttons.checkedId() == 1:
            self._watch_display(game_id, self._watch_display_combo.currentData() or 1)
            self._configure_detection()

    def _pick_running_game_exe(self, game_id: int) -> None:
        picked = self._choose_running_game()
        if picked is None:
            return
        if picked.use_display:
            self._watch_display(game_id, self._main_display())
            self._configure_detection()
            self._refresh_detection_page()
        elif picked.window is not None:
            self._pick_game_exe(game_id, picked.window.exe_path)

    def _pick_game_exe(self, game_id: int, path: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Select the Game", "", program_file_filter()
            )
        if not path:
            return
        row = self._database.get_game_detection(game_id)
        mode = row["mode"] if row is not None else DETECTION_MODE_OFF
        self._database.set_game_detection(
            game_id, str(Path(path)),
            DETECTION_MODE_TEMPLATE if mode == DETECTION_MODE_OFF else mode,
        )
        self._configure_detection()

    def _window_places(self) -> dict:
        return {self._overlay: SETTING_OVERLAY_GEOMETRY,
                self._timer_window: SETTING_TIMER_GEOMETRY}

    def _place_window(self, window, saved: str) -> None:
        """
        Put a stream window where the player left it. If its display isn't
        there (yet: a second monitor waking up after the app started), it waits
        on the main display, and its own place is kept and used once the
        display shows up, never overwritten by the stand-in spot.
        """
        if window.restore_geometry_string(saved):
            self._wanted_places.pop(window, None)
        else:
            self._wanted_places[window] = saved
        self._app_placed[window] = window.geometry_string()  # not moved by the player

    def _remember_window_places(self) -> None:
        """Save where the player moved or sized the stream windows (soon after)."""
        for window, key in self._window_places().items():
            place = window.geometry_string()
            if not window.isVisible() or place == self._app_placed.get(window):
                continue  # where the app put it: the player's own place stays saved
            self._wanted_places.pop(window, None)
            self._app_placed.pop(window, None)
            if self._database.get_setting(key, "") != place:
                self._database.set_setting(key, place)

    def _on_screen_added(self, _screen) -> None:
        """A display came (back): windows waiting for it go to their own place."""
        def retry() -> None:
            for window, saved in list(self._wanted_places.items()):
                self._place_window(window, saved)

        QTimer.singleShot(500, retry)

    def _apply_saved_settings(self) -> None:
        """Startup and profile switch: the look, plus where the windows were."""
        self._apply_edition()
        self._apply_features()
        settings = self._database.get_all_settings()
        self._apply_appearance(settings)
        self._place_window(self._timer_window, settings.get(SETTING_TIMER_GEOMETRY, ""))
        self._timer_window.setVisible(
            settings.get(SETTING_TIMER_VISIBLE, "false") == "true"
            and settings.get(SETTING_FEATURE_TIMER, "true") == "true"
        )
        self._place_window(self._overlay, settings.get(SETTING_OVERLAY_GEOMETRY, ""))
        # On, behind the windows, or off, as this profile left it.
        state = settings.get(SETTING_OVERLAY_STATE, "off")
        if state == "behind" and not self._overlay_hidden_local:
            QTimer.singleShot(0, lambda: self._hide_overlay_from_screen(announce=False))
        elif state == "on" and (self._overlay_hidden_local or not self._overlay.isVisible()):
            QTimer.singleShot(0, self._restore_overlay_window)
        elif state not in ("on", "behind") and self._overlay_active():
            self._turn_overlay_off()

    def _apply_appearance(self, settings: dict[str, str]) -> None:
        """Theme, colors, fonts and backgrounds of every window (also the Settings preview)."""
        theme = active_theme(settings.get(SETTING_THEME, "dark"))
        info = theme_info(theme)
        image = load_background(settings.get(SETTING_UI_BG_IMAGE, ""))
        dim = QColor(info.base)
        try:
            dim.setAlphaF(min(max(int(settings.get(SETTING_UI_BG_DIM, "60")), 0), 90) / 100)
        except ValueError:
            dim.setAlphaF(0.6)
        self._background.set_background(image, dim, info.base, info.backdrop)
        icons.set_colors(
            {
                icons.ACCENT: info.on_accent,
                icons.NORMAL: info.icon,
                icons.NAV: info.icon_muted,
                "nav_active": info.text if info.light else "#ffffff",
                icons.DANGER: info.danger,
            }
        )
        dashboard.set_colors(
            settings.get(SETTING_UI_TEXT_COLOR, "") or info.text,
            info.icon_muted,
            settings.get(SETTING_UI_COUNTER_COLOR, "") or info.accent,
            info.light,
        )
        apply_theme(
            self,
            theme,
            text_color=settings.get(SETTING_UI_TEXT_COLOR, ""),
            counter_color=settings.get(SETTING_UI_COUNTER_COLOR, ""),
            font_family=settings.get(SETTING_UI_FONT, ""),
            see_through=image is not None or bool(info.backdrop),
        )
        self._refresh_theme_icons(settings.get(SETTING_UI_COUNTER_COLOR, "") or info.accent)
        self._refresh_artwork(settings)
        self._overlay.apply_display_settings(settings)
        self._push_stream_state()
        self._timer_window.apply_display_settings(settings)
        self._mini.apply_display_settings(settings)
        if not self._overlay_hidden_local:  # behind the windows: it stays as it is
            self._overlay.set_always_on_top(
                settings.get(SETTING_OVERLAY_ALWAYS_ON_TOP, "true") == "true"
            )
            self._overlay.set_click_through(
                settings.get(SETTING_OVERLAY_CLICK_THROUGH, "false") == "true"
            )
        self._overlay.set_locked(settings.get(SETTING_OVERLAY_LOCKED, "false") == "true")
        if self._click_through_action is not None:
            self._click_through_action.setChecked(
                settings.get(SETTING_OVERLAY_CLICK_THROUGH, "false") == "true"
            )

    def _refresh_theme_icons(self, glow_color: str) -> None:
        icons.refresh_icons(self)
        for button in self.findChildren(ActionButton):
            button.refresh_icon()
        for action, icon_name in self._menu_icons:
            action.setIcon(icons.icon(icon_name, icons.color(icons.NORMAL), size=16))
        self._credit.refresh_icon()
        self._update_card.refresh_icon()
        self._skull_badge.refresh_art()
        self._start_banner.refresh_icon()
        self._week_chart.update()
        self._boss_ring.update()
        glow(self._counter_label, glow_color, radius=48)

    def _preview_appearance(self, values: dict[str, str]) -> None:
        """Show unsaved Settings changes ({} = back to the saved look)."""
        settings = self._database.get_all_settings()
        settings.update(values)
        self._apply_appearance(settings)

    def _refresh_downloaded_themes(self) -> None:
        """After an app update, fetch this version's copy of downloaded themes (quietly)."""
        self._theme_downloads = []
        for name in outdated_themes():
            download = ThemeDownload(name)
            download.finished.connect(self._on_theme_refreshed)
            self._theme_downloads.append(download)
            download.start()

    def _on_theme_refreshed(self, name: str, error: str) -> None:
        if error:
            logger.info("Couldn't refresh theme '%s': %s", name, error)
        elif self._database.get_setting(SETTING_THEME, "dark") == name:
            # Only the look: the windows stay where the player has them now.
            self._apply_appearance(self._database.get_all_settings())

    def _maybe_check_updates(self) -> None:
        """Check now and every few hours (if enabled); the sidebar card shows the result."""
        checker = self._update_checker = UpdateChecker(self)
        checker.update_available.connect(self._on_update_available)
        checker.up_to_date.connect(lambda _latest: self._update_card.set_state("current"))
        checker.check_failed.connect(lambda: self._update_card.set_state("failed"))
        self._update_recheck = QTimer(self)
        self._update_recheck.setInterval(_UPDATE_RECHECK_MS)
        self._update_recheck.timeout.connect(self._check_updates)
        if self._database.get_setting(SETTING_CHECK_UPDATES, "true") == "true":
            self._check_updates()
            self._update_recheck.start()

    def _check_updates(self) -> None:
        if self._update_card.state() in ("checking", "available"):
            return  # one at a time; a found update stays until it's installed
        self._update_card.set_state("checking")
        self._update_checker.check_async()

    def _on_update_available(self, latest: str, url: str) -> None:
        announced = latest == self._update_version
        self._update_version, self._update_page_url = latest, url
        self._update_card.set_state("available", latest)
        if not announced:
            self._note(f"Version {latest} is out.", "circle-arrow-up", "Update",
                       self._start_update)
        if self._tray is not None and not announced:
            self._tray.showMessage(
                APP_BRAND,
                f"Version {latest} is available. Click \"Update\" at the bottom of the sidebar.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
            )

    def _start_update(self) -> None:
        """Download the new installer, run it silently and quit (installed copies)."""
        checker = getattr(self, "_update_checker", None)
        url = checker.installer_url if checker is not None else ""
        size = checker.installer_size if checker is not None else 0
        if not is_installed_copy() or not url:
            # Portable or source copies can't replace themselves: open the release.
            QDesktopServices.openUrl(QUrl(self._update_page_url))
            return
        confirm = QMessageBox.question(
            self,
            "Update",
            f"Download and install {self._update_version} now?\n\n"
            f"{APP_SHORT_NAME} closes, updates and opens again in a moment. Your games, "
            "deaths and settings are kept.",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._download_and_install(url, size, "Update")

    def _roll_back(self) -> None:
        """Install an earlier version (e.g. if an update broke something for you)."""
        try:
            releases = earlier_releases()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Roll Back", f"Couldn't list the earlier versions: {exc}")
            return
        if not releases:
            QMessageBox.information(self, "Roll Back", "There's no earlier version to go back to.")
            return
        labels = [release.tag for release in releases]
        choice, ok = QInputDialog.getItem(
            self, "Roll Back to an Earlier Version",
            f"You have v{APP_VERSION}. Go back to:", labels, 0, False,
        )
        if not ok:
            return
        release = releases[labels.index(choice)]
        if not is_installed_copy() or not release.installer_url:
            QDesktopServices.openUrl(QUrl(release.page_url))  # portable, Mac, Linux
            return
        confirm = QMessageBox.question(
            self, "Roll Back",
            f"Install {release.tag} instead of v{APP_VERSION}?\n\n"
            "Your games, deaths and settings stay (they're saved first). The "
            f"{release.tag} installer opens: click through it, then Launch. Newer "
            "features won't be there, and the app will offer the update again "
            "(turn off update checks in Settings if you want to stay).",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._write_progress_autosave()
        self._download_and_install(
            release.installer_url, release.installer_size, "Roll Back", ROLLBACK_ARGS
        )

    def _download_and_install(
        self, url: str, size: int, title: str, args: tuple[str, ...] = INSTALLER_ARGS
    ) -> None:
        progress = QProgressDialog("Downloading the installer…", "Cancel", 0, 100, self)
        progress.setWindowTitle(title)
        progress.setMinimumDuration(0)
        destination = Path(tempfile.gettempdir()) / "DUDC-update" / INSTALLER_NAME
        download = self._update_download = _UpdateDownload(url, size, destination)
        download.progress.connect(
            lambda done, total: progress.setValue(int(done * 100 / max(total, 1)))
        )
        progress.canceled.connect(download.cancelled.set)

        def failed(message: str) -> None:
            progress.close()
            if not download.cancelled.is_set():
                QMessageBox.warning(self, f"{title} Failed", message)

        def succeeded(path: str) -> None:
            progress.close()
            try:
                launch_installer(Path(path), args)
            except OSError as exc:
                QMessageBox.warning(self, f"{title} Failed", f"Couldn't start the installer: {exc}")
                return
            self._quit_app(confirm=False)  # the installer replaces the files and reopens the app

        download.failed.connect(failed)
        download.succeeded.connect(succeeded)
        download.start()

    # ----------------------------------------------------------------
    # Welcome guide, mini mode, quick renames
    # ----------------------------------------------------------------
    def _guide_keys(self) -> dict[str, str]:
        bindings = self._hotkey_bindings()
        return {
            action: QKeySequence(bindings.get(f"{action}_key", "")).toString(
                QKeySequence.SequenceFormat.NativeText
            )
            for action in (
                "increment",
                "decrement",
                "undo",
                "calibrate",
                "toggle_overlay",
                "timer_split",
                "timer_pause",
                "timer_reset",
            )
        }

    def maybe_show_welcome(self, force: bool = False) -> None:
        """The Quick Start guide: on a fresh install once, or on request."""
        if not force and (
            self._database.get_games()
            or self._database.get_setting(SETTING_WELCOME_SHOWN, "") == "true"
        ):
            return
        if self._guide is None:
            guide = self._guide = GuideDialog(self._guide_keys(), parent=self)
            guide.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            guide.again_check.setChecked(
                self._database.get_setting(SETTING_WELCOME_SHOWN, "") == "false"
            )
            guide.action_requested.connect(self._on_guide_action)
            guide.finished.connect(self._on_guide_closed)
        self._guide.set_status(self._quick_start_status())
        self._guide.show()
        self._guide.raise_()
        self._guide.activateWindow()

    def _on_guide_closed(self, _result: int) -> None:
        if self._guide is not None:
            shown = "false" if self._guide.again_check.isChecked() else "true"
            self._database.set_setting(SETTING_WELCOME_SHOWN, shown)
        self._guide = None

    def _on_guide_action(self, action: str) -> None:
        """A guide button: do it here, where the real flows live."""
        pages = {
            ACTION_COUNTER: _PAGE_COUNTER,
            ACTION_DETECTION: _PAGE_DETECTION,
            ACTION_CONSOLE: _PAGE_CONSOLE,
            ACTION_TIMER: _PAGE_TIMER,
        }
        if action == ACTION_ADD_EXE:
            self._open_add_game_wizard()
        elif action.startswith(ACTION_TEMPLATE):
            self._add_template_game(action[len(ACTION_TEMPLATE):])
        elif action in pages and not self._nav_buttons[pages[action]].isVisibleTo(self):
            self._toast.show_message(
                "That feature is switched off", "Settings",
                lambda: self._open_settings_window(SettingsWindow.TAB_GENERAL), icon="info",
            )
        elif action in pages:
            self._show_page(pages[action])
            self.showNormal()
            self.raise_()
            self.activateWindow()
        elif action == ACTION_BOSSES:
            self._open_boss_window()
        elif action == ACTION_OVERLAY:
            if not self._overlay.isVisible():
                self._toggle_overlay()
        elif action == ACTION_OBS:
            self._open_obs_guide()
        elif action == ACTION_CONTROLS:
            self._open_settings_window(SettingsWindow.TAB_CONTROLS)
        elif action == ACTION_APPEARANCE:
            self._open_settings_window(SettingsWindow.TAB_APPEARANCE)
        elif action == ACTION_SAVE:
            self._save_progress()
        elif action == ACTION_REPORT:
            self._open_report_bug()
        self._home_refresh.start()

    def _quick_start_status(self) -> dict[str, bool]:
        """Which Quick Start steps the player has done (cheap: a few small queries)."""
        db = self._database
        game_id = self._counter_manager.current_game_id
        detect = False
        if game_id is not None:
            row_ = db.get_game_detection(game_id)
            mode = row_["mode"] if row_ is not None else DETECTION_MODE_OFF
            source = (
                bool(row_ is not None and row_["exe_path"])
                or bool(self._obs_source(game_id))
                or bool(self._screen_display(game_id))
            )
            if mode == DETECTION_MODE_LOG:
                detect = True
            elif mode == DETECTION_MODE_TEMPLATE:
                detect = source and bool(db.get_death_templates(game_id, SCREEN_DEATH))
            elif mode != DETECTION_MODE_OFF:
                detect = source
        return {
            "game": game_id is not None or bool(db.get_games()),
            "death": db.get_total_deaths() > 0,
            "bosses": game_id is not None and self._boss_combo.count() > 1,
            "detect": detect,
            "stream": self._overlay.isVisible()
            or db.get_setting(SETTING_OVERLAY_EVER_SHOWN, "false") == "true"
            or db.get_setting(SETTING_DEATHS_TXT_ENABLED, "false") == "true",
        }

    def _on_overlay_visibility(self, visible: bool) -> None:
        if visible and self._database.get_setting(SETTING_OVERLAY_EVER_SHOWN, "") != "true":
            self._database.set_setting(SETTING_OVERLAY_EVER_SHOWN, "true")
            self._home_refresh.start()

    def _hide_start_banner(self) -> None:
        self._database.set_setting(SETTING_QUICK_START_HIDDEN, "true")
        self._start_banner.hide()

    def _refresh_home(self) -> None:
        """The guide's checklist, the banner, and (while Home shows) the greeting and charts."""
        hidden = self._database.get_setting(SETTING_QUICK_START_HIDDEN, "false") == "true"
        if self._guide is not None or not hidden:  # someone shows the checklist: check it
            status = self._quick_start_status()
            if self._guide is not None:
                self._guide.set_status(status)
            remaining = [title for key, title in STEPS if not status[key]]
            if remaining and not hidden:
                self._start_banner.set_progress(
                    len(STEPS) - len(remaining), len(STEPS), remaining[0]
                )
            self._start_banner.setVisible(bool(remaining) and not hidden)
        else:
            self._start_banner.setVisible(False)
        if self._pages.currentIndex() != _PAGE_HOME:
            return

        db = self._database
        game_id = self._counter_manager.current_game_id
        now = datetime.now()
        hello = (
            "Late-night grind" if now.hour < 5
            else "Good morning" if now.hour < 12
            else "Good afternoon" if now.hour < 18
            else "Good evening"
        )
        profile = self._profile_manager.active_profile
        self._greeting.setText(f"{hello}, {profile}" if profile != "Default" else hello)
        self._date_chip.setText(f"{now:%a %d %b}")
        today = date.today()
        per_day = (
            {row_["day"]: row_["deaths"] for row_ in db.get_deaths_per_day(game_id)}
            if game_id is not None
            else {}
        )
        today_deaths = per_day.get(today.isoformat(), 0)
        if game_id is None:
            line = "Add a game and let's start counting."
        elif today_deaths <= 0:
            line = "No deaths yet today. Clean run so far."
        elif today_deaths < 10:
            line = f"{today_deaths} death{'s' if today_deaths != 1 else ''} today. Warming up."
        elif today_deaths < 30:
            line = f"{today_deaths} deaths today. You're learning the fight."
        else:
            line = f"{today_deaths} deaths today. Persistence is a skill too."
        self._greeting_line.setText(line)
        self._refresh_now_playing(today_deaths)

        days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
        week = [(day.strftime("%a"), per_day.get(day.isoformat(), 0), day == today) for day in days]
        self._week_chart.set_days(week)
        this_week = sum(max(count, 0) for _, count, _ in week)
        last_week = sum(
            max(per_day.get((today - timedelta(days=offset)).isoformat(), 0), 0)
            for offset in range(7, 14)
        )
        self._week_total.setText(f"{this_week} death{'s' if this_week != 1 else ''}")
        change = this_week - last_week
        self._week_delta.setVisible(bool(this_week or last_week))
        self._week_delta.setText(f"{change:+d} vs last week" if change else "Same as last week")
        tone = "up" if change > 0 else "down" if change < 0 else "flat"
        self._week_delta.setProperty("tone", tone)
        self._week_delta.style().unpolish(self._week_delta)
        self._week_delta.style().polish(self._week_delta)

        bosses = db.get_bosses(game_id) if game_id is not None else []
        beaten = sum(1 for boss in bosses if boss["defeated"])
        self._boss_ring.set_values(beaten, len(bosses))
        totals = (
            [(row_["name"], row_["total"]) for row_ in db.get_boss_death_totals(game_id)
             if row_["total"] > 0]
            if bosses
            else []
        )
        self._toughest.set_rows(
            totals,
            "No bosses yet: add them with Games & Bosses to track every fight."
            if not bosses
            else "No boss deaths yet. Pick the boss you're fighting on the Death Counter page.",
        )

    def _refresh_now_playing(self, today_deaths: int) -> None:
        game_id = self._counter_manager.current_game_id
        has_game = game_id is not None
        self._home_open_btn.setText(" Open Death Counter" if has_game else " Add Your First Game")
        # No game yet: one card on how to add one, not a page of empty cards.
        self._home_bento.setVisible(has_game)
        self._home_welcome.setVisible(not has_game)
        if not has_game:
            self._home_game.setText("No game yet")
            self._home_boss.setText("Add a game to start counting.")
            self._home_count.setText("–")
            self._home_count_caption.setText("")
            for tile in (self._home_today, self._home_session, self._home_total, self._home_bosses):
                tile.set_value("–")
            return
        snapshot = self._counter_manager.get_snapshot()
        self._home_game.setText(self._game_combo.currentText())
        self._home_boss.setText(
            f"Fighting {snapshot.boss_name}" if snapshot.boss_name else "No boss selected"
        )
        self._home_count.setText(self._counter_label.text())
        self._home_count_caption.setText(self._counter_caption.text())
        self._home_today.set_value(str(max(today_deaths, 0)))
        self._home_session.set_value(str(snapshot.session_deaths))
        self._home_total.set_value(str(snapshot.total_deaths))
        shown = self._database.get_setting(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE)
        # Now Playing shows one of these already; the other cards close up.
        self._home_bento.set_shown(self._home_session, shown != "session")
        self._home_bento.set_shown(self._home_total, shown != "total")
        bosses = self._database.get_bosses(game_id)
        beaten = sum(1 for boss in bosses if boss["defeated"])
        self._home_bosses.set_value(f"{beaten}/{len(bosses)}" if bosses else "–")

    def _add_template_game(self, name: str) -> None:
        template = get_template(name)
        if template is None:
            return
        game_id, _added = add_template_bosses(self._database, template)
        game_id = self._own_profile(game_id)
        self._reload_games(select_game_id=game_id)
        if self._boss_combo.count() > 1:
            self._boss_combo.setCurrentIndex(1)  # the first boss, in story order

    def _toggle_mini_mode(self) -> None:
        if self._mini.isVisible():
            self._exit_mini_mode()
        else:
            self._enter_mini_mode()

    def _enter_mini_mode(self) -> None:
        """Swap the full window for the small always-on-top one."""
        saved = self._database.get_setting(SETTING_MINI_GEOMETRY, "")
        if saved:
            self._mini.restore_geometry_string(saved)
        else:
            corner = self.frameGeometry().topRight()
            self._mini.move(corner.x() - self._mini.width(), corner.y() + 40)
            self._mini.keep_on_screen()
        self._refresh_counters()
        self._mini.show()
        self._mini.raise_()
        self.hide()

    def _exit_mini_mode(self) -> None:
        self._database.set_setting(SETTING_MINI_GEOMETRY, self._mini.geometry_string())
        self._mini.hide()
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_mini_action(self, action: str) -> None:
        if action == "increment":
            self._on_increment()
        elif action == "undo":
            self._on_undo()
        elif action == "expand":
            self._exit_mini_mode()

    def _game_context_menu(self, position) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        menu = QMenu(self)
        menu.addAction("Rename Game…", self._rename_current_game)
        menu.addAction("Games && Bosses…", self._open_boss_window)
        menu.addSeparator()
        menu.addAction("Choose Artwork…", self._choose_artwork)
        menu.addAction("Find Artwork on Steam", self._find_artwork_on_steam)
        menu.addAction("Remove Artwork", self._remove_artwork)
        menu.exec(self._game_combo.mapToGlobal(position))

    # Game artwork -------------------------------------------------------
    def _artwork_folder(self) -> Path:
        # One folder per profile: game numbers restart in each profile's database.
        path = self._database.path
        return path.parent / "artwork" / path.stem

    def _refresh_artwork(self, settings: dict[str, str] | None = None) -> None:
        """The selected game's banner on Home and the Death Counter page (if turned on)."""
        settings = settings or self._database.get_all_settings()
        game_id = self._counter_manager.current_game_id
        pixmap = None
        if settings.get(SETTING_GAME_ARTWORK, "false") == "true" and game_id is not None:
            pixmap = self._artwork.get(game_id)
            if pixmap is None:
                own = settings.get(f"artwork_path_{game_id}", "")
                path = Path(own) if own else artwork.cached_path(game_id, self._artwork_folder())
                if path.is_file():
                    loaded = QPixmap(str(path))
                    pixmap = None if loaded.isNull() else loaded
                    if pixmap is not None:
                        self._artwork[game_id] = pixmap
                elif not own and settings.get(f"artwork_missing_{game_id}") != "true":
                    row = self._database.get_game_detection(game_id)
                    self._artwork_fetcher.fetch(
                        game_id,
                        self._game_combo.currentText(),
                        row["exe_path"] if row is not None else None,
                        self._artwork_folder(),
                    )
        for card_ in (self._now_card, self._hero_card):
            card_.set_artwork(pixmap)

    def _on_artwork_found(self, game_id: int, path: str) -> None:
        if not path:
            self._database.set_setting(f"artwork_missing_{game_id}", "true")
            if game_id == self._counter_manager.current_game_id and self._artwork_wanted:
                self._notify("No artwork found on Steam. Right-click the game → Choose Artwork…")
            self._artwork_wanted = False
            return
        self._artwork_wanted = False
        self._artwork.pop(game_id, None)
        if game_id == self._counter_manager.current_game_id:
            self._refresh_artwork()

    def _turn_artwork_on(self) -> None:
        if self._database.get_setting(SETTING_GAME_ARTWORK, "false") != "true":
            self._database.set_setting(SETTING_GAME_ARTWORK, "true")
            self._notify("Game artwork turned on (Settings → Appearance to turn it off).")

    def _choose_artwork(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Artwork", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if not path or QPixmap(path).isNull():
            return
        folder = self._artwork_folder()
        folder.mkdir(parents=True, exist_ok=True)
        own = folder / f"{game_id}-own{Path(path).suffix.lower()}"
        try:
            own.write_bytes(Path(path).read_bytes())  # a copy: the original may move
        except OSError as exc:
            QMessageBox.warning(self, "Choose Artwork", str(exc))
            return
        self._database.set_setting(f"artwork_path_{game_id}", str(own))
        self._artwork.pop(game_id, None)
        self._turn_artwork_on()
        self._refresh_artwork()
        self._toast.say("Artwork set", icon="image")

    def _find_artwork_on_steam(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        self._database.set_setting(f"artwork_path_{game_id}", "")
        self._database.set_setting(f"artwork_missing_{game_id}", "")
        artwork.cached_path(game_id, self._artwork_folder()).unlink(missing_ok=True)
        self._artwork.pop(game_id, None)
        self._artwork_wanted = True
        self._turn_artwork_on()
        self._refresh_artwork()

    def _remove_artwork(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        self._database.set_setting(f"artwork_path_{game_id}", "")
        self._database.set_setting(f"artwork_missing_{game_id}", "true")  # don't fetch it again
        artwork.cached_path(game_id, self._artwork_folder()).unlink(missing_ok=True)
        self._artwork.pop(game_id, None)
        self._refresh_artwork()
        self._toast.say("Updating the artwork…" if self._artwork_wanted else "Artwork removed",
                        icon="image")

    def _boss_context_menu(self, position) -> None:
        boss_id = self._counter_manager.current_boss_id
        menu = QMenu(self)
        if boss_id is not None:
            boss = self._database.get_boss(boss_id)
            menu.addAction("Rename Boss…", self._rename_current_boss)
            if boss is not None and boss["defeated"]:
                menu.addAction("Mark Not Defeated", lambda: self._set_boss_defeated(False))
            else:
                menu.addAction("Mark Defeated", lambda: self._set_boss_defeated(True))
            menu.addSeparator()
        menu.addAction("Games && Bosses…", self._open_boss_window)
        menu.exec(self._boss_combo.mapToGlobal(position))

    def _rename_current_game(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        name, ok = QInputDialog.getText(
            self, "Rename Game", "New name:", text=self._game_combo.currentText()
        )
        if not ok or not name.strip() or name.strip() == self._game_combo.currentText():
            return
        try:
            self._database.rename_game(game_id, name.strip())
        except (ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Couldn't Rename", f"{exc}\n\nIs the name already used?")
            return
        self._reload_games(select_game_id=game_id)
        self._toast.say(f"Game renamed to {name.strip()}", icon="pencil")

    def _rename_current_boss(self) -> None:
        boss_id = self._counter_manager.current_boss_id
        boss = self._database.get_boss(boss_id) if boss_id is not None else None
        if boss is None:
            return
        name, ok = QInputDialog.getText(self, "Rename Boss", "New name:", text=boss["name"])
        if not ok or not name.strip() or name.strip() == boss["name"]:
            return
        try:
            self._database.rename_boss(boss_id, name.strip())
        except (ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Couldn't Rename", f"{exc}\n\nIs the name already used?")
            return
        self._reload_bosses(self._counter_manager.current_game_id)
        self._toast.say(f"Boss renamed to {name.strip()}", icon="pencil")

    def _set_boss_defeated(self, defeated: bool) -> None:
        boss_id = self._counter_manager.current_boss_id
        if boss_id is None:
            return
        self._database.set_boss_defeated(boss_id, defeated)
        self._reload_bosses(self._counter_manager.current_game_id)
        self._configure_detection()  # victory watching follows defeated state
        self._toast.say("Boss marked beaten" if defeated else "Boss marked not beaten",
                        icon="trophy")

    # ----------------------------------------------------------------
    # Profiles
    # ----------------------------------------------------------------
    def _on_profile_box(self, index: int) -> None:
        name = self._profile_combo.itemData(index)
        if name == _ADD_GAME_SENTINEL:
            self._rebuild_profile_menu()  # back on the game being played
            self._show_add_game_menu(self._profile_combo)
            return
        if name != self._profile_manager.active_profile:
            self._switch_profile(name)

    def _games_into_own_profiles(self) -> int:
        """
        At start: every game in a profile of its own (moving any that share one,
        after a backup). Opens the profile of the game played last. Returns how
        many games moved.
        """
        profiles = self._profile_manager
        active = profiles.active_profile
        try:
            database = Database(profiles.db_path(active))
            try:
                last = int(database.get_setting(SETTING_LAST_GAME_ID, "") or 0)
            finally:
                database.close()
            game_profiles.gather_saves(profiles.saves_dir)
            moved = game_profiles.split_all(profiles)
        except Exception:  # noqa: BLE001 - never stop the app from starting
            logger.exception("Couldn't give each game its own profile")
            return 0
        if (active, last) in moved:
            profiles.set_active(moved[(active, last)])
        elif any(profile == active for profile, _game in moved):
            profiles.set_active(next(v for (k, _g), v in moved.items() if k == active))
        return len(moved)

    def _own_profile(self, game_id: int) -> int:
        """
        A game just added here: it gets a profile of its own (unless this one is
        already its own) and the app switches to it. Returns the game's id in
        the profile now open.
        """
        try:
            moved = game_profiles.split_profile(
                self._profile_manager, self._profile_manager.active_profile, self._database
            )
        except Exception:  # noqa: BLE001 - the game stays here
            logger.exception("Couldn't give the game its own profile")
            return game_id
        if not moved:
            return game_id
        self._rebuild_profile_menu()
        self._other_profile_exes = None  # look them up again
        target = moved.get(game_id)
        if target is None:
            self._reload_games()
            return game_id
        session_start, run = self._in_progress(game_id)
        self._switch_profile(target)
        new_id = int(self._database.get_setting(SETTING_LAST_GAME_ID, "") or game_id)
        self._database.set_setting(SETTING_TIMER_AUTOSAVE, "")  # carried on right here
        self._carry_on(new_id, session_start, run)
        self._toast.say(f"{target} has its own profile now (top right)", icon="users")
        return new_id

    def _in_progress(self, game_id: int) -> tuple[str | None, dict | None]:
        """The session start and speedrun run in progress for this game, to carry on."""
        session_start = None
        session_id = self._session_manager.current_session_id
        if self._counter_manager.current_game_id == game_id and session_id is not None:
            session_start = next(
                (s["started_at"] for s in self._database.get_sessions_with_counts(game_id)
                 if s["id"] == session_id), None,
            )
        controller = self._speedrun
        run = (
            controller.timer.snapshot()
            if controller is not None and controller.game_id == game_id
            and controller.timer.state not in (IDLE, FINISHED)
            else None
        )
        return session_start, run

    def _carry_on(self, game_id: int, session_start: str | None, run: dict | None) -> None:
        """In the game's new profile: the same session and run as before the move."""
        if session_start is not None:
            session_id = next(
                (s["id"] for s in self._database.get_sessions_with_counts(game_id)
                 if s["started_at"] == session_start), None,
            )
            if session_id is not None:
                self._session_manager.continue_session(game_id, session_id)
                self._refresh_counters()
        if run is not None:
            try:
                self._resume_recovered_run(game_id, SpeedrunTimer.restore(run))
                self._autosave()
            except (ValueError, KeyError, TypeError):
                logger.warning("The run in progress couldn't be carried over")

    def _switch_profile(self, name: str) -> None:
        if name == self._profile_manager.active_profile:
            return
        self._toast.hide()  # its Undo belongs to the game being left
        # The player's settings (keys, look...) come along to the other profile.
        carried = game_profiles.shared_settings(self._database)
        # Persist current state, tear down, and rebuild on the new database.
        self._write_progress_autosave()
        self._end_speedrun()
        self._database.set_setting(SETTING_OVERLAY_GEOMETRY, self._overlay.geometry_string())
        self._session_manager.end_current_session()
        self._database.close()

        self._profile_manager.set_active(name)
        self._database = Database(self._profile_manager.active_db_path())
        game_profiles.apply_settings(self._database, carried)
        self._running_game_ids = set()  # this profile's games: seen afresh
        self._last_progress_save = ""
        self._session_manager = SessionManager(self._database)
        self._counter_manager = CounterManager(self._database, self._session_manager)
        self._statistics_service = StatisticsService(self._database)
        self._artwork.clear()
        if self._settings is not None:  # it holds the old profile's database
            self._settings.setParent(None)
            self._settings.deleteLater()
            self._settings = None
            if self._pages.currentIndex() == _PAGE_SETTINGS:
                self._ensure_settings()

        self._update_window_title()
        self._rebuild_profile_menu()
        self._apply_saved_settings()
        self._on_settings_changed_hotkeys()
        self._reload_games()
        logger.info("Switched to profile '%s'", name)
        self._toast.say(f"Now playing: {name}", icon="gamepad-2")

    def _create_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "New Profile", "Profile name:")
        if not ok or not name.strip():
            return
        try:
            self._profile_manager.create_profile(name.strip())
        except ValueError as exc:
            QMessageBox.warning(self, "Couldn't Create Profile", str(exc))
            return
        self._rebuild_profile_menu()
        self._toast.say(f"Profile created: {name.strip()}", icon="users")
        switch = QMessageBox.question(
            self, "Switch Profile", f"Switch to '{name.strip()}' now?"
        )
        if switch == QMessageBox.StandardButton.Yes:
            self._switch_profile(name.strip())

    def _delete_profile(self) -> None:
        candidates = [
            n for n in self._profile_manager.list_profiles() if n != DEFAULT_PROFILE_NAME
        ]
        if not candidates:
            QMessageBox.information(
                self, "No Profiles",
                "There's no profile to delete. The Default profile can't be deleted.",
            )
            return
        name, ok = QInputDialog.getItem(
            self, "Delete Profile", "Profile to delete:", candidates, 0, False
        )
        if not ok:
            return
        confirm = QMessageBox.warning(
            self,
            "Delete Profile",
            f"Delete profile '{name}' with all its games, deaths and settings? "
            "This can't be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        switching_away = name == self._profile_manager.active_profile
        if switching_away:
            self._switch_profile(DEFAULT_PROFILE_NAME)
        try:
            self._profile_manager.delete_profile(name)
        except ValueError as exc:
            QMessageBox.warning(self, "Couldn't Delete Profile", str(exc))
        self._rebuild_profile_menu()

    # ----------------------------------------------------------------
    # Data loading
    # ----------------------------------------------------------------
    def _reload_games(self, select_game_id: int | None = None) -> None:
        if hasattr(self, "_profile_combo"):
            self._rebuild_profile_menu()
        self._game_combo.blockSignals(True)
        self._game_combo.clear()
        games = self._database.get_games()
        for game in games:
            self._game_combo.addItem(game["name"], userData=game["id"])
        if games:
            self._game_combo.insertSeparator(self._game_combo.count())
        self._game_combo.addItem(_ADD_GAME_LABEL, userData=_ADD_GAME_SENTINEL)
        self._game_combo.blockSignals(False)
        if games:
            if select_game_id is None:  # reopen on the game used last time
                select_game_id = self._saved_id(SETTING_LAST_GAME_ID)
            # findData(None) would match the separator, so only look up real ids.
            index = self._game_combo.findData(select_game_id) if select_game_id else -1
            index = max(index, 0)
            self._game_combo.blockSignals(True)
            self._game_combo.setCurrentIndex(index)
            self._game_combo.blockSignals(False)
            self._first_game_btn.hide()
            self._show_has_game(True)
            self._on_game_changed(index)
        else:
            self._game_combo.blockSignals(True)
            self._game_combo.setCurrentIndex(-1)  # shows the placeholder text
            self._game_combo.blockSignals(False)
            self._counter_manager.set_current_game(None, None)
            self._reload_bosses(None)
            self._refresh_counters()
            self._configure_detection()
            self._load_speedrun()  # drops a run of a game that was just deleted
            self._first_game_btn.show()
            self._show_has_game(False)

    def _show_has_game(self, has_game: bool) -> None:
        """Buttons that need a game look usable only once there is one."""
        note = "\n\nAdd a game first."
        for widget in self._needs_game:
            widget.setEnabled(has_game)
            tip = widget.toolTip().removesuffix(note)
            widget.setToolTip(tip if has_game else (tip + note if tip else note.strip()))

    def _saved_id(self, setting_key: str) -> int | None:
        """Read an id stored in the settings table (empty/invalid -> None)."""
        value = self._database.get_setting(setting_key, "")
        return int(value) if value.isdigit() else None

    def _reload_bosses(self, game_id: int | None) -> None:
        self._boss_combo.blockSignals(True)
        self._boss_combo.clear()
        self._boss_combo.addItem("(No Boss)", userData=None)
        if game_id is not None:
            for boss in self._database.get_bosses(game_id):
                self._boss_combo.addItem(boss["name"], userData=boss["id"])
                if boss["defeated"]:  # an icon: the UI font has no tick (test_light_fonts)
                    self._boss_combo.setItemIcon(
                        self._boss_combo.count() - 1,
                        icons.icon("check", icons.color(icons.NORMAL), size=14),
                    )
        # Re-select the last boss if it belongs to this game.
        last_boss = self._saved_id(SETTING_LAST_BOSS_ID)
        index = max(self._boss_combo.findData(last_boss), 0) if last_boss else 0
        self._boss_combo.setCurrentIndex(index)
        self._boss_combo.blockSignals(False)
        self._on_boss_changed(index)

    def _select_adjacent_boss(self, step: int, say: bool = True) -> None:
        """Select the next (+1) or previous (-1) boss, skipping defeated ones."""
        combo = self._boss_combo
        index = combo.currentIndex() + step
        while 0 <= index < combo.count():
            boss_id = combo.itemData(index)
            boss = self._database.get_boss(boss_id) if boss_id is not None else None
            if boss is None or not boss["defeated"]:
                combo.setCurrentIndex(index)  # the overlay shows the new boss
                return
            index += step
        if say:
            self._notify("No more bosses to go to." if step > 0
                         else "Already at the first boss.", 2500)

    # ----------------------------------------------------------------
    # Selector event handlers
    # ----------------------------------------------------------------
    def _on_game_changed(self, index: int) -> None:
        if self._game_combo.itemData(index) == _ADD_GAME_SENTINEL:
            # Snap back to the previous game, then run the add flow (which
            # selects the new game itself if one is added).
            previous = self._game_combo.findData(self._counter_manager.current_game_id)
            self._game_combo.blockSignals(True)
            self._game_combo.setCurrentIndex(previous)
            self._game_combo.blockSignals(False)
            self._open_add_game_wizard()
            return
        game_id = self._game_combo.itemData(index)
        game_name = self._game_combo.itemText(index) if index >= 0 else None
        self._counter_manager.set_current_game(game_id, game_name)
        self._reload_bosses(game_id)
        self._refresh_counters()
        self._detect_last_label.setText("")
        self._configure_detection()
        self._configure_save_watcher()
        self._load_speedrun()
        self._refresh_artwork()

    def _on_boss_changed(self, index: int) -> None:
        boss_id = self._boss_combo.itemData(index)
        if index > 0 and boss_id is not None:
            boss = self._database.get_boss(boss_id)
            boss_name = boss["name"] if boss is not None else None
        else:
            boss_id, boss_name = None, None
            self._database.set_setting(SETTING_LAST_BOSS_ID, "")  # "(No Boss)" is a choice too
        self._counter_manager.set_current_boss(boss_id, boss_name)
        self._refresh_counters()
        self._configure_detection()  # victory watching follows the selected boss

    # ----------------------------------------------------------------
    # Counter actions
    # ----------------------------------------------------------------
    def _on_increment(self) -> None:
        self._apply_counted(self._counter_manager.increment)

    def _on_decrement(self) -> None:
        self._apply_counted(self._counter_manager.decrement)

    def _on_undo(self) -> None:
        self._apply_counted(self._counter_manager.undo)

    def _apply_counted(self, action: Callable[[], CounterSnapshot]) -> None:
        """Run a +1/-1/undo and pass the change on to a speedrun in progress."""
        if self._counter_manager.current_game_id is None:
            self._say_no_game()
            return
        was = self._counter_manager.get_snapshot()
        before = was.session_deaths
        snapshot = action()
        counts = (snapshot.session_deaths, snapshot.total_deaths, snapshot.boss_deaths)
        if counts == (was.session_deaths, was.total_deaths, was.boss_deaths):
            if action == self._counter_manager.undo:
                reason = "Nothing to undo."
            elif was.session_deaths <= 0:
                reason = ("This session is at 0: nothing to take off (Set Exact Count "
                          "changes the all-time total).")
            elif was.total_deaths <= 0:
                reason = "The all-time total is at 0: nothing to take off."
            else:
                reason = (f"{was.boss_name} is at 0 deaths: nothing to take off (pick "
                          "(No Boss) to take one off the session).")
            now = time.monotonic()
            last = getattr(self, "_no_change_at", ("", -1e9))
            if last[0] != reason or now - last[1] >= 3:  # not again while keys are mashed
                self._notify(reason, 3000)
            self._no_change_at = (reason, now)
            return
        self._bump_counter(up=snapshot.total_deaths > was.total_deaths)
        if not self.isActiveWindow() and self._database.get_setting(
                SETTING_DETECT_FLASH, "true") == "true":
            self._overlay.flash()  # a key pressed in the game: proof it counted
        if self._speedrun is not None:
            self._speedrun.add_deaths(
                self._counter_manager.current_game_id, snapshot.session_deaths - before
            )
            if self._speedrun.running:
                self._autosave()
            self._timer_window.refresh()
        self._apply_snapshot(snapshot)

    def _bump_counter(self, up: bool) -> None:
        """The big numbers light up for a moment (bright for +1, muted for -1/undo)."""
        for label in (self._counter_label, self._home_count):
            label.setProperty("bump", "up" if up else "down")
            label.style().unpolish(label)
            label.style().polish(label)

        def settle() -> None:
            for label in (self._counter_label, self._home_count):
                label.setProperty("bump", "")
                label.style().unpolish(label)
                label.style().polish(label)

        QTimer.singleShot(260, settle)

    def _say_no_game(self) -> None:
        """A death key with no game picked: say so, where the player will see it."""
        now = time.monotonic()
        if now - getattr(self, "_no_game_said_at", -1e9) < 20:
            return  # once in a while, not on every press
        self._no_game_said_at = now
        logger.info("Death key pressed with no game picked")
        has_games = bool(self._database.get_games())
        message = (
            "No game is picked, so that death wasn't counted. Pick your game on the "
            "Death Counter page." if has_games else
            "There's no game yet, so that death wasn't counted. Add your game first "
            "(Home → Add Your First Game)."
        )
        self._note(message, "gamepad-2", "Pick a Game" if has_games else "Add a Game",
                   lambda: self._go_to(_PAGE_COUNTER if has_games else _PAGE_HOME))
        if self.isActiveWindow():
            self._toast.say(message, icon="gamepad-2")
        elif self._tray is not None:
            self._tray.showMessage(APP_NAME, message, QSystemTrayIcon.MessageIcon.Warning, 6000)
        else:
            self._toast.say(message, icon="gamepad-2")

    def _confirm(self, title: str, text: str, action: str) -> bool:
        """
        A destructive action: its button names it, and Cancel is the default,
        so a stray Enter from the game can't wipe anything.
        """
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        do_it = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
        do_it.setObjectName("DangerButton")
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        return box.clickedButton() is do_it

    def _on_reset_session(self) -> None:
        before = self._counter_manager.get_snapshot().session_deaths
        game_id = self._counter_manager.current_game_id
        old_session = self._session_manager.current_session_id
        if self._confirm("Reset Session", f"Start the session count ({before}) over at 0?\n\n"
                         "The all-time total and boss counts keep these deaths.",
                         "Reset Session"):
            self._apply_snapshot(self._counter_manager.reset_session())
            new_session = self._session_manager.current_session_id
            self._toast.show_message(
                "New session started at 0", "Undo",
                lambda: self._undo_session_reset(game_id, old_session, new_session),
                seconds=10, icon="rotate-ccw",
            )

    def _undo_session_reset(self, game_id, old_session, new_session) -> None:
        """Back to the session from before the reset; the new one goes if nothing was counted."""
        if game_id is None or old_session is None:
            return
        self._session_manager.continue_session(game_id, old_session)
        # Only if nothing at all was filed under it (a total correction would go with it).
        if new_session is not None and self._database.get_last_event(new_session) is None:
            self._database.delete_session(new_session)
        self._refresh_counters()

    def _on_reset_total(self) -> None:
        before = self._counter_manager.get_snapshot().total_deaths
        if self._confirm("Reset Total", f"Set this game's all-time total ({before}) to 0?\n\n"
                         "The session count and boss counts stay as they are.", "Reset Total"):
            self._apply_snapshot(self._counter_manager.reset_total())
            self._toast.show_message(
                "All-time total set to 0", "Undo",
                lambda: self._apply_snapshot(self._counter_manager.set_total_count(
                    self._counter_manager.get_snapshot().total_deaths + before)),
                seconds=10, icon="trash-2",
            )

    def _on_set_count(self) -> None:
        if self._counter_manager.current_game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        snapshot = self._counter_manager.get_snapshot()
        choices = ["This session", "All-time total"]
        which, ok = QInputDialog.getItem(
            self, "Set Exact Count", "Which count?", choices, 0, False
        )
        if not ok:
            return
        is_session = which == choices[0]
        target, ok = QInputDialog.getInt(
            self,
            "Set Exact Count",
            f"New {which.lower()} death count:",
            value=snapshot.session_deaths if is_session else snapshot.total_deaths,
            minValue=0,
            maxValue=999_999,
        )
        if not ok:
            return
        if is_session:
            self._apply_snapshot(self._counter_manager.set_session_count(target))
        else:
            self._apply_snapshot(self._counter_manager.set_total_count(target))
        self._toast.say(f"{which} set to {target}", icon="pencil")

    def _show_counter_source_menu(self) -> None:
        current = self._database.get_setting(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE)
        menu = QMenu(self)
        menu.addSection("Big number, overlay and mini mode show:")
        group = QActionGroup(menu)
        for value, text in (
            ("total", "All-time deaths in this game"),
            ("session", "Deaths this session"),
            ("boss", "Deaths on this boss"),
            ("run", "Deaths this run"),
            ("save", "In-game deaths (from the save file, experimental)"),
        ):
            if value == "run" and not self._feature_on(SETTING_FEATURE_TIMER):
                continue
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(value == current)
            group.addAction(action)
            action.triggered.connect(
                lambda _=False, v=value, t=text: (
                    self._set_overlay_setting(SETTING_OVERLAY_COUNTER_SOURCE, v),
                    self._toast.say(f"Now showing: {t}", icon="layers"),
                )
            )
        caption = self._counter_caption
        menu.exec(caption.mapToGlobal(caption.rect().bottomLeft()))

    def _continue_past_session(self) -> None:
        """Pick an earlier session of this game and keep counting in it."""
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            return
        sessions = self._session_manager
        dialog = SessionHistoryWindow(
            self._database, game_id, parent=self, can_continue=True,
            current_session_id=sessions.current_session_id,
        )
        dialog.exec()
        if dialog.continue_session_id is None:
            return
        sessions.continue_session(game_id, dialog.continue_session_id)
        self._refresh_counters()
        deaths = sessions.get_session_deaths()
        self._notify(f"Continuing that session: {deaths} death{'' if deaths == 1 else 's'} so far.")

    def _refresh_counters(self) -> None:
        self._apply_snapshot(self._counter_manager.get_snapshot())

    def _run_deaths(self) -> int:
        """Deaths in the speedrun in progress (0 when no run is going)."""
        controller = self._speedrun
        if controller is None or controller.game_id != self._counter_manager.current_game_id:
            return 0
        return controller.timer.deaths if controller.timer.state != IDLE else 0

    def _apply_snapshot(self, snapshot: CounterSnapshot) -> None:
        snapshot.run_deaths = self._run_deaths()
        save_config = self._save_config()
        snapshot.save_deaths = shown_count(save_config) or 0
        self._save_watcher.note_deaths(snapshot.total_deaths)
        source = self._database.get_setting(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE)
        big_numbers = {
            "session": snapshot.session_deaths,
            "boss": snapshot.boss_deaths,
            "total": snapshot.total_deaths,
            "run": snapshot.run_deaths,
            "save": snapshot.save_deaths,
        }
        self._counter_label.setText(str(big_numbers.get(source, snapshot.session_deaths)))
        self._skull_badge.set_count(big_numbers.get(source, snapshot.session_deaths))
        self._home_refresh.start()
        self._counter_caption.setText(
            "IN-GAME DEATHS THIS CYCLE" if source == "save" and save_config.get("cycle_only")
            else _COUNTER_CAPTIONS.get(source, _COUNTER_CAPTIONS[DEFAULT_COUNTER_SOURCE])
        )
        self._tile_session.set_value(str(snapshot.session_deaths))
        boss = str(snapshot.boss_deaths) if snapshot.boss_name else "–"
        self._tile_boss.set_value(
            boss, tooltip=f"Deaths while {snapshot.boss_name} was selected (all sessions)."
            if snapshot.boss_name
            else "Select a boss to count deaths against it."
        )
        self._tile_total.set_value(str(snapshot.total_deaths))
        # The big number already shows one of these: its tile would repeat it.
        for tile, shows in ((self._tile_session, "session"), (self._tile_boss, "boss"),
                            (self._tile_total, "total")):
            tile.setVisible(source != shows)
        if self._pages.currentIndex() == _PAGE_STATS:
            self._refresh_stats_page()
        self._overlay.update_counters(snapshot)
        self._mini.update_counters(snapshot)
        self._phone_remote.set_state(
            game=snapshot.game_name or "",
            boss=snapshot.boss_name or "",
            count=big_numbers.get(source, snapshot.session_deaths),
            caption=f"{_COUNTER_CAPTIONS.get(source, '').title()}  ·  "
            f"all-time {snapshot.total_deaths}",
            detection=self._detect_status_label.text(),
        )
        self._write_deaths_txt(snapshot)
        self._last_snapshot = snapshot
        self._push_stream_state()
        if hasattr(self, "_progress_soon") and not self._progress_soon.isActive():
            # 15 s after the first change; restarting it on every death meant it
            # never fired while deaths kept coming.
            self._progress_soon.start()

    # Stream overlay (OBS Browser Source) ----------------------------------
    def _set_stream_overlay(self, on: bool) -> str:
        """Serve the stream page (or stop it); returns its link ("" when off)."""
        self._database.set_setting(SETTING_STREAM_OVERLAY, "true" if on else "false")
        if not on:
            self._stream.stop()
            return ""
        try:
            self._stream.start()
        except OSError as exc:
            QMessageBox.warning(self, "Stream Overlay", f"Couldn't start it: {exc}")
            return ""
        self._push_stream_state()
        return self._stream.url()

    def _overlay_active(self) -> bool:
        return self._overlay.isVisible() or self._overlay_hidden_local

    def _push_stream_state(self) -> None:
        """What the OBS page shows: the overlay window's content and look."""
        if not self._stream.running:
            return
        overlay = self._overlay
        settings = self._database.get_all_settings()
        number = getattr(overlay, "_big_number", 0)
        size = overlay._font_size
        mode = settings.get(SETTING_OVERLAY_BG_MODE, "dark")
        card = ""
        if mode == "dark":
            color = QColor(overlay._card_color)
            card = f"rgba({color.red()},{color.green()},{color.blue()},{overlay._opacity:.2f})"
        secondary = "#dddddd" if mode == "chroma" else overlay.secondary_color()
        skull_px = round(size * overlay._skull_size / 100)
        skull_key = (tier_index(number), overlay._text_color, skull_px)
        skull_png = None
        if skull_key != self._stream_skull_key:
            self._stream_skull_key = skull_key
            art = skull_pixmap(number, skull_px, "#ececf1", overlay._text_color, 2.0)
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            art.toImage().save(buffer, "PNG")
            skull_png = bytes(data)
        frame, frame_png = "", None
        if is_design(overlay.design):
            look = abs(hash((overlay._count_style.word, overlay.design_style)))
            frame = f"{overlay.design}-{number}-{int(overlay._show_skull)}-{look}"
            if frame != self._stream_frame_key:
                self._stream_frame_key = frame
                frame_png = render_design_png(
                    overlay.design, overlay._count_style.word, number,
                    skull=overlay._show_skull, style=overlay.design_style,
                )
        self._stream.set_state(
            {
                "active": self._overlay_active(),
                "number": number,
                "count_html": overlay._count_style.html(number, size),
                "game": overlay._game_label.text(),
                "boss": overlay._boss_label.text(),
                "caption": overlay._caption_label.text(),
                "stats": overlay._stats_label.text(),
                "show": {
                    "game": overlay._show_game,
                    "boss": overlay._show_boss,
                    "caption": overlay._show_caption,
                    "stats": overlay._show_stats,
                    "skull": overlay._show_skull,
                },
                "align": overlay._align,
                "font": overlay._font_family,
                "bold": overlay._count_style.bold,
                "spacing": overlay._count_style.letter_spacing,
                "secondary": secondary,
                "card": card,
                "radius": overlay._corner_radius,
                "padding": overlay._padding,
                "shadow": overlay.text_edge,
                "skull": f"{skull_key[0]}-{skull_px}-{overlay._text_color.lstrip('#')}",
                "skull_px": skull_px,
                "animate": True,
                "frame": frame,
            },
            skull_png,
            frame_png,
        )

    def _on_overlay_shown(self, visible: bool) -> None:
        on = visible or self._overlay_hidden_local
        self._overlay_nav.set_on(on)
        if self._tray_overlay_action is not None:
            self._tray_overlay_action.setChecked(on)
        self._push_stream_state()

    def _hide_overlay_from_screen(self, announce: bool = True) -> None:
        """
        Out of the player's way, still live on stream. A hidden window can't be
        captured (OBS froze on its last frame, so the count seemed to stop), so
        it stays open behind every other window (your game covers it) and lets
        clicks through; OBS's Window Capture keeps capturing it, and the
        Browser Source page shows it too.
        """
        if not self._overlay.isVisible():
            self._overlay.show()
        self._overlay_hidden_local = True
        self._overlay.set_always_on_top(False)
        self._overlay.set_click_through(True)
        self._overlay.lower()
        self._stream.url() or self._set_stream_overlay(True)
        self._database.set_setting(SETTING_OVERLAY_STATE, "behind")
        self._on_overlay_shown(True)
        if announce:
            self._toast.show_message(
                "Overlay moved behind your windows: still live on stream", "Bring Back",
                self._toggle_overlay, seconds=6, icon="eye-off",
            )

    def _restore_overlay_window(self) -> None:
        """Back in front, with the player's own on-top and click-through choices."""
        self._overlay_hidden_local = False
        settings = self._database.get_all_settings()
        self._overlay.set_always_on_top(
            settings.get(SETTING_OVERLAY_ALWAYS_ON_TOP, "true") == "true"
        )
        self._overlay.set_click_through(
            settings.get(SETTING_OVERLAY_CLICK_THROUGH, "false") == "true"
        )
        self._overlay.show()
        self._overlay.raise_()

    def _turn_overlay_off(self) -> None:
        self._overlay_hidden_local = False
        self._overlay.hide()
        self._database.set_setting(SETTING_OVERLAY_STATE, "off")
        self._on_overlay_shown(False)

    def _deaths_txt_path(self) -> Path:
        raw_path = self._database.get_setting(SETTING_DEATHS_TXT_PATH, "").strip()
        return Path(raw_path) if raw_path else SAVES_DIR / "deaths.txt"

    def _write_deaths_txt(self, snapshot: CounterSnapshot) -> None:
        if self._database.get_setting(SETTING_DEATHS_TXT_ENABLED, "false") != "true":
            return
        path = self._deaths_txt_path()
        template = self._database.get_setting(
            SETTING_DEATHS_TXT_TEMPLATE, "{game} - {boss}: {deaths}"
        )
        source = self._database.get_setting(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE)
        write_deaths_file(path, render_template(template, snapshot, source))

    # ----------------------------------------------------------------
    # File menu actions
    # ----------------------------------------------------------------
    def _save_data(self) -> dict:
        """Everything (a full backup) plus the game, session and run in progress."""
        data = self._database.export_data()
        game_id = self._counter_manager.current_game_id
        game = self._database.get_game(game_id) if game_id is not None else None
        if game is not None:
            controller = self._speedrun
            run = (
                controller.timer.snapshot()
                if controller is not None
                and controller.game_id == game_id
                and controller.timer.state not in (IDLE, FINISHED)
                else None
            )
            data[save_files.RESUME_KEY] = {
                "game_id": game_id,
                "game_name": game["name"],
                "session_id": self._session_manager.current_session_id,
                "session_deaths": self._session_manager.get_session_deaths(),
                "run": run,
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
        return data

    def _write_progress_autosave(self) -> Path | None:
        """Rewrite the auto-save (unless nothing changed); returns its path."""
        if self._closed or not self._database.get_games():
            return None
        path = save_files.autosave_path(self._database.path)
        data = self._save_data()
        resume = data.get(save_files.RESUME_KEY)
        stamp = json.dumps({**data, save_files.RESUME_KEY: {**resume, "saved_at": ""}}
                           if resume else data, sort_keys=True)
        if stamp == self._last_progress_save and path.exists():
            self._saved_label.setText(f"Saved, up to date ({datetime.now():%H:%M})")
            return path
        try:
            save_files.write_save(path, data)
        except OSError as exc:
            logger.warning("Auto-save failed: %s", exc)
            self._saved_label.setText("Auto-save failed: trying again soon")
            self._note(f"Auto-save failed ({exc}). Trying again soon.", "save")
            self._progress_soon.start()
            return None
        self._last_progress_save = stamp
        self._saved_label.setText(f"Auto-saved {datetime.now():%H:%M}")
        return path

    def _open_saves_folder(self) -> None:
        folder = save_files.saves_folder(self._database.path)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _save_progress(self) -> None:
        """Save Progress (Ctrl+S): a save file to load later and carry on."""
        folder = save_files.saves_folder(self._database.path)
        folder.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Progress", str(folder / save_files.manual_save_name()),
            "DUDC Saves (*.json)",
        )
        if not path:
            return
        try:
            save_files.write_save(Path(path), self._save_data())
        except OSError as exc:
            QMessageBox.warning(self, "Save Failed", str(exc))
            return
        self._write_progress_autosave()
        self._toast.show_message(
            f"Progress saved: {Path(path).name}", "Show",
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent))),
            seconds=6, icon="save",
        )

    def _load_save(self) -> None:
        """Load a save (or an older backup) and resume its session and run."""
        folder = save_files.saves_folder(self._database.path)
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Save", str(folder if folder.exists() else ""),
            "DUDC Saves (*.json)",
        )
        if not path:
            return
        try:
            data = save_files.read_save(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Load Failed", str(exc))
            return
        box = QMessageBox(self)
        box.setWindowTitle("Load Save")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"{save_files.describe(data)}\n\nHow should it be loaded?")
        box.setInformativeText(
            "Replace: your games and deaths become the ones in the save (yours are "
            "saved first, in the Saved Progress folder). Add: its games are added next "
            "to yours. Settings stay as they are either way."
        )
        replace = box.addButton("Replace My Data", QMessageBox.ButtonRole.AcceptRole)
        replace.setObjectName("AccentButton")
        add = box.addButton("Add Alongside", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(replace)
        box.exec()
        if box.clickedButton() not in (replace, add):
            return
        mode = "replace" if box.clickedButton() is replace else "merge"
        self._apply_save(data, mode)

    def _apply_save(self, data: dict, mode: str) -> None:
        if mode == "replace" and self._database.get_games():
            before = save_files.saves_folder(self._database.path) / (
                f"before loading {datetime.now():%Y-%m-%d %H%M%S}.json"
            )
            try:
                save_files.write_save(before, self._save_data())
            except OSError as exc:
                QMessageBox.warning(self, "Load Failed", f"Couldn't save your data first: {exc}")
                return
        # Whatever is going on now belongs to the data being replaced or set aside.
        self._end_speedrun()
        self._session_manager.end_current_session()
        try:
            ids = self._database.import_data(data, mode=mode)
        except (ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Load Failed", str(exc))
            self._reload_games()
            return
        resume = data.get(save_files.RESUME_KEY) or {}
        game_id = ids["games"].get(resume.get("game_id"))
        self._reload_games(select_game_id=game_id)
        if game_id is None:
            first = min(ids["games"].values(), default=None)
            if first is not None:
                self._own_profile(first)
            self._notify("Save loaded.")
            return
        session_id = ids["sessions"].get(resume.get("session_id"))
        if session_id is not None:
            self._session_manager.continue_session(game_id, session_id)
            self._refresh_counters()
        run = resume.get("run")
        if run:
            try:
                self._resume_recovered_run(game_id, SpeedrunTimer.restore(run))
                self._autosave()
            except (ValueError, KeyError, TypeError):
                logger.warning("The save's speedrun run couldn't be restored")
        self._write_progress_autosave()
        self._own_profile(game_id)
        self._notify(f"Save loaded: carrying on with {resume.get('game_name', 'the game')}.")

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CSV Summary", "death_counter_summary.csv", "CSV Files (*.csv)"
        )
        if not path:
            return
        try:
            row_count = write_csv_summary(self._database, Path(path))
            QMessageBox.information(
                self, "Export Complete", f"CSV summary saved ({row_count} rows):\n{path}"
            )
        except OSError as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _clear_all_data(self) -> None:
        if not self._confirm("Clear All Data",
                             "Delete every game, boss, session and death in this profile?\n\n"
                             "A copy is saved first in the Saved Progress folder, so Load "
                             "Save can bring it back.", "Delete Everything"):
            return
        # A copy first, in Saved Progress: Load Save brings it all back.
        backup = None
        if self._database.get_games():
            folder = save_files.saves_folder(self._database.path)
            backup = folder / f"Before clearing {datetime.now():%Y-%m-%d %H%M%S}.json"
            try:
                save_files.write_save(backup, self._save_data())
            except OSError as exc:
                logger.warning("Couldn't back up before clearing: %s", exc)
                backup = None
        self._database.clear_all_data()
        self._reload_games()
        if backup:
            self._note("All data cleared. A copy is in Saved Progress (Load Save brings it "
                       "back).", "trash-2", "Open Folder", self._open_saves_folder)
        self._toast.say(
            "All games, bosses and deaths of this profile deleted"
            + (". A copy is in Saved Progress (Load Save brings it back)" if backup else ""),
            icon="trash-2",
        )

    # ----------------------------------------------------------------
    # Window / dialog actions
    # ----------------------------------------------------------------
    def _open_boss_window(self) -> None:
        dialog = BossWindow(self._database, parent=self)
        dialog.exec()
        current = self._counter_manager.current_game_id
        newest = max((int(g["id"]) for g in self._database.get_games()), default=None)
        if newest is not None and newest != current:
            self._own_profile(newest)  # a game added there: its own profile
        self._reload_games(select_game_id=self._counter_manager.current_game_id)

    def _open_auto_detect_window(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        dialog = AutoDetectWindow(
            self._database,
            game_id,
            self._game_combo.currentText(),
            recent_frames=self._death_watcher.recent_frames,
            parent=self,
        )
        if dialog.exec() == AutoDetectWindow.DialogCode.Accepted:
            self._toast.say("Detection settings saved", icon="scan-eye")
        self._configure_detection()

    def _open_death_log(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        dialog = DeathLogWindow(
            self._database, game_id, self._game_combo.currentText(), parent=self
        )
        dialog.exec()

    def _open_settings_window(self, tab: int = 0) -> None:
        """The Settings page, at ``tab`` (e.g. from the overlay's menu)."""
        self._show_page(_PAGE_SETTINGS)
        if self._pages.currentIndex() == _PAGE_SETTINGS:
            self._ensure_settings().set_tab(tab)
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _open_overlay_settings(self) -> None:
        self._open_settings_window(tab=SettingsWindow.TAB_OVERLAY)

    # Problems ------------------------------------------------------------
    def _on_problem_logged(self, count: int) -> None:
        icons.set_icon(self._bug_button, "bug", icons.DANGER, size=19)
        self._bug_button.setToolTip(
            f"{count} error{'' if count == 1 else 's'} logged this session: "
            "click to report it (the error log is in the menu at the top right)"
        )

    def _open_error_log(self) -> None:
        window = ErrorLogWindow(parent=self)
        window.report_requested.connect(self._open_report_bug)
        window.exec()

    def _open_report_bug(self) -> None:
        settings = self._database.get_all_settings()
        row = (
            self._database.get_game_detection(self._counter_manager.current_game_id)
            if self._counter_manager.current_game_id is not None
            else None
        )
        details = {
            "Theme": settings.get(SETTING_THEME, "dark"),
            "Detection": (row["mode"] if row is not None else "off")
            + (" (display, no .exe)" if row is not None
               and self._screen_display(self._counter_manager.current_game_id) else ""),
        }
        dialog = ReportBugDialog(parent=self, extra_details=details)
        dialog.log_button.clicked.connect(lambda: (dialog.reject(), self._open_error_log()))
        dialog.exec()

    def _open_about_window(self) -> None:
        about = AboutWindow(parent=self)
        about.whats_new_requested.connect(lambda: (about.accept(), self._open_whats_new()))
        about.exec()

    def _open_whats_new(self, since: str = "") -> None:
        window = WhatsNewWindow(since=since, parent=self)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.show()  # not modal: the app keeps working beside it

    def _whats_new_after_update(self) -> None:
        """Once after an update: what it brought (a fresh install just remembers the version)."""
        seen = self._database.get_setting(SETTING_LAST_SEEN_VERSION, "")
        self._database.set_setting(SETTING_LAST_SEEN_VERSION, APP_VERSION)
        if seen == APP_VERSION:
            return
        if not seen:
            # Before this window existed nothing was remembered: a player with
            # games has updated, a fresh install hasn't.
            if not self._database.get_games():
                return
            seen = "0"
        if changelog.newer_than(changelog.load(), seen, APP_VERSION):
            since = "" if seen == "0" else seen
            self._note(f"Updated to version {APP_VERSION}.", "sparkles", "What's New",
                       lambda: self._open_whats_new(since=since))
            self._open_whats_new(since=since)

    def _open_obs_guide(self) -> None:
        key = self._hotkey_bindings()["toggle_overlay_key"]
        shown = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
        ObsGuideWindow(
            overlay_hotkey=shown,
            deaths_txt_path=self._deaths_txt_path(),
            show_overlay_green=self._show_overlay_for_obs,
            enable_deaths_txt=self._enable_deaths_txt,
            enable_stream=self._enable_stream_for_obs,
            parent=self,
        ).exec()

    def _enable_stream_for_obs(self) -> str:
        """OBS Setup's Browser Source: serve the page and make sure the overlay is ON."""
        url = self._stream.url() or self._set_stream_overlay(True)
        if url and not self._overlay_active():
            self._hide_overlay_from_screen()  # ON for the stream, not in the player's way
        return url

    def _show_overlay_for_obs(self) -> None:
        """Green-screen background (for OBS's Chroma Key) and make the overlay visible."""
        self._database.set_setting(SETTING_OVERLAY_BG_MODE, "chroma")
        self._apply_appearance(self._database.get_all_settings())
        self._overlay.keep_on_screen()
        self._overlay.show()
        self._overlay.raise_()

    def _enable_deaths_txt(self) -> None:
        """Turn on deaths.txt output and write it immediately so OBS can find it."""
        self._database.set_setting(SETTING_DEATHS_TXT_ENABLED, "true")
        self._refresh_counters()
        self._toast.say("deaths.txt is on: it updates on every death")

    def _on_settings_changed(self) -> None:
        self._apply_features()
        self._apply_appearance(self._database.get_all_settings())
        if self._speedrun is not None:
            self._apply_timer_options(self._speedrun)
            self._timer_window.set_controller(self._speedrun)
        self._configure_detection()
        self._on_settings_changed_hotkeys()
        self._refresh_counters()

    def _on_settings_changed_hotkeys(self) -> None:
        bindings = self._hotkey_bindings()
        pads = self._pad_bindings()
        self._hotkey_manager.update_bindings(**self._registered_bindings())
        self._gamepad_manager.update_bindings(pads)
        self._update_hotkey_labels(bindings, pads)

    def _toggle_overlay(self) -> None:
        if self._overlay_hidden_local:  # behind other windows: bring it back in front
            self._restore_overlay_window()
        elif self._overlay.isVisible():
            self._turn_overlay_off()
            return
        else:
            self._overlay.show()
            self._overlay.raise_()
        self._overlay.keep_on_screen()
        self._database.set_setting(SETTING_OVERLAY_STATE, "on")
        self._on_overlay_shown(True)

    def _overlay_context_menu(self, position: QPoint) -> None:
        """The overlay's right-click menu: count, change its look, place it."""
        settings = self._database.get_all_settings()
        menu = QMenu(self)
        self._menu_icons_before = len(self._menu_icons)
        self._menu_action(menu, "skull", "+1 Death", self._on_increment)
        self._menu_action(menu, "minus", "−1 Death", self._on_decrement)
        self._menu_action(menu, "undo-2", "Undo", self._on_undo)
        self._menu_action(
            menu, "trophy", "Boss Defeated", lambda: self._defeat_current_boss(detected=False)
        )
        menu.addSeparator()

        def choices(title: str, key: str, options, current: str) -> None:
            submenu = menu.addMenu(title)
            group = QActionGroup(submenu)
            for value, label, enabled in options:
                action = submenu.addAction(label)
                action.setCheckable(True)
                action.setChecked(value == current)
                action.setEnabled(enabled)
                group.addAction(action)
                action.triggered.connect(
                    lambda _=False, v=value: self._set_overlay_setting(key, v)
                )

        choices(
            "Design",
            SETTING_OVERLAY_DESIGN,
            tuple((value, label, True) for value, label in DESIGNS),
            settings.get(SETTING_OVERLAY_DESIGN, "classic"),
        )
        choices(
            "Big Number Shows",
            SETTING_OVERLAY_COUNTER_SOURCE,
            (("total", "All-Time", True), ("session", "This Session", True),
             ("boss", "This Boss", True),
             ("run", "This Speedrun Run", self._feature_on(SETTING_FEATURE_TIMER)),
             ("save", "In-Game (Save File, Experimental)", True)),
            settings.get(SETTING_OVERLAY_COUNTER_SOURCE, DEFAULT_COUNTER_SOURCE),
        )
        has_image = bool(settings.get(SETTING_OVERLAY_BG_IMAGE, ""))
        choices(
            "Background",
            SETTING_OVERLAY_BG_MODE,
            (("dark", "Card", True), ("chroma", "Green Screen (Chroma Key)", True),
             ("transparent", "Transparent", True),
             ("image", "Image" if has_image else "Image (choose one in Settings)", has_image)),
            settings.get(SETTING_OVERLAY_BG_MODE, "dark"),
        )
        try:
            size = int(settings.get(SETTING_OVERLAY_FONT_SIZE, "24"))
        except ValueError:
            size = 24
        size_menu = menu.addMenu("Number Size")
        for label, step in (("Bigger", +4), ("Smaller", -4)):
            action = size_menu.addAction(label)
            new_size = min(max(size + step, 10), 96)
            action.setEnabled(new_size != size)
            action.triggered.connect(
                lambda _=False, v=new_size: self._set_overlay_setting(SETTING_OVERLAY_FONT_SIZE, v)
            )
        menu.addSeparator()
        for key, label, default in (
            (SETTING_OVERLAY_SHOW_SKULL, "Skull Badge", "true"),
            (SETTING_OVERLAY_LOCKED, "Lock Position", "false"),
            (SETTING_OVERLAY_ALWAYS_ON_TOP, "Always on Top", "true"),
            (SETTING_OVERLAY_CLICK_THROUGH, "Click-Through (off again: tray menu)", "false"),
        ):
            action = menu.addAction(label)
            action.setCheckable(True)
            on = settings.get(key, default) == "true"
            action.setChecked(on)
            action.triggered.connect(
                lambda _=False, k=key, v=on: self._set_overlay_setting(k, "false" if v else "true")
            )
        self._add_display_menu(menu)
        menu.addSeparator()
        self._menu_action(menu, "settings", "Overlay Settings…", self._open_overlay_settings)
        self._menu_action(
            menu, "eye-off", "Hide From My Screen (stays on stream)",
            self._hide_overlay_from_screen,
        )
        self._menu_action(menu, "power", "Turn Overlay Off", self._turn_overlay_off)
        menu.exec(position)
        del self._menu_icons[self._menu_icons_before:]  # this menu is gone

    def _set_overlay_setting(self, key: str, value: object) -> None:
        self._database.set_setting(key, value)
        self._apply_appearance(self._database.get_all_settings())
        self._refresh_counters()  # "Big number shows" also changes this window

    def _show_statistics(self) -> None:
        dialog = StatisticsWindow(
            self._database,
            self._statistics_service,
            self._counter_manager.current_game_id,
            self._game_combo.currentText(),
            parent=self,
        )
        dialog.exec()

    # ----------------------------------------------------------------
    # Speedrun timer
    # ----------------------------------------------------------------
    def _load_speedrun(self, force: bool = False) -> None:
        """
        Point the timer at the current game's splits and attempts.

        A run already going for this game is kept (re-selecting the game
        mustn't reset it), and so is one for another game, so switching
        games mid-run doesn't lose it. ``force`` reloads anyway (new splits).
        """
        game_id = self._counter_manager.current_game_id
        current = self._speedrun
        if current is not None and not force:
            orphaned = (
                current.game_id is not None
                and self._database.get_game(current.game_id) is None
            )
            if not orphaned and (current.game_id == game_id or current.running):
                return
        self._end_speedrun()
        names = self._database.get_speedrun_splits(game_id) if game_id else []
        controller = SpeedrunController(
            game_id=game_id,
            game_name=self._game_combo.currentText() if game_id else "",
            split_names=names,
            runs=[],
            attempts=self._database.count_speedrun_attempts(game_id) if game_id else 0,
            store=self._store_speedrun_run,
        )
        if game_id is not None:
            # Same split names as the controller resolved ("Finish" if none).
            controller.set_runs(
                self._database.get_speedrun_runs(game_id, controller.timer.split_names)
            )
        self._apply_timer_options(controller)
        self._speedrun = controller
        self._timer_window.set_controller(controller)
        self._sync_run_hotkeys()

    def _apply_timer_options(self, controller: SpeedrunController) -> None:
        settings = self._database.get_all_settings()
        try:
            digits = int(settings.get(SETTING_TIMER_DIGITS, "2"))
        except ValueError:
            digits = 2
        controller.set_options(
            settings.get(SETTING_TIMER_METHOD, "real"),
            settings.get(SETTING_TIMER_COMPARISON, "pb"),
            digits,
        )

    def _end_speedrun(self) -> None:
        """Save the attempt in progress (if any), e.g. before closing or switching."""
        if self._speedrun is not None:
            self._speedrun.reset()
            self._speedrun = None
            self._timer_window.set_controller(None)
        self._clear_autosave()

    def _clear_autosave(self) -> None:
        """Drop this session's crash snapshot (the run was stored properly)."""
        if self._autosave_written:
            self._database.set_setting(SETTING_TIMER_AUTOSAVE, "")
            self._autosave_written = False

    def _store_speedrun_run(self, game_id: int, run) -> None:
        """Save an attempt, unless its game was deleted meanwhile."""
        if self._database.get_game(game_id) is None:
            logger.info("Not saving a run of deleted game id=%s", game_id)
            return
        self._database.add_speedrun_run(game_id, run)

    def _timer_needs_watching(self, game_id: int | None, row) -> bool:
        """Whether a run in progress needs the game window watched for auto-pause."""
        controller = self._speedrun
        if (
            controller is None
            or not controller.running
            or controller.game_id != game_id
            or row is None
            or not (
                row["exe_path"] or self._obs_source(game_id) or self._screen_display(game_id)
            )
            or not detection_available()
        ):
            return False
        settings = self._database.get_all_settings()
        keys = [key for _reason, key in _GAME_TIME_PAUSES.values()]
        keys.append(SETTING_TIMER_PAUSE_ON_CLOSE)
        return any(settings.get(key, "false") == "true" for key in keys)

    def _on_game_activity(self, game_id: int, activity: str) -> None:
        """Auto-pause the speedrun timer from what the game is doing."""
        controller = self._speedrun
        if controller is None or controller.game_id != game_id or not controller.running:
            return
        settings = self._database.get_all_settings()
        if activity == ACTIVITY_CLOSED:
            controller.set_game_paused("")
            if (
                settings.get(SETTING_TIMER_PAUSE_ON_CLOSE, "true") == "true"
                and controller.timer.state == RUNNING
            ):
                controller.timer.toggle_pause()
                self._notify(
                    "The game closed or crashed, so the timer is paused. "
                    "Resume it with the pause key when you're back in."
                )
        else:
            reason, key = _GAME_TIME_PAUSES.get(activity, ("", ""))
            enabled = bool(key) and settings.get(key, "false") == "true"
            controller.set_game_paused(reason if enabled else "")
        self._autosave()
        self._timer_window.refresh()

    def _note(self, text: str, icon: str = "info", label: str = "", action=None) -> None:
        """Keep a message in the notification bell (top bar)."""
        bell = getattr(self, "_bell", None)
        if bell is None:
            self.__dict__.setdefault("_early_notes", []).append((text, icon, label, action))
            return
        bell.add(text, icon, label, action)

    def _go_to(self, page: int) -> None:
        self._show_page(page)
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _notify(self, message: str, msecs: int = 5000) -> None:
        """In the window when it's showing; otherwise as a tray message."""
        if hasattr(self, "_toast") and self.isVisible() and not self.isMinimized():
            self._toast.say(message, seconds=max(3, msecs // 1000), icon="info")
            return
        if self._tray is not None:
            self._tray.showMessage(
                APP_BRAND, message, QSystemTrayIcon.MessageIcon.Information, msecs
            )

    # Auto-save / crash recovery ------------------------------------------
    def _autosave(self) -> None:
        """Save a snapshot of the run in progress (cleared once it's stored)."""
        controller = self._speedrun
        if controller is not None and controller.timer.state != IDLE:
            data = {
                "game_id": controller.game_id,
                "game_name": controller.game_name,
                "saved_at": time.time(),
                **controller.timer.snapshot(),
            }
            self._database.set_setting(SETTING_TIMER_AUTOSAVE, json.dumps(data))
            self._autosave_written = True
        else:
            self._clear_autosave()

    def _offer_run_recovery(self) -> None:
        """After a crash, offer the run that was in progress back."""
        raw = self._database.get_setting(SETTING_TIMER_AUTOSAVE, "")
        if not raw:
            return
        try:
            data = json.loads(raw)
            game_id = int(data["game_id"])
            timer = SpeedrunTimer.restore(data)
        except (ValueError, KeyError, TypeError):
            logger.warning("Discarding an unreadable auto-saved run")
            self._database.set_setting(SETTING_TIMER_AUTOSAVE, "")
            return
        game = self._database.get_game(game_id)
        if game is None:
            self._database.set_setting(SETTING_TIMER_AUTOSAVE, "")
            return
        done = sum(1 for t in timer.split_times if t is not None)
        pause_key = self._hotkey_bindings().get("timer_pause_key", "").upper() or "Pause"
        box = QMessageBox(self)
        box.setWindowTitle("Recover Run")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(
            f"A {game['name']} run was still going when {APP_SHORT_NAME} last closed "
            "unexpectedly.\n\n"
            f"Time {format_time(timer.elapsed_ms())}   •   "
            f"Split {done + 1 if timer.state != FINISHED else done}/{len(timer.split_names)}   •   "
            f"Deaths {timer.deaths}\n\n"
            f"Resume brings it back paused at that time; press {pause_key} to go on."
        )
        resume = box.addButton("Resume Run", QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Save as Attempt", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is resume:
            self._resume_recovered_run(game_id, timer)
            return
        if clicked is keep:
            record = timer.reset()
            if record is not None:
                self._database.add_speedrun_run(game_id, record)
        self._database.set_setting(SETTING_TIMER_AUTOSAVE, "")
        if self._speedrun is not None and self._speedrun.game_id == game_id:
            self._load_speedrun(force=True)  # new attempt count / history

    def _resume_recovered_run(self, game_id: int, timer: SpeedrunTimer) -> None:
        index = self._game_combo.findData(game_id)
        if index >= 0 and self._game_combo.currentIndex() != index:
            self._game_combo.setCurrentIndex(index)  # loads that game's timer
        if self._speedrun is None or self._speedrun.game_id != game_id:
            self._load_speedrun(force=True)
        controller = self._speedrun
        if controller is None:
            return
        controller.set_runs(self._database.get_speedrun_runs(game_id, timer.split_names))
        controller.restore_timer(timer)
        if not self._timer_window.isVisible():
            self._toggle_timer_window()
        self._timer_window.refresh()
        self._configure_detection()
        self._sync_run_hotkeys()

    def _timer_action(self, action: str) -> None:
        controller = self._speedrun
        if (controller is None or controller.game_id is None
                or not self._feature_on(SETTING_FEATURE_TIMER)):
            return
        timer = controller.timer
        handlers = {
            "split": controller.split,
            "pause": timer.toggle_pause,
            "reset": controller.reset,
            "undo": timer.undo_split,
            "skip": timer.skip_split,
        }
        was_running = controller.running
        handlers[action]()
        if action == "split" and controller.is_new_pb():
            total = format_time(controller.timer.elapsed_ms(controller.method), 2)
            self._notify(f"New personal best! {total}", 8000)
        if action == "reset" and controller.game_id != self._counter_manager.current_game_id:
            self._load_speedrun()  # the finished-with game's run is saved; follow the UI
        if action == "split" and not self._timer_window.isVisible():
            self._toggle_timer_window()  # starting a run shows the timer
        if controller.running != was_running:
            self._configure_detection()  # start/stop watching for loads and crashes
        self._autosave()
        self._timer_window.refresh()
        self._refresh_timer_page()
        self._sync_run_hotkeys()
        self._refresh_counters()  # "Deaths this run" starts or ends with the run

    def _on_timer_window_action(self, action: str) -> None:
        if action == "edit_splits":
            self._open_splits_dialog()
        elif action == "hide":
            self._toggle_timer_window()
        elif action == "history":
            self._open_run_history()
        else:
            self._timer_action(action)

    def _toggle_timer_window(self) -> None:
        self._timer_window.toggle_visibility()
        self._database.set_setting(
            SETTING_TIMER_VISIBLE, "true" if self._timer_window.isVisible() else "false"
        )

    def _open_run_history(self) -> None:
        if self._speedrun is None or self._speedrun.game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        dialog = RunHistoryDialog(self._database, self._speedrun, parent=self)
        dialog.exec()
        if dialog.continue_run is not None:
            self._continue_saved_run(self._speedrun.game_id, dialog.continue_run)
            return
        self._timer_window.set_controller(self._speedrun)  # history may have changed

    def _continue_saved_run(self, game_id: int, run: RunRecord) -> None:
        """Carry on a reset attempt: paused at its time, with its splits and deaths."""
        if self._speedrun is not None and self._speedrun.running:
            return
        timer = SpeedrunTimer.restore(run.resume_data())
        if run.run_id is not None:
            # It's an attempt in progress again; it's saved anew when it ends.
            self._database.delete_speedrun_run(run.run_id)
        self._resume_recovered_run(game_id, timer)
        self._autosave()
        self._refresh_timer_page()
        self._refresh_counters()
        pause_key = self._hotkey_bindings().get("timer_pause_key", "").upper() or "Pause"
        self._notify(
            f"Run continued at {format_time(timer.elapsed_ms())}: press {pause_key} to go on."
        )

    def _open_splits_dialog(self) -> None:
        game_id = self._counter_manager.current_game_id
        if game_id is None:
            QMessageBox.information(self, "Select a Game", "Select or add a game first.")
            return
        if self._speedrun is not None and self._speedrun.running:
            QMessageBox.information(
                self, "Run in Progress", "Reset the timer before editing the splits."
            )
            return
        dialog = SplitsDialog(
            self._database, game_id, self._game_combo.currentText(), parent=self
        )
        if dialog.exec() == SplitsDialog.DialogCode.Accepted or dialog.history_cleared:
            self._load_speedrun(force=True)

    # ----------------------------------------------------------------
    # Lifecycle
    # ----------------------------------------------------------------
    def _quit_app(self, confirm: bool = True) -> None:
        self._quitting = True
        self._skip_close_question = not confirm
        self.close()

    def _confirm_close(self) -> bool:
        """
        "Close the app?" The progress is auto-saved as the question comes up,
        so it's safe whatever happens next.
        """
        if getattr(self, "_skip_close_question", False):
            return True
        if self._database.get_setting(SETTING_CONFIRM_CLOSE, "true") != "true":
            return True
        saved = self._write_progress_autosave()
        box = QMessageBox(self)
        box.setWindowTitle(f"Close {APP_SHORT_NAME}?")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"Close {APP_SHORT_NAME}?")
        box.setInformativeText(
            "Your session and timer run are saved. Load Save… brings them back "
            "any time." if saved else "Your deaths are saved."
        )
        never = QCheckBox("Don't ask again")
        box.setCheckBox(never)
        close = box.addButton("Close", QMessageBox.ButtonRole.AcceptRole)
        close.setObjectName("AccentButton")
        background = None
        if self._tray is not None and not self._quitting:
            # Closing stops the keys (F9 / F10) and auto-detect: offer to keep them.
            background = box.addButton(
                "Keep Counting in the Background", QMessageBox.ButtonRole.ActionRole
            )
            background.setToolTip(
                "Hide to the tray: F9 / F10, the overlay and auto-detect keep working."
            )
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(close)
        box.exec()
        if background is not None and box.clickedButton() is background:
            self._go_to_background()
            return False
        if box.clickedButton() is not close:
            return False
        if never.isChecked():
            self._database.set_setting(SETTING_CONFIRM_CLOSE, "false")
        return True

    def _go_to_background(self) -> None:
        """Hide to the tray; keys, the overlay and auto-detect keep working."""
        self.hide()
        if self._tray is not None:
            self._tray.showMessage(
                APP_BRAND,
                "Still counting in the background: F9 / F10 work. Click the tray icon "
                "to open, right-click to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    # ----------------------------------------------------------------
    # Multiple displays
    # ----------------------------------------------------------------
    def _add_display_menu(self, parent_menu: QMenu) -> None:
        """'Move Overlay to Display ›' submenu, rebuilt each time it opens."""
        menu = parent_menu.addMenu("Move Overlay to Display")
        menu.aboutToShow.connect(lambda m=menu: self._fill_display_menu(m))

    def _fill_display_menu(self, menu: QMenu) -> None:
        menu.clear()
        primary = QGuiApplication.primaryScreen()
        rects = [s.availableGeometry() for s in QGuiApplication.screens()]
        current = screen_index_at(self._overlay.geometry(), rects)
        for index, screen in enumerate(QGuiApplication.screens()):
            size = screen.geometry().size()
            action = menu.addAction(
                display_name(index, (size.width(), size.height()), screen is primary)
            )
            action.setCheckable(True)
            action.setChecked(index == current and self._overlay.isVisible())
            action.triggered.connect(lambda _=False, s=screen: self._move_overlay_to(s))

    def _move_overlay_to(self, screen: QScreen) -> None:
        self._overlay.move_to_screen(screen)
        self._database.set_setting(SETTING_OVERLAY_GEOMETRY, self._overlay.geometry_string())

    def _restore_main_geometry(self) -> None:
        saved = self._database.get_setting(SETTING_MAIN_WINDOW_GEOMETRY, "")
        if saved:
            self.restoreGeometry(QByteArray.fromBase64(saved.encode("ascii")))
        self._keep_windows_on_screen()

    def _keep_windows_on_screen(self) -> None:
        """After a display is unplugged, pull our windows back onto one that exists."""
        rects = available_screen_rects()
        fitted = fit_to_screens(self.frameGeometry(), rects)
        if fitted.topLeft() != self.frameGeometry().topLeft():
            self.move(fitted.topLeft())
        self._overlay.keep_on_screen()
        self._timer_window.keep_on_screen()
        self._mini.keep_on_screen()

    def _on_screen_removed(self, _screen: QScreen) -> None:
        # Let Qt finish re-laying out the remaining displays first.
        QTimer.singleShot(500, self._keep_windows_on_screen)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Minimize to tray if configured; otherwise clean up and exit."""
        if self._closed:  # e.g. Quit from the tray while already closing
            super().closeEvent(event)
            return
        minimize = (
            self._database.get_setting(SETTING_MINIMIZE_TO_TRAY, "false") == "true"
        )
        if minimize and not self._quitting and self._tray is not None:
            event.ignore()
            self.hide()
            self._tray.showMessage(
                APP_BRAND,
                "Still running in the tray — hotkeys stay active. Right-click to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )
            return

        if self._pages.currentIndex() == _PAGE_SETTINGS and not self._leave_settings():
            event.ignore()  # Cancel on "Save your changes to Settings?"
            self._quitting = False
            return
        if not self._confirm_close():
            event.ignore()
            self._quitting = False
            return
        self._database.set_setting(SETTING_LAST_PAGE, str(self._pages.currentIndex()))
        self._write_progress_autosave()  # covers quitting without the question too
        self._end_speedrun()
        self._remember_window_places()
        self._place_save.stop()
        self._database.set_setting(SETTING_MINI_GEOMETRY, self._mini.geometry_string())
        self._database.set_setting(
            SETTING_MAIN_WINDOW_GEOMETRY, bytes(self.saveGeometry().toBase64()).decode("ascii")
        )
        self._session_manager.end_current_session()
        self._hotkey_manager.stop()
        self._gamepad_manager.stop()
        self._phone_remote.stop()
        self._stream.stop()
        self._autosave_timer.stop()
        self._problems.close()
        self._progress_timer.stop()
        self._progress_soon.stop()
        self._home_refresh.stop()  # it reads the database being closed
        self._recovery_timer.stop()
        self._game_launch_timer.stop()  # it reads the database being closed
        self._page_timer.stop()
        self._death_watcher.stop()
        self._log_watcher.stop()
        self._save_watcher.stop()
        self._overlay.close()
        self._timer_window.close()
        self._mini.close()
        if self._tray is not None:
            self._tray.hide()
        self._database.close()
        self._closed = True
        logger.info("Application closed cleanly")
        super().closeEvent(event)
