"""
Adding a game, step by step.

1. Which game: picked from the open windows (easiest, and the only way for
   Microsoft Store / Game Pass games, whose folder is locked), its .exe, or
   an emulator / cloud / console stream (the app watches the whole display).
2. How a death shows: a death screen (the app learns it on the next death),
   or, for games without one, the health bar, the game's log file, the death
   count in its save file, or just a key / controller button.

The dialogs only collect the answers; the main window does the work with its
existing flows. :class:`DeathMethodDialog` asks step 2 alone for a game that
is already added (Detection page → No Death Screen?).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.detection.game_window import WindowInfo, exe_display_name, list_windows
from src.detection.setup import (  # noqa: F401 - the guide's choices, re-exported
    DEATH_HEALTH,
    DEATH_KEYS,
    DEATH_LOG,
    DEATH_SAVE,
    DEATH_SCREEN,
)
from src.ui import icons
from src.ui.widgets import drawable
from src.utils.platform_info import program_file_filter

SOURCE_EXE, SOURCE_STORE, SOURCE_DISPLAY = "exe", "store", "display"

def _choice(icon: str, title: str, text: str, checkable: bool = False) -> QPushButton:
    """A big button: what it is in bold, and when to pick it underneath."""
    button = QPushButton()
    button.setMinimumHeight(64)
    button.setCheckable(checkable)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAccessibleName(f"{title}. {text}")
    row = QHBoxLayout(button)
    row.setContentsMargins(14, 8, 14, 8)
    row.setSpacing(12)
    picture = QLabel()
    picture.setPixmap(icons.pixmap(icon, icons.color(icons.NORMAL), 22))
    lines = QVBoxLayout()
    lines.setSpacing(1)
    heading = QLabel(title)
    heading.setStyleSheet("font-weight: 700; background: transparent;")
    detail = QLabel(text)
    detail.setObjectName("Muted")
    detail.setWordWrap(True)
    detail.setStyleSheet("background: transparent;")
    lines.addWidget(heading)
    lines.addWidget(detail)
    row.addWidget(picture)
    row.addLayout(lines, 1)
    for label in (picture, heading, detail):  # clicks go to the button
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return button


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    return label


def _title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("PageTitle")
    label.setWordWrap(True)
    return label


# ---------------------------------------------------------------- running games
class RunningGameList(QWidget):
    """
    A game picked from the open windows, in a list that refreshes by itself,
    so starting the game now just works.
    """

    def __init__(self, windows: Callable[[], list[WindowInfo]] = list_windows,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._windows = windows
        self._shown: list[WindowInfo] | None = None  # None: not listed yet
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        steps = QLabel(
            "<ol style='margin-left:-20px'>"
            "<li><b>Start the game</b>, then come back here (Alt+Tab).</li>"
            "<li><b>Click it in the list below</b>. It shows up by itself.</li></ol>"
        )
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(steps)
        self.list = QListWidget()
        self.list.setMinimumHeight(150)
        self.list.setAccessibleName("Open windows")
        layout.addWidget(self.list, 1)
        self.status = _muted("")
        layout.addWidget(self.status)
        self._timer = QTimer(self)
        self._timer.setInterval(2000)  # cheap: one window walk every 2 s, only while shown
        self._timer.timeout.connect(self.refresh)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.refresh()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        windows = self._windows()
        if self._shown is not None and [(w.title, w.exe_path) for w in windows] == [
                (w.title, w.exe_path) for w in self._shown]:
            return  # unchanged: keep the player's selection
        chosen = self.selected()
        self._shown = windows
        self.list.clear()
        for window in windows:
            item = QListWidgetItem(drawable(window.label))
            item.setToolTip(drawable(window.exe_path))
            self.list.addItem(item)
            if chosen is not None and (window.title, window.exe_path) == (chosen.title,
                                                                         chosen.exe_path):
                self.list.setCurrentItem(item)
        self.status.setText(
            "Waiting for your game: start it now and it appears here." if not windows
            else "Not in the list? Make sure the game is open and not minimized."
        )

    def selected(self) -> WindowInfo | None:
        # The selected row, not the current one: a list that gets the keyboard focus
        # makes its first row current, and nobody picked that window.
        rows = [index.row() for index in self.list.selectedIndexes()]
        shown = self._shown or []
        return shown[rows[0]] if rows and rows[0] < len(shown) else None


class RunningGameDialog(QDialog):
    """Pick a running game's window (``window``), or watch the display (``use_display``)."""

    def __init__(self, windows: Callable[[], list[WindowInfo]] = list_windows,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pick a Running Game")
        self.setMinimumWidth(560)
        self.window: WindowInfo | None = None
        self.use_display = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        self.games = RunningGameList(windows, self)
        layout.addWidget(self.games, 1)
        display = QPushButton(" Can't Find It? Watch the Whole Display")
        display.setObjectName("GhostButton")
        icons.set_icon(display, "monitor", size=16)
        display.clicked.connect(self._on_display)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.use_btn = QPushButton(" Use This Game")
        self.use_btn.setObjectName("AccentButton")
        icons.set_icon(self.use_btn, "check", icons.ACCENT, size=16)
        self.use_btn.setEnabled(False)
        self.use_btn.setDefault(True)
        self.use_btn.clicked.connect(self._on_use)
        self.games.list.itemSelectionChanged.connect(
            lambda: self.use_btn.setEnabled(self.games.selected() is not None))
        self.games.list.itemDoubleClicked.connect(lambda _item: self._on_use())
        buttons = QHBoxLayout()
        buttons.addWidget(display)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.use_btn)
        layout.addLayout(buttons)

    def _on_use(self) -> None:
        self.window = self.games.selected()
        if self.window is not None:
            self.accept()

    def _on_display(self) -> None:
        self.use_display = True
        self.accept()


# ---------------------------------------------------------------- how a death shows
class DeathMethodPicker(QWidget):
    """Step 2: how the app knows you died. ``method()`` is one of the DEATH_* values."""

    def __init__(self, increment_key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._group = QButtonGroup(self)
        choices = (
            (DEATH_SCREEN, "skull", "It shows a death screen (recommended)",
             "\"YOU DIED\", \"Game Over\"… The app learns it on your next death, "
             "then counts by itself."),
            (DEATH_HEALTH, "heart", "My health bar runs out",
             "For games without a death screen. You show the app your health bar once."),
            (DEATH_KEYS, "keyboard", "I'll press a key",
             f"Press {increment_key} (or your controller button) for each death. Works "
             "with any game."),
            (DEATH_LOG, "scroll-text", "The game writes a log file",
             "Some games (e.g. Minecraft) write each death to a text file the app can read."),
            (DEATH_SAVE, "save", "The game counts deaths itself",
             "Experimental: read the death total the game keeps in its save file."),
        )
        self._buttons: dict[str, QPushButton] = {}
        for method, icon, title, text in choices:
            button = _choice(icon, title, text, checkable=True)
            self._group.addButton(button)
            self._buttons[method] = button
            layout.addWidget(button)
        # Two that few games need: a click away, so the usual ones stand out.
        self._more = QPushButton(" More Ways…")
        self._more.setObjectName("GhostButton")
        icons.set_icon(self._more, "chevron-down", size=16)
        self._more.clicked.connect(lambda: self._show_rare(True))
        layout.addWidget(self._more, 0, Qt.AlignmentFlag.AlignLeft)
        self._show_rare(False)
        self._buttons[DEATH_SCREEN].setChecked(True)

    def _show_rare(self, shown: bool) -> None:
        for method in (DEATH_LOG, DEATH_SAVE):
            self._buttons[method].setVisible(shown)
        self._more.setVisible(not shown)

    def method(self) -> str:
        return next(m for m, b in self._buttons.items() if b.isChecked())

    def set_method(self, method: str) -> None:
        self._buttons[method].setChecked(True)
        if method in (DEATH_LOG, DEATH_SAVE):
            self._show_rare(True)


class DeathMethodDialog(QDialog):
    """Step 2 alone, for a game that's already added."""

    def __init__(self, game: str, increment_key: str, current: str = DEATH_SCREEN,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"How Deaths Count: {game}")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        layout.addWidget(_title("How do you know you died?"))
        layout.addWidget(_muted("Pick what fits this game; you can change it any time."))
        self.picker = DeathMethodPicker(increment_key, self)
        self.picker.set_method(current)
        layout.addWidget(self.picker)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton(" Use This")
        ok.setObjectName("AccentButton")
        icons.set_icon(ok, "check", icons.ACCENT, size=16)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout.addLayout(buttons)


# ---------------------------------------------------------------- the wizard
class AddGameWizard(QDialog):
    """
    Add a game in two steps. After ``exec()`` is accepted: ``source``,
    ``exe_path`` ("" when the display is watched), ``name`` and ``death``.
    """

    def __init__(self, increment_key: str,
                 windows: Callable[[], list[WindowInfo]] = list_windows,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add a Game")
        self.setMinimumSize(600, 560)
        self.source = ""
        self.exe_path = ""
        self.name = ""
        self.death = DEATH_SCREEN
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        self._step = QLabel()
        self._step.setObjectName("SectionTitle")
        layout.addWidget(self._step)
        self._pages = QStackedWidget()
        layout.addWidget(self._pages, 1)

        # Step 1: where the game comes from.
        source = QWidget()
        source_layout = QVBoxLayout(source)
        source_layout.setContentsMargins(0, 0, 0, 0)
        source_layout.setSpacing(10)
        source_layout.addWidget(_title("Which game do you want to add?"))
        for kind, icon, title, text in (
            (SOURCE_STORE, "app-window", "Pick it from my open windows (easiest)",
             "Start the game, then click it in a list. Steam, Epic, Game Pass, any PC game."),
            (SOURCE_EXE, "folder-open", "Find the game's file (.exe)",
             "For when you don't want to start the game now."),
            (SOURCE_DISPLAY, "monitor", "Emulator, cloud gaming or a console stream",
             "The app watches the whole screen the game is on."),
        ):
            button = _choice(icon, title, text)
            button.clicked.connect(lambda _c=False, k=kind: self._on_source(k))
            source_layout.addWidget(button)
        source_layout.addStretch()
        self._pages.addWidget(source)

        # Step 1b: an open game's window.
        store = QWidget()
        store_layout = QVBoxLayout(store)
        store_layout.setContentsMargins(0, 0, 0, 0)
        store_layout.addWidget(_title("Start your game, then click it here"))
        self._running = RunningGameList(windows, store)
        store_layout.addWidget(self._running, 1)
        display = QPushButton(" Can't Find It? Watch the Whole Display Instead")
        display.setObjectName("GhostButton")
        icons.set_icon(display, "monitor", size=16)
        display.clicked.connect(lambda: self._on_source(SOURCE_DISPLAY))
        store_layout.addWidget(display, 0, Qt.AlignmentFlag.AlignLeft)
        self._pages.addWidget(store)

        # Step 2: name and how a death shows.
        death = QWidget()
        death_layout = QVBoxLayout(death)
        death_layout.setContentsMargins(0, 0, 0, 0)
        death_layout.setSpacing(8)
        name_row = QHBoxLayout()
        name_label = QLabel("Game name")
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("e.g. Elden Ring")
        name_label.setBuddy(self._name_edit)
        name_row.addWidget(name_label)
        name_row.addWidget(self._name_edit, 1)
        death_layout.addLayout(name_row)
        death_layout.addSpacing(4)
        death_layout.addWidget(_title("How do you know you died?"))
        self._picker = DeathMethodPicker(increment_key, death)
        death_layout.addWidget(self._picker)
        death_layout.addStretch()
        self._pages.addWidget(death)

        self._back = QPushButton(" Back")
        icons.set_icon(self._back, "chevron-left", size=16)
        self._back.clicked.connect(self._on_back)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self._next = QPushButton()
        self._next.setObjectName("AccentButton")
        self._next.setDefault(True)
        self._next.clicked.connect(self._on_next)
        self._running.list.itemSelectionChanged.connect(self._update_buttons)
        self._name_edit.textChanged.connect(lambda _t: self._update_buttons())
        buttons = QHBoxLayout()
        buttons.addWidget(self._back)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self._next)
        layout.addLayout(buttons)
        self._show(0)

    # -- navigation
    def _show(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        self._step.setText("Step 1 of 2" if index < 2 else "Step 2 of 2")
        self._back.setVisible(index > 0)
        self._next.setVisible(index > 0)
        if index == 1:
            self._next.setText(" Use This Game")
            icons.set_icon(self._next, "chevron-right", icons.ACCENT, size=16)
        else:
            self._next.setText(" Add Game")
            icons.set_icon(self._next, "check", icons.ACCENT, size=16)
        if index == 2:
            self._name_edit.setFocus()
        self._update_buttons()

    def _update_buttons(self) -> None:
        index = self._pages.currentIndex()
        if index == 1:
            self._next.setEnabled(self._running.selected() is not None)
        elif index == 2:
            self._next.setEnabled(bool(self._name_edit.text().strip()))

    def _on_source(self, kind: str) -> None:
        self.source = kind
        self.exe_path = ""
        if kind == SOURCE_STORE:
            self._show(1)
            return
        if kind == SOURCE_EXE:
            path, _ = QFileDialog.getOpenFileName(
                self, "Select the Game's .exe", "", program_file_filter()
            )
            if not path:
                return
            self.exe_path = str(Path(path))
            self._name_edit.setText(exe_display_name(self.exe_path))
        self._show(2)

    def _on_back(self) -> None:
        self._show(1 if self._pages.currentIndex() == 2 and self.source == SOURCE_STORE else 0)

    def _on_next(self) -> None:
        if self._pages.currentIndex() == 1:
            window = self._running.selected()
            if window is None:
                return
            self.exe_path = window.exe_path
            self._name_edit.setText(window.title)
            self._show(2)
            return
        self.name = self._name_edit.text().strip()
        self.death = self._picker.method()
        if self.name:
            self.accept()

