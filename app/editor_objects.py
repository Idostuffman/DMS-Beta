"""The Animation Editor's part about what is in the scene: heroes, props, lights, cameras, and imported movements."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFileDialog, QMessageBox

from app import motion_file
from app.dialogs.tf2_browser_dialog import TF2BrowserDialog
from app.editor_base import ABRAMS_VPK, ONLY_HERO, _AssetExtractThread
from app.scene_graph import load_abrams_laugh_default_tracks, SceneObject, set_track_vec
from app.universal_glb import bake_gltf_clip_to_tracks, build_detached_submesh_asset, load_glb_asset
from tools import pose_library, rig_engine, taunt_studio_pipeline as pipe


class ObjectsPart:
    def _on_switch_hero_requested(self, vpk_path: str, display_name: str) -> None:
        if vpk_path in self.loaded_assets:
            self._apply_hero_switch(vpk_path, display_name)
            return
        self.statusBar().showMessage(f"Loading hero {display_name}", 0)
        th = _AssetExtractThread(
            vpk_path, self.deadlock_dir,
            display_name, "Characters", "", False, "switch_hero",
        )
        th.ready.connect(self._on_asset_ready)
        th.failed.connect(lambda e: QMessageBox.warning(self, "Switch Hero Failed", e))
        self._extract_threads.append(th)
        th.start()

    def _apply_hero_switch(self, vpk_path: str, display_name: str) -> None:
        self._push_undo(f"Switch Hero -> {display_name}")
        asset = self.loaded_assets[vpk_path]
        hero = self.scene.switch_active_hero(vpk_path, display_name, asset, preserve_pose=False)
        if vpk_path == ABRAMS_VPK:
            fps, dur, laugh_tracks = load_abrams_laugh_default_tracks()
            hero.tracks["pelvis_pos"] = laugh_tracks["pelvis_pos"]
            hero.tracks["bones"] = laugh_tracks["bones"]
            hero.tracks["expressions"] = {}
            self.scene.fps = fps
            self.scene.duration = dur
            self.current_frame = 0
            self.scene.looping = False
        self._select(hero.uid)
        self._set_edit_mode("pose")
        self.refresh()
        self.viewport.set_view_preset("frame")
        self.statusBar().showMessage(f"Switched active hero to {display_name}", 3500)

    def _on_spawn_asset_requested(self, vpk_path: str, category: str, attach_bone: str) -> None:
        if vpk_path in self.loaded_assets:
            self._spawn_loaded_asset(vpk_path, Path(vpk_path).stem.replace("_", " ").title(), category, attach_bone)
            return
        self.statusBar().showMessage(f"Extracting {Path(vpk_path).name}", 0)
        th = _AssetExtractThread(
            vpk_path, self.deadlock_dir,
            Path(vpk_path).stem.replace("_", " ").title(), category, attach_bone, False, "spawn",
        )
        th.ready.connect(self._on_asset_ready)
        th.failed.connect(lambda e: QMessageBox.warning(self, "Extract Asset Failed", e))
        self._extract_threads.append(th)
        th.start()

    def _on_asset_ready(self, vpk_path: str, glb_path: str, display_name: str, category: str, attach_bone: str, mode: str) -> None:
        try:
            asset = load_glb_asset(vpk_path, Path(glb_path), use_cache=(mode != "anims"))
            self.loaded_assets[vpk_path] = asset
            if mode == "anims":
                self.refresh()
                self.statusBar().showMessage(f"Loaded {len(asset.clips)} built-in animations!", 4000)
            elif mode == "switch_hero":
                self._apply_hero_switch(vpk_path, display_name)
                self.asset_browser._filter_list()
            else:
                self._spawn_loaded_asset(vpk_path, display_name, category, attach_bone)
                self.asset_browser._filter_list()
        except Exception as exc:
            QMessageBox.warning(self, "Load GLB Failed", str(exc))

    def _spawn_loaded_asset(self, vpk_path: str, display_name: str, category: str, attach_bone: str) -> None:
        self._push_undo(f"Add {display_name}")
        otype = "weapon" if category == "Weapons" else ("cosmetic" if category in ("Hats & Cosmetics", "Accessories") else "prop")
        uid = f"obj_{uuid.uuid4().hex[:7]}"
        p_uid = None
        if attach_bone:
            hero = self.scene.get_active_hero()
            if hero:
                p_uid = hero.uid
        pos = [0.0, 0.0, 0.0] if p_uid else [14.0, -18.0, 32.0]
        new_obj = SceneObject(
            uid=uid, name=display_name, obj_type=otype, asset_vpk_path=vpk_path,
            position=pos, parent_uid=p_uid, parent_bone=attach_bone,
        )
        self.scene.objects.append(new_obj)
        self._select(uid)
        self._set_edit_mode("object")
        self.properties.select_tab("weapons" if otype == "weapon" else ("cosmetics" if otype == "cosmetic" else "transform"))
        self.refresh()
        self.statusBar().showMessage(f"Added {display_name}. {ONLY_HERO}", 9000)

    def _on_object_renamed(self, uid: str, name: str) -> None:
        o = self.scene.get_object(uid)
        if o:
            self._push_undo(f"Rename {o.name}", True); o.name = name
            self.refresh()

    def _on_visibility_changed(self, uid: str, vis: bool) -> None:
        o = self.scene.get_object(uid)
        if o:
            self._push_undo(f"Visibility {o.name}", True); o.visible = vis
            if self.autokey or o.tracks["visible"]:
                set_track_vec(o.tracks["visible"], self.current_frame, {"b": vis})
            self.refresh()

    def _on_object_transformed(self, uid: str, pos: list[float], rot: list[float], scale: list[float]) -> None:
        eo = self.eval_objects.get(uid)
        if eo:
            new = {"obj_pos": pos, "obj_rot": rot, "obj_scale": scale}
            old = {"obj_pos": eo.pos, "obj_rot": eo.rot, "obj_scale": eo.scale}
            self._apply_values(uid, {c: list(v) for c, v in new.items() if max(abs(a - b) for a, b in zip(v, old[c])) > 1e-4})

    def _on_light_changed(self, uid: str, color: list[float], intensity: float) -> None:
        o = self.scene.get_object(uid)
        if o:
            o.light_color = list(color); o.light_intensity = float(intensity)
            self._changed(); self.viewport.update()

    def _on_camera_fov_changed(self, uid: str, fov: float) -> None:
        o = self.scene.get_object(uid)
        if o:
            o.camera_fov = float(fov); self._changed(); self.viewport.update()

    def _on_attach_changed(self, uid: str, parent_uid: str | None, parent_bone: str) -> None:
        self._push_undo("Reparent Object")
        self.scene.reparent_keep_world(uid, parent_uid, parent_bone, self.eval_objects, self.loaded_assets, self.current_frame, keyframe=self.autokey)
        self.refresh()

    def _on_quick_attach(self, uid: str, target_bone: str) -> None:
        if target_bone == "world":
            self._on_attach_changed(uid, None, "")
            return
        hero = self.scene.get_active_hero()
        if hero and hero.uid != uid:
            self._on_attach_changed(uid, hero.uid, target_bone)

    def _on_submesh_toggled(self, uid: str, submesh_key: str, vis: bool) -> None:
        o = self.scene.get_object(uid)
        if o:
            self._push_undo("Show / Hide Part")
            o.submesh_visibility[submesh_key] = vis
            self.refresh()

    def _on_detach_submesh(self, uid: str, submesh_key: str) -> None:
        eo = self.eval_objects.get(uid)
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
        if not eo or not asset:
            return
        self._push_undo(f"Detach {submesh_key}")
        det_asset, center = build_detached_submesh_asset(asset, submesh_key)
        self.loaded_assets[det_asset.vpk_path] = det_asset
        eo.obj.submesh_visibility[submesh_key] = False
        new_uid = f"det_{uuid.uuid4().hex[:6]}"
        clean = submesh_key.split("(", 1)[0].split(".")[-1].strip().replace("_", " ").title()
        new_obj = SceneObject(
            uid=new_uid, name=clean or "Detached Part",
            obj_type="weapon" if "gun" in submesh_key.lower() else "cosmetic",
            asset_vpk_path=det_asset.vpk_path, detached_submesh=submesh_key,
            detached_from_vpk=eo.obj.asset_vpk_path, position=center, parent_uid=uid, parent_bone="",
        )
        self.scene.objects.append(new_obj)
        self._select(new_uid)
        self._set_edit_mode("object")
        self.refresh()

    def _load_native_anims(self, uid: str) -> None:
        o = self.scene.get_object(uid)
        if not o or not o.asset_vpk_path or "#" in o.asset_vpk_path:
            return
        self.statusBar().showMessage(f"Extracting built-in animations for {o.name}", 0)
        th = _AssetExtractThread(o.asset_vpk_path, self.deadlock_dir, o.name, "Characters", "", True, "anims")
        th.ready.connect(self._on_asset_ready)
        th.failed.connect(lambda e: QMessageBox.warning(self, "Extract Failed", e))
        self._extract_threads.append(th)
        th.start()

    def _on_native_clip_selected(self, uid: str, clip_name: str) -> None:
        o = self.scene.get_object(uid)
        if not o:
            return
        self._push_undo("Preview Clip")
        o.active_clip_name = clip_name or None
        asset = self.loaded_assets.get(o.asset_vpk_path)
        if clip_name and asset and clip_name in asset.clips:
            self.scene.duration = max(0.3, round(asset.clips[clip_name].duration, 2))
        self.refresh()

    def _on_bake_native_clip(self, uid: str, clip_name: str) -> None:
        o = self.scene.get_object(uid)
        asset = self.loaded_assets.get(o.asset_vpk_path) if o else None
        if not o or not asset or clip_name not in asset.clips:
            return
        self._push_undo(f"Bake {clip_name}")
        dur, tr = bake_gltf_clip_to_tracks(asset, clip_name, fps=self.scene.fps)
        self._load_motion(o, tr, self.scene.fps, dur, self.scene.looping)
        self.refresh()
        self.statusBar().showMessage(f"Baked '{clip_name}' to editable keyframes!", 4000)

    def _load_motion(self, o: SceneObject, tracks: dict[str, Any], fps: int, duration: float, looping: bool) -> None:
        """Replace the hero's motion with a finished clip and set the scene up to match."""
        o.tracks["pelvis_pos"] = tracks["pelvis_pos"]
        o.tracks["bones"] = tracks["bones"]
        o.tracks["expressions"] = {}
        o.tracks.pop("bones_pos", None)
        o.active_clip_name = None
        if o.base and self._is_clip():
            o.base = {**{k: v for k, v in o.base.items() if k not in ("frames", "time")}, "bones": sorted({"pelvis", *tracks["bones"]})}
            self._load_bases()
        self.scene.fps, self.scene.duration, self.scene.looping, self.scene.interpolation = int(fps), float(duration), looping, "smooth"
        self.current_frame = 0
        self.pending.clear()

    def _on_apply_template(self, uid: str, name: str) -> None:
        o = self.scene.get_object(uid)
        asset = self.loaded_assets.get(o.asset_vpk_path) if o else None
        if not o or not asset or name not in pose_library.TEMPLATES:
            return
        try:
            t = pose_library.build_template(asset.skeleton.bone_dicts, name)
        except (ValueError, KeyError) as exc:
            QMessageBox.information(self, "Pose Library", f"{o.name}'s skeleton cannot use this animation ({exc}).")
            return
        self._push_undo(f"Animation: {name}")
        self._load_motion(o, t["tracks"], t["fps"], t["duration"], t["looping"])
        self.scene.name = name
        self.refresh()

    def _add_light(self) -> None:
        self._push_undo("Add Light", True)
        uid = f"light_{uuid.uuid4().hex[:6]}"
        self.scene.objects.append(SceneObject(uid=uid, name="Point Light", obj_type="light", position=[60.0, 60.0, 140.0]))
        self._select(uid); self._set_edit_mode("object"); self.properties.select_tab("lighting")
        self.refresh()
        self.statusBar().showMessage(f"Added a light. {ONLY_HERO}", 9000)

    def _add_camera(self) -> None:
        self._push_undo("Add Camera", True)
        uid = f"cam_{uuid.uuid4().hex[:6]}"
        self.scene.objects.append(SceneObject(uid=uid, name="Camera", obj_type="camera", position=[150.0, 0.0, 80.0], rotation=[0.0, 8.0, 180.0]))
        self.scene.active_camera_uid = uid; self._select(uid); self._set_edit_mode("object"); self.properties.select_tab("camera")
        self.refresh()
        self.statusBar().showMessage(f"Added a camera. {ONLY_HERO}", 9000)

    def _left_out(self) -> str:
        """What to say when a scene with more than the hero in it goes into the game."""
        own = any(o.obj_type != "character" and o.uid not in ("light_key", "light_rim", "cam_main") for o in self.scene.objects)
        return f" {ONLY_HERO}" if own else ""

    def _duplicate_object(self, uid: str) -> None:
        o = self.scene.get_object(uid)
        if not o or o.obj_type == "character":
            QMessageBox.information(self, "Single Hero Scene", "A taunt scene features one active hero. Switch heroes in the Asset Browser instead.")
            return
        self._push_undo(f"Duplicate {o.name}")
        dup = SceneObject.from_dict(o.to_dict()); dup.uid = f"dup_{uuid.uuid4().hex[:7]}"; dup.name = f"{o.name} Copy"
        dup.position = [o.position[0] + 10.0, o.position[1] + 10.0, o.position[2]]
        self.scene.objects.append(dup); self._select(dup.uid)
        self.refresh()

    def _delete_object(self, uid: str) -> None:
        o = self.scene.get_object(uid)
        if not o or o.obj_type == "character":
            return
        self._push_undo(f"Delete {o.name}", True)
        self.pending = {k: v for k, v in self.pending.items() if k[0] != uid}
        self.scene.objects = [x for x in self.scene.objects if x.uid != uid]
        for x in self.scene.objects:
            if x.parent_uid == uid:
                x.parent_uid = None; x.parent_bone = ""
        hero = self.scene.get_active_hero()
        if self.scene.active_camera_uid == uid:
            self.scene.active_camera_uid = next((x.uid for x in self.scene.objects if x.obj_type == "camera"), None)
        self._select(hero.uid if hero else (self.scene.objects[0].uid if self.scene.objects else None))
        self.refresh()

    def _import_tf2_to_scene(self) -> None:
        if not self.scene.get_active_hero():
            return
        dlg = TF2BrowserDialog(self.manifest, sound_only=False, parent=self)
        if dlg.exec() and dlg.result_taunt:
            self._import_taunt(dlg.result_taunt, "Import TF2 Taunt")

    def _import_file_to_scene(self) -> None:
        if not self.scene.get_active_hero():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import Animation", str(pipe.PROJECT_ROOT), "Animations (*.fbx *.glb *.gltf *.blend *.bvh *.smd);;All Files (*)")
        if path:
            try:
                inside, first = pipe.animations_in(Path(path), self.manifest["paths"].get("blender_exe", ""), self.scene.fps)
            except (RuntimeError, OSError, ValueError) as exc:
                QMessageBox.warning(self, "Import Animation", str(exc))
                return
            action = ""
            if len(inside) > 1 and not (action := motion_file.choose(self, Path(path).name, inside, first)):
                return
            self._import_taunt({"id": "import", "title": motion_file.shown(action) or Path(path).stem, "source_type": "import_file", "import_anim_path": path, "action": action,
                                "fps": self.scene.fps, "looping": self.scene.looping, "hide_props": True}, "Import Animation")

    def _import_taunt(self, taunt: dict[str, Any], label: str) -> None:
        self._ensure_assets()
        hero = self.scene.get_active_hero()
        asset = self.loaded_assets.get(hero.asset_vpk_path)
        if not asset:
            return
        bones = asset.skeleton.bone_dicts
        try:
            fps, frames, warn = pipe.load_taunt_preview_frames(self.manifest, taunt, bones)
        except Exception as exc:
            warn, frames, fps = str(exc), [], 30
        if warn or len(frames) < 2:
            QMessageBox.warning(self, label, warn or "This file contains no animation.")
            return
        looping = bool(taunt.get("looping"))
        self._push_undo(label)
        self._load_motion(hero, rig_engine.bake_raw_frames_to_tracks(bones, frames, looping=looping), fps, (len(frames) - 1) / float(fps), looping)
        self.scene.name = taunt.get("title") or self.scene.name
        self.refresh()
        self.statusBar().showMessage(f"Imported {len(frames)} frames. Every key can be edited.", 4000)
