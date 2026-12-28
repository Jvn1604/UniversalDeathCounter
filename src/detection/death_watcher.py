"""
Background death watcher.

Runs a daemon thread that waits for the configured game to start, then
captures its window a few times per second and feeds each frame to a
:class:`~src.detection.matchers.Matcher`. Results reach the UI through Qt
signals, which Qt queues onto the main thread automatically (the same
pattern as :mod:`src.hotkeys.hotkey_manager` and the update checker).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal

from src.detection.dxgi_capture import FallbackCapture
from src.detection.game_window import (
    desktop_clip,
    detection_available,
    display_rect,
    find_main_window,
    find_process_ids,
    grab_into,
    grab_rect,
    is_foreground,
    is_not_responding,
    open_screen_capture,
    window_client_rect,
)
from src.detection.matchers import Region, pixel_boxes
from src.detection.obs_client import ObsClient, ObsError
from src.detection.screen_watch import (
    IDLE_POLL_SECONDS,
    MINIMIZED,
    NOT_RESPONDING,
    NOT_RUNNING,
    OBS_ERROR,
    RECENT_FRAME_INTERVAL,
    STARTING,
    ScreenWatch,
    WatchConfig,
)
from src.utils.logger import get_logger
from src.utils.platform_info import IS_WINDOWS

if TYPE_CHECKING:
    import numpy as np

try:
    import mss
    import mss.exception
except ImportError:  # pragma: no cover - environment dependent
    mss = None

logger = get_logger(__name__)

# Windows refuses screen captures for a moment on the lock screen, an admin
# (UAC) prompt or a display change ("BitBlt failed"). Detection then waits
# this long and starts capturing again instead of stopping for good.
_CAPTURE_RETRY_SECONDS: float = 2.0


def _is_capture_error(exc: BaseException) -> bool:
    """A failed screen grab (passing), not a bug in the detection code."""
    if mss is not None and isinstance(exc, mss.exception.ScreenShotError):
        return True
    return isinstance(exc, OSError)


_WINDOW_LOOKUP_INTERVAL: float = 3.0
# Between full captures only the parts the matchers read are captured; a
# full frame still comes this often (recent frames, the black-capture hint).
_FULL_FRAME_INTERVAL: float = 1.0
# Once a death screen is taught, a full frame (a 1440p one costs ~40 ms) is
# only needed for the recent frames and the black-capture hint: half as often.
_FULL_FRAME_INTERVAL_MATCHING: float = 2.0


# Recent frames kept for "missed a death?" captures: one per second, at most
# this many, downscaled to about this height to bound memory (~12 MB). A 1080p
# frame halves to 540 tall; 1440p and 4K keep about that detail (games size their
# text and bars by the screen's height), and a 720p window stays whole.
RECENT_FRAME_COUNT: int = 8
_RECENT_FRAME_HEIGHT: int = 540


def needed_regions(config: WatchConfig, aspect: float | None = None) -> list[Region] | None:
    """
    What the matchers read on a frame of this shape (width / height), or None when
    every frame must be captured whole.
    """
    if config.watch_activity:
        return None  # loading screens are judged on the whole frame
    matchers = [m for m in (config.matcher, config.victory_matcher) if m is not None]
    if not matchers:
        return None
    return [region for matcher in matchers for region in matcher.regions(aspect)]


class DeathWatcher(QObject):
    """
    Watches the configured game's window for death screens.

    Signals:
        death_detected: Emitted with the game id when a death screen appears.
        status_changed: Emitted with a short human-readable status line.
        activity_changed: Emitted with (game id, ``ACTIVITY_*``) when what the
            game is doing changes; only with ``WatchConfig.watch_activity``.
        boss_defeated: Emitted with the game id when a saved victory screen
            (a boss-kill banner) appears.
    """

    death_detected = Signal(int)
    # How alike the screen is to the saved death screen right now (0-1), twice
    # a second at most: the Detection page shows it next to the threshold.
    score_changed = Signal(float)
    status_changed = Signal(str)
    activity_changed = Signal(int, str)
    boss_defeated = Signal(int)

    def __init__(self, cooldown_seconds: float = 8.0, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._config: WatchConfig | None = None
        self._config_version = 0
        self._cooldown_seconds = cooldown_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_status = ""
        self._recent_frames: deque[tuple[float, np.ndarray]] = deque(maxlen=RECENT_FRAME_COUNT)
        self._obs: ObsClient | None = None  # worker thread only

    def recent_frames(self) -> list[tuple[float, np.ndarray]]:
        """``(time.monotonic() timestamp, RGB frame)`` pairs, oldest first."""
        with self._lock:
            return list(self._recent_frames)

    # ----------------------------------------------------------------
    # Control (main thread)
    # ----------------------------------------------------------------
    def start(self) -> None:
        """Start the background thread (idles until :meth:`configure` is called)."""
        if self._thread is not None or not detection_available():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="DeathWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the background thread and wait briefly for it to exit."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    @property
    def config(self) -> WatchConfig | None:
        """What it watches now (None: nothing)."""
        with self._lock:
            return self._config

    def configure(self, config: WatchConfig | None, cooldown_seconds: float | None = None) -> None:
        """Replace what is being watched; ``None`` pauses detection."""
        with self._lock:
            self._config = config
            self._config_version += 1
            if cooldown_seconds is not None:
                self._cooldown_seconds = cooldown_seconds
        # The main window may have overwritten the status label; make the
        # worker re-announce its status even if it is unchanged.
        self._last_status = ""
        if config is None:
            self._set_status("Auto-detect off")

    # ----------------------------------------------------------------
    # Worker thread
    # ----------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        if text != self._last_status:
            self._last_status = text
            self.status_changed.emit(text)

    def _run(self) -> None:
        failures = 0
        try:
            while not self._stop_event.is_set():
                started = time.monotonic()
                try:
                    with open_screen_capture() as sct:
                        capture = FallbackCapture(sct) if IS_WINDOWS else sct
                        try:
                            self._watch_loop(capture)
                        finally:
                            if IS_WINDOWS:
                                capture.close()
                    return  # stopped
                except Exception as exc:  # noqa: BLE001 - sorted out below
                    if not _is_capture_error(exc):
                        raise
                    if time.monotonic() - started > 60:
                        failures = 0  # it worked for a while: a new hiccup
                    failures += 1
                    if failures <= 3 or failures % 100 == 0:
                        logger.warning(
                            "Screen capture failed (%s); trying again in %.0f s",
                            exc, _CAPTURE_RETRY_SECONDS,
                        )
                    self._set_status(
                        "Screen capture blocked for a moment (lock screen, admin prompt "
                        "or display change): trying again…"
                    )
                    self._stop_event.wait(_CAPTURE_RETRY_SECONDS)
        except Exception:  # noqa: BLE001 - detection must never crash the app
            logger.exception("Death watcher stopped unexpectedly")
            self._set_status("Auto-detect stopped (error, see log)")
        finally:
            if self._obs is not None:
                self._obs.close()

    def _obs_client(self, config: WatchConfig) -> ObsClient:
        if self._obs is None:
            self._obs = ObsClient(config.obs_host, config.obs_port, config.obs_password)
        return self._obs

    def _watch_loop(self, sct: mss.base.MSSBase) -> None:
        """Find the game, capture, and let a :class:`ScreenWatch` decide; act on what it says."""
        seen_version = -1
        watch: ScreenWatch | None = None
        hwnd: int | None = None
        next_lookup = next_recent = next_full = 0.0
        regions: list[Region] | None = None
        canvas: np.ndarray | None = None  # full-size frame that region captures fill in
        boxes: list[tuple[int, int, int, int]] = []

        while not self._stop_event.is_set():
            with self._lock:
                config, version = self._config, self._config_version
                if version != seen_version:
                    self._recent_frames.clear()  # frames of another game
                    watch = ScreenWatch(config, self._cooldown_seconds) if config else None
            if version != seen_version:
                seen_version = version
                regions = needed_regions(config) if config is not None else None
                if self._obs is not None:  # settings may have changed: reconnect when needed
                    self._obs.close()
                    self._obs = None
                canvas, hwnd, next_lookup, next_recent, next_full = None, None, 0.0, 0.0, 0.0
                if isinstance(sct, FallbackCapture):
                    sct.reset()  # another game: start with the normal capture again
            if config is None or watch is None:
                self._stop_event.wait(IDLE_POLL_SECONDS)
                continue

            now = time.monotonic()
            frame: np.ndarray | None = None
            look = None
            whole = True
            if config.obs_source:
                hwnd = None
                try:
                    frame = self._obs_client(config).screenshot(config.obs_source)
                except ObsError as exc:
                    look = watch.missing(OBS_ERROR, now, str(exc))
            else:
                if config.screen_display:  # no .exe: the whole display, nothing to wait for
                    rect = display_rect(sct, config.screen_display)
                    hwnd = None
                else:
                    if hwnd is None or now >= next_lookup:
                        hwnd = find_main_window(
                            find_process_ids(config.exe_path), config.window_title
                        )
                        next_lookup = now + _WINDOW_LOOKUP_INTERVAL
                    rect = None
                    if hwnd is None:
                        running = bool(find_process_ids(config.exe_path))
                        look = watch.missing(STARTING if running else NOT_RUNNING, now)
                    elif is_not_responding(hwnd):
                        look = watch.missing(NOT_RESPONDING, now)
                    elif (rect := window_client_rect(hwnd)) is None:
                        hwnd = None
                        look = watch.missing(MINIMIZED, now)
                if look is None:
                    now = time.monotonic()
                    on_screen = desktop_clip(sct, rect) == rect
                    whole = regions is None or not on_screen or now >= next_full
                    if whole:
                        frame = grab_rect(sct, rect)
                        next_full = now + (
                            _FULL_FRAME_INTERVAL if config.matcher is None
                            else _FULL_FRAME_INTERVAL_MATCHING
                        )
                    else:
                        height, width = rect[3], rect[2]
                        if canvas is None or canvas.shape[:2] != (height, width):
                            import numpy as np  # only once a game is watched

                            canvas = np.zeros((height, width, 4), dtype=np.uint8)  # BGRA
                            boxes = pixel_boxes(needed_regions(config, width / height) or regions,
                                                width, height)
                        for box in boxes:
                            grab_into(sct, (rect[0], rect[1]), box, canvas)
                        frame = canvas[..., 2::-1]  # RGB view, no copy

            if frame is not None:
                if whole and now >= next_recent:
                    next_recent = now + RECENT_FRAME_INTERVAL
                    step = max(1, round(frame.shape[0] / _RECENT_FRAME_HEIGHT))
                    with self._lock:
                        self._recent_frames.append((now, frame[::step, ::step].copy()))
                needs_focus = config.watch_activity or config.only_in_front
                foreground = hwnd is None or not needs_focus or is_foreground(hwnd)
                look = watch.seen(frame, now, whole=whole, foreground=foreground)
                frame = None  # a whole frame is ~15 MB at 1440p: don't hold it while waiting
                if (
                    look.try_other_capture
                    and not config.obs_source
                    and isinstance(sct, FallbackCapture)
                    and not sct.duplicating
                    and sct.use_duplication()
                ):
                    watch.capture_switched()
                    next_full = 0.0
                    continue  # look again right away

            self._set_status(look.status)
            if look.activity is not None:
                self.activity_changed.emit(config.game_id, look.activity)
            if look.score is not None:
                self.score_changed.emit(look.score)
            if look.near_miss is not None:
                logger.info("Near miss in %s: death screen score reached %.2f, needs %.2f",
                            watch.name, look.near_miss, config.match_threshold)
            if look.death:
                logger.info("Death screen detected in %s", watch.name)
                self.death_detected.emit(config.game_id)
            if look.victory:
                logger.info("Boss victory screen detected in %s", watch.name)
                self.boss_defeated.emit(config.game_id)
            self._stop_event.wait(look.wait)
