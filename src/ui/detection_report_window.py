"""
Report a wrong decision of auto-detect, with the picture behind it.

The player sees the picture first. The report is one .zip in ``saves/Reports``: the
picture, the game's setup (with its saved screens) and the details, enough to repeat the
decision elsewhere. The app sends nothing: it opens the folder and a filled-in GitHub
issue, and the player drags the file in.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.detection.moments import BY_HAND, COUNTED, NEAR_MISS, Moment
from src.ui import icons
from src.ui.report_window import anonymize, issue_url, log_tail, report_text, system_details
from src.utils.logger import get_logger

logger = get_logger(__name__)

DECISIONS = {
    COUNTED: "Counted as a death",
    NEAR_MISS: "Came close, not counted",
    BY_HAND: "Added by you",
}
# The folders of a path (its file name stays): a drive, a network share, or a home folder.
_FOLDERS = re.compile(
    r"""(?:(?<![A-Za-z])[A-Za-z]:|\\\\|~)\\*(?:[^\\/:*?"<>|\r\n]+\\+)+"""  # may hold spaces
    r"""|(?:(?<![A-Za-z])[A-Za-z]:|~|/(?:Users|home|Volumes|mnt|media|run))/+"""
    r"""(?:[^\\/:*?"<>|\s]+/+)*""")


def claim(moment: Moment) -> str:
    """What the player says by reporting this moment."""
    return "This wasn't a death" if moment.kind == COUNTED else "This was a death"


def without_folders(text: str) -> str:
    return _FOLDERS.sub("…/", anonymize(text))


def details(moment: Moment, game: str, mode: str) -> str:
    lines = {
        "Game": game,
        "Player says": claim(moment),
        "Auto-detect": DECISIONS[moment.kind],
        "Time": f"{moment.at:%Y-%m-%d %H:%M:%S}",
        "Method": mode,
    }
    if moment.needed:
        lines["Match"] = f"{moment.score:.3f}, needed {moment.needed:.3f}"
    return system_details(lines)


def write_report(folder: Path, moment: Moment, game: str, mode: str, note: str,
                 setup: dict[str, Any] | None, log: str) -> Path:
    """
    The report as one .zip in ``folder``.

    Raises:
        OSError: It can't be written; no half-written file stays.
    """
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w -]+", "", game).strip()[:60] or "game"
    path = folder / f"DUDC report {safe} {moment.at:%Y-%m-%d %H%M%S}.zip"
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
            file.writestr("picture.jpg", moment.picture)
            if setup is not None:
                # A window's title can be personal, and replaying a picture doesn't need it.
                options = {key: value for key, value in setup["options"].items()
                           if key != "window_title"}
                file.writestr("setup.dudc.json", json.dumps({**setup, "options": options}))
            file.writestr("report.md", without_folders(
                report_text(note, "", details(moment, game, mode), log)))
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path


class DetectionReportDialog(QDialog):
    """Look at the picture, say what happened, save the report and open GitHub."""

    def __init__(self, moment: Moment, game: str, mode: str, setup: dict[str, Any] | None,
                 folder: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._moment, self._game, self._mode = moment, game, mode
        self._setup, self._folder = setup, folder
        self.saved: Path | None = None
        self.opened_url = ""
        self.setWindowTitle("Report This Moment")
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        title = QLabel(f"{claim(moment)}: {game}")
        title.setObjectName("TitleLabel")
        title.setWordWrap(True)
        picture = QLabel()
        pixmap = QPixmap()
        pixmap.loadFromData(moment.picture)
        picture.setPixmap(pixmap.scaled(860, 484, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        picture.setAccessibleName("The picture in the report")
        warning = QLabel(
            "<b>GitHub is public.</b> Check the picture for names or chat before you share it.")
        warning.setWordWrap(True)
        self.note_edit = QPlainTextEdit()
        self.note_edit.setPlaceholderText("Anything to add? For example: I was in the menu.")
        self.note_edit.setFixedHeight(56)
        about = QLabel(
            "The report is one file: this picture, the game's detection setup, the app version "
            "and the last errors, without your user name or folders. The app sends nothing: "
            "drag the file into the GitHub page that opens, or give it to someone another way.")
        about.setObjectName("Muted")
        about.setWordWrap(True)
        for widget in (title, picture, warning, self.note_edit, about):
            layout.addWidget(widget)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = QPushButton("Cancel")
        close.clicked.connect(self.reject)
        self.file_button = QPushButton(" Save the File Only")
        icons.set_icon(self.file_button, "save", size=16)
        self.file_button.clicked.connect(lambda: self._save(github=False))
        self.github_button = QPushButton(" Save and Open GitHub")
        self.github_button.setObjectName("AccentButton")
        icons.set_icon(self.github_button, "bug", icons.ACCENT, size=16)
        self.github_button.clicked.connect(lambda: self._save(github=True))
        for button in (close, self.file_button, self.github_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def _save(self, github: bool) -> None:
        note = self.note_edit.toPlainText()
        try:
            self.saved = write_report(self._folder, self._moment, self._game, self._mode, note,
                                      self._setup, log_tail(60, True))
        except OSError as exc:
            logger.warning("Couldn't save the report: %s", exc)
            QMessageBox.warning(self, "Not Saved", f"The report couldn't be saved: {exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._folder)))
        if github:
            what = (f"{note.strip()}\n\n" if note.strip() else "") + (
                f"Drag **{self.saved.name}** here (its folder just opened).")
            self.opened_url = issue_url(
                f"Detection, {self._game}: {claim(self._moment).lower()}", what, "",
                without_folders(details(self._moment, self._game, self._mode)), "")
            QDesktopServices.openUrl(QUrl(self.opened_url))
        self.accept()
