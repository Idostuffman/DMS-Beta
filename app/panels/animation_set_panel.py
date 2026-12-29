"""SFM-style Animation Set Editor: preset sliders on top, the control tree, and value sliders for the selected controls."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QSplitter, QToolButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from app import channels as chn
from app.icons import get_icon
from app.scene_graph import EvaluatedObject, SceneDocument
from app.theme import C
from app.universal_glb import EXPRESSION_SLIDERS, LoadedAsset
from app.widgets import BlenderSlider, PresetSlider, ScrubField

PRESETS = [
    ("rest", "Rest Pose", "Blend towards the default standing pose"),
    ("mirror", "Mirror", "Blend towards the left/right mirrored pose"),
    ("prev", "Previous Key", "Blend towards the previous key (Motion Editor: the start of the range)"),
    ("next", "Next Key", "Blend towards the next key (Motion Editor: the end of the range)"),
    ("middle", "In-Between", "Blend towards halfway between the previous and next key"),
    ("smooth", "Smooth", "Average out jitter around this point in time"),
    ("exaggerate", "Exaggerate", "Push the pose further away from rest"),
    ("copied", "Copied Pose", "Blend towards the pose you copied (Ctrl+C)"),
]
MAX_ROWS = 14
_AXES = [("X", "#e0605a"), ("Y", "#6cc26a"), ("Z", "#5f9be8")]
_ICONS = {"character": "hero", "weapon": "weapon", "cosmetic": "hat", "light": "light", "camera": "camera"}


class AnimationSetPanel(QWidget):
    controls_selected = Signal(str, list)
    visibility_toggled = Signal(str, bool)
    add_light_clicked = Signal()
    add_camera_clicked = Signal()
    duplicate_clicked = Signal(str)
    delete_clicked = Signal(str)
    quick_attach_requested = Signal(str, str)
    focus_clicked = Signal(str)
    edit_started = Signal(str)
    values_edited = Signal(str, dict)
    edit_finished = Signal()
    preset_changed = Signal(str, float)
    copy_clicked = Signal()
    paste_clicked = Signal()
    mirror_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelBody")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(6, 6, 6, 6)
        tl.setSpacing(4)
        self.lbl_target = QLabel("Presets for: whole body", objectName="Dim")
        tl.addWidget(self.lbl_target)
        grid = QGridLayout()
        grid.setSpacing(3)
        self.presets: dict[str, PresetSlider] = {}
        for i, (key, text, tip) in enumerate(PRESETS):
            s = PresetSlider(text, tip + ". Drag right to blend it in.")
            s.edit_started.connect(lambda t=text: self.edit_started.emit(t))
            s.amount_changed.connect(lambda a, k=key: self.preset_changed.emit(k, a))
            s.edit_finished.connect(self.edit_finished)
            grid.addWidget(s, i // 2, i % 2)
            self.presets[key] = s
        tl.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(3)
        for text, tip, fn in (("Copy", "Copy pose (Ctrl+C)", self.copy_clicked.emit), ("Paste", "Paste pose (Ctrl+V)", self.paste_clicked.emit),
                              ("L → R", "Copy the left side onto the right", lambda: self.mirror_clicked.emit("l_to_r")),
                              ("R → L", "Copy the right side onto the left", lambda: self.mirror_clicked.emit("r_to_l"))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setStyleSheet("padding: 3px 4px;")
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        tl.addLayout(row)
        root.addWidget(top)

        split = QSplitter(Qt.Orientation.Vertical)
        tree_box = QWidget()
        tb = QVBoxLayout(tree_box)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(0)
        bar = QWidget(objectName="ViewBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(5, 3, 5, 3)
        bl.setSpacing(2)
        self._object_tools: list[QToolButton] = []
        self.search_edit = QLineEdit(placeholderText="Find a control")
        self.search_edit.textChanged.connect(self._apply_filter)
        bl.addWidget(self.search_edit, 1)
        for icon, tip, fn in (("light", "Add light", self.add_light_clicked.emit), ("camera", "Add camera", self.add_camera_clicked.emit),
                              ("duplicate", "Duplicate object (Ctrl+D)", lambda: self._emit_obj(self.duplicate_clicked)),
                              ("trash", "Delete object", lambda: self._emit_obj(self.delete_clicked))):
            b = QToolButton()
            b.setIcon(get_icon(icon, C["text"]))
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            bl.addWidget(b)
            self._object_tools.append(b)
        tb.addWidget(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, self.tree.header().ResizeMode.Fixed)
        self.tree.setColumnWidth(1, 26)
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setIndentation(13)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.itemSelectionChanged.connect(self._on_selection)
        self.tree.itemClicked.connect(self._on_click)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        tb.addWidget(self.tree, 1)
        split.addWidget(tree_box)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        split.addWidget(self.scroll)
        split.setSizes([330, 200])
        root.addWidget(split, 1)

        self._uid: str | None = None
        self._signature: Any = None
        self._expanded: set[str] = {"obj"}
        self._items: dict[tuple[str, str], QTreeWidgetItem] = {}
        self._objs: dict[str, QTreeWidgetItem] = {}
        self._shown: tuple[str | None, tuple[str, ...]] | None = None
        self._rows: dict[str, list[Any]] = {}

    def _emit_obj(self, sig) -> None:
        if self._uid:
            sig.emit(self._uid)


    def rebuild(self, scene: SceneDocument, assets: dict[str, LoadedAsset]) -> None:
        sig = [(o.uid, o.name, o.visible, o.asset_vpk_path, o.asset_vpk_path in assets, o.parent_uid, o.parent_bone,
                tuple(ch for ch, _k in chn.channels(o.tracks))) for o in scene.objects]
        if sig == self._signature:
            return
        self._signature = sig
        open_keys = {k for k, it in self._walk() if it.isExpanded()}
        first = not self._objs
        self.tree.blockSignals(True)
        self.tree.clear()
        self._items.clear()
        self._objs.clear()
        for o in scene.objects:
            it = QTreeWidgetItem([f"{o.name}  →  {chn.bone_label(o.parent_bone)}" if o.parent_uid and o.parent_bone else o.name, ""])
            it.setIcon(0, get_icon(_ICONS.get(o.obj_type, "prop"), C["accent"] if o.obj_type == "character" else C["text"]))
            it.setIcon(1, get_icon("eye_on" if o.visible else "eye_off", C["dim"] if o.visible else C["faint"]))
            it.setData(0, Qt.ItemDataRole.UserRole, ("obj", o.uid, []))
            it.setData(1, Qt.ItemDataRole.UserRole, o.visible)
            self.tree.addTopLevelItem(it)
            self._objs[o.uid] = it
            keyed = {ch for ch, _k in chn.channels(o.tracks)}
            asset = assets.get(o.asset_vpk_path)
            if o.obj_type == "character" and asset:
                groups = [(g, [f"bone:{b}" for b in names]) for g, names in asset.skeleton.bone_groups]
                face = [(g, c) for g, c in groups if g.startswith("Face")]
                groups = [(g, c) for g, c in groups if not g.startswith("Face")]
                body = [g for g in groups if g[0] in ("Core", "Left Arm", "Right Arm", "Left Leg", "Right Leg")]
                rest = [g for g in groups if g not in body]
                for g, chs in body + [("Expressions", [f"expr:{k}" for k, *_r in EXPRESSION_SLIDERS])] + rest + [("Face Bones", c) for _g, c in face] + [("Placement", ["obj_pos", "obj_rot", "obj_scale"])]:
                    self._group(it, o.uid, "Body" if g == "Core" else g, chs, keyed)
            else:
                for ch in ("obj_pos", "obj_rot", "obj_scale"):
                    self._control(it, o.uid, ch, keyed)
        for key, it in self._walk():
            it.setExpanded(key in open_keys or (first and key.count("/") == 1 and self._is_character(key)) or (first and key.endswith("/Body")))
        self.tree.blockSignals(False)
        self._apply_filter(self.search_edit.text())

    def _is_character(self, key: str) -> bool:
        return any(it.childCount() > 3 and key == f"/{it.text(0)}" for it in self._objs.values())

    def _walk(self):
        stack = [("", self.tree.topLevelItem(i)) for i in range(self.tree.topLevelItemCount())]
        while stack:
            path, it = stack.pop()
            key = f"{path}/{it.text(0)}"
            yield key, it
            stack += [(key, it.child(i)) for i in range(it.childCount())]

    def _group(self, parent: QTreeWidgetItem, uid: str, name: str, chs: list[str], keyed: set[str]) -> None:
        g = QTreeWidgetItem([name, ""])
        g.setData(0, Qt.ItemDataRole.UserRole, ("ctl", uid, [c for ch in chs for c in self._expand(ch)]))
        parent.addChild(g)
        for ch in chs:
            self._control(g, uid, ch, keyed)

    @staticmethod
    def _expand(ch: str) -> list[str]:
        return ["bone:pelvis", "pelvis_pos"] if ch == "bone:pelvis" else [ch]

    def _control(self, parent: QTreeWidgetItem, uid: str, ch: str, keyed: set[str]) -> None:
        it = QTreeWidgetItem([chn.label(ch), ""])
        chs = self._expand(ch)
        if keyed & set(chs):
            it.setIcon(0, get_icon("keyframe", C["accent"]))
        it.setData(0, Qt.ItemDataRole.UserRole, ("ctl", uid, chs))
        it.setToolTip(0, ch.split(":")[-1])
        parent.addChild(it)
        self._items[(uid, ch)] = it

    def show_selection(self, uid: str | None, chs: list[str]) -> None:
        """Reflect a selection made elsewhere (viewport, timeline)."""
        self._uid = uid
        cur_uid, cur = self._selection()
        if cur_uid == uid and set(cur) == set(chs):
            return
        self.tree.blockSignals(True)
        self.tree.clearSelection()
        items = [self._items[(uid, c)] for c in chs if (uid, c) in self._items]
        if not chs and uid in self._objs:
            items = [self._objs[uid]]
        for it in items:
            it.setSelected(True)
        if items:
            self.tree.scrollToItem(items[-1])
        self.tree.blockSignals(False)

    def _selection(self) -> tuple[str | None, list[str]]:
        uid, chs = None, []
        for it in self.tree.selectedItems():
            _kind, u, c = it.data(0, Qt.ItemDataRole.UserRole)
            if uid is None:
                uid = u
            if u == uid:
                chs += [x for x in c if x not in chs]
        return uid, chs

    def _on_selection(self) -> None:
        uid, chs = self._selection()
        if uid:
            self._uid = uid
            self.controls_selected.emit(uid, chs)

    def _on_click(self, it: QTreeWidgetItem, col: int) -> None:
        kind, uid, _c = it.data(0, Qt.ItemDataRole.UserRole)
        if col == 1 and kind == "obj":
            self.visibility_toggled.emit(uid, not it.data(1, Qt.ItemDataRole.UserRole))

    def simple(self, on: bool) -> None:
        for b in self._object_tools:
            b.setVisible(not on)

    def _apply_filter(self, text: str) -> None:
        q = text.strip().lower()

        def rec(it: QTreeWidgetItem, parent_hit: bool) -> bool:
            hit = parent_hit or not q or q in it.text(0).lower() or q in it.toolTip(0).lower()
            kids = [rec(it.child(i), hit and bool(q)) for i in range(it.childCount())]
            it.setHidden(not (hit or any(kids)))
            if q and any(kids):
                it.setExpanded(True)
            return hit or any(kids)

        for i in range(self.tree.topLevelItemCount()):
            rec(self.tree.topLevelItem(i), False)

    def _menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if not it or it.data(0, Qt.ItemDataRole.UserRole)[0] != "obj":
            return
        uid = it.data(0, Qt.ItemDataRole.UserRole)[1]
        m = QMenu(self)
        m.addAction("Frame in Viewport", lambda: self.focus_clicked.emit(uid))
        m.addSeparator()
        for text, bone in (("Attach to Right Hand", "hand_R"), ("Attach to Left Hand", "hand_L"), ("Wear on Head", "head"), ("Detach", "world")):
            m.addAction(text, lambda b=bone: self.quick_attach_requested.emit(uid, b))
        m.addSeparator()
        m.addAction("Duplicate", lambda: self.duplicate_clicked.emit(uid))
        m.addAction("Delete", lambda: self.delete_clicked.emit(uid))
        m.exec(self.tree.viewport().mapToGlobal(pos))


    def update_values(self, eo: EvaluatedObject | None, chs: list[str], target_text: str) -> None:
        self.lbl_target.setText(f"Presets for: {target_text}")
        key = (eo.obj.uid if eo else None, tuple(chs[:MAX_ROWS]))
        if key != self._shown:
            self._shown = key
            self._build_rows(chs)
        if not eo:
            return
        for ch, widgets in self._rows.items():
            if ch.startswith("bone:"):
                val = eo.bone_deltas.get(ch[5:], [0.0, 0.0, 0.0])
            elif ch.startswith("expr:"):
                val = [eo.expr_weights.get(ch[5:], 0.0)]
            else:
                val = {"pelvis_pos": eo.pelvis_offset, "obj_pos": eo.pos, "obj_rot": eo.rot, "obj_scale": eo.scale}[ch]
            for w, v in zip(widgets, val):
                w.setValue(v)

    def _build_rows(self, chs: list[str]) -> None:
        self._rows = {}
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(3)
        limits = {key: (mn, mx) for key, _l, mn, mx in EXPRESSION_SLIDERS}
        for ch in chs[:MAX_ROWS]:
            if ch.startswith("expr:"):
                mn, mx = limits.get(ch[5:], (0.0, 1.0))
                w = BlenderSlider(chn.label(ch), 0.0, mn, mx, 2)
                self._wire(w, ch, lambda c=ch: float(self._rows[c][0].value()))
                lay.addWidget(w)
                self._rows[ch] = [w]
                continue
            if ch in ("visible", "attach"):
                continue
            lay.addWidget(QLabel(chn.label(ch), objectName="Dim"))
            row = QHBoxLayout()
            row.setSpacing(3)
            rot, scale = chn.is_rotation(ch), ch == "obj_scale"
            fields = []
            for ax, col in _AXES:
                f = ScrubField(ax, 1.0 if scale else 0.0, 0.05 if scale else -180 if rot else -500, 10 if scale else 180 if rot else 500,
                               0.01 if scale else 0.5 if rot else 0.1, 2 if scale or not rot else 1, "°" if rot else "", col, 1.0 if scale else 0.0)
                f.setMinimumWidth(56)
                self._wire(f, ch, lambda c=ch: [x.value() for x in self._rows[c]])
                row.addWidget(f)
                fields.append(f)
            lay.addLayout(row)
            self._rows[ch] = fields
        if len(chs) > MAX_ROWS:
            lay.addWidget(QLabel(f"{len(chs) - MAX_ROWS} more selected", objectName="Dim"))
        if not chs:
            hint = QLabel("Select a control to see its sliders. Selecting a group picks all of it.", objectName="Dim")
            hint.setWordWrap(True)
            lay.addWidget(hint)
        lay.addStretch(1)
        self.scroll.setWidget(body)

    def _wire(self, w, ch: str, read) -> None:
        w.edit_started.connect(lambda: self.edit_started.emit(chn.label(ch)))
        w.value_changed.connect(lambda _v: self._uid and self.values_edited.emit(self._uid, {ch: read()}))
        w.edit_finished.connect(self.edit_finished)
