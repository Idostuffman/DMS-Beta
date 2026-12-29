"""Small controls shared by the pages of the mod window."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QItemSelectionModel, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

import modkit
from app import full_text
from app.theme import C
from app.widgets import BlenderSlider

PATH = Qt.ItemDataRole.UserRole
PAINT_TIP = "Open this picture in your paint program. Every time you save it there, it changes here too."


def label(text: str = "", dim: bool = False, wrap: bool = True) -> QLabel:
    lbl = QLabel(text, objectName="Dim" if dim else "")
    lbl.setWordWrap(wrap)
    return lbl


def button(text: str, fn: Callable[[], Any], tip: str = "", primary: bool = False) -> QPushButton:
    b = QPushButton(text, objectName="PrimaryBtn" if primary else "")
    b.clicked.connect(lambda _=False: fn())
    b.setToolTip(tip)
    if primary:
        b.setMinimumHeight(34)
    return b


def accent(b: QPushButton, on: bool) -> None:
    name = "PrimaryBtn" if on else ""
    if b.objectName() != name:
        b.setObjectName(name)
        b.style().unpolish(b)
        b.style().polish(b)


def row(*widgets: Any, stretch: int = -1) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(6)
    for i, w in enumerate(widgets):
        lay.addWidget(w, 1 if i == stretch else 0)
    if stretch < 0:
        lay.addStretch(1)
    btns = [w for w in widgets if isinstance(w, QPushButton)]
    if tall := max((b.minimumHeight() for b in btns), default=0):
        for b in btns:
            if b.minimumHeight() < tall:
                b.setMinimumHeight(tall)
    return lay


def open_size(window: QWidget, width: int, height: int) -> None:
    """The size a window opens with: as wanted, or what the screen has room for below the title."""
    room = window.screen().availableGeometry()
    window.resize(min(width, room.width()), min(height, room.height() - 32))


def scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(inner)
    return area


def thumb(image: QImage | None, w: int, h: int) -> QPixmap:
    """The picture inside a dark w x h tile."""
    px = QPixmap(w * 2, h * 2)
    px.setDevicePixelRatio(2)
    px.fill(QColor(C["window"]))
    if image is not None and not image.isNull():
        im = image.scaled(w * 2, h * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p = QPainter(px)
        p.drawImage(QRectF(w / 2 - im.width() / 4, h / 2 - im.height() / 4, im.width() / 2, im.height() / 2), im)
        p.end()
    return px


class Percent(BlenderSlider):
    """A slider that knows its own default; a double click goes back to it."""

    def __init__(self, text: str, lo: float, hi: float, default: float, unit: str = "%", decimals: int = 2) -> None:
        super().__init__(text, default, lo, hi, decimals)
        self.default, self.unit = default, unit
        self.setToolTip("Drag to change, double-click to reset")

    def value_text(self) -> str:
        return f"{self._value * 100:.0f}%" if self.unit == "%" else f"{self._value:.{self._decimals}f}{self.unit}"

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        self.edit_started.emit()
        self.setValue(self.default)
        self.value_changed.emit(self._value)
        self.edit_finished.emit()


class ColorPanel(QWidget):
    """One colour for everything, then hue, saturation, brightness and contrast. `live` fires while dragging, `done` once the value is final."""

    live = Signal(dict)
    done = Signal(dict)
    KEYS = (("hue", "Shift all colours", -180, 180, "°"), ("saturation", "Saturation", 0, 2, "%"), ("brightness", "Brightness", 0, 2, "%"),
            ("contrast", "Contrast", 0, 2, "%"), ("tint_amount", "How strong", 0, 1, "%"))

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.sliders: dict[str, Percent] = {}
        self.tint = "#ffffff"
        self.resetting = False
        for key, text, lo, hi, unit in self.KEYS:
            s = Percent(text, lo, hi, modkit.COLOR_DEFAULTS[key], unit, 0 if unit == "°" else 2)
            s.value_changed.connect(lambda _v: self.live.emit(self.value()))
            s.edit_finished.connect(lambda: self.done.emit(self.value()))
            self.sliders[key] = s
        self.b_tint = button("Pick a colour", self._pick, "Paint everything in one colour; light and shadow stay", primary=True)
        self.b_tint.setFixedHeight(26)
        self.b_tint.setStyleSheet("padding: 2px 10px;")
        self.sliders["tint_amount"].setFixedHeight(26)
        lay.addLayout(row(self.b_tint, self.sliders["tint_amount"], stretch=1))
        for key in ("hue", "saturation", "brightness", "contrast"):
            lay.addWidget(self.sliders[key])
        self.b_reset = button("Reset colours", self._reset)
        lay.addLayout(row(self.b_reset))
        self._swatch()

    def value(self) -> dict[str, Any]:
        return {**{k: s.value() for k, s in self.sliders.items()}, "tint": self.tint}

    def set(self, color: dict[str, Any] | None) -> None:
        c = {**modkit.COLOR_DEFAULTS, **(color or {})}
        for k, s in self.sliders.items():
            s.setValue(c[k])
        self.tint = c["tint"]
        self._swatch()

    def _swatch(self) -> None:
        px = QPixmap(14, 14)
        px.fill(QColor(self.tint))
        self.b_tint.setIcon(QIcon(px))

    def _reset(self) -> None:
        self.set(None)
        self.resetting = True
        self.done.emit(self.value())
        self.resetting = False

    def _pick(self) -> None:
        before = self.value()

        def show(c: QColor) -> None:
            self.tint = c.name()
            if not before["tint_amount"]:
                self.sliders["tint_amount"].setValue(0.8)
            self._swatch()
            self.live.emit(self.value())

        d = QColorDialog(QColor(self.tint), self)
        d.setWindowTitle("Pick a colour")
        d.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        d.currentColorChanged.connect(show)
        if d.exec():
            show(d.currentColor())
        else:
            self.set(before)
        self.done.emit(self.value())


GROUP_KEY = Qt.ItemDataRole.UserRole + 10
CHILD_OF = Qt.ItemDataRole.UserRole + 11
SEARCH_ROLE = Qt.ItemDataRole.UserRole + 12


class PathList(QListWidget):
    """Game files under readable names. `chosen` fires with the path when the user or `select` picks another row."""

    chosen = Signal(str)

    def __init__(self, icon: QSize | None = None) -> None:
        super().__init__()
        full_text.wrap(self)
        if icon:
            self.setIconSize(icon)
        self._collapsed: set[str] = set()
        self._group_meta: dict[str, tuple[str, int]] = {}
        self._filtering = False
        self.currentItemChanged.connect(lambda it, _old: it and it.data(PATH) and self.chosen.emit(it.data(PATH)))
        self.itemClicked.connect(self._toggle_header)

    def fill(self, items: list[tuple[str, str]], keep: bool = True) -> None:
        """(path, shown name); the selected path stays selected when it is still there. A row without a path is a heading."""
        old = self.path()
        self.blockSignals(True)
        self.clear()
        self._collapsed.clear()
        self._group_meta.clear()
        self._filtering = False
        for path, name in items:
            it = QListWidgetItem(name, self)
            it.setData(PATH, path)
            it.setToolTip(path)
            if not path:
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                it.setForeground(QColor(C["dim"]))
                it.setBackground(QColor(C["header"]))
                f = it.font()
                f.setBold(True)
                it.setFont(f)
        self.blockSignals(False)
        if keep and old and (it := self.item_of(old)):
            self.blockSignals(True)
            self.setCurrentItem(it)
            self.blockSignals(False)

    def fill_groups(
        self,
        groups: list[tuple[str, str, QIcon | None, list[tuple[str, str, str]]]],
        keep: bool = True,
        collapsed: bool = True,
    ) -> None:
        """Populate collapsible groups: `[(group_key, title, icon, [(path, label, search_blob), ...]), ...]`."""
        old = self.path()
        self.setUpdatesEnabled(False)
        try:
            self.blockSignals(True)
            self.clear()
            self._collapsed.clear()
            self._group_meta.clear()
            self._filtering = False
            for gkey, title, icon, rows in groups:
                self._group_meta[gkey] = (title, len(rows))
                if collapsed:
                    self._collapsed.add(gkey)
                prefix = "▸" if collapsed else "▾"
                hdr = QListWidgetItem(f"{prefix} {title} ({len(rows)})", self)
                hdr.setData(PATH, "")
                hdr.setData(GROUP_KEY, gkey)
                hdr.setFlags(Qt.ItemFlag.ItemIsEnabled)
                hdr.setForeground(QColor(C["text"]))
                hdr.setBackground(QColor(C["header"]))
                if icon is not None:
                    hdr.setIcon(icon)
                f = hdr.font()
                f.setBold(True)
                hdr.setFont(f)
                for path, label, blob in rows:
                    it = QListWidgetItem(f"  {label}", self)
                    it.setData(PATH, path)
                    it.setData(CHILD_OF, gkey)
                    it.setData(SEARCH_ROLE, blob)
                    it.setToolTip(path)
                    it.setHidden(collapsed)
            self.blockSignals(False)
            if keep and old and (it := self.item_of(old)):
                if gk := it.data(CHILD_OF):
                    self.set_group_expanded(gk, True)
                self.blockSignals(True)
                self.setCurrentItem(it)
                self.blockSignals(False)
        finally:
            self.setUpdatesEnabled(True)

    def _toggle_header(self, it: QListWidgetItem) -> None:
        if self._filtering:
            return
        if gk := it.data(GROUP_KEY):
            self.set_group_expanded(gk, gk in self._collapsed)

    def set_group_expanded(self, group_key: str, expanded: bool) -> None:
        if group_key not in self._group_meta:
            return
        if expanded:
            self._collapsed.discard(group_key)
        else:
            self._collapsed.add(group_key)
        title, count = self._group_meta[group_key]
        prefix = "▾" if expanded else "▸"
        self.setUpdatesEnabled(False)
        try:
            for i in range(self.count()):
                it = self.item(i)
                if it.data(GROUP_KEY) == group_key:
                    it.setText(f"{prefix} {title} ({count})")
                elif it.data(CHILD_OF) == group_key:
                    it.setHidden(not expanded)
        finally:
            self.setUpdatesEnabled(True)

    def set_group_icon(self, group_key: str, icon: QIcon) -> None:
        for i in range(self.count()):
            it = self.item(i)
            if it.data(GROUP_KEY) == group_key:
                it.setIcon(icon)
                break

    def filter_text(self, query: str) -> None:
        w = query.lower().strip()
        self.setUpdatesEnabled(False)
        try:
            if not self._group_meta:
                for i in range(self.count()):
                    it = self.item(i)
                    it.setHidden(bool(w) and w not in f"{it.text()} {it.data(PATH)}".lower())
                return
            if not w:
                self._filtering = False
                for i in range(self.count()):
                    it = self.item(i)
                    if gk := it.data(GROUP_KEY):
                        title, count = self._group_meta[gk]
                        prefix = "▸" if gk in self._collapsed else "▾"
                        it.setText(f"{prefix} {title} ({count})")
                        it.setHidden(False)
                    elif co := it.data(CHILD_OF):
                        it.setHidden(co in self._collapsed)
                return
            self._filtering = True
            counts: dict[str, int] = {}
            headers: dict[str, QListWidgetItem] = {}
            for i in range(self.count()):
                it = self.item(i)
                if gk := it.data(GROUP_KEY):
                    headers[gk] = it
                elif co := it.data(CHILD_OF):
                    blob = it.data(SEARCH_ROLE) or f"{it.text()} {it.data(PATH)}".lower()
                    hit = w in blob
                    it.setHidden(not hit)
                    if hit:
                        counts[co] = counts.get(co, 0) + 1
            for gk, hdr in headers.items():
                title, _total = self._group_meta[gk]
                c = counts.get(gk, 0)
                hdr.setText(f"▾ {title} ({c})")
                hdr.setHidden(c == 0)
        finally:
            self.setUpdatesEnabled(True)

    def item_of(self, path: str) -> QListWidgetItem | None:
        return next((it for i in range(self.count()) if (it := self.item(i)).data(PATH) == path), None)

    def path(self) -> str:
        it = self.currentItem()
        return it.data(PATH) if it else ""

    def paths(self) -> list[str]:
        return [self.item(i).data(PATH) for i in range(self.count())]

    def select(self, path: str) -> bool:
        it = self.item_of(path)
        if it:
            if (gk := it.data(CHILD_OF)) and gk in self._collapsed:
                self.set_group_expanded(gk, True)
            self.setCurrentItem(it, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            self.scrollToItem(it)
        return bool(it)

    def visible_paths(self) -> list[str]:
        first, last = self.indexAt(self.viewport().rect().topLeft()).row(), self.indexAt(self.viewport().rect().bottomLeft()).row()
        return [self.item(i).data(PATH) for i in range(max(0, first), (last if last >= 0 else self.count() - 1) + 1)] if self.count() else []

    def mark(self, it: QListWidgetItem, changed: bool) -> None:
        """Changed files stand out in the accent colour."""
        it.setForeground(QColor(C["accent"] if changed else C["text"]))


class SlotRow(QWidget):
    """One texture of a material: thumbnail, name, Replace / Export / Undo."""

    def __init__(self, name: str, state: str, replaced: bool, replace_fn: Any, export_fn: Any, undo_fn: Any, paint_fn: Any) -> None:
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 2, 0, 2)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(2)
        self.pic = QLabel()
        self.pic.setPixmap(thumb(None, 48, 48))
        g.addWidget(self.pic, 0, 0, 2, 1)
        head = QLabel(f"<b>{name}</b>" + (f"  <span style='color:{C['accent'] if replaced else C['dim']}'>{state}</span>" if state else ""))
        head.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        g.addWidget(head, 0, 1)
        self.b_replace = button("Replace", replace_fn, "Use your own picture here")
        self.b_export = button("Export", export_fn, "Save the game's picture so you can paint on it and bring it back")
        self.b_undo = button("Reset", undo_fn, "Go back to the game's picture")
        self.b_undo.setEnabled(replaced)
        self.b_paint = button("Paint", paint_fn, PAINT_TIP)
        g.addLayout(row(self.b_paint, self.b_replace, self.b_export, self.b_undo), 1, 1)
        g.setColumnStretch(1, 1)
