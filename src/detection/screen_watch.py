"""
Screen watch: what one watch config's screen watching decides, look by look.

The screen watcher's thread finds the game, captures frames and waits; on every
look it tells a :class:`ScreenWatch` what it saw and when, and acts on the
answer (a :class:`Look`): a death, a boss victory, the score, a near miss, what
the game is doing, the status line, a request to try another capture, and how
long to wait. All the rules live here, so tests step through them with fake
times and frames, without a thread or Qt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.detection.game_window import file_name, is_black
from src.detection.matchers import DeathDebouncer, Matcher, NearMissLog, is_loading_frame
from src.utils.constants import (  # what the game is doing (see constants.py)
    ACTIVITY_BACKGROUND,
    ACTIVITY_CLOSED,
    ACTIVITY_LOADING,
    ACTIVITY_NOT_RESPONDING,
    ACTIVITY_PAUSE_SCREEN,
    ACTIVITY_PLAYING,
    ACTIVITY_WAITING,
)

if TYPE_CHECKING:
    import numpy as np

FRAMES_PER_SECOND: float = 5.0
# Nothing has matched for this long: look half as often (any match: full speed
# again at once, so a death still needs its frames in a row, at most a look later).
CALM_AFTER_SECONDS: float = 2.0
CALM_SLOWDOWN: float = 2.0
IDLE_POLL_SECONDS: float = 1.0
PROCESS_POLL_SECONDS: float = 2.0
# Without a death screen to match, frames are only kept for Capture Screen: this often.
RECENT_FRAME_INTERVAL: float = 1.0
# ~5 s of solid black frames triggers the "use borderless" hint.
BLACK_SECONDS: float = 5.0
# Black this long: ask for another capture (on Windows, Desktop Duplication,
# which also sees exclusive-fullscreen games the normal capture shows as black).
DUPLICATION_AFTER_SECONDS: float = 1.0
# Consecutive frames needed before a loading / pause screen counts.
LOADING_FRAMES: int = 3
PAUSE_SCREEN_FRAMES: int = 2
# Solid black for longer than this is a capture problem, not a load.
MAX_BLACK_LOADING_SECONDS: float = 30.0
SCORE_INTERVAL: float = 0.5  # the score goes to the Detection page twice a second at most
CLOSE_MARGIN: float = 0.10  # a death screen this far below its threshold nearly matched

@dataclass(slots=True, frozen=True)
class WatchConfig:
    """
    What to watch: which game (by id), its executable, and how to match.

    ``matcher`` may be None for a game with no death screen saved yet; the
    window is then only captured into the recent-frames buffer, so the
    player can pick their first death screen from it, and ``setup_hint``
    is shown as the status. ``required_frames`` is how many consecutive
    matching frames make a death.
    """

    game_id: int
    exe_path: str
    matcher: Matcher | None
    # Speedrun auto-pause: report what the game is doing (activity_changed),
    # optionally recognizing saved pause / loading screens.
    watch_activity: bool = False
    pause_matcher: Matcher | None = None
    # Boss kills: saved victory screens, watched while a boss is selected.
    victory_matcher: Matcher | None = None
    required_frames: int = 3
    setup_hint: str = "after you die, click Capture Screen (Detection page) to teach it"
    # Console players: watch the window of ``exe_path`` whose title contains
    # this (PS Remote Play, a capture card viewer, an OBS projector).
    window_title: str = ""
    # Console players with a capture card: read this OBS source instead of
    # a window (exe_path is then unused).
    obs_source: str = ""
    obs_host: str = ""
    obs_port: int = 0
    obs_password: str = ""
    # No .exe (it isn't found, a launcher, an emulator, cloud gaming): watch
    # this whole display instead of the game's window. 0 = use the window.
    screen_display: int = 0
    # Death screens only: near misses are judged against this threshold. 0 = don't.
    match_threshold: float = 0.0
    # Health bars: no death checks while another window is in front of the
    # game (it covers the bar, which then reads as empty).
    only_in_front: bool = False


# Why a look found no frame (see :meth:`ScreenWatch.missing`).
NOT_RUNNING = "not running"  # no window, and the game's process isn't running
STARTING = "starting"  # no window, but the process is running
NOT_RESPONDING = "not responding"
MINIMIZED = "minimized"
OBS_ERROR = "obs error"  # the detail is the reason, shown as the status


@dataclass(slots=True)
class Look:
    """What one look decided."""

    status: str
    wait: float  # seconds before the next look
    death: bool = False
    victory: bool = False
    # How alike the death screen was (0-1), the best since last shown, when it's time to show.
    score: float | None = None
    near_miss: float | None = None  # the best score of a death screen that never matched
    activity: str | None = None  # ``ACTIVITY_*``, only when it changed
    try_other_capture: bool = False  # the picture has stayed black: capture it another way


class ScreenWatch:
    """
    The decisions of watching one :class:`WatchConfig`: a new one per config.

    Call :meth:`seen` with each captured frame, or :meth:`missing` when a look
    found none, with the time (``time.monotonic()``); when the thread switched
    to another capture after ``try_other_capture``, call :meth:`capture_switched`.
    """

    def __init__(self, config: WatchConfig, cooldown_seconds: float) -> None:
        self._config = config
        self.name = (  # how the game is named in statuses and the log
            config.obs_source
            or config.window_title
            or (f"Display {config.screen_display}" if config.screen_display else "")
            or file_name(config.exe_path or "")  # a Windows path splits on any OS
        )
        self._deaths = DeathDebouncer(config.required_frames, cooldown_seconds)
        # A victory banner shows for a few seconds; count it once.
        self._victories = DeathDebouncer(required_frames=3, cooldown_seconds=20.0)
        self._near_miss = (
            NearMissLog(config.match_threshold) if config.match_threshold > 0 else None
        )
        self._ever_seen = False
        self._black_since: float | None = None
        self._loading_frames = self._pause_frames = 0
        self._next_score = self._best_score = 0.0
        self._activity = ""
        self._busy_until: float | None = None  # full speed until then

    def missing(self, why: str, now: float, detail: str = "") -> Look:
        """A look that found no frame, and why (``NOT_RUNNING``, ``STARTING``, …)."""
        if why == OBS_ERROR:
            return Look(detail, PROCESS_POLL_SECONDS)
        if why in (NOT_RUNNING, STARTING):
            if not self._ever_seen:
                activity = ACTIVITY_WAITING
            else:
                activity = ACTIVITY_LOADING if why == STARTING else ACTIVITY_CLOSED  # quit/crashed
            return Look(f"Waiting for {self.name} to start…", PROCESS_POLL_SECONDS,
                        activity=self._changed(activity))
        self._ever_seen = True  # its window is there, just not usable now
        if why == NOT_RESPONDING:
            return Look(f"{self.name} is not responding", IDLE_POLL_SECONDS,
                        activity=self._changed(ACTIVITY_NOT_RESPONDING))
        return Look(f"{self.name} is minimized", IDLE_POLL_SECONDS,
                    activity=self._changed(ACTIVITY_BACKGROUND))

    def capture_switched(self) -> None:
        """The thread captures another way now: judge its picture afresh."""
        self._black_since = None

    def seen(self, frame: np.ndarray, now: float, *, whole: bool = True,
             foreground: bool = True) -> Look:
        """
        A captured RGB frame: ``whole``, or only the areas the matchers read (the
        rest is left over from earlier); ``foreground``: the game has the focus.
        """
        config = self._config
        self._ever_seen = True
        if whole:  # only a whole frame tells whether the picture is black
            if not is_black(frame):
                self._black_since = None
            elif self._black_since is None:
                self._black_since = now
        black_for = now - self._black_since if self._black_since is not None else 0.0
        look = Look(self._status(black_for), 1.0 / FRAMES_PER_SECOND,
                    try_other_capture=whole and black_for >= DUPLICATION_AFTER_SECONDS)

        if config.watch_activity:
            loading = is_loading_frame(frame) and black_for < MAX_BLACK_LOADING_SECONDS
            self._loading_frames = self._loading_frames + 1 if loading else 0
            paused = config.pause_matcher is not None and config.pause_matcher.match(frame)[0]
            self._pause_frames = self._pause_frames + 1 if paused else 0
            if self._pause_frames >= PAUSE_SCREEN_FRAMES:
                look.activity = self._changed(ACTIVITY_PAUSE_SCREEN)
            elif self._loading_frames >= LOADING_FRAMES:
                look.activity = self._changed(ACTIVITY_LOADING)
            elif not foreground:
                look.activity = self._changed(ACTIVITY_BACKGROUND)
            elif not loading and not paused:
                look.activity = self._changed(ACTIVITY_PLAYING)

        if config.matcher is not None:
            if config.only_in_front and not foreground:
                matched, score = False, 0.0
            else:
                matched, score = config.matcher.match(frame)
            self._best_score = max(self._best_score, score)
            if now >= self._next_score:
                self._next_score = now + SCORE_INTERVAL
                look.score, self._best_score = self._best_score, 0.0
            if self._near_miss is not None:
                look.near_miss = self._near_miss.update(matched, score)
            needed = config.match_threshold  # 0: the score isn't a likeness (health, Souls)
            look.death = self._deaths.update(
                matched, now, close=needed > 0 and score >= needed - CLOSE_MARGIN)
        else:
            matched = False
        if config.victory_matcher is not None:
            victory_seen = config.victory_matcher.match(frame)[0]
            look.victory = self._victories.update(victory_seen, now)
            matched = matched or victory_seen
        if config.matcher is None and config.victory_matcher is None and not config.watch_activity:
            look.wait = RECENT_FRAME_INTERVAL  # nothing to match: frames for Capture Screen only
            return look
        if matched or self._busy_until is None:
            self._busy_until = now + CALM_AFTER_SECONDS
        if now >= self._busy_until and not config.watch_activity:  # loads are timed: stay quick
            look.wait *= CALM_SLOWDOWN
        return look

    def _status(self, black_for: float) -> str:
        if black_for >= BLACK_SECONDS and self._config.obs_source:
            return f"{self.name} is black in OBS: is the console on and the card showing it?"
        if black_for >= BLACK_SECONDS:
            return (f"Capture of {self.name} is black. Switch the game to borderless/windowed, "
                    "or read it from OBS (Console page).")
        if self._config.matcher is None:
            return f"Watching {self.name}: {self._config.setup_hint}"
        return f"Watching {self.name} for deaths"

    def _changed(self, activity: str) -> str | None:
        """``activity`` if the speedrun is told what the game does and it changed, else None."""
        if not self._config.watch_activity or activity == self._activity:
            return None
        self._activity = activity
        return activity
