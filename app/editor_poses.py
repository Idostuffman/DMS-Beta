"""The Animation Editor's part about keys and poses: setting, copying, mirroring, and putting them on the character."""

from __future__ import annotations

import copy
from collections import Counter
from typing import Any

import numpy as np
from PySide6.QtWidgets import QMessageBox

from app import channels as chn, plant, posing
from app.editor_base import OBJ_CHANNELS
from app.leg_fit import Leg
from app.scene_graph import SceneObject, set_track_vec
from tools import anim_core as ac, pose_library, rig_engine


class PosesPart:
    def _timeline_controls(self) -> list[str]:
        o = self.scene.get_object(self.selected_uid)
        return self.controls or (OBJ_CHANNELS if o and (o.obj_type != "character" or self.viewport.edit_mode == "object") else [])

    def _target_text(self) -> str:
        if not self.controls:
            return "whole body"
        bones = [c for c in self.controls if c != "pelvis_pos"]
        return chn.label(bones[0]) if len(bones) == 1 else f"{len(bones)} selected controls"

    def _update_onion(self) -> None:
        hero = self.scene.get_active_hero()
        if not hero:
            return
        frames = rig_engine.all_keyframe_frames(hero.tracks)
        out = []
        for f in (max((k for k in frames if k < self.current_frame), default=None), min((k for k in frames if k > self.current_frame), default=None)):
            out.append(self.scene.evaluate_scene(float(f), self.loaded_assets)[hero.uid].rig_world_pos if f is not None else None)
        self.viewport.onion_poses = {hero.uid: tuple(out)}

    def _begin_edit(self, label: str) -> None:
        """Remember the state before an edit. The undo step is only stored if something actually changes."""
        if self.playing:
            self._toggle_play()
        hero = self.scene.get_active_hero()
        eo = self.eval_objects.get(hero.uid) if hero else None
        self._edit = {
            "label": label, "state": self.scene.to_dict(), "stored": False,
            "pose": (list(eo.pelvis_offset), {k: list(v) for k, v in eo.bone_deltas.items()}) if eo else None,
            "expr": dict(eo.expr_weights) if eo else {}, "fit": {},
        }
        self._edit["tracks"] = {o["uid"]: o["tracks"] for o in self._edit["state"]["objects"]}

    def _changed(self) -> None:
        if self._edit and not self._edit["stored"]:
            self.undo_stack.push(self._edit["label"], self._edit["state"])
            if self.pending:
                self._over_pose = [self._over_pose[0] + 1, 0]
            self._edit["stored"] = True
        self.rev += 1

    def _end_edit(self) -> None:
        stored = self._edit and self._edit["stored"]
        for fit in (self._edit or {}).get("fit", {}).values():
            fit()
            self.rev += 1
        self._edit = None
        self.refresh()
        if stored:
            self._tell_loop_end()

    def _tell_loop_end(self) -> None:
        """Say so when a pose cannot be seen in full because the loop is led back to its start there."""
        hero, total = self.scene.get_active_hero(), self.scene.total_frames()
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero and hero.base else None
        if asset and self.scene.looping and self.current_frame > total - min(ac.LOOP_BLEND, total) and self.scene.loop_gap(hero, asset):
            self.statusBar().showMessage(f"Loop is on and this animation doesn't end as it starts, so its last {ac.LOOP_BLEND} frames lead back to the first pose. "
                                         "What you pose here shows only in part. Turn Loop off to see all of it.", 9000)

    def _one_shot(self, label: str, uid: str, values: dict[str, Any]) -> None:
        self._begin_edit(label)
        self._apply_values(uid, values)
        self._end_edit()

    def _push_undo(self, label: str, keep_pose: bool = False) -> None:
        """For edits that change the scene directly, straight after this call. `keep_pose`: they have nothing to do with a pose that has no key yet."""
        if not keep_pose:
            self.pending.clear()
        elif self.pending:
            self._over_pose = [self._over_pose[0] + 1, 0]
        self.undo_stack.push(label, self.scene.to_dict())
        self.rev += 1

    @staticmethod
    def _rest_value(ch: str) -> Any:
        return 0.0 if ch.startswith("expr:") else [1.0, 1.0, 1.0] if ch == "obj_scale" else [0.0, 0.0, 0.0]

    def _base_value(self, ch: str) -> Any:
        """Value of a hero channel when the current edit began."""
        pelvis, bones = self._edit["pose"]
        if ch == "pelvis_pos":
            return pelvis
        return self._edit["expr"].get(ch[5:], 0.0) if ch.startswith("expr:") else bones.get(ch[5:], [0.0, 0.0, 0.0])

    def _with_pins(self, uid: str, values: dict[str, Any]) -> dict[str, Any]:
        """Keep pinned hands / feet planted when the edit moves the bones above them."""
        pins = self.viewport.pins
        o = self.scene.get_object(uid)
        asset = self.loaded_assets.get(o.asset_vpk_path) if o else None
        if not pins or not asset or asset.skeleton.rig is None:
            return values
        rig = asset.skeleton.rig
        moved = {"pelvis"} if "pelvis_pos" in values else set()
        moved |= {c[5:] for c in values if c.startswith("bone:")}
        ends = []
        for end in sorted(pins):
            limb = ac.LIMBS[end]
            if not all(b in rig.idx for b in limb) or any(f"bone:{b}" in values for b in limb):
                continue
            i = int(rig.parent[rig.idx[limb[0]]])
            while i >= 0:
                if rig.names[i] in moved:
                    ends.append(end)
                    break
                i = int(rig.parent[i])
        if not ends:
            return values
        pelvis, bones = self._edit["pose"]
        after = (values.get("pelvis_pos", pelvis), {**bones, **{c[5:]: v for c, v in values.items() if c.startswith("bone:")}})
        return {**values, **posing.hold_limbs(asset.skeleton, (pelvis, bones), after, ends, self.eval_objects[uid].base if uid in self.eval_objects else None)}

    def _with_planted(self, uid: str, values: dict[str, Any]) -> dict[str, Any]:
        """A key on the body between two keys of a planted leg would let go of the foot there, so the leg gets one too, as it is shown."""
        o = self.scene.get_object(uid)
        asset = self.loaded_assets.get(o.asset_vpk_path) if o and o.planted else None
        if not asset or not self._edit or not self._edit["pose"]:
            return values
        rig, tracks, out = asset.skeleton.rig, self._edit["tracks"].get(uid) or {}, dict(values)
        for end in o.planted:
            if plant.usable(rig, end) and plant.channels(rig, end) & set(values) and plant.around(frames := plant.key_frames(tracks, plant.above(rig, end)), self.current_frame) \
                    and self.current_frame not in frames:
                for b in ac.LIMBS[end]:
                    out.setdefault(f"bone:{b}", list(self._edit["pose"][1].get(b, [0.0, 0.0, 0.0])))
        return out

    def _apply_values(self, uid: str, values: dict[str, Any], targets: dict[str, Any] | None = None, amount: float = 1.0) -> None:
        """Write posed values: blended over the time selection (Motion Editor), keyed, or held as an unkeyed preview."""
        o = self.scene.get_object(uid)
        if not o or not values:
            return
        if o.active_clip_name and any(not c.startswith("obj_") for c in values):
            self.statusBar().showMessage("This is a built-in clip preview. Use Bake Clip in Properties to edit it.", 4000)
            return
        if self._edit is None:
            self._begin_edit("Edit")
        motion, asked = self.timeline.mode == "motion", set(values)
        if targets is None:
            values = self._with_pins(uid, values)
        legs = self._planted_legs(o, asked) if motion and o.planted else []
        goals = {leg.end: leg.shown.copy() for leg in legs}
        leg_of = {f"bone:{b}": leg for leg in legs for b in leg.bones}
        if not motion:
            values = self._with_planted(uid, values)
        for ch, val in values.items():
            keyed = chn.get_keys(o.tracks, ch)
            if ch in OBJ_CHANNELS and not keyed:

                setattr(o, {"obj_pos": "position", "obj_rot": "rotation", "obj_scale": "scale"}[ch], [float(c) for c in val])
                self._changed()
            elif motion:
                base = chn.get_keys(self._edit["tracks"][uid], ch)
                goal = (targets or {}).get(ch) or self._offset_target(uid, ch, base, val)

                def blend(keys: list[dict[str, Any]], ch: str = ch, goal: Any = goal) -> list[dict[str, Any]]:
                    return chn.blend_over_selection(keys, ch, self.timeline.motion.ts, self.scene.total_frames(), self.scene.interpolation,
                                                    self.scene.loop_length(), goal, amount, self._rest_value(ch))

                if ch not in leg_of:
                    chn.set_keys(o.tracks, ch, blend(base))
                elif ch in asked:
                    leg_of[ch].posed(ch[5:], blend, goals[leg_of[ch].end])
                self._changed()
            elif self.autokey:
                chn.set_value(o.tracks, ch, self.current_frame, val)
                self._changed()
            else:
                self.pending[(uid, ch)] = val
                self._over_pose = [0, 0]
        for leg in legs:
            posed = asked & {f"bone:{b}" for b in leg.bones}
            goal = goals[leg.end] if posed else leg.under_body(o.tracks)
            leg.show(o.tracks, goal)
            self._edit["fit"][leg.end] = lambda leg=leg, goal=goal: leg.fit(o.tracks, goal)
        self.refresh()

    def _planted_legs(self, o: SceneObject, asked: set[str]) -> list[Leg]:
        """Motion Editor: the planted legs that an edit of these channels has something to do with."""
        asset, out = self.loaded_assets.get(o.asset_vpk_path), []
        if not asset:
            return out
        total, done = self.scene.total_frames(), self._edit.setdefault("legs", {})
        for end in o.planted:
            if plant.usable(asset.skeleton.rig, end) and asked & plant.channels(asset.skeleton.rig, end):
                if end not in done:
                    done[end] = Leg(asset.skeleton, self._edit["tracks"][o.uid], end, total, self.scene.interpolation, self.scene.loop_length(),
                                    asset.bases.get(o.base_key()) if o.base else None, lambda x: ac.base_time(o.base, x, total))
                if done[end].held:
                    out.append(done[end])
        return out

    def _offset_target(self, uid: str, ch: str, base: list[dict[str, Any]], val: Any) -> Any:
        """Motion Editor drag: the change made at the playhead is added to every frame in the range."""
        hero = self.scene.get_active_hero()
        if hero and uid == hero.uid and self._edit["pose"] and not ch.startswith("obj_"):
            now = np.atleast_1d(np.asarray(self._base_value(ch), dtype=np.float64))
        elif base:
            holder: dict[str, Any] = {}
            chn.set_keys(holder, ch, base)
            now = chn.sample(holder, ch, np.array([float(self.current_frame)]), self.scene.interpolation, self.scene.loop_length())[0]
        else:
            now = np.atleast_1d(np.asarray(self._rest_value(ch), dtype=np.float64))
        if chn.is_rotation(ch):
            d = ac.qmul(ac.qconj(ac.euler_to_q(np.asarray(now))), ac.euler_to_q(np.asarray(val, dtype=np.float64)))
            return lambda _x, q: ac.qmul(q, d)
        d = np.atleast_1d(np.asarray(val, dtype=np.float64)) - now
        return lambda _x, v: v + d

    def _on_preset(self, name: str, amount: float) -> None:
        """Preset sliders: blend the selected controls (or the whole body) towards a target."""
        hero = self.scene.get_active_hero()
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero else None
        if not hero or not asset or not self._edit or not self._edit["pose"]:
            return
        tracks = self._edit["tracks"][hero.uid]
        chosen = [c for c in self.controls if c == "pelvis_pos" or c.startswith(("bone:", "expr:"))] if self.selected_uid == hero.uid else []
        everything = ["pelvis_pos"] + [f"bone:{b}" for b in asset.skeleton.animatable_bones] + [f"expr:{e}" for e in (tracks.get("expressions") or {})]
        pelvis, bones = self._edit["pose"]
        pose: dict[str, Any] | None = None
        if name == "mirror":
            p, b = asset.skeleton.mirror_pose(pelvis, bones, mode="swap", base=self.eval_objects[hero.uid].base)
            pose = {"pelvis_pos": p, **{f"bone:{n}": b.get(n, [0.0, 0.0, 0.0]) for n in asset.skeleton.animatable_bones}}
        elif name == "copied":
            if not self.copied_pose:
                self.statusBar().showMessage("Copy a pose first (Ctrl+C).", 3000)
                return
            p, b, e = self.copied_pose
            pose = {"pelvis_pos": p, **{f"bone:{n}": b.get(n, [0.0, 0.0, 0.0]) for n in asset.skeleton.animatable_bones}, **{f"expr:{k}": v for k, v in e.items()}}
        motion = self.timeline.mode == "motion"
        ts, total, loop, mode = self.timeline.motion.ts, self.scene.total_frames(), self.scene.loop_length(), self.scene.interpolation
        values: dict[str, Any] = {}
        targets: dict[str, Any] = {}
        for ch in chosen or everything:
            rot = chn.is_rotation(ch)
            to = (lambda v: ac.euler_to_q(np.asarray(v, dtype=np.float64))) if rot else (lambda v: np.atleast_1d(np.asarray(v, dtype=np.float64)))
            mix = ac.qslerp if rot else (lambda a, b, t: a + (b - a) * t)
            keys = chn.get_keys(tracks, ch)
            rest, cur = to(self._rest_value(ch)), to(self._base_value(ch))

            def at(f: float) -> np.ndarray:
                return to(chn.sample(tracks, ch, np.array([float(max(0, min(total, f)))]), mode, loop)[0]) if keys else rest

            if name in ("rest", "mirror", "copied"):
                goal = rest if name == "rest" else to(pose[ch]) if ch in pose else None
                if goal is None:
                    continue
                fn = lambda _x, v, g=goal: np.broadcast_to(g, v.shape)
            elif name in ("prev", "next", "middle"):
                if not keys:
                    continue
                before = ts.a if motion else max((int(k["frame"]) for k in keys if int(k["frame"]) < self.current_frame), default=None)
                after = ts.d if motion else min((int(k["frame"]) for k in keys if int(k["frame"]) > self.current_frame), default=None)
                before, after = (after if before is None else before), (before if after is None else after)
                if before is None or after is None:
                    continue
                t = {"prev": 0.0, "next": 1.0, "middle": 0.5}[name]
                goal = mix(at(before), at(after), t)
                fn = lambda _x, v, g=goal: np.broadcast_to(g, v.shape)
            elif name == "smooth":
                if len(keys) < 2:
                    continue
                near = np.stack([at(self.current_frame + d) for d in (-3, -2, -1, 0, 1, 2, 3)])
                if rot:
                    near = ac.continuous(near)
                goal = near.mean(axis=0)
                if rot:
                    goal = ac.qnorm(goal)

                def fn(_x: np.ndarray, v: np.ndarray, rot: bool = rot) -> np.ndarray:
                    w = np.exp(-0.5 * (np.arange(-6, 7) / 2.5) ** 2)
                    pad = np.pad(ac.continuous(v) if rot else v, ((6, 6), (0, 0)), mode="edge")
                    out = np.stack([np.convolve(pad[:, c], w / w.sum(), mode="valid") for c in range(v.shape[1])], axis=1)
                    return ac.qnorm(out) if rot else out
            else:
                goal = mix(rest, cur, 1.6)
                fn = lambda _x, v, r=rest, m=mix: m(np.broadcast_to(r, v.shape), v, 1.6)
            out = mix(cur, goal, amount)
            values[ch] = ac.q_to_euler(out).tolist() if rot else float(out[0]) if ch.startswith("expr:") else out.tolist()
            targets[ch] = fn
        if not motion:
            values = {c: v for c, v in values.items() if chn.get_keys(tracks, c) or np.abs(np.atleast_1d(v) - np.atleast_1d(self._rest_value(c))).max() > 1e-3}
        self._apply_values(hero.uid, values, targets, amount)

    def _on_keys_edited(self) -> None:
        self._changed()
        if self.timeline.view._mode is None:
            self._end_edit()
        else:
            self.refresh(False)

    def _key_object_trs(self, uid: str) -> None:
        eo = self.eval_objects.get(uid)
        if not eo:
            return
        self._push_undo(f"Key {eo.obj.name} TRS")
        set_track_vec(eo.obj.tracks["obj_pos"], self.current_frame, {"v": eo.pos})
        set_track_vec(eo.obj.tracks["obj_rot"], self.current_frame, {"r": eo.rot})
        set_track_vec(eo.obj.tracks["obj_scale"], self.current_frame, {"s": eo.scale})
        self.refresh()

    def _reset_object_trs(self, uid: str) -> None:
        o = self.scene.get_object(uid)
        if o:
            self._one_shot(f"Reset {o.name}", uid, {c: self._rest_value(c) for c in OBJ_CHANNELS})

    def _pose_values(self) -> tuple[str, dict[str, Any]] | None:
        """Every hero channel as it is shown right now."""
        hero = self.scene.get_active_hero()
        eo = self.eval_objects.get(hero.uid) if hero else None
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero else None
        if not eo or not asset:
            return None
        keyed = {c for c, _k in chn.channels(hero.tracks)}
        vals: dict[str, Any] = {"pelvis_pos": eo.pelvis_offset}
        for b in asset.skeleton.animatable_bones:
            if b in asset.skeleton.primary_bones or f"bone:{b}" in keyed or b in eo.bone_deltas:
                vals[f"bone:{b}"] = eo.bone_deltas.get(b, [0.0, 0.0, 0.0])
        for e in set(eo.expr_weights) | {c[5:] for c in keyed if c.startswith("expr:")}:
            vals[f"expr:{e}"] = eo.expr_weights.get(e, 0.0)
        return hero.uid, vals

    def _set_keys_now(self, label: str, uid: str, values: dict[str, Any]) -> None:
        o = self.scene.get_object(uid)
        if not o or o.active_clip_name:
            return
        self._begin_edit(label)
        for ch, v in self._with_planted(uid, values).items():
            chn.set_value(o.tracks, ch, self.current_frame, v)
        self.pending.clear()
        self._changed()
        self._end_edit()

    def _key_selected(self) -> None:
        eo = self.eval_objects.get(self.selected_uid or "")
        if not eo:
            return
        if eo.obj.obj_type != "character" or self.viewport.edit_mode == "object":
            self._key_object_trs(eo.obj.uid)
            return
        if self.pending or not self.controls:

            values = {ch: v for (uid, ch), v in self.pending.items() if uid == eo.obj.uid}
            if not values:
                self._key_all()
                return
        else:
            values = {}
        for ch in self.controls:
            if ch == "pelvis_pos":
                values.setdefault(ch, eo.pelvis_offset)
            elif ch.startswith("bone:"):
                values.setdefault(ch, eo.bone_deltas.get(ch[5:], [0.0, 0.0, 0.0]))
            elif ch.startswith("expr:"):
                values.setdefault(ch, eo.expr_weights.get(ch[5:], 0.0))
        self._set_keys_now(f"Key {self._target_text()}", eo.obj.uid, values)

    def _key_all(self) -> None:
        pv = self._pose_values()
        if pv:
            self._set_keys_now("Key Pose", *pv)

    def _reset_controls(self) -> None:
        uid = self.selected_uid
        chs = self._timeline_controls() or list((self._pose_values() or ("", {}))[1])
        if uid and chs:
            self._one_shot(f"Reset {self._target_text()}", uid, {c: self._rest_value(c) for c in chs})

    def _copy_pose(self) -> None:
        hero = self.scene.get_active_hero()
        eo = self.eval_objects.get(hero.uid) if hero else None
        if eo:
            self.copied_pose = (list(eo.pelvis_offset), copy.deepcopy(eo.bone_deltas), copy.deepcopy(eo.expr_weights))
            self._paste_kind = "pose"
            self.statusBar().showMessage("Pose copied.", 2000)

    def _paste_pose(self) -> None:
        pv = self._pose_values()
        if not pv or not self.copied_pose:
            return
        p_off, bones, expr = self.copied_pose
        uid, cur = pv
        values: dict[str, Any] = {c: self._rest_value(c) for c in cur}
        values |= {"pelvis_pos": p_off, **{f"bone:{b}": r for b, r in bones.items()}, **{f"expr:{e}": w for e, w in expr.items()}}
        self._paste_values("Paste Pose", uid, values)

    def _paste_values(self, label: str, uid: str, values: dict[str, Any]) -> None:
        """Apply a complete pose exactly as given (pinned feet must not fight it)."""
        pins, self.viewport.pins = self.viewport.pins, set()
        try:
            self._begin_edit(label)
            self._keep_neighbours(uid, values)
            self._apply_values(uid, values)
            self._end_edit()
        finally:
            self.viewport.pins = pins

    def _keep_neighbours(self, uid: str, values: dict[str, Any]) -> None:
        """The first key of a control counts for the whole animation. So the poses before and after this one first get a key"""
        o = self.scene.get_object(uid)
        if not o or o.active_clip_name or not self.autokey or self.timeline.mode == "motion":
            return
        count = Counter(int(k["frame"]) for ch, keys in chn.channels(o.tracks) if ch not in OBJ_CHANNELS for k in keys)
        poses = [f for f, n in count.items() if n * 2 >= max(count.values())]
        near = [*sorted(f for f in poses if f < self.current_frame)[-1:], *sorted(f for f in poses if f > self.current_frame)[:1]]
        for ch, val in values.items():
            if ch in OBJ_CHANNELS or chn.get_keys(o.tracks, ch) or np.allclose(val, self._rest_value(ch), atol=0.01):
                continue
            for f in near:
                chn.set_value(o.tracks, ch, f, self._rest_value(ch))
                self._changed()

    def _copy(self) -> None:
        sel = self.timeline.selected_keys
        if sel:
            self.copied_keys = chn.copy_keys(self.scene, sel)
            self._paste_kind = "keys"
            self.statusBar().showMessage(f"Copied {len(sel)} keys.", 2000)
        else:
            self._copy_pose()

    def _paste(self) -> None:
        if self._paste_kind == "keys" and self.copied_keys:
            self._begin_edit("Paste Keys")
            new = chn.paste_keys(self.scene, self.copied_keys, self.current_frame)
            self._changed()
            if self.timeline.mode == "dope":
                self.timeline.dope.sel = new
            self._end_edit()
        else:
            self._paste_pose()

    def _delete(self) -> None:
        sel = self.timeline.selected_keys
        if sel:
            self._begin_edit("Delete Keys")
            chn.delete_keys(self.scene, sel)
            self.timeline.view.sel = set()
            self._changed()
            self._end_edit()
        elif self.selected_uid and self.viewport.edit_mode == "object":
            self._delete_object(self.selected_uid)

    def _mirror_pose(self, mode: str) -> None:
        pv = self._pose_values()
        hero = self.scene.get_active_hero()
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero else None
        if not pv or not asset:
            return
        eo = self.eval_objects[hero.uid]
        p_off, bones = asset.skeleton.mirror_pose(eo.pelvis_offset, eo.bone_deltas, mode=mode, base=eo.base)
        values = {c: bones.get(c[5:], [0.0, 0.0, 0.0]) for c in pv[1] if c.startswith("bone:")}
        values |= {f"bone:{b}": r for b, r in bones.items()}
        self._paste_values("Mirror Pose", hero.uid, {**values, "pelvis_pos": p_off})

    def _apply_pose_stamp(self, name: str) -> None:
        hero = self.scene.get_active_hero()
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero else None
        pv = self._pose_values()
        if not hero or not asset or not pv:
            return
        try:
            pose = pose_library.build_pose(asset.skeleton.bone_dicts, name)
        except (ValueError, KeyError) as exc:
            QMessageBox.information(self, "Pose Library", f"{hero.name}'s skeleton cannot use this pose ({exc}).")
            return
        values = {c: self._rest_value(c) for c in pv[1] if not c.startswith("expr:")}
        values |= {"pelvis_pos": pose["pelvis_pos"], **{f"bone:{b}": r for b, r in pose["bones"].items()}}
        self._paste_values(f"Pose: {name}", hero.uid, values)

    def _on_expression_changed(self, uid: str, weights: dict[str, float]) -> None:
        eo = self.eval_objects.get(uid)
        if eo:
            self._apply_values(uid, {f"expr:{k}": float(v) for k, v in weights.items() if abs(v - eo.expr_weights.get(k, 0.0)) > 1e-4})

    def _key_expression(self, uid: str) -> None:
        eo = self.eval_objects.get(uid)
        if eo:
            self._set_keys_now("Key Face", uid, {f"expr:{k}": sl.value() for k, sl in self.properties.expr_sliders.items()})
