"""
Settings dialog: theme, overlay appearance & behavior, streaming output,
hotkeys, tray, and updates.

Nothing is saved until Apply or Save. Looks (theme, colors, fonts,
backgrounds, the overlay) preview live while you change them: the dialog
sends ``preview_changed`` and the main window shows the unsaved values, then
goes back to the saved look if the dialog is cancelled.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStyledItemDelegate,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.counter_manager import CounterSnapshot
from src.core.settings import GAME_LOOK, Settings
from src.database.database import Database
from src.hotkeys.conflicts import ERROR, WARNING, Conflict, find_conflicts, has_errors
from src.hotkeys.gamepad import GamepadManager, combo_label, controllers_supported
from src.hotkeys.hotkey_manager import HotkeyManager, global_hotkeys_available
from src.overlay import look_file, looks
from src.overlay.count_text import SEPARATORS
from src.overlay.designs import DESIGNS, PARTS, has_panel, is_design, swappable_parts
from src.overlay.effects import EFFECTS, SPEEDS
from src.overlay.overlay_window import OverlayWindow
from src.ui import dashboard, icons
from src.ui.design_editor import DesignEditor
from src.ui.design_picker import DesignPicker
from src.ui.theme_picker import ThemeGallery
from src.ui.widgets import guard_wheel
from src.utils import i18n, startup
from src.utils.backgrounds import IMAGE_FILTER, import_background
from src.utils.constants import (
    CONTROL_ACTIONS,
    FEATURES,
    OVERLAY_PICTURE_HIDDEN,
    SETTING_BOSS_AUTO_ADVANCE,
    SETTING_BOSS_DETECTION,
    SETTING_CHECK_UPDATES,
    SETTING_CONFIRM_CLOSE,
    SETTING_DEATHS_TXT_ENABLED,
    SETTING_DEATHS_TXT_PATH,
    SETTING_DEATHS_TXT_TEMPLATE,
    SETTING_GAME_ARTWORK,
    SETTING_LANGUAGE,
    SETTING_LAST_GAME_ID,
    SETTING_MINIMIZE_TO_TRAY,
    SETTING_OVERLAY_ALIGN,
    SETTING_OVERLAY_ALWAYS_ON_TOP,
    SETTING_OVERLAY_BG_IMAGE,
    SETTING_OVERLAY_BG_MODE,
    SETTING_OVERLAY_BORDER,
    SETTING_OVERLAY_CARD_COLOR,
    SETTING_OVERLAY_CLICK_THROUGH,
    SETTING_OVERLAY_CORNER_RADIUS,
    SETTING_OVERLAY_COUNT_LABEL,
    SETTING_OVERLAY_COUNTER_SOURCE,
    SETTING_OVERLAY_DESIGN,
    SETTING_OVERLAY_DESIGN_ACCENT,
    SETTING_OVERLAY_DESIGN_BG_MODE,
    SETTING_OVERLAY_DESIGN_FONT,
    SETTING_OVERLAY_DESIGN_LAYOUT,
    SETTING_OVERLAY_DESIGN_NUMBER,
    SETTING_OVERLAY_DESIGN_PANEL,
    SETTING_OVERLAY_DESIGN_WORD,
    SETTING_OVERLAY_EFFECT,
    SETTING_OVERLAY_EFFECT_SPEED,
    SETTING_OVERLAY_FONT,
    SETTING_OVERLAY_FONT_SIZE,
    SETTING_OVERLAY_LETTER_SPACING,
    SETTING_OVERLAY_LINE_COLOR_PREFIX,
    SETTING_OVERLAY_LINE_PLACE_PREFIX,
    SETTING_OVERLAY_LINE_SIZE_PREFIX,
    SETTING_OVERLAY_LOCKED,
    SETTING_OVERLAY_LOOK,
    SETTING_OVERLAY_LOOKS,
    SETTING_OVERLAY_NUMBER_BOLD,
    SETTING_OVERLAY_OPACITY,
    SETTING_OVERLAY_OWN_LINE,
    SETTING_OVERLAY_PADDING,
    SETTING_OVERLAY_PICTURE_PREFIX,
    SETTING_OVERLAY_SEAL_TEXT,
    SETTING_OVERLAY_SECONDARY_COLOR,
    SETTING_OVERLAY_SEPARATOR,
    SETTING_OVERLAY_SHOW_BOSS,
    SETTING_OVERLAY_SHOW_CAPTION,
    SETTING_OVERLAY_SHOW_GAME,
    SETTING_OVERLAY_SHOW_SKULL,
    SETTING_OVERLAY_SHOW_STATS,
    SETTING_OVERLAY_SKULL_SIZE,
    SETTING_OVERLAY_STONE_TEXT,
    SETTING_OVERLAY_TEXT_COLOR,
    SETTING_OVERLAY_TEXT_OUTLINE,
    SETTING_OVERLAY_USUAL_LOOK,
    SETTING_OVERLAY_WORD_AFTER,
    SETTING_OVERLAY_WORD_COLOR,
    SETTING_OVERLAY_WORD_SIZE,
    SETTING_THEME,
    SETTING_UI_BG_DIM,
    SETTING_UI_BG_IMAGE,
    SETTING_UI_COUNTER_COLOR,
    SETTING_UI_FONT,
    SETTING_UI_TEXT_COLOR,
    TEXT_EDGES,
    pad_setting,
)
from src.utils.logger import get_logger
from src.utils.platform_info import IS_MAC, login_item_label

logger = get_logger(__name__)

_BG_MODES: tuple[tuple[str, str], ...] = (
    ("dark", "Card (solid color)"),
    ("chroma", "Green screen (for OBS Chroma Key)"),
    ("transparent", "Transparent (just the text)"),
    ("image", "Image"),
)
_DESIGN_BG_MODES: tuple[tuple[str, str], ...] = (
    ("transparent", "Nothing (just the design)"),
    ("image", "Your own image"),
    ("dark", "Card (solid color)"),
    ("chroma", "Green screen (for OBS Chroma Key)"),
)
_ALIGN_LABELS: tuple[tuple[str, str], ...] = (
    ("left", "Left"), ("center", "Center"), ("right", "Right"),
)
_COUNTER_SOURCE_LABELS: tuple[tuple[str, str], ...] = (
    ("session", "Deaths this session"),
    ("boss", "Deaths on this boss"),
    ("total", "All-time deaths"),
    ("save", "In-game deaths (from the save file, experimental)"),
)


def _readable_on(background: str) -> str:
    """Black or white, whichever reads better on ``background``."""
    return "#000000" if QColor(background).lightness() > 150 else "#ffffff"


class _ColorChoice(QWidget):
    """A color swatch button plus "Default"; :meth:`color` is "" for the default."""

    changed = Signal()

    def __init__(
        self, title: str, default_label: str = "Theme", parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._default_label = default_label
        self._color = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self._button = QPushButton()
        self._button.setToolTip("Pick a color…")
        self._button.clicked.connect(self._pick)
        reset = QPushButton("Reset")
        reset.setToolTip(f"Back to {default_label.lower()}")
        reset.clicked.connect(lambda: self.set_color(""))
        row.addWidget(self._button)
        row.addWidget(reset)
        row.addStretch()
        self.set_color("")

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        if color != self._color:
            self._color = color
            self.changed.emit()
        self._button.setText(color or self._default_label)
        self._button.setStyleSheet(
            f"background-color: {color}; color: {_readable_on(color)}; font-weight: 600;"
            if color
            else ""
        )
        # Never narrower than its text: "Same as number" was cut off.
        self._button.ensurePolished()
        self._button.setMinimumWidth(max(90, self._button.sizeHint().width()))

    def _pick(self) -> None:
        start = QColor(self._color or "#e8e8e8")
        chosen = QColorDialog.getColor(start, self, self._title)
        if chosen.isValid():
            self.set_color(chosen.name())


class _FontPreviewDelegate(QStyledItemDelegate):
    """
    Draws each font's name in that font, but only for the rows on screen.

    Giving every item its own font instead (Qt.FontRole) makes Qt load all
    installed fonts whenever the window restyles, which froze the app for
    seconds on each Settings change.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fonts: dict[str, QFont] = {}

    def initStyleOption(self, option, index) -> None:  # noqa: N802 - Qt override
        super().initStyleOption(option, index)
        family = index.data(Qt.ItemDataRole.UserRole)
        if family:
            font = self._fonts.get(family)
            if font is None:
                font = self._fonts[family] = QFont(family, option.font.pointSize())
            option.font = font


class _FontCombo(QComboBox):
    """
    Font names, each shown in its own font once the list opens. The preview
    is attached only then: on a closed box Qt sizes it by every row, which
    loaded every installed font (40-60 MB) just for opening Settings.
    """

    def ensure_previews(self) -> None:
        if not isinstance(self.itemDelegate(), _FontPreviewDelegate):
            self.view().setUniformItemSizes(True)  # size the list by one row
            self.setItemDelegate(_FontPreviewDelegate(self))

    def showPopup(self) -> None:  # noqa: N802 - Qt override
        self.ensure_previews()
        super().showPopup()


def _font_combo(default_label: str) -> QComboBox:
    """Installed font families, with ``default_label`` (value "") first."""
    combo = _FontCombo()
    combo.addItem(default_label, userData="")
    for family in QFontDatabase.families():
        if not family.startswith("@"):  # vertical-text variants of CJK fonts
            combo.addItem(family, userData=family)
    combo.setMaxVisibleItems(16)
    return combo


def _select_data(combo: QComboBox, value: str) -> None:
    combo.setCurrentIndex(max(combo.findData(value), 0))


_BOSS_OPTIONS: tuple[tuple[str, str], ...] = (
    (SETTING_BOSS_DETECTION, "Detect boss kills from saved victory screens"),
    (SETTING_BOSS_AUTO_ADVANCE, "After a boss is defeated, select the next boss"),
)


class _ImageChoice(QWidget):
    """
    Shows the chosen image's name, with Choose… and Remove. For a part of an
    overlay design (``own`` names what it has itself) also Hide, and "Reset".
    """

    changed = Signal()

    def __init__(
        self, title: str, parent: QWidget | None = None, own: str = "", can_hide: bool = False
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._own = own
        self._path = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel()
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose)
        self._remove = QPushButton("Reset" if own else "Remove")
        self._remove.clicked.connect(lambda: self.set_path(""))
        row.addWidget(self._label, 1)
        row.addWidget(choose)
        if can_hide:
            hide = QPushButton("Hide")
            hide.setToolTip("Leave this part out")
            hide.clicked.connect(lambda: self.set_path(OVERLAY_PICTURE_HIDDEN))
            row.addWidget(hide)
        row.addWidget(self._remove)
        self.set_path("")

    def path(self) -> str:
        return self._path

    def set_path(self, path: str) -> None:
        if path != self._path:
            self._path = path
            self.changed.emit()
        if path == OVERLAY_PICTURE_HIDDEN:
            self._label.setText("Hidden")
        elif path and self._own:
            self._label.setText("Your picture")  # the copy's name says nothing
        else:
            self._label.setText(Path(path).name if path else self._own or "None")
        self._label.setToolTip(path if path != OVERLAY_PICTURE_HIDDEN else "")
        self._remove.setEnabled(bool(path))

    def _choose(self) -> None:
        source, _ = QFileDialog.getOpenFileName(self, self._title, "", IMAGE_FILTER)
        if not source:
            return
        try:
            self.set_path(str(import_background(Path(source))))
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Couldn't Use That Image", str(exc))


def _keyboard_note() -> str:
    """What's different about keyboard shortcuts on this computer, or ""."""
    if not global_hotkeys_available():
        return (
            "This desktop (Wayland) doesn't let apps hear keys while a game has focus, so "
            "keyboard shortcuts only work inside this window. Use a controller combo or "
            "the phone remote in-game, or log in with an X11 (Xorg) session."
        )
    if IS_MAC:
        return (
            "On a Mac, F-keys control brightness and volume unless you hold fn. To use "
            "F9 on its own, turn on \"Use F1, F2, etc. keys as standard function keys\" "
            "in System Settings → Keyboard."
        )
    return ""


class SettingsWindow(QDialog):
    """
    Modal dialog exposing all user-configurable settings.

    Signals:
        settings_changed: Emitted whenever settings are saved, so the
            main window can refresh theme/overlay/hotkeys/stream output live.
        preview_changed: Unsaved look settings to show now ({} = the saved look).
    """

    settings_changed = Signal()
    preview_changed = Signal(dict)
    features_previewed = Signal(dict)  # {feature setting: on} as ticked, before saving
    effect_requested = Signal()  # play the death effect on the real overlay
    saved = Signal(dict)  # the settings from before this save (for Undo)
    TAB_GENERAL, TAB_APPEARANCE, TAB_OVERLAY, TAB_CONTROLS = range(4)

    def __init__(
        self,
        database: Database,
        gamepad: GamepadManager | None = None,
        hotkeys: HotkeyManager | None = None,
        parent=None,
        tab: int = 0,
        embedded: bool = False,
    ) -> None:
        super().__init__(parent)
        # Embedded: a page of the main window instead of a dialog. Save keeps
        # it open, Discard Changes goes back to what's saved.
        self._embedded = embedded
        if embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
        self._database = database
        self._prefs = Settings(database)
        self._gamepad = gamepad
        self._hotkeys = hotkeys  # probes whether keys are taken by other programs
        self._availability: dict[str, bool] = {}
        self._recording_action: str | None = None
        self._text_color = "#ff4d4d"
        self._loading = True  # until the saved values are in the controls
        self.previewed = False  # True once the main window showed unsaved looks
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)  # one restyle per burst of changes
        self._preview_timer.timeout.connect(self._send_preview)
        self.setWindowTitle("Settings")
        if not embedded:
            self.setMinimumSize(720, 620)  # all five tabs fit side by side
        # Save / Discard light up only once something differs from what's saved.
        self._dirty_timer = QTimer(self)
        self._dirty_timer.setSingleShot(True)
        self._dirty_timer.setInterval(120)
        self._dirty_timer.timeout.connect(self._update_save_buttons)
        self._build_ui()
        self._load_current_values()
        self._connect_preview()
        self._watch_changes()
        self._tabs.setCurrentIndex(tab)
        self._space_out()
        guard_wheel(self)
        self._reset_baseline()
        icons.name_icon_buttons(self)  # icon-only buttons get a name

    # ----------------------------------------------------------------
    # Embedded page: unsaved changes
    # ----------------------------------------------------------------
    def _state(self) -> dict:
        """Everything the controls show (per control), to tell whether anything changed."""
        values: dict = {
            "look": sorted(self._look_values().items()),
            "pads": sorted(self._pad_values.items()),
        }
        for widget in self.findChildren(QWidget):
            if isinstance(widget, QCheckBox):
                values[id(widget)] = widget.isChecked()
            elif isinstance(widget, QComboBox):
                values[id(widget)] = widget.currentIndex()
            elif isinstance(widget, QKeySequenceEdit):
                values[id(widget)] = widget.keySequence().toString()
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                values[id(widget)] = widget.value()
            elif isinstance(widget, QLineEdit) and not isinstance(
                widget.parent(), (QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit)
            ):
                values[id(widget)] = widget.text()
        return values

    def _space_out(self) -> None:
        """Clear gaps: between the sections, and between the rows inside them."""
        for form in self.findChildren(QFormLayout):
            form.setVerticalSpacing(12)
            form.setHorizontalSpacing(20)
        for index in range(self._tabs.count()):
            page = self._tabs.widget(index)
            inner = page.widget() if isinstance(page, QScrollArea) else page
            if inner is not None and inner.layout() is not None:
                inner.layout().setSpacing(22)
                inner.layout().setContentsMargins(4, 14, 10, 14)

    def has_changes(self) -> bool:
        return self._state() != self._baseline

    def _reset_baseline(self) -> None:
        """What the controls show now is what's saved."""
        self._baseline = self._state()
        self._update_save_buttons()

    def _watch_changes(self) -> None:
        """Every control: a change rechecks whether there's anything to save."""
        later = self._dirty_timer.start
        for widget in self.findChildren(QWidget):
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(later)
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(later)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                widget.valueChanged.connect(later)
            elif isinstance(widget, QKeySequenceEdit):
                widget.keySequenceChanged.connect(later)
            elif isinstance(widget, QLineEdit) and not isinstance(
                widget.parent(), (QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit)
            ):
                widget.textChanged.connect(later)

    def _update_save_buttons(self) -> None:
        changed = self.has_changes()
        self._save_button.setEnabled(changed)
        self._apply_button.setEnabled(changed)
        if self._embedded:  # in the dialog it's Cancel, which always closes it
            self._cancel_button.setEnabled(changed)
        tip = "" if changed else "Nothing changed yet."
        for button in (self._save_button, self._apply_button):
            button.setToolTip(tip or button.property("own_tip") or "")

    def reload(self) -> None:
        """Show what's saved (e.g. changed from the overlay menu meanwhile)."""
        self._preview_timer.stop()
        self._load_current_values()
        self._update_overlay_preview()
        if self.previewed:
            self.preview_changed.emit({})
            self.previewed = False
        self._reset_baseline()

    def reload_if_changed(self) -> None:
        """Reload only when a setting changed elsewhere (reloading every visit is slow)."""
        if self._prefs.stored() != self._loaded_settings or self.previewed:
            self.reload()

    def set_tab(self, tab: int) -> None:
        self._tabs.setCurrentIndex(tab)

    def stop_recording(self) -> None:
        if self._gamepad is not None:
            self._gamepad.cancel_recording()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Esc mustn't close a page
        if self._embedded and event.key() == Qt.Key.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)

    # ----------------------------------------------------------------
    # UI construction
    # ----------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 14)
        tabs = self._tabs = QTabWidget()
        tabs.setDocumentMode(True)
        outer.addWidget(tabs)
        general_page = QWidget()
        layout = QVBoxLayout(general_page)
        for page, title, icon_name in (
            (self._scrolling(general_page), "General", "settings"),
            (self._build_appearance_page(), "Appearance", "palette"),
            (self._build_overlay_page(), "Overlay", "layers"),
            (self._build_controls_page(), "Controls", "gamepad-2"),
        ):
            index = tabs.addTab(
                page, icons.icon(icon_name, icons.color(icons.NORMAL), size=16), title
            )
            tabs.tabBar().setTabData(index, icon_name)  # re-tinted with the theme

        # --- General ---
        general_group = QGroupBox("General")
        general_form = QFormLayout(general_group)
        self._minimize_tray_check = QCheckBox("Minimize to system tray on close")
        general_form.addRow(self._minimize_tray_check)
        self._confirm_close_check = QCheckBox("Ask before closing (your progress is saved first)")
        general_form.addRow(self._confirm_close_check)
        self._start_with_windows_check = QCheckBox(login_item_label())
        if not startup.startup_supported():
            self._start_with_windows_check.setEnabled(False)
            self._start_with_windows_check.setToolTip(
                "Available in the installed app (not when running from source)."
            )
        general_form.addRow(self._start_with_windows_check)
        self._check_updates_check = QCheckBox("Check for updates on startup")
        general_form.addRow(self._check_updates_check)
        self._language_combo = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            self._language_combo.addItem(name, userData=code)
        self._language_combo.setToolTip("Applies the next time the app starts.")
        general_form.addRow("Language", self._language_combo)
        layout.addWidget(general_group)

        features_group = QGroupBox("Features")
        features_layout = QVBoxLayout(features_group)
        features_layout.setSpacing(12)
        features_note = QLabel(
            "Switch off what you don't use: it disappears from the sidebar, menus and "
            "tray, and its background work stops. Your data stays; switch it back on "
            "any time."
        )
        features_note.setWordWrap(True)
        features_note.setObjectName("Muted")
        features_note.setStyleSheet("font-size: 11px;")
        features_layout.addWidget(features_note)
        self._feature_checks: dict[str, QCheckBox] = {}
        for key, label, tip in FEATURES:
            check = QCheckBox(label)
            check.setToolTip(tip)
            features_layout.addWidget(check)
            self._feature_checks[key] = check
        layout.addWidget(features_group)

        boss_group = QGroupBox("Boss kills")
        boss_layout = QVBoxLayout(boss_group)
        self._boss_checks: dict[str, QCheckBox] = {}
        for key, label in _BOSS_OPTIONS:
            check = QCheckBox(label)
            boss_layout.addWidget(check)
            self._boss_checks[key] = check
        boss_note = QLabel(
            "Teach a game its victory banner with Capture Screen (Detection page) after a boss "
            "fight. The Boss Defeated key (Controls) does the same by hand."
        )
        boss_note.setWordWrap(True)
        boss_note.setObjectName("Muted")
        boss_note.setStyleSheet("font-size: 11px;")
        boss_layout.addWidget(boss_note)
        layout.addWidget(boss_group)

        # --- Streaming (deaths.txt) ---
        for check in self._feature_checks.values():
            check.toggled.connect(
                lambda _on: self.features_previewed.emit(
                    {key: c.isChecked() for key, c in self._feature_checks.items()}
                )
            )

        stream_group = QGroupBox("Streaming — deaths.txt for OBS Text Source")
        stream_form = QFormLayout(stream_group)

        self._deaths_txt_check = QCheckBox("Write deaths.txt on every change")
        stream_form.addRow(self._deaths_txt_check)

        path_row = QHBoxLayout()
        self._deaths_txt_path = QLineEdit()
        self._deaths_txt_path.setPlaceholderText("(default: saves/deaths.txt)")
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_deaths_txt)
        path_row.addWidget(self._deaths_txt_path)
        path_row.addWidget(browse_btn)
        stream_form.addRow("File path", path_row)

        self._deaths_txt_template = QLineEdit()
        self._deaths_txt_template.setPlaceholderText("{game} - {boss}: {deaths}")
        self._deaths_txt_template.setToolTip(
            "Words in { } are filled in: {game} {boss} {deaths} {session} {boss_deaths} {total}"
        )
        stream_form.addRow("Text format", self._deaths_txt_template)
        layout.addWidget(stream_group)

        layout.addStretch()

        buttons = QHBoxLayout()
        hint = QLabel("Looks change live as you edit; nothing is kept until you save.")
        hint.setObjectName("Muted")
        cancel_button = self._cancel_button = QPushButton(
            "Discard Changes" if self._embedded else "Cancel"
        )
        cancel_button.setObjectName("GhostButton")
        cancel_button.clicked.connect(self.reject)
        apply_button = self._apply_button = QPushButton("Apply")
        apply_button.setProperty("own_tip", "Save without closing Settings.")
        apply_button.clicked.connect(self._apply)
        apply_button.setVisible(not self._embedded)  # Save already keeps the page open
        save_button = self._save_button = QPushButton(" Save")
        save_button.setObjectName("AccentButton")
        icons.set_icon(save_button, "check", icons.ACCENT, size=16)
        save_button.setMinimumWidth(120)
        save_button.clicked.connect(self._save)
        buttons.addWidget(hint, 1)
        buttons.addWidget(cancel_button)
        buttons.addWidget(apply_button)
        buttons.addWidget(save_button)
        outer.addLayout(buttons)

    def _build_appearance_page(self) -> QWidget:
        """Main window look: theme, colors, font, background image."""
        page = QWidget()
        layout = QVBoxLayout(page)

        theme_group = QGroupBox("Theme")
        theme_layout = QVBoxLayout(theme_group)
        self._gallery = ThemeGallery()
        theme_layout.addWidget(self._gallery)
        theme_note = QLabel(
            "Synthwave and Bonfire are downloaded when you pick them (a few KB) "
            "and can be uninstalled again. Click a theme to try it."
        )
        theme_note.setObjectName("Muted")
        theme_note.setWordWrap(True)
        theme_layout.addWidget(theme_note)
        layout.addWidget(theme_group)

        window_group = QGroupBox("Text and background")
        window_form = QFormLayout(window_group)
        self._ui_font_combo = _font_combo("Theme font (Segoe UI)")
        window_form.addRow("Font", self._ui_font_combo)
        self._ui_text_color = _ColorChoice("Text Color")
        window_form.addRow("Text color", self._ui_text_color)
        self._ui_counter_color = _ColorChoice("Death Number Color")
        window_form.addRow("Death number color", self._ui_counter_color)
        self._counter_source_combo = QComboBox()
        for value, label in _COUNTER_SOURCE_LABELS:
            self._counter_source_combo.addItem(label, userData=value)
        self._counter_source_combo.setToolTip("Used by this window, the overlay and mini mode.")
        window_form.addRow("Big number shows", self._counter_source_combo)
        self._ui_bg_image = _ImageChoice("Main Window Background")
        window_form.addRow("Background image", self._ui_bg_image)
        self._artwork_check = QCheckBox("Game artwork behind the counter cards")
        self._artwork_check.setToolTip(
            "A faded banner of the selected game. Found on Steam (only the game's name "
            "or Steam folder is used), or your own: right-click the game → Choose Artwork."
        )
        window_form.addRow(self._artwork_check)
        dim_row = QWidget()
        dim_layout = QHBoxLayout(dim_row)
        dim_layout.setContentsMargins(0, 0, 0, 0)
        self._ui_bg_dim = QSlider(Qt.Orientation.Horizontal)
        self._ui_bg_dim.setRange(0, 90)
        self._ui_bg_dim.setToolTip(
            "How much of the theme color covers the image. Higher keeps text easier to read."
        )
        dim_value = QLabel()
        dim_value.setMinimumWidth(36)
        self._ui_bg_dim.valueChanged.connect(lambda v: dim_value.setText(f"{v}%"))
        dim_layout.addWidget(self._ui_bg_dim, 1)
        dim_layout.addWidget(dim_value)
        window_form.addRow("Image dimming", dim_row)
        layout.addWidget(window_group)
        layout.addStretch()
        return self._scrolling(page)

    def _build_overlay_page(self) -> QWidget:
        """The overlay (and mini window): background, text, what's shown."""
        page = QWidget()
        layout = QVBoxLayout(page)

        preview_group = QGroupBox("Preview")
        preview_layout = QHBoxLayout(preview_group)
        self._overlay_preview = OverlayWindow(parent=preview_group)
        self._overlay_preview.setWindowFlags(Qt.WindowType.Widget)  # inside the dialog
        self._overlay_preview.set_locked(True)
        self._overlay_preview.set_resizable(False)
        self._overlay_preview.setFixedSize(280, 150)
        self._overlay_preview.update_counters(
            CounterSnapshot("Elden Ring", "Margit, the Fell Omen", 12, 348, 27)
        )
        preview_tip = QLabel(
            "The real overlay changes too while you edit.\n\n"
            "Tip: right-click the overlay for quick options; double-click it to come here."
        )
        preview_tip.setObjectName("Muted")
        preview_tip.setWordWrap(True)
        preview_layout.addWidget(self._overlay_preview)
        preview_layout.addSpacing(10)
        self._design_editor = DesignEditor(self._overlay_preview)
        beside = QVBoxLayout()
        beside.addWidget(self._design_editor)
        beside.addWidget(preview_tip)
        beside.addStretch(1)
        preview_layout.addLayout(beside, 1)
        layout.addWidget(preview_group)

        design_group = QGroupBox("Design")
        design_form = QFormLayout(design_group)
        self._design_combo = QComboBox(design_group)  # holds the choice; the pictures show it
        self._design_combo.hide()
        self._design_picker = DesignPicker(self._design_combo)
        design_form.addRow(self._design_picker)
        look_row = QHBoxLayout()
        self._delete_look = QPushButton("Delete Look")
        for button, clicked, tip in (
            (QPushButton("Save as My Look…"), self._save_as_look,
             "Keep everything on this page but the Window section under a name of your own."),
            (QPushButton("Share…"), self._share_look,
             "Save this look and its pictures as a file for a friend."),
            (QPushButton("Add From File…"), self._add_look, "Add a look a friend shared."),
            (self._delete_look, self._remove_look, "Remove this saved look."),
        ):
            button.setToolTip(tip)
            button.clicked.connect(clicked)
            look_row.addWidget(button)
        look_row.addStretch(1)
        design_form.addRow(look_row)
        self._game_look_check = QCheckBox()
        self._game_look_check.setToolTip(
            "The overlay changes to this look whenever you pick this game, and back to your "
            "usual one for games without a look of their own."
        )
        self._game_look_check.clicked.connect(self._use_for_game)
        design_form.addRow(self._game_look_check)
        # A drawn design's own touches (hidden for the Classic card, which uses
        # the Background and Text settings below).
        self._design_accent = _ColorChoice("Design Accent Color", default_label="Design's own")
        self._design_accent.setToolTip(
            "Seal, neon frame, gravestone or banner swirls and skull."
        )
        self._design_number = _ColorChoice("Design Number Color", default_label="Design's own")
        self._design_word = _ColorChoice("Design Word Color", default_label="Design's own")
        self._design_font_combo = _font_combo("Design's own font")
        self._design_panel = _ColorChoice("Design Panel Color", default_label="Design's own")
        self._design_panel.setToolTip("The dark panel behind the text.")
        self._seal_text = QLineEdit()
        self._seal_text.setPlaceholderText("Design's own")
        self._seal_text.setMaxLength(6)
        self._seal_text.setToolTip("Your own sign or letters on the red seal.")
        self._stone_text = QLineEdit()
        self._stone_text.setPlaceholderText("R.I.P.")
        self._stone_text.setMaxLength(16)
        # The player's own pictures: the skull's for every design, the others per design.
        self._part_images = {
            part: _ImageChoice(f"{label} Picture", own="Design's own", can_hide=part != "skull")
            for part, label in (("skull", "Skull"), *PARTS)
        }
        self._part_images["skull"].setToolTip(
            "Shown in place of the skull, in every design. To leave it out, untick "
            "Skull badge under Show.")
        for label, widget in (
            ("Accent color", self._design_accent),
            ("Number color", self._design_number),
            ("Word color", self._design_word),
            ("Panel color", self._design_panel),
            ("Font", self._design_font_combo),
            ("Seal text", self._seal_text),
            ("Text on the stone", self._stone_text),
            ("Skull picture", self._part_images["skull"]),
            *((f"{label} picture", self._part_images[part]) for part, label in PARTS),
        ):
            design_form.addRow(label, widget)
        design_note = QLabel(
            "Only the settings that work with the chosen design are shown, here and below. "
            "A picture with a see-through background (PNG) fits best. OBS shows the same."
        )
        design_note.setObjectName("Muted")
        design_note.setWordWrap(True)
        design_form.addRow(design_note)
        self._design_combo.currentIndexChanged.connect(self._on_design_chosen)
        layout.addWidget(design_group)

        overlay_group = QGroupBox("Background")
        overlay_form = QFormLayout(overlay_group)
        self._bg_mode_combo = QComboBox()
        for mode, label in _BG_MODES:
            self._bg_mode_combo.addItem(label, userData=mode)
        overlay_form.addRow("Background", self._bg_mode_combo)
        self._design_bg_combo = QComboBox()
        for mode, label in _DESIGN_BG_MODES:
            self._design_bg_combo.addItem(label, userData=mode)
        overlay_form.addRow("Behind the design", self._design_bg_combo)
        self._card_color = _ColorChoice("Overlay Card Color", default_label="Default")
        overlay_form.addRow("Card color", self._card_color)
        self._overlay_image = _ImageChoice("Overlay Background")
        overlay_form.addRow("Image", self._overlay_image)
        self._opacity_spin = QDoubleSpinBox()
        self._opacity_spin.setRange(0.1, 1.0)
        self._opacity_spin.setSingleStep(0.05)
        self._opacity_spin.setToolTip(
            "Of the card or image; with nothing behind a design, of the whole design. "
            "Green screen is always solid."
        )
        overlay_form.addRow("Opacity", self._opacity_spin)
        self._radius_spin = QSpinBox()
        self._radius_spin.setRange(0, 40)
        self._radius_spin.setSuffix(" px")
        overlay_form.addRow("Corner roundness", self._radius_spin)
        self._border_check = QCheckBox("Thin border around the card")
        overlay_form.addRow(self._border_check)
        self._padding_spin = QSpinBox()
        self._padding_spin.setRange(0, 60)
        self._padding_spin.setSuffix(" px")
        overlay_form.addRow("Space inside the card", self._padding_spin)
        transparent_note = QLabel(
            "Transparent shows just the text over your game. For OBS, Green screen "
            "keys out cleanest."
        )
        transparent_note.setObjectName("Muted")
        transparent_note.setWordWrap(True)
        overlay_form.addRow(transparent_note)
        self._transparent_note = transparent_note
        layout.addWidget(overlay_group)

        text_group = QGroupBox("Text")
        text_form = QFormLayout(text_group)
        self._overlay_font_combo = _font_combo("Default font")
        text_form.addRow("Font", self._overlay_font_combo)
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(10, 96)
        text_form.addRow("Number size", self._font_size_spin)
        color_row = QHBoxLayout()
        self._color_button = QPushButton()
        self._color_button.setFixedWidth(90)
        self._color_button.clicked.connect(self._pick_color)
        color_row.addWidget(self._color_button)
        color_row.addStretch()
        text_form.addRow("Number color", color_row)
        self._secondary_color = _ColorChoice("Overlay Text Color", default_label="Auto")
        text_form.addRow("Other text color", self._secondary_color)
        self._number_color_row = color_row
        self._text_edge_combo = QComboBox()
        for value, label in TEXT_EDGES:
            self._text_edge_combo.addItem(label, userData=value)
        self._text_edge_combo.setToolTip("Keeps light text readable over bright game scenes.")
        text_form.addRow("Text edge", self._text_edge_combo)
        self._count_label_edit = QLineEdit()
        self._count_label_edit.setPlaceholderText("Empty: just the number")
        self._count_label_edit.setMaxLength(24)
        self._count_label_edit.setToolTip('The word next to the number, e.g. "DEATH - 12".')
        text_form.addRow("Death word", self._count_label_edit)
        self._word_position_combo = QComboBox()
        self._word_position_combo.addItem("Before the number  (DEATH - 12)", userData="false")
        self._word_position_combo.addItem("After the number  (12 DEATHS)", userData="true")
        text_form.addRow("Word goes", self._word_position_combo)
        self._separator_combo = QComboBox()
        for value, label in SEPARATORS:
            self._separator_combo.addItem(label, userData=value)
        text_form.addRow("Between word and number", self._separator_combo)
        self._word_color = _ColorChoice("Death Word Color", default_label="Same as number")
        text_form.addRow("Death word color", self._word_color)
        self._word_size_spin = QSpinBox()
        self._word_size_spin.setRange(30, 200)
        self._word_size_spin.setSingleStep(10)
        self._word_size_spin.setSuffix(" % of the number")
        text_form.addRow("Death word size", self._word_size_spin)
        self._bold_check = QCheckBox("Bold count")
        text_form.addRow(self._bold_check)
        self._spacing_spin = QSpinBox()
        self._spacing_spin.setRange(-4, 20)
        self._spacing_spin.setSuffix(" px")
        text_form.addRow("Letter spacing", self._spacing_spin)
        self._skull_size_spin = QSpinBox()
        self._skull_size_spin.setRange(50, 300)
        self._skull_size_spin.setSingleStep(10)
        self._skull_size_spin.setSuffix(" % of the number")
        text_form.addRow("Skull size", self._skull_size_spin)
        self._align_combo = QComboBox()
        for value, label in _ALIGN_LABELS:
            self._align_combo.addItem(label, userData=value)
        text_form.addRow("Alignment", self._align_combo)
        self._look_forms = (design_form, overlay_form, text_form)
        layout.addWidget(text_group)

        show_group = QGroupBox("Show")
        show_grid = QGridLayout(show_group)
        show_grid.setColumnStretch(4, 1)
        self._show_game_check = QCheckBox("Game name")
        self._show_boss_check = QCheckBox("Boss name")
        self._show_stats_check = QCheckBox("Session • All-time line")
        self._show_skull_check = QCheckBox("Skull badge (it evolves every 10 deaths)")
        self._show_caption_check = QCheckBox("What it counts, and the skull's rank")
        self._own_line_edit = QLineEdit()
        self._own_line_edit.setPlaceholderText("e.g. {game} - try {deaths}")
        self._own_line_edit.setMaxLength(80)
        self._own_line_edit.setToolTip(
            "Words in { } are filled in: {game} {boss} {deaths} {session} {boss_deaths} {total}. "
            "Empty: no line of your own."
        )
        for column, title in enumerate(("", "Place", "Size", "Color")):
            heading = QLabel(title)
            heading.setObjectName("Muted")
            show_grid.addWidget(heading, 0, column)
        self._line_controls: dict[str, tuple[QComboBox, QSpinBox, _ColorChoice]] = {}
        for row, (line, widget, label) in enumerate((
            ("game", self._show_game_check, "Game name"),
            ("boss", self._show_boss_check, "Boss name"),
            ("caption", self._show_caption_check, "What it counts"),
            ("stats", self._show_stats_check, "Session line"),
            ("own", self._own_line_edit, "Your own line"),
        ), start=1):
            place = QComboBox()
            place.addItem("Above", userData="above")
            place.addItem("Below", userData="below")
            place.setAccessibleName(f"{label}: place")
            size = QSpinBox()
            size.setRange(50, 250)
            size.setSingleStep(10)
            size.setSuffix(" %")
            size.setAccessibleName(f"{label}: size")
            color = _ColorChoice(f"{label} Color", default_label="Auto")
            if line == "own":  # its text needs the whole width
                show_grid.addWidget(widget, row + 1, 0, 1, 4)
                widget = QLabel(label)
            for column, control in enumerate((widget, place, size, color)):
                show_grid.addWidget(control, row, column)
            self._line_controls[line] = (place, size, color)
        show_grid.addWidget(self._show_skull_check, 7, 0, 1, 4)
        layout.addWidget(show_group)

        effect_group = QGroupBox("When You Die")
        effect_form = QFormLayout(effect_group)
        self._effect_combo = QComboBox()
        for value, label in EFFECTS:
            self._effect_combo.addItem(label, userData=value)
        self._effect_speed_combo = QComboBox()
        for value, label in SPEEDS:
            self._effect_speed_combo.addItem(label, userData=value)
        self._play_effect = QPushButton("Play It")
        self._play_effect.setToolTip("Shows it on your overlay, if that's on, and in the preview.")
        self._play_effect.clicked.connect(self._show_effect)
        effect_form.addRow("Effect", self._effect_combo)
        effect_form.addRow("Speed", self._effect_speed_combo)
        effect_form.addRow(self._play_effect)
        layout.addWidget(effect_group)

        window_group = QGroupBox("Window")
        window_layout = QVBoxLayout(window_group)
        self._always_on_top_check = QCheckBox("Always on top of other windows")
        self._locked_check = QCheckBox("Lock position (can't be dragged by accident)")
        self._click_through_check = QCheckBox(
            "Click-through: clicks go to the game underneath"
        )
        self._click_through_check.setToolTip(
            "While on, the overlay can't be dragged or right-clicked. Turn it off here "
            "or from the tray icon's menu."
        )
        for check in (self._always_on_top_check, self._locked_check, self._click_through_check):
            window_layout.addWidget(check)
        layout.addWidget(window_group)
        layout.addStretch()
        return self._scrolling(page)

    @staticmethod
    def _scrolling(page: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(page)
        return scroll

    # ----------------------------------------------------------------
    # Live preview
    # ----------------------------------------------------------------
    def _connect_preview(self) -> None:
        """Every look control previews on change (connected after loading the values)."""
        self._overlay_image.changed.connect(self._show_chosen_image)
        self._gallery.theme_changed.connect(self._schedule_preview)
        for combo in (
            self._ui_font_combo,
            self._counter_source_combo,
            self._bg_mode_combo,
            self._overlay_font_combo,
            self._design_combo,
            self._design_font_combo,
            self._design_bg_combo,
            self._text_edge_combo,
        ):
            combo.currentIndexChanged.connect(self._schedule_preview)
        self._align_combo.currentIndexChanged.connect(self._schedule_preview)
        self._design_editor.changed.connect(self._schedule_preview)
        for combo in (self._effect_combo, self._effect_speed_combo):
            combo.currentIndexChanged.connect(self._schedule_preview)
        for edit in (self._count_label_edit, self._seal_text, self._stone_text):
            edit.textChanged.connect(self._schedule_preview)
        for combo in (self._word_position_combo, self._separator_combo):
            combo.currentIndexChanged.connect(self._schedule_preview)
        self._word_color.changed.connect(self._schedule_preview)
        for spin in (
            self._word_size_spin, self._spacing_spin, self._skull_size_spin, self._padding_spin
        ):
            spin.valueChanged.connect(self._schedule_preview)
        self._bold_check.toggled.connect(self._schedule_preview)
        for choice in (
            self._ui_text_color,
            self._ui_counter_color,
            self._card_color,
            self._secondary_color,
            self._ui_bg_image,
            self._overlay_image,
            self._design_accent,
            self._design_number,
            self._design_word,
            self._design_panel,
            *self._part_images.values(),
        ):
            choice.changed.connect(self._schedule_preview)
        self._ui_bg_dim.valueChanged.connect(self._schedule_preview)
        self._artwork_check.toggled.connect(self._schedule_preview)
        self._opacity_spin.valueChanged.connect(self._schedule_preview)
        self._radius_spin.valueChanged.connect(self._schedule_preview)
        self._font_size_spin.valueChanged.connect(self._schedule_preview)
        for check in (
            self._show_game_check,
            self._show_boss_check,
            self._show_stats_check,
            self._show_skull_check,
            self._show_caption_check,
            self._border_check,
        ):
            check.toggled.connect(self._schedule_preview)
        self._own_line_edit.textChanged.connect(self._schedule_preview)
        for place, size, color in self._line_controls.values():
            place.currentIndexChanged.connect(self._schedule_preview)
            size.valueChanged.connect(self._schedule_preview)
            color.changed.connect(self._schedule_preview)
        self._update_overlay_preview()

    def _show_chosen_image(self) -> None:
        """Choosing a background image also turns it on."""
        if self._overlay_image.path() and not self._loading:
            drawn = is_design(self._form_design)
            _select_data(self._design_bg_combo if drawn else self._bg_mode_combo, "image")

    def _show_design_rows(self, *_args) -> None:
        """Only the rows that do something in the chosen design."""
        design = self._form_design
        drawn = is_design(design)
        parts = swappable_parts(design)
        design_form, overlay_form, text_form = self._look_forms
        for widget in (self._design_accent, self._design_number, self._design_word,
                       self._design_font_combo):
            design_form.setRowVisible(widget, drawn)
        design_form.setRowVisible(self._design_panel, has_panel(design))
        design_form.setRowVisible(self._seal_text, "seal" in parts)
        design_form.setRowVisible(self._stone_text, design == "tombstone")
        for part, choice in self._part_images.items():
            design_form.setRowVisible(choice, part == "skull" or part in parts)
        overlay_form.setRowVisible(self._bg_mode_combo, not drawn)
        overlay_form.setRowVisible(self._design_bg_combo, drawn)
        overlay_form.setRowVisible(self._transparent_note, not drawn)
        for row in (self._overlay_font_combo, self._number_color_row, self._word_position_combo,
                    self._separator_combo, self._word_color, self._word_size_spin,
                    self._bold_check, self._spacing_spin, self._skull_size_spin):
            text_form.setRowVisible(row, not drawn)

    def _schedule_preview(self, *_args) -> None:
        if self._loading:
            return
        self._dirty_timer.start()  # colours, images and themes change looks too
        self._update_overlay_preview()
        self._preview_timer.start()

    def _send_preview(self) -> None:
        self.previewed = True
        self.preview_changed.emit(self._look_values())

    def _update_overlay_preview(self) -> None:
        preview = self._overlay_preview
        preview.apply_display_settings(
            Settings({**self._prefs.stored(), **self._look_values()}))
        size = QSize(280, 150)
        if is_design(preview.design):  # its own shape, with its lines
            size = QSize(*preview.look.design_size).scaled(
                420, 300, Qt.AspectRatioMode.KeepAspectRatio)
        else:  # a big number needs more room, up to a point
            size = size.expandedTo(preview.layout().sizeHint()).boundedTo(QSize(520, 320))
        preview.setFixedSize(size)
        self._design_editor.refresh()

    def _look_values(self) -> dict[str, str]:
        """The look settings as the form has them now (strings, like the settings table)."""
        look = self._form_look()
        return {
            SETTING_THEME: self._gallery.theme(),
            SETTING_UI_TEXT_COLOR: self._ui_text_color.color(),
            SETTING_UI_COUNTER_COLOR: self._ui_counter_color.color(),
            SETTING_UI_FONT: self._ui_font_combo.currentData() or "",
            SETTING_UI_BG_IMAGE: self._ui_bg_image.path(),
            SETTING_UI_BG_DIM: str(self._ui_bg_dim.value()),
            SETTING_GAME_ARTWORK: "true" if self._artwork_check.isChecked() else "false",
            SETTING_OVERLAY_COUNTER_SOURCE: self._counter_source_combo.currentData(),
            SETTING_OVERLAY_DESIGN: self._form_design,
            SETTING_OVERLAY_LOOK: self._slot if looks.saved_name(self._slot) else "",
            SETTING_OVERLAY_LOOKS: looks.dump(self._all_looks()),
            **look,
        }

    @property
    def _form_design(self) -> str:
        return self._looks[self._slot].design

    def _all_looks(self) -> dict[str, looks.Look]:
        """Every slot's look, with the form's changes in the chosen one."""
        shown = looks.Look(self._form_design, looks.whole(self._form_look()))
        return {**self._looks, self._slot: shown}

    def _form_look(self) -> dict[str, str]:
        """The chosen design's own look (``looks.LOOK_KEYS``) as the form has it."""

        def flag(check: QCheckBox) -> str:
            return "true" if check.isChecked() else "false"

        return {
            SETTING_OVERLAY_CARD_COLOR: self._card_color.color(),
            SETTING_OVERLAY_BG_IMAGE: self._overlay_image.path(),
            SETTING_OVERLAY_CORNER_RADIUS: str(self._radius_spin.value()),
            SETTING_OVERLAY_FONT: self._overlay_font_combo.currentData() or "",
            SETTING_OVERLAY_SECONDARY_COLOR: self._secondary_color.color(),
            SETTING_OVERLAY_TEXT_OUTLINE: self._text_edge_combo.currentData(),
            SETTING_OVERLAY_BG_MODE: self._bg_mode_combo.currentData(),
            SETTING_OVERLAY_DESIGN_ACCENT: self._design_accent.color(),
            SETTING_OVERLAY_DESIGN_NUMBER: self._design_number.color(),
            SETTING_OVERLAY_DESIGN_WORD: self._design_word.color(),
            SETTING_OVERLAY_DESIGN_FONT: self._design_font_combo.currentData() or "",
            SETTING_OVERLAY_DESIGN_LAYOUT: self._design_editor.layout_text(),
            SETTING_OVERLAY_DESIGN_PANEL: self._design_panel.color(),
            SETTING_OVERLAY_DESIGN_BG_MODE: self._design_bg_combo.currentData(),
            SETTING_OVERLAY_SEAL_TEXT: self._seal_text.text().strip(),
            SETTING_OVERLAY_STONE_TEXT: self._stone_text.text().strip(),
            **{SETTING_OVERLAY_PICTURE_PREFIX + part: choice.path()
               for part, choice in self._part_images.items()},
            SETTING_OVERLAY_TEXT_COLOR: self._text_color,
            SETTING_OVERLAY_FONT_SIZE: str(self._font_size_spin.value()),
            SETTING_OVERLAY_OPACITY: str(self._opacity_spin.value()),
            SETTING_OVERLAY_SHOW_GAME: flag(self._show_game_check),
            SETTING_OVERLAY_SHOW_BOSS: flag(self._show_boss_check),
            SETTING_OVERLAY_SHOW_STATS: flag(self._show_stats_check),
            SETTING_OVERLAY_SHOW_SKULL: flag(self._show_skull_check),
            SETTING_OVERLAY_SHOW_CAPTION: flag(self._show_caption_check),
            SETTING_OVERLAY_BORDER: flag(self._border_check),
            SETTING_OVERLAY_COUNT_LABEL: self._count_label_edit.text().strip(),
            SETTING_OVERLAY_WORD_AFTER: self._word_position_combo.currentData(),
            SETTING_OVERLAY_SEPARATOR: self._separator_combo.currentData(),
            SETTING_OVERLAY_WORD_COLOR: self._word_color.color(),
            SETTING_OVERLAY_WORD_SIZE: str(self._word_size_spin.value()),
            SETTING_OVERLAY_NUMBER_BOLD: flag(self._bold_check),
            SETTING_OVERLAY_LETTER_SPACING: str(self._spacing_spin.value()),
            SETTING_OVERLAY_SKULL_SIZE: str(self._skull_size_spin.value()),
            SETTING_OVERLAY_PADDING: str(self._padding_spin.value()),
            SETTING_OVERLAY_ALIGN: self._align_combo.currentData(),
            SETTING_OVERLAY_EFFECT: self._effect_combo.currentData(),
            SETTING_OVERLAY_EFFECT_SPEED: self._effect_speed_combo.currentData(),
            SETTING_OVERLAY_OWN_LINE: self._own_line_edit.text().strip(),
            **{prefix + line: value
               for line, (place, size, color) in self._line_controls.items()
               for prefix, value in (
                   (SETTING_OVERLAY_LINE_PLACE_PREFIX, place.currentData()),
                   (SETTING_OVERLAY_LINE_SIZE_PREFIX, str(size.value())),
                   (SETTING_OVERLAY_LINE_COLOR_PREFIX, color.color()),
               )},
        }

    def _build_controls_page(self) -> QWidget:
        """Keyboard + controller binding per action, with record/clear buttons."""
        page = QWidget()
        layout = QVBoxLayout(page)
        intro = QLabel(
            "Click a keyboard field and press keys, or click Record and press a controller "
            "button combo (hold them, then release). Works with Xbox, PlayStation and most "
            "other controllers. Controller presses also reach the game, so a combo such as "
            "View/Share + D-pad Up is safest."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        note = _keyboard_note()
        if note:
            note_label = QLabel(note)
            note_label.setObjectName("Muted")
            note_label.setWordWrap(True)
            layout.addWidget(note_label)

        self._last_key_label = QLabel(
            "Key check: press one of your keys anywhere, even in a game. It shows here "
            "when the app receives it. Nothing shows on a laptop? Its F keys may be "
            "brightness/volume keys: hold Fn with them (or turn on Fn Lock, often Fn+Esc)."
        )
        self._last_key_label.setObjectName("Muted")
        self._last_key_label.setWordWrap(True)
        layout.addWidget(self._last_key_label)

        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setHorizontalSpacing(10)
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 2)
        for column, title in enumerate(("Action", "Keyboard", "", "Controller", "", "")):
            header = QLabel(title)
            header.setStyleSheet("font-weight: 600;")
            grid.addWidget(header, 0, column)

        self._key_edits: dict[str, QKeySequenceEdit] = {}
        self._pad_labels: dict[str, QLabel] = {}
        self._record_buttons: dict[str, QPushButton] = {}
        self._pad_values: dict[str, str] = {}
        for row, (action, label, _setting, _default) in enumerate(CONTROL_ACTIONS, start=1):
            grid.addWidget(QLabel(label), row, 0)

            key_edit = QKeySequenceEdit()
            key_edit.setMinimumHeight(34)
            key_edit.setMaximumSequenceLength(1)
            key_edit.keySequenceChanged.connect(self._refresh_conflicts)
            self._key_edits[action] = key_edit
            grid.addWidget(key_edit, row, 1)
            clear_key = QPushButton()
            icons.set_icon(clear_key, "x", size=14)
            clear_key.setToolTip("Remove this key")
            clear_key.setFixedSize(36, 34)
            clear_key.setStyleSheet("padding: 0;")
            clear_key.clicked.connect(key_edit.clear)
            grid.addWidget(clear_key, row, 2)

            pad_label = QLabel()
            pad_label.setMinimumWidth(170)
            pad_label.setWordWrap(True)  # long combos wrap instead of being cut off
            self._pad_labels[action] = pad_label
            grid.addWidget(pad_label, row, 3)
            record = QPushButton("Record")
            record.setMinimumHeight(34)
            record.clicked.connect(lambda _=False, a=action: self._start_recording(a))
            self._record_buttons[action] = record
            grid.addWidget(record, row, 4)
            clear_pad = QPushButton()
            icons.set_icon(clear_pad, "x", size=14)
            clear_pad.setToolTip("Remove this controller button")
            clear_pad.setFixedSize(36, 34)
            clear_pad.setStyleSheet("padding: 0;")
            clear_pad.clicked.connect(lambda _=False, a=action: self._set_pad(a, ""))
            grid.addWidget(clear_pad, row, 5)
        layout.addLayout(grid)

        self._conflict_label = QLabel()
        self._conflict_label.setWordWrap(True)
        layout.addWidget(self._conflict_label)

        bottom = QHBoxLayout()
        self._pad_status = QLabel()
        self._pad_status.setObjectName("Muted")
        self._pad_status.setStyleSheet("font-size: 11px;")
        reset = QPushButton("Reset to Defaults")
        reset.clicked.connect(self._reset_controls)
        bottom.addWidget(self._pad_status, 1)
        bottom.addWidget(reset)
        layout.addLayout(bottom)
        layout.addStretch()

        if self._gamepad is not None:
            self._gamepad.combo_recorded.connect(self._on_combo_recorded)
            self._gamepad.connection_changed.connect(self._update_pad_status)
        self._update_pad_status()
        # Scrolls like the other tabs: 14 rows squeezed into the window cut the
        # key boxes in half.
        return self._scrolling(page)

    def show_key_received(self, text: str) -> None:
        """The main window got a key press: proof the key reaches the app."""
        self._last_key_label.setText(text)

    # ----------------------------------------------------------------
    # Controller binding helpers
    # ----------------------------------------------------------------
    def _update_pad_status(self, _connected: bool | None = None) -> None:
        if self._gamepad is None or not controllers_supported():
            text = "Controllers aren't supported on this system yet."
        elif self._gamepad.connected:
            text = "Controller connected"
        else:
            text = "No controller detected: connect one to record combos."
        self._pad_status.setText(text)

    def _set_pad(self, action: str, combo: str) -> None:
        self._pad_values[action] = combo
        self._pad_labels[action].setText(combo_label(combo) or "Not set")
        self._pad_labels[action].setToolTip(combo_label(combo))
        self._refresh_conflicts()
        self._dirty_timer.start()

    def _start_recording(self, action: str) -> None:
        if self._gamepad is None or not self._gamepad.connected:
            QMessageBox.information(
                self, "No Controller", "Connect a controller first, then click Record."
            )
            return
        self._recording_action = action
        for name, button in self._record_buttons.items():
            button.setEnabled(name == action)
        self._record_buttons[action].setText("Press…")
        self._pad_labels[action].setText("Hold the buttons, then release")
        self._gamepad.start_recording()

    def _on_combo_recorded(self, combo: str) -> None:
        action = self._recording_action
        if action is None:
            return
        self._recording_action = None
        self._set_pad(action, combo)
        for button in self._record_buttons.values():
            button.setEnabled(True)
            button.setText("Record")

    def _reset_controls(self) -> None:
        for action, _label, _setting, default in CONTROL_ACTIONS:
            self._key_edits[action].setKeySequence(QKeySequence(default))
            self._set_pad(action, "")

    def done(self, result: int) -> None:  # noqa: D102 - stop recording on close
        if self._gamepad is not None:
            self._gamepad.cancel_recording()
            try:
                self._gamepad.combo_recorded.disconnect(self._on_combo_recorded)
                self._gamepad.connection_changed.disconnect(self._update_pad_status)
            except (RuntimeError, TypeError):
                pass
        super().done(result)

    def _key_available(self, key: str) -> bool:
        """Cached probe: is a keyboard combo free of other programs' hotkeys?"""
        if self._hotkeys is None:
            return True
        if key not in self._availability:
            self._availability[key] = self._hotkeys.key_available(key)
        return self._availability[key]

    def _current_conflicts(self) -> list[Conflict]:
        keys = {a: e.keySequence().toString().lower() for a, e in self._key_edits.items()}
        labels = {action: label for action, label, _s, _d in CONTROL_ACTIONS}
        return find_conflicts(keys, self._pad_values, labels, self._key_available)

    def _refresh_conflicts(self) -> None:
        """Highlight problem bindings and explain them under the table, live."""
        if not hasattr(self, "_conflict_label"):
            return  # still building the page
        conflicts = self._current_conflicts()
        worst: dict[tuple[str, str], str] = {}
        for c in conflicts:
            if worst.get((c.action, c.kind)) != ERROR:
                worst[(c.action, c.kind)] = c.severity
        light = bool(dashboard.color("light"))  # readable shades on a light theme
        red, amber, green = ("#cc1734", "#a3620a", "#157a41") if light else (
            "#ff4d4d", "#f0a030", "#43b581")
        colors = {ERROR: red, WARNING: amber}
        for action, edit in self._key_edits.items():
            severity = worst.get((action, "keyboard"))
            edit.setStyleSheet(f"border: 2px solid {colors[severity]};" if severity else "")
        for action, label in self._pad_labels.items():
            severity = worst.get((action, "controller"))
            label.setStyleSheet(f"color: {colors[severity]};" if severity else "")
        labels = {action: name for action, name, _s, _d in CONTROL_ACTIONS}
        lines = [
            f"{'Error' if c.severity == ERROR else 'Warning'}: {labels[c.action]}: {c.message}"
            for c in conflicts
        ]
        self._conflict_label.setText("\n".join(lines) or "No conflicts")
        self._conflict_label.setStyleSheet(
            f"color: {red};" if has_errors(conflicts)
            else f"color: {amber};" if conflicts else f"color: {green};"
        )

    def _update_color_button(self) -> None:
        self._color_button.setText(self._text_color)
        self._color_button.setStyleSheet(
            f"background-color: {self._text_color}; "
            f"color: {_readable_on(self._text_color)}; font-weight: 600;"
        )

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._text_color), self, "Overlay Counter Color")
        if color.isValid():
            self._text_color = color.name()
            self._update_color_button()
            self._schedule_preview()

    def _browse_deaths_txt(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "deaths.txt Location", "deaths.txt", "Text Files (*.txt)"
        )
        if path:
            self._deaths_txt_path.setText(path)

    # ----------------------------------------------------------------
    # Data binding
    # ----------------------------------------------------------------
    def _load_current_values(self) -> None:
        self._loaded_settings = self._prefs.stored()
        settings = self._prefs
        self._loading = True
        self._looks = looks.remembered(settings)
        self._slot = looks.slot(settings)
        game = settings.get(SETTING_LAST_GAME_ID)
        self._game = self._database.get_game(int(game)) if game.isdigit() else None
        self._game_slot = settings.get(GAME_LOOK, self._game["id"]) if self._game else ""
        self._list_looks()
        self._load_look(settings)
        self._show_design_rows()
        self._loading = False

        self._gallery.set_theme(settings.get(SETTING_THEME))
        self._ui_text_color.set_color(settings.get(SETTING_UI_TEXT_COLOR))
        self._ui_counter_color.set_color(settings.get(SETTING_UI_COUNTER_COLOR))
        _select_data(self._ui_font_combo, settings.get(SETTING_UI_FONT))
        self._ui_bg_image.set_path(settings.get(SETTING_UI_BG_IMAGE))
        self._ui_bg_dim.setValue(settings.get(SETTING_UI_BG_DIM))
        self._artwork_check.setChecked(settings.get(SETTING_GAME_ARTWORK))
        self._confirm_close_check.setChecked(
            settings.get(SETTING_CONFIRM_CLOSE)
        )
        self._minimize_tray_check.setChecked(
            settings.get(SETTING_MINIMIZE_TO_TRAY)
        )
        self._start_with_windows_check.setChecked(startup.is_enabled())
        self._check_updates_check.setChecked(
            settings.get(SETTING_CHECK_UPDATES)
        )
        self._language_combo.setCurrentIndex(
            max(0, self._language_combo.findData(settings.get(SETTING_LANGUAGE)))
        )
        for key, check in (*self._boss_checks.items(), *self._feature_checks.items()):
            check.setChecked(settings.get(key))

        _select_data(
            self._counter_source_combo,
            settings.get(SETTING_OVERLAY_COUNTER_SOURCE),
        )
        self._always_on_top_check.setChecked(
            settings.get(SETTING_OVERLAY_ALWAYS_ON_TOP)
        )
        self._locked_check.setChecked(settings.get(SETTING_OVERLAY_LOCKED))
        self._click_through_check.setChecked(
            settings.get(SETTING_OVERLAY_CLICK_THROUGH)
        )

        self._deaths_txt_check.setChecked(
            settings.get(SETTING_DEATHS_TXT_ENABLED)
        )
        self._deaths_txt_path.setText(settings.get(SETTING_DEATHS_TXT_PATH))
        self._deaths_txt_template.setText(
            settings.get(SETTING_DEATHS_TXT_TEMPLATE)
        )

        for action, _label, setting_key, _default in CONTROL_ACTIONS:
            self._key_edits[action].setKeySequence(QKeySequence(settings.get(setting_key)))
            self._set_pad(action, settings.get(pad_setting(action)))

    def _load_look(self, settings: Settings) -> None:
        """Show one look in the overlay page's controls."""
        self._card_color.set_color(settings.get(SETTING_OVERLAY_CARD_COLOR))
        self._overlay_image.set_path(settings.get(SETTING_OVERLAY_BG_IMAGE))
        self._radius_spin.setValue(settings.get(SETTING_OVERLAY_CORNER_RADIUS))
        _select_data(self._overlay_font_combo, settings.get(SETTING_OVERLAY_FONT))
        self._secondary_color.set_color(settings.get(SETTING_OVERLAY_SECONDARY_COLOR))
        _select_data(self._text_edge_combo, settings.get(SETTING_OVERLAY_TEXT_OUTLINE))
        _select_data(self._bg_mode_combo, settings.get(SETTING_OVERLAY_BG_MODE))
        self._design_accent.set_color(settings.get(SETTING_OVERLAY_DESIGN_ACCENT))
        self._design_number.set_color(settings.get(SETTING_OVERLAY_DESIGN_NUMBER))
        self._design_word.set_color(settings.get(SETTING_OVERLAY_DESIGN_WORD))
        _select_data(self._design_font_combo, settings.get(SETTING_OVERLAY_DESIGN_FONT))
        self._design_editor.set_layout_text(settings.get(SETTING_OVERLAY_DESIGN_LAYOUT))
        self._design_panel.set_color(settings.get(SETTING_OVERLAY_DESIGN_PANEL))
        _select_data(self._design_bg_combo, settings.get(SETTING_OVERLAY_DESIGN_BG_MODE))
        self._seal_text.setText(settings.get(SETTING_OVERLAY_SEAL_TEXT))
        self._stone_text.setText(settings.get(SETTING_OVERLAY_STONE_TEXT))
        for part, choice in self._part_images.items():
            choice.set_path(settings.get(SETTING_OVERLAY_PICTURE_PREFIX + part))
        self._text_color = settings.get(SETTING_OVERLAY_TEXT_COLOR) or "#ff4d4d"
        self._update_color_button()
        self._font_size_spin.setValue(settings.get(SETTING_OVERLAY_FONT_SIZE))
        self._opacity_spin.setValue(settings.get(SETTING_OVERLAY_OPACITY))
        self._show_game_check.setChecked(settings.get(SETTING_OVERLAY_SHOW_GAME))
        self._show_boss_check.setChecked(settings.get(SETTING_OVERLAY_SHOW_BOSS))
        self._show_stats_check.setChecked(
            settings.get(SETTING_OVERLAY_SHOW_STATS)
        )
        self._show_skull_check.setChecked(
            settings.get(SETTING_OVERLAY_SHOW_SKULL)
        )
        self._show_caption_check.setChecked(
            settings.get(SETTING_OVERLAY_SHOW_CAPTION)
        )
        self._border_check.setChecked(settings.get(SETTING_OVERLAY_BORDER))
        self._count_label_edit.setText(settings.get(SETTING_OVERLAY_COUNT_LABEL))
        word_after = settings.get(SETTING_OVERLAY_WORD_AFTER)
        _select_data(self._word_position_combo, "true" if word_after else "false")
        _select_data(self._separator_combo, settings.get(SETTING_OVERLAY_SEPARATOR))
        self._word_color.set_color(settings.get(SETTING_OVERLAY_WORD_COLOR))
        for spin, key in (
            (self._word_size_spin, SETTING_OVERLAY_WORD_SIZE),
            (self._spacing_spin, SETTING_OVERLAY_LETTER_SPACING),
            (self._skull_size_spin, SETTING_OVERLAY_SKULL_SIZE),
            (self._padding_spin, SETTING_OVERLAY_PADDING),
        ):
            spin.setValue(settings.get(key))
        self._bold_check.setChecked(settings.get(SETTING_OVERLAY_NUMBER_BOLD))
        _select_data(self._align_combo, settings.get(SETTING_OVERLAY_ALIGN))
        _select_data(self._effect_combo, settings.get(SETTING_OVERLAY_EFFECT))
        _select_data(self._effect_speed_combo, settings.get(SETTING_OVERLAY_EFFECT_SPEED))
        self._own_line_edit.setText(settings.get(SETTING_OVERLAY_OWN_LINE))
        for line, (place, size, color) in self._line_controls.items():
            _select_data(place, settings.get(SETTING_OVERLAY_LINE_PLACE_PREFIX + line))
            size.setValue(settings.get(SETTING_OVERLAY_LINE_SIZE_PREFIX + line))
            color.set_color(settings.get(SETTING_OVERLAY_LINE_COLOR_PREFIX + line))

    def _on_design_chosen(self, *_args) -> None:
        """Another design: its own look comes out, this one's is kept for later."""
        if self._loading:
            return
        self._looks = self._all_looks()
        self._wear(self._design_combo.currentData())

    def _wear(self, slot: str) -> None:
        """Show slot ``slot``'s look in the form."""
        self._slot = slot
        self._loading = True  # one preview at the end, not one per control
        self._load_look(Settings(self._looks[self._slot].values))
        self._list_looks()
        self._loading = False
        self._show_design_rows()
        self._schedule_preview()

    def _list_looks(self) -> None:
        """The designs and saved looks to choose from, and what can be done with this one."""
        saved = [(looks.saved_name(slot), slot) for slot in self._looks if looks.saved_name(slot)]
        self._design_combo.blockSignals(True)
        self._design_combo.clear()
        for value, label in (*DESIGNS, *((slot, name) for name, slot in saved)):
            self._design_combo.addItem(label, userData=value)
        _select_data(self._design_combo, self._slot)
        self._design_combo.blockSignals(False)
        self._design_picker.show_looks([(name, self._looks[slot]) for name, slot in saved])
        self._delete_look.setVisible(bool(looks.saved_name(self._slot)))
        self._game_look_check.setVisible(self._game is not None)
        if self._game is not None:
            name = str(self._game["name"]).replace("&", "&&")
            self._game_look_check.setText(f"Always use this look for {name}")
            self._game_look_check.setChecked(self._game_slot == self._slot)

    def _show_effect(self) -> None:
        if self._preview_timer.isActive():  # a change not shown yet: that first
            self._preview_timer.stop()
            self._send_preview()
        self._overlay_preview.play_effect()
        self.effect_requested.emit()

    def _use_for_game(self, on: bool) -> None:
        self._game_slot = self._slot if on else ""

    def _save_as_look(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Save as My Look", "Name:", text=looks.saved_name(self._slot))
        name = looks.clean_name(name)
        if not ok or not name:
            return
        slot = looks.saved_slot(name)
        if slot in self._looks and slot != self._slot and not self._confirmed(
                "Replace Look", f"Replace your look “{name}” with this one?"):
            return
        self._keep_look(slot, self._all_looks()[self._slot])

    def _keep_look(self, slot: str, look: looks.Look) -> None:
        """Add a look and show it. Like every change here, it's kept by Save."""
        self._looks = {**self._all_looks(), slot: look}
        self._wear(slot)

    def _remove_look(self) -> None:
        name = looks.saved_name(self._slot)
        if not name or not self._confirmed("Delete Look", f"Delete your look “{name}”?"):
            return
        design = self._form_design
        if self._game_slot == self._slot:
            self._game_slot = ""
        del self._looks[self._slot]
        self._wear(design)

    def _share_look(self) -> None:
        name = looks.saved_name(self._slot) or self._design_combo.currentText()
        plain = "".join(c for c in name if c.isalnum() or c in " -_").strip() or "look"
        path, _ = QFileDialog.getSaveFileName(
            self, "Share This Look", f"{plain}.dudclook", look_file.FILE_FILTER)
        if path:
            try:
                look_file.save_look(Path(path), name, self._all_looks()[self._slot])
            except OSError as exc:
                QMessageBox.warning(self, "Share This Look", f"Couldn't save the file: {exc}")

    def _add_look(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Add a Look", "", look_file.FILE_FILTER)
        if not path:
            return
        try:
            name, look = look_file.open_look(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Add a Look", str(exc))
            return
        slot, number = looks.saved_slot(name), 2
        while slot in self._looks:  # never over one of the player's own
            slot, number = looks.saved_slot(f"{name} {number}"), number + 1
        self._keep_look(slot, look)

    def _confirmed(self, title: str, question: str) -> bool:
        return QMessageBox.question(self, title, question) == QMessageBox.StandardButton.Yes

    def _save(self) -> None:
        if self._apply() and not self._embedded:
            self.accept()

    def _apply(self) -> bool:
        """Save every setting and notify the main window; False if Controls has errors."""
        errors = [c for c in self._current_conflicts() if c.severity == ERROR]
        if errors:
            QMessageBox.warning(
                self, "Fix Controls First", "\n".join(c.message for c in errors)
            )
            return False
        before = self._prefs.stored()
        slot_before = looks.slot(self._prefs)
        for key, value in self._look_values().items():
            self._prefs.set(key, value)
        if self._game is not None:
            if (self._game_slot and not self._prefs.get(GAME_LOOK, self._game["id"])
                    and not self._prefs.get(SETTING_OVERLAY_USUAL_LOOK)):
                self._prefs.set(SETTING_OVERLAY_USUAL_LOOK, slot_before)  # for the other games
            self._prefs.set(GAME_LOOK, self._game_slot, self._game["id"])
        self._prefs.set(SETTING_MINIMIZE_TO_TRAY, self._minimize_tray_check.isChecked())
        self._prefs.set(SETTING_CONFIRM_CLOSE, self._confirm_close_check.isChecked())
        if startup.startup_supported():
            try:
                startup.set_enabled(self._start_with_windows_check.isChecked())
            except OSError as exc:
                QMessageBox.warning(self, login_item_label(), f"Couldn't update it: {exc}")
        self._prefs.set(SETTING_CHECK_UPDATES, self._check_updates_check.isChecked())
        language = self._language_combo.currentData() or "en"
        if language != self._prefs.get(SETTING_LANGUAGE):
            self._prefs.set(SETTING_LANGUAGE, language)
            QMessageBox.information(
                self, "Language", "The new language shows the next time you start the app."
            )
        for key, check in self._boss_checks.items():
            self._prefs.set(key, check.isChecked())
        for key, check in self._feature_checks.items():
            self._prefs.set(key, check.isChecked())

        self._prefs.set(SETTING_OVERLAY_ALWAYS_ON_TOP, self._always_on_top_check.isChecked())
        self._prefs.set(SETTING_OVERLAY_LOCKED, self._locked_check.isChecked())
        self._prefs.set(SETTING_OVERLAY_CLICK_THROUGH, self._click_through_check.isChecked())

        self._prefs.set(SETTING_DEATHS_TXT_ENABLED, self._deaths_txt_check.isChecked())
        self._prefs.set(SETTING_DEATHS_TXT_PATH, self._deaths_txt_path.text().strip())
        template = self._deaths_txt_template.text().strip() or "{game} - {boss}: {deaths}"
        self._prefs.set(SETTING_DEATHS_TXT_TEMPLATE, template)

        # An empty field means "unbound" for keyboard and controller alike.
        for action, _label, setting_key, _default in CONTROL_ACTIONS:
            self._prefs.set(setting_key, self._key_edits[action].keySequence().toString().lower())
            self._prefs.set(pad_setting(action), self._pad_values.get(action, ""))

        logger.info("Settings saved")
        self.settings_changed.emit()
        self.saved.emit(before)
        self.previewed = False  # what's shown is what's saved now
        self._reset_baseline()
        return True

    def reject(self) -> None:  # noqa: D102 - stop a pending preview first
        self._preview_timer.stop()
        if self._embedded:
            self.reload()  # Discard Changes
            return
        super().reject()
