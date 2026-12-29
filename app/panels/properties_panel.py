"""Properties: pose library, face, object, attachments, clips, camera, lights and scene settings."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from app.scene_graph import BG_PRESETS, LIGHTING_PRESETS, EvaluatedObject, SceneDocument, SceneObject
from app.theme import C
from app.universal_glb import EXPRESSION_PRESETS, EXPRESSION_SLIDERS, LoadedAsset
from app.widgets import BlenderSlider, CollapsibleSection, ScrubField
from tools import pose_library


class PropertiesPanel(QWidget):
    edit_started = Signal(str)
    edit_finished = Signal()

    object_renamed = Signal(str, str)
    object_visibility_changed = Signal(str, bool)
    object_transform_changed = Signal(str, list, list, list)
    key_object_clicked = Signal(str)
    reset_object_clicked = Signal(str)
    light_changed = Signal(str, list, float)
    camera_fov_changed = Signal(str, float)
    use_scene_cam_toggled = Signal(bool)
    view_preset_clicked = Signal(str)
    add_light_clicked = Signal()

    apply_pose_stamp_clicked = Signal(str)
    import_tf2_clicked = Signal()
    import_file_clicked = Signal()


    attach_changed = Signal(str, object, str)
    submesh_toggled = Signal(str, str, bool)
    detach_submesh_clicked = Signal(str, str)


    expression_changed = Signal(str, dict)
    key_expression_clicked = Signal(str)
    load_native_anims_clicked = Signal(str)
    native_clip_selected = Signal(str, str)
    bake_native_clip_clicked = Signal(str, str)
    apply_template_clicked = Signal(str, str)


    scene_env_changed = Signal(dict)
    scene_meta_changed = Signal(dict)
    open_taunt_wheel_clicked = Signal()

    RAIL_TABS = [
        ("library", "pose", "Pose & Taunt Library"),
        ("transform", "tab_transform", "Object Transform"),
        ("character", "tab_character", "Character & Face"),
        ("weapons", "tab_weapon", "Weapons & Attachments"),
        ("cosmetics", "tab_cosmetic", "Cosmetics & Parts"),
        ("anim", "tab_anim", "Animation Clips & Templates"),
        ("camera", "tab_camera", "Camera & Framing"),
        ("lighting", "tab_light", "Studio Lighting"),
        ("scene", "tab_scene", "Scene & Deadlock Export"),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)


        rail = QWidget(objectName="RailBar")
        rail.setFixedWidth(38)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(0, 6, 0, 6)
        rl.setSpacing(2)

        self._rail_group = QButtonGroup(self)
        self._rail_btns: dict[str, QToolButton] = {}
        self.stack = QStackedWidget()

        for idx, (key, ic, tip) in enumerate(self.RAIL_TABS):
            b = QToolButton()
            b.setObjectName("RailBtn")
            b.setFixedSize(38, 34)
            b.setIcon(get_icon(ic, C["text"], C["accent"]))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setChecked(idx == 0)
            b.clicked.connect(lambda _=False, i=idx: self.stack.setCurrentIndex(i))
            self._rail_group.addButton(b, idx)
            rl.addWidget(b)
            self._rail_btns[key] = b
        rl.addStretch(1)

        root.addWidget(rail)
        root.addWidget(self.stack, 1)

        self._cur_uid: str | None = None
        self._parts_sig: Any = None
        self._parents_sig: Any = None
        self._clips_sig: Any = None
        self._light_color: list[float] = [1.0, 0.94, 0.85]
        self._parent_choices: list[tuple[str | None, str]] = []

        self._build_pages()
        self.stack.setCurrentIndex(0)

    def _page_wrap(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 12)
        lay.setSpacing(4)

        hdr = QLabel(title)
        hdr.setStyleSheet("padding: 8px 10px 4px 10px; font-weight: 600; font-size: 10pt;")
        lay.addWidget(hdr)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(inner)
        self.stack.addWidget(sa)
        return inner, lay

    def _build_pages(self) -> None:

        _, lay_r = self._page_wrap("Pose & Taunt Library")
        sec_st = CollapsibleSection("Poses (applied at the playhead)", True)
        sg = QGridLayout(); sg.setSpacing(4)
        for idx, nm in enumerate(pose_library.STAMPS):
            b = QPushButton(nm); b.clicked.connect(lambda _=False, n=nm: self.apply_pose_stamp_clicked.emit(n)); sg.addWidget(b, idx // 2, idx % 2)
        sec_st.body_layout.addLayout(sg)
        lay_r.addWidget(sec_st)
        sec_tm = CollapsibleSection("Starter Animations (replace the clip)", True)
        tg = QGridLayout(); tg.setSpacing(4)
        for idx, nm in enumerate(pose_library.TEMPLATES):
            b = QPushButton(nm); b.clicked.connect(lambda _=False, n=nm: self._hero_uid and self.apply_template_clicked.emit(self._hero_uid, n)); tg.addWidget(b, idx // 2, idx % 2)
        sec_tm.body_layout.addLayout(tg)
        lay_r.addWidget(sec_tm)
        sec_im = CollapsibleSection("Import Motion", True)
        b_tf = QPushButton("Team Fortress 2 Taunt"); b_tf.clicked.connect(lambda: self.import_tf2_clicked.emit())
        b_fi = QPushButton("Animation File"); b_fi.setToolTip("FBX, GLB, GLTF, BLEND, BVH or SMD"); b_fi.clicked.connect(lambda: self.import_file_clicked.emit())
        sec_im.body_layout.addWidget(b_tf); sec_im.body_layout.addWidget(b_fi)
        lay_r.addWidget(sec_im)
        lay_r.addStretch(1)
        self._hero_uid: str | None = None


        _, lay_t = self._page_wrap("Object Transform")
        sec_id = CollapsibleSection("Identity & Visibility", True)
        self.ed_obj_name = QLineEdit()
        self.ed_obj_name.editingFinished.connect(lambda: self._cur_uid and self.object_renamed.emit(self._cur_uid, self.ed_obj_name.text().strip() or "Object"))
        self.chk_obj_vis = QCheckBox("Visible in Viewport")
        self.chk_obj_vis.toggled.connect(lambda b: self._cur_uid and self.object_visibility_changed.emit(self._cur_uid, b))
        sec_id.body_layout.addWidget(self.ed_obj_name)
        sec_id.body_layout.addWidget(self.chk_obj_vis)
        lay_t.addWidget(sec_id)

        sec_trs = CollapsibleSection("Location, Rotation & Scale", True)
        self.obj_pos = [ScrubField(ax, 0.0, -500, 500, 0.5, 2, "", col) for ax, col in [("X", "#e0605a"), ("Y", "#6cc26a"), ("Z", "#5f9be8")]]
        self.obj_rot = [ScrubField(ax, 0.0, -180, 180, 1.0, 1, "°", col) for ax, col in [("X", "#e0605a"), ("Y", "#6cc26a"), ("Z", "#5f9be8")]]
        self.obj_scl = [ScrubField(ax, 1.0, 0.05, 10.0, 0.02, 2, "", col, 1.0) for ax, col in [("X", "#e0605a"), ("Y", "#6cc26a"), ("Z", "#5f9be8")]]
        for lbl, fields in [("Position", self.obj_pos), ("Rotation", self.obj_rot), ("Scale", self.obj_scl)]:
            sec_trs.body_layout.addWidget(QLabel(lbl))
            for f in fields:
                f.edit_started.connect(lambda n=lbl: self.edit_started.emit(n))
                f.edit_finished.connect(self.edit_finished)
                f.value_changed.connect(lambda _v: self._emit_obj_trs())
                sec_trs.body_layout.addWidget(f)
        row_t = QHBoxLayout()
        b_ko = QPushButton("Key Object (I)"); b_ko.clicked.connect(lambda: self._cur_uid and self.key_object_clicked.emit(self._cur_uid))
        b_ro = QPushButton("Reset TRS"); b_ro.clicked.connect(lambda: self._cur_uid and self.reset_object_clicked.emit(self._cur_uid))
        row_t.addWidget(b_ko); row_t.addWidget(b_ro)
        sec_trs.body_layout.addLayout(row_t)
        lay_t.addWidget(sec_trs)
        lay_t.addStretch(1)


        _, lay_c = self._page_wrap("Character & Facial Expressions")
        self.lbl_hero_info = QLabel("")
        self.lbl_hero_info.setStyleSheet(f"padding: 2px 10px 6px 10px; color: {C['dim']};")
        lay_c.addWidget(self.lbl_hero_info)

        sec_pre = CollapsibleSection("Expression Presets", True)
        pg = QGridLayout(); pg.setSpacing(4)
        for idx, (pname, pvals) in enumerate(EXPRESSION_PRESETS.items()):
            b = QPushButton(pname)
            b.clicked.connect(lambda _=False, pv=pvals: self._apply_expr_preset(pv))
            pg.addWidget(b, idx // 2, idx % 2)
        sec_pre.body_layout.addLayout(pg)
        lay_c.addWidget(sec_pre)

        sec_fsl = CollapsibleSection("Facial Sliders", True)
        self.expr_sliders: dict[str, BlenderSlider] = {}
        for key, label, mn, mx in EXPRESSION_SLIDERS:
            sl = BlenderSlider(label, 0.0, mn, mx, 2)
            sl.edit_started.connect(lambda n=label: self.edit_started.emit(n))
            sl.edit_finished.connect(self.edit_finished)
            sl.value_changed.connect(lambda _v: self._emit_expr())
            sec_fsl.body_layout.addWidget(sl)
            self.expr_sliders[key] = sl
        row_f = QHBoxLayout()
        b_kf = QPushButton("Key Face (I)"); b_kf.clicked.connect(lambda: self._hero_uid and self.key_expression_clicked.emit(self._hero_uid))
        b_rf = QPushButton("Reset Face"); b_rf.clicked.connect(lambda: self._apply_expr_preset({}))
        row_f.addWidget(b_kf); row_f.addWidget(b_rf)
        sec_fsl.body_layout.addLayout(row_f)
        lay_c.addWidget(sec_fsl)
        lay_c.addStretch(1)


        _, lay_w = self._page_wrap("Weapons & Attachments")
        sec_att = CollapsibleSection("Attachment & Interaction", True)
        self.cmb_parent_obj = QComboBox()
        self.cmb_parent_bone = QComboBox()
        b_app = QPushButton("Attach (Keep World Position)"); b_app.clicked.connect(self._emit_attach)
        sec_att.body_layout.addWidget(QLabel("Parent:"))
        sec_att.body_layout.addWidget(self.cmb_parent_obj)
        sec_att.body_layout.addWidget(QLabel("Bone Socket:"))
        sec_att.body_layout.addWidget(self.cmb_parent_bone)
        sec_att.body_layout.addWidget(b_app)

        qg = QGridLayout(); qg.setSpacing(4)
        for idx, (lbl, bn) in enumerate([
            ("Equip Hand R", "hand_R"), ("Equip Hand L", "hand_L"),
            ("Holster Back", "spine_2"), ("Drop to World", "__world__"),
        ]):
            b = QPushButton(lbl); b.clicked.connect(lambda _=False, k=bn: self._quick_attach(k)); qg.addWidget(b, idx // 2, idx % 2)
        sec_att.body_layout.addLayout(qg)
        lay_w.addWidget(sec_att)

        sec_wp = CollapsibleSection("Built-In Weapon Submeshes", True)
        self.weapon_parts_lay = QVBoxLayout(); self.weapon_parts_lay.setSpacing(4)
        sec_wp.body_layout.addLayout(self.weapon_parts_lay)
        lay_w.addWidget(sec_wp)
        lay_w.addStretch(1)


        _, lay_cos = self._page_wrap("Cosmetics & Hero Parts")
        sec_wear = CollapsibleSection("Wear / Take Off Cosmetic", True)
        cg = QGridLayout(); cg.setSpacing(4)
        for idx, (lbl, bn) in enumerate([
            ("Wear on Head", "head"), ("Hold in Hand R", "hand_R"),
            ("Hold in Hand L", "hand_L"), ("Take Off (World)", "__world__"),
        ]):
            b = QPushButton(lbl); b.clicked.connect(lambda _=False, k=bn: self._quick_attach(k)); cg.addWidget(b, idx // 2, idx % 2)
        sec_wear.body_layout.addLayout(cg)
        lay_cos.addWidget(sec_wear)

        sec_parts = CollapsibleSection("Character Mesh Parts", True)
        self.cosmetic_parts_lay = QVBoxLayout(); self.cosmetic_parts_lay.setSpacing(4)
        sec_parts.body_layout.addLayout(self.cosmetic_parts_lay)
        lay_cos.addWidget(sec_parts)
        lay_cos.addStretch(1)


        _, lay_a = self._page_wrap("Animations & Clips")
        sec_na = CollapsibleSection("Deadlock Native Hero Clips", True)
        b_load = QPushButton("Load Built-In Game Animations"); b_load.clicked.connect(lambda: self._hero_uid and self.load_native_anims_clicked.emit(self._hero_uid))
        self.cmb_native_clip = QComboBox()
        self.cmb_native_clip.currentTextChanged.connect(lambda c: self._hero_uid and self.native_clip_selected.emit(self._hero_uid, "" if c == "(None / Keyframed)" else c))
        b_bake = QPushButton("Bake Clip to Editable Keyframes"); b_bake.clicked.connect(lambda: self._hero_uid and self.bake_native_clip_clicked.emit(self._hero_uid, self.cmb_native_clip.currentText()))
        sec_na.body_layout.addWidget(b_load); sec_na.body_layout.addWidget(self.cmb_native_clip); sec_na.body_layout.addWidget(b_bake)
        lay_a.addWidget(sec_na)

        lay_a.addStretch(1)


        _, lay_cam = self._page_wrap("Camera & Framing")
        sec_cam = CollapsibleSection("Scene Camera & Views", True)
        self.chk_scam = QCheckBox("Preview Through Scene Camera")
        self.chk_scam.toggled.connect(self.use_scene_cam_toggled)
        self.sl_fov = BlenderSlider("Camera FOV", 40.0, 18.0, 100.0, 1)
        self.sl_fov.edit_started.connect(lambda: self.edit_started.emit("Camera FOV"))
        self.sl_fov.edit_finished.connect(self.edit_finished)
        self.sl_fov.value_changed.connect(lambda v: self._cam_uid and self.camera_fov_changed.emit(self._cam_uid, v))
        sec_cam.body_layout.addWidget(self.chk_scam)
        sec_cam.body_layout.addWidget(self.sl_fov)
        vg = QGridLayout(); vg.setSpacing(4)
        for idx, (lbl, pre) in enumerate([("Front (1)", "front"), ("Left", "left"), ("Right (3)", "right"), ("Top (7)", "top"), ("3/4 (0)", "persp"), ("Frame Hero (F)", "frame")]):
            b = QPushButton(lbl); b.clicked.connect(lambda _=False, p=pre: self.view_preset_clicked.emit(p)); vg.addWidget(b, idx // 2, idx % 2)
        sec_cam.body_layout.addLayout(vg)
        lay_cam.addWidget(sec_cam)
        lay_cam.addStretch(1)
        self._cam_uid: str | None = None


        _, lay_l = self._page_wrap("Studio Lighting")
        sec_li = CollapsibleSection("Light Rig", True)
        self.cmb_light = QComboBox(); self.cmb_light.addItems(list(LIGHTING_PRESETS.keys()))
        self.cmb_light.currentTextChanged.connect(lambda s: self.scene_env_changed.emit({"lighting_preset": s, "ambient_intensity": LIGHTING_PRESETS[s]["ambient"]}))
        self.sl_amb = BlenderSlider("Ambient Fill", 0.30, 0.0, 1.0, 2)
        for sl in (self.sl_amb,):
            sl.edit_started.connect(lambda: self.edit_started.emit("Ambient Light"))
            sl.edit_finished.connect(self.edit_finished)
        self.sl_amb.value_changed.connect(lambda v: self.scene_env_changed.emit({"ambient_intensity": v}))
        self.sl_lint = BlenderSlider("Selected Light Intensity", 1.0, 0.0, 4.0, 2)
        self.sl_lint.edit_started.connect(lambda: self.edit_started.emit("Light Intensity"))
        self.sl_lint.edit_finished.connect(self.edit_finished)
        self.sl_lint.value_changed.connect(lambda v: self._cur_uid and self.light_changed.emit(self._cur_uid, self._light_color, v))
        b_lcol = QPushButton("Selected Light Color"); b_lcol.clicked.connect(self._pick_light_color)
        b_ladd = QPushButton("+ Add Point Light"); b_ladd.clicked.connect(self.add_light_clicked)
        sec_li.body_layout.addWidget(QLabel("Preset:")); sec_li.body_layout.addWidget(self.cmb_light)
        sec_li.body_layout.addWidget(self.sl_amb); sec_li.body_layout.addWidget(self.sl_lint)
        sec_li.body_layout.addWidget(b_lcol); sec_li.body_layout.addWidget(b_ladd)
        lay_l.addWidget(sec_li)
        lay_l.addStretch(1)


        _, lay_s = self._page_wrap("Scene & Deadlock Export")
        sec_env = CollapsibleSection("Environment", True)
        self.ed_scene_name = QLineEdit()
        self.ed_scene_name.editingFinished.connect(lambda: self.scene_meta_changed.emit({"name": self.ed_scene_name.text().strip() or "Taunt Scene"}))
        self.cmb_bg = QComboBox(); self.cmb_bg.addItems(list(BG_PRESETS.keys()))
        self.cmb_bg.currentTextChanged.connect(lambda s: s in BG_PRESETS and self.scene_env_changed.emit({"bg_preset": s, "bg_top": list(BG_PRESETS[s][0]), "bg_bottom": list(BG_PRESETS[s][1])}))
        self.chk_grid = QCheckBox("Show Floor Grid"); self.chk_grid.setChecked(True)
        self.chk_grid.toggled.connect(lambda b: self.scene_env_changed.emit({"show_grid": b}))
        self.chk_floor = QCheckBox("Show Studio Floor Plane")
        self.chk_floor.toggled.connect(lambda b: self.scene_env_changed.emit({"show_floor": b}))
        sec_env.body_layout.addWidget(QLabel("Scene Name:")); sec_env.body_layout.addWidget(self.ed_scene_name)
        sec_env.body_layout.addWidget(QLabel("Backdrop:")); sec_env.body_layout.addWidget(self.cmb_bg)
        sec_env.body_layout.addWidget(self.chk_grid); sec_env.body_layout.addWidget(self.chk_floor)
        lay_s.addWidget(sec_env)

        sec_ex = CollapsibleSection("Deadlock Mod Packaging", True)
        b_whl = QPushButton("Open Taunt Wheel & Build VPK"); b_whl.setObjectName("PrimaryBtn")
        b_whl.clicked.connect(self.open_taunt_wheel_clicked)
        sec_ex.body_layout.addWidget(b_whl)
        lay_s.addWidget(sec_ex)
        lay_s.addStretch(1)


    def select_tab(self, key: str) -> None:
        for idx, (k, _, _) in enumerate(self.RAIL_TABS):
            if k == key:
                self.stack.setCurrentIndex(idx)
                self._rail_btns[k].setChecked(True)
                return

    def _emit_obj_trs(self) -> None:
        if self._cur_uid:
            self.object_transform_changed.emit(
                self._cur_uid,
                [f.value() for f in self.obj_pos],
                [f.value() for f in self.obj_rot],
                [f.value() for f in self.obj_scl],
            )

    def _emit_attach(self) -> None:
        if not self._cur_uid:
            return
        idx = self.cmb_parent_obj.currentIndex()
        p_uid = self._parent_choices[idx][0] if 0 <= idx < len(self._parent_choices) else None
        bn = self.cmb_parent_bone.currentText()
        self.attach_changed.emit(self._cur_uid, p_uid, "" if bn == "(Root)" else bn)

    def _quick_attach(self, bone: str) -> None:
        if not self._cur_uid:
            return
        if bone == "__world__":
            self.attach_changed.emit(self._cur_uid, None, "")
            return
        p_uid = next((u for u, _ in self._parent_choices if u and u != self._cur_uid), None)
        if p_uid:
            self.attach_changed.emit(self._cur_uid, p_uid, bone)

    def _emit_expr(self) -> None:
        if self._hero_uid:
            self.expression_changed.emit(self._hero_uid, {k: sl.value() for k, sl in self.expr_sliders.items()})

    def _apply_expr_preset(self, preset: dict[str, float]) -> None:
        for k, sl in self.expr_sliders.items():
            sl.setValue(float(preset.get(k, 0.0)))
        if self._hero_uid:
            self.edit_started.emit("Expression")
            self._emit_expr()
            self.edit_finished.emit()

    def _pick_light_color(self) -> None:
        col = QColorDialog.getColor(QColor.fromRgbF(*self._light_color), self, "Select Light Color")
        if col.isValid() and self._cur_uid:
            self.edit_started.emit("Light Color")
            self._light_color = [round(col.redF(), 3), round(col.greenF(), 3), round(col.blueF(), 3)]
            self.light_changed.emit(self._cur_uid, self._light_color, self.sl_lint.value())
            self.edit_finished.emit()

    def update_state(
        self,
        scene: SceneDocument,
        loaded_assets: dict[str, LoadedAsset],
        eval_objects: dict[str, EvaluatedObject],
        selected_uid: str | None,
    ) -> None:
        self._cur_uid = selected_uid
        eo = eval_objects.get(selected_uid or "")
        hero = scene.get_active_hero()
        self._hero_uid = hero.uid if hero else None
        he = eval_objects.get(self._hero_uid or "")
        if he:
            for k, sl in self.expr_sliders.items():
                sl.setValue(float(he.expr_weights.get(k, 0.0)))
        self.lbl_hero_info.setText(f"Active Hero: {hero.name if hero else 'None'}")

        cam = next((o for o in scene.objects if o.obj_type == "camera"), None)
        self._cam_uid = cam.uid if cam else None
        if cam:
            self.sl_fov.setValue(cam.camera_fov)

        self.ed_scene_name.blockSignals(True); self.ed_scene_name.setText(scene.name); self.ed_scene_name.blockSignals(False)
        self.cmb_bg.blockSignals(True); self.cmb_bg.setCurrentText(scene.environment.bg_preset); self.cmb_bg.blockSignals(False)
        self.cmb_light.blockSignals(True); self.cmb_light.setCurrentText(scene.environment.lighting_preset); self.cmb_light.blockSignals(False)
        self.sl_amb.setValue(scene.environment.ambient_intensity)
        self.chk_grid.blockSignals(True); self.chk_grid.setChecked(scene.environment.show_grid); self.chk_grid.blockSignals(False)
        self.chk_floor.blockSignals(True); self.chk_floor.setChecked(scene.environment.show_floor); self.chk_floor.blockSignals(False)

        if not eo:
            return
        o = eo.obj
        self.ed_obj_name.blockSignals(True); self.ed_obj_name.setText(o.name); self.ed_obj_name.blockSignals(False)
        self.chk_obj_vis.blockSignals(True); self.chk_obj_vis.setChecked(eo.visible); self.chk_obj_vis.blockSignals(False)
        for c in range(3):
            self.obj_pos[c].setValue(eo.pos[c])
            self.obj_rot[c].setValue(eo.rot[c])
            self.obj_scl[c].setValue(eo.scale[c])

        if o.obj_type == "light":
            self._light_color = list(o.light_color)
            self.sl_lint.setValue(o.light_intensity)

        is_char = (o.obj_type == "character")

        sig = (o.uid, eo.parent_uid, eo.parent_bone, tuple((x.uid, x.name) for x in scene.objects))
        if sig != self._parents_sig:
            self._parents_sig = sig
            self._fill_parents(scene, loaded_assets, eo)
        target_char = o if is_char else hero
        t_asset = loaded_assets.get(target_char.asset_vpk_path) if target_char else None
        sig = (target_char.uid, target_char.asset_vpk_path, t_asset is not None, tuple(sorted(target_char.submesh_visibility.items()))) if target_char else None
        if sig != self._parts_sig:
            self._parts_sig = sig
            self._fill_parts(target_char, t_asset)
        h_asset = loaded_assets.get(hero.asset_vpk_path) if hero else None
        sig = (hero.uid, hero.active_clip_name, hero.asset_vpk_path, len(h_asset.clips) if h_asset else 0) if hero else None
        if sig != self._clips_sig:
            self._clips_sig = sig
            self._fill_clips(hero, h_asset)

    def _fill_parents(self, scene: SceneDocument, loaded_assets: dict[str, LoadedAsset], eo: EvaluatedObject) -> None:
        o = eo.obj
        self._parent_choices = [(None, "(World / Free)")] + [(po.uid, po.name) for po in scene.objects if po.uid != o.uid]
        self.cmb_parent_obj.blockSignals(True); self.cmb_parent_obj.clear()
        cur_p = 0
        for idx, (pu, pn) in enumerate(self._parent_choices):
            self.cmb_parent_obj.addItem(pn)
            if pu == eo.parent_uid:
                cur_p = idx
        self.cmb_parent_obj.setCurrentIndex(cur_p)
        self.cmb_parent_obj.blockSignals(False)

        self.cmb_parent_bone.blockSignals(True); self.cmb_parent_bone.clear(); self.cmb_parent_bone.addItem("(Root)")
        if eo.parent_uid:
            po = scene.get_object(eo.parent_uid)
            pa = loaded_assets.get(po.asset_vpk_path) if po else None
            if pa:
                for bn in ["hand_R", "hand_L", "head", "spine_2", "pelvis"] + [b for b in pa.skeleton.animatable_bones if b not in ("hand_R", "hand_L", "head", "spine_2", "pelvis")]:
                    if bn in pa.skeleton.by_name:
                        self.cmb_parent_bone.addItem(bn)
        self.cmb_parent_bone.setCurrentText(eo.parent_bone or "(Root)")
        self.cmb_parent_bone.blockSignals(False)

    def _fill_parts(self, target_char: SceneObject | None, t_asset: LoadedAsset | None) -> None:
        for lay in (self.weapon_parts_lay, self.cosmetic_parts_lay):
            while lay.count():
                it = lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
        if target_char and t_asset:
            for skey in t_asset.submesh_keys:
                is_wpn = any(k in skey.lower() for k in ("gun", "weapon", "sword", "bat", "bow"))
                dest_lay = self.weapon_parts_lay if is_wpn else self.cosmetic_parts_lay
                row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
                chk = QCheckBox(skey.split("(", 1)[0].split(".")[-1].strip())
                chk.setToolTip(skey)
                chk.setChecked(target_char.submesh_visibility.get(skey, next((p.shown for p in t_asset.primitives if p.submesh_key == skey), True)))
                chk.toggled.connect(lambda b, u=target_char.uid, s=skey: self.submesh_toggled.emit(u, s, b))
                row.addWidget(chk, 1)
                if len(t_asset.submesh_keys) > 1:
                    bd = QPushButton("Detach"); bd.setMaximumWidth(60)
                    bd.clicked.connect(lambda _=False, u=target_char.uid, s=skey: self.detach_submesh_clicked.emit(u, s))
                    row.addWidget(bd)
                rw = QWidget(); rw.setLayout(row)
                dest_lay.addWidget(rw)

    def _fill_clips(self, o: SceneObject | None, asset: LoadedAsset | None) -> None:
        self.cmb_native_clip.blockSignals(True); self.cmb_native_clip.clear(); self.cmb_native_clip.addItem("(None / Keyframed)")
        if asset and asset.clips:
            for cn in sorted(asset.clips.keys()):
                self.cmb_native_clip.addItem(cn)
        if o and o.active_clip_name and asset and o.active_clip_name in asset.clips:
            self.cmb_native_clip.setCurrentText(o.active_clip_name)
        self.cmb_native_clip.blockSignals(False)
