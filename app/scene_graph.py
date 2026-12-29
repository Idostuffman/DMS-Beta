"""Multi-character, multi-object Scene Graph, dynamic attachments, & .dts persistence."""

from __future__ import annotations

import copy
import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from app import plant
from app.universal_glb import LoadedAsset, compute_expression_deltas
from tools import anim_core, places, pose_library, rig_engine
from tools import taunt_studio_pipeline as pipe

BG_PRESETS: dict[str, tuple[list[float], list[float]]] = {
    "Studio Dark": ([0.14, 0.16, 0.20], [0.08, 0.09, 0.11]),
    "Deadlock Noir": ([0.08, 0.11, 0.17], [0.16, 0.11, 0.09]),
    "Warm Sunset": ([0.26, 0.15, 0.12], [0.10, 0.08, 0.10]),
    "Midday Street": ([0.34, 0.45, 0.58], [0.18, 0.20, 0.22]),
    "Void Black": ([0.02, 0.02, 0.03], [0.02, 0.02, 0.03]),
    "Chroma Green": ([0.06, 0.65, 0.14], [0.06, 0.65, 0.14]),
}

LIGHTING_PRESETS: dict[str, dict[str, Any]] = {
    "3-Point Studio": {"ambient": 0.30, "key": [0.95, 0.92, 0.86], "rim": [0.35, 0.48, 0.72]},
    "Dramatic Noir": {"ambient": 0.16, "key": [1.0, 0.84, 0.66], "rim": [0.22, 0.42, 0.85]},
    "Warm Rim": {"ambient": 0.24, "key": [0.85, 0.88, 0.95], "rim": [0.95, 0.52, 0.22]},
    "Flat Preview": {"ambient": 0.62, "key": [0.70, 0.70, 0.70], "rim": [0.35, 0.35, 0.35]},
}


def empty_object_tracks() -> dict[str, Any]:
    return {
        "obj_pos": [],
        "obj_rot": [],
        "obj_scale": [],
        "visible": [],
        "attach": [],
        "pelvis_pos": [],
        "bones": {},
        "expressions": {},
    }


def trs_to_mat4(pos: list[float], rot_deg: list[float], scale: list[float]) -> np.ndarray:
    m = np.eye(4, dtype=np.float64)
    q = rig_engine.euler_xyz_to_quat(float(rot_deg[0]), float(rot_deg[1]), float(rot_deg[2]))
    rm = rig_engine.quat_to_mat3(q)
    m[:3, :3] = rm * np.asarray(scale, dtype=np.float64)[None, :]
    m[:3, 3] = np.asarray(pos, dtype=np.float64)
    return m


def mat4_to_trs(m: np.ndarray) -> tuple[list[float], list[float], list[float]]:
    pos = [float(m[0, 3]), float(m[1, 3]), float(m[2, 3])]
    col0, col1, col2 = m[:3, 0], m[:3, 1], m[:3, 2]
    sx = max(1e-5, float(np.linalg.norm(col0)))
    sy = max(1e-5, float(np.linalg.norm(col1)))
    sz = max(1e-5, float(np.linalg.norm(col2)))
    rot_m = np.column_stack([col0 / sx, col1 / sy, col2 / sz])
    if np.linalg.det(rot_m) < 0:
        sx = -sx
        rot_m[:, 0] *= -1.0
    q = rig_engine.mat3_to_quat(rot_m)
    rot_deg = rig_engine.quat_to_euler_xyz(q)
    return (
        [round(c, 3) for c in pos],
        [round(c, 2) for c in rot_deg],
        [round(sx, 3), round(sy, 3), round(sz, 3)],
    )


def _eval_step_track(keys: list[dict[str, Any]], frame_f: float) -> dict[str, Any] | None:
    if not keys:
        return None
    skeys = sorted(keys, key=lambda k: float(k["frame"]))
    cur = skeys[0]
    for k in skeys:
        if float(k["frame"]) <= frame_f + 1e-4:
            cur = k
        else:
            break
    return cur


@dataclass
class SceneObject:
    uid: str
    name: str
    obj_type: str
    asset_vpk_path: str = ""
    detached_submesh: str | None = None
    detached_from_vpk: str | None = None
    visible: bool = True
    position: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    scale: list[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    parent_uid: str | None = None
    parent_bone: str = ""
    submesh_visibility: dict[str, bool] = field(default_factory=dict)
    light_type: str = "point"
    light_color: list[float] = field(default_factory=lambda: [1.0, 0.94, 0.85])
    light_intensity: float = 1.0
    camera_fov: float = 40.0
    active_clip_name: str | None = None
    base: dict[str, Any] | None = None
    planted: list[str] = field(default_factory=list)
    tracks: dict[str, Any] = field(default_factory=empty_object_tracks)

    def base_key(self) -> str:
        return json.dumps({k: self.base.get(k) for k in ("path", "src", "bones")}, sort_keys=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "name": self.name,
            "obj_type": self.obj_type,
            "asset_vpk_path": self.asset_vpk_path,
            "detached_submesh": self.detached_submesh,
            "detached_from_vpk": self.detached_from_vpk,
            "visible": self.visible,
            "position": list(self.position),
            "rotation": list(self.rotation),
            "scale": list(self.scale),
            "parent_uid": self.parent_uid,
            "parent_bone": self.parent_bone,
            "submesh_visibility": dict(self.submesh_visibility),
            "light_type": self.light_type,
            "light_color": list(self.light_color),
            "light_intensity": self.light_intensity,
            "camera_fov": self.camera_fov,
            "active_clip_name": self.active_clip_name,
            "base": copy.deepcopy(self.base),
            "planted": list(self.planted),
            "tracks": copy.deepcopy(self.tracks),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SceneObject":
        tr = empty_object_tracks()
        tr.update(copy.deepcopy(d.get("tracks") or {}))
        return cls(
            uid=str(d.get("uid") or uuid.uuid4().hex[:10]),
            name=str(d.get("name", "Object")),
            obj_type=str(d.get("obj_type", "prop")),
            asset_vpk_path=str(d.get("asset_vpk_path", "")),
            detached_submesh=d.get("detached_submesh"),
            detached_from_vpk=d.get("detached_from_vpk"),
            visible=bool(d.get("visible", True)),
            position=[float(c) for c in d.get("position", [0.0, 0.0, 0.0])],
            rotation=[float(c) for c in d.get("rotation", [0.0, 0.0, 0.0])],
            scale=[float(c) for c in d.get("scale", [1.0, 1.0, 1.0])],
            parent_uid=d.get("parent_uid"),
            parent_bone=str(d.get("parent_bone", "")),
            submesh_visibility=dict(d.get("submesh_visibility") or {}),
            light_type=str(d.get("light_type", "point")),
            light_color=[float(c) for c in d.get("light_color", [1.0, 0.94, 0.85])],
            light_intensity=float(d.get("light_intensity", 1.0)),
            camera_fov=float(d.get("camera_fov", 40.0)),
            active_clip_name=d.get("active_clip_name"),
            base=copy.deepcopy(d.get("base")) or None,
            planted=[str(e) for e in d.get("planted") or []],
            tracks=tr,
        )


@dataclass
class SceneEnvironment:
    bg_preset: str = "Studio Dark"
    bg_top: list[float] = field(default_factory=lambda: [0.14, 0.16, 0.20])
    bg_bottom: list[float] = field(default_factory=lambda: [0.08, 0.09, 0.11])
    lighting_preset: str = "3-Point Studio"
    ambient_intensity: float = 0.30
    show_grid: bool = True
    show_floor: bool = False
    floor_color: list[float] = field(default_factory=lambda: [0.12, 0.13, 0.16])

    def to_dict(self) -> dict[str, Any]:
        return {
            "bg_preset": self.bg_preset,
            "bg_top": list(self.bg_top),
            "bg_bottom": list(self.bg_bottom),
            "lighting_preset": self.lighting_preset,
            "ambient_intensity": self.ambient_intensity,
            "show_grid": self.show_grid,
            "show_floor": self.show_floor,
            "floor_color": list(self.floor_color),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SceneEnvironment":
        return cls(
            bg_preset=str(d.get("bg_preset", "Studio Dark")),
            bg_top=[float(c) for c in d.get("bg_top", [0.14, 0.16, 0.20])],
            bg_bottom=[float(c) for c in d.get("bg_bottom", [0.08, 0.09, 0.11])],
            lighting_preset=str(d.get("lighting_preset", "3-Point Studio")),
            ambient_intensity=float(d.get("ambient_intensity", 0.30)),
            show_grid=bool(d.get("show_grid", True)),
            show_floor=bool(d.get("show_floor", False)),
            floor_color=[float(c) for c in d.get("floor_color", [0.12, 0.13, 0.16])],
        )


@dataclass
class EvaluatedObject:
    obj: SceneObject
    visible: bool
    pos: list[float]
    rot: list[float]
    scale: list[float]
    parent_uid: str | None
    parent_bone: str
    world_mat: np.ndarray
    pelvis_offset: list[float]
    bone_deltas: dict[str, list[float]]
    expr_weights: dict[str, float]
    rig_local_w_pos: np.ndarray
    rig_local_w_mat: np.ndarray
    rig_world_pos: np.ndarray
    rig_world_mat: np.ndarray
    base: Any = None


class SceneDocument:
    def __init__(
        self,
        name: str = "Untitled Taunt Scene",
        fps: int = 30,
        duration: float = 2.4,
        playback_speed: float = 1.0,
        looping: bool = True,
        interpolation: str = "smooth",
        environment: SceneEnvironment | None = None,
        objects: list[SceneObject] | None = None,
        active_camera_uid: str | None = None,
        audio: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.fps = fps
        self.duration = duration
        self.playback_speed = playback_speed
        self.looping = looping
        self.interpolation = interpolation
        self.environment = environment or SceneEnvironment()
        self.objects: list[SceneObject] = objects or []
        self.active_camera_uid = active_camera_uid
        self.audio = audio

    def total_frames(self) -> int:
        """Index of the last frame (a clip of N frames spans 0..N)."""
        return max(2, int(round(self.duration * max(1, self.fps))))

    def loop_length(self) -> float | None:
        return float(self.total_frames()) if self.looping else None

    def get_object(self, uid: str | None) -> SceneObject | None:
        if not uid:
            return None
        return next((o for o in self.objects if o.uid == uid), None)

    def get_active_hero(self) -> SceneObject | None:
        return next((o for o in self.objects if o.obj_type == "character"), None)

    def switch_active_hero(
        self,
        new_vpk_path: str,
        new_name: str,
        new_asset: LoadedAsset,
        preserve_pose: bool = False,
    ) -> SceneObject:
        """Replace the single active hero in-place, preserving attachments cleanly."""
        hero = self.get_active_hero()
        sub_vis = {p.submesh_key: (p.shown and not p.is_default_prop) for p in new_asset.primitives}
        if hero is None:
            hero = SceneObject(
                uid="hero_main",
                name=new_name,
                obj_type="character",
                asset_vpk_path=new_vpk_path,
                submesh_visibility=sub_vis,
            )
            self.objects.insert(0, hero)
        else:
            hero.name = new_name
            hero.asset_vpk_path = new_vpk_path
            hero.submesh_visibility = sub_vis
            hero.active_clip_name = None
            hero.base = None
            hero.detached_submesh = None
            hero.detached_from_vpk = None
            if not preserve_pose:
                hero.tracks["pelvis_pos"] = []
                hero.tracks["bones"] = {}
                hero.tracks["expressions"] = {}
            else:
                valid_bones = set(new_asset.skeleton.by_name.keys())
                hero.tracks["bones"] = {k: v for k, v in (hero.tracks.get("bones") or {}).items() if k in valid_bones}


        valid = set(new_asset.skeleton.by_name.keys())
        for o in self.objects:
            if o.parent_uid == hero.uid and o.parent_bone and o.parent_bone not in valid:
                for fallback in ("head", "hand_R", "hand_L", "spine_2", "pelvis"):
                    if fallback in valid:
                        o.parent_bone = fallback
                        break
                else:
                    o.parent_bone = ""


        self.objects = [o for o in self.objects if o.obj_type != "character" or o.uid == hero.uid]
        return hero

    def all_keyframe_frames(self) -> list[int]:
        frames: set[int] = set()
        for o in self.objects:
            tr = o.tracks
            for tname in ("obj_pos", "obj_rot", "obj_scale", "visible", "attach", "pelvis_pos"):
                for k in tr.get(tname) or []:
                    frames.add(int(k["frame"]))
            for lst in (tr.get("bones") or {}).values():
                for k in lst:
                    frames.add(int(k["frame"]))
            for lst in (tr.get("expressions") or {}).values():
                for k in lst:
                    frames.add(int(k["frame"]))
        return sorted(frames)

    def loop_gap(self, obj: SceneObject, asset: LoadedAsset) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
        """The first and last pose of a looping hero animation whose end does not meet its start."""
        under = asset.bases.get(obj.base_key()) if obj.base else None
        if not under:
            return None
        last, loop, skel = float(self.total_frames()), self.loop_length(), asset.skeleton

        def base_at(f: float) -> Any:
            return under, float(anim_core.base_time(obj.base, f, self.total_frames()))

        def pose(f: float) -> tuple[np.ndarray, np.ndarray]:
            pelvis, deltas = rig_engine.evaluate_tracks(obj.tracks, f, self.interpolation, loop)
            if obj.planted:
                deltas = plant.live(skel, obj.tracks, obj.planted, f, self.interpolation, loop, pelvis, deltas, base_at)
            faces = {e: w for e, k in (obj.tracks.get("expressions") or {}).items() if (w := rig_engine.eval_vec_keys(k, "w", f, self.interpolation, loop, 0.0))}
            local = skel.compute_fk(pelvis, deltas, faces, base=base_at(f))[3]
            return np.array([p for p, _q in local]), np.array([q for _p, q in local])

        (p0, q0), (p1, q1) = pose(0.0), pose(last)
        return None if anim_core.loop_meets(p0, q0, p1, q1, under.keyed) else (p0, q0, p1, q1)

    def _closed(self, obj: SceneObject, asset: LoadedAsset, frame_f: float, shown: Any) -> Any:
        """The build leads the last frames of such an animation back to its start, so they are shown that way."""
        gap = self.loop_gap(obj, asset)
        if not gap:
            return shown
        last, skel = self.total_frames(), asset.skeleton
        lp, lq = (np.array([x[k] for x in shown[3]]) for k in (0, 1))
        n = min(anim_core.LOOP_BLEND, int(last))
        lp, lq = anim_core.lead_home(lp, lq, *gap, (frame_f - (last - n)) / n)
        return skel.compute_fk(raw_local_frame={b.name: (p, q) for b, p, q in zip(skel.bones, lp, lq)})

    def evaluate_scene(
        self,
        frame_f: float,
        loaded_assets: dict[str, LoadedAsset],
        overrides: dict[tuple[str, str], Any] | None = None,
    ) -> dict[str, EvaluatedObject]:
        """Evaluate every object. `overrides` maps (uid, channel) to values previewed on top of the keys."""
        obj_map = {o.uid: o for o in self.objects}
        interp = self.interpolation
        loop = self.loop_length()
        results: dict[str, EvaluatedObject] = {}
        visiting: set[str] = set()

        def eval_one(uid: str) -> EvaluatedObject:
            if uid in results:
                return results[uid]
            obj = obj_map[uid]
            tr = obj.tracks

            pos = rig_engine.eval_vec_keys(tr.get("obj_pos"), "v", frame_f, interp, loop, list(obj.position))
            rot = rig_engine.eval_rot_tracks({"r": tr.get("obj_rot") or []}, frame_f, interp, loop).get("r", list(obj.rotation))
            scale = rig_engine.eval_vec_keys(tr.get("obj_scale"), "s", frame_f, interp, loop, list(obj.scale))

            vis_hit = _eval_step_track(tr.get("visible") or [], frame_f)
            vis = bool(vis_hit["b"]) if vis_hit is not None else obj.visible

            att_hit = _eval_step_track(tr.get("attach") or [], frame_f)
            p_uid = att_hit.get("parent_uid") if att_hit is not None else obj.parent_uid
            p_bone = str(att_hit.get("parent_bone", "")) if att_hit is not None else obj.parent_bone


            p_off, bone_deltas = rig_engine.evaluate_tracks(tr, frame_f, interp, loop)
            expr_weights: dict[str, float] = {}
            for ename, ekeys in (tr.get("expressions") or {}).items():
                w = rig_engine.eval_vec_keys(ekeys, "w", frame_f, interp, loop, 0.0)
                if abs(w) > 1e-4:
                    expr_weights[ename] = w

            for (o_uid, ch), val in (overrides or {}).items():
                if o_uid != uid:
                    continue
                if ch.startswith("bone:"):
                    bone_deltas[ch[5:]] = list(val)
                elif ch.startswith("expr:"):
                    expr_weights[ch[5:]] = float(val)
                elif ch == "pelvis_pos":
                    p_off = list(val)
                elif ch == "obj_pos":
                    pos = list(val)
                elif ch == "obj_rot":
                    rot = list(val)
                elif ch == "obj_scale":
                    scale = list(val)

            asset, base = loaded_assets.get(obj.asset_vpk_path), None
            if asset is not None and len(asset.skeleton.bones) > 0:
                raw_fr = None
                if obj.active_clip_name and obj.active_clip_name in asset.clips:
                    raw_fr = asset.sample_clip_local_frame(obj.active_clip_name, frame_f / max(1.0, float(self.fps)))
                under = asset.bases.get(obj.base_key()) if obj.base else None

                def base_at(f: float) -> Any:
                    return (under, float(anim_core.base_time(obj.base, f, self.total_frames()))) if under else None

                base = base_at(frame_f)
                if obj.planted and raw_fr is None:
                    made = {c for u, c in overrides or {} if u == uid}
                    feet = [e for e in obj.planted if plant.usable(asset.skeleton.rig, e) and not made & plant.channels(asset.skeleton.rig, e)]
                    bone_deltas = plant.live(asset.skeleton, tr, feet, frame_f, interp, loop, p_off, bone_deltas, base_at)
                moved = {b: rig_engine.eval_vec_keys(k, "v", frame_f, interp, loop, [0.0, 0.0, 0.0]) for b, k in (tr.get("bones_pos") or {}).items() if k}
                shown = asset.skeleton.compute_fk(p_off, bone_deltas, expr_weights, raw_fr, moved, base)
                total = self.total_frames()
                if under and loop and raw_fr is None and frame_f > total - min(anim_core.LOOP_BLEND, total):
                    shown = self._closed(obj, asset, frame_f, shown)
                rw_pos, _, rw_mat, _ = shown
            else:
                rw_pos = np.zeros((0, 3), dtype=np.float32)
                rw_mat = np.zeros((0, 4, 4), dtype=np.float32)


            anchor_mat = np.eye(4, dtype=np.float64)
            if p_uid and p_uid in obj_map and p_uid not in visiting and p_uid != uid:
                visiting.add(uid)
                pe = eval_one(p_uid)
                visiting.discard(uid)
                anchor_mat = pe.world_mat
                p_asset = loaded_assets.get(pe.obj.asset_vpk_path)
                if p_bone and p_asset is not None and p_bone in p_asset.skeleton.by_name:
                    bi = p_asset.skeleton.by_name[p_bone]
                    anchor_mat = pe.world_mat @ pe.rig_local_w_mat[bi].astype(np.float64)

            local_mat = trs_to_mat4(pos, rot, scale)
            world_mat = anchor_mat @ local_mat

            if len(rw_mat) > 0:
                rig_w_mat = np.matmul(world_mat.astype(np.float32)[None, :, :], rw_mat)
                rig_w_pos = rig_w_mat[:, :3, 3]
            else:
                rig_w_mat = rw_mat
                rig_w_pos = rw_pos

            eo = EvaluatedObject(
                obj=obj,
                visible=vis,
                pos=pos,
                rot=rot,
                scale=scale,
                parent_uid=p_uid,
                parent_bone=p_bone,
                world_mat=world_mat,
                pelvis_offset=p_off,
                bone_deltas=bone_deltas,
                expr_weights=expr_weights,
                rig_local_w_pos=rw_pos,
                rig_local_w_mat=rw_mat,
                rig_world_pos=rig_w_pos,
                rig_world_mat=rig_w_mat,
                base=base,
            )
            results[uid] = eo
            return eo

        for o in self.objects:
            eval_one(o.uid)
        return results

    def reparent_keep_world(
        self,
        uid: str,
        new_parent_uid: str | None,
        new_parent_bone: str,
        eval_state: dict[str, EvaluatedObject],
        loaded_assets: dict[str, LoadedAsset],
        frame: int,
        keyframe: bool = True,
    ) -> None:
        obj = self.get_object(uid)
        if not obj or uid not in eval_state:
            return
        cur_w = eval_state[uid].world_mat

        anchor_mat = np.eye(4, dtype=np.float64)
        if new_parent_uid and new_parent_uid in eval_state and new_parent_uid != uid:
            pe = eval_state[new_parent_uid]
            anchor_mat = pe.world_mat
            p_asset = loaded_assets.get(pe.obj.asset_vpk_path)
            if new_parent_bone and p_asset is not None and new_parent_bone in p_asset.skeleton.by_name:
                bi = p_asset.skeleton.by_name[new_parent_bone]
                anchor_mat = pe.world_mat @ pe.rig_local_w_mat[bi].astype(np.float64)

        new_local = np.linalg.inv(anchor_mat) @ cur_w
        pos, rot, scale = mat4_to_trs(new_local)
        obj.parent_uid = new_parent_uid
        obj.parent_bone = new_parent_bone
        obj.position = pos
        obj.rotation = rot
        obj.scale = scale

        if keyframe or obj.tracks["obj_pos"] or obj.tracks["attach"]:
            set_track_vec(obj.tracks["attach"], frame, {"parent_uid": new_parent_uid, "parent_bone": new_parent_bone})
            set_track_vec(obj.tracks["obj_pos"], frame, {"v": pos})
            set_track_vec(obj.tracks["obj_rot"], frame, {"r": rot})
            set_track_vec(obj.tracks["obj_scale"], frame, {"s": scale})

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 2,
            "name": self.name,
            "fps": self.fps,
            "duration": self.duration,
            "playback_speed": self.playback_speed,
            "looping": self.looping,
            "interpolation": self.interpolation,
            "active_camera_uid": self.active_camera_uid,
            "environment": self.environment.to_dict(),
            "audio": copy.deepcopy(self.audio),
            "objects": [o.to_dict() for o in self.objects],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SceneDocument":
        return cls(
            name=str(d.get("name", "Taunt Scene")),
            fps=int(d.get("fps", 30)),
            duration=float(d.get("duration", 2.4)),
            playback_speed=float(d.get("playback_speed", 1.0)),
            looping=bool(d.get("looping", True)),
            interpolation=str(d.get("interpolation", "smooth")),
            active_camera_uid=d.get("active_camera_uid"),
            environment=SceneEnvironment.from_dict(d.get("environment") or {}),
            audio=copy.deepcopy(d.get("audio")) or None,
            objects=[SceneObject.from_dict(o) for o in d.get("objects") or []],
        )

    def save_to_file(self, path: Path) -> None:
        pipe.write_safely(path, json.dumps(self.to_dict(), indent=2))

    @classmethod
    def load_from_file(cls, path: Path) -> "SceneDocument":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def set_track_vec(lst: list[dict[str, Any]], frame: int, payload: dict[str, Any]) -> None:
    for k in lst:
        if int(k["frame"]) == int(frame):
            k.update(payload)
            return
    entry = {"frame": int(frame)}
    entry.update(payload)
    lst.append(entry)
    lst.sort(key=lambda k: int(k["frame"]))


def export_character_to_taunt_entry(
    scene: SceneDocument,
    char_obj: SceneObject,
    asset: LoadedAsset | None,
    title: str | None = None,
) -> dict[str, Any]:
    """Bake a SceneObject character's pose + expression tracks into a Deadlock studio_3d manifest entry."""
    tr = rig_engine.empty_tracks()
    tr["pelvis_pos"] = copy.deepcopy(char_obj.tracks.get("pelvis_pos") or [])
    bones_out: dict[str, list[dict[str, Any]]] = copy.deepcopy(char_obj.tracks.get("bones") or {})

    if char_obj.tracks.get("bones_pos"):
        tr["bones_pos"] = copy.deepcopy(char_obj.tracks["bones_pos"])

    if asset is not None and char_obj.planted:
        under = asset.bases.get(char_obj.base_key()) if char_obj.base else None
        total = scene.total_frames()
        bones_out.update(plant.bake(asset.skeleton, char_obj.tracks, char_obj.planted, total, scene.interpolation, scene.loop_length(), under,
                                    lambda f: anim_core.base_time(char_obj.base, f, total)))


    expr_tracks = {n: k for n, k in (char_obj.tracks.get("expressions") or {}).items() if k}
    if asset is not None and expr_tracks:
        n = scene.total_frames() + 1
        loop = scene.loop_length()
        rig = asset.skeleton.rig
        lp, lq = anim_core.tracks_to_local(asset.skeleton.bone_dicts, char_obj.tracks, n, scene.interpolation, loop)
        touched_rot: set[str] = set()
        moved: dict[str, np.ndarray] = {}
        for f in range(n):
            weights = {e: rig_engine.eval_vec_keys(k, "w", float(f), scene.interpolation, loop, 0.0) for e, k in expr_tracks.items()}
            rots, moves = compute_expression_deltas(asset.skeleton, weights)
            for bn, r in rots.items():
                i = rig.idx[bn]
                lq[f, i] = anim_core.qmul(lq[f, i], anim_core.euler_to_q(np.array(r)))
                touched_rot.add(bn)
            for bn, v in moves.items():
                if bn not in moved:
                    i = rig.idx[bn]
                    moved[bn] = lp[:, i] - rig.pos[i]
                moved[bn][f] += v
        span = loop
        face = anim_core.local_to_tracks(asset.skeleton.bone_dicts, lp, lq, sorted(touched_rot), loop=scene.looping)["bones"]
        bones_out.update({bn: [{**k, "i": "smooth"} for k in keys] for bn, keys in face.items()})
        tr["bones_pos"] = {**(tr.get("bones_pos") or {}), **{
            bn: [{"frame": k, "v": [round(float(c), 4) for c in v[k]], "i": "smooth"} for k in anim_core.reduce_keys(v, 0.01, False, span)]
            for bn, v in moved.items()
        }}

    tr["bones"] = bones_out
    clean_title = (title or char_obj.name or "Custom Taunt").strip()
    tid = re.sub(r"[^a-z0-9]+", "_", clean_title.lower()).strip("_") or "custom_taunt"
    return {
        "id": tid,
        "title": clean_title,
        "subtitle": "Looping" if scene.looping else "One-Shot",
        "badge": "STUDIO",
        "looping": scene.looping,
        "duration": round(float(scene.duration), 3),
        "fps": int(scene.fps),
        "hide_props": True,
        "camera_distance": 75.0,
        "source_type": "studio_3d",
        **({"base": copy.deepcopy(char_obj.base)} if char_obj.base else {}),
        "interpolation": scene.interpolation,
        "tracks": tr,
        "audio_mode": "none",
        "audio_volume": 0.9,
        **({"audio_import_path": scene.audio["file"], "audio_start": round(float(scene.audio.get("start") or 0) / max(1, scene.fps), 4),
            "audio_mode": "loop" if scene.looping else "once", "audio_volume": float(scene.audio.get("volume", 0.9))} if scene.audio else {}),
    }


_LAUGH_CACHE_PATH = places.CACHE / "abrams_laugh_tracks_v3.json"


def load_abrams_laugh_default_tracks() -> tuple[int, float, dict[str, Any]]:
    """Return (fps, duration, tracks) for Abrams' TF2 Heavy Laughing Taunt, cached to disk."""
    if _LAUGH_CACHE_PATH.exists():
        try:
            cached = json.loads(_LAUGH_CACHE_PATH.read_text(encoding="utf-8"))
            return int(cached["fps"]), float(cached["duration"]), cached["tracks"]
        except Exception:
            pass

    try:
        from tools import taunt_studio_pipeline as pipe

        manifest = pipe.load_manifest() if pipe.MANIFEST_PATH.exists() else pipe.default_manifest()
        laugh_t = next(
            (t for t in manifest.get("taunts", []) if t.get("id") == "laugh" and t.get("source_type") == "tf2_mdl"),
            None,
        )
        if laugh_t is None:
            laugh_t = next(
                (t for t in pipe.default_manifest().get("taunts", []) if t.get("id") == "laugh"),
                None,
            )
        if laugh_t is not None:
            ab_bones = rig_engine.load_abrams_skeleton()
            fps, raw_frames, warn = pipe.load_taunt_preview_frames(manifest, laugh_t, ab_bones)
            if warn is None and len(raw_frames) > 1:
                baked = rig_engine.bake_raw_frames_to_tracks(ab_bones, raw_frames)
                dur = round((len(raw_frames) - 1) / float(fps), 4)
                _LAUGH_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
                _LAUGH_CACHE_PATH.write_text(
                    json.dumps({"fps": int(fps), "duration": dur, "tracks": baked}),
                    encoding="utf-8",
                )
                return int(fps), dur, baked
    except Exception:
        pass

    tmpl = pose_library.build_template(rig_engine.load_abrams_skeleton(), "Victory Cheer")
    return int(tmpl["fps"]), float(tmpl["duration"]), tmpl["tracks"]


def create_empty_scene() -> SceneDocument:
    """Abrams standing there, without a key: the start of a taunt of one's own."""
    scene = create_default_scene()
    scene.name, scene.fps, scene.duration, scene.looping = "My Taunt", 30, 3.0, False
    scene.get_active_hero().tracks = empty_object_tracks()
    return scene


def create_default_scene() -> SceneDocument:
    abrams_tr = empty_object_tracks()
    fps, duration, laugh_tracks = load_abrams_laugh_default_tracks()
    abrams_tr["pelvis_pos"] = laugh_tracks["pelvis_pos"]
    abrams_tr["bones"] = laugh_tracks["bones"]

    abrams = SceneObject(
        uid="abrams_main",
        name="Abrams",
        obj_type="character",
        asset_vpk_path="models/heroes_wip/abrams/abrams.vmdl_c",
        position=[0.0, 0.0, 0.0],
        rotation=[0.0, 0.0, 0.0],
        scale=[1.0, 1.0, 1.0],
        submesh_visibility={
            "abrams.gun_model (abrams_gun)": False,
            "abrams.book_model (abrams_book)": False,
        },
        tracks=abrams_tr,
    )
    key_light = SceneObject(
        uid="light_key",
        name="Key Light",
        obj_type="light",
        position=[140.0, -90.0, 210.0],
        light_color=[0.95, 0.92, 0.86],
        light_intensity=1.0,
    )
    rim_light = SceneObject(
        uid="light_rim",
        name="Rim Light",
        obj_type="light",
        position=[-150.0, 110.0, 120.0],
        light_color=[0.35, 0.52, 0.82],
        light_intensity=0.85,
    )
    cam = SceneObject(
        uid="cam_main",
        name="Taunt Camera",
        obj_type="camera",
        position=[150.0, 80.0, 105.0],
        rotation=[0.0, 15.0, -152.0],
        camera_fov=40.0,
    )
    return SceneDocument(
        name="Abrams Laugh Taunt",
        fps=fps,
        duration=duration,
        looping=False,
        objects=[abrams, key_light, rim_light, cam],
        active_camera_uid="cam_main",
    )
