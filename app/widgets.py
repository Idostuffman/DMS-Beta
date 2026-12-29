"""Custom Blender / SFM-style controls: ScrubField, BlenderSlider, CollapsibleSection, SegmentedToggle."""

from __future__ import annotations


from PySide6.QtCore import QElapsedTimer, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from app.theme import C


def lap(clock: QElapsedTimer) -> float:
    """Seconds since the last lap. `restart()` only gives whole milliseconds, and what it drops makes a movement 1 or 2 % slow."""
    t = clock.nsecsElapsed()
    clock.start()
    return t / 1e9


class ScrubField(QWidget):
    """Blender-style flat numeric pill: drag horizontally to scrub, click to type, double-click to reset."""

    edit_started = Signal()
    value_changed = Signal(float)
    edit_finished = Signal()

    def __init__(
        self,
        label: str = "",
        value: float = 0.0,
        min_val: float = -180.0,
        max_val: float = 180.0,
        step: float = 0.5,
        decimals: int = 1,
        suffix: str = "",
        axis_color: str | None = None,
        default_val: float = 0.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._value = float(value)
        self._min = float(min_val)
        self._max = float(max_val)
        self._step = float(step)
        self._decimals = int(decimals)
        self._suffix = suffix
        self._axis_color = QColor(axis_color) if axis_color else None
        self._default = float(default_val)

        self._dragging = False
        self._moved = False
        self._press_x = 0.0
        self._press_val = 0.0

        self.setFixedHeight(25)
        self.setMinimumWidth(72)
        self.setCursor(Qt.CursorShape.SizeHorCursor)

        self._edit = QLineEdit(self)
        self._edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._edit.hide()
        self._edit.returnPressed.connect(self._commit_edit)
        self._edit.editingFinished.connect(self._commit_edit)

    def value(self) -> float:
        return self._value

    def setValue(self, val: float) -> None:
        clamped = max(self._min, min(self._max, float(val)))
        if abs(clamped - self._value) > 1e-6:
            self._value = clamped
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._edit.setGeometry(self.rect())

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        bg = QColor("#33373a") if self.underMouse() else QColor(C["list"])
        p.setPen(QPen(QColor(C["edge"]), 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 2, 2)

        left_pad = 7
        if self._axis_color is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._axis_color)
            p.drawRoundedRect(QRectF(1.5, 3.0, 3.0, h - 6.0), 1.5, 1.5)
            left_pad = 9

        p.setFont(QFont("Segoe UI", 8.5))
        if self._label:
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(left_pad, 0, w * 0.45, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._label)

        p.setPen(QColor(C["text"]))
        val_txt = f"{self._value:.{self._decimals}f}{self._suffix}"
        p.drawText(QRectF(left_pad, 0, w - left_pad - 7, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, val_txt)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._moved = False
            self._press_x = event.position().x()
            self._press_val = self._value

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._dragging:
            return
        dx = event.position().x() - self._press_x
        if not self._moved and abs(dx) >= 3.0:
            self._moved = True
            self.edit_started.emit()
        if self._moved:
            mods = event.modifiers()
            mult = 0.1 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
            new_v = self._press_val + dx * self._step * mult
            if mods & Qt.KeyboardModifier.ControlModifier:
                new_v = round(new_v / 5.0) * 5.0
            new_v = max(self._min, min(self._max, round(new_v, self._decimals)))
            if abs(new_v - self._value) > 1e-6:
                self._value = new_v
                self.update()
                self.value_changed.emit(self._value)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging and not self._moved and event.button() == Qt.MouseButton.LeftButton:
            self._edit.setText(f"{self._value:.{self._decimals}f}")
            self._edit.show()
            self._edit.setFocus()
            self._edit.selectAll()
        elif self._moved:
            self.edit_finished.emit()
        self._dragging = False
        self._moved = False

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        self._edit.hide()
        self.edit_started.emit()
        self._value = self._default
        self.update()
        self.value_changed.emit(self._value)
        self.edit_finished.emit()

    def _commit_edit(self) -> None:
        if not self._edit.isVisible():
            return
        txt = self._edit.text().strip().removesuffix(self._suffix)
        self._edit.hide()
        try:
            v = max(self._min, min(self._max, float(txt)))
        except ValueError:
            return
        self.edit_started.emit()
        self._value = round(v, self._decimals)
        self.update()
        self.value_changed.emit(self._value)
        self.edit_finished.emit()


class BlenderSlider(QWidget):
    """Filled horizontal slider bar with label + numeric readout. Double-click resets."""

    edit_started = Signal()
    value_changed = Signal(float)
    edit_finished = Signal()

    def __init__(
        self,
        label: str,
        value: float = 0.0,
        min_val: float = 0.0,
        max_val: float = 1.0,
        decimals: int = 2,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._value = float(value)
        self._min = float(min_val)
        self._max = float(max_val)
        self._decimals = decimals
        self._dragging = False
        self.setFixedHeight(23)
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def value(self) -> float:
        return self._value

    def setValue(self, val: float) -> None:
        self._value = max(self._min, min(self._max, float(val)))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        p.setPen(QPen(QColor(C["edge"]), 1.0))
        p.setBrush(QColor(C["list"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 2, 2)

        span = max(1e-6, self._max - self._min)
        u = (self._value - self._min) / span
        if self._min < 0.0 < self._max:
            zero_u = (0.0 - self._min) / span
            x0, x1 = min(zero_u, u) * (w - 2), max(zero_u, u) * (w - 2)
            fill_rect = QRectF(1.0 + x0, 1.5, max(0.0, x1 - x0), h - 3.0)
        else:
            fill_rect = QRectF(1.0, 1.5, max(0.0, u * (w - 2)), h - 3.0)
        if fill_rect.width() > 1.0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C["select"]))
            p.drawRoundedRect(fill_rect, 1, 1)

        p.setFont(QFont("Segoe UI", 8.5))
        p.setPen(QColor(C["text"]))
        p.drawText(QRectF(8, 0, w * 0.65, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._label)
        p.setPen(QColor(C["text"]))
        p.drawText(QRectF(0, 0, w - 8, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.value_text())
        p.end()

    def value_text(self) -> str:
        return f"{self._value:.{self._decimals}f}"

    def _set_from_x(self, x: float) -> None:
        u = max(0.0, min(1.0, x / max(1.0, float(self.width()))))
        val = round(self._min + u * (self._max - self._min), self._decimals)
        if abs(val - self._value) > 1e-6:
            self._value = val
            self.update()
            self.value_changed.emit(self._value)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.edit_started.emit()
            self._set_from_x(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._set_from_x(event.position().x())

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        if self._dragging:
            self._dragging = False
            self.edit_finished.emit()

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        self.edit_started.emit()
        self._value = max(self._min, min(self._max, 0.0))
        self.update()
        self.value_changed.emit(self._value)
        self.edit_finished.emit()


class PresetSlider(QWidget):
    """SFM procedural slider: drag right to blend the preset in; it springs back when released."""

    edit_started = Signal()
    amount_changed = Signal(float)
    edit_finished = Signal()

    def __init__(self, label: str, tip: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label
        self._amount: float | None = None
        self.setFixedHeight(21)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(C["edge"]), 1.0))
        p.setBrush(QColor("#454a4d" if self.underMouse() else C["panel2"]))
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
        if self._amount is not None:
            p.fillRect(QRectF(1, 1, (w - 2) * self._amount, h - 2), QColor("#8a6a26"))
        p.setPen(QColor(C["text"]))
        text = self._label if self._amount is None else f"{self._label}  {self._amount * 100:.0f}%"
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    def _set(self, x: float) -> None:
        self._amount = max(0.0, min(1.0, x / max(1.0, float(self.width()))))
        self.update()
        self.amount_changed.emit(self._amount)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_started.emit()
            self._set(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._amount is not None:
            self._set(event.position().x())

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        if self._amount is not None:
            self._amount = None
            self.update()
            self.edit_finished.emit()


class CollapsibleSection(QWidget):
    """Borderless Blender-style accordion section with crisp chevron header."""

    def __init__(self, title: str, expanded: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._expanded = expanded

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(0)

        self._header = QPushButton(title)
        self._header.setObjectName("SectionHeader")
        self._header.setCheckable(True)
        self._header.setChecked(expanded)
        self._header.clicked.connect(self.setExpanded)
        root.addWidget(self._header)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(8, 6, 8, 8)
        self.body_layout.setSpacing(6)
        root.addWidget(self.body)

        self.setExpanded(expanded)

    def setExpanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.body.setVisible(self._expanded)
        self._header.setIcon(get_icon("chevron_down" if self._expanded else "chevron_right", C["dim"]))


class SegmentedToggle(QWidget):
    """Horizontal segmented pill toggle for modes/spaces."""

    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str, str | None]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QToolButton] = {}
        self._current = items[0][0] if items else ""

        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.setSpacing(2)
        self.setObjectName("SegmentedPill")

        for key, label, icon_name in items:
            b = QToolButton()
            b.setText(f" {label}" if icon_name and label else label)
            b.setCheckable(True)
            b.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon if icon_name and label else Qt.ToolButtonStyle.ToolButtonTextOnly
            )
            if icon_name:
                b.setIcon(get_icon(icon_name, C["text"]))
            b.clicked.connect(lambda _=False, k=key: self.setCurrent(k, emit=True))
            lay.addWidget(b)
            self._buttons[key] = b

        self.setCurrent(self._current, emit=False)

    def setCurrent(self, key: str, emit: bool = False) -> None:
        self._current = key
        for k, b in self._buttons.items():
            b.setChecked(k == key)
        if emit:
            self.changed.emit(key)

    def current(self) -> str:
        return self._current
