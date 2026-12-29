"""Collision-free skirt, cloth, rope, and scarf positioning for preview and Blender exports."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import numpy as np

import cloth_sim
import dmx_mesh
from tools import anim_core

_SHAPE_CACHE: dict[str, list[dict[str, Any]]] = {}
_PROXY_SHAPE_CACHE: dict[str, list[dict[str, Any]]] = {}
_PROXY_CACHE: dict[str, list[dict[str, Any]]] = {}
_CLOTH_CHAIN_CACHE: dict[str, list[dict[str, Any]]] = {}
_CLOTH_BONE_RE = re.compile(r"^\$cloth_m(\d+)p(\d+)$")
_SKIRT_RE = re.compile(r"skirt|dress|apron|rope|pouch", re.I)
_CLOAK_BONE_RE = re.compile(r"^cloak", re.I)
_CLOAK_BODY_RE = re.compile(r"^(pelvis|spine_0|spine_1|spine_2|leg_upper|leg_lower)", re.I)
_CHAIN_BODY_RE = re.compile(r"^(pelvis|spine_\d|neck_\d|head|leg_upper|leg_lower|clavicle)", re.I)
_CHAIN_SKIP_BONE_RE = re.compile(r"weapon|gun|sword|book|prop|staff|wand|chain_|cuff", re.I)
_NECK_SCARF_RE = re.compile(r"scarf.*_0\b|scarf_0", re.I)
_SKIP_SHAPE_RE = re.compile(r"arm|hand|finger|thumb|wrist|elbow|weapon", re.I)
_PROXY_SKIP_SHAPE_RE = re.compile(r"arm|hand|finger|thumb|wrist|elbow|weapon|book|prop|holster|gun|sword|staff|wand|umbrella", re.I)
_LEG_SHAPE_RE = re.compile(r"^(leg_upper|leg_lower|pelvis)", re.I)
_CLOTH_FIT_RE = re.compile(r"^(leg_upper|leg_lower|ankle)", re.I)


def _rot_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Minimal 3x3 rotation matrix mapping unit vector `a` to unit vector `b`."""
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c > 1.0 - 1e-7:
        return np.eye(3, dtype=np.float64)
    if c < -1.0 + 1e-7:
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        axis = np.cross(a, ortho)
        axis /= max(1e-9, float(np.linalg.norm(axis)))
        K = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
        return np.eye(3) + 2.0 * (K @ K)
    K = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3, dtype=np.float64) + K + (K @ K) / (1.0 + c)


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / max(e1 - e0, 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _axis_angle_mat(vec: np.ndarray) -> np.ndarray:
    """Rodrigues 3x3 rotation matrix from an axis-angle vector."""
    ang = float(np.linalg.norm(vec))
    if ang < 1e-7:
        return np.eye(3, dtype=np.float64)
    ax = vec / ang
    x, y, z = float(ax[0]), float(ax[1]), float(ax[2])
    c, s = math.cos(ang), math.sin(ang)
    K = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + s * K + (1.0 - c) * (K @ K)


def _ortho3(M: np.ndarray) -> np.ndarray:
    """Fast vectorized Gram-Schmidt orthonormalization of `(..., 3, 3)` matrices."""
    c0 = M[..., :, 0]
    c0 = c0 / np.maximum(np.linalg.norm(c0, axis=-1, keepdims=True), 1e-9)
    c1 = M[..., :, 1] - (M[..., :, 1] * c0).sum(axis=-1, keepdims=True) * c0
    c1 = c1 / np.maximum(np.linalg.norm(c1, axis=-1, keepdims=True), 1e-9)
    c2 = np.cross(c0, c1)
    det_s = np.sign((c2 * M[..., :, 2]).sum(axis=-1, keepdims=True))
    c2 = c2 * np.where(det_s == 0, 1.0, det_s)
    return np.stack([c0, c1, c2], axis=-1)


def _mat_to_q(R: np.ndarray) -> np.ndarray:
    """Convert (..., 3, 3) rotation matrices to xyzw quaternions."""
    R = np.asarray(R, dtype=np.float64)
    single = R.ndim == 2
    if single:
        R = R[None, ...]
    n = len(R)
    q = np.zeros((n, 4), dtype=np.float64)
    tr = R[:, 0, 0] + R[:, 1, 1] + R[:, 2, 2]
    m0 = tr > 0.0
    if m0.any():
        s = np.sqrt(np.maximum(tr[m0] + 1.0, 1e-12)) * 2.0
        q[m0, 3] = 0.25 * s
        q[m0, 0] = (R[m0, 2, 1] - R[m0, 1, 2]) / s
        q[m0, 1] = (R[m0, 0, 2] - R[m0, 2, 0]) / s
        q[m0, 2] = (R[m0, 1, 0] - R[m0, 0, 1]) / s
    m1 = (~m0) & (R[:, 0, 0] > R[:, 1, 1]) & (R[:, 0, 0] > R[:, 2, 2])
    if m1.any():
        s = np.sqrt(np.maximum(1.0 + R[m1, 0, 0] - R[m1, 1, 1] - R[m1, 2, 2], 1e-12)) * 2.0
        q[m1, 3] = (R[m1, 2, 1] - R[m1, 1, 2]) / s
        q[m1, 0] = 0.25 * s
        q[m1, 1] = (R[m1, 0, 1] + R[m1, 1, 0]) / s
        q[m1, 2] = (R[m1, 0, 2] + R[m1, 2, 0]) / s
    m2 = (~m0) & (~m1) & (R[:, 1, 1] > R[:, 2, 2])
    if m2.any():
        s = np.sqrt(np.maximum(1.0 + R[m2, 1, 1] - R[m2, 0, 0] - R[m2, 2, 2], 1e-12)) * 2.0
        q[m2, 3] = (R[m2, 0, 2] - R[m2, 2, 0]) / s
        q[m2, 0] = (R[m2, 0, 1] + R[m2, 1, 0]) / s
        q[m2, 1] = 0.25 * s
        q[m2, 2] = (R[m2, 1, 2] + R[m2, 2, 1]) / s
    m3 = (~m0) & (~m1) & (~m2)
    if m3.any():
        s = np.sqrt(np.maximum(1.0 + R[m3, 2, 2] - R[m3, 0, 0] - R[m3, 1, 1], 1e-12)) * 2.0
        q[m3, 3] = (R[m3, 1, 0] - R[m3, 0, 1]) / s
        q[m3, 0] = (R[m3, 0, 2] + R[m3, 2, 0]) / s
        q[m3, 1] = (R[m3, 1, 2] + R[m3, 2, 1]) / s
        q[m3, 2] = 0.25 * s
    q = anim_core.qnorm(q)
    return q[0] if single else q


def _cap_leg_shape(s: dict[str, Any], bname: str) -> dict[str, Any]:
    cap = 3.5 if "lower" in bname.lower() else 5.5
    return {**s, "ra": min(float(s["ra"]), cap), "rb": min(float(s["rb"]), cap)}


def _authored_swallows_chains(asset: Any, authored: list[dict[str, Any]], names: list[str]) -> bool:
    """True when oversized authored leg capsules swallow hip-prop/skirt bones at rest."""
    skel = asset.skeleton
    chain_idx = [b.index for b in skel.bones if _SKIRT_RE.search(b.name) and "offset" not in b.name.lower()]
    if not chain_idx:
        return False
    leg_auth = [s for s in authored if _LEG_SHAPE_RE.match(names[s["bone"]])]
    if not leg_auth:
        return False
    rest = np.asarray(skel.rest_w_mat, dtype=np.float64)
    pts = rest[chain_idx, :3, 3]
    swallowed = np.zeros(len(pts), dtype=bool)
    for s in leg_auth:
        M = rest[s["bone"]]
        p0 = M[:3, :3] @ np.asarray(s["a"], dtype=np.float64) + M[:3, 3]
        p1 = M[:3, :3] @ np.asarray(s["b"], dtype=np.float64) + M[:3, 3]
        ab = p1 - p0
        t = np.clip(((pts - p0) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = float(s["ra"]) + t * (float(s["rb"]) - float(s["ra"]))
        pen = rad - np.linalg.norm(pts - (p0 + t[:, None] * ab), axis=1)
        swallowed |= pen > 0.5
    return float(swallowed.mean()) >= 0.5


def _authored_layer_shapes(vmdl_text: str, bone_names: list[str], layer_bit: int = 1) -> tuple[list[dict[str, Any]], set[str]]:
    """Parse authored `ClothShape*` blocks enabled on `layer_bit`, plus all authored base bone names."""
    at = {b.lower(): i for i, b in enumerate(bone_names)}
    out: list[dict[str, Any]] = []
    all_authored_bases: set[str] = set()
    for cls in ("ClothShapeCapsule", "ClothShapeSphere", "ClothShapeBox"):
        kind = cls.replace("ClothShape", "")
        for text in _iter_vmdl_blocks(vmdl_text, cls):
            name = re.search(r'\bparent_bone\s*=\s*"([^"]*)"', text)
            bone = at.get(name[1].lower()) if name else None
            if bone is None or re.search(r"\binverted_collision\s*=\s*true", text):
                continue
            all_authored_bases.add(bone_names[bone].split("_TWIST")[0])
            mask = 0
            for li in range(4):
                if not re.search(rf"\bcloth_collision_layer{li}\s*=\s*false", text):
                    mask |= (1 << li)
            if not (mask & layer_bit) or _PROXY_SKIP_SHAPE_RE.search(bone_names[bone]):
                continue

            def numbers(key: str, count: int) -> np.ndarray:
                f = re.search(rf"\b{key}\s*=\s*\[?([^\]\n]*)", text)
                got = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", f[1])] if f else []
                return np.array((got + [0.0] * count)[:count], dtype=np.float64)

            def add(a: np.ndarray, b: np.ndarray, ra: float, rb: float) -> None:
                if max(ra, rb) > 0:
                    out.append({"bone": bone, "a": tuple(map(float, a)), "b": tuple(map(float, b)), "ra": float(ra), "rb": float(rb)})

            if kind == "Capsule":
                add(numbers("point0", 3), numbers("point1", 3), float(numbers("radius0", 1)[0]), float(numbers("radius1", 1)[0]))
            elif kind == "Sphere":
                c, r = numbers("center", 3), float(numbers("radius", 1)[0])
                add(c, c, r, r)
            else:
                half, mid = np.abs(numbers("dimensions", 3)) / 2, numbers("origin", 3)
                p, y, r = np.radians(numbers("angles", 3))
                cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
                turn = np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
                                 [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
                                 [-sp, sr * cp, cr * cp]], dtype=np.float64)
                thin, broad, tall = np.argsort(half)
                count = int(np.clip(round(half[broad] / max(half[thin], 1e-6)), 1, 3))
                rr = max(half[thin], half[broad] / count)
                for s in np.linspace(-1, 1, count) * (half[broad] - rr) if count > 1 else [0.0]:
                    add(*(mid + turn[:, broad] * s + turn[:, tall] * e * max(half[tall] - rr, 0) for e in (-1, 1)), float(rr), float(rr))
    return out, all_authored_bases


def proxy_shapes(game: Any, model_path: str, asset: Any) -> list[dict[str, Any]]:
    """Layer-0 collision capsules for `$cloth_*` proxy simulation, with FE fallback only for unauthored legs."""
    if model_path and model_path in _PROXY_SHAPE_CACHE:
        return _PROXY_SHAPE_CACHE[model_path]
    names = [b.name for b in asset.skeleton.bones]
    out: list[dict[str, Any]] = []
    if game is not None and model_path:
        try:
            text = (game.decompile(model_path) / model_path.removesuffix("_c")).read_text("utf-8", errors="replace")
            shapes, all_auth = _authored_layer_shapes(text, names, layer_bit=1)
            import vrf_femodel
            fe = vrf_femodel.physics_shapes(text, names)
            for s in fe:
                base_n = names[s["bone"]].split("_TWIST")[0]
                if re.match(r"^(leg_upper|leg_lower)", base_n, re.I) and base_n not in all_auth:
                    shapes.append(s)
                    all_auth.add(base_n)
            out = shapes
        except (RuntimeError, OSError):
            out = []
    if not out:
        out = [s for s in cloth_sim.leg_shapes(asset) if not _PROXY_SKIP_SHAPE_RE.search(names[s["bone"]])]
    if game is not None and model_path:
        _PROXY_SHAPE_CACHE[model_path] = out
    return out


def body_shapes(game: Any, model_path: str, asset: Any) -> list[dict[str, Any]]:
    """Body collision capsules for a hero model (excluding arms/hands/weapons)."""
    if asset.skeleton._cloth is not None and game is not None and model_path:
        return proxy_shapes(game, model_path, asset)
    if model_path and model_path in _SHAPE_CACHE:
        return _SHAPE_CACHE[model_path]
    names = [b.name for b in asset.skeleton.bones]
    got: list[dict[str, Any]] = []
    if game is not None and model_path:
        try:
            text = (game.decompile(model_path) / model_path.removesuffix("_c")).read_text("utf-8", errors="replace")
            authored = cloth_sim.shapes_of(text, names)
            import vrf_femodel
            fe = vrf_femodel.physics_shapes(text, names)
            if not authored:
                got = list(fe)
            elif asset.skeleton._cloth is None and fe and _authored_swallows_chains(asset, authored, names):
                fe_legs = [s for s in fe if _LEG_SHAPE_RE.match(names[s["bone"]])]
                got = [s for s in authored if not _LEG_SHAPE_RE.match(names[s["bone"]])] + fe_legs
            else:
                got = list(authored)
                covered = {names[s["bone"]].split("_TWIST")[0] for s in got}
                for s in fe:
                    base_n = names[s["bone"]].split("_TWIST")[0]
                    if _LEG_SHAPE_RE.match(base_n) and base_n not in covered:
                        got.append(s)
                        covered.add(base_n)
                for s in cloth_sim.leg_shapes(asset):
                    base_n = names[s["bone"]].split("_TWIST")[0]
                    if _LEG_SHAPE_RE.match(base_n) and base_n not in covered:
                        got.append(_cap_leg_shape(s, base_n))
                        covered.add(base_n)
        except (RuntimeError, OSError):
            got = []
    if not got:
        got = [_cap_leg_shape(s, names[s["bone"]]) for s in cloth_sim.leg_shapes(asset)]
    out = [s for s in got if not _SKIP_SHAPE_RE.search(names[s["bone"]])]
    if game is not None and model_path:
        _SHAPE_CACHE[model_path] = out
    return out


def _iter_vmdl_blocks(text: str, class_name: str) -> list[str]:
    """Return balanced `{ ... }` blocks whose `_class` equals `class_name`."""
    out: list[str] = []
    pat = re.compile(rf'_class\s*=\s*"{re.escape(class_name)}"')
    for m in pat.finditer(text):
        i, depth = m.start(), 0
        while i >= 0:
            if text[i] == "}":
                depth += 1
            elif text[i] == "{":
                if depth == 0:
                    break
                depth -= 1
            i -= 1
        if i < 0:
            continue
        start, depth, j = i, 0, i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    out.append(text[start:j + 1])
                    break
            j += 1
    return out


def _balanced_slice(text: str, open_idx: int, open_ch: str, close_ch: str) -> str:
    """Return substring from `open_idx` through its matching `close_ch`."""
    depth = 0
    for j in range(open_idx, len(text)):
        ch = text[j]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[open_idx:j + 1]
    return ""


def parse_cloth_chains(vmdl_text: str, bone_names: list[str]) -> list[dict[str, Any]]:
    """Parse `_class = "ClothChain"` joint lists from decompiled `.vmdl` text."""
    by_low = {b.lower(): i for i, b in enumerate(bone_names)}
    out: list[dict[str, Any]] = []
    for blk in _iter_vmdl_blocks(vmdl_text, "ClothChain"):
        nm = re.search(r'\bname\s*=\s*"([^"]*)"', blk)
        jm = re.search(r'\bjoints\s*=\s*\[', blk)
        if not jm:
            continue
        arr_txt = _balanced_slice(blk, jm.end() - 1, "[", "]")
        if not arr_txt:
            continue
        joints: list[dict[str, Any]] = []
        i = 0
        while i < len(arr_txt):
            if arr_txt[i] == "{":
                jblk = _balanced_slice(arr_txt, i, "{", "}")
                if not jblk:
                    break
                i += len(jblk)
                jn_m = re.search(r'\bjoint_name\s*=\s*"([^"]+)"', jblk)
                if not jn_m:
                    continue
                bi = by_low.get(jn_m.group(1).lower())
                if bi is None:
                    continue
                jp_m = re.search(r'\bjoint_parent\s*=\s*"([^"]+)"', jblk)
                pi = by_low.get(jp_m.group(1).lower(), -1) if jp_m else -1
                sim_m = re.search(r'\bsimulate\s*=\s*(true|false)', jblk)
                rad_m = re.search(r'\bcollision_radius\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)', jblk)
                str_m = re.search(r'\bstray_radius\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)', jblk)
                gol_m = re.search(r'\bgoal_strength\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)', jblk)
                ext_m = re.search(r'\bextrude_radius\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)', jblk)
                joints.append({
                    "bone": bi,
                    "parent": pi,
                    "simulate": (sim_m.group(1) == "true") if sim_m else True,
                    "radius": float(rad_m.group(1)) if rad_m else 1.0,
                    "stray": float(str_m.group(1)) if str_m else 0.0,
                    "goal": float(gol_m.group(1)) if gol_m else 0.5,
                    "extrude": float(ext_m.group(1)) if ext_m else 0.0,
                })
            else:
                i += 1
        if any(j["simulate"] for j in joints):
            out.append({"name": nm.group(1) if nm else "", "joints": joints})
    return out


def cloth_chains(game: Any, model_path: str, asset: Any) -> list[dict[str, Any]]:
    """Load and cache `.vmdl` `ClothChain` definitions for `model_path`."""
    if model_path and model_path in _CLOTH_CHAIN_CACHE:
        return _CLOTH_CHAIN_CACHE[model_path]
    if game is None or not model_path:
        return []
    names = [b.name for b in asset.skeleton.bones]
    try:
        text = (game.decompile(model_path) / model_path.removesuffix("_c")).read_text("utf-8", errors="replace")
        chains = parse_cloth_chains(text, names)
    except (RuntimeError, OSError):
        chains = []
    if model_path:
        _CLOTH_CHAIN_CACHE[model_path] = chains
    return chains


def _dmx_attr(el: Any, key: str, default: Any = None) -> Any:
    return el.attrs[key][1] if (el is not None and key in el.attrs) else default


def _parse_dmx_proxy(dmx_path: Path, bone_by_lower: dict[str, int]) -> dict[str, Any] | None:
    """Parse a binary DMX `ClothProxyMeshFile` into vertex/face/driver/cloth arrays."""
    elems = dmx_mesh.read(dmx_path)
    if not elems:
        return None
    model = _dmx_attr(elems[0], "model")
    jnames = [j.name for j in (_dmx_attr(model, "jointList", []) or [])]
    mesh = next((e for e in elems if e.kind == "DmeMesh"), None)
    if mesh is None:
        return None
    vd = _dmx_attr(mesh, "bindState") or _dmx_attr(mesh, "currentState")
    raw_pos = _dmx_attr(vd, "position$0")
    if raw_pos is None:
        return None
    pos = np.asarray(raw_pos, dtype=np.float64).reshape(-1, 3)
    v_cnt = len(pos)
    if not v_cnt:
        return None

    jc = int(_dmx_attr(vd, "jointCount", 4))
    raw_bi = _dmx_attr(vd, "blendindices$0")
    raw_bw = _dmx_attr(vd, "blendweights$0")
    if raw_bi is not None and raw_bw is not None and jc > 0 and jnames:
        bi = np.asarray(raw_bi, dtype=np.intp).reshape(v_cnt, jc)
        bw = np.asarray(raw_bw, dtype=np.float64).reshape(v_cnt, jc)
        jmap = np.array([bone_by_lower.get(n.lower(), 0) for n in jnames], dtype=np.intp)
        joints = jmap[np.clip(bi, 0, max(0, len(jmap) - 1))]
        wsum = bw.sum(axis=1, keepdims=True)
        fallback_w = np.zeros((1, jc), dtype=np.float64)
        fallback_w[0, 0] = 1.0
        weights = np.where(wsum > 1e-6, bw / np.maximum(wsum, 1e-6), fallback_w)
    else:
        joints = np.zeros((v_cnt, 1), dtype=np.intp)
        weights = np.ones((v_cnt, 1), dtype=np.float64)

    pmap = _dmx_attr(vd, "position$0Indices")
    faces: list[list[int]] = []
    for fs in _dmx_attr(mesh, "faceSets", []) or []:
        raw_faces = _dmx_attr(fs, "faces")
        if raw_faces is None:
            continue
        cur: list[int] = []
        for idx in np.asarray(raw_faces, dtype=np.int64).tolist():
            if idx < 0:
                if len(cur) >= 3:
                    if pmap is not None:
                        cur = [int(pmap[c]) for c in cur]
                    if len(cur) == 3:
                        faces.append([cur[0], cur[1], cur[2], -1])
                    elif len(cur) == 4:
                        faces.append(cur)
                    else:
                        for k in range(1, len(cur) - 1):
                            faces.append([cur[0], cur[k], cur[k + 1], -1])
                cur = []
            else:
                cur.append(idx)
    faces_arr = np.array(faces, dtype=np.intp) if faces else np.zeros((0, 4), dtype=np.intp)

    en = np.asarray(_dmx_attr(vd, "cloth_enable$0", np.ones(v_cnt)), dtype=np.float64)
    hold = 1.0 - np.clip(en, 0.0, 1.0)
    gs = _dmx_attr(vd, "cloth_goal_strength_v2$0")
    if gs is None:
        gs = _dmx_attr(vd, "cloth_goal_strength$0")
    raw_goal = np.clip(np.asarray(gs, dtype=np.float64) if gs is not None else np.full(v_cnt, 0.30, dtype=np.float64), 0.0, 1.0)

    goal = np.where(hold < 0.5, np.minimum(raw_goal, 0.92), 1.0)
    cr = _dmx_attr(vd, "cloth_collision_radius$0")
    raw_radius = np.asarray(cr, dtype=np.float64) if cr is not None else np.full(v_cnt, 0.5, dtype=np.float64)
    radius = np.maximum(raw_radius, 0.35)
    sr = _dmx_attr(vd, "cloth_stray_radius$0")
    stray = None
    if sr is not None:
        sr_arr = np.asarray(sr, dtype=np.float64)
        if (sr_arr > 0).any():

            stray = np.where(sr_arr > 0, sr_arr, 1e6)

    return {
        "pos": pos,
        "faces": faces_arr,
        "joints": joints,
        "weights": weights,
        "hold": hold,
        "goal": goal,
        "raw_goal": raw_goal,
        "radius": radius,
        "raw_radius": raw_radius,
        "stray": stray,
    }


def proxy_specs(game: Any, model_path: str, asset: Any) -> list[dict[str, Any]]:
    """Load and cache decompiled `ClothProxyMeshFile` `.dmx` proxy specs for `$cloth_*` bones."""
    if model_path and model_path in _PROXY_CACHE:
        return _PROXY_CACHE[model_path]
    if game is None or not model_path or asset.skeleton._cloth is None:
        return []
    skel = asset.skeleton
    by_proxy: dict[int, list[tuple[int, int]]] = {}
    for b in skel.bones:
        m = _CLOTH_BONE_RE.match(b.name)
        if m:
            by_proxy.setdefault(int(m.group(1)), []).append((int(m.group(2)), b.index))
    if not by_proxy:
        return []

    by_low = {b.name.lower(): b.index for b in skel.bones}
    rest = np.asarray(skel.rest_w_mat, dtype=np.float64)
    specs: list[dict[str, Any]] = []
    try:
        d = game.decompile(model_path)
        text = (d / model_path.removesuffix("_c")).read_text("utf-8", errors="replace")
        for mi, blk in enumerate(_iter_vmdl_blocks(text, "ClothProxyMeshFile")):
            fn = re.search(r'filename\s*=\s*"([^"]+)"', blk)
            if not fn or mi not in by_proxy:
                continue
            p = d / fn.group(1)
            if not p.is_file():
                continue
            parsed = _parse_dmx_proxy(p, by_low)
            if parsed is None:
                continue
            pairs = [(vi, bi) for vi, bi in by_proxy[mi] if 0 <= vi < len(parsed["pos"])]
            if not pairs:
                continue
            frames = cloth_sim._Frames(parsed["pos"], parsed["faces"])
            has_face = np.zeros(len(parsed["pos"]), dtype=bool)
            has_face[frames.points] = True
            v_idx = np.array([vi for vi, _ in pairs], dtype=np.intp)
            b_idx = np.array([bi for _, bi in pairs], dtype=np.intp)
            specs.append({
                **parsed,
                "frames": frames,
                "v_idx": v_idx,
                "b_idx": b_idx,
                "faced": has_face[v_idx],
                "rest_R": rest[b_idx, :3, :3].copy(),
            })
    except (RuntimeError, OSError, ValueError, KeyError):
        specs = []
    if specs and model_path:
        _PROXY_CACHE[model_path] = specs
    return specs


def _fit_cloth_shapes(asset: Any, shapes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand undersized leg/ankle capsules so they cover the rendered non-cloth limb mesh."""
    skel = asset.skeleton
    rest = np.asarray(skel.rest_w_mat, dtype=np.float64)
    ci_set = set(skel._cloth[0].tolist()) if skel._cloth is not None else set()
    skirt_set = {b.index for b in skel.bones if _SKIRT_RE.search(b.name)}
    skip_bones = ci_set | skirt_set

    base_to_indices: dict[str, set[int]] = {}
    for b in skel.bones:
        base_to_indices.setdefault(b.name.split("_TWIST")[0], set()).add(b.index)

    bone_pts: dict[str, list[np.ndarray]] = {}
    for p in asset.primitives:
        if not p.shown or len(p.indices) == 0:
            continue
        u = np.unique(p.indices)
        ji = p.joint_indices[u]
        wi = p.joint_weights[u]
        dom = ji[np.arange(len(u)), np.argmax(wi, axis=1)]
        wmax = wi.max(axis=1)
        has_cloth = (np.isin(ji, list(skip_bones)) & (wi > 0.15)).any(axis=1) if skip_bones else np.zeros(len(u), bool)
        valid = (wmax >= 0.5) & (~has_cloth)
        for bi in np.unique(dom[valid]):
            base_n = skel.bones[int(bi)].name.split("_TWIST")[0]
            if not _CLOTH_FIT_RE.match(base_n):
                continue
            sel = valid & (dom == bi)
            if sel.any():
                bone_pts.setdefault(base_n, []).append(p.v_rest[u[sel]].astype(np.float64))

    out: list[dict[str, Any]] = []
    for s in shapes:
        base_n = skel.bones[s["bone"]].name.split("_TWIST")[0]
        ns = dict(s)
        if _CLOTH_FIT_RE.match(base_n) and base_n in bone_pts:
            pts = np.concatenate(bone_pts[base_n], axis=0)
            if len(pts) >= 20:
                M = rest[s["bone"]]
                p0 = M[:3, :3] @ np.asarray(s["a"], dtype=np.float64) + M[:3, 3]
                p1 = M[:3, :3] @ np.asarray(s["b"], dtype=np.float64) + M[:3, 3]
                ab = p1 - p0
                t = np.clip(((pts - p0) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
                dist = np.linalg.norm(pts - (p0 + t[:, None] * ab), axis=1)
                for mask_end, key in ((t < 0.5, "ra"), (t >= 0.5, "rb")):
                    if mask_end.sum() >= 10:
                        rm = float(np.percentile(dist[mask_end], 98))
                        orig = float(ns[key])
                        ns[key] = min(max(orig, rm), orig + 2.6)
        out.append(ns)
    return out


class ClothCollider:
    """PBD proxy simulation for `$cloth_*` bones, plus push-out for `skirt_*`/`rope_*` chains and neck scarves."""

    def __init__(
        self,
        asset: Any,
        shapes: list[dict[str, Any]],
        proxies: list[dict[str, Any]] | None = None,
        proxy_shapes: list[dict[str, Any]] | None = None,
        cloth_chains: list[dict[str, Any]] | None = None,
    ) -> None:
        skel = asset.skeleton
        names = [b.name for b in skel.bones]
        rest = np.asarray(skel.rest_w_mat, dtype=np.float64)
        inv = np.asarray(skel.inv_rest_w_mat, dtype=np.float64)
        self.shapes = shapes
        self.shape_a = [np.asarray(s["a"], dtype=np.float64) for s in shapes]
        self.shape_b = [np.asarray(s["b"], dtype=np.float64) for s in shapes]
        self._proxies = list(proxies or ())
        self._proxy_shapes = list(proxy_shapes) if proxy_shapes is not None else list(shapes)
        self._rest_w = rest
        self._inv_rest = inv

        by_lower = {b.name.lower(): b.index for b in skel.bones}
        self.waist_bone: int = by_lower.get("pelvis", by_lower.get("spine_0", 0))

        self.cloth_idx = np.asarray(skel._cloth[0], dtype=np.intp) if skel._cloth is not None else np.zeros(0, dtype=np.intp)
        self._cloth_shapes: list[dict[str, Any]] = []
        self._cloth_out_waist = np.zeros((0, 3), dtype=np.float64)
        self._cloth_ea = np.zeros(0, dtype=np.intp)
        self._cloth_eb = np.zeros(0, dtype=np.intp)
        self._cloth_erest = np.zeros(0, dtype=np.float64)
        self._cloth_deg = np.ones((len(self.cloth_idx), 1), dtype=np.float64)
        self._cloth_anchor_w = np.zeros(0, dtype=np.float64)

        if len(self.cloth_idx) and shapes and not self._proxies:
            self._cloth_shapes = _fit_cloth_shapes(asset, shapes)
            p_rest = rest[self.cloth_idx, :3, 3]
            waist_p = rest[self.waist_bone, :3, 3]
            out_w = p_rest - waist_p[None, :]
            out_w[:, 2] = 0.0
            on = np.linalg.norm(out_w, axis=1, keepdims=True)
            out_w = np.where(on > 1e-4, out_w / np.maximum(on, 1e-4), np.array([[1.0, 0.0, 0.0]]))
            self._cloth_out_waist = out_w @ inv[self.waist_bone, :3, :3].T

            if len(p_rest) > 1:
                d2 = ((p_rest[:, None, :] - p_rest[None, :, :]) ** 2).sum(axis=2)
                np.fill_diagonal(d2, np.inf)
                nn_d = np.sqrt(d2.min(axis=1))
                max_edge = float(max(5.5, np.median(nn_d) * 2.2))
                edges: set[tuple[int, int]] = set()
                for i in range(len(p_rest)):
                    for j in np.argsort(d2[i])[:5]:
                        if math.sqrt(float(d2[i, j])) <= max_edge:
                            a, b = (i, int(j)) if i < int(j) else (int(j), i)
                            edges.add((a, b))
                if edges:
                    e_arr = np.array(sorted(edges), dtype=np.intp)
                    self._cloth_ea = e_arr[:, 0]
                    self._cloth_eb = e_arr[:, 1]
                    self._cloth_erest = np.linalg.norm(p_rest[self._cloth_ea] - p_rest[self._cloth_eb], axis=1)
                    self._cloth_deg = np.maximum(
                        np.bincount(np.concatenate([self._cloth_ea, self._cloth_eb]), minlength=len(p_rest)),
                        1,
                    ).astype(np.float64)[:, None]

            hip_z = float(rest[by_lower["leg_upper_l"], 2, 3]) if "leg_upper_l" in by_lower else float(waist_p[2])
            self._cloth_anchor_w = np.clip((p_rest[:, 2] - (hip_z + 4.0)) / 5.0, 0.0, 1.0)


        self.chains: list[tuple[int, int]] = []
        self.descendants: dict[int, np.ndarray] = {}
        self.chain_bones: np.ndarray = np.zeros(0, dtype=np.intp)
        self.leg_shapes: list[tuple[int, dict[str, Any]]] = [
            (k, s) for k, s in enumerate(shapes) if _LEG_SHAPE_RE.match(names[s["bone"]])
        ]
        self._leg_bones = np.array([s["bone"] for _, s in self.leg_shapes], dtype=np.intp)
        self._leg_a = np.array([s["a"] for _, s in self.leg_shapes], dtype=np.float64).reshape(-1, 3)
        self._leg_b = np.array([s["b"] for _, s in self.leg_shapes], dtype=np.float64).reshape(-1, 3)
        self._leg_ra = np.array([s["ra"] for _, s in self.leg_shapes], dtype=np.float64)
        self._leg_dr = np.array([s["rb"] - s["ra"] for _, s in self.leg_shapes], dtype=np.float64)

        self.chain_parent: list[int] = []
        self.chain_margin: list[float] = []
        self.out_waist: list[np.ndarray] = []
        self.probes: list[np.ndarray] = []

        children: dict[int, list[int]] = {}
        for b in skel.bones:
            if b.parent >= 0:
                children.setdefault(b.parent, []).append(b.index)

        def collect_desc(root: int) -> list[int]:
            out_d, stack = [root], [root]
            while stack:
                cur = stack.pop()
                for ch in children.get(cur, ()):
                    out_d.append(ch)
                    stack.append(ch)
            return out_d

        if skel._cloth is None and self.leg_shapes:
            skirt_set = {b.index for b in skel.bones if _SKIRT_RE.search(b.name) and "offset" not in b.name.lower()}
            roots = [i for i in sorted(skirt_set) if skel.bones[i].parent not in skirt_set]
            if self.waist_bone == 0 and roots and skel.bones[roots[0]].parent >= 0:
                self.waist_bone = skel.bones[roots[0]].parent

            queue = list(roots)
            seen_pairs: set[tuple[int, int]] = set()
            all_chain_bones: set[int] = set()
            while queue:
                pa = queue.pop(0)
                for ch in children.get(pa, ()):
                    if ch in skirt_set and (pa, ch) not in seen_pairs:
                        seen_pairs.add((pa, ch))
                        self.chains.append((pa, ch))
                        self.descendants[pa] = np.asarray(collect_desc(pa), dtype=np.intp)
                        all_chain_bones.update(self.descendants[pa].tolist())
                        queue.append(ch)
            self.chain_bones = np.asarray(sorted(all_chain_bones), dtype=np.intp)

            Mp = rest[self._leg_bones]
            rp0 = np.einsum("kij,kj->ki", Mp[:, :3, :3], self._leg_a) + Mp[:, :3, 3]
            rp1 = np.einsum("kij,kj->ki", Mp[:, :3, :3], self._leg_b) + Mp[:, :3, 3]
            rab = rp1 - rp0
            rab2 = np.maximum(1e-9, (rab * rab).sum(axis=1))

            def rest_clear(pts_w: np.ndarray) -> np.ndarray:
                diff0 = pts_w[:, None, :] - rp0[None, :, :]
                t = np.clip((diff0 * rab[None, :, :]).sum(axis=2) / rab2[None, :], 0.0, 1.0)
                cl = rp0[None, :, :] + t[:, :, None] * rab[None, :, :]
                rad = self._leg_ra[None, :] + t * self._leg_dr[None, :]
                pen = rad - np.linalg.norm(pts_w[:, None, :] - cl, axis=2)
                return pen.max(axis=1) < 0.25

            bone_verts: dict[int, list[np.ndarray]] = {}
            for p in asset.primitives:
                if not p.shown or len(p.indices) == 0:
                    continue
                u = np.unique(p.indices)
                ji = p.joint_indices[u]
                wi = p.joint_weights[u]
                dom = ji[np.arange(len(u)), np.argmax(wi, axis=1)]
                wmax = wi.max(axis=1)
                for bi in skirt_set:
                    sel = (dom == bi) & (wmax >= 0.4)
                    if sel.any():
                        bone_verts.setdefault(bi, []).append(p.v_rest[u[sel]].astype(np.float64))

            waist_p = rest[self.waist_bone, :3, 3]
            waist_inv_R = inv[self.waist_bone, :3, :3]
            for pa, ch in self.chains:
                self.chain_parent.append(skel.bones[pa].parent)
                self.chain_margin.append(0.85 if ("rope" in names[pa].lower() or "pouch" in names[pa].lower()) else 0.45)
                p_pa = rest[pa, :3, 3]
                p_ch = rest[ch, :3, 3]
                mid = 0.5 * (p_pa + p_ch)
                out_w = mid - waist_p
                out_w[2] = 0.0
                n_ow = float(np.linalg.norm(out_w))
                out_w = out_w / n_ow if n_ow > 1e-4 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
                out_w = out_w + np.array([0.0, 0.0, 0.35], dtype=np.float64)
                out_w /= max(1e-9, float(np.linalg.norm(out_w)))
                self.out_waist.append(waist_inv_R @ out_w)

                slen = float(np.linalg.norm(p_ch - p_pa))
                cands = [p_ch[None, :], mid[None, :]]
                for bi in (pa, ch):
                    if bi in bone_verts:
                        cands.append(np.concatenate(bone_verts[bi], axis=0))
                all_c = np.concatenate(cands, axis=0)
                lever = np.linalg.norm(all_c - p_pa[None, :], axis=1)
                keep = rest_clear(all_c) & (lever >= max(2.5, 0.25 * slen)) & (lever <= max(slen * 1.5, 16.0))
                pts_w = all_c[keep]

                chosen: list[np.ndarray] = []
                if rest_clear(p_ch[None, :])[0]:
                    chosen.append(p_ch)
                if len(pts_w) > 0:
                    if len(pts_w) <= 10:
                        chosen.extend(pts_w)
                    else:
                        picked: set[int] = set()
                        for ax in range(3):
                            picked.add(int(pts_w[:, ax].argmin()))
                            picked.add(int(pts_w[:, ax].argmax()))
                        picked.add(int(np.linalg.norm(pts_w - p_pa[None, :], axis=1).argmax()))
                        picked_list = list(picked)
                        while len(picked_list) < 12 and len(picked_list) < len(pts_w):
                            d2 = np.min(((pts_w[:, None, :] - pts_w[picked_list][None, :, :]) ** 2).sum(axis=2), axis=1)
                            picked_list.append(int(d2.argmax()))
                        chosen.extend(pts_w[picked_list])
                if not chosen:
                    chosen.append(p_ch)
                chosen_arr = np.asarray(chosen, dtype=np.float64)
                self.probes.append((chosen_arr - p_pa[None, :]) @ inv[pa, :3, :3].T)


        self.neck_scarves: list[dict[str, Any]] = []
        scarf_all: set[int] = set()
        neck_0 = by_lower.get("neck_0")
        if neck_0 is not None:
            neck_z = float(rest[neck_0, 2, 3])
            for b in skel.bones:
                if b.parent < 0 or not _NECK_SCARF_RE.search(b.name):
                    continue
                pname = skel.bones[b.parent].name.lower()
                if pname not in ("spine_3", "spine_2"):
                    continue
                if float(rest[b.index, 2, 3]) < neck_z - 1.0:
                    continue
                desc = np.asarray(collect_desc(b.index), dtype=np.intp)
                scarf_all.update(desc.tolist())
                R_par = rest[b.parent, :3, :3]
                self.neck_scarves.append({
                    "root": b.index,
                    "parent": b.parent,
                    "neck": neck_0,
                    "rest_local_R": R_par.T @ rest[b.index, :3, :3],
                    "rest_neck_rel_R": R_par.T @ rest[neck_0, :3, :3],
                    "desc": desc,
                })
        self.neck_scarf_bones = np.asarray(sorted(scarf_all), dtype=np.intp)


        self.cloak_bones = np.zeros(0, dtype=np.intp)
        self._cloak_order = np.zeros(0, dtype=np.intp)
        self._cloak_parent = np.zeros(0, dtype=np.intp)
        self._cloak_lens = np.zeros(0, dtype=np.float64)
        self._cloak_child: list[int] = []
        self._cloak_out_pel = np.zeros((0, 3), dtype=np.float64)
        self._cloak_sh_bones = np.zeros(0, dtype=np.intp)
        self._cloak_sh_a = np.zeros((0, 3), dtype=np.float64)
        self._cloak_sh_b = np.zeros((0, 3), dtype=np.float64)
        self._cloak_sh_ra = np.zeros(0, dtype=np.float64)
        self._cloak_sh_dr = np.zeros(0, dtype=np.float64)
        self._cloak_rpen = np.zeros((0, 0), dtype=np.float64)

        cloak_shapes = [s for s in shapes if _CLOAK_BODY_RE.match(names[s["bone"]])]
        if skel._cloth is None and not self.chains and cloak_shapes:
            cloak_set = {b.index for b in skel.bones if _CLOAK_BONE_RE.search(b.name) and "offset" not in b.name.lower()}
            cloak_roots = [
                i for i in sorted(cloak_set)
                if skel.bones[i].parent not in cloak_set and skel.bones[i].parent >= 0
                and ("spine_3" in names[skel.bones[i].parent].lower() or "clavicle" in names[skel.bones[i].parent].lower())
            ]
            if cloak_roots:
                order: list[int] = []
                cq = list(cloak_roots)
                while cq:
                    cur = cq.pop(0)
                    order.append(cur)
                    for ch in children.get(cur, ()):
                        if ch in cloak_set:
                            cq.append(ch)
                self._cloak_order = np.array(order, dtype=np.intp)
                self._cloak_parent = np.array([skel.bones[i].parent for i in order], dtype=np.intp)
                self._cloak_lens = np.linalg.norm(rest[self._cloak_order, :3, 3] - rest[self._cloak_parent, :3, 3], axis=1)
                self._cloak_child = [next((c for c in children.get(b, ()) if c in cloak_set), -1) for b in order]
                s2_idx = by_lower.get("spine_2", self.waist_bone)
                out_w = rest[self._cloak_order, :3, 3] - rest[s2_idx, :3, 3]
                out_w /= np.maximum(np.linalg.norm(out_w, axis=1, keepdims=True), 1e-6)
                out_w = out_w + np.array([-0.40, 0.0, 0.35], dtype=np.float64)
                out_w /= np.maximum(np.linalg.norm(out_w, axis=1, keepdims=True), 1e-6)
                self._cloak_out_pel = out_w @ inv[self.waist_bone, :3, :3].T

                self._cloak_sh_bones = np.array([s["bone"] for s in cloak_shapes], dtype=np.intp)
                self._cloak_sh_a = np.array([s["a"] for s in cloak_shapes], dtype=np.float64)
                self._cloak_sh_b = np.array([s["b"] for s in cloak_shapes], dtype=np.float64)
                self._cloak_sh_ra = np.array([s["ra"] for s in cloak_shapes], dtype=np.float64)
                self._cloak_sh_dr = np.array([s["rb"] - s["ra"] for s in cloak_shapes], dtype=np.float64)

                Mr = rest[self._cloak_sh_bones]
                rp0_c = np.einsum("kij,kj->ki", Mr[:, :3, :3], self._cloak_sh_a) + Mr[:, :3, 3]
                rp1_c = np.einsum("kij,kj->ki", Mr[:, :3, :3], self._cloak_sh_b) + Mr[:, :3, 3]
                rab_c = rp1_c - rp0_c
                rab2_c = np.maximum(1e-9, (rab_c * rab_c).sum(axis=1))
                pts_r = rest[self._cloak_order, :3, 3]
                diff0_r = pts_r[:, None, :] - rp0_c[None, :, :]
                tr_c = np.clip((diff0_r * rab_c[None, :, :]).sum(axis=2) / rab2_c[None, :], 0.0, 1.0)
                cl_r = rp0_c[None, :, :] + tr_c[:, :, None] * rab_c[None, :, :]
                rad_r = self._cloak_sh_ra[None, :] + tr_c * self._cloak_sh_dr[None, :]
                is_upper = np.array([names[s["bone"]].lower() in ("spine_1", "spine_2") for s in cloak_shapes], dtype=bool)
                raw_rp = np.maximum(0.0, (rad_r + 5.0) - np.linalg.norm(pts_r[:, None, :] - cl_r, axis=2))
                self._cloak_rpen = np.where(is_upper[None, :], raw_rp, np.minimum(2.5, raw_rp))
                self.cloak_bones = self._cloak_order.copy()


        self.cloth_chain_bones = np.zeros(0, dtype=np.intp)
        self._cc_order = np.zeros(0, dtype=np.intp)
        self._cc_parent = np.zeros(0, dtype=np.intp)
        self._cc_lens = np.zeros(0, dtype=np.float64)
        self._cc_child: list[int] = []
        self._cc_margin = np.zeros(0, dtype=np.float64)
        self._cc_out_pel = np.zeros((0, 3), dtype=np.float64)
        self._cc_sh_bones = np.zeros(0, dtype=np.intp)
        self._cc_sh_a = np.zeros((0, 3), dtype=np.float64)
        self._cc_sh_b = np.zeros((0, 3), dtype=np.float64)
        self._cc_sh_ra = np.zeros(0, dtype=np.float64)
        self._cc_sh_dr = np.zeros(0, dtype=np.float64)
        self._cc_rpen = np.zeros((0, 0), dtype=np.float64)

        cc_shapes = [s for s in (self._proxy_shapes or shapes) if _CHAIN_BODY_RE.match(names[s["bone"]])]
        if skel._cloth is None and cloth_chains and cc_shapes:
            owned = (
                set(self.cloth_idx.tolist())
                | set(self.chain_bones.tolist())
                | set(self.cloak_bones.tolist())
                | set(self.neck_scarf_bones.tolist())
            )
            cc_order: list[int] = []
            cc_parent: list[int] = []
            cc_child: list[int] = []
            cc_margin: list[float] = []
            seen_cc: set[int] = set()
            for ch in cloth_chains:
                jlist = ch["joints"]
                for k, j in enumerate(jlist):
                    bi = j["bone"]
                    if not j["simulate"] or bi in owned or bi in seen_cc or _CHAIN_SKIP_BONE_RE.search(names[bi]):
                        continue
                    pa = j["parent"] if j["parent"] >= 0 else skel.bones[bi].parent
                    if pa < 0:
                        continue
                    seen_cc.add(bi)
                    cc_order.append(bi)
                    cc_parent.append(pa)
                    nxt = jlist[k + 1]["bone"] if (k + 1 < len(jlist) and jlist[k + 1]["simulate"]) else -1
                    cc_child.append(nxt)
                    rad_j = float(j.get("radius", 1.0))
                    cc_margin.append(max(0.5, min(3.5, rad_j if rad_j > 0.0 else 1.0)))
            if cc_order:
                self._cc_order = np.array(cc_order, dtype=np.intp)
                self._cc_parent = np.array(cc_parent, dtype=np.intp)
                self._cc_lens = np.linalg.norm(rest[self._cc_order, :3, 3] - rest[self._cc_parent, :3, 3], axis=1)
                self._cc_child = cc_child
                self._cc_margin = np.array(cc_margin, dtype=np.float64)
                s2_idx = by_lower.get("spine_2", self.waist_bone)
                out_w = rest[self._cc_order, :3, 3] - rest[s2_idx, :3, 3]
                out_w[:, 2] *= 0.35
                out_w /= np.maximum(np.linalg.norm(out_w, axis=1, keepdims=True), 1e-6)
                self._cc_out_pel = out_w @ inv[self.waist_bone, :3, :3].T

                self._cc_sh_bones = np.array([s["bone"] for s in cc_shapes], dtype=np.intp)
                self._cc_sh_a = np.array([s["a"] for s in cc_shapes], dtype=np.float64)
                self._cc_sh_b = np.array([s["b"] for s in cc_shapes], dtype=np.float64)
                self._cc_sh_ra = np.array([s["ra"] for s in cc_shapes], dtype=np.float64)
                self._cc_sh_dr = np.array([s["rb"] - s["ra"] for s in cc_shapes], dtype=np.float64)

                Mr = rest[self._cc_sh_bones]
                rp0_c = np.einsum("kij,kj->ki", Mr[:, :3, :3], self._cc_sh_a) + Mr[:, :3, 3]
                rp1_c = np.einsum("kij,kj->ki", Mr[:, :3, :3], self._cc_sh_b) + Mr[:, :3, 3]
                rab_c = rp1_c - rp0_c
                rab2_c = np.maximum(1e-9, (rab_c * rab_c).sum(axis=1))
                pts_r = rest[self._cc_order, :3, 3]
                diff0_r = pts_r[:, None, :] - rp0_c[None, :, :]
                tr_c = np.clip((diff0_r * rab_c[None, :, :]).sum(axis=2) / rab2_c[None, :], 0.0, 1.0)
                cl_r = rp0_c[None, :, :] + tr_c[:, :, None] * rab_c[None, :, :]
                rad_r = self._cc_sh_ra[None, :] + tr_c * self._cc_sh_dr[None, :] + self._cc_margin[:, None]
                self._cc_rpen = np.maximum(0.0, rad_r - np.linalg.norm(pts_r[:, None, :] - cl_r, axis=2))
                self.cloth_chain_bones = self._cc_order.copy()

        self._state = self.new_state()

    def _make_proxy_sims(self) -> list[cloth_sim.Sim]:
        if not self._proxies:
            return []
        w_ends = shape_m = None
        if self._proxy_shapes:
            ends = np.array([[[*s["a"], 1.0], [*s["b"], 1.0]] for s in self._proxy_shapes], dtype=np.float64)
            bones_s = np.array([s["bone"] for s in self._proxy_shapes], dtype=np.intp)
            size_s = np.array([[s["ra"], s["rb"]] for s in self._proxy_shapes], dtype=np.float64)
            w_ends = np.matmul(ends, self._rest_w[bones_s].transpose(0, 2, 1))[:, :, :3]
            shape_m = cloth_sim.Sim._measure(w_ends, size_s)

        sims: list[cloth_sim.Sim] = []
        for spec in self._proxies:
            if not (self._proxy_shapes or len(spec["pos"])):
                continue
            pos, hold = spec["pos"], spec["hold"]
            raw_g = np.clip(spec.get("raw_goal", spec["goal"]), 0.0, 1.0)
            goal = np.where(hold < 0.5, 0.48 + 0.34 * np.sqrt(raw_g), 1.0)
            rad = np.clip(spec.get("raw_radius", spec["radius"]), 0.30, 2.25)
            if w_ends is not None and shape_m is not None:
                clear0 = -cloth_sim.Sim._depth(pos, np.zeros(len(pos), dtype=np.float64), w_ends, shape_m)[0].max(axis=1)
                rad = np.where(clear0 > 0.20, np.minimum(rad, np.maximum(0.35, clear0 - 0.10)), 0.30)
            auto_leash = 4.0 + 8.0 * (1.0 - raw_g)
            stray = np.minimum(spec["stray"], auto_leash) if spec["stray"] is not None else auto_leash
            sim = cloth_sim.Sim(
                pos,
                spec["faces"],
                hold,
                goal,
                rad,
                self._proxy_shapes,
                gravity=160.0,
                friction=0.35,
                rest_bones=self._rest_w,
                stray=stray,
            )
            if len(sim.free):
                g_free = goal[sim.free]
                w = 20.0 * g_free / (1.0 - g_free)
                sim._pull = w * w
                sim._damp = 5.0 + 2.0 * 0.90 * w
            sims.append(sim)
        return sims

    def new_state(self) -> dict[str, Any]:
        """Create an isolated state for `push_cloth` / `push_chains` / `solve_frames`."""
        return {
            "rot": np.zeros((len(self.chains), 3), dtype=np.float64),
            "root_p": None,
            "sims": self._make_proxy_sims(),
        }

    def reset(self) -> None:
        """Reset temporal smoothing and cloth simulation state (call on clip/time discontinuities)."""
        self._state["rot"][:] = 0.0
        self._state["root_p"] = None
        for sim in self._state["sims"]:
            sim._at = None
            sim._was = None

    def push_cloth(
        self,
        w_mat: np.ndarray,
        margin: float = 0.90,
        iters: int = 6,
        dt: float = 0.0,
        state: dict[str, Any] | None = None,
    ) -> None:
        if self._proxies:
            st = state if state is not None else self._state
            sims = st["sims"]
            D = np.matmul(w_mat, self._inv_rest)
            for spec, sim in zip(self._proxies, sims):
                targets = cloth_sim.carried(spec["pos"], spec["joints"], spec["weights"], D)
                if dt > 0.0:
                    x = sim.step(targets, w_mat, dt)
                elif sim._at is not None and float(np.abs(targets - sim._at).max()) < 1e-3:
                    x = sim.x
                else:
                    x = sim.reset(targets, w_mat)
                if not np.isfinite(x).all():
                    x = targets
                v_idx, b_idx = spec["v_idx"], spec["b_idx"]
                w_mat[b_idx, :3, 3] = x[v_idx]
                R_drv = np.einsum("nk,nkij->nij", spec["weights"][v_idx], D[spec["joints"][v_idx], :3, :3])
                w_mat[b_idx, :3, :3] = _ortho3(np.matmul(R_drv, spec["rest_R"]))
            return
        if not len(self.cloth_idx) or not self._cloth_shapes:
            return
        pts = w_mat[self.cloth_idx, :3, 3].astype(np.float64, copy=True)
        waist_R = w_mat[self.waist_bone, :3, :3].astype(np.float64)
        pref = self._cloth_out_waist @ waist_R.T
        pref /= np.maximum(np.linalg.norm(pref, axis=1, keepdims=True), 1e-6)

        caps = []
        for s in self._cloth_shapes:
            M = w_mat[s["bone"]]
            p0 = M[:3, :3] @ np.asarray(s["a"], dtype=np.float64) + M[:3, 3]
            p1 = M[:3, :3] @ np.asarray(s["b"], dtype=np.float64) + M[:3, 3]
            ab = p1 - p0
            caps.append((p0, ab, max(1e-9, float(ab @ ab)), float(s["ra"]), float(s["rb"] - s["ra"])))

        def project_capsules() -> bool:
            moved = False
            for p0, ab, ab2, ra, dr in caps:
                t = np.clip(((pts - p0) @ ab) / ab2, 0.0, 1.0)
                cl = p0 + t[:, None] * ab
                rad = ra + t * dr + margin
                diff = pts - cl
                dist = np.linalg.norm(diff, axis=1)
                inside = dist < rad
                if not inside.any():
                    continue
                moved = True
                n = np.where(dist[:, None] > 1e-6, diff / np.maximum(dist[:, None], 1e-6), pref)
                w_out = _smoothstep(0.10, 0.70, (n * pref).sum(axis=1))
                pdir = w_out[:, None] * n + (1.0 - w_out[:, None]) * pref
                pdir /= np.maximum(np.linalg.norm(pdir, axis=1, keepdims=True), 1e-6)
                pts[inside] = cl[inside] + pdir[inside] * rad[inside, None]
            return moved

        orig_pts = pts.copy()
        ea, eb, erest = self._cloth_ea, self._cloth_eb, self._cloth_erest
        aw = self._cloth_anchor_w[:, None]

        for it in range(iters):
            hit = project_capsules()
            if not hit and it == 0:
                return
            if len(ea) and it < iters - 1:
                for _sub in range(2):
                    dv = pts[eb] - pts[ea]
                    dl = np.linalg.norm(dv, axis=1)
                    over = dl > erest * 1.12
                    if over.any():
                        acc = np.zeros_like(pts)
                        corr = (dl[over] - erest[over] * 1.08) / np.maximum(dl[over], 1e-6)
                        vec = dv[over] * corr[:, None] * 0.85
                        wa = 1.0 - aw[ea[over]]
                        wb = 1.0 - aw[eb[over]]
                        ws = np.maximum(wa + wb, 1e-6)
                        np.add.at(acc, ea[over], vec * (wa / ws))
                        np.add.at(acc, eb[over], -vec * (wb / ws))
                        pts[:] += acc / self._cloth_deg
                pts[:] = pts * (1.0 - aw * 0.5) + orig_pts * (aw * 0.5)
        for _ in range(2):
            project_capsules()
        w_mat[self.cloth_idx, :3, 3] = pts

    def push_chains(
        self,
        w_mat: np.ndarray,
        margin: float = 0.45,
        iters: int = 2,
        dt: float = 0.0,
        state: dict[str, Any] | None = None,
    ) -> None:
        if not self.chains or not self.leg_shapes:
            return
        Mc = w_mat[self._leg_bones].astype(np.float64, copy=False)
        p0 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._leg_a) + Mc[:, :3, 3]
        p1 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._leg_b) + Mc[:, :3, 3]
        ab = p1 - p0
        ab2 = np.maximum(1e-9, (ab * ab).sum(axis=1))
        waist_R = w_mat[self.waist_bone, :3, :3].astype(np.float64)
        waist_p = w_mat[self.waist_bone, :3, 3].astype(np.float64)

        st = state if state is not None else self._state
        jump_reset = st["root_p"] is not None and float(np.linalg.norm(waist_p - st["root_p"])) > 15.0
        if dt <= 0.0 or dt > 0.25 or jump_reset:
            st["rot"][:] = 0.0

        max_ang = math.radians(52.0)
        for idx_c, (pa, _ch) in enumerate(self.chains):
            p_pa = w_mat[pa, :3, 3].astype(np.float64)
            R_base = w_mat[pa, :3, :3].astype(np.float64)
            pref = waist_R @ self.out_waist[idx_c]
            pn = float(np.linalg.norm(pref))
            pref = pref / pn if pn > 1e-6 else np.array([1.0, 0.0, 0.0], dtype=np.float64)

            R_work = R_base.copy()
            total_vec = np.zeros(3, dtype=np.float64)
            c_margin = self.chain_margin[idx_c] if idx_c < len(self.chain_margin) else margin
            for it in range(iters):
                pts = self.probes[idx_c] @ R_work.T + p_pa[None, :]
                diff0 = pts[:, None, :] - p0[None, :, :]
                t = np.clip((diff0 * ab[None, :, :]).sum(axis=2) / ab2[None, :], 0.0, 1.0)
                cl = p0[None, :, :] + t[:, :, None] * ab[None, :, :]
                rad = self._leg_ra[None, :] + t * self._leg_dr[None, :] + c_margin
                diff = pts[:, None, :] - cl
                dist = np.linalg.norm(diff, axis=2)
                pen = rad - dist
                if not (pen > 0.01).any():
                    break

                n_rad = np.where(dist[..., None] > 1e-5, diff / np.maximum(dist[..., None], 1e-5), pref[None, None, :])
                c_dot = (n_rad * pref[None, None, :]).sum(axis=2)
                w_out = _smoothstep(-0.25, 0.45, c_dot)
                pdir = w_out[..., None] * n_rad + (1.0 - w_out[..., None]) * pref[None, None, :]
                pdir /= np.maximum(np.linalg.norm(pdir, axis=2, keepdims=True), 1e-6)

                pos_pen = np.maximum(pen, 0.0)
                boost = 1.0 + 0.85 * (1.0 - w_out) * _smoothstep(0.0, 0.5, pos_pen / np.maximum(rad, 1e-4))
                delta_ks = pdir * (pos_pen * boost)[..., None]
                w_cap = pos_pen * pos_pen
                w_sum = w_cap.sum(axis=1, keepdims=True)
                has_hit = w_sum[:, 0] > 1e-10
                if not has_hit.any():
                    break
                delta_k = (delta_ks * w_cap[..., None]).sum(axis=1) / np.maximum(w_sum, 1e-10)
                max_mag = np.linalg.norm(delta_ks, axis=2).max(axis=1)
                cur_mag = np.linalg.norm(delta_k, axis=1)
                scale = np.where(cur_mag > 1e-6, max_mag / np.maximum(cur_mag, 1e-6), 0.0)
                delta_k = delta_k * np.minimum(scale, 1.35)[:, None]

                r = pts[has_hit] - p_pa[None, :]
                r_u = r / np.maximum(np.linalg.norm(r, axis=1, keepdims=True), 1e-6)
                t_vec = r + delta_k[has_hit]
                t_u = t_vec / np.maximum(np.linalg.norm(t_vec, axis=1, keepdims=True), 1e-6)
                cr = np.cross(r_u, t_u)
                sin_a = np.linalg.norm(cr, axis=1)
                cos_a = np.clip((r_u * t_u).sum(axis=1), -1.0, 1.0)
                ang = np.arctan2(sin_a, cos_a)
                rot_vecs = np.where(sin_a[:, None] > 1e-6, cr / np.maximum(sin_a[:, None], 1e-6) * ang[:, None], 0.0)

                wa = ang * ang
                wa_sum = float(wa.sum())
                if wa_sum < 1e-10:
                    break
                avg_vec = (rot_vecs * wa[:, None]).sum(axis=0) / wa_sum
                avg_a = float(np.linalg.norm(avg_vec))
                if avg_a < 1e-5:
                    break
                step_scale = 0.75 if it == 0 and iters > 1 else 1.0
                target_a = min(float(ang.max()), avg_a * 1.15) * step_scale
                step_vec = avg_vec * (target_a / avg_a)
                if float(np.linalg.norm(step_vec)) < 1e-4:
                    break

                total_vec = total_vec + step_vec
                t_norm = float(np.linalg.norm(total_vec))
                if t_norm > max_ang:
                    total_vec = total_vec * (max_ang / t_norm)
                    R_work = _axis_angle_mat(total_vec) @ R_base
                    break
                R_work = _axis_angle_mat(step_vec) @ R_work

            p_idx = self.chain_parent[idx_c]
            R_par = w_mat[p_idx, :3, :3].astype(np.float64) if p_idx >= 0 else np.eye(3, dtype=np.float64)
            target_loc = R_par.T @ total_vec
            if dt > 0.0:
                prev_loc = st["rot"][idx_c]
                if float(np.linalg.norm(target_loc)) > float(np.linalg.norm(prev_loc)):
                    alpha = 1.0 - math.exp(-dt * 26.0)
                    max_step = dt * math.radians(300.0)
                else:
                    alpha = 1.0 - math.exp(-dt * 13.0)
                    max_step = dt * math.radians(260.0)
                step_d = (target_loc - prev_loc) * alpha
                sd_norm = float(np.linalg.norm(step_d))
                if sd_norm > max_step and sd_norm > 1e-9:
                    step_d = step_d * (max_step / sd_norm)
                cur_loc = prev_loc + step_d
                st["rot"][idx_c] = cur_loc
                applied_vec = R_par @ cur_loc
            else:
                st["rot"][idx_c] = target_loc
                applied_vec = total_vec

            if float(np.linalg.norm(applied_vec)) > 1e-4:
                R_app = _axis_angle_mat(applied_vec)
                desc = self.descendants[pa]
                w_mat[desc, :3, :3] = np.einsum("ij,njk->nik", R_app, w_mat[desc, :3, :3])
                rel_p = w_mat[desc, :3, 3] - p_pa
                w_mat[desc, :3, 3] = p_pa + (rel_p @ R_app.T)

        st["root_p"] = waist_p.copy()

    def apply_neck_scarves(self, w_mat: np.ndarray) -> None:
        """Let un-animated neck-wrap scarves follow `neck_0` tilt so collars don't clip through."""
        for entry in self.neck_scarves:
            R_par = w_mat[entry["parent"], :3, :3].astype(np.float64)
            R_root = w_mat[entry["root"], :3, :3].astype(np.float64)
            if float(np.trace((R_par.T @ R_root) @ entry["rest_local_R"].T)) < 2.98:
                continue
            R_nk = w_mat[entry["neck"], :3, :3].astype(np.float64)
            R_delta_w = R_par @ ((R_par.T @ R_nk) @ entry["rest_neck_rel_R"].T) @ R_par.T
            if float(np.trace(R_delta_w)) > 2.9999:
                continue
            pivot = w_mat[entry["neck"], :3, 3].astype(np.float64)
            desc = entry["desc"]
            w_mat[desc, :3, :3] = np.einsum("ij,njk->nik", R_delta_w, w_mat[desc, :3, :3])
            w_mat[desc, :3, 3] = pivot + ((w_mat[desc, :3, 3] - pivot) @ R_delta_w.T)

    def push_cloaks(self, w_mat: np.ndarray, margin: float = 5.0, iters: int = 7) -> None:
        """Project back-cloak bone chains out of hunched torso/pelvis/leg capsules with length preservation."""
        if not len(self.cloak_bones) or not len(self._cloak_sh_bones):
            return
        Mc = w_mat[self._cloak_sh_bones].astype(np.float64, copy=False)
        p0 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._cloak_sh_a) + Mc[:, :3, 3]
        p1 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._cloak_sh_b) + Mc[:, :3, 3]
        ab = p1 - p0
        ab2 = np.maximum(1e-9, (ab * ab).sum(axis=1))
        pref = self._cloak_out_pel @ w_mat[self.waist_bone, :3, :3].astype(np.float64).T
        pref /= np.maximum(np.linalg.norm(pref, axis=1, keepdims=True), 1e-6)

        pos = w_mat[:, :3, 3].astype(np.float64, copy=True)
        orig_pos = pos.copy()
        row = np.arange(len(self._cloak_order))
        moved = False
        for it in range(iters):
            pts = pos[self._cloak_order]
            diff0 = pts[:, None, :] - p0[None, :, :]
            t = np.clip((diff0 * ab[None, :, :]).sum(axis=2) / ab2[None, :], 0.0, 1.0)
            cl = p0[None, :, :] + t[:, :, None] * ab[None, :, :]
            rad = self._cloak_sh_ra[None, :] + t * self._cloak_sh_dr[None, :] + margin - self._cloak_rpen
            diff = pts[:, None, :] - cl
            dist = np.linalg.norm(diff, axis=2)
            pen = rad - dist
            k_max = pen.argmax(axis=1)
            hit = pen[row, k_max] > 0.05
            if not hit.any() and it == 0:
                return
            if hit.any():
                moved = True
                d_h = diff[row[hit], k_max[hit]]
                l_h = dist[row[hit], k_max[hit], None]
                n = np.where(l_h > 1e-5, d_h / np.maximum(l_h, 1e-5), pref[hit])
                w_out = _smoothstep(-0.2, 0.5, (n * pref[hit]).sum(axis=1))[:, None]
                pdir = w_out * n + (1.0 - w_out) * pref[hit]
                pdir /= np.maximum(np.linalg.norm(pdir, axis=1, keepdims=True), 1e-6)
                pts[hit] = cl[row[hit], k_max[hit]] + pdir * rad[row[hit], k_max[hit], None]
                pos[self._cloak_order] = pts
            if it < iters - 1:
                for k, b in enumerate(self._cloak_order.tolist()):
                    pa = int(self._cloak_parent[k])
                    L = float(self._cloak_lens[k])
                    if L < 1e-4:
                        pos[b] = pos[pa]
                        continue
                    v = pos[b] - pos[pa]
                    ln = float(np.linalg.norm(v))
                    if ln > 1e-6:
                        pos[b] = pos[pa] + v * (L / ln)
        if not moved:
            return
        for k, b in enumerate(self._cloak_order.tolist()):
            ch = self._cloak_child[k]
            if ch >= 0:
                v_old, v_new = orig_pos[ch] - orig_pos[b], pos[ch] - pos[b]
                lo, ln = float(np.linalg.norm(v_old)), float(np.linalg.norm(v_new))
                if lo > 1e-4 and ln > 1e-4:
                    w_mat[b, :3, :3] = _rot_between(v_old / lo, v_new / ln) @ w_mat[b, :3, :3]
            w_mat[b, :3, 3] = pos[b]

    def push_cloth_chains(self, w_mat: np.ndarray, iters: int = 5) -> None:
        """Project simulated `.vmdl` `ClothChain` joints out of body capsules while keeping chain lengths."""
        if not len(self._cc_order) or not len(self._cc_sh_bones):
            return
        Mc = w_mat[self._cc_sh_bones].astype(np.float64, copy=False)
        p0 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._cc_sh_a) + Mc[:, :3, 3]
        p1 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._cc_sh_b) + Mc[:, :3, 3]
        ab = p1 - p0
        ab2 = np.maximum(1e-9, (ab * ab).sum(axis=1))
        pref = self._cc_out_pel @ w_mat[self.waist_bone, :3, :3].astype(np.float64).T
        pref /= np.maximum(np.linalg.norm(pref, axis=1, keepdims=True), 1e-6)

        pos = w_mat[:, :3, 3].astype(np.float64, copy=True)
        orig_pos = pos.copy()
        row = np.arange(len(self._cc_order))
        moved = False
        for it in range(iters):
            pts = pos[self._cc_order]
            diff0 = pts[:, None, :] - p0[None, :, :]
            t = np.clip((diff0 * ab[None, :, :]).sum(axis=2) / ab2[None, :], 0.0, 1.0)
            cl = p0[None, :, :] + t[:, :, None] * ab[None, :, :]
            rad = self._cc_sh_ra[None, :] + t * self._cc_sh_dr[None, :] + self._cc_margin[:, None] - self._cc_rpen
            diff = pts[:, None, :] - cl
            dist = np.linalg.norm(diff, axis=2)
            pen = rad - dist
            k_max = pen.argmax(axis=1)
            hit = pen[row, k_max] > 0.05
            if not hit.any() and it == 0:
                return
            if hit.any():
                moved = True
                d_h = diff[row[hit], k_max[hit]]
                l_h = dist[row[hit], k_max[hit], None]
                n = np.where(l_h > 1e-5, d_h / np.maximum(l_h, 1e-5), pref[hit])
                w_out = _smoothstep(-0.2, 0.5, (n * pref[hit]).sum(axis=1))[:, None]
                pdir = w_out * n + (1.0 - w_out) * pref[hit]
                pdir /= np.maximum(np.linalg.norm(pdir, axis=1, keepdims=True), 1e-6)
                pts[hit] = cl[row[hit], k_max[hit]] + pdir * rad[row[hit], k_max[hit], None]
                pos[self._cc_order] = pts
            if it < iters - 1:
                for k, b in enumerate(self._cc_order.tolist()):
                    pa = int(self._cc_parent[k])
                    L = float(self._cc_lens[k])
                    if L < 1e-4:
                        pos[b] = pos[pa]
                        continue
                    v = pos[b] - pos[pa]
                    ln = float(np.linalg.norm(v))
                    if ln > 1e-6:
                        pos[b] = pos[pa] + v * (L / ln)
        if not moved:
            return
        for k, b in enumerate(self._cc_order.tolist()):
            ch = self._cc_child[k]
            if ch >= 0:
                v_old, v_new = orig_pos[ch] - orig_pos[b], pos[ch] - pos[b]
                lo, ln = float(np.linalg.norm(v_old)), float(np.linalg.norm(v_new))
                if lo > 1e-4 and ln > 1e-4:
                    w_mat[b, :3, :3] = _rot_between(v_old / lo, v_new / ln) @ w_mat[b, :3, :3]
            w_mat[b, :3, 3] = pos[b]

    def apply(self, w_mat: np.ndarray, dt: float = 0.0, state: dict[str, Any] | None = None) -> np.ndarray:
        """Simulate `$cloth_*` proxy meshes and push `skirt_*`/`rope_*`/`cloak*`/`ClothChain` chains and neck scarves in place."""
        self.push_cloth(w_mat, dt=dt, state=state)
        self.push_chains(w_mat, dt=dt, state=state)
        self.push_cloaks(w_mat)
        self.apply_neck_scarves(w_mat)
        self.push_cloth_chains(w_mat)
        return w_mat


def collider_for(game: Any, model_path: str, asset: Any) -> ClothCollider | None:
    """Create a ClothCollider for `asset` if it has `$cloth_*`, `skirt_*`/`rope_*`, `cloak*`, neck scarves, or `ClothChain`."""
    skel = asset.skeleton
    if not skel.bones:
        return None
    has_cloth = skel._cloth is not None
    has_skirt = any(_SKIRT_RE.search(b.name) and "offset" not in b.name.lower() for b in skel.bones)
    has_cloak = skel._cloth is None and any(_CLOAK_BONE_RE.search(b.name) and "offset" not in b.name.lower() for b in skel.bones)
    has_scarf = any(
        _NECK_SCARF_RE.search(b.name) and b.parent >= 0 and skel.bones[b.parent].name.lower() in ("spine_3", "spine_2")
        for b in skel.bones
    )
    chains = cloth_chains(game, model_path, asset)
    if not has_cloth and not has_skirt and not has_cloak and not has_scarf and not chains:
        return None
    shapes = body_shapes(game, model_path, asset)
    proxies = proxy_specs(game, model_path, asset) if has_cloth else []
    p_shapes = proxy_shapes(game, model_path, asset) if has_cloth else None
    if not shapes and not has_scarf and not proxies and not chains:
        return None
    return ClothCollider(asset, shapes, proxies=proxies, proxy_shapes=p_shapes, cloth_chains=chains)


def solve_frames(asset: Any, wp: np.ndarray, wq: np.ndarray, fps: float = 30.0) -> tuple[np.ndarray, np.ndarray]:
    """Apply `$cloth_*` simulation and capsule collision across `(F, M, 3)` / `(F, M, 4)` frames."""
    skel = asset.skeleton
    collider = getattr(skel, "_cloth_collider", None)
    if collider is None and skel._cloth is None:
        return wp, wq
    wp_out = np.asarray(wp, dtype=np.float64).copy()
    wq_out = np.asarray(wq, dtype=np.float64).copy()
    n_frames, n_bones = wp_out.shape[:2]
    w_mat = np.zeros((n_bones, 4, 4), dtype=np.float64)
    w_mat[:, 3, 3] = 1.0
    state = collider.new_state() if collider is not None else None
    step_dt = 1.0 / max(1.0, float(fps))
    for f in range(n_frames):
        w_mat[:, :3, :3] = anim_core.qto_mat(wq_out[f])
        w_mat[:, :3, 3] = wp_out[f]
        if skel._cloth is not None and (collider is None or not collider._proxies):
            cloth, drv, w = skel._cloth
            delta = w_mat[drv] @ skel.inv_rest_w_mat[drv]
            blended = np.einsum("cd,dij->cij", w, delta)
            w_mat[cloth] = blended @ skel.rest_w_mat[cloth]
            w_mat[cloth, :3, :3] = _ortho3(w_mat[cloth, :3, :3])
        if collider is not None:
            collider.apply(w_mat, dt=0.0 if f == 0 else step_dt, state=state)
            for idx_arr in (collider.cloth_idx, collider.chain_bones, collider.cloak_bones, collider.neck_scarf_bones, collider.cloth_chain_bones):
                if len(idx_arr):
                    wp_out[f, idx_arr] = w_mat[idx_arr, :3, 3]
                    wq_out[f, idx_arr] = _mat_to_q(w_mat[idx_arr, :3, :3])
        elif skel._cloth is not None:
            cloth = skel._cloth[0]
            wp_out[f, cloth] = w_mat[cloth, :3, 3]
            wq_out[f, cloth] = _mat_to_q(w_mat[cloth, :3, :3])
    return wp_out.astype(wp.dtype, copy=False), wq_out.astype(wq.dtype, copy=False)
