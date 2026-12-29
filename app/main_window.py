"""Main window: SFM-style layout, and the single place where poses, keys, undo and playback are applied."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QElapsedTimer, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import QDockWidget, QLabel, QMainWindow, QMessageBox, QPushButton, QSizePolicy, QTabWidget, QToolBar, QWidget

import modkit
from app import clip_edit, mode as view_mode, recovery
from app.clip_sound import Player
from app.editor_base import ABRAMS_VPK, OBJ_CHANNELS, START_HINT, _AssetExtractThread
from app.editor_clip import ClipPart
from app.editor_files import FilesPart
from app.editor_objects import ObjectsPart
from app.editor_poses import PosesPart
from app.icons import get_icon
from app.panels.animation_set_panel import AnimationSetPanel
from app.panels.asset_browser import AssetBrowserPanel
from app.panels.properties_panel import PropertiesPanel
from app.panels.timeline_panel import TOOLS, TimelinePanel
from app.scene_graph import create_default_scene, EvaluatedObject, SceneDocument
from app.theme import C
from app.universal_glb import build_detached_submesh_asset, load_glb_asset, LoadedAsset
from app.viewport_3d import ViewportContainer
from app.widgets import SegmentedToggle
from modkit import ModError
from tools import asset_catalog, extract_game_model, rig_engine, taunt_studio_pipeline as pipe


class MainWindow(PosesPart, ObjectsPart, ClipPart, FilesPart, QMainWindow):
    _hero_read = Signal(str, object, str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Deadlock Taunt Maker")
        self.resize(1600, 960)

        self.manifest: dict[str, Any] = pipe.load_manifest()
        self.scene: SceneDocument = create_default_scene()
        self.scene_file_path: Path | None = None
        self.loaded_assets: dict[str, LoadedAsset] = {}
        self.eval_objects: dict[str, EvaluatedObject] = {}

        hero = self.scene.get_active_hero()
        self.selected_uid: str | None = hero.uid if hero else None
        self.controls: list[str] = []
        self.current_frame: int = 0
        self.play_frame: float = 0.0
        self.playing: bool = False
        self.autokey: bool = True
        self.rev: int = 0
        self.pending: dict[tuple[str, str], Any] = {}
        self._over_pose = [0, 0]
        self.copied_pose: tuple[list[float], dict[str, list[float]], dict[str, float]] | None = None
        self.copied_keys: list[Any] = []
        self._paste_kind = "pose"
        self.undo_stack = rig_engine.UndoStack(max_size=60)
        self._edit: dict[str, Any] | None = None
        self._saved_rev = 0
        self._extract_threads: list[_AssetExtractThread] = []
        self.studio_window: Any = None
        self._recovery = recovery.Copy()
        self._recovery_rev: Any = 0
        self.clip_project: dict[str, str] = {}
        self._asked_recovery = False
        self.taunt_id = ""
        self.sound = Player(self)
        self._rounds = 0

        self.vp_container = ViewportContainer(self)
        self.viewport = self.vp_container.viewport
        self.setCentralWidget(self.vp_container)
        self.anim_set = AnimationSetPanel(self)
        self.asset_browser = AssetBrowserPanel(self)
        self.properties = PropertiesPanel(self)
        self.timeline = TimelinePanel(self)

        self._build_docks()
        self._build_menus_and_toolbar()
        self._connect_signals()

        self.play_timer = QTimer(self)
        self.play_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.play_timer.setInterval(8)
        self.play_timer.timeout.connect(self._on_play_tick)
        self.play_clock = QElapsedTimer()
        self.recovery_timer = QTimer(self, interval=15000)
        self.recovery_timer.timeout.connect(self._keep_recovery)
        self.recovery_timer.start()

        self._hero_read.connect(self._on_hero_read)
        self.asset_browser.load_catalog(self.deadlock_dir)
        self._set_edit_mode("pose")
        self.refresh()
        self.statusBar().showMessage(START_HINT)

    @property
    def deadlock_dir(self) -> str:
        return self.manifest.get("paths", {}).get("deadlock_citadel_dir", "")

    @property
    def selected_bones(self) -> list[str]:
        return [c[5:] for c in self.controls if c.startswith("bone:")]

    def _load_default_hero(self) -> None:
        """Abrams for a new taunt, read beside the window so that it doesn't freeze. A scene or an animation that is opened brings its own hero."""
        hero, folder = self.scene.get_active_hero(), self.deadlock_dir
        if not hero or hero.asset_vpk_path != ABRAMS_VPK or ABRAMS_VPK in self.loaded_assets:
            return
        self.statusBar().showMessage("Loading Abrams")

        def work() -> None:
            asset, wrong = None, ""
            try:
                if extract_game_model.ABRAMS_GLB.exists():
                    asset = load_glb_asset(ABRAMS_VPK, extract_game_model.ABRAMS_GLB)
            except Exception:
                pass
            try:
                asset = asset or load_glb_asset(ABRAMS_VPK, asset_catalog.extract_asset_glb(ABRAMS_VPK, folder))
            except Exception as exc:
                wrong = str(exc)
            try:
                self._hero_read.emit(ABRAMS_VPK, asset, wrong)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _on_hero_read(self, vpk: str, asset: Any, wrong: str) -> None:
        if asset is None:
            self.statusBar().showMessage(f"Abrams could not be loaded ({wrong}). Check the Deadlock folder in Settings.", 7000)
            return
        self.loaded_assets.setdefault(vpk, asset)
        if self.statusBar().currentMessage() == "Loading Abrams":
            self.statusBar().showMessage(START_HINT)
        self.refresh()

    def _build_docks(self) -> None:
        self.setDockOptions(
            QMainWindow.DockOption.AnimatedDocks | QMainWindow.DockOption.AllowNestedDocks
        )
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)

        def dock(title: str, widget: QWidget, area: Qt.DockWidgetArea, name: str) -> QDockWidget:
            d = QDockWidget(title, self)
            d.setObjectName(name)
            d.setWidget(widget)
            self.addDockWidget(area, d)
            return d

        self.dock_left = dock("Animation Set Editor", self.anim_set, Qt.DockWidgetArea.LeftDockWidgetArea, "anim_set")
        self.dock_left.setMinimumWidth(270)
        self.right_tabs = QTabWidget()
        self.right_tabs.addTab(self.properties, "Properties")
        self.right_tabs.addTab(self.asset_browser, "Asset Browser")
        self.dock_props = dock("Tools", self.right_tabs, Qt.DockWidgetArea.RightDockWidgetArea, "tools")
        self.dock_props.setMinimumWidth(300)
        self.dock_timeline = dock("Timeline", self.timeline, Qt.DockWidgetArea.BottomDockWidgetArea, "timeline")
        self.resizeDocks([self.dock_left, self.dock_props], [310, 320], Qt.Orientation.Horizontal)
        self.resizeDocks([self.dock_timeline], [270], Qt.Orientation.Vertical)

    def _build_menus_and_toolbar(self) -> None:
        mb = self.menuBar()

        def menu(title: str, items: list[Any]) -> Any:
            m = mb.addMenu(title)
            for it in items:
                if it is None:
                    m.addSeparator()
                elif len(it) == 3:
                    m.addAction(it[0], it[1], QKeySequence(it[2]))
                else:
                    m.addAction(it[0], it[1])
            return m

        view = self.viewport.set_view_preset
        menu("&File", [
            ("New Scene", self._new_scene, "Ctrl+N"), ("Open Scene", self._open_scene, "Ctrl+O"),
            ("Save Scene", self._save_scene, "Ctrl+S"), ("Save Scene As", self._save_scene_as, "Ctrl+Shift+S"), None,
            ("Hero Animations", self._show_animations, "Ctrl+H"), ("Import TF2 Taunt", self._import_tf2_to_scene), ("Import Animation File", self._import_file_to_scene), None,
            ("Settings and Paths", self._open_settings), ("Exit", self.close)])
        menu("&Edit", [
            ("Undo", self._undo, "Ctrl+Z"), ("Redo", self._redo, "Ctrl+Y"), None,
            ("Copy Keys or Pose", self._copy, "Ctrl+C"), ("Paste", self._paste, "Ctrl+V"), ("Delete Keys or Object", self._delete, "Del"), None,
            ("Select All Keys", lambda: self.timeline.select_all(), "Ctrl+A"),
            ("Duplicate Object", lambda: self.selected_uid and self._duplicate_object(self.selected_uid), "Ctrl+D")])
        menu("&Pose", [
            ("Set Key", self._key_selected, "I"), ("Key Whole Pose", self._key_all, "Shift+I"), None,
            ("Mirror Pose", lambda: self._mirror_pose("swap"), "Ctrl+M"), ("Copy Left Side to Right", lambda: self._mirror_pose("l_to_r")),
            ("Copy Right Side to Left", lambda: self._mirror_pose("r_to_l")), None,
            ("Reset Selected Controls", self._reset_controls, "Ctrl+R"), ("Switch Pose / Object Mode", self._toggle_edit_mode, "M")])
        menu("&Timeline", [
            ("Play / Pause", self._toggle_play, "Space"), ("Go to Start", lambda: self._set_frame(0), "Home"),
            ("Go to End", lambda: self._set_frame(self.scene.total_frames()), "End"),
            ("Previous Frame", lambda: self._set_frame(self.current_frame - 1), "Left"), ("Next Frame", lambda: self._set_frame(self.current_frame + 1), "Right"),
            ("Previous Key", lambda: self._jump_key(-1), "Ctrl+Left"), ("Next Key", lambda: self._jump_key(1), "Ctrl+Right"), None,
            ("Dope Sheet", lambda: self.timeline.set_mode("dope"), "F2"), ("Motion Editor", lambda: self.timeline.set_mode("motion"), "F3"),
            ("Graph Editor", lambda: self.timeline.set_mode("graph"), "F4"), None,
            *[(text, lambda k=key: self._clip_tool(k)) for text, key in TOOLS], None,
            ("Add Music or a Voice Line", lambda: self._clip_tool("sound"))])
        self.timeline.fill_kinds(next(a.menu() for a in self.menuBar().actions() if a.text() == "&Timeline").addMenu("After the Selected Keys"))
        m_view = menu("&View", [
            ("Front", lambda: view("front"), "1"), ("Right", lambda: view("right"), "3"), ("Top", lambda: view("top"), "7"),
            ("Three-Quarter", lambda: view("persp"), "0"), ("Frame Selected / Fit Timeline", self._frame_view, "F"), None])
        for d in (self.dock_left, self.dock_props, self.dock_timeline):
            m_view.addAction(d.toggleViewAction())
        menu("&Export", [
            ("Taunt Wheel and Mod Builder", self._open_taunt_wheel, "Ctrl+B")])
        redo = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        redo.activated.connect(self._redo)
        tab = QShortcut(QKeySequence(Qt.Key.Key_Tab), self.viewport)
        tab.setContext(Qt.ShortcutContext.WidgetShortcut)
        tab.activated.connect(self._toggle_edit_mode)

        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(tb)
        self.seg_mode = SegmentedToggle([("pose", "Pose", "pose"), ("object", "Object", "object")])
        self.seg_mode.setToolTip("Pose the hero's bones, or place whole objects (M)")
        self.seg_mode.changed.connect(self._set_edit_mode)
        adv = [tb.addWidget(self.seg_mode), tb.addSeparator()]
        group = QActionGroup(self)
        self._tool_acts: dict[str, QAction] = {}
        for mode, ic, tip, keys in (
            ("select", "select", "Select (Q)", ["Q"]), ("move", "move", "Move: drag hands, feet, elbows, knees or the pelvis (W or G)", ["W", "G"]),
            ("rotate", "rotate", "Rotate (E or R)", ["E", "R"]), ("scale", "scale", "Scale objects (S)", ["S"]),
        ):
            a = QAction(get_icon(ic, C["text"]), "", self)
            a.setToolTip(tip)
            a.setCheckable(True)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.triggered.connect(lambda _=False, m=mode: self._set_gizmo_mode(m))
            group.addAction(a)
            tb.addAction(a)
            self._tool_acts[mode] = a
        self._tool_acts["rotate"].setChecked(True)
        tb.addSeparator()
        self.seg_space = SegmentedToggle([("local", "Local", None), ("world", "World", None)])
        self.seg_space.changed.connect(lambda v: self._set_vp_flag("coord_space", v))
        adv += [tb.addWidget(self.seg_space), tb.addSeparator()]
        self._advanced = adv
        for ic, tip, fn in (("undo", "Undo (Ctrl+Z)", self._undo), ("redo", "Redo (Ctrl+Y)", self._redo)):
            a = QAction(get_icon(ic, C["text"]), "", self)
            a.setToolTip(tip)
            a.triggered.connect(fn)
            tb.addAction(a)
        for part in ("left", "title", "right"):
            if part == "title":
                self.lbl_title = QLabel(objectName="Title")
                tb.addWidget(self.lbl_title)
            else:
                sp = QWidget()
                sp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                tb.addWidget(sp)
        b_whl = QPushButton("Taunt Wheel and Install", objectName="PrimaryBtn")
        b_whl.setToolTip("Add this animation to the in-game wheel, then build or install the mod (Ctrl+B)")
        b_whl.clicked.connect(self._open_taunt_wheel)
        self.act_wheel = tb.addWidget(b_whl)
        b_clip = QPushButton("Use in My Mod", objectName="PrimaryBtn")
        b_clip.setToolTip("Replace the hero's animation in your mod with what you made here (Ctrl+S)")
        b_clip.clicked.connect(self._send_clip)
        self.act_clip = tb.addWidget(b_clip)
        self.act_clip.setVisible(False)
        b_taunt = QPushButton("Save to My Taunts", objectName="PrimaryBtn")
        b_taunt.setToolTip("Put your changes into the taunt on the wheel (Ctrl+S)")
        b_taunt.clicked.connect(self._save_taunt)
        self.act_taunt = tb.addWidget(b_taunt)
        self.act_taunt.setVisible(False)
        b_test = QPushButton("Try it in the game")
        b_test.setToolTip("Put this into your mod, install it, and start Deadlock in the Sandbox with this hero (Ctrl+T)")
        b_test.clicked.connect(self._test_in_game)
        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(self._test_in_game)
        self.act_test = tb.addWidget(b_test)
        self.act_test.setVisible(False)
        self.seg_view = SegmentedToggle([("simple", "Simple", None), ("advanced", "Advanced", None)])
        self.seg_view.setToolTip("Simple: poses, Play, the timeline and Save. Advanced adds the curve editors, objects and the finer tools. The shortcuts work in both.")
        self.seg_view.changed.connect(lambda k: view_mode.choose(k == "simple"))
        tb.addWidget(self.seg_view)
        view_mode.changed.connect(self._show_mode)
        self._show_mode()

    def _show_mode(self) -> None:
        easy = view_mode.simple()
        self.seg_view.setCurrent("simple" if easy else "advanced")
        for a in self._advanced:
            a.setVisible(not easy)
        self.timeline.simple(easy)
        self.anim_set.simple(easy)

    def _connect_signals(self) -> None:
        vp, an, tl, pr, ab = self.viewport, self.anim_set, self.timeline, self.properties, self.asset_browser
        vp.object_selected.connect(self._on_object_selected)
        vp.bone_selected.connect(self._on_bone_picked)
        vp.object_transformed.connect(self._on_object_transformed)
        vp.pose_edited.connect(self._apply_values)
        for src in (vp, an, pr):
            src.edit_started.connect(self._begin_edit)
            src.edit_finished.connect(self._end_edit)

        an.controls_selected.connect(self._on_controls_selected)
        an.values_edited.connect(self._apply_values)
        an.preset_changed.connect(self._on_preset)
        an.copy_clicked.connect(self._copy_pose)
        an.paste_clicked.connect(self._paste_pose)
        an.mirror_clicked.connect(self._mirror_pose)
        an.visibility_toggled.connect(self._on_visibility_changed)
        an.add_light_clicked.connect(self._add_light)
        an.add_camera_clicked.connect(self._add_camera)
        an.duplicate_clicked.connect(self._duplicate_object)
        an.delete_clicked.connect(self._delete_object)
        an.quick_attach_requested.connect(self._on_quick_attach)
        an.focus_clicked.connect(lambda uid: (self._on_object_selected(uid), vp.set_view_preset("frame")))

        ab.switch_hero_clicked.connect(self._on_switch_hero_requested)
        ab.spawn_asset_clicked.connect(self._on_spawn_asset_requested)
        ab.apply_template_clicked.connect(lambda n: self.scene.get_active_hero() and self._on_apply_template(self.scene.get_active_hero().uid, n))
        ab.apply_pose_clicked.connect(self._apply_pose_stamp)
        ab.import_tf2_clicked.connect(self._import_tf2_to_scene)
        ab.import_file_clicked.connect(self._import_file_to_scene)
        pr.import_tf2_clicked.connect(self._import_tf2_to_scene)
        pr.import_file_clicked.connect(self._import_file_to_scene)

        self.properties.object_renamed.connect(self._on_object_renamed)
        self.properties.object_visibility_changed.connect(self._on_visibility_changed)
        self.properties.object_transform_changed.connect(self._on_object_transformed)
        self.properties.key_object_clicked.connect(self._key_object_trs)
        self.properties.reset_object_clicked.connect(self._reset_object_trs)
        self.properties.light_changed.connect(self._on_light_changed)
        self.properties.camera_fov_changed.connect(self._on_camera_fov_changed)
        self.properties.use_scene_cam_toggled.connect(self.viewport.set_scene_camera)
        self.properties.view_preset_clicked.connect(self.viewport.set_view_preset)
        self.properties.add_light_clicked.connect(self._add_light)
        self.properties.apply_pose_stamp_clicked.connect(self._apply_pose_stamp)
        self.properties.attach_changed.connect(self._on_attach_changed)
        self.properties.submesh_toggled.connect(self._on_submesh_toggled)
        self.properties.detach_submesh_clicked.connect(self._on_detach_submesh)
        self.properties.expression_changed.connect(self._on_expression_changed)
        self.properties.key_expression_clicked.connect(self._key_expression)
        self.properties.load_native_anims_clicked.connect(self._load_native_anims)
        self.properties.native_clip_selected.connect(self._on_native_clip_selected)
        self.properties.bake_native_clip_clicked.connect(self._on_bake_native_clip)
        self.properties.apply_template_clicked.connect(self._on_apply_template)
        self.properties.scene_env_changed.connect(self._on_scene_env_changed)
        self.properties.scene_meta_changed.connect(self._on_scene_meta_changed)
        self.properties.open_taunt_wheel_clicked.connect(self._open_taunt_wheel)

        tl.play_toggled.connect(self._toggle_play)
        tl.stop_clicked.connect(self._stop_to_start)
        tl.frame_changed.connect(self._set_frame)
        tl.prev_key_clicked.connect(lambda: self._jump_key(-1))
        tl.next_key_clicked.connect(lambda: self._jump_key(1))
        tl.autokey_toggled.connect(self._set_autokey)
        tl.key_selected_clicked.connect(self._key_selected)
        tl.key_all_clicked.connect(self._key_all)
        tl.loop_toggled.connect(lambda v: self._set_scene_value("looping", bool(v)))
        tl.speed_changed.connect(self._on_speed_changed)
        tl.frames_changed.connect(lambda n: self._set_scene_value("duration", n / max(1, self.scene.fps)))
        tl.fps_changed.connect(self._on_fps_changed)
        tl.interpolation_changed.connect(lambda i: self._set_scene_value("interpolation", i))
        tl.kind_requested.connect(self._set_kind)
        tl.tool_requested.connect(self._clip_tool)
        tl.volume_requested.connect(lambda v: self._set_sound("Sound Volume", volume=v))
        tl.lane.edit_started.connect(self._begin_edit)
        tl.lane.moved.connect(self._move_sound)
        tl.lane.edit_finished.connect(self._end_edit)
        self.vp_container.plant_clicked.connect(self._plant_feet)
        self.sound.trouble.connect(lambda text: self.statusBar().showMessage(text, 8000))
        tl.mode_changed.connect(lambda _m: self.refresh(False))
        tl.edit_started.connect(self._begin_edit)
        tl.keys_edited.connect(self._on_keys_edited)
        tl.delete_keys_requested.connect(self._delete)
        tl.copy_keys_requested.connect(self._copy)
        tl.paste_keys_requested.connect(self._paste)
        tl.control_clicked.connect(lambda u, c: self._on_controls_selected(u, ["bone:pelvis", "pelvis_pos"] if c in ("bone:pelvis", "pelvis_pos") else [c]))


    def refresh(self, panels: bool = True) -> None:
        """Evaluate the current frame and update the views. Panels are skipped during playback and scrubbing drags."""
        total = self.scene.total_frames()
        self.current_frame = max(0, min(total, self.current_frame))
        frame = self.play_frame if self.playing else float(self.current_frame)
        self.eval_objects = self.scene.evaluate_scene(frame, self.loaded_assets, self.pending)
        vp = self.viewport
        vp.playing = self.playing
        vp.hud_autokey = self.autokey
        vp.hud_unkeyed = bool(self.pending)
        if vp.show_onion_skin and not self.playing:
            self._update_onion()
        vp.set_scene_state(self.scene, self.loaded_assets, self.eval_objects, self.selected_uid, self.selected_bones)
        self.timeline.set_state(self.scene, [(self.selected_uid or "", c) for c in self._timeline_controls()], frame, self.playing, self.autokey, self.rev)
        if self.playing or not panels:
            return
        hero = self.scene.get_active_hero()
        dirty = "*" if self.rev != self._saved_rev else ""
        clip = self._is_clip()
        self.act_clip.setVisible(clip)
        self.act_wheel.setVisible(not clip)
        self.act_taunt.setVisible(bool(self.taunt_id) and not clip)
        self.act_test.setVisible(clip or bool(self.taunt_id and self.studio_window))
        self.vp_container.btn_plant.setChecked(bool(hero and hero.planted))
        self.lbl_title.setText(f"{self.scene.name}{dirty}   ({hero.name if hero else 'no hero'})")
        self.anim_set.rebuild(self.scene, self.loaded_assets)
        self.anim_set.show_selection(self.selected_uid, self.controls)
        eo = self.eval_objects.get(self.selected_uid or "")
        rows = self.controls or (OBJ_CHANNELS if eo and eo.obj.obj_type != "character" else [])
        self.anim_set.update_values(eo, rows, self._target_text())
        self.properties.update_state(self.scene, self.loaded_assets, self.eval_objects, self.selected_uid)


    def _restore(self, step: tuple[str, Any] | None, word: str, keep_pose: bool = False) -> None:
        if not step:
            self.statusBar().showMessage(f"Nothing to {word.lower()}.", 2000)
            return
        label, state = step
        self.scene = SceneDocument.from_dict(state)
        if not keep_pose:
            self.pending.clear()
        self._edit = None
        self.rev += 1
        if not self.scene.get_object(self.selected_uid):
            hero = self.scene.get_active_hero()
            self._select(hero.uid if hero else None)
        self._ensure_assets()
        self.refresh()
        self._replay_sound()
        self.statusBar().showMessage(f"{word}: {label}", 2500)

    def _undo(self) -> None:
        over, back = self._over_pose
        if self.pending and not over:
            self.pending.clear()
            self.refresh()
            return
        step = self.undo_stack.undo(self.scene.to_dict())
        self._restore(step, "Undo", bool(self.pending))
        if step:
            self._over_pose = [over - 1, back + 1] if self.pending else [0, 0]

    def _redo(self) -> None:
        over, back = self._over_pose
        step = self.undo_stack.redo(self.scene.to_dict())
        self._restore(step, "Redo", bool(self.pending and back))
        if step:
            self._over_pose = [over + 1, back - 1] if self.pending else [0, 0]

    def _select(self, uid: str | None, controls: list[str] | None = None) -> None:
        self.selected_uid = uid
        self.controls = list(controls or [])

    def _on_object_selected(self, uid: str) -> None:
        self._select(uid)
        o = self.scene.get_object(uid)
        if o:
            if o.obj_type != "character" and self.viewport.edit_mode == "pose":
                self._set_edit_mode("object")
            elif o.obj_type == "character" and self.viewport.edit_mode == "object" and self.sender() is self.anim_set:
                self._set_edit_mode("pose")
            tab = {"light": "lighting", "camera": "camera", "weapon": "weapons", "cosmetic": "cosmetics", "prop": "transform"}.get(o.obj_type)
            if tab:
                self.properties.select_tab(tab)
        self.refresh()

    def _on_controls_selected(self, uid: str, controls: list[str]) -> None:
        if not controls:
            self._on_object_selected(uid)
            return
        self._select(uid, controls)
        self._set_edit_mode("object" if controls[0].startswith("obj_") else "pose")
        self.refresh()

    def _on_bone_picked(self, bone: str, add: bool) -> None:
        chs = ["bone:pelvis", "pelvis_pos"] if bone == "pelvis" else [f"bone:{bone}"]
        if add and all(c in self.controls for c in chs):
            self.controls = [c for c in self.controls if c not in chs]
        else:
            self.controls = [c for c in self.controls if c not in chs] + chs if add else chs
        self.refresh()

    def _toggle_edit_mode(self) -> None:
        self._set_edit_mode("object" if self.viewport.edit_mode == "pose" else "pose")
        self.refresh()

    def _set_edit_mode(self, mode: str) -> None:
        hero = self.scene.get_active_hero()
        if mode == "pose" and hero and self.selected_uid != hero.uid:
            self._select(hero.uid)
        self.viewport.edit_mode = mode
        self.seg_mode.setCurrent(mode, emit=False)
        self.viewport.update(); self.viewport.overlay.update()

    def _set_gizmo_mode(self, mode: str) -> None:
        self.viewport.gizmo_mode = mode
        if mode in self._tool_acts:
            self._tool_acts[mode].setChecked(True)
        self.viewport.update(); self.viewport.overlay.update()

    def _set_vp_flag(self, attr: str, val: Any) -> None:
        setattr(self.viewport, attr, val)
        self.viewport.update(); self.viewport.overlay.update()


    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._load_default_hero)
        if not self._asked_recovery:
            self._asked_recovery = True
            QTimer.singleShot(0, self._offer_recovery)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._confirm_discard():
            event.ignore()
            return
        self.play_timer.stop()
        self.playing = False
        self.sound.close()
        for th in self._extract_threads:
            th.wait(3000)
        self.pending.clear()
        self._drop_recovery()
        self._saved_rev = self.rev
        event.accept()

    def _start_scene(self, scene: SceneDocument, path: Path | None) -> None:
        if self.playing:
            self._toggle_play()
        self.scene, self.scene_file_path, self.clip_project, self.taunt_id = scene, path, {}, ""
        self.undo_stack = rig_engine.UndoStack(max_size=60)
        self.pending.clear()
        self._edit = None
        self.current_frame = 0
        self.rev += 1
        self._saved_rev = self.rev
        self._drop_recovery()
        hero = scene.get_active_hero()
        self._select(hero.uid if hero else None)
        self._ensure_assets()
        self._set_edit_mode("pose")
        self.refresh()

    def _load_bases(self) -> list[str]:
        """The animations of the game that this scene's keys lie on."""
        failed = []
        for o in self.scene.objects:
            asset = self.loaded_assets.get(o.asset_vpk_path)
            if o.base and asset and o.base_key() not in asset.bases:
                try:
                    clip_edit.load_base((self.studio_window and self.studio_window.game) or modkit.Game(self.manifest), asset, o)
                except (ModError, OSError, KeyError, ValueError, RuntimeError) as exc:
                    failed.append(f"{o.name}: {exc}")
        return failed

    def _ensure_assets(self) -> None:
        """Load every model the scene uses, including parts that were detached from another model."""
        failed = []
        for o in self.scene.objects:
            path = o.asset_vpk_path
            if not path or path in self.loaded_assets:
                continue
            base = path.split("#", 1)[0]
            try:
                if base not in self.loaded_assets:
                    self.loaded_assets[base] = load_glb_asset(base, asset_catalog.extract_asset_glb(base, self.deadlock_dir or None))
                if "#" in path:
                    det, _center = build_detached_submesh_asset(self.loaded_assets[base], path.split("#", 1)[1])
                    self.loaded_assets[path] = det
            except Exception as exc:
                failed.append(f"{o.name}: {exc}")
        if lost := self._load_bases():
            QMessageBox.warning(self, "Animation Not Found", "These keys lie on an animation of the game that could not be read, so props and cloth are missing:\n\n" + "\n".join(lost))
        if failed:
            QMessageBox.warning(self, "Missing Models", "These models could not be loaded:\n\n" + "\n".join(failed))
