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
from datetime import datetime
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
from src.detection.moments import BY_HAND, COUNTED, NEAR_MISS, Moment, jpeg
from src.detection.obs_client import ObsClient, ObsError
from src.detection.screen_watch import (
    IDLE_POLL_SECONDS,
    MINIMIZED,
    NOT_RESPONDING,
    NOT_RUNNING,
    OBS_ERROR,
    RECENT_FRAME_INTERVAL,
    ScreenWatch,
    WatchConfig,
)
from src.detection.status import AUTO_DETECT_OFF, FAILED, Status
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
_MIN_WAIT: float = 0.05  # between looks, however slow they are: the game needs the PC too
# A scene that keeps coming close to the death screen isn't pictured again for this long.
_NEAR_MISS_PICTURE_SECONDS: float = 5.0
# A death added by hand happened at most this long ago, as far as its picture goes.
_BY_HAND_SECONDS: float = 30.0
_RECENT_FRAME_HEIGHT: int = 540


def needed_regions(config: WatchConfig, aspect: float | None = None) -> list[Region] | None:
    """
    What the matchers read on a frame of this shape (width / height), or None when
    every frame must be captured whole.
    """
    matchers = [m for m in (config.matcher, config.victory_matcher) if m is not None]
    if not matchers:
        return None
    return [region for matcher in matchers for region in matcher.regions(aspect)]


class DeathWatcher(QObject):
    """
    Watches the configured game's window for death screens.

    Signals:
        death_detected: Emitted with the game id when a death screen appears.
        status_changed: Emitted with what it is doing now (a Status).
        moment_kept: Emitted with a Moment: the picture behind a counted death, a near
            miss, or a death added by hand (after its own signal, if any).
        boss_defeated: Emitted with the game id when a saved victory screen
            (a boss-kill banner) appears.
    """

    death_detected = Signal(int)
    # How alike the screen is to the saved death screen right now (0-1), twice
    # a second at most: the Detection page shows it next to the threshold.
    score_changed = Signal(float)
    status_changed = Signal(object)
    boss_defeated = Signal(int)
    moment_kept = Signal(object)

    def __init__(self, cooldown_seconds: float = 8.0, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._config: WatchConfig | None = None
        self._config_version = 0
        self._cooldown_seconds = cooldown_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_status: Status | None = None
        self._recent_frames: deque[tuple[float, np.ndarray]] = deque(maxlen=RECENT_FRAME_COUNT)
        self._obs: ObsClient | None = None  # worker thread only
        self._last_counted = float("-inf")  # worker thread only: when a death last counted
        self._by_hand = threading.Event()  # a death was added by hand: keep its picture

    def recent_frames(self) -> list[tuple[float, np.ndarray]]:
        """``(time.monotonic() timestamp, RGB frame)`` pairs, oldest first."""
        with self._lock:
            return list(self._recent_frames)

    def keep_by_hand(self) -> None:
        """The player just added a death: keep the picture auto-detect probably missed."""
        config = self.config
        if config is not None and config.matcher is not None:
            self._by_hand.set()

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
        self._last_status = None
        if config is None:
            self._set_status(AUTO_DETECT_OFF)

    # ----------------------------------------------------------------
    # Worker thread
    # ----------------------------------------------------------------
    def _set_status(self, status: Status) -> None:
        if status != self._last_status:
            self._last_status = status
            self.status_changed.emit(status)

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
                    self._set_status(Status(
                        FAILED,
                        "Screen capture blocked for a moment (lock screen, admin prompt "
                        "or display change): trying again…",
                    ))
                    self._stop_event.wait(_CAPTURE_RETRY_SECONDS)
        except Exception:  # noqa: BLE001 - detection must never crash the app
            logger.exception("Death watcher stopped unexpectedly")
            self._set_status(Status(FAILED, "Auto-detect stopped (error, see log)"))
        finally:
            if self._obs is not None:
                self._obs.close()

    def _keep(self, config: WatchConfig, kind: str, picture: bytes, score: float = 0.0) -> None:
        if picture:
            self.moment_kept.emit(Moment(config.game_id, kind, datetime.now(), picture, score,
                                         config.match_threshold))

    def _keep_by_hand(self, config: WatchConfig) -> None:
        """The recent frame most like the death screen (the newest, where nothing is compared)."""
        since = time.monotonic() - _BY_HAND_SECONDS  # a minimized game's frames are older
        recent = [(at, frame) for at, frame in self.recent_frames() if at >= since]
        if not recent:
            return
        # A death counted among these frames isn't the one that was missed.
        counted = self._last_counted >= recent[0][0]
        score, best = 0.0, recent[-1][1]
        if config.match_threshold > 0 and config.matcher is not None:
            for _at, frame in recent:
                matched, alike = config.matcher.match(frame)
                if alike >= score and not (matched and counted):
                    score, best = alike, frame
        self._keep(config, BY_HAND, jpeg(best), score)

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
        closest = b""  # the picture of a near miss, until it ends
        next_near = 0.0

        def picture(frame: np.ndarray, whole: bool) -> bytes:
            """The screen now. A failed capture mustn't restart the watching: it'd count again."""
            try:
                return jpeg(frame if whole else grab_rect(sct, rect))
            except Exception as exc:  # noqa: BLE001 - only a picture for a report
                logger.debug("No picture of this moment: %s", exc)
                return b""

        while not self._stop_event.is_set():
            with self._lock:
                config, version = self._config, self._config_version
                if version != seen_version:
                    self._recent_frames.clear()  # frames of another game
                    watch = ScreenWatch(config, self._cooldown_seconds) if config else None
            if version != seen_version:
                seen_version = version
                closest = b""
                self._by_hand.clear()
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

            began = now = time.monotonic()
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
                        look = watch.missing(NOT_RUNNING, now)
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
                foreground = hwnd is None or not config.only_in_front or is_foreground(hwnd)
                look = watch.seen(frame, now, whole=whole, foreground=foreground)
                if look.death:  # first: nothing after it can lose the death
                    logger.info("Death screen detected in %s", watch.name)
                    self.death_detected.emit(config.game_id)
                    self._last_counted = now
                    self._keep(config, COUNTED, picture(frame, whole), look.likeness)
                elif look.closer and now >= next_near:
                    closest = picture(frame, whole)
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
            if look.score is not None:
                self.score_changed.emit(look.score)
            if look.near_miss is not None:
                logger.info("Near miss in %s: death screen score reached %.2f, needs %.2f",
                            watch.name, look.near_miss, config.match_threshold)
                if closest:
                    self._keep(config, NEAR_MISS, closest, look.near_miss)
                    closest, next_near = b"", now + _NEAR_MISS_PICTURE_SECONDS
            if self._by_hand.is_set():
                self._by_hand.clear()
                try:
                    self._keep_by_hand(config)
                except Exception as exc:  # noqa: BLE001 - only a picture for a report
                    logger.debug("No picture of the death added by hand: %s", exc)
            if look.victory:
                logger.info("Boss victory screen detected in %s", watch.name)
                self.boss_defeated.emit(config.game_id)
            # The look's own time is part of the wait: a slow capture (OBS) looks as often.
            took = time.monotonic() - began
            self._stop_event.wait(max(look.wait - took, _MIN_WAIT))
