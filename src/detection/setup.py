"""
The detection setup of one game: how its deaths are noticed.

A game's setup is its detection method (a death screen, the Souls preset, the
health bar, a log file, or off), what to watch (the game's window, a whole
display, a console window or an OBS source), its options, and its saved
screens (death, boss victory). :class:`DetectionSetup` reads
and changes all of that, and turns it into what the watchers need
(:meth:`DetectionSetup.watch`), so no window has to know how it's stored.

It reads the database fresh on every call: the setup is a handful of small
rows, and a copy could go stale when another window changes it.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.settings import Settings
from src.database.database import SCREEN_DEATH, SCREEN_VICTORY, Database
from src.detection.game_window import capture_game_frame, detection_available
from src.detection.log_watcher import LogWatchConfig, compile_death_pattern
from src.detection.matchers import (
    OPTION_MATCH_THRESHOLD,
    DeathTemplate,
    HealthBar,
    HealthBarMatcher,
    build_matcher,
    build_screen_matcher,
    match_threshold,
)
from src.detection.obs_client import DEFAULT_HOST as OBS_DEFAULT_HOST
from src.detection.obs_client import DEFAULT_PORT as OBS_DEFAULT_PORT
from src.detection.obs_client import ObsClient
from src.detection.save_watcher import SaveCount
from src.detection.screen_watch import WatchConfig
from src.detection.status import AUTO_DETECT_OFF, FAILED, OFF, WAITING, WATCHING, Status
from src.utils.constants import (
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_OFF,
    DETECTION_MODE_SOULS,
    DETECTION_MODE_TEMPLATE,
    OPTION_OBS_SOURCE,
    OPTION_SCREEN_DISPLAY,
    OPTION_WINDOW_TITLE,
    SETTING_BOSS_DETECTION,
    SETTING_DETECTION_COOLDOWN,
    SETTING_HOTKEY_CALIBRATE,
    SETTING_OBS_HOST,
    SETTING_OBS_PASSWORD,
    SETTING_OBS_PORT,
)

HEALTH_COOLDOWN_SECONDS: float = 4.0

# How the player knows they died: the choices of the add-game guide and of
# Detection → No Death Screen?.
DEATH_SCREEN, DEATH_HEALTH, DEATH_LOG, DEATH_SAVE, DEATH_KEYS = (
    "screen", "health", "log", "save", "keys",
)

# A setup's readiness: it can count deaths by itself, or the first thing it still needs.
READY, NEEDS_METHOD, NEEDS_SOURCE, NEEDS_DEATH_SCREEN, NEEDS_HEALTH_BAR, NEEDS_LOG = (
    "ready", "method", "source", "death screen", "health bar", "log",
)

if TYPE_CHECKING:
    import numpy as np


def obs_settings(database: Database) -> tuple[str, int, str]:
    """OBS's ``(host, port, password)``: app-wide, the same for every game."""
    settings = Settings(database)
    try:
        port = int(settings.get(SETTING_OBS_PORT) or OBS_DEFAULT_PORT)
    except ValueError:
        port = OBS_DEFAULT_PORT
    host = settings.get(SETTING_OBS_HOST).strip() or OBS_DEFAULT_HOST
    return host, port, settings.get(SETTING_OBS_PASSWORD)


@dataclass(frozen=True)
class Watch:
    """What the watchers get for a game, and why nothing is watched (if so)."""

    screen: WatchConfig | None = None
    log: LogWatchConfig | None = None
    status: Status | None = None  # None: the watchers report their own live status
    cooldown: float = 8.0
    ask_capture_permission: bool = False  # macOS asks once for Screen Recording


def _announces[Write: Callable[..., Any]](write: Write) -> Write:
    """
    A public write: once it is stored, the database's listeners hear the game
    changed. Writes made inside it announce with it, once; a write that returns
    False changed nothing and stays quiet.
    """

    @functools.wraps(write)
    def announcing(self: DetectionSetup, *args: Any, **kwargs: Any) -> Any:
        self._writing += 1
        try:
            result = write(self, *args, **kwargs)
        finally:
            self._writing -= 1
        if not self._writing and result is not False:
            self._db.detection_changed(self.game_id)
        return result

    return announcing  # type: ignore[return-value]


class DetectionSetup:
    """The detection setup of one game, read from and written to ``database``."""

    def __init__(self, database: Database, game_id: int) -> None:
        self._db = database
        self.game_id = game_id
        self._writing = 0  # public writes in progress (see _announces)

    # ---------------------------------------------------------------- reading
    def _row(self):
        return self._db.get_game_detection(self.game_id)

    @property
    def exists(self) -> bool:
        """Whether the game has a setup at all (a new game has none)."""
        return self._row() is not None

    @property
    def mode(self) -> str:
        row = self._row()
        return row["mode"] if row is not None else DETECTION_MODE_OFF

    @property
    def exe_path(self) -> str | None:
        row = self._row()
        return (row["exe_path"] or None) if row is not None else None

    @property
    def options(self) -> dict[str, Any]:
        return self._db.get_detection_options(self.game_id)

    @property
    def window_title(self) -> str:
        """Console games: the title of the window to watch ("" = the game's own window)."""
        title = self.options.get(OPTION_WINDOW_TITLE, "")
        return title if isinstance(title, str) else ""

    @property
    def screen_display(self) -> int:
        """Games watched without their .exe: the display to watch (0 = the game's window)."""
        display = self.options.get(OPTION_SCREEN_DISPLAY, 0)
        return display if isinstance(display, int) and not isinstance(display, bool) \
            and display > 0 else 0

    @property
    def obs_source(self) -> str:
        """Console games with a capture card: the OBS source to read ("" = none)."""
        source = self.options.get(OPTION_OBS_SOURCE, "")
        return source if isinstance(source, str) else ""

    @property
    def has_source(self) -> bool:
        """Whether it knows what to watch: the .exe, a display or an OBS source."""
        return bool(self.exe_path or self.screen_display or self.obs_source)

    @property
    def threshold(self) -> float:
        """How alike a saved screen must be to count (0-1)."""
        return match_threshold(self.options)

    def screens(self, kind: str = SCREEN_DEATH) -> list[tuple[str, bytes]]:
        """The saved screens of a kind, as ``(region, picture)`` pairs."""
        rows = self._db.get_death_templates(self.game_id, kind)
        return [(row["region"], bytes(row["template"])) for row in rows]

    def screen_count(self, kind: str = SCREEN_DEATH) -> int:
        return len(self._db.get_death_templates(self.game_id, kind))

    @property
    def counts_from_save(self) -> bool:
        """Whether the game's save gives its deaths, so the screen isn't watched for them."""
        return SaveCount(self._db, self.game_id).counts_deaths

    @property
    def death_method(self) -> str:
        """How deaths count now, as the death-method choices name it."""
        if self.counts_from_save:
            return DEATH_SAVE
        mode = self.mode
        if mode == DETECTION_MODE_HEALTH:
            return DEATH_HEALTH
        if mode == DETECTION_MODE_LOG:
            return DEATH_LOG
        if SaveCount(self._db, self.game_id).path:
            return DEATH_SAVE
        return DEATH_KEYS if mode == DETECTION_MODE_OFF else DEATH_SCREEN

    @property
    def readiness(self) -> str:
        """
        READY when the chosen method has all it needs, else the first thing missing.
        Not whether it's working right now (paused, no capture here, game closed).
        """
        if self.counts_from_save:
            return READY
        mode = self.mode
        if mode == DETECTION_MODE_OFF:
            return NEEDS_METHOD
        if mode == DETECTION_MODE_LOG:
            return READY if self._log_config()[0] is not None else NEEDS_LOG
        if not self.has_source:
            return NEEDS_SOURCE
        if mode == DETECTION_MODE_TEMPLATE and not self.screen_count():
            return NEEDS_DEATH_SCREEN
        if mode == DETECTION_MODE_HEALTH and HealthBar.from_options(self.options) is None:
            return NEEDS_HEALTH_BAR
        return READY

    # ---------------------------------------------------------------- writing
    @_announces
    def set(self, exe_path: str | None, mode: str) -> None:
        """Set what program to follow (None: none) and the detection method."""
        self._db.set_game_detection(self.game_id, exe_path or None, mode)

    @_announces
    def set_mode(self, mode: str) -> None:
        self.set(self.exe_path, mode)

    @_announces
    def set_options(self, **options: Any) -> None:
        """Change some options (None removes one); the others stay."""
        self._db.update_detection_options(self.game_id, **options)

    def _screen_mode(self) -> str:
        """The method once something on screen is watched: a death screen if it was off."""
        mode = self.mode
        return DETECTION_MODE_TEMPLATE if mode in (DETECTION_MODE_OFF, DETECTION_MODE_LOG) else mode

    @_announces
    def set_exe(self, exe_path: str) -> None:
        """Follow the game's .exe; detection turns on if it was off."""
        mode = self.mode
        self.set(exe_path, DETECTION_MODE_TEMPLATE if mode == DETECTION_MODE_OFF else mode)

    @_announces
    def add_game_exe(self, exe_path: str, souls_preset: bool) -> None:
        """A game just added from its .exe: the Souls preset, or learn its death screen."""
        self.set(exe_path, DETECTION_MODE_SOULS if souls_preset else DETECTION_MODE_TEMPLATE)

    @_announces
    def watch_display(self, display: int) -> None:
        """Watch a whole display instead of the game's window (detection on if it was off)."""
        self.set_options(**{OPTION_SCREEN_DISPLAY: display})
        self.set(self.exe_path, self._screen_mode())

    @_announces
    def watch_game_window(self) -> None:
        """Back to the game's own window (a display is no longer watched)."""
        self.set_options(**{OPTION_SCREEN_DISPLAY: None})

    @_announces
    def watch_console_window(self, exe_path: str, title: str) -> None:
        """A console game: watch another program's window (Remote Play, a capture viewer)."""
        self.set(exe_path, self._screen_mode())
        self.set_options(**{OPTION_WINDOW_TITLE: title, OPTION_OBS_SOURCE: None})

    @_announces
    def watch_obs(self, source: str) -> None:
        """A console game with a capture card: read an OBS source."""
        self.set(None, self._screen_mode())
        self.set_options(**{OPTION_OBS_SOURCE: source, OPTION_WINDOW_TITLE: None})

    @_announces
    def stop_console(self) -> None:
        """Stop watching a console window or OBS source."""
        self.set(None, self.mode)
        self.set_options(**{OPTION_WINDOW_TITLE: None, OPTION_OBS_SOURCE: None})

    @_announces
    def set_threshold(self, value: float) -> bool:
        """How alike a screen must be to count; False if it didn't change."""
        if not self.exists or abs(self.threshold - value) < 0.005:
            return False
        self.set_options(**{OPTION_MATCH_THRESHOLD: value})
        return True

    @_announces
    def teach(self, template: DeathTemplate, kind: str = SCREEN_DEATH) -> None:
        """
        Save one more screen of a kind (death, boss victory). A death
        screen means "count from this": detection turns on if it was off.
        """
        self._db.add_death_template(self.game_id, template.region_json(),
                                    template.patch_bytes(), kind)
        if kind == SCREEN_DEATH and self.mode == DETECTION_MODE_OFF:
            self.set_mode(DETECTION_MODE_TEMPLATE)

    @_announces
    def mark_health_bar(self, bar: HealthBar) -> None:
        """Where the health bar is and its full colour, marked by the player."""
        self.set_options(**bar.to_options())

    @_announces
    def add_stored_screen(self, region: str, picture: bytes, kind: str = SCREEN_DEATH) -> None:
        """Save a screen already in its stored form (a ready-made setup)."""
        self._db.add_death_template(self.game_id, region, picture, kind)

    @_announces
    def clear_screens(self, kind: str = SCREEN_DEATH) -> None:
        self._db.clear_death_templates(self.game_id, kind)

    @_announces
    def apply_method(self, method: str) -> None:
        """Set the game up for how its deaths show (one of the DEATH_* choices)."""
        mode = {DEATH_HEALTH: DETECTION_MODE_HEALTH, DEATH_LOG: DETECTION_MODE_LOG,
                DEATH_KEYS: DETECTION_MODE_OFF}.get(method)
        if mode is None and self.mode == DETECTION_MODE_OFF:
            mode = DETECTION_MODE_TEMPLATE  # back to watching for a death screen
        if mode is not None:
            self.set_mode(mode)
        save = SaveCount(self._db, self.game_id)
        if method != DEATH_SAVE and save.path:
            save.set_counting(False)  # a learned save only shows its number again

    # ---------------------------------------------------------------- building
    def obs_settings(self) -> tuple[str, int, str]:
        return obs_settings(self._db)

    def capture_frame(self) -> np.ndarray | None:
        """
        One picture of what it watches, to teach a screen from: the OBS source,
        the display, or the game's window (else the display under the mouse).
        None if screen capture can't run here.

        Raises:
            ObsError: OBS couldn't give the picture.
        """
        if not detection_available():
            return None
        if self.obs_source:
            client = ObsClient(*self.obs_settings())
            try:
                return client.screenshot(self.obs_source)
            finally:
                client.close()
        return capture_game_frame(self.exe_path, self.window_title, self.screen_display)

    def cooldown(self) -> float:
        """Seconds between two counted deaths, as the player set it."""
        return float(Settings(self._db).get(SETTING_DETECTION_COOLDOWN))

    def watch(self, *, paused: bool = False, can_capture: bool = True,
              boss_id: int | None = None) -> Watch:
        """
        What the screen and log watchers should do for this game.

        Args:
            paused: The player paused auto-detect.
            can_capture: Screen capture works on this PC.
            boss_id: The selected boss: its victory screen is watched for.
        """
        mode = self.mode
        exe_path = self.exe_path
        screen: WatchConfig | None = None
        log: LogWatchConfig | None = None
        status: Status | None = None
        ask_permission = False
        readiness = self.readiness
        if readiness == NEEDS_METHOD:
            status = AUTO_DETECT_OFF
        elif paused:
            status = Status(WAITING, "Auto-detect paused")
        elif self.counts_from_save:  # nothing else counts too: a death would count twice
            status = Status(WATCHING, "Watching the game's save file")
        elif mode == DETECTION_MODE_LOG:
            log, status = self._log_config()
        elif not can_capture:
            status = Status(FAILED, "Auto-detect can't run here")
        elif readiness == NEEDS_SOURCE:
            status = AUTO_DETECT_OFF
        else:
            screen = self._screen_config(mode, exe_path)
            ask_permission = bool(exe_path or self.screen_display)
        victory = self._victory_matcher(boss_id, paused, can_capture)
        if victory is not None:
            if screen is None:
                screen = WatchConfig(game_id=self.game_id, exe_path=exe_path, matcher=None,
                                     setup_hint="watching for the boss victory screen")
            screen = dataclasses.replace(screen, victory_matcher=victory)
        if screen is not None:
            host, port, password = self.obs_settings()
            screen = dataclasses.replace(
                screen, window_title=self.window_title, screen_display=self.screen_display,
                obs_source=self.obs_source, obs_host=host, obs_port=port, obs_password=password,
            )
        cooldown = self.cooldown()
        if mode == DETECTION_MODE_HEALTH and not self.screens():
            # Between two deaths the bar has to fill up again, so a quick retry is a
            # new death. (With a death screen saved too, one death could count twice.)
            cooldown = min(cooldown, HEALTH_COOLDOWN_SECONDS)
        return Watch(screen, log, status, cooldown, ask_permission)

    def _screen_config(self, mode: str, exe_path: str | None) -> WatchConfig:
        # A None matcher still watches the window, buffering recent frames so
        # the player can pick their first death screen with Capture Screen.
        matcher = build_matcher(mode, self.screens(), self.options)
        if mode != DETECTION_MODE_HEALTH:
            # Souls mode's own check scores red, not likeness: no near misses there.
            threshold = self.threshold if mode == DETECTION_MODE_TEMPLATE else 0.0
            return WatchConfig(game_id=self.game_id, exe_path=exe_path, matcher=matcher,
                               match_threshold=threshold)
        hotkey = Settings(self._db).get(SETTING_HOTKEY_CALIBRATE).upper()
        return WatchConfig(
            game_id=self.game_id, exe_path=exe_path, matcher=matcher,
            required_frames=HealthBarMatcher.REQUIRED_FRAMES, only_in_front=True,
            setup_hint=f"at full health, press {hotkey} to mark your health bar",
        )

    def _log_config(self) -> tuple[LogWatchConfig | None, Status | None]:
        """The log watcher's config, or ``(None, status)`` explaining what's missing."""
        options = self.options
        log_path = str(options.get("log_path") or "")
        if not log_path:
            return None, Status(
                OFF, "Log detection: choose the game's log file in Set Up Detection.")
        try:
            pattern = compile_death_pattern(str(options.get("log_pattern") or ""))
        except ValueError:
            return None, Status(OFF, "Log detection: type the death text in Set Up Detection.")
        return LogWatchConfig(game_id=self.game_id, log_path=log_path, pattern=pattern), None

    def _victory_matcher(self, boss_id: int | None, paused: bool, can_capture: bool):
        """The saved victory screens to watch for, while an undefeated boss is selected."""
        if (
            boss_id is None
            or not self.has_source  # a display or an OBS source shows the banner too
            or paused
            or not can_capture
            or not Settings(self._db).get(SETTING_BOSS_DETECTION)
        ):
            return None
        boss = self._db.get_boss(boss_id)
        if boss is None or boss["defeated"]:
            return None
        return build_screen_matcher(self.screens(SCREEN_VICTORY))

