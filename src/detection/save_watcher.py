"""
Keeps the game's own death count (from its save file) up to date.

Checks the save's timestamp every couple of seconds (cheap). When the game
has written it, the save is read on a worker thread and either taught to the
:class:`~src.detection.save_deaths.SaveLearner` (until the count is found)
or read at the learned spot. Results reach the UI through Qt signals.

A rise while the app watches counts as deaths, like a detected one, where the
save's count is known for sure (Black Myth: Wukong, which has no death screen)
or the player chose to count from a learned one.
"""

from __future__ import annotations

import json
import os
import threading
import time
import zlib

from PySide6.QtCore import QObject, QTimer, Signal

from src.core.settings import SAVE_DEATHS, Settings
from src.database.database import Database
from src.detection.save_deaths import (
    DEATHS_TO_LEARN,
    SaveLearner,
    SaveLocation,
    SaveReadError,
    has_known_count,
    read_known_save,
    read_save,
)
from src.detection.wukong_save import WukongSave
from src.utils.logger import get_logger

logger = get_logger(__name__)

_POLL_MS = 2000
# While learning, the save is compared only at checkpoints: this long after
# the app counted a death, when the save holds it whichever came first (games
# save the moment you die, a little before the death screen is spotted or F9
# pressed). Comparing at every write threw out the very field that counts
# deaths, because it went up while the app hadn't counted yet.
_SETTLE_SECONDS = 10.0
# Counted deaths without finding the count: the save probably doesn't keep one.
_GIVE_UP_DEATHS = 6
# The game saves after every death, so more new ones than this at once is another
# character's save (or an old one put back), not deaths that just happened.
_MAX_NEW_DEATHS = 10
# A learned count not found in this many reads in a row is lost (one read can catch the
# game halfway through writing).
_LOST_READS = 3
# Unlocking a shrine can raise the game's number without a death. A real death is
# saved as you respawn, long before you can reach a new shrine; so a rise saved with
# a new shrine, or this soon after one (dying and respawning takes longer), isn't one.
_SHRINE_SECONDS = 10.0


def load_config(text: str) -> dict:
    """
    A game's save-count settings: path, location, cycle_only, cycle_base, last,
    counts (deaths count from a learned save), offered (that was offered once).
    """
    try:
        config = json.loads(text) if text else {}
    except ValueError:
        config = {}
    return config if isinstance(config, dict) else {}


class SaveCount:
    """
    One game's save-file count as stored: which save, the count last read
    from it, where in the file the count sits, and the NG+ cycle choice.

    Reads the database fresh on every call, and each change writes only the
    fields it's about, so the watcher's reading and the player's cycle choice
    never overwrite each other.
    """

    def __init__(self, database: Database, game_id: int) -> None:
        self._db = database
        self.game_id = game_id

    @property
    def config(self) -> dict:
        return load_config(Settings(self._db).get(SAVE_DEATHS, self.game_id))

    def _write(self, config: dict) -> None:
        Settings(self._db).set(
            SAVE_DEATHS, json.dumps(config) if config.get("path") else "", self.game_id)

    @property
    def path(self) -> str:
        path = self.config.get("path")
        return path if isinstance(path, str) else ""

    @property
    def counts_deaths(self) -> bool:
        """Whether deaths are counted from this save (instead of from the screen)."""
        config = self.config
        return has_known_count(self.path) or bool(config.get("path") and config.get("counts"))

    @property
    def can_count(self) -> bool:
        """Whether the learned count is sure enough to count deaths from, if the player wants."""
        location = SaveLocation.from_json(self.config.get("location") or "")
        return location is not None and location.only and self.last is not None

    def set_counting(self, on: bool) -> None:
        """Count deaths from this learned save, or only show its number."""
        config = self.config
        config["counts"] = on and self.can_count
        self._write(config)

    def offer_counting(self) -> bool:
        """True the first time a save can count: the moment to offer it, once."""
        config = self.config
        if config.get("offered") or not self.can_count:
            return False
        config["offered"] = True
        self._write(config)
        return True

    def lose(self) -> None:
        """The count isn't where it was learned any more: stop counting from it."""
        config = self.config
        config["location"], config["counts"] = None, False
        self._write(config)

    @property
    def last(self) -> int | None:
        """The count last read from the save (None until it's found)."""
        last = self.config.get("last")
        return last if isinstance(last, int) else None

    @property
    def cycle_only(self) -> bool:
        return bool(self.config.get("cycle_only"))

    @property
    def cycle_base(self) -> int | None:
        base = self.config.get("cycle_base")
        return base if isinstance(base, int) else None

    @property
    def shown(self) -> int | None:
        """The count to show: the save's total, or this cycle's if chosen."""
        last, base = self.last, self.cycle_base
        if last is None:
            return None
        return max(0, last - base) if self.cycle_only and base is not None else last

    @property
    def caption(self) -> str:
        """The big number's caption when it shows this count."""
        return "IN-GAME DEATHS THIS CYCLE" if self.cycle_only else "IN-GAME DEATHS (SAVE FILE)"

    def set_path(self, path: str) -> bool:
        """Read this save from now on ("" stops); False if it was already so."""
        if path == self.path:
            return False
        self._write({"path": path} if path else {})  # a new file is learned afresh
        return True

    def set_cycle_only(self, on: bool) -> None:
        config = self.config
        config["cycle_only"] = on
        if on and self.cycle_base is None:
            config["cycle_base"] = self.last or 0
        self._write(config)

    def start_cycle(self) -> int:
        """A new cycle (NG+) starts now: count from here. Returns the base."""
        config = self.config
        config["cycle_base"] = self.last or 0
        config["cycle_only"] = True
        self._write(config)
        return config["cycle_base"]

    def store_reading(self, last: int, location: str | None) -> None:
        """What the watcher read: the count and where it sits. Nothing else changes."""
        config = self.config
        if not config.get("path"):
            return  # stopped while the save was being read
        config["last"], config["location"] = last, location
        self._write(config)


class SaveWatcher(QObject):
    """
    Watches one game's save file.

    Signals:
        count_changed: (game id): a new count was read and stored in its SaveCount.
        deaths_found: (game id, how many): new deaths to count (SaveCount.counts_deaths).
        learned: (game id): where the count sits was just found.
        count_lost: (game id): deaths were counted from it, and it can't be found any more.
        status_changed: What it's doing, for the Detection page.
    """

    count_changed = Signal(int)
    deaths_found = Signal(int, int)
    learned = Signal(int)
    count_lost = Signal(int)
    status_changed = Signal(str)
    _loaded = Signal(int, object, str, int)  # token, contents, error text, deaths at read

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._count: SaveCount | None = None
        self._config: dict = {}
        self._location: SaveLocation | None = None
        self._learner = SaveLearner()
        self._deaths = 0
        self._counting = False  # new deaths in the save are counted
        self._seen: tuple[int, frozenset[bytes]] | None = None  # deaths and shrines, last read
        self._by_hand = 0  # +1s (minus -1s) the save hasn't caught up with yet
        self._misses = 0  # reads in a row that didn't find the learned count
        self._shrine_at = float("-inf")  # when a new shrine was last seen
        self._last_death = 0.0
        self._checkpoint: int | None = None  # the app's count when the learner last looked
        self._learning_since: int | None = None  # the app's count when learning began
        self._scrambled = False  # the save looks compressed or encrypted
        self._stamp: tuple[int, int] | None = None
        self._pending = False
        self._reading = False
        self._token = 0
        self.status = ""
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._loaded.connect(self._on_loaded)

    # ---------------------------------------------------------------- setup
    def set_game(self, count: SaveCount | None, deaths: int) -> None:
        """Watch the save ``count`` names, storing what's read there (no path: stop)."""
        self._token += 1  # results of an earlier read are for another game/file
        # Handed in each time: after a profile switch it can't write to the old profile.
        self._count = count
        self._config = count.config if count is not None else {}
        self._location = SaveLocation.from_json(self._config.get("location") or "")
        self._learner.reset()
        self._counting = count is not None and count.counts_deaths
        self._seen, self._shrine_at = None, float("-inf")
        self._by_hand = self._misses = 0
        self._deaths, self._last_death, self._checkpoint = deaths, 0.0, None
        self._learning_since, self._scrambled = None, False
        self._stamp, self._pending, self._reading = None, True, False
        if count is None or not self._config.get("path"):
            self._timer.stop()
            self._set_status("")
            return
        self._set_status("Reading the save…")
        self._timer.start()
        self._poll()

    def stop(self) -> None:
        self._timer.stop()
        self._token += 1

    def note_deaths(self, deaths: int) -> None:
        """The app's count for the game (deaths counted, minus ones taken off)."""
        if deaths > self._deaths:
            self._last_death = time.monotonic()
        if abs(deaths - self._deaths) == 1:  # more at once: Set Exact Count, not deaths
            self._by_hand += deaths - self._deaths
        self._deaths = deaths

    @property
    def learning(self) -> bool:
        path = self._config.get("path")
        return self._location is None and bool(path) and not has_known_count(path)

    # ---------------------------------------------------------------- polling
    def _poll(self) -> None:
        path = self._config.get("path")
        if not path or self._reading:
            return
        try:
            info = os.stat(path)
        except OSError:
            self._set_status(f"Save file not found: {path}")
            return
        stamp = (info.st_mtime_ns, info.st_size)
        if stamp != self._stamp:
            self._stamp, self._pending = stamp, True
        # Learning: a death the app counted is a checkpoint, even if the game
        # wrote the save before it was counted (no write after it to notice).
        checkpoint_due = self.learning and self._deaths != self._checkpoint
        known = has_known_count(path)
        if not (self._pending or checkpoint_due) or (
            self.learning and time.monotonic() - self._last_death < _SETTLE_SECONDS
        ):
            return
        self._pending, self._reading = False, True
        token, deaths = self._token, self._deaths

        def work() -> None:
            contents, error = None, ""
            try:
                contents = read_known_save(path) if known else read_save(path)
            except SaveReadError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - never crash the app over a save
                logger.exception("Reading the save failed")
                error = f"Couldn't read the save: {exc}"
            self._loaded.emit(token, contents, error, deaths)

        threading.Thread(target=work, name="save-reader", daemon=True).start()

    def _on_loaded(self, token: int, contents: object, error: str, deaths: int) -> None:
        if token != self._token:
            return
        self._reading = False
        if error:
            self._set_status(error)
            return
        if isinstance(contents, WukongSave):
            self._store(contents.deaths)
            self._count_new(contents.deaths, contents.shrines)
            return
        if self._location is not None:
            value = self._location.read(contents, sure=self._counting)
            if value is not None:
                self._misses = 0
                self._store(value)
                if self._counting:
                    self._count_new(value)
                return
            self._misses += 1
            if self._misses < _LOST_READS:
                self._pending = True
                return
            logger.info("Lost the death count in the save; learning it again")
            if self._counting and self._count is not None:
                self._counting = False
                self._count.lose()
                self.count_lost.emit(self._count.game_id)
            self._location = None
            self._config["location"] = None
            self._learner.reset()
            self._checkpoint = None
        if self._learning_since is None:
            self._learning_since = deaths
            self._scrambled = _looks_scrambled(contents)
        if self._checkpoint is not None and deaths == self._checkpoint:
            self._show_learning()  # an autosave between deaths: nothing to learn from
            return
        self._checkpoint = deaths
        location = self._learner.observe(contents, deaths)
        if location is None:
            self._show_learning()
            return
        value = self._learner.finish(contents)
        self._location = location
        self._config["location"] = None  # stored by _store, with the count
        if value is not None:
            self._store(value)
            if self._count is not None:
                self.learned.emit(self._count.game_id)

    def _count_new(self, saved: int, shrines: frozenset[bytes] = frozenset()) -> None:
        """Count the deaths the save gained since it was last read, minus those added by hand."""
        seen, self._seen = self._seen, (saved, shrines)
        if seen is None or self._count is None:
            return  # the first look: deaths from before the app watched aren't new
        now = time.monotonic()
        if shrines - seen[1]:
            self._shrine_at = now
        rise = saved - seen[0]
        if rise <= 0:
            return
        at_shrine = now - self._shrine_at < _SHRINE_SECONDS
        logger.info("The save's death count went from %d to %d%s", seen[0], saved,
                    " with a new shrine: not a death" if at_shrine else "")
        if at_shrine or rise > _MAX_NEW_DEATHS:
            return
        new = rise - max(0, self._by_hand)
        # Added by hand but not in the save yet (it was written for another reason):
        # still owed, or that death would count again once it's saved.
        owed = max(0, self._by_hand - rise)
        if new > 0:
            self.deaths_found.emit(self._count.game_id, new)
        self._by_hand = owed  # what was just emitted came back through note_deaths

    def _show_learning(self) -> None:
        tried = self._deaths - (self._learning_since or 0)
        if tried >= _GIVE_UP_DEATHS and self._learner.candidate_count > 1:
            self._set_status(
                "Several numbers in this save go up each time you die. It keeps learning "
                "until only the death count is left; keep counting as usual."
            )
            return
        if tried >= _GIVE_UP_DEATHS:
            self._set_status(
                f"No death count found in this save after {tried} deaths. This game "
                "probably doesn't keep one in its save"
                + (", or the save is compressed or encrypted." if self._scrambled else ".")
                + " It keeps trying; Stop turns it off."
            )
            return
        if self._scrambled:
            self._set_status(
                "This save is compressed or encrypted in a way the app can't open "
                "(standard compression is unpacked; a game's own encryption or "
                "compression like Oodle isn't). It still tries as you die; auto-detect "
                "works for any game."
            )
            return
        left = max(0, DEATHS_TO_LEARN - self._learner.deaths_seen)
        self._set_status(
            "Learning the game's count: each time you die, let auto-detect count it or "
            "press +1 (F9). "
            + (f"{left} more death{'s' if left != 1 else ''} to go." if left
               else "Almost there: one or two more deaths.")
        )

    def _store(self, value: int) -> None:
        name = os.path.basename(self._config.get("path", ""))
        self._set_status(f"Reading the game's own count from {name}: {value:,} deaths.")
        location = self._location.to_json() if self._location is not None else None
        if value != self._config.get("last") or location != self._config.get("location"):
            self._config["last"] = value
            self._config["location"] = location  # its surroundings may have moved
            if self._count is not None:
                self._count.store_reading(value, location)
                self.count_changed.emit(self._count.game_id)

    def _set_status(self, text: str) -> None:
        if text != self.status:
            self.status = text
            self.status_changed.emit(text)


def _looks_scrambled(contents: object) -> bool:
    """
    No part of the save is readable: all still compressed or encrypted (data
    like that doesn't compress any further). Standard compression has been
    unpacked by then (see :func:`~src.detection.save_deaths.read_save`).
    """
    if isinstance(contents, str) or not contents:
        return False

    def scrambled(part: bytes) -> bool:
        sample = part[:262_144]
        return len(sample) > 4096 and len(zlib.compress(sample, 1)) > 0.95 * len(sample)

    return all(scrambled(part) for part in contents)
