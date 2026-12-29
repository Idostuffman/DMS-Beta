"""Shared 3D rig, quaternion/FK math, track evaluation, pose stamps, and undo engine."""

from __future__ import annotations

import bisect
import copy
import json
import math
from pathlib import Path

from tools import places
from typing import Any

import numpy as np

try:
    from tools import anim_core
except ImportError:
    import anim_core

PROJECT_ROOT = places.HOME
SKEL_JSON = places.SKELETON

BONE_GROUPS: list[tuple[str, list[str]]] = [
    ("Core", ["pelvis", "spine_0", "spine_1", "spine_2", "spine_3", "neck_0", "head", "jaw"]),
    ("Left Arm", ["clavicle_L", "arm_upper_L", "arm_lower_L", "hand_L"]),
    ("Right Arm", ["clavicle_R", "arm_upper_R", "arm_lower_R", "hand_R"]),
    ("Left Leg", ["leg_upper_L", "leg_lower_L", "ankle_L", "ball_L"]),
    ("Right Leg", ["leg_upper_R", "leg_lower_R", "ankle_R", "ball_R"]),
    (
        "Left Fingers",
        [
            "finger_thumb_0_L", "finger_thumb_1_L", "finger_thumb_2_L",
            "finger_index_0_L", "finger_index_1_L", "finger_index_2_L",
            "finger_middle_0_L", "finger_middle_1_L", "finger_middle_2_L",
            "finger_ring_0_L", "finger_ring_1_L", "finger_ring_2_L",
            "finger_pinky_0_L", "finger_pinky_1_L", "finger_pinky_2_L",
        ],
    ),
    (
        "Right Fingers",
        [
            "finger_thumb_0_R", "finger_thumb_1_R", "finger_thumb_2_R",
            "finger_index_0_R", "finger_index_1_R", "finger_index_2_R",
            "finger_middle_0_R", "finger_middle_1_R", "finger_middle_2_R",
            "finger_ring_0_R", "finger_ring_1_R", "finger_ring_2_R",
            "finger_pinky_0_R", "finger_pinky_1_R", "finger_pinky_2_R",
        ],
    ),
]

ANIMATABLE_BONES: list[str] = [b for _, grp in BONE_GROUPS for b in grp]
PRIMARY_BONES: list[str] = [b for gname, grp in BONE_GROUPS if "Fingers" not in gname for b in grp]

MIRROR_MAP: dict[str, str] = {}
for _b in ANIMATABLE_BONES:
    if _b.endswith("_L"):
        MIRROR_MAP[_b] = _b[:-2] + "_R"
    elif _b.endswith("_R"):
        MIRROR_MAP[_b] = _b[:-2] + "_L"
    else:
        MIRROR_MAP[_b] = _b


def load_abrams_skeleton() -> list[dict[str, Any]]:
    if not SKEL_JSON.exists():
        import extract_abrams_skel
        extract_abrams_skel.main()
    data = json.loads(SKEL_JSON.read_text(encoding="utf-8"))
    return data["bones"]


def keep_abrams_skeleton(bones: list[dict[str, Any]]) -> None:
    """After a game update he may have other bones: from now on `load_abrams_skeleton` gives these."""
    if bones != load_abrams_skeleton():
        SKEL_JSON.write_text(json.dumps({"bones": bones}, indent=2), encoding="utf-8")


def q_norm(q: list[float] | np.ndarray) -> list[float]:
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    l = math.sqrt(x * x + y * y + z * z + w * w)
    if l < 1e-8:
        return [0.0, 0.0, 0.0, 1.0]
    return [x / l, y / l, z / l, w / l]


def q_conj(q: list[float] | np.ndarray) -> list[float]:
    return [-float(q[0]), -float(q[1]), -float(q[2]), float(q[3])]


def q_mul(a: list[float] | np.ndarray, b: list[float] | np.ndarray) -> list[float]:
    ax, ay, az, aw = float(a[0]), float(a[1]), float(a[2]), float(a[3])
    bx, by, bz, bw = float(b[0]), float(b[1]), float(b[2]), float(b[3])
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


def q_rot_vec(q: list[float] | np.ndarray, v: list[float] | np.ndarray) -> list[float]:
    qx, qy, qz, qw = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return [
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    ]


def q_slerp(q0: list[float], q1: list[float], t: float) -> list[float]:
    q0n = q_norm(q0)
    q1n = q_norm(q1)
    dot = sum(a * b for a, b in zip(q0n, q1n))
    if dot < 0.0:
        q1n = [-c for c in q1n]
        dot = -dot
    if dot > 0.9995:
        res = [a * (1.0 - t) + b * t for a, b in zip(q0n, q1n)]
        return q_norm(res)
    dot = min(1.0, max(-1.0, dot))
    theta_0 = math.acos(dot)
    theta = theta_0 * t
    sin_theta = math.sin(theta)
    sin_theta_0 = math.sin(theta_0)
    s0 = math.cos(theta) - dot * sin_theta / sin_theta_0
    s1 = sin_theta / sin_theta_0
    return q_norm([a * s0 + b * s1 for a, b in zip(q0n, q1n)])


def euler_xyz_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    """Match generate_placeholder_taunts.q_euler: qz * qy * qx (extrinsic XYZ)."""
    rx = math.radians(rx_deg) * 0.5
    ry = math.radians(ry_deg) * 0.5
    rz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    qx = [sx, 0.0, 0.0, cx]
    qy = [0.0, sy, 0.0, cy]
    qz = [0.0, 0.0, sz, cz]
    return q_norm(q_mul(qz, q_mul(qy, qx)))


def quat_to_mat3(q: list[float] | np.ndarray) -> np.ndarray:
    x, y, z, w = q_norm(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array([
        [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)],
        [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
        [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)],
    ], dtype=np.float64)


def mat3_to_quat(m: np.ndarray) -> list[float]:
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2, 1] - m[1, 2]) / s
        y = (m[0, 2] - m[2, 0]) / s
        z = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        w = (m[2, 1] - m[1, 2]) / s
        x = 0.25 * s
        y = (m[0, 1] + m[1, 0]) / s
        z = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        w = (m[0, 2] - m[2, 0]) / s
        x = (m[0, 1] + m[1, 0]) / s
        y = 0.25 * s
        z = (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        w = (m[1, 0] - m[0, 1]) / s
        x = (m[0, 2] + m[2, 0]) / s
        y = (m[1, 2] + m[2, 1]) / s
        z = 0.25 * s
    return q_norm([float(x), float(y), float(z), float(w)])


def quat_to_euler_xyz(q: list[float] | np.ndarray) -> list[float]:
    """Analytical inverse of euler_xyz_to_quat (R = Rz(rz) @ Ry(ry) @ Rx(rx))."""
    m = quat_to_mat3(q)
    sy = max(-1.0, min(1.0, -float(m[2, 0])))
    ry = math.asin(sy)
    if abs(abs(sy) - 1.0) > 1e-6:
        rx = math.atan2(float(m[2, 1]), float(m[2, 2]))
        rz = math.atan2(float(m[1, 0]), float(m[0, 0]))
    else:
        rx = math.atan2(-float(m[1, 2]), float(m[1, 1]))
        rz = 0.0
    return [math.degrees(rx), math.degrees(ry), math.degrees(rz)]


def axis_angle_to_quat(axis: list[float] | np.ndarray, angle_rad: float) -> list[float]:
    ax = np.asarray(axis, dtype=np.float64)
    n = float(np.linalg.norm(ax))
    if n < 1e-8 or abs(angle_rad) < 1e-10:
        return [0.0, 0.0, 0.0, 1.0]
    ax = ax / n
    s = math.sin(angle_rad * 0.5)
    c = math.cos(angle_rad * 0.5)
    return [float(ax[0] * s), float(ax[1] * s), float(ax[2] * s), float(c)]


def pos_quat_to_mat4(pos: list[float] | np.ndarray, q: list[float] | np.ndarray) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[:3, :3] = quat_to_mat3(q).astype(np.float32)
    m[0, 3] = float(pos[0])
    m[1, 3] = float(pos[1])
    m[2, 3] = float(pos[2])
    return m


def compute_fk(
    bones: list[dict[str, Any]],
    pelvis_offset: list[float] | None = None,
    bone_deltas: dict[str, list[float]] | None = None,
    raw_local_frame: dict[str, tuple[list[float], list[float]]] | None = None,
    bone_offsets: dict[str, list[float]] | None = None,
    base: tuple[anim_core.BaseMotion, float] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[list[float], list[float]]]]:
    """Compute world positions (N,3), world quats (N,4), world mat4 (N,4,4), and local transforms."""
    n = len(bones)
    if n == 0:
        return np.zeros((0, 3), np.float32), np.zeros((0, 4), np.float32), np.zeros((0, 4, 4), np.float32), []
    rig = anim_core.rig_for(bones)
    lp, lq = rig.pos.copy(), rig.rot.copy()
    if pelvis_offset is not None and "pelvis" in rig.idx:
        lp[rig.idx["pelvis"]] += np.asarray(pelvis_offset, dtype=np.float64)
    for bn, off in (bone_offsets or {}).items():
        if bn in rig.idx:
            lp[rig.idx[bn]] += np.asarray(off, dtype=np.float64)
    hits = [(rig.idx[bn], d) for bn, d in (bone_deltas or {}).items() if bn in rig.idx]
    if hits:
        ii = np.array([h[0] for h in hits])
        lq[ii] = anim_core.qmul(rig.rot[ii], anim_core.euler_to_q(np.array([h[1] for h in hits], dtype=np.float64)))
    if base is not None:
        lp, lq = base[0].merge(np.float64(base[1]), lp, lq)
    if raw_local_frame is not None:
        for bn, (p, q) in raw_local_frame.items():
            i = rig.idx.get(bn)
            if i is not None:
                lp[i], lq[i] = p, q
        lq = anim_core.qnorm(lq)
    wp, wq = rig.fk(lp, lq)
    m = np.zeros((n, 4, 4), dtype=np.float32)
    m[:, :3, :3] = anim_core.qto_mat(wq)
    m[:, :3, 3] = wp
    m[:, 3, 3] = 1.0
    return wp.astype(np.float32), wq.astype(np.float32), m, list(zip(lp.tolist(), lq.tolist()))


def mirror_pose(
    bones: list[dict[str, Any]],
    pelvis_offset: list[float],
    bone_deltas: dict[str, list[float]],
    mode: str = "swap",
) -> tuple[list[float], dict[str, list[float]]]:
    """Mirror pose across XZ plane (Y -> -Y). mode in {'swap', 'l_to_r', 'r_to_l'}."""
    _, w_rot_cur, _, _ = compute_fk(bones, pelvis_offset, bone_deltas)
    _, w_rot_rest, _, _ = compute_fk(bones)
    b_idx = {b["name"]: b["index"] for b in bones}
    s_y = np.diag([1.0, -1.0, 1.0])

    new_pelvis = [float(pelvis_offset[0]), -float(pelvis_offset[1]), float(pelvis_offset[2])]
    new_deltas = {k: list(v) for k, v in bone_deltas.items()}

    for bn in ANIMATABLE_BONES:
        if bn not in b_idx or bn not in MIRROR_MAP:
            continue
        src_name = MIRROR_MAP[bn]
        if src_name not in b_idx:
            continue
        if mode == "l_to_r" and not bn.endswith("_R"):
            continue
        if mode == "r_to_l" and not bn.endswith("_L"):
            continue

        si = b_idx[src_name]
        ti = b_idx[bn]
        t_bone = bones[ti]
        pa = t_bone["parent"]


        m_src_w = quat_to_mat3(w_rot_cur[si])
        m_mir_w = s_y @ m_src_w @ s_y


        m_src_rest_w = quat_to_mat3(w_rot_rest[si])
        m_delta_w = m_src_w @ m_src_rest_w.T
        m_mir_delta_w = s_y @ m_delta_w @ s_y


        m_tgt_rest_w = quat_to_mat3(w_rot_rest[ti])
        m_tgt_des_w = m_mir_delta_w @ m_tgt_rest_w
        if pa >= 0:

            m_pa_src_w = quat_to_mat3(w_rot_cur[b_idx[MIRROR_MAP.get(bones[pa]["name"], bones[pa]["name"])]])
            m_pa_src_rest = quat_to_mat3(w_rot_rest[b_idx[MIRROR_MAP.get(bones[pa]["name"], bones[pa]["name"])]])
            m_pa_delta = s_y @ (m_pa_src_w @ m_pa_src_rest.T) @ s_y
            m_pa_tgt_w = m_pa_delta @ quat_to_mat3(w_rot_rest[pa])
            m_tgt_local = m_pa_tgt_w.T @ m_tgt_des_w
        else:
            m_tgt_local = m_tgt_des_w

        q_tgt_local = mat3_to_quat(m_tgt_local)
        q_local_delta = q_norm(q_mul(q_conj(t_bone["rot"]), q_tgt_local))
        euler = quat_to_euler_xyz(q_local_delta)
        if max(abs(c) for c in euler) < 1e-3:
            new_deltas.pop(bn, None)
        else:
            new_deltas[bn] = [round(c, 3) for c in euler]

    return [round(c, 3) for c in new_pelvis], new_deltas


def empty_tracks() -> dict[str, Any]:
    return {"pelvis_pos": [], "bones": {}}


def _key_frame(k: dict[str, Any]) -> float:
    return float(k["frame"])


def _closes(keys: list[dict[str, Any]], fld: str) -> bool:
    a, b = keys[0][fld], keys[-1][fld]
    if a == b:
        return True
    a, b = np.atleast_1d(np.asarray(a, dtype=np.float64)), np.atleast_1d(np.asarray(b, dtype=np.float64))
    return bool(anim_core.seam(*anim_core.euler_to_q(np.stack([a, b])), True) if fld == "r" else anim_core.seam(a, b))


def _window(keys: list[dict[str, Any]], frame_f: float, loop: float | None, fld: str = "") -> tuple[float, float, dict, dict, dict, dict, float, float]:
    """The four keys around frame_f (previous, left, right, next) with their frames."""
    n = len(keys)
    i = min(max(bisect.bisect_right(keys, frame_f, key=_key_frame) - 1, 0), n - 2)
    k0, k1 = keys[i], keys[i + 1]
    f0, f1 = float(k0["frame"]), float(k1["frame"])
    wraps = loop and n > 2 and (i == 0 or i == n - 2) and abs(float(keys[-1]["frame"]) - float(keys[0]["frame"]) - loop) < 0.51 and _closes(keys, fld)
    if i > 0:
        kp, fp = keys[i - 1], float(keys[i - 1]["frame"])
    elif wraps:
        kp, fp = keys[-2], float(keys[-2]["frame"]) - loop
    else:
        kp, fp = k0, f0
    if i + 2 < n:
        kn, fn = keys[i + 2], float(keys[i + 2]["frame"])
    elif wraps:
        kn, fn = keys[1], float(keys[1]["frame"]) + loop
    else:
        kn, fn = k1, f1
    return f0, f1, kp, k0, k1, kn, fp, fn


def _spline(frame_f: float, w: np.ndarray, v: np.ndarray, mode: str | list[tuple[str, str, str]]) -> np.ndarray:
    """Vectorised over tracks: w is (T,4) key frames [prev, left, right, next], v is (T,4,C) values; `mode` is one kind for all,"""
    h = np.maximum(w[:, 2] - w[:, 1], 1e-6)
    u = np.clip((frame_f - w[:, 1]) / h, 0.0, 1.0)[:, None]
    a, b = v[:, 1], v[:, 2]
    if not isinstance(mode, str):
        k = np.array(mode)
        hh, d = h[:, None], (b - a) / h[:, None]
        hp, hn = (w[:, 1] - w[:, 0])[:, None], (w[:, 3] - w[:, 2])[:, None]
        sp, sn = np.maximum(hp, 1e-6), np.maximum(hn, 1e-6)
        m0 = np.where(hp > 1e-6, anim_core.join_slope(d, (a - v[:, 0]) / sp, hh, sp, k[:, :1]), 0.0)
        m1 = np.where(hn > 1e-6, anim_core.join_slope(d, (v[:, 3] - b) / sn, hh, sn, k[:, 2:]), 0.0)
        return anim_core.segment(u, a, b, hh, m0, m1, k[:, 1:2])
    if mode == "step":
        return np.where(u >= 1.0, b, a)
    if mode == "linear":
        return a + (b - a) * u
    if mode == "ease":
        return a + (b - a) * (0.5 - 0.5 * np.cos(math.pi * u))
    h1 = h[:, None]
    d1 = (b - a) / h1

    def tangent(h0: np.ndarray, d0: np.ndarray, h2: np.ndarray, d2: np.ndarray, ok: np.ndarray) -> np.ndarray:
        same = (d0 * d2 > 0.0) & ok
        w0, w1 = 2.0 * h2 + h0, h2 + 2.0 * h0
        den = np.where(same, w0 * d2 + w1 * d0, 1.0)
        return np.where(same, (w0 + w1) * d0 * d2 / np.where(np.abs(den) < 1e-12, 1.0, den), 0.0)

    hp, hn = (w[:, 1] - w[:, 0])[:, None], (w[:, 3] - w[:, 2])[:, None]
    m0 = tangent(np.maximum(hp, 1e-6), (a - v[:, 0]) / np.maximum(hp, 1e-6), h1, d1, hp > 1e-6)
    m1 = tangent(h1, d1, np.maximum(hn, 1e-6), (v[:, 3] - b) / np.maximum(hn, 1e-6), hn > 1e-6)
    u2, u3 = u * u, u * u * u
    return (2 * u3 - 3 * u2 + 1) * a + (u3 - 2 * u2 + u) * h1 * m0 + (3 * u2 - 2 * u3) * b + (u3 - u2) * h1 * m1


def _kinds(mode: str, windows: list[tuple[dict, dict, dict]]) -> str | list[tuple[str, str, str]]:
    """What _spline needs to know about the keys (previous, left, right) of each track."""
    if not any(k.get("i") for w in windows for k in w):
        return mode
    return [tuple(k.get("i") or mode for k in w) for w in windows]


def eval_vec_keys(keys: list[dict[str, Any]] | None, fld: str, frame_f: float, mode: str = "smooth",
                  loop: float | None = None, default: list[float] | float | None = None) -> Any:
    """Evaluate one position / scale / weight track (keys sorted by frame)."""
    if not keys:
        return default
    scalar = not isinstance(keys[0][fld], (list, tuple))
    if len(keys) == 1 or frame_f <= float(keys[0]["frame"]):
        r = keys[0][fld]
    elif frame_f >= float(keys[-1]["frame"]):
        r = keys[-1][fld]
    else:
        f0, f1, kp, k0, k1, kn, fp, fn = _window(keys, frame_f, loop, fld)
        vals = np.array([k[fld] for k in (kp, k0, k1, kn)], dtype=np.float64).reshape(1, 4, -1)
        out = _spline(frame_f, np.array([[fp, f0, f1, fn]]), vals, _kinds(mode, [(kp, k0, keys[0] if k1 is keys[-1] else k1)]))[0]
        return float(out[0]) if scalar else out.tolist()
    return float(r) if scalar else [float(c) for c in r]


def eval_rot_tracks(tracks: dict[str, list[dict[str, Any]]], frame_f: float, mode: str = "smooth",
                    loop: float | None = None) -> dict[str, list[float]]:
    """Evaluate many rotation tracks at once -> Euler XYZ degrees."""
    out: dict[str, list[float]] = {}
    names: list[str] = []
    fr: list[list[float]] = []
    ev: list[list[list[float]]] = []
    around: list[tuple[dict, dict, dict]] = []
    for name, keys in tracks.items():
        if not keys:
            continue
        if len(keys) == 1 or frame_f <= float(keys[0]["frame"]):
            out[name] = [float(c) for c in keys[0]["r"]]
        elif frame_f >= float(keys[-1]["frame"]):
            out[name] = [float(c) for c in keys[-1]["r"]]
        else:
            f0, f1, kp, k0, k1, kn, fp, fn = _window(keys, frame_f, loop, "r")
            if frame_f == f0:
                out[name] = [float(c) for c in k0["r"]]
                continue
            names.append(name)
            fr.append([fp, f0, f1, fn])
            ev.append([kp["r"], k0["r"], k1["r"], kn["r"]])
            around.append((kp, k0, keys[0] if k1 is keys[-1] else k1))
    if names:
        q = anim_core.euler_to_q(np.array(ev, dtype=np.float64))
        for j, ref in ((0, 1), (2, 1), (3, 2)):
            flip = np.sum(q[:, j] * q[:, ref], axis=-1, keepdims=True) < 0.0
            q[:, j] = np.where(flip, -q[:, j], q[:, j])
        e = anim_core.q_to_euler(_spline(frame_f, np.array(fr), q, _kinds(mode, around)))
        out.update(zip(names, e.tolist()))
    return out


def evaluate_tracks(
    tracks: dict[str, Any] | None,
    frame_f: float,
    interpolation: str = "smooth",
    loop: float | None = None,
) -> tuple[list[float], dict[str, list[float]]]:
    """Pelvis offset and per-bone Euler deltas. `loop` is the clip length in frames for seamless looping curves."""
    if not tracks:
        return [0.0, 0.0, 0.0], {}
    pelvis = eval_vec_keys(tracks.get("pelvis_pos"), "v", frame_f, interpolation, loop, [0.0, 0.0, 0.0])
    rots = eval_rot_tracks(tracks.get("bones") or {}, frame_f, interpolation, loop)
    return pelvis, {n: r for n, r in rots.items() if max(abs(c) for c in r) > 1e-4}


def set_bone_keyframe(tracks: dict[str, Any], bone_name: str, frame: int, rot_xyz: list[float]) -> None:
    bones_dict = tracks.setdefault("bones", {})
    lst = bones_dict.setdefault(bone_name, [])
    val = [round(float(c), 3) for c in rot_xyz]
    for k in lst:
        if int(k["frame"]) == int(frame):
            k["r"] = val
            return
    lst.append({"frame": int(frame), "r": val})
    lst.sort(key=lambda k: int(k["frame"]))


def set_pelvis_keyframe(tracks: dict[str, Any], frame: int, pos_xyz: list[float]) -> None:
    lst = tracks.setdefault("pelvis_pos", [])
    val = [round(float(c), 3) for c in pos_xyz]
    for k in lst:
        if int(k["frame"]) == int(frame):
            k["v"] = val
            return
    lst.append({"frame": int(frame), "v": val})
    lst.sort(key=lambda k: int(k["frame"]))


def delete_keyframe(tracks: dict[str, Any], track_key: str, frame: int) -> bool:
    if track_key == "pelvis_pos":
        lst = tracks.get("pelvis_pos") or []
        before = len(lst)
        tracks["pelvis_pos"] = [k for k in lst if int(k["frame"]) != int(frame)]
        return len(tracks["pelvis_pos"]) != before
    bones_dict = tracks.get("bones") or {}
    if track_key not in bones_dict:
        return False
    before = len(bones_dict[track_key])
    bones_dict[track_key] = [k for k in bones_dict[track_key] if int(k["frame"]) != int(frame)]
    if not bones_dict[track_key]:
        del bones_dict[track_key]
    return before != len(bones_dict.get(track_key, []))


def move_keyframe(tracks: dict[str, Any], track_key: str, old_frame: int, new_frame: int) -> bool:
    if old_frame == new_frame or new_frame < 0:
        return False
    if track_key == "pelvis_pos":
        lst = tracks.get("pelvis_pos") or []
        hit = next((k for k in lst if int(k["frame"]) == int(old_frame)), None)
        if not hit:
            return False
        tracks["pelvis_pos"] = [k for k in lst if int(k["frame"]) not in (int(old_frame), int(new_frame))]
        tracks["pelvis_pos"].append({"frame": int(new_frame), "v": hit["v"]})
        tracks["pelvis_pos"].sort(key=lambda k: int(k["frame"]))
        return True
    bones_dict = tracks.get("bones") or {}
    lst = bones_dict.get(track_key) or []
    hit = next((k for k in lst if int(k["frame"]) == int(old_frame)), None)
    if not hit:
        return False
    bones_dict[track_key] = [k for k in lst if int(k["frame"]) not in (int(old_frame), int(new_frame))]
    bones_dict[track_key].append({"frame": int(new_frame), "r": hit["r"]})
    bones_dict[track_key].sort(key=lambda k: int(k["frame"]))
    return True


def all_keyframe_frames(tracks: dict[str, Any] | None) -> list[int]:
    if not tracks:
        return []
    frames = {int(k["frame"]) for k in (tracks.get("pelvis_pos") or [])}
    for lst in (tracks.get("bones") or {}).values():
        for k in lst:
            frames.add(int(k["frame"]))
    return sorted(frames)


def pose_creator_to_tracks(taunt: dict[str, Any]) -> dict[str, Any]:
    fps = int(taunt.get("fps", 30))
    tr = empty_tracks()
    for kf in taunt.get("keyframes") or []:
        f = int(round(float(kf.get("t", 0.0)) * fps))
        set_pelvis_keyframe(tr, f, [0.0, 0.0, float(kf.get("pelvis_z", 0.0))])
        sp, sy = float(kf.get("spine_pitch", 0.0)), float(kf.get("spine_yaw", 0.0))
        set_bone_keyframe(tr, "spine_0", f, [0.0, sp * 0.35, sy * 0.35])
        set_bone_keyframe(tr, "spine_1", f, [0.0, sp * 0.35, sy * 0.35])
        set_bone_keyframe(tr, "spine_2", f, [0.0, sp * 0.30, sy * 0.30])
        set_bone_keyframe(tr, "head", f, [0.0, float(kf.get("head_pitch", 0.0)), float(kf.get("head_yaw", 0.0))])
        set_bone_keyframe(tr, "arm_upper_L", f, [0.0, -float(kf.get("arm_l_raise", 0.0)), float(kf.get("arm_l_swing", 0.0))])
        set_bone_keyframe(tr, "arm_upper_R", f, [0.0, -float(kf.get("arm_r_raise", 0.0)), -float(kf.get("arm_r_swing", 0.0))])
        lk, rk = float(kf.get("leg_l_kick", 0.0)), float(kf.get("leg_r_kick", 0.0))
        set_bone_keyframe(tr, "leg_upper_L", f, [0.0, -lk, 0.0])
        set_bone_keyframe(tr, "leg_lower_L", f, [0.0, max(0.0, lk * 0.5), 0.0])
        set_bone_keyframe(tr, "leg_upper_R", f, [0.0, -rk, 0.0])
        set_bone_keyframe(tr, "leg_lower_R", f, [0.0, max(0.0, rk * 0.5), 0.0])
        set_bone_keyframe(tr, "jaw", f, [0.0, float(kf.get("jaw", 0.0)), 0.0])
    return tr


def bake_raw_frames_to_tracks(
    bones: list[dict[str, Any]],
    raw_frames: list[dict[str, tuple[list[float], list[float]]]],
    names: list[str] | None = None,
    looping: bool = False,
) -> dict[str, Any]:
    """Fit editable keys to a baked clip (body, fingers, toes and jaw), accurate on every frame."""
    if not raw_frames:
        return empty_tracks()
    lp, lq = anim_core.frames_to_arrays(bones, raw_frames)
    return anim_core.local_to_tracks(bones, lp, lq, names or ANIMATABLE_BONES, loop=looping)


class UndoStack:
    """Holds whole-scene snapshots. Callers pass states they will not modify (SceneDocument.to_dict() copies)."""

    def __init__(self, max_size: int = 100) -> None:
        self.max_size = max_size
        self._undo: list[tuple[str, Any]] = []
        self._redo: list[tuple[str, Any]] = []

    def push(self, label: str, state: Any) -> None:
        self._undo.append((label, state))
        if len(self._undo) > self.max_size:
            self._undo.pop(0)
        self._redo.clear()

    def can_undo(self) -> bool:
        return len(self._undo) > 0

    def can_redo(self) -> bool:
        return len(self._redo) > 0

    def undo(self, current_state: Any) -> tuple[str, Any] | None:
        if not self._undo:
            return None
        label, prev = self._undo.pop()
        self._redo.append((label, current_state))
        return label, prev

    def redo(self, current_state: Any) -> tuple[str, Any] | None:
        if not self._redo:
            return None
        label, nxt = self._redo.pop()
        self._undo.append((label, current_state))
        return label, nxt
