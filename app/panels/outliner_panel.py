"""Left Dock: Rig Outliner + Taunts & Radial Wheel Manager."""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tools import rig_engine

from tools import taunt_game


class RadialWheelPreview(QWidget):
    """Shows where the taunts sit on the game's ping wheel (a sketch: the game draws the real one)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.taunts: list[dict[str, Any]] = []
        self.selected_idx: int = 0
        self.slot = 8
        self.setMinimumHeight(330)

    def set_taunts(self, taunts: list[dict[str, Any]], selected_idx: int, slot: int = 8) -> None:
        self.taunts = taunts
        self.selected_idx = selected_idx
        self.slot = slot if slot > 0 else 8
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(24, 26, 30))
        p.translate(self.width() * 0.5, self.height() * 0.5)
        k = min(self.width(), self.height()) / 640.0
        p.scale(k, k)
        font = QFont("Segoe UI")

        def wedge(r0: float, r1: float, mid: float, span: float, on: bool, text: str) -> None:
            path = QPainterPath()
            path.arcMoveTo(QRectF(-r1, -r1, 2 * r1, 2 * r1), mid - span / 2)
            path.arcTo(QRectF(-r1, -r1, 2 * r1, 2 * r1), mid - span / 2, span)
            path.arcTo(QRectF(-r0, -r0, 2 * r0, 2 * r0), mid + span / 2, -span)
            path.closeSubpath()
            p.setPen(QPen(QColor(24, 26, 30), 4))
            p.setBrush(QColor(235, 214, 175) if on else QColor(52, 53, 57))
            p.drawPath(path)
            r = (r0 + r1) / 2
            x, y = r * math.cos(math.radians(mid)), -r * math.sin(math.radians(mid))
            w = min(r1 - r0 + 26, max(60.0, 2 * r * math.sin(math.radians(span / 2)) - 8))
            font.setPixelSize(17)
            font.setBold(on)
            p.setFont(font)
            p.setPen(QColor("#161412" if on else "#d8d5cf"))
            p.drawText(QRectF(x - w / 2, y - 32, w, 64), int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), text)

        parent = 90.0 - 45.0 * (self.slot - 1)
        for i in range(8):
            wedge(70, 170, 90.0 - 45.0 * i, 45, i == self.slot - 1, taunt_game.WHEEL_LABEL if i == self.slot - 1 else "")
        names = [*taunt_game.wheel_labels(self.taunts), taunt_game.STOP_LABEL]
        span = min(40.0, 330.0 / len(names))
        for i, name in enumerate(names):
            wedge(178, 306, parent + span * ((len(names) - 1) / 2 - i), span, i == self.selected_idx, name)
        p.end()


class OutlinerPanel(QWidget):
    bone_selected = Signal(str)
    taunt_selected = Signal(int)
    new_taunt_clicked = Signal()
    import_tf2_clicked = Signal()
    import_file_clicked = Signal()
    duplicate_taunt_clicked = Signal()
    delete_taunt_clicked = Signal()
    move_taunt_up_clicked = Signal()
    move_taunt_down_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)


        rig_tab = QWidget()
        rl = QVBoxLayout(rig_tab)
        rl.setContentsMargins(6, 6, 6, 6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter bones (e.g. arm, head, jaw)")
        self.search_edit.textChanged.connect(self._filter_bones)
        rl.addWidget(self.search_edit)

        self.bone_tree = QTreeWidget()
        self.bone_tree.setHeaderHidden(True)
        self.bone_tree.itemSelectionChanged.connect(self._on_tree_select)
        rl.addWidget(self.bone_tree)
        self._bone_items: dict[str, QTreeWidgetItem] = {}
        self._populate_bones()
        self.tabs.addTab(rig_tab, "Rig Outliner")


        taunt_tab = QWidget()
        tl = QVBoxLayout(taunt_tab)
        tl.setContentsMargins(6, 6, 6, 6)

        btn_row1 = QHBoxLayout()
        b_new = QPushButton("+ New 3D")
        b_new.setObjectName("AccentBtn")
        b_new.clicked.connect(self.new_taunt_clicked)
        b_tf2 = QPushButton("+ TF2")
        b_tf2.clicked.connect(self.import_tf2_clicked)
        b_imp = QPushButton("+ File")
        b_imp.clicked.connect(self.import_file_clicked)
        btn_row1.addWidget(b_new)
        btn_row1.addWidget(b_tf2)
        btn_row1.addWidget(b_imp)
        tl.addLayout(btn_row1)

        self.taunt_list = QListWidget()
        self.taunt_list.currentRowChanged.connect(self.taunt_selected)
        tl.addWidget(self.taunt_list)

        btn_row2 = QHBoxLayout()
        for text, sig in [
            ("Up", self.move_taunt_up_clicked),
            ("Down", self.move_taunt_down_clicked),
            ("Dup", self.duplicate_taunt_clicked),
            ("Del", self.delete_taunt_clicked),
        ]:
            b = QPushButton(text)
            b.clicked.connect(sig)
            btn_row2.addWidget(b)
        tl.addLayout(btn_row2)

        tl.addWidget(QLabel("In-Game Radial Wheel Preview:"))
        self.wheel_preview = RadialWheelPreview()
        tl.addWidget(self.wheel_preview)
        self.tabs.addTab(taunt_tab, "Taunts & Wheel")

    def _populate_bones(self) -> None:
        self.bone_tree.clear()
        self._bone_items.clear()
        for gname, bones in rig_engine.BONE_GROUPS:
            grp_item = QTreeWidgetItem([gname])
            grp_item.setFlags(grp_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.bone_tree.addTopLevelItem(grp_item)
            for bn in bones:
                it = QTreeWidgetItem([bn])
                it.setData(0, Qt.ItemDataRole.UserRole, bn)
                grp_item.addChild(it)
                self._bone_items[bn] = it
            grp_item.setExpanded("Fingers" not in gname)

    def _filter_bones(self, text: str) -> None:
        q = text.strip().lower()
        for i in range(self.bone_tree.topLevelItemCount()):
            grp = self.bone_tree.topLevelItem(i)
            any_vis = False
            for j in range(grp.childCount()):
                ch = grp.child(j)
                bn = ch.data(0, Qt.ItemDataRole.UserRole)
                vis = (not q) or (q in bn.lower())
                ch.setHidden(not vis)
                if vis:
                    any_vis = True
            grp.setHidden(not any_vis)
            if q and any_vis:
                grp.setExpanded(True)

    def _on_tree_select(self) -> None:
        items = self.bone_tree.selectedItems()
        if not items:
            return
        bn = items[0].data(0, Qt.ItemDataRole.UserRole)
        if bn:
            self.bone_selected.emit(bn)

    def set_selected_bone(self, bone_name: str) -> None:
        if bone_name in self._bone_items:
            self.bone_tree.blockSignals(True)
            self.bone_tree.setCurrentItem(self._bone_items[bone_name])
            self.bone_tree.blockSignals(False)

    def update_keyed_bones(self, keyed_bones: set[str]) -> None:
        for bn, it in self._bone_items.items():
            it.setText(0, f"◆ {bn}" if bn in keyed_bones else bn)

    def set_taunts(self, taunts: list[dict[str, Any]], selected_idx: int) -> None:
        self.taunt_list.blockSignals(True)
        self.taunt_list.clear()
        for t in taunts:
            src = t.get("source_type", "studio_3d")
            tag = "3D" if src == "studio_3d" else ("TF2" if src == "tf2_mdl" else src.upper()[:4])
            item = QListWidgetItem(f"[{tag}] {t.get('title', t.get('id', 'Taunt'))}")
            self.taunt_list.addItem(item)
        if 0 <= selected_idx < len(taunts):
            self.taunt_list.setCurrentRow(selected_idx)
        self.taunt_list.blockSignals(False)
        self.wheel_preview.set_taunts(taunts, selected_idx)
