"""
The app's language: English (as written in the code) or a translation list.

A language other than English is a JSON file in ``src/i18n`` mapping each
English text to its translation. :func:`install` makes Qt show the
translation wherever a widget gets one of those texts: when the code sets it
(``setText``, ``setToolTip``, menu items, message boxes...) and when a window
or widget is first shown (texts given to constructors). Text that isn't in
the list (game and boss names, numbers, longer help texts) stays as it is.

The language is chosen in Settings → General and applies from the next start.
"""

from __future__ import annotations

import json
import re
from functools import wraps

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QGroupBox,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QTabWidget,
    QWidget,
)

from src.utils.constants import PROJECT_ROOT
from src.utils.logger import get_logger

logger = get_logger(__name__)

I18N_DIR = PROJECT_ROOT / "src" / "i18n"
# Names in Latin letters: Tamil letters in the English app would load every font.
LANGUAGES = {"en": "English", "ta": "Tamil"}
# A font with the language's letters, made Segoe UI's first stand-in: Segoe UI
# has no Tamil, and a missing letter otherwise makes Qt load every fallback font
# (~45 MB). Nirmala UI ships with Windows.
_FONTS = {"ta": "Nirmala UI"}

_strings: dict[str, str] = {}
_pattern_list: list[tuple[re.Pattern, str]] = []
_upper: dict[str, str] = {}
_language = "en"


def load(language: str) -> dict[str, str]:
    """A language's translations ({} for English, or if its file is missing)."""
    if language == "en" or language not in LANGUAGES:
        return {}
    try:
        data = json.loads((I18N_DIR / f"{language}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.exception("Couldn't read the %s translations", language)
        return {}
    return {str(k): str(v) for k, v in data.items() if v} if isinstance(data, dict) else {}


def _patterns(strings: dict[str, str]) -> list[tuple[re.Pattern, str]]:
    """Entries with ``{names}`` match changing text: "{n} more to {name}"."""
    patterns = []
    for key, value in strings.items():
        if "{" not in key:
            continue
        parts = re.split(r"\{(\w+)\}", key)  # text, name, text, name, ..., text
        regex = "".join(re.escape(part) if index % 2 == 0 else f"(?P<{part}>.+?)"
                        for index, part in enumerate(parts))
        patterns.append((re.compile(f"^{regex}$", re.DOTALL), value))
    return patterns


def _fill(match: re.Match, value: str) -> str:
    """A pattern's translation with the matched parts put in (translated too)."""
    return value.format(**{name: tr(part) for name, part in match.groupdict().items()})


def tr(text: str) -> str:
    """``text`` in the app's language (unchanged if it has no translation)."""
    if not _strings or not isinstance(text, str):
        return text
    return _translate(text)


def _translate(text: str) -> str:
    key = text.strip()
    found = _strings.get(key)
    if found is None and key.isupper():
        found = _upper.get(key)  # headings the code writes in capitals ("TODAY")
    if found is None:
        for pattern, value in _pattern_list:
            match = pattern.match(key)
            if match is not None:
                try:
                    found = _fill(match, value)
                except (KeyError, IndexError, ValueError):
                    continue  # a translation naming a part the English doesn't have
                break
        else:
            return text
    # Keep the spacing around it ("  Home" in the sidebar).
    start = text.index(key[0]) if key else 0
    return text[:start] + found + text[start + len(key):]


def font_family() -> str:
    """The font the language needs ("" for English: the theme's own)."""
    return _FONTS.get(_language, "")


def adapt_stylesheet(stylesheet: str) -> str:
    """The theme without letter spacing (it pulls Tamil's joined letters apart)."""
    if not font_family():
        return stylesheet
    return re.sub(r"letter-spacing:\s*[^;]+;", "letter-spacing: 0px;", stylesheet)


# ---------------------------------------------------------------- installing
def _translating(method, positions: tuple[int, ...]):
    """``method`` with the str arguments at ``positions`` translated."""

    @wraps(method)
    def call(*args, **kwargs):
        args = list(args)
        for index in positions:
            if index < len(args) and isinstance(args[index], str):
                args[index] = tr(args[index])
                break  # only the first text: later strings are data (e.g. userData)
        return method(*args, **kwargs)

    return call


def _first_text(method):
    """For ``addItem(text, data)`` / ``addAction(icon, text, ...)``: the text, never the data."""

    @wraps(method)
    def call(self, *args, **kwargs):
        args = list(args)
        for index, value in enumerate(args[:2]):
            if isinstance(value, str):
                args[index] = tr(value)
                break
        return method(self, *args, **kwargs)

    return call


def _translate_widget(widget: QObject) -> None:
    """A widget's own texts, as given to its constructor."""
    if isinstance(widget, QWidget):
        if widget.toolTip():
            widget.setToolTip(widget.toolTip())
        if widget.isWindow() and widget.windowTitle():
            widget.setWindowTitle(widget.windowTitle())
    # The base class's own text: a button drawing its label in a child (ActionButton)
    # returns that from text(), and it must not be painted twice.
    if isinstance(widget, QLabel) and QLabel.text(widget):
        QLabel.setText(widget, QLabel.text(widget))
    elif isinstance(widget, QAbstractButton) and QAbstractButton.text(widget):
        QAbstractButton.setText(widget, QAbstractButton.text(widget))
    if isinstance(widget, QGroupBox) and widget.title():
        widget.setTitle(widget.title())
    elif isinstance(widget, QLineEdit) and widget.placeholderText():
        widget.setPlaceholderText(widget.placeholderText())
    elif isinstance(widget, QComboBox):
        for index in range(widget.count()):
            text = widget.itemText(index)
            if text and tr(text) != text:
                widget.setItemText(index, tr(text))  # the item's data stays as it is
    elif isinstance(widget, QTabWidget):
        for index in range(widget.count()):
            widget.setTabText(index, tr(widget.tabText(index)))
    if isinstance(widget, QMenu):
        for action in widget.actions():
            if action.text():
                action.setText(action.text())


class _ShowFilter(QObject):
    """Translates each widget as it is first shown."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show:
            _translate_widget(watched)
        return False


_filter: _ShowFilter | None = None


def install(language: str) -> None:
    """Show ``language`` from now on (call once, before the windows are built)."""
    global _strings, _pattern_list, _upper, _language, _filter
    if _filter is not None or language == "en":
        return
    _strings = load(language)
    if not _strings:
        return
    _pattern_list = _patterns(_strings)
    _upper = {key.upper(): value for key, value in _strings.items()}
    _language = language
    patches = [
        (QLabel, "setText", (1,)), (QAbstractButton, "setText", (1,)),
        (QWidget, "setToolTip", (1,)), (QWidget, "setWindowTitle", (1,)),
        (QLineEdit, "setPlaceholderText", (1,)), (QGroupBox, "setTitle", (1,)),
        (QAction, "setText", (1,)), (QAction, "setToolTip", (1,)), (QMenu, "setTitle", (1,)),
        (QMessageBox, "setText", (1,)), (QMessageBox, "setInformativeText", (1,)),
        (QTabWidget, "setTabText", (2,)), (QComboBox, "setItemText", (2,)),
    ]
    for cls, name, positions in patches:
        setattr(cls, name, _translating(getattr(cls, name), positions))
    for cls, name in ((QComboBox, "addItem"), (QMenu, "addAction"), (QMenu, "addMenu"),
                      (QMessageBox, "addButton")):
        setattr(cls, name, _first_text(getattr(cls, name)))
    for cls, names in ((QMessageBox, ("information", "warning", "question", "critical")),
                       (QInputDialog, ("getText", "getInt", "getItem"))):
        for name in names:
            setattr(cls, name, staticmethod(_translating_labels(getattr(cls, name))))
    family = font_family()
    if family:
        QFont.insertSubstitution("Segoe UI", family)  # Latin stays Segoe UI
    app = QApplication.instance()
    if app is not None:
        _filter = _ShowFilter(app)
        app.installEventFilter(_filter)
    logger.info("Language: %s (%d texts)", language, len(_strings))


def _translating_labels(method):
    """``(parent, title, text, ...)`` dialogs: title and text; the value or items stay."""

    @wraps(method)
    def call(*args, **kwargs):
        args = list(args)
        for index in (1, 2):
            if index < len(args) and isinstance(args[index], str):
                args[index] = tr(args[index])
        return method(*args, **kwargs)

    return call
