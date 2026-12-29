"""Shows text in full: lists wrap long rows onto more lines instead of ending them in dots, and painted text shrinks to fit."""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPointF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QListView, QStyle, QStyledItemDelegate, QStyleOptionComboBox, QStyleOptionViewItem, QStylePainter, QTreeView

_BREAK = re.compile(r"(?<=[_/\\.\-])(?=\w)")


def lines(text: str, font: QFont, width: float) -> int:
    lay = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WordWrap)
    lay.setTextOption(opt)
    lay.beginLayout()
    n = 0
    while (ln := lay.createLine()).isValid():
        ln.setLineWidth(max(20.0, width))
        ln.setPosition(QPointF(0, 0))
        n += 1
    lay.endLayout()
    return max(1, n)


def squeezed(font: QFont, text: str, width: float) -> QFont:
    """The font, narrowed as far as the text needs."""
    need = QFontMetricsF(font).horizontalAdvance(text)
    if need <= width:
        return font
    f = QFont(font)
    f.setPointSizeF(max(6.0, font.pointSizeF() * width / need))
    return f


class _Wrap(QStyledItemDelegate):
    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self.view = view

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.text = _BREAK.sub("\u200b", option.text)

    def _room(self, index: QModelIndex) -> int:
        v = self.view
        if not isinstance(v, QTreeView):
            return v.viewport().width() - (2 * v.spacing() if isinstance(v, QListView) else 0)
        w = v.columnWidth(index.column())
        if index.column() == 0:
            depth, p = int(v.rootIsDecorated()), index.parent()
            while p.isValid():
                depth, p = depth + 1, p.parent()
            w -= depth * v.indentation()
        return w

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        flat = QStyleOptionViewItem(option)
        flat.features &= ~QStyleOptionViewItem.ViewItemFeature.WrapText
        size, room = super().sizeHint(flat, index), self._room(index)
        if size.width() <= room or room < 40:
            return size
        o = QStyleOptionViewItem(flat)
        self.initStyleOption(o, index)
        fm = QFontMetricsF(o.font)
        beside = size.width() - max(fm.horizontalAdvance(t) for t in o.text.split("\u2028"))
        n = lines(o.text, o.font, room - beside - 2)
        text = math.ceil(n * fm.lineSpacing())
        return QSize(room, max(size.height(), size.height() - math.ceil((o.text.count("\u2028") + 1) * fm.lineSpacing()) + text if o.icon.isNull() else text + 8))


class _Relayout(QObject):
    """Rows change their height with the width of the list."""

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self.view, self.width = view, -1

    def eventFilter(self, _o: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and event.size().width() != self.width:
            self.width = event.size().width()
            self.view.scheduleDelayedItemsLayout()
        return False


def wrap(view: QAbstractItemView) -> None:
    """Long rows of this list or tree take as many lines as they need."""
    view.setWordWrap(True)
    view.setTextElideMode(Qt.TextElideMode.ElideNone)
    view.setItemDelegate(_Wrap(view))
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.viewport().installEventFilter(_Relayout(view))
    view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    if isinstance(view, QTreeView):
        view.setUniformRowHeights(False)
        view.header().sectionResized.connect(lambda *_a: view.scheduleDelayedItemsLayout())
    elif isinstance(view, QListView):
        view.setUniformItemSizes(False)
        view.setResizeMode(QListView.ResizeMode.Adjust)


class FitCombo(QComboBox):
    """A box for names of any length: the shown one gets a smaller font when needed, and the opened list is wide enough for all."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        p, o = QStylePainter(self), QStyleOptionComboBox()
        self.initStyleOption(o)
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, o)
        room = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, o, QStyle.SubControl.SC_ComboBoxEditField, self).width() - 6
        p.setFont(squeezed(self.font(), o.currentText, room))
        p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, o)

    def showPopup(self) -> None:  # noqa: N802
        self.view().setMinimumWidth(max(self.width(), self.view().sizeHintForColumn(0) + 24))
        super().showPopup()
