"""Universal Deadlock GLB Asset Loader, Rigged Skeleton, Facial Expression Engine, & Clip Sampler."""

from __future__ import annotations

import base64
import contextlib
import io
import hashlib
import json
import math
import os
import struct
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from tools import anim_core, rig_engine

S2_SCALE = 1.0 / 0.0254
R_GLTF_TO_S2 = np.array(
    [
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
    ],
    dtype=np.float64,
)
M_GLTF_TO_S2 = np.eye(4, dtype=np.float64)
M_GLTF_TO_S2[:3, :3] = S2_SCALE * R_GLTF_TO_S2

_COMP_DTYPES: dict[int, tuple[np.dtype, float]] = {
    5120: (np.dtype("<i1"), 127.0),
    5121: (np.dtype("<u1"), 255.0),
    5122: (np.dtype("<i2"), 32767.0),
    5123: (np.dtype("<u2"), 65535.0),
    5125: (np.dtype("<u4"), 4294967295.0),
    5126: (np.dtype("<f4"), 1.0),
}

_TYPE_COUNTS: dict[str, int] = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


EXPRESSION_SLIDERS: list[tuple[str, str, float, float]] = [
    ("jaw_open", "Jaw Open", 0.0, 1.0),
    ("smile", "Smile", 0.0, 1.0),
    ("frown", "Frown", 0.0, 1.0),
    ("brow_raise", "Brow Raise", 0.0, 1.0),
    ("brow_furrow", "Brow Furrow", 0.0, 1.0),
    ("wink_l", "Wink Left", 0.0, 1.0),
    ("wink_r", "Wink Right", 0.0, 1.0),
    ("eye_look_x", "Eye Look L/R", -1.0, 1.0),
    ("eye_look_y", "Eye Look U/D", -1.0, 1.0),
    ("smirk", "Smirk", -1.0, 1.0),
]

EXPRESSION_PRESETS: dict[str, dict[str, float]] = {
    "Neutral": {},
    "Big Laugh": {"jaw_open": 0.85, "smile": 0.90, "brow_raise": 0.50},
    "Grin": {"jaw_open": 0.20, "smile": 0.85, "brow_raise": 0.20},
    "Angry / Scowl": {"jaw_open": 0.15, "frown": 0.80, "brow_furrow": 0.95},
    "Surprised": {"jaw_open": 0.75, "brow_raise": 0.95},
    "Wink": {"smile": 0.55, "wink_l": 0.90, "smirk": 0.40},
    "Suspicious": {"brow_furrow": 0.65, "wink_r": 0.45, "smirk": -0.45, "eye_look_x": 0.55},
    "Sad": {"frown": 0.75, "brow_raise": 0.40, "eye_look_y": -0.40},
}


_WORLD_Y = np.array([0.0, 1.0, 0.0])
_WORLD_Z = np.array([0.0, 0.0, 1.0])


def compute_expression_deltas(
    skel: "RigSkeleton", expr_weights: dict[str, float] | None,
) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    """Expression weights -> (rotation deltas in Euler degrees, position offsets in parent space)."""
    if not expr_weights or not skel.bones:
        return {}, {}
    g = lambda k: float(expr_weights.get(k, 0.0))  # noqa: E731
    jaw, smile, frown, up, furrow = g("jaw_open"), g("smile"), g("frown"), g("brow_raise"), g("brow_furrow")
    wink = {1.0: g("wink_l"), -1.0: g("wink_r"), 0.0: 0.0}
    lx, ly, smirk = g("eye_look_x"), g("eye_look_y"), g("smirk")
    size = skel.face_scale
    rig = skel.rig
    rots: dict[str, list[float]] = {}
    moves: dict[str, list[float]] = {}

    def turn(name: str, axis: np.ndarray, deg: float) -> None:
        if abs(deg) > 1e-3:
            local = anim_core.qrot(anim_core.qconj(rig.rest_wq[rig.idx[name]]), axis)
            q = anim_core.qaxis(local, deg)
            if name in rots:
                q = anim_core.qmul(anim_core.euler_to_q(np.array(rots[name])), q)
            rots[name] = anim_core.q_to_euler(q).tolist()

    def move(name: str, fwd: float, out: float, rise: float, side: float) -> None:
        v = np.array([fwd, out * side, rise]) * size
        if np.abs(v).max() < 1e-4:
            return
        i = rig.idx[name]
        pa = rig.parent[i]
        moves[name] = (anim_core.qrot(anim_core.qconj(rig.rest_wq[pa]), v) if pa >= 0 else v).tolist()

    for bn in skel.face_bones:
        n = bn.lower()
        side = 1.0 if n.endswith("_l") else -1.0 if n.endswith("_r") else 0.0
        mouth = smile - frown + smirk * side * 0.7
        if n in ("jaw", "jaw_0", "bip_jaw"):
            turn(bn, _WORLD_Y, jaw * 24.0)
        elif "mouth_corner" in n or "lip_corner" in n or "lip_upper_corner" in n or "lip_lower_corner" in n:
            move(bn, -0.12 * abs(mouth), 0.28 * max(mouth, 0.0) - 0.08 * jaw, 0.42 * mouth, side)
        elif "lip_upper" in n:
            move(bn, 0.0, 0.08 * max(mouth, 0.0), 0.10 * max(mouth, 0.0) + 0.10 * jaw, side)
        elif "lip_lower" in n and "corner" not in n:
            move(bn, 0.0, 0.08 * max(mouth, 0.0), 0.06 * mouth, side)
        elif "cheek_upper" in n or "cheekbone" in n or "cheek_mid" in n:
            move(bn, 0.06 * max(mouth, 0.0), 0.08 * max(mouth, 0.0), 0.16 * max(mouth, 0.0), side)
        elif "brow_inner" in n or n == "brow_mid":
            move(bn, 0.0, -0.14 * furrow, 0.42 * up - 0.34 * furrow + 0.14 * frown, side)
        elif "brow_" in n:
            move(bn, 0.0, -0.06 * furrow, 0.40 * up - 0.12 * furrow - 0.22 * wink[side], side)
        elif "forehead" in n:
            move(bn, 0.0, 0.0, 0.18 * up - 0.10 * furrow, side)
        elif "lid_upper" in n and "pivot" in n:
            turn(bn, _WORLD_Y, 40.0 * wink[side] - 8.0 * up + 8.0 * furrow + 8.0 * max(smile, 0.0))
        elif "lid_lower" in n and "pivot" in n:
            turn(bn, _WORLD_Y, -14.0 * wink[side] - 8.0 * max(smile, 0.0))
        elif n in ("eye_l", "eye_r"):
            turn(bn, _WORLD_Y, -16.0 * ly)
            turn(bn, _WORLD_Z, 20.0 * lx)
    return rots, moves


@dataclass
class BoneDef:
    index: int
    name: str
    parent: int
    local_pos: list[float]
    local_rot: list[float]


class RigSkeleton:
    def __init__(self, bones: list[BoneDef]) -> None:
        self.bones = bones
        self.by_name: dict[str, int] = {b.name: b.index for b in bones}
        self.bone_dicts: list[dict[str, Any]] = [
            {
                "index": b.index,
                "name": b.name,
                "parent": b.parent,
                "pos": b.local_pos,
                "rot": b.local_rot,
            }
            for b in bones
        ]
        self.rig = anim_core.rig_for(self.bone_dicts) if bones else None
        self.turned: set[str] = set()
        self.face_bones = [b.name for b in bones if any(k in b.name.lower() for k in ("jaw", "lip", "mouth", "brow", "cheek", "forehead", "lid_", "eye_"))]
        self.face_scale = 1.0
        self._twist: list[tuple[int, int, np.ndarray, float, bool]] = []
        self._cloth: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
        self._cloth_collider: Any = None
        self._bone_constraints: Any = None
        self.rest_w_pos, self.rest_w_rot, self.rest_w_mat, _ = self.compute_fk()
        self.inv_rest_w_mat = np.linalg.inv(self.rest_w_mat).astype(np.float32) if len(bones) else np.zeros((0, 4, 4), dtype=np.float32)
        self.bone_groups, self.primary_bones, self.animatable_bones = self._categorize_bones()
        self.mirror_map = self._build_mirror_map()
        if bones:
            self._setup_helpers()

    def _setup_helpers(self) -> None:
        """Work out how twist helpers and simulated cloth bones follow the body (the game drives these itself)."""
        rig = self.rig
        if "head" in rig.idx and "jaw" in rig.idx and "eye_L" in rig.idx:
            self.face_scale = float(np.clip((rig.rest_wp[rig.idx["eye_L"], 2] - rig.rest_wp[rig.idx["jaw"], 2]) / 2.4, 0.4, 2.0))
        for part, lower, end in (("arm", "arm_lower", "hand"), ("leg", "leg_lower", "ankle")):
            for s in "LR":
                for bone, child, is_upper in ((f"{part}_upper_{s}", f"{lower}_{s}", True), (f"{lower}_{s}", f"{end}_{s}", False)):
                    if bone not in rig.idx or child not in rig.idx:
                        continue
                    seg = rig.pos[rig.idx[child]]
                    length = max(1e-6, float(np.linalg.norm(seg)))
                    for suffix in ("_TWIST", "_TWIST1", "_TWIST2"):
                        t = rig.idx.get(bone + suffix)
                        if t is not None:
                            frac = float(np.clip(np.dot(rig.pos[t], seg) / (length * length), 0.0, 1.0))
                            driver = rig.idx[bone] if is_upper else rig.idx[child]
                            self._twist.append((t, driver, seg / length, frac - 1.0 if is_upper else frac, is_upper))
        cloth = [b.index for b in self.bones if b.parent < 0 and b.name.startswith("$cloth")]
        drivers = [n for n in ("spine_2", "spine_0", "pelvis", "leg_upper_L", "leg_upper_R", "leg_lower_L", "leg_lower_R") if n in rig.idx]
        if cloth and "leg_upper_L" in drivers and "leg_lower_L" in drivers and "pelvis" in drivers:
            p = rig.rest_wp[cloth]
            hip_z = float(rig.rest_wp[rig.idx["leg_upper_L"], 2])
            knee_z = float(rig.rest_wp[rig.idx["leg_lower_L"], 2])
            half = max(1.0, abs(float(rig.rest_wp[rig.idx["leg_upper_L"], 1])))
            w = np.zeros((len(cloth), len(drivers)))
            down = np.clip((hip_z + 4.0 - p[:, 2]) / max(1.0, hip_z - knee_z), 0.0, 1.0)
            left = np.clip(0.5 + p[:, 1] / (2.0 * half), 0.0, 1.0)
            shin = np.clip((knee_z - p[:, 2]) / max(1.0, knee_z), 0.0, 1.0) * 0.45
            side_sep = np.clip(np.abs(p[:, 1]) / max(1.0, half), 0.0, 1.0)
            leg = down * (0.35 + 0.35 * side_sep)
            w[:, drivers.index("pelvis")] = 1.0 - leg
            for s, amount in (("L", left), ("R", 1.0 - left)):
                w[:, drivers.index(f"leg_upper_{s}")] = leg * amount * (1.0 - shin)
                w[:, drivers.index(f"leg_lower_{s}")] = leg * amount * shin
            self._cloth = (np.array(cloth), np.array([rig.idx[d] for d in drivers]), w.astype(np.float32))

    def _apply_helpers(self, w_pos: np.ndarray, w_rot: np.ndarray, w_mat: np.ndarray, local: list,
                       skip_twist: frozenset[str] | set[str] | None = None, dt: float = 0.0) -> None:
        rig = self.rig
        bc = self._bone_constraints
        for t, driver, axis, frac, is_upper in self._twist:
            if (skip_twist and self.bones[t].name.lower() in skip_twist) or (bc is not None and bc.handles(t)):
                continue
            drv_rot = local[driver] if isinstance(local, np.ndarray) else np.array(local[driver][1])
            rel = anim_core.qmul(drv_rot, anim_core.qconj(rig.rot[driver])) if not is_upper else \
                anim_core.qmul(anim_core.qconj(rig.rot[driver]), drv_rot)
            tw = anim_core.qtwist(rel, axis)
            ang = 2.0 * math.degrees(math.atan2(float(np.dot(tw[:3], axis)), float(tw[3])))
            ang = (ang + 180.0) % 360.0 - 180.0
            q = anim_core.qmul(w_rot[rig.parent[t]], anim_core.qmul(anim_core.qaxis(axis, ang * frac), rig.rot[t]))
            w_rot[t] = q
            w_mat[t, :3, :3] = anim_core.qto_mat(q)
        if bc is not None:
            bc.evaluate(w_mat, skip_bones=skip_twist)
            w_pos[:] = w_mat[:, :3, 3]
        if self._cloth is not None:
            cloth, drv, w = self._cloth
            delta = w_mat[drv] @ self.inv_rest_w_mat[drv]
            blended = np.einsum("cd,dij->cij", w, delta)
            w_mat[cloth] = blended @ self.rest_w_mat[cloth]
            import cloth_fix
            w_mat[cloth, :3, :3] = cloth_fix._ortho3(w_mat[cloth, :3, :3])
            w_pos[cloth] = w_mat[cloth, :3, 3]
        if self._cloth_collider is not None:
            self._cloth_collider.apply(w_mat, dt=dt)
            w_pos[:] = w_mat[:, :3, 3]

    def _categorize_bones(self) -> tuple[list[tuple[str, list[str]]], list[str], list[str]]:
        groups: dict[str, list[str]] = {
            "Core": [],
            "Left Arm": [],
            "Right Arm": [],
            "Left Leg": [],
            "Right Leg": [],
            "Face & Expressions": [],
            "Left Fingers": [],
            "Right Fingers": [],
            "Equipment & Cloth": [],
        }
        for b in self.bones:
            bn = b.name
            ln = bn.lower()
            if any(x in ln for x in ("twist", "helper", "ik_", "iktarget", "root_motion", "blend")):
                continue
            if any(k in ln for k in ("finger", "thumb", "index", "middle", "ring", "pinky")):
                if bn.endswith(("_L", "_l", ".L")):
                    groups["Left Fingers"].append(bn)
                elif bn.endswith(("_R", "_r", ".R")):
                    groups["Right Fingers"].append(bn)
                continue
            if any(k in ln for k in ("weapon", "object")):
                groups["Equipment & Cloth"].append(bn)
                continue
            if any(k in ln for k in ("jaw", "lip", "mouth", "brow", "eye", "cheek", "nose", "chin", "forehead", "tongue", "ear", "glasses", "cig")):
                groups["Face & Expressions"].append(bn)
            elif any(k in ln for k in ("pelvis", "spine", "neck", "head", "hips", "chest")):
                groups["Core"].append(bn)
            elif any(k in ln for k in ("clavicle", "arm_", "hand_", "shoulder", "elbow", "wrist")):
                if bn.endswith(("_L", "_l", ".L")):
                    groups["Left Arm"].append(bn)
                elif bn.endswith(("_R", "_r", ".R")):
                    groups["Right Arm"].append(bn)
                else:
                    groups["Core"].append(bn)
            elif any(k in ln for k in ("leg_", "ankle", "ball", "toe", "thigh", "calf", "foot", "knee")):
                if bn.endswith(("_L", "_l", ".L")):
                    groups["Left Leg"].append(bn)
                elif bn.endswith(("_R", "_r", ".R")):
                    groups["Right Leg"].append(bn)
                else:
                    groups["Core"].append(bn)
            elif any(k in ln for k in ("weapon", "gun", "book", "hat", "coat", "cloth", "cape", "skirt", "bag", "holster", "sword", "bat", "tail")):
                groups["Equipment & Cloth"].append(bn)

        ordered = [(k, v) for k, v in groups.items() if v]
        primary = [bn for g, lst in ordered if g not in ("Left Fingers", "Right Fingers", "Face & Expressions", "Equipment & Cloth") for bn in lst]
        if not primary:
            primary = [b.name for b in self.bones[:40]]
        anim = [bn for _, lst in ordered for bn in lst]
        return ordered, primary, anim

    def _build_mirror_map(self) -> dict[str, str]:
        mmap: dict[str, str] = {}
        for b in self.bones:
            bn = b.name
            if bn.endswith("_L"):
                cand = bn[:-2] + "_R"
                mmap[bn] = cand if cand in self.by_name else bn
            elif bn.endswith("_R"):
                cand = bn[:-2] + "_L"
                mmap[bn] = cand if cand in self.by_name else bn
            elif "_L_" in bn:
                cand = bn.replace("_L_", "_R_")
                mmap[bn] = cand if cand in self.by_name else bn
            elif "_R_" in bn:
                cand = bn.replace("_R_", "_L_")
                mmap[bn] = cand if cand in self.by_name else bn
            else:
                mmap[bn] = bn
        return mmap

    def compute_fk(
        self,
        pelvis_offset: list[float] | None = None,
        bone_deltas: dict[str, list[float]] | None = None,
        expr_weights: dict[str, float] | None = None,
        raw_local_frame: dict[str, tuple[list[float], list[float]]] | None = None,
        bone_offsets: dict[str, list[float]] | None = None,
        base: tuple[anim_core.BaseMotion, float] | None = None,
        skip_twist: frozenset[str] | set[str] | None = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[list[float], list[float]]]]:
        if not self.bones:
            return (
                np.zeros((0, 3), dtype=np.float32),
                np.zeros((0, 4), dtype=np.float32),
                np.zeros((0, 4, 4), dtype=np.float32),
                [],
            )
        merged = dict(bone_deltas or {})
        offsets: dict[str, list[float]] = dict(bone_offsets or {})
        if expr_weights:
            rots, moves = compute_expression_deltas(self, expr_weights)
            for bn, d in rots.items():
                if bn in merged:
                    d = anim_core.q_to_euler(anim_core.qmul(anim_core.euler_to_q(np.array(merged[bn])), anim_core.euler_to_q(np.array(d)))).tolist()
                merged[bn] = d
            for bn, v in moves.items():
                offsets[bn] = [a + b for a, b in zip(offsets.get(bn, [0.0, 0.0, 0.0]), v)]
        out = rig_engine.compute_fk(self.bone_dicts, pelvis_offset, merged, raw_local_frame, offsets, base)
        if self._twist or self._cloth is not None or self._cloth_collider is not None or self._bone_constraints is not None:
            self._apply_helpers(*out, skip_twist=skip_twist)
        return out

    def compute_fk_arrays(
        self,
        pos: np.ndarray,
        rot: np.ndarray,
        skip_twist: frozenset[str] | set[str] | None = None,
        dt: float = 0.0,
    ) -> np.ndarray:
        """Fast vectorized FK directly from `(M, 3)` `pos` and `(M, 4)` `rot` arrays."""
        if not self.bones:
            return np.zeros((0, 4, 4), dtype=np.float32)
        w_pos, w_rot = self.rig.fk(pos, rot)
        w_mat = np.zeros((len(self.bones), 4, 4), dtype=np.float64)
        w_mat[:, :3, :3] = anim_core.qto_mat(w_rot)
        w_mat[:, :3, 3] = w_pos
        w_mat[:, 3, 3] = 1.0
        if self._twist or self._cloth is not None or self._cloth_collider is not None or self._bone_constraints is not None:
            self._apply_helpers(w_pos, w_rot, w_mat, rot, skip_twist=skip_twist, dt=dt)
        return w_mat

    def mirror_pose(
        self,
        pelvis_offset: list[float],
        bone_deltas: dict[str, list[float]],
        mode: str = "swap",
        base: tuple[anim_core.BaseMotion, float] | None = None,
    ) -> tuple[list[float], dict[str, list[float]]]:
        if not self.bones:
            return list(pelvis_offset), dict(bone_deltas)
        _, w_rot_cur, _, _ = self.compute_fk(pelvis_offset, bone_deltas, base=base)
        zero = base[0].zero(base[1]) if base else self.rig.rot
        s_y = np.diag([1.0, -1.0, 1.0])
        side = -1.0 if mode == "swap" else 1.0
        new_pelvis = [float(pelvis_offset[0]), side * float(pelvis_offset[1]), float(pelvis_offset[2])]
        new_deltas = {k: list(v) for k, v in bone_deltas.items()}

        for bn in self.animatable_bones:
            if bn not in self.by_name or bn not in self.mirror_map:
                continue
            src_name = self.mirror_map[bn]
            if src_name not in self.by_name:
                continue
            if mode == "l_to_r" and not bn.endswith("_R"):
                continue
            if mode == "r_to_l" and not bn.endswith("_L"):
                continue
            si = self.by_name[src_name]
            ti = self.by_name[bn]
            t_bone = self.bone_dicts[ti]
            pa = t_bone["parent"]

            m_src_w = rig_engine.quat_to_mat3(w_rot_cur[si])
            m_src_rest_w = rig_engine.quat_to_mat3(self.rest_w_rot[si])
            m_mir_delta_w = s_y @ (m_src_w @ m_src_rest_w.T) @ s_y
            m_tgt_des_w = m_mir_delta_w @ rig_engine.quat_to_mat3(self.rest_w_rot[ti])
            if pa >= 0:
                p_src_name = self.mirror_map.get(self.bone_dicts[pa]["name"], self.bone_dicts[pa]["name"])
                psi = self.by_name.get(p_src_name, pa)
                m_pa_delta = s_y @ (rig_engine.quat_to_mat3(w_rot_cur[psi]) @ rig_engine.quat_to_mat3(self.rest_w_rot[psi]).T) @ s_y
                m_pa_tgt_w = m_pa_delta @ rig_engine.quat_to_mat3(self.rest_w_rot[pa])
                m_tgt_local = m_pa_tgt_w.T @ m_tgt_des_w
            else:
                m_tgt_local = m_tgt_des_w

            q_tgt_local = rig_engine.mat3_to_quat(m_tgt_local)
            q_local_delta = rig_engine.q_norm(rig_engine.q_mul(rig_engine.q_conj(zero[ti].tolist()), q_tgt_local))
            euler = rig_engine.quat_to_euler_xyz(q_local_delta)
            if max(abs(c) for c in euler) < 1e-3:
                new_deltas.pop(bn, None)
            else:
                new_deltas[bn] = [round(c, 3) for c in euler]
        return [round(c, 3) for c in new_pelvis], new_deltas


@dataclass
class GltfChannel:
    bone_name: str
    path: str
    times: np.ndarray
    values: np.ndarray


@dataclass
class GltfClip:
    name: str
    duration: float
    channels: list[GltfChannel] = field(default_factory=list)


@dataclass
class AssetPrimitive:
    submesh_key: str
    mesh_name: str
    material_name: str
    v_rest: np.ndarray
    n_rest: np.ndarray
    uvs: np.ndarray | None
    indices: np.ndarray
    joint_indices: np.ndarray
    joint_weights: np.ndarray
    base_color: tuple[float, float, float, float]
    texture_rgba: tuple[int, int, bytes] | None
    alpha_mode: str
    is_default_prop: bool
    gl_tex_id: int = 0
    shown: bool = True
    blend: str = "opaque"
    opacity: float = 1.0
    cutoff: float = 0.5
    both_sides: bool = True
    glow: tuple[float, float, float] | None = None
    vcolors: np.ndarray | None = None
    surface: dict[str, Any] | None = None
    gl_extra_tex: dict[str, int] = field(default_factory=dict)
    key: str = ""
    faces: np.ndarray | None = None


_SKIN_POOL: ThreadPoolExecutor | None = None
_SKIN_POOL_LOCK = threading.Lock()


def _skin_pool() -> ThreadPoolExecutor:
    """Lazy shared thread pool for parallelizing heavy CPU skinning."""
    global _SKIN_POOL
    if _SKIN_POOL is None:
        with _SKIN_POOL_LOCK:
            if _SKIN_POOL is None:
                workers = min(6, max(1, os.cpu_count() or 1))
                _SKIN_POOL = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dms_skin")
    return _SKIN_POOL


class _SkinTable:
    """Hybrid rigid bone-grouped + cache-blocked multi-bone CPU skinning table."""

    def __init__(self, p: AssetPrimitive, chunk: int = 8192) -> None:
        n, k = p.joint_indices.shape
        self.n = n
        self.lock = threading.Lock()
        self.rigid_task: tuple[Any, ...] | None = None
        self.multi_tasks: list[tuple[Any, ...]] = []
        if n == 0:
            return

        w = p.joint_weights.astype(np.float32).copy()
        j = p.joint_indices.astype(np.int32).copy()
        order = np.argsort(-w, axis=1)
        rows = np.arange(n)[:, None]
        w = w[rows, order]
        j = j[rows, order]
        keep = w > 0.004
        keep[:, 0] = True
        w = np.where(keep, w, 0.0)
        w_sum = w.sum(axis=1, keepdims=True)
        bad = w_sum[:, 0] <= 1e-8
        if bad.any():
            w[bad, 0] = 1.0
            w_sum[bad, 0] = 1.0
        w /= w_sum

        cnt = (w > 0.0).sum(axis=1)
        rigid = np.nonzero(cnt == 1)[0].astype(np.int32)
        multi = np.nonzero(cnt > 1)[0].astype(np.int32)

        if len(rigid):
            rj = j[rigid, 0]
            bo = np.argsort(rj, kind="stable")
            r_idx = np.ascontiguousarray(rigid[bo], dtype=np.int32)
            rj_s = rj[bo]
            rb, rs = np.unique(rj_s, return_index=True)
            is_ident = (len(multi) == 0) and np.array_equal(r_idx, np.arange(n, dtype=np.int32))
            self.rigid_task = (
                rb.tolist(),
                list(zip(rs.tolist(), rs.tolist()[1:] + [len(rj_s)])),
                None if is_ident else r_idx,
                np.ascontiguousarray(p.v_rest[r_idx], dtype=np.float32),
                np.ascontiguousarray(p.n_rest[r_idx], dtype=np.float32),
                np.empty((len(r_idx), 3), dtype=np.float32),
                np.empty((len(r_idx), 3), dtype=np.float32),
            )

        if len(multi):
            for a in range(0, len(multi), chunk):
                b = min(len(multi), a + chunk)
                idx = np.ascontiguousarray(multi[a:b], dtype=np.int32)
                jm = j[idx]
                wm = w[idx]
                k_eff = max(1, int((wm > 0.0).any(axis=0).sum()))
                is_contig = (len(rigid) == 0) and (idx[-1] - idx[0] == len(idx) - 1)
                self.multi_tasks.append((
                    None if is_contig else idx,
                    int(idx[0]),
                    int(idx[-1]) + 1,
                    k_eff,
                    np.ascontiguousarray(p.v_rest[idx], dtype=np.float32),
                    np.ascontiguousarray(p.n_rest[idx], dtype=np.float32),
                    [np.ascontiguousarray(jm[:, s], dtype=np.int32) for s in range(k_eff)],
                    [np.ascontiguousarray(wm[:, s][:, None, None], dtype=np.float32) for s in range(k_eff)],
                    np.empty((len(idx), 3, 4), dtype=np.float32),
                    np.empty((len(idx), 3, 4), dtype=np.float32),
                ))

    @staticmethod
    def _run_rigid(
        rt: tuple[Any, ...],
        R3T: np.ndarray,
        T3: np.ndarray,
        out_v: np.ndarray,
        out_n: np.ndarray,
    ) -> None:
        rb, rsp, r_idx, vr, nr, tv, tn = rt
        if r_idx is None:
            for b, (s, e) in zip(rb, rsp):
                np.matmul(vr[s:e], R3T[b], out=out_v[s:e])
                out_v[s:e] += T3[b]
                np.matmul(nr[s:e], R3T[b], out=out_n[s:e])
            inv = 1.0 / np.maximum(np.sqrt(out_n[:, 0] * out_n[:, 0] + out_n[:, 1] * out_n[:, 1] + out_n[:, 2] * out_n[:, 2]), 1e-8)
            out_n *= inv[:, None]
        else:
            for b, (s, e) in zip(rb, rsp):
                np.matmul(vr[s:e], R3T[b], out=tv[s:e])
                tv[s:e] += T3[b]
                np.matmul(nr[s:e], R3T[b], out=tn[s:e])
            inv = 1.0 / np.maximum(np.sqrt(tn[:, 0] * tn[:, 0] + tn[:, 1] * tn[:, 1] + tn[:, 2] * tn[:, 2]), 1e-8)
            tn *= inv[:, None]
            out_v[r_idx] = tv
            out_n[r_idx] = tn

    @staticmethod
    def _run_multi(
        mt: tuple[Any, ...],
        D3: np.ndarray,
        out_v: np.ndarray,
        out_n: np.ndarray,
    ) -> None:
        idx, s0, s1, k_eff, vr, nr, js, ws, M, tmpM = mt
        np.take(D3, js[0], axis=0, out=M)
        M *= ws[0]
        for s in range(1, k_eff):
            np.take(D3, js[s], axis=0, out=tmpM)
            tmpM *= ws[s]
            M += tmpM
        ov = M[:, :, 0] * vr[:, 0:1]
        ov += M[:, :, 1] * vr[:, 1:2]
        ov += M[:, :, 2] * vr[:, 2:3]
        ov += M[:, :, 3]
        on = M[:, :, 0] * nr[:, 0:1]
        on += M[:, :, 1] * nr[:, 1:2]
        on += M[:, :, 2] * nr[:, 2:3]
        inv = 1.0 / np.maximum(np.sqrt(on[:, 0] * on[:, 0] + on[:, 1] * on[:, 1] + on[:, 2] * on[:, 2]), 1e-8)
        on *= inv[:, None]
        if idx is None:
            out_v[s0:s1] = ov
            out_n[s0:s1] = on
        else:
            out_v[idx] = ov
            out_n[idx] = on

    def submit_into(
        self,
        D3: np.ndarray,
        R3T: np.ndarray,
        T3: np.ndarray,
        out_v: np.ndarray,
        out_n: np.ndarray,
        pool: ThreadPoolExecutor | None,
        futs: list[Any],
    ) -> None:
        """Execute or submit all rigid & multi-bone tasks (caller holds `self.lock`)."""
        if self.rigid_task is not None:
            if pool is not None:
                futs.append(pool.submit(self._run_rigid, self.rigid_task, R3T, T3, out_v, out_n))
            else:
                self._run_rigid(self.rigid_task, R3T, T3, out_v, out_n)
        for mt in self.multi_tasks:
            if pool is not None:
                futs.append(pool.submit(self._run_multi, mt, D3, out_v, out_n))
            else:
                self._run_multi(mt, D3, out_v, out_n)

    def apply(self, D: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        out_v = np.empty((self.n, 3), dtype=np.float32)
        out_n = np.empty((self.n, 3), dtype=np.float32)
        if self.n == 0:
            return out_v, out_n
        D3 = np.ascontiguousarray(D[:, :3, :], dtype=np.float32)
        R3T = np.ascontiguousarray(D[:, :3, :3].transpose(0, 2, 1), dtype=np.float32)
        T3 = np.ascontiguousarray(D[:, :3, 3], dtype=np.float32)
        with self.lock:
            if self.rigid_task is not None:
                self._run_rigid(self.rigid_task, R3T, T3, out_v, out_n)
            for mt in self.multi_tasks:
                self._run_multi(mt, D3, out_v, out_n)
        return out_v, out_n


class LoadedAsset:
    def __init__(
        self,
        vpk_path: str,
        skeleton: RigSkeleton,
        primitives: list[AssetPrimitive],
        clips: dict[str, GltfClip] | None = None,
    ) -> None:
        self.vpk_path = vpk_path
        self.skeleton = skeleton
        self.primitives = primitives
        self.clips: dict[str, GltfClip] = clips or {}
        self.bases: dict[str, anim_core.BaseMotion] = {}
        self._skin: dict[int, _SkinTable] = {}
        self._shares: list[int] | None = None
        self.submesh_keys: list[str] = []
        seen: set[str] = set()
        for p in primitives:
            if p.submesh_key not in seen:
                seen.add(p.submesh_key)
                self.submesh_keys.append(p.submesh_key)

        if primitives:
            all_v = np.concatenate([p.v_rest for p in primitives], axis=0)
            self.bbox_min = all_v.min(axis=0).astype(np.float32)
            self.bbox_max = all_v.max(axis=0).astype(np.float32)
        else:
            self.bbox_min = np.array([-10.0, -10.0, 0.0], dtype=np.float32)
            self.bbox_max = np.array([10.0, 10.0, 20.0], dtype=np.float32)
        self.bbox_center = ((self.bbox_min + self.bbox_max) * 0.5).astype(np.float32)
        self.total_verts = sum(len(p.v_rest) for p in primitives)
        self.total_tris = sum(len(p.indices) // 3 for p in primitives)

    def create_instance_buffers(self) -> list[tuple[np.ndarray, np.ndarray]]:
        return [(p.v_rest.copy(), p.n_rest.copy()) for p in self.primitives]

    def _same_points(self) -> list[int]:
        """Many models keep one block of points for all their parts. It has to be moved only once."""
        first: dict[bytes, int] = {}
        out = []
        for i, p in enumerate(self.primitives):
            h = hashlib.sha1()
            for a in (p.v_rest, p.n_rest, p.joint_indices, p.joint_weights):
                h.update(repr((a.shape, a.dtype)).encode())
                h.update(np.ascontiguousarray(a).data)
            out.append(first.setdefault(h.digest(), i))
        return out

    def skin_into(
        self,
        world_mats: np.ndarray,
        buffers: list[tuple[np.ndarray, np.ndarray]],
        submesh_vis: dict[str, bool] | None = None,
    ) -> None:
        if len(self.skeleton.bones) == 0 or len(world_mats) == 0:
            for idx, p in enumerate(self.primitives):
                buffers[idx] = (p.v_rest, p.n_rest)
            return

        if self._shares is None:
            self._shares = self._same_points()

        targets: list[tuple[int, int]] = []
        unique_ones: set[int] = set()
        for idx, p in enumerate(self.primitives):
            if submesh_vis is not None and not submesh_vis.get(p.submesh_key, True):
                continue
            one = self._shares[idx]
            if one not in self._skin:
                self._skin[one] = _SkinTable(self.primitives[one])
            targets.append((idx, one))
            unique_ones.add(one)
        if not targets:
            return

        D = np.matmul(world_mats.astype(np.float32), self.skeleton.inv_rest_w_mat)
        D3 = np.ascontiguousarray(D[:, :3, :], dtype=np.float32)
        R3T = np.ascontiguousarray(D[:, :3, :3].transpose(0, 2, 1), dtype=np.float32)
        T3 = np.ascontiguousarray(D[:, :3, 3], dtype=np.float32)

        sorted_ones = sorted(unique_ones)
        total_verts = sum(self._skin[o].n for o in sorted_ones)
        total_tasks = sum((self._skin[o].rigid_task is not None) + len(self._skin[o].multi_tasks) for o in sorted_ones)
        pool = _skin_pool() if total_verts >= 12000 and total_tasks > 1 else None

        done: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        futs: list[Any] = []
        with contextlib.ExitStack() as stack:
            for one in sorted_ones:
                st = self._skin[one]
                stack.enter_context(st.lock)
                ov = np.empty((st.n, 3), dtype=np.float32)
                on = np.empty((st.n, 3), dtype=np.float32)
                done[one] = (ov, on)
                if st.n > 0:
                    st.submit_into(D3, R3T, T3, ov, on, pool, futs)
            for f in futs:
                f.result()

        for idx, one in targets:
            buffers[idx] = done[one]

    def sample_clip_local_frame(self, clip_name: str, time_sec: float) -> dict[str, tuple[list[float], list[float]]]:
        clip = self.clips.get(clip_name)
        frame: dict[str, tuple[list[float], list[float]]] = {
            b.name: (list(b.local_pos), list(b.local_rot)) for b in self.skeleton.bones
        }
        if not clip:
            return frame

        t_wrap = time_sec % clip.duration if clip.duration > 1e-5 else 0.0
        for ch in clip.channels:
            if ch.bone_name not in frame or len(ch.times) == 0:
                continue
            pos, rot = frame[ch.bone_name]
            idx = int(np.searchsorted(ch.times, t_wrap, side="right")) - 1
            if idx < 0:
                v0 = ch.values[0]
                u = 0.0
                v1 = v0
            elif idx >= len(ch.times) - 1:
                v0 = ch.values[-1]
                u = 0.0
                v1 = v0
            else:
                t0, t1 = float(ch.times[idx]), float(ch.times[idx + 1])
                u = (t_wrap - t0) / max(1e-6, t1 - t0)
                v0, v1 = ch.values[idx], ch.values[idx + 1]

            if ch.path == "translation":

                p_interp = (v0 * (1.0 - u) + v1 * u) * S2_SCALE
                frame[ch.bone_name] = ([float(p_interp[0]), float(p_interp[1]), float(p_interp[2])], rot)
            elif ch.path == "rotation":
                q = rig_engine.q_slerp([float(c) for c in v0], [float(c) for c in v1], u)
                frame[ch.bone_name] = (pos, q)
        turn = rig_engine.mat3_to_quat(R_GLTF_TO_S2)
        for b in self.skeleton.bones:
            top = b.parent < 0
            if not top and self.skeleton.bones[b.parent].name not in self.skeleton.turned:
                continue
            p, q = frame[b.name]
            moved = {ch.path for ch in clip.channels if ch.bone_name == b.name and len(ch.times)}
            if "translation" in moved:
                p = (R_GLTF_TO_S2 @ np.array(p)).tolist()
            if "rotation" in moved:
                q = rig_engine.q_mul(turn, q)
                q = rig_engine.q_mul(q, rig_engine.q_conj(turn)) if b.name in self.skeleton.turned else q
            frame[b.name] = (p, list(q))
        return frame


ASSET_CACHE: dict[str, LoadedAsset] = {}


def _read_accessor(gltf: dict[str, Any], bin_data: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dtype, norm_div = _COMP_DTYPES[acc["componentType"]]
    n_comp = _TYPE_COUNTS[acc["type"]]
    count = int(acc["count"])
    offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    elem_bytes = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)

    if stride == elem_bytes:
        arr = np.frombuffer(bin_data, dtype=dtype, count=count * n_comp, offset=offset).reshape(count, n_comp)
    else:
        arr = np.empty((count, n_comp), dtype=dtype)
        for i in range(count):
            arr[i] = np.frombuffer(bin_data, dtype=dtype, count=n_comp, offset=offset + i * stride)

    if acc.get("normalized", False) and acc["componentType"] != 5126:
        arr = arr.astype(np.float32) / norm_div
    return arr.reshape(-1) if n_comp == 1 else arr


def _trs_to_mat4(node: dict[str, Any]) -> np.ndarray:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T
    t = node.get("translation", [0.0, 0.0, 0.0])
    q = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rig_engine.quat_to_mat3(q) * np.asarray(s, dtype=np.float64)[None, :]
    m[:3, 3] = np.asarray(t, dtype=np.float64)
    return m


def _mat4_to_pos_quat(m: np.ndarray) -> tuple[list[float], list[float]]:
    pos = [float(m[0, 3]), float(m[1, 3]), float(m[2, 3])]
    rot_m = m[:3, :3].copy()
    for c in range(3):
        n = float(np.linalg.norm(rot_m[:, c]))
        if n > 1e-8:
            rot_m[:, c] /= n
    q = rig_engine.mat3_to_quat(rot_m)
    return pos, q


def _decode_texture(
    gltf: dict[str, Any],
    bin_data: bytes,
    mat: dict[str, Any],
    glb_dir: Path,
    max_dim: int = 1024,
) -> tuple[tuple[int, int, bytes] | None, tuple[float, float, float, float], str]:
    pbr = mat.get("pbrMetallicRoughness") or {}
    bcf = tuple(float(c) for c in pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]))
    alpha_mode = str(mat.get("alphaMode", "OPAQUE"))
    tex_info = pbr.get("baseColorTexture")
    if not tex_info:
        return None, bcf, alpha_mode  # type: ignore[return-value]
    tex_idx = int(tex_info["index"])
    img_idx = int(gltf["textures"][tex_idx]["source"])
    img_def = gltf["images"][img_idx]
    if "bufferView" in img_def:
        bv = gltf["bufferViews"][int(img_def["bufferView"])]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        raw_img = bin_data[off:off + ln]
    elif "uri" in img_def:
        uri = img_def["uri"]
        if uri.startswith("data:"):
            raw_img = base64.b64decode(uri.split(",", 1)[1])
        else:
            p_img = glb_dir / uri
            if not p_img.exists():
                return None, bcf, alpha_mode  # type: ignore[return-value]
            raw_img = p_img.read_bytes()
    else:
        return None, bcf, alpha_mode  # type: ignore[return-value]

    im = Image.open(io.BytesIO(raw_img))
    if alpha_mode == "OPAQUE":
        im = im.convert("RGB")
        if max(im.width, im.height) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
        im = im.convert("RGBA")
    else:
        im = im.convert("RGBA")
        if max(im.width, im.height) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
    return (im.width, im.height, im.tobytes()), bcf, alpha_mode  # type: ignore[return-value]


def _surface(mat: dict[str, Any], alpha_mode: str) -> dict[str, Any]:
    """How the game draws a material, as far as the viewport can follow it."""
    v = (mat.get("extras") or {}).get("vmat") or {}
    ints, floats, vecs = v.get("IntParams") or {}, v.get("FloatParams") or {}, v.get("VectorParams") or {}
    csb_raw = vecs.get("g_vAlbedoContrastSaturationBrightness1") or (1.0, 1.0, 1.0)
    si_t = vecs.get("g_vSelfIllumTint1") or (1.0, 1.0, 1.0)
    has_si = bool(ints.get("F_SELF_ILLUM"))
    out: dict[str, Any] = {
        "blend": {"MASK": "mask", "BLEND": "blend"}.get(alpha_mode, "opaque"),
        "cutoff": float(mat.get("alphaCutoff", 0.5)),
        "opacity": 1.0,
        "vertex_color": bool(ints.get("F_VERTEX_COLOR")),
        "glass": bool(ints.get("F_GLASS")),
        "tint": (1.0, 1.0, 1.0),
        "both_sides": not v or bool(mat.get("doubleSided")),
        "glow": None,
        "csb": (float(csb_raw[0]), float(csb_raw[1]), float(csb_raw[2])),
        "alpha_pow": float(floats.get("g_flAlphaAnglePower1", 0.0)),
        "self_illum_scale": float(floats.get("g_flSelfIllumScale1", 0.0)) if has_si else 0.0,
        "self_illum_fresnel": float(floats.get("g_flSelfIllumFresnelMaskExponent1", 0.0)) if has_si else 0.0,
        "self_illum_tint": (float(si_t[0]), float(si_t[1]), float(si_t[2])),
    }
    mask = str((v.get("TextureParams") or {}).get("g_tSelfIllumMask", ""))
    if has_si and float(floats.get("g_flSelfIllumAlbedoFactor1", 1.0)) < 0.5 and ("TextureSelfIllumMask1" in vecs or "default" in mask):
        level = float(floats.get("g_flSelfIllumScale1", 1.0)) * float((vecs.get("TextureSelfIllumMask1") or (1.0,))[0])
        glow = [max(0.0, float(c)) * level for c in si_t[:3]]
        if max(glow) > 0.05:
            out["glow"] = tuple(c / max(1.0, *glow) for c in glow)
    if out["blend"] == "blend":
        out["opacity"] = min(1.0, max(0.0, float(floats.get("g_flOpacityScale1", 1.0))))
        if ints.get("F_ADDITIVE_BLEND"):
            out["blend"] = "add"
    tm = vecs.get("TextureTintMask1")
    masked_off = bool(ints.get("F_TINT_MASK")) or (
        bool(ints.get("g_bMaskColorTint1")) and tm is not None and max(float(c) for c in tm[:3]) < 0.01
    )
    if not masked_off:
        out["tint"] = tuple(min(1.0, max(0.0, float(c))) for c in (vecs.get("g_vColorTint1") or (1, 1, 1))[:3])
    return out


def _glass_opacity(tex: tuple[int, int, bytes] | None) -> float:
    """Clear glass is nearly invisible; coloured glass/goo (Viscous) stays semi-translucent at centre."""
    if tex is None:
        return 0.3
    rgb = np.frombuffer(tex[2], np.uint8).reshape(-1, 4)[:, :3].mean(axis=0)
    chroma = float((rgb.max() - rgb.min()) / max(rgb.max(), 1.0))
    return float(min(0.68, 0.25 + 0.85 * chroma))


def load_glb_asset(vpk_path: str, glb_path: Path, use_cache: bool = True) -> LoadedAsset:
    cache_key = f"{vpk_path}::{glb_path}"
    if use_cache and cache_key in ASSET_CACHE:
        return ASSET_CACHE[cache_key]

    raw = glb_path.read_bytes()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67 or ver != 2:
        raise ValueError(f"Invalid GLB v2: {glb_path}")

    pos = 12
    gltf: dict[str, Any] = {}
    bin_data = b""
    while pos < length:
        clen, ctype = struct.unpack_from("<II", raw, pos)
        cdata = raw[pos + 8:pos + 8 + clen]
        if ctype == 0x4E4F534A:
            gltf = json.loads(cdata.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_data = cdata
        pos += 8 + clen

    nodes = gltf.get("nodes", [])
    n_nodes = len(nodes)
    parents = [-1] * n_nodes
    for pi, nd in enumerate(nodes):
        for ci in nd.get("children", []):
            parents[ci] = pi

    g_worlds: list[np.ndarray | None] = [None] * n_nodes

    def get_world(i: int) -> np.ndarray:
        if g_worlds[i] is not None:
            return g_worlds[i]  # type: ignore[return-value]
        loc = _trs_to_mat4(nodes[i])
        pa = parents[i]
        w = loc if pa < 0 else (get_world(pa) @ loc)
        g_worlds[i] = w
        return w

    for i in range(n_nodes):
        get_world(i)


    skins = gltf.get("skins", [])
    bones_list: list[BoneDef] = []
    node_to_bone: dict[int, int] = {}

    if skins:
        sk = skins[0]
        skin_joints = [int(j) for j in sk.get("joints", [])]
        joint_set = set(skin_joints)

        ordered_nodes: list[int] = []
        visited: set[int] = set()

        def visit_node(ni: int) -> None:
            if ni in visited or ni < 0:
                return
            pa = parents[ni]
            if pa >= 0 and pa in joint_set:
                visit_node(pa)
            visited.add(ni)
            ordered_nodes.append(ni)

        for ni in skin_joints:
            visit_node(ni)

        for bi, ni in enumerate(ordered_nodes):
            node_to_bone[ni] = bi
        def _unscaled_s2_rot(m4: np.ndarray) -> np.ndarray:
            rm = R_GLTF_TO_S2 @ m4[:3, :3]
            for c in range(3):
                n = float(np.linalg.norm(rm[:, c]))
                if n > 1e-8:
                    rm[:, c] /= n
            return rm


        turned = {ni for ni in ordered_nodes if parents[ni] not in node_to_bone and np.abs(g_worlds[ni][:3, :3] - np.eye(3)).max() < 1e-3}  # type: ignore[index]

        def _s2_rot(ni: int) -> np.ndarray:
            return np.eye(3) if ni in turned else _unscaled_s2_rot(g_worlds[ni])  # type: ignore[arg-type]

        for bi, ni in enumerate(ordered_nodes):
            pa_node = parents[ni]
            pa_bone = node_to_bone.get(pa_node, -1)
            w_pos_s2 = (M_GLTF_TO_S2 @ g_worlds[ni])[:3, 3]  # type: ignore[operator]
            w_rot_s2 = _s2_rot(ni)
            if pa_bone >= 0:
                w_pa_pos_s2 = (M_GLTF_TO_S2 @ g_worlds[pa_node])[:3, 3]  # type: ignore[operator]
                w_pa_rot_s2 = _s2_rot(pa_node)
                lp_arr = w_pa_rot_s2.T @ (w_pos_s2 - w_pa_pos_s2)
                lp = [float(lp_arr[0]), float(lp_arr[1]), float(lp_arr[2])]
                lq = rig_engine.mat3_to_quat(w_pa_rot_s2.T @ w_rot_s2)
            else:
                lp = [float(w_pos_s2[0]), float(w_pos_s2[1]), float(w_pos_s2[2])]
                lq = rig_engine.mat3_to_quat(w_rot_s2)
            bname = nodes[ni].get("name") or f"bone_{bi}"
            bones_list.append(BoneDef(bi, bname, pa_bone, lp, lq))
    else:

        bones_list.append(BoneDef(0, "root", -1, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]))

    skeleton = RigSkeleton(bones_list)
    skeleton.turned = {bones_list[node_to_bone[ni]].name for ni in turned} if skins else set()


    mat_cache: list[tuple[tuple[int, int, bytes] | None, tuple[float, float, float, float], str, str]] = []
    surfaces: list[dict[str, Any]] = []
    mats = gltf.get("materials", [])
    with ThreadPoolExecutor(4) as pool:
        decoded = list(pool.map(lambda m: _decode_texture(gltf, bin_data, m, glb_path.parent), mats))
    for m, (tex_rgba, bcf, amode) in zip(mats, decoded):
        s = _surface(m, amode)
        if s["glass"]:
            if s["blend"] == "opaque":
                s["blend"], s["opacity"] = "blend", _glass_opacity(tex_rgba)
            chroma = 0.0
            if tex_rgba is not None:
                rgb = np.frombuffer(tex_rgba[2], np.uint8).reshape(-1, 4)[:, :3].mean(axis=0)
                chroma = float((rgb.max() - rgb.min()) / max(rgb.max(), 1.0))
            if chroma > 0.15:
                s["shader_surface"] = {
                    "glass_mode": 1,
                    "rough": 0.14,
                    "metal": 0.0,
                    "csb": s["csb"],
                    "si_scale": s["self_illum_scale"],
                    "si_fresnel": s["self_illum_fresnel"],
                    "si_tint": s["self_illum_tint"],
                }
            else:
                s["shader_surface"] = {
                    "glass_mode": 2,
                    "rough": 0.07,
                    "metal": 0.0,
                    "alpha_pow": 2.4,
                    "si_tint": (0.92, 0.96, 1.0),
                }
        elif s["blend"] == "blend" and s["alpha_pow"] < -1.5:
            s["shader_surface"] = {
                "glass_mode": 2,
                "rough": 0.08,
                "metal": 0.0,
                "alpha_pow": abs(s["alpha_pow"]),
                "si_tint": (0.78, 1.0, 0.82),
            }
        surfaces.append(s)
        mat_cache.append((tex_rgba, tuple(a * b for a, b in zip(bcf, (*s["tint"], 1.0))), amode, str(m.get("name", ""))))  # type: ignore[arg-type]
    hidden_file = glb_path.with_suffix(".hidden.json")
    try:
        hidden = set(json.loads(hidden_file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        hidden = set()

    skin_joint_maps: list[np.ndarray] = []
    for sk in skins:
        jmap = np.array([node_to_bone.get(int(nj), 0) for nj in sk.get("joints", [])], dtype=np.int32)
        skin_joint_maps.append(jmap)

    primitives: list[AssetPrimitive] = []
    meshes = gltf.get("meshes", [])
    for ni, nd in enumerate(nodes):
        if "mesh" not in nd:
            continue
        mesh = meshes[int(nd["mesh"])]
        mesh_name = str(mesh.get("name", f"mesh_{ni}"))
        skin_idx = nd.get("skin")
        jmap = skin_joint_maps[int(skin_idx)] if skin_idx is not None and int(skin_idx) < len(skin_joint_maps) else None
        mesh_w = M_GLTF_TO_S2 @ g_worlds[ni]  # type: ignore[operator]
        rot_w = R_GLTF_TO_S2 @ (g_worlds[ni][:3, :3] / max(float(np.cbrt(abs(np.linalg.det(g_worlds[ni][:3, :3])))), 1e-6))  # type: ignore[index]

        for pi, prim in enumerate(mesh.get("primitives", [])):
            attrs = prim["attributes"]
            v_raw = _read_accessor(gltf, bin_data, attrs["POSITION"]).astype(np.float64)
            v_rest = (v_raw @ mesh_w[:3, :3].T) + mesh_w[:3, 3]
            if "NORMAL" in attrs:
                n_raw = _read_accessor(gltf, bin_data, attrs["NORMAL"]).astype(np.float64)
                n_rest = n_raw @ rot_w.T
                nl = np.maximum(np.linalg.norm(n_rest, axis=1, keepdims=True), 1e-8)
                n_rest = n_rest / nl
            else:
                n_rest = np.tile([0.0, 0.0, 1.0], (len(v_rest), 1))

            uvs = _read_accessor(gltf, bin_data, attrs["TEXCOORD_0"]).astype(np.float32) if "TEXCOORD_0" in attrs else None
            if "indices" in prim:
                indices = _read_accessor(gltf, bin_data, prim["indices"]).astype(np.uint32)
            else:
                indices = np.arange(len(v_rest), dtype=np.uint32)

            if jmap is not None and "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                j0 = jmap[_read_accessor(gltf, bin_data, attrs["JOINTS_0"]).astype(np.int32)]
                w0 = _read_accessor(gltf, bin_data, attrs["WEIGHTS_0"]).astype(np.float32)
                if "JOINTS_1" in attrs and "WEIGHTS_1" in attrs:
                    j1 = jmap[_read_accessor(gltf, bin_data, attrs["JOINTS_1"]).astype(np.int32)]
                    w1 = _read_accessor(gltf, bin_data, attrs["WEIGHTS_1"]).astype(np.float32)
                    j_all = np.concatenate([j0, j1], axis=1)
                    w_all = np.concatenate([w0, w1], axis=1)
                else:
                    j_all, w_all = j0, w0
                w_sum = np.maximum(np.sum(w_all, axis=1, keepdims=True), 1e-6)
                w_all = (w_all / w_sum).astype(np.float32)
            else:
                j_all = np.zeros((len(v_rest), 1), dtype=np.int32)
                w_all = np.ones((len(v_rest), 1), dtype=np.float32)

            mat_idx = prim.get("material")
            if mat_idx is not None and int(mat_idx) < len(mat_cache):
                tex_rgba, bcf, amode, mat_name = mat_cache[int(mat_idx)]
                look = surfaces[int(mat_idx)]
            else:
                look = _surface({}, "OPAQUE")
                tex_rgba, bcf, amode, mat_name = None, (0.8, 0.8, 0.8, 1.0), "OPAQUE", "default"

            vcolors = None
            if look["vertex_color"] and "COLOR_0" in attrs:
                c = _read_accessor(gltf, bin_data, attrs["COLOR_0"]).astype(np.float32)[:, :3]
                vcolors = np.full((len(c), 4), round(255 * look["opacity"]), np.uint8)
                vcolors[:, :3] = np.clip(c * np.array(bcf[:3], np.float32) * 255 + 0.5, 0, 255)

            sub_key = f"{mesh_name} ({mat_name})" if mat_name else f"{mesh_name}_{pi}"
            lname = f"{mesh_name} {mat_name}".lower().replace("bookworm", "")
            is_def_prop = any(k in lname for k in ("gun", "book", "weapon", "holster", "fx", "glow", "particle"))

            is_outline = (mesh_name.lower().endswith("outline") or "outline" in mat_name.lower()) and look["blend"] == "opaque" and not look["both_sides"]
            prim_surface = {"glass_mode": 3, "si_scale": 1.15} if is_outline else look.get("shader_surface")

            primitives.append(
                AssetPrimitive(
                    submesh_key=sub_key,
                    mesh_name=mesh_name,
                    material_name=mat_name,
                    v_rest=np.ascontiguousarray(v_rest, dtype=np.float32),
                    n_rest=np.ascontiguousarray(n_rest, dtype=np.float32),
                    uvs=np.ascontiguousarray(uvs, dtype=np.float32) if uvs is not None else None,
                    indices=np.ascontiguousarray(indices, dtype=np.uint32),
                    joint_indices=np.ascontiguousarray(j_all, dtype=np.int32),
                    joint_weights=np.ascontiguousarray(w_all, dtype=np.float32),
                    base_color=bcf,
                    texture_rgba=tex_rgba,
                    alpha_mode=amode,
                    is_default_prop=is_def_prop,
                    shown=mesh_name.split(".", 1)[-1] not in hidden,
                    blend=look["blend"],
                    opacity=look["opacity"],
                    cutoff=look["cutoff"],
                    both_sides=look["both_sides"],
                    glow=look["glow"],
                    vcolors=vcolors,
                    surface=prim_surface,
                )
            )


    clips: dict[str, GltfClip] = {}
    for anim in gltf.get("animations", []):
        aname = str(anim.get("name", f"anim_{len(clips)}"))
        samplers = anim.get("samplers", [])
        channels_out: list[GltfChannel] = []
        max_t = 0.0
        for ch in anim.get("channels", []):
            tgt = ch.get("target", {})
            ni = tgt.get("node")
            path = tgt.get("path")
            if ni is None or path not in ("translation", "rotation"):
                continue
            bname = nodes[int(ni)].get("name", "")
            if bname not in skeleton.by_name:
                continue
            smp = samplers[int(ch["sampler"])]
            times = _read_accessor(gltf, bin_data, smp["input"]).astype(np.float32)
            vals = _read_accessor(gltf, bin_data, smp["output"]).astype(np.float32)
            if len(times):
                max_t = max(max_t, float(times[-1]))
            channels_out.append(GltfChannel(bname, path, times, vals))
        clips[aname] = GltfClip(aname, max(0.05, max_t), channels_out)

    asset = LoadedAsset(vpk_path=vpk_path, skeleton=skeleton, primitives=primitives, clips=clips)
    from tools import dynamo_universe
    dynamo_universe.apply_to_asset_lazy(asset)
    if use_cache:
        ASSET_CACHE[cache_key] = asset
    return asset


def build_detached_submesh_asset(
    parent_asset: LoadedAsset,
    submesh_key: str,
) -> tuple[LoadedAsset, list[float]]:
    """Extract a submesh into a standalone static LoadedAsset centered at its bounding box center."""
    chosen = [p for p in parent_asset.primitives if p.submesh_key == submesh_key]
    if not chosen:
        raise ValueError(f"Submesh '{submesh_key}' not found in {parent_asset.vpk_path}")

    all_v = np.concatenate([p.v_rest for p in chosen], axis=0)
    center = ((all_v.min(axis=0) + all_v.max(axis=0)) * 0.5).astype(np.float32)

    new_prims: list[AssetPrimitive] = []
    for p in chosen:
        v_centered = np.ascontiguousarray(p.v_rest - center[None, :], dtype=np.float32)
        j0 = np.zeros((len(v_centered), 1), dtype=np.int32)
        w0 = np.ones((len(v_centered), 1), dtype=np.float32)
        new_prims.append(
            AssetPrimitive(
                submesh_key=p.submesh_key,
                mesh_name=p.mesh_name,
                material_name=p.material_name,
                v_rest=v_centered,
                n_rest=p.n_rest.copy(),
                uvs=p.uvs.copy() if p.uvs is not None else None,
                indices=p.indices.copy(),
                joint_indices=j0,
                joint_weights=w0,
                base_color=p.base_color,
                texture_rgba=p.texture_rgba,
                alpha_mode=p.alpha_mode,
                is_default_prop=False,
                blend=p.blend,
                opacity=p.opacity,
                cutoff=p.cutoff,
                both_sides=p.both_sides,
                glow=p.glow,
                vcolors=p.vcolors,
                surface=p.surface,
            )
        )

    skel = RigSkeleton([BoneDef(0, "root", -1, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0])])
    detached = LoadedAsset(
        vpk_path=f"{parent_asset.vpk_path}#{submesh_key}",
        skeleton=skel,
        primitives=new_prims,
    )
    return detached, [float(center[0]), float(center[1]), float(center[2])]


def bake_gltf_clip_to_tracks(asset: LoadedAsset, clip_name: str, fps: int = 30) -> tuple[float, dict[str, Any]]:
    """Turn a built-in game clip into editable keys that match every frame of the original."""
    clip = asset.clips.get(clip_name)
    if not clip:
        return 2.0, rig_engine.empty_tracks()
    last = max(2, int(round(clip.duration * fps)))

    frames = [asset.sample_clip_local_frame(clip_name, min(f / fps, clip.duration - 1e-4)) for f in range(last + 1)]
    names = [n for n in asset.skeleton.animatable_bones if not n.startswith(("weapon", "book", "flip_"))]
    return round(last / fps, 4), rig_engine.bake_raw_frames_to_tracks(asset.skeleton.bone_dicts, frames, names)
