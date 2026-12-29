"""
Check Detection: why a death wasn't counted, in plain words.

:class:`ScoreHistory` remembers how alike the screen was to the saved death screen
over the last minutes, and when deaths were counted. :func:`check` turns that and the
game's setup into one :class:`Finding`: what's wrong, and what to do about it.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from src.detection.moments import Moments
from src.detection.setup import (
    NEEDS_DEATH_SCREEN,
    NEEDS_HEALTH_BAR,
    NEEDS_LOG,
    NEEDS_METHOD,
    NEEDS_SOURCE,
    DetectionSetup,
)
from src.detection.status import FAILED, WATCHING, Status
from src.utils.constants import (
    DETECTION_MODE_HEALTH,
    DETECTION_MODE_LOG,
    DETECTION_MODE_TEMPLATE,
)

KEEP_SECONDS: float = 600.0
# A screen this far below the threshold resembled the death screen (as in the log).
NEAR_MARGIN: float = 0.20
# Lowering the slider this far is still reasonable advice; further, teach it again.
LOWER_MARGIN: float = 0.10
LOWEST_THRESHOLD: float = 0.60  # the slider's end
# More near misses than this aren't deaths: ordinary scenes look alike too.
FEW_NEAR_MISSES: int = 3
# A death counts within this long of the screen's shown scores (they come twice a second).
_COUNT_LAG: float = 2.0

# What the finding's button does.
ACTION_SETUP = "setup"
ACTION_CAPTURE = "capture"
ACTION_RESUME = "resume"


@dataclass(slots=True, frozen=True)
class Finding:
    """What the check found: ``good`` when nothing needs doing."""

    title: str
    text: str
    action: str = ""  # ``ACTION_*``, or "" for none
    lower_to: float | None = None  # a threshold that would have counted it
    good: bool = False


@dataclass(slots=True)
class _Peak:
    """The screen resembled the death screen from ``start`` to ``end``."""

    start: float
    end: float
    best: float
    counted: bool = False


class ScoreHistory:
    """The scores and counted deaths of the last minutes, for one setup of one game."""

    def __init__(self) -> None:
        self.scores: deque[tuple[float, float]] = deque()
        self.deaths: deque[float] = deque()
        self.moments = Moments()  # the pictures behind the last decisions
        self._setup: object = None

    def follow(self, setup: object) -> None:
        """Start over when the setup (anything comparable) isn't the one seen so far."""
        if setup != self._setup:
            self._setup = setup
            self.scores.clear()
            self.deaths.clear()
            self.moments.clear()  # judged by another setup: a report couldn't show why

    def add(self, score: float, now: float) -> None:
        self.scores.append((now, score))
        while self.scores[0][0] < now - KEEP_SECONDS:
            self.scores.popleft()

    def count(self, now: float) -> None:
        """A death was counted from the screen."""
        self.deaths.append(now)
        while self.deaths[0] < now - KEEP_SECONDS:
            self.deaths.popleft()

    def peaks(self, needed: float) -> list[_Peak]:
        """Each time the screen resembled the death screen, oldest first."""
        peaks: list[_Peak] = []
        inside = False
        for at, score in self.scores:
            if score < needed - NEAR_MARGIN:
                inside = False
            elif inside:
                peaks[-1].end = at
                peaks[-1].best = max(peaks[-1].best, score)
            else:
                peaks.append(_Peak(at, at, score))
                inside = True
        for peak in peaks:
            peak.counted = any(
                peak.start - _COUNT_LAG <= death <= peak.end + _COUNT_LAG for death in self.deaths)
        return peaks


def check(setup: DetectionSetup | None, history: ScoreHistory, status: Status,
          *, paused: bool = False, can_capture: bool = True) -> Finding:
    """What keeps deaths from counting; ``status`` is what auto-detect does now."""
    if setup is None:
        return Finding("No game selected", "Pick or add a game on the Death Counter page first.")
    mode = setup.mode
    readiness = setup.readiness
    if readiness == NEEDS_METHOD:
        return Finding("Auto-detect is off for this game",
                       "Pick the detection method in Set Up Detection.", ACTION_SETUP)
    if paused:
        return Finding("Auto-detect is paused", "Nothing counts until you resume it.",
                       ACTION_RESUME)
    if setup.counts_from_save:
        return Finding(
            "Deaths are read from the game's save file",
            "The screen isn't used. A death counts when the game next saves, usually as you "
            "come back to life. If none do, look at In-game death count on the Detection "
            "page: is it the save of the character you're playing?", good=True)
    if readiness == NEEDS_LOG:
        return Finding("The game's log file isn't set up yet",
                       "Choose the log file, and the text the game writes in it when you die, "
                       "in Set Up Detection.", ACTION_SETUP)
    if mode == DETECTION_MODE_LOG:
        return Finding("Deaths are read from the game's log file",
                       f"The screen isn't used. Its status now: {status.text}", ACTION_SETUP)
    if not can_capture:
        return Finding("The screen can't be read here",
                       "Use another way to count: No Death Screen? on the Detection page.")
    if readiness == NEEDS_SOURCE:
        return Finding("It doesn't know which game to watch",
                       "Pick the game's .exe, or choose A whole display, on the Detection page.",
                       ACTION_SETUP)
    if readiness == NEEDS_DEATH_SCREEN:
        return Finding("It hasn't learned your death screen yet",
                       "Die once, then pick the death screen with Capture Screen.",
                       ACTION_CAPTURE)
    if readiness == NEEDS_HEALTH_BAR:
        return Finding("Your health bar isn't marked yet",
                       "Mark it at full health in Set Up Detection.", ACTION_SETUP)
    if status.kind != WATCHING and (not history.scores or status.kind == FAILED):
        return Finding("The game's screen isn't being read", status.text, ACTION_SETUP)
    if mode == DETECTION_MODE_HEALTH:
        return Finding(
            "Your health bar is being watched",
            "A death counts when the bar runs out, not when a menu hides it. If deaths are "
            "missed, mark the bar again at full health, with the box close around it.",
            ACTION_SETUP, good=True)
    if mode != DETECTION_MODE_TEMPLATE:
        return Finding(
            "It's watching for red death text",
            "If your deaths aren't counted, teach it your own death screen: die once, then "
            "use Capture Screen.", ACTION_CAPTURE, good=True)
    return _judge(setup.threshold, history)


def _judge(needed: float, history: ScoreHistory) -> Finding:
    """What the scores of a taught death screen say."""
    if not history.scores:
        return Finding("Nothing to judge yet",
                       "It's ready. Die once in the game, then check again.", good=True)
    peaks = history.peaks(needed)
    last_counted = max((i for i, peak in enumerate(peaks) if peak.counted), default=-1)
    missed = peaks[last_counted + 1:]  # since the last death that counted
    if not missed:
        if history.deaths:
            return Finding("It's working", "The last death was counted, and nothing since then "
                           "looked like a missed one.", good=True)
        best = _percent(max(score for _at, score in history.scores))
        return Finding(
            "Nothing looked like your death screen",
            f"The closest was {best}%, and it counts at {_percent(needed)}%. If you did die, "
            "the saved screen is too different: right after your next death, teach it again "
            "with a box drawn tightly around the death text.", ACTION_CAPTURE)
    peak = max(missed, key=lambda peak: peak.best)
    best = _percent(peak.best)
    if peak.best >= needed:
        return Finding(
            "A death screen was seen too briefly",
            f"It reached {best}% (needed: {_percent(needed)}%), but not for long enough to "
            "count. If that was a death, teach that screen too, right after the next one: pick "
            "the moment its text is clearest.", ACTION_CAPTURE)
    lower = round(max(peak.best - 0.02, LOWEST_THRESHOLD), 2)
    can_lower = peak.best >= needed - LOWER_MARGIN and len(missed) <= FEW_NEAR_MISSES \
        and lower < peak.best
    return Finding(
        "A death screen was almost recognized",
        f"The closest was {best}%, and it counts at {_percent(needed)}%. If that was a death, "
        "teach that screen too, right after the next one"
        + (f", or let it count from {_percent(lower)}% (a lookalike screen could then count)."
           if can_lower else "."),
        ACTION_CAPTURE, lower_to=lower if can_lower else None)


def _percent(score: float) -> int:
    return int(score * 100 + 1e-6)  # down, so 79.6% never reads as the 80% it needed
