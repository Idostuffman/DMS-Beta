"""Clean Single-Character Scene Outliner with Collapsed Skeleton & Vector Icons."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from app.scene_graph import EvaluatedObject, SceneDocument, SceneObject
from app.universal_glb import LoadedAsset


class SceneOutlinerPanel(QWidget):
    object_selected = Signal(str)
    bone_selected = Signal(str, str)
    visibility_toggled = Signal(str, bool)
    add_light_clicked = Signal()
    add_camera_clicked = Signal()
    duplicate_clicked = Signal(str)
    delete_clicked = Signal(str)
    quick_attach_requested = Signal(str, str)
    focus_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)


        bar = QWidget()
        bar.setStyleSheet("background-color: #1c1e22; border-bottom: 1px solid #282b33;")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 4, 6, 4)
        bl.setSpacing(4)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter scene")
        self.search_edit.textChanged.connect(self._apply_filter)
        bl.addWidget(self.search_edit, 1)

        for icon, tip, cb in [
            ("light", "Add Scene Light", self.add_light_clicked),
            ("camera", "Add Scene Camera", self.add_camera_clicked),
            ("duplicate", "Duplicate Selected Object", lambda: self._emit_cur(self.duplicate_clicked)),
            ("trash", "Delete Selected Object", lambda: self._emit_cur(self.delete_clicked)),
        ]:
            b = QToolButton()
            b.setIcon(get_icon(icon, "#b8c0ce"))
            b.setToolTip(tip)
            b.clicked.connect(cb)
            bl.addWidget(b)
        root.addWidget(bar)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setIconSize(QSize(14, 14))
        self.tree.setIndentation(14)
        self.tree.itemSelectionChanged.connect(self._on_sel_changed)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        root.addWidget(self.tree, 1)

        self._selected_uid: str | None = None
        self._obj_items: dict[str, QTreeWidgetItem] = {}
        self._bone_items: dict[tuple[str, str], QTreeWidgetItem] = {}

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        w = max(140, self.tree.viewport().width())
        self.tree.setColumnWidth(0, max(100, w - 32))
        self.tree.setColumnWidth(1, 28)

    def _emit_cur(self, sig) -> None:
        if self._selected_uid:
            sig.emit(self._selected_uid)

    def _icon_for_obj(self, o: SceneObject) -> str:
        return {
            "character": "hero",
            "weapon": "weapon",
            "cosmetic": "hat",
            "light": "light",
            "camera": "camera",
        }.get(o.obj_type, "prop")

    def rebuild(
        self,
        scene: SceneDocument,
        loaded_assets: dict[str, LoadedAsset],
        eval_objects: dict[str, EvaluatedObject],
        selected_uid: str | None,
        selected_bone: str,
    ) -> None:
        self._selected_uid = selected_uid
        self.tree.blockSignals(True)
        self.tree.clear()
        self._obj_items.clear()
        self._bone_items.clear()

        children_map: dict[str | None, list[SceneObject]] = {}
        for o in scene.objects:
            eo = eval_objects.get(o.uid)
            p_uid = eo.parent_uid if eo else o.parent_uid
            if p_uid and not scene.get_object(p_uid):
                p_uid = None
            children_map.setdefault(p_uid, []).append(o)

        def add_obj_node(o: SceneObject, parent_item: QTreeWidgetItem | None) -> None:
            eo = eval_objects.get(o.uid)
            p_bone = eo.parent_bone if eo else o.parent_bone
            label = f"{o.name}  @{p_bone}" if p_bone else o.name
            it = QTreeWidgetItem([label, ""])
            it.setIcon(0, get_icon(self._icon_for_obj(o), "#e0822d" if o.obj_type == "character" else "#b8c0ce"))
            it.setIcon(1, get_icon("eye_on" if o.visible else "eye_off", "#9aa2b0" if o.visible else "#525866"))
            it.setData(0, Qt.ItemDataRole.UserRole, ("obj", o.uid))
            it.setData(1, Qt.ItemDataRole.UserRole, o.visible)

            if parent_item is None:
                self.tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            self._obj_items[o.uid] = it

            for ch in children_map.get(o.uid, []):
                add_obj_node(ch, it)


            asset = loaded_assets.get(o.asset_vpk_path)
            if o.obj_type == "character" and asset and asset.skeleton.bone_groups:
                skel_root = QTreeWidgetItem([f"Skeleton ({len(asset.skeleton.bones)} bones)", ""])
                skel_root.setIcon(0, get_icon("bone", "#8891a2"))
                skel_root.setFlags(skel_root.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                it.addChild(skel_root)
                keyed = set((o.tracks.get("bones") or {}).keys())
                for gname, blist in asset.skeleton.bone_groups:
                    grp = QTreeWidgetItem([gname, ""])
                    grp.setFlags(grp.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    skel_root.addChild(grp)
                    for bn in blist:
                        bit = QTreeWidgetItem([f"◆ {bn}" if bn in keyed else bn, ""])
                        bit.setData(0, Qt.ItemDataRole.UserRole, ("bone", o.uid, bn))
                        grp.addChild(bit)
                        self._bone_items[(o.uid, bn)] = bit
                    grp.setExpanded(False)
                skel_root.setExpanded(False)

            it.setExpanded(True)

        for o in children_map.get(None, []):
            add_obj_node(o, None)

        if selected_uid in self._obj_items:
            self.tree.setCurrentItem(self._obj_items[selected_uid])
        self.tree.blockSignals(False)
        self._apply_filter(self.search_edit.text())

    def select_bone_item(self, uid: str, bone_name: str) -> None:
        self._selected_uid = uid
        it = self._bone_items.get((uid, bone_name)) or self._obj_items.get(uid)
        if it:
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(it)
            self.tree.blockSignals(False)

    def _on_item_clicked(self, item: QTreeWidgetItem, col: int) -> None:
        if col == 1:
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == "obj":
                cur_vis = bool(item.data(1, Qt.ItemDataRole.UserRole))
                self.visibility_toggled.emit(data[1], not cur_vis)

    def _on_sel_changed(self) -> None:
        items = self.tree.selectedItems()
        if not items:
            return
        data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        if data[0] == "obj":
            self._selected_uid = data[1]
            self.object_selected.emit(data[1])
        elif data[0] == "bone":
            self._selected_uid = data[1]
            self.bone_selected.emit(data[1], data[2])

    def _apply_filter(self, text: str) -> None:
        q = text.strip().lower()

        def rec(it: QTreeWidgetItem) -> bool:
            hit = (not q) or (q in it.text(0).lower())
            ch_hit = False
            for i in range(it.childCount()):
                if rec(it.child(i)):
                    ch_hit = True
            vis = hit or ch_hit
            it.setHidden(not vis)
            if q and ch_hit:
                it.setExpanded(True)
            return vis

        for i in range(self.tree.topLevelItemCount()):
            rec(self.tree.topLevelItem(i))

    def _show_context_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if not it:
            return
        data = it.data(0, Qt.ItemDataRole.UserRole)
        if not data or data[0] != "obj":
            return
        uid = data[1]
        menu = QMenu(self)
        menu.addAction("Frame in Viewport (F)", lambda: self.focus_clicked.emit(uid))
        menu.addSeparator()
        menu.addAction("Attach to Hero → Right Hand", lambda: self.quick_attach_requested.emit(uid, "hand_R"))
        menu.addAction("Attach to Hero → Left Hand", lambda: self.quick_attach_requested.emit(uid, "hand_L"))
        menu.addAction("Attach to Hero → Head (Wear)", lambda: self.quick_attach_requested.emit(uid, "head"))
        menu.addAction("Detach to World", lambda: self.quick_attach_requested.emit(uid, "world"))
        menu.addSeparator()
        menu.addAction("Duplicate", lambda: self.duplicate_clicked.emit(uid))
        menu.addAction("Delete", lambda: self.delete_clicked.emit(uid))
        menu.exec(self.tree.viewport().mapToGlobal(pos))
