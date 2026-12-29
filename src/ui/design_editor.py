"""
Move and resize the parts of a drawn design, right in the settings preview.

Drag a part in the preview (or select it and use the arrow keys); its size and
the resets are in the controls beside it. The overlay itself never changes from
a drag on it, so nothing moves by accident while playing.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from src.overlay.designs import canvas_size, is_design, part_places
from src.overlay.designs.drawing import (
    BIGGEST_PART,
    SMALLEST_PART,
    layout_text,
    parse_layout,
)
from src.overlay.overlay_window import OverlayWindow
from src.utils.constants import OVERLAY_PICTURE_HIDDEN

_ARROWS = {
    Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1),
}


class _Handles(QWidget):
    """A see-through sheet over the preview: it shows the parts' boxes and drags them."""

    def __init__(self, preview: OverlayWindow, editor: DesignEditor) -> None:
        super().__init__(preview)
        self._preview, self._editor = preview, editor
        self._hovered = ""
        self._grabbed: QPointF | None = None  # where on the canvas the mouse took the part
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Design parts: arrow keys move the selected part")

    def _on_canvas(self, position: QPointF) -> QPointF:
        back, _ok = self._preview.design_transform().inverted()
        return back.map(position)

    def _part_at(self, point: QPointF) -> str:
        """The smallest part there: the skull on the gravestone, not the gravestone."""
        hit = [(box.width() * box.height(), part)
               for part, box in self._editor.boxes().items() if box.contains(point)]
        return min(hit)[1] if hit else ""

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = self._on_canvas(event.position())
        if part := self._part_at(point):
            self._editor.select(part)
            self._grabbed = point

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = self._on_canvas(event.position())
        if self._grabbed is not None:
            step, self._grabbed = point - self._grabbed, point
            self._editor.move_part(step.x(), step.y())
            return
        hovered = self._part_at(point)
        if hovered != self._hovered:
            self._hovered = hovered
            self.setCursor(Qt.CursorShape.SizeAllCursor if hovered else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._grabbed = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = ""
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() not in _ARROWS:
            super().keyPressEvent(event)
            return
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        dx, dy = _ARROWS[event.key()]
        self._editor.move_part(dx * step, dy * step)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        to_window = self._preview.design_transform()
        for part, box in self._editor.boxes().items():
            if part not in (self._editor.part(), self._hovered):
                continue
            box = to_window.mapRect(box)
            dashed = Qt.PenStyle.SolidLine if part == self._editor.part() else Qt.PenStyle.DashLine
            for color, width in ((QColor(0, 0, 0, 150), 3.0), (QColor("#ffffff"), 1.2)):
                painter.setPen(QPen(color, width, dashed))
                painter.drawRoundedRect(box, 3, 3)
        painter.end()


class DesignEditor(QWidget):
    """
    The controls beside the preview. ``changed`` tells that a part was moved or
    resized; :meth:`layout_text` is the setting's new value.
    """

    changed = Signal()

    def __init__(self, preview: OverlayWindow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preview = preview
        self._moved: dict[str, tuple[float, float, float]] = {}
        self._handles = _Handles(preview, self)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        tip = QLabel("Drag any part in the preview, or use the arrow keys (Shift: bigger steps).")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        form.addRow(tip)
        self._part_combo = QComboBox()
        form.addRow("Part", self._part_combo)
        self._size = QSlider(Qt.Orientation.Horizontal)
        self._size.setRange(round(SMALLEST_PART * 100), round(BIGGEST_PART * 100))
        self._size.setAccessibleName("Part size")
        self._size_label = QLabel()
        self._size_label.setMinimumWidth(46)
        size_row = QHBoxLayout()
        size_row.addWidget(self._size, 1)
        size_row.addWidget(self._size_label)
        form.addRow("Size", size_row)
        buttons = QHBoxLayout()
        self._reset_part = QPushButton("Reset Part")
        self._reset_all = QPushButton("Reset All Parts")
        buttons.addWidget(self._reset_part)
        buttons.addWidget(self._reset_all)
        buttons.addStretch(1)
        form.addRow(buttons)
        self._part_combo.currentIndexChanged.connect(self._show_part)
        self._size.valueChanged.connect(self._resize_part)
        self._reset_part.clicked.connect(lambda: self._reset(self.part()))
        self._reset_all.clicked.connect(lambda: self._reset(*self._moved))

    # ----------------------------------------------------------------
    # The setting
    # ----------------------------------------------------------------
    def layout_text(self) -> str:
        return layout_text(tuple((part, *place) for part, place in self._moved.items()))

    def set_layout_text(self, text: str) -> None:
        self._moved = {part: tuple(place) for part, *place in parse_layout(text)}
        self._show_part()

    def refresh(self) -> None:
        """The preview changed: its size, design, or which parts it shows."""
        drawn = is_design(self._preview.design)
        self.setVisible(drawn)
        self._handles.setVisible(drawn)
        if not drawn:
            return
        self._handles.setGeometry(self._preview.rect())
        labels = {part: label for part, (label, _place) in self._places().items()}
        shown = [self._part_combo.itemData(i) for i in range(self._part_combo.count())]
        if list(labels) != shown:
            before = self.part()
            self._part_combo.blockSignals(True)
            self._part_combo.clear()
            for part, label in labels.items():
                self._part_combo.addItem(label, userData=part)
            self._part_combo.setCurrentIndex(
                max(0, self._part_combo.findData(before if before in labels else "number")))
            self._part_combo.blockSignals(False)
        self._show_part()

    # ----------------------------------------------------------------
    # The parts
    # ----------------------------------------------------------------
    def part(self) -> str:
        return self._part_combo.currentData() or ""

    def select(self, part: str) -> None:
        self._part_combo.setCurrentIndex(self._part_combo.findData(part))

    def _places(self) -> dict[str, tuple[str, QRectF]]:
        """The parts that are really there: not hidden, and no empty word."""
        look = self._preview.look
        return {
            part: place for part, place in part_places(look.design, look.show_skull).items()
            if look.design_style.picture(part) != OVERLAY_PICTURE_HIDDEN
            and (part != "word" or look.count_style.word or look.design == "hud")
        }

    def boxes(self) -> dict[str, QRectF]:
        """Where each part is now, on the design's canvas."""
        boxes = {}
        for part, (_label, place) in self._places().items():
            dx, dy, size = self._moved.get(part, (0, 0, 1))
            box = QRectF(0, 0, place.width() * size, place.height() * size)
            box.moveCenter(place.center() + QPointF(dx, dy))
            boxes[part] = box
        return boxes

    def move_part(self, dx: float, dy: float) -> None:
        """Move the selected part; its middle stays inside the design."""
        part = self.part()
        if part not in self._places():
            return
        middle = self._places()[part][1].center()
        width, height = canvas_size(self._preview.design)
        x, y, size = self._moved.get(part, (0, 0, 1))
        self._moved[part] = (
            min(max(x + dx, -middle.x()), width - middle.x()),
            min(max(y + dy, -middle.y()), height - middle.y()), size)
        self._after_change()

    def _resize_part(self, percent: int) -> None:
        x, y, _size = self._moved.get(self.part(), (0, 0, 1))
        self._moved[self.part()] = (x, y, percent / 100)
        self._after_change()

    def _reset(self, *parts: str) -> None:
        for part in parts:
            self._moved.pop(part, None)
        self._after_change()

    def _after_change(self) -> None:
        self._show_part()
        self.changed.emit()

    def _show_part(self, *_args) -> None:
        size = self._moved.get(self.part(), (0, 0, 1))[2]
        self._size.blockSignals(True)
        self._size.setValue(round(size * 100))
        self._size.blockSignals(False)
        self._size_label.setText(f"{round(size * 100)} %")
        self._reset_part.setEnabled(self._moved.get(self.part(), (0, 0, 1)) != (0, 0, 1))
        self._reset_all.setEnabled(bool(self.layout_text()))
        self._handles.update()
