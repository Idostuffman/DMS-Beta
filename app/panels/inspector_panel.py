"""Right Dock: Bone Transform, Pose Stamps/Templates, and Taunt Properties & Audio."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tools import rig_engine


class InspectorPanel(QScrollArea):
    bone_rotation_changed = Signal(str, list)
    pelvis_offset_changed = Signal(list)
    coord_space_changed = Signal(str)
    insert_key_clicked = Signal()
    key_all_clicked = Signal()
    reset_bone_clicked = Signal()
    rest_pose_clicked = Signal()
    copy_pose_clicked = Signal()
    paste_pose_clicked = Signal()
    mirror_lr_clicked = Signal()
    symmetrize_l_to_r_clicked = Signal()
    apply_pose_stamp_clicked = Signal(str)
    apply_template_clicked = Signal(str)
    taunt_props_changed = Signal(dict)
    browse_audio_clicked = Signal()
    pick_tf2_audio_clicked = Signal()
    test_audio_clicked = Signal()
    stop_audio_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        container = QWidget()
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)

        self._selected_bone = "arm_upper_R"


        self.bone_grp = QGroupBox("Bone Transform")
        bg = QVBoxLayout(self.bone_grp)

        top_row = QHBoxLayout()
        self.lbl_bone = QLabel("Bone: arm_upper_R")
        self.lbl_bone.setStyleSheet("font-weight: 700; color: #f0a040;")
        self.cmb_space = QComboBox()
        self.cmb_space.addItems(["Local", "World"])
        self.cmb_space.currentTextChanged.connect(lambda s: self.coord_space_changed.emit(s.lower()))
        top_row.addWidget(self.lbl_bone, 1)
        top_row.addWidget(QLabel("Space:"))
        top_row.addWidget(self.cmb_space)
        bg.addLayout(top_row)

        self.rot_sliders: list[QSlider] = []
        self.rot_spins: list[QDoubleSpinBox] = []
        rot_grid = QGridLayout()
        for idx, (ax, col) in enumerate([("Rot X", "#e85858"), ("Rot Y", "#58d468"), ("Rot Z", "#5894f2")]):
            lbl = QLabel(ax)
            lbl.setStyleSheet(f"color: {col}; font-weight: 600;")
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(-1800, 1800)
            sp = QDoubleSpinBox()
            sp.setRange(-180.0, 180.0)
            sp.setSingleStep(1.0)
            sp.setDecimals(1)
            sp.setSuffix("°")
            sl.valueChanged.connect(lambda val, i=idx: self._on_rot_slider(i, val))
            sp.valueChanged.connect(lambda val, i=idx: self._on_rot_spin(i, val))
            rot_grid.addWidget(lbl, idx, 0)
            rot_grid.addWidget(sl, idx, 1)
            rot_grid.addWidget(sp, idx, 2)
            self.rot_sliders.append(sl)
            self.rot_spins.append(sp)
        bg.addLayout(rot_grid)

        self.pelvis_box = QGroupBox("Pelvis Translation Offset")
        pg = QGridLayout(self.pelvis_box)
        self.pelvis_spins: list[QDoubleSpinBox] = []
        for idx, ax in enumerate(["X", "Y", "Z"]):
            sp = QDoubleSpinBox()
            sp.setRange(-80.0, 80.0)
            sp.setSingleStep(0.5)
            sp.setDecimals(2)
            sp.valueChanged.connect(self._on_pelvis_spin)
            pg.addWidget(QLabel(ax), 0, idx * 2)
            pg.addWidget(sp, 0, idx * 2 + 1)
            self.pelvis_spins.append(sp)
        bg.addWidget(self.pelvis_box)

        pose_btns = QGridLayout()
        for idx, (txt, sig, accent) in enumerate([
            ("Insert Key (I)", self.insert_key_clicked, True),
            ("Key All Bones", self.key_all_clicked, False),
            ("Reset Bone", self.reset_bone_clicked, False),
            ("Rest Pose", self.rest_pose_clicked, False),
            ("Copy Pose", self.copy_pose_clicked, False),
            ("Paste Pose", self.paste_pose_clicked, False),
            ("Mirror L↔R", self.mirror_lr_clicked, False),
            ("Sym L→R", self.symmetrize_l_to_r_clicked, False),
        ]):
            b = QPushButton(txt)
            if accent:
                b.setObjectName("AccentBtn")
            b.clicked.connect(sig)
            pose_btns.addWidget(b, idx // 2, idx % 2)
        bg.addLayout(pose_btns)
        root.addWidget(self.bone_grp)


        lib_grp = QGroupBox("Pose Library & 3D Templates")
        lg = QVBoxLayout(lib_grp)
        stamp_grid = QGridLayout()
        for idx, name in enumerate(rig_engine.POSE_STAMPS.keys()):
            b = QPushButton(name)
            b.clicked.connect(lambda _=False, n=name: self.apply_pose_stamp_clicked.emit(n))
            stamp_grid.addWidget(b, idx // 2, idx % 2)
        lg.addLayout(stamp_grid)

        tmpl_row = QHBoxLayout()
        self.cmb_template = QComboBox()
        self.cmb_template.addItems(list(rig_engine.STUDIO_TEMPLATES.keys()))
        b_apply_tmpl = QPushButton("Load Template")
        b_apply_tmpl.clicked.connect(lambda: self.apply_template_clicked.emit(self.cmb_template.currentText()))
        tmpl_row.addWidget(self.cmb_template, 1)
        tmpl_row.addWidget(b_apply_tmpl)
        lg.addLayout(tmpl_row)
        root.addWidget(lib_grp)


        prop_grp = QGroupBox("Taunt Properties & Audio")
        pr = QGridLayout(prop_grp)
        self.ed_title = QLineEdit()
        self.ed_subtitle = QLineEdit()
        self.ed_badge = QLineEdit()
        self.chk_looping = QCheckBox("Looping Taunt")
        self.chk_hide_props = QCheckBox("Hide Gun & Book During Taunt")
        self.sp_duration = QDoubleSpinBox()
        self.sp_duration.setRange(0.2, 60.0)
        self.sp_duration.setSingleStep(0.2)
        self.sp_fps = QSpinBox()
        self.sp_fps.setRange(12, 60)
        self.sp_cam = QDoubleSpinBox()
        self.sp_cam.setRange(25.0, 140.0)

        for w in (self.ed_title, self.ed_subtitle, self.ed_badge):
            w.editingFinished.connect(self._emit_props)
        for w in (self.chk_looping, self.chk_hide_props):
            w.toggled.connect(self._emit_props)
        for w in (self.sp_duration, self.sp_fps, self.sp_cam):
            w.valueChanged.connect(self._emit_props)

        pr.addWidget(QLabel("Title:"), 0, 0); pr.addWidget(self.ed_title, 0, 1)
        pr.addWidget(QLabel("Subtitle:"), 1, 0); pr.addWidget(self.ed_subtitle, 1, 1)
        pr.addWidget(QLabel("Badge:"), 2, 0); pr.addWidget(self.ed_badge, 2, 1)
        pr.addWidget(QLabel("Duration (s):"), 3, 0); pr.addWidget(self.sp_duration, 3, 1)
        pr.addWidget(QLabel("FPS:"), 4, 0); pr.addWidget(self.sp_fps, 4, 1)
        pr.addWidget(QLabel("Cam Dist:"), 5, 0); pr.addWidget(self.sp_cam, 5, 1)
        pr.addWidget(self.chk_looping, 6, 0, 1, 2)
        pr.addWidget(self.chk_hide_props, 7, 0, 1, 2)

        self.cmb_audio_mode = QComboBox()
        self.cmb_audio_mode.addItems(["none", "once", "loop", "random"])
        self.cmb_audio_mode.currentTextChanged.connect(self._emit_props)
        self.sp_vol = QDoubleSpinBox()
        self.sp_vol.setRange(0.0, 1.0)
        self.sp_vol.setSingleStep(0.05)
        self.sp_vol.valueChanged.connect(self._emit_props)
        self.lbl_audio_src = QLabel("No audio")
        self.lbl_audio_src.setWordWrap(True)
        self.lbl_audio_src.setStyleSheet("color: #9ba3b2; font-size: 8pt;")

        pr.addWidget(QLabel("Audio Mode:"), 8, 0); pr.addWidget(self.cmb_audio_mode, 8, 1)
        pr.addWidget(QLabel("Volume:"), 9, 0); pr.addWidget(self.sp_vol, 9, 1)
        pr.addWidget(self.lbl_audio_src, 10, 0, 1, 2)

        aud_btns = QHBoxLayout()
        b_wav = QPushButton("Browse Audio")
        b_wav.clicked.connect(self.browse_audio_clicked)
        b_tf2_a = QPushButton("Pick TF2 Sound")
        b_tf2_a.clicked.connect(self.pick_tf2_audio_clicked)
        aud_btns.addWidget(b_wav)
        aud_btns.addWidget(b_tf2_a)
        pr.addLayout(aud_btns, 11, 0, 1, 2)

        aud_play = QHBoxLayout()
        b_play_a = QPushButton("▶ Test Audio")
        b_play_a.clicked.connect(self.test_audio_clicked)
        b_stop_a = QPushButton("■ Stop")
        b_stop_a.clicked.connect(self.stop_audio_clicked)
        aud_play.addWidget(b_play_a)
        aud_play.addWidget(b_stop_a)
        pr.addLayout(aud_play, 12, 0, 1, 2)

        root.addWidget(prop_grp)
        root.addStretch(1)

    def _on_rot_slider(self, idx: int, val: int) -> None:
        deg = val / 10.0
        self.rot_spins[idx].blockSignals(True)
        self.rot_spins[idx].setValue(deg)
        self.rot_spins[idx].blockSignals(False)
        self.bone_rotation_changed.emit(self._selected_bone, [s.value() for s in self.rot_spins])

    def _on_rot_spin(self, idx: int, val: float) -> None:
        self.rot_sliders[idx].blockSignals(True)
        self.rot_sliders[idx].setValue(int(round(val * 10.0)))
        self.rot_sliders[idx].blockSignals(False)
        self.bone_rotation_changed.emit(self._selected_bone, [s.value() for s in self.rot_spins])

    def _on_pelvis_spin(self) -> None:
        self.pelvis_offset_changed.emit([s.value() for s in self.pelvis_spins])

    def _emit_props(self) -> None:
        self.taunt_props_changed.emit({
            "title": self.ed_title.text().strip() or "Custom Taunt",
            "subtitle": self.ed_subtitle.text().strip() or "Custom",
            "badge": self.ed_badge.text().strip() or "TAUNT",
            "duration": float(self.sp_duration.value()),
            "fps": int(self.sp_fps.value()),
            "camera_distance": float(self.sp_cam.value()),
            "looping": self.chk_looping.isChecked(),
            "hide_props": self.chk_hide_props.isChecked(),
            "audio_mode": self.cmb_audio_mode.currentText(),
            "audio_volume": float(self.sp_vol.value()),
        })

    def set_bone_transform(self, bone_name: str, rot_xyz: list[float], pelvis_xyz: list[float], editable: bool) -> None:
        self._selected_bone = bone_name
        self.lbl_bone.setText(f"Bone: {bone_name}")
        self.bone_grp.setEnabled(editable)
        for i in range(3):
            self.rot_spins[i].blockSignals(True)
            self.rot_sliders[i].blockSignals(True)
            v = float(rot_xyz[i])
            self.rot_spins[i].setValue(v)
            self.rot_sliders[i].setValue(int(round(v * 10.0)))
            self.rot_spins[i].blockSignals(False)
            self.rot_sliders[i].blockSignals(False)

            self.pelvis_spins[i].blockSignals(True)
            self.pelvis_spins[i].setValue(float(pelvis_xyz[i]))
            self.pelvis_spins[i].blockSignals(False)
        self.pelvis_box.setEnabled(editable and bone_name == "pelvis")

    def set_taunt_props(self, taunt: dict[str, Any]) -> None:
        widgets = (
            self.ed_title, self.ed_subtitle, self.ed_badge,
            self.chk_looping, self.chk_hide_props,
            self.sp_duration, self.sp_fps, self.sp_cam,
            self.cmb_audio_mode, self.sp_vol,
        )
        for w in widgets:
            w.blockSignals(True)
        self.ed_title.setText(str(taunt.get("title", "")))
        self.ed_subtitle.setText(str(taunt.get("subtitle", "")))
        self.ed_badge.setText(str(taunt.get("badge", "TAUNT")))
        self.sp_duration.setValue(float(taunt.get("duration", 2.0)))
        self.sp_fps.setValue(int(taunt.get("fps", 30)))
        self.sp_cam.setValue(float(taunt.get("camera_distance", 50.0)))
        self.chk_looping.setChecked(bool(taunt.get("looping", False)))
        self.chk_hide_props.setChecked(bool(taunt.get("hide_props", True)))
        self.cmb_audio_mode.setCurrentText(str(taunt.get("audio_mode", "none")))
        self.sp_vol.setValue(float(taunt.get("audio_volume", 0.9)))
        src_txt = taunt.get("audio_import_path") or ", ".join(taunt.get("audio_tf2_sources") or []) or "No audio"
        self.lbl_audio_src.setText(src_txt)
        for w in widgets:
            w.blockSignals(False)
