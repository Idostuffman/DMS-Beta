"""Source 2 bone constraint solver ported from Source 2 Viewer (ValveResourceFormat)."""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np

from cloth_fix import _mat_to_q
from tools import anim_core

_SOLVER_CACHE: dict[str, list[dict[str, Any]]] = {}
_KINDS = ("TiltTwist", "Orient", "Aim", "Point", "Parent")


def _euler_pyr_to_q(angles_deg: list[float]) -> np.ndarray:
    """Convert Source 2 `[pitch, yaw, roll]` degrees (Ry * Rx? -> Rz(yaw) @ Ry(pitch) @ Rx(roll)) to xyzw quaternion."""
    p, y, r = (math.radians(float(x)) for x in (angles_deg + [0.0, 0.0, 0.0])[:3])
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    cr, sr = math.cos(r), math.sin(r)
    R = np.array([
        [cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
        [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
        [-sp, sr * cp, cr * cp],
    ], dtype=np.float64)
    return _mat_to_q(R)


def _slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    q0 = anim_core.qnorm(np.asarray(q0, dtype=np.float64))
    q1 = anim_core.qnorm(np.asarray(q1, dtype=np.float64))
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    if dot > 0.9995:
        return anim_core.qnorm(q0 + t * (q1 - q0))
    theta0 = math.acos(min(1.0, max(-1.0, dot)))
    theta = theta0 * t
    sin0 = math.sin(theta0)
    s0 = math.cos(theta) - dot * math.sin(theta) / sin0
    s1 = math.sin(theta) / sin0
    return anim_core.qnorm(s0 * q0 + s1 * q1)


def _matching_brace(text: str, open_pos: int) -> int:
    depth, i, n = 0, open_pos, len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


def _num_list(block: str, key: str, count: int) -> list[float]:
    m = re.search(rf"\b{key}\s*=\s*\[([^\]]*)\]", block)
    if not m:
        return [0.0] * count
    vals = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", m[1])]
    return (vals + [0.0] * count)[:count]


def _parse_child(block: str) -> dict[str, Any]:
    bm = re.search(r'\bparent_bone\s*=\s*"([^"]*)"', block)
    wm = re.search(r"\bweight\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", block)
    return {
        "bone": bm[1] if bm else "",
        "weight": float(wm[1]) if wm else 1.0,
        "origin": _num_list(block, "relative_origin", 3),
        "angles": _num_list(block, "relative_angles", 3),
    }


def parse_vmdl_constraints(vmdl_text: str) -> list[dict[str, Any]]:
    """Extract `AnimConstraint*` definitions from a decompiled `.vmdl` `AnimConstraintList`."""
    m_list = re.search(r'_class\s*=\s*"AnimConstraintList"', vmdl_text)
    if not m_list:
        return []
    open_list = vmdl_text.rfind("{", 0, m_list.start())
    if open_list < 0:
        return []
    close_list = _matching_brace(vmdl_text, open_list)
    if close_list < 0:
        return []
    section = vmdl_text[open_list:close_list + 1]

    out: list[dict[str, Any]] = []
    pat = re.compile(r'_class\s*=\s*"AnimConstraint(' + "|".join(_KINDS) + r')"')
    for m in pat.finditer(section):
        kind = m[1]
        b_start = section.rfind("{", 0, m.start())
        if b_start < 0:
            continue
        b_end = _matching_brace(section, b_start)
        if b_end < 0:
            continue
        block = section[b_start:b_end + 1]
        if "AnimConstraintAttachmentInput" in block:
            continue
        slaves: list[dict[str, Any]] = []
        targets: list[dict[str, Any]] = []
        for cm in re.finditer(r'_class\s*=\s*"AnimConstraint(Slave|BoneInput)"', block):
            c_start = block.rfind("{", 0, cm.start())
            c_end = _matching_brace(block, c_start) if c_start >= 0 else -1
            if c_end < 0:
                continue
            parsed = _parse_child(block[c_start:c_end + 1])
            if cm[1] == "Slave":
                slaves.append(parsed)
            else:
                targets.append(parsed)
        if not slaves or not targets:
            continue
        ia = re.search(r"\binput_axis\s*=\s*(\d+)", block)
        sa = re.search(r"\bslave_axis\s*=\s*(\d+)", block)
        ut = re.search(r"\bup_type\s*=\s*(\d+)", block)
        out.append({
            "kind": kind,
            "slaves": slaves,
            "targets": targets,
            "input_axis": int(ia[1]) if ia else 0,
            "slave_axis": int(sa[1]) if sa else 0,
            "up_type": int(ut[1]) if ut else 0,
            "up_vector": _num_list(block, "up_vector", 3),
            "aim_offset": _num_list(block, "aim_offset", 3),
        })
    return out


def _twist_angle(q: np.ndarray, axis: int) -> float:
    """Port of VRF `TiltTwist.TwistAngle(Quaternion rotation, int axis)`."""
    R = anim_core.qto_mat(anim_core.qnorm(q))
    basis = R.T
    axis1 = (axis + 1) % 3
    axis2 = (axis + 2) % 3
    eps = 1e-4
    diagonal = max(-1.0, min(1.0, round(float(basis[axis, axis]) * 1e7) / 1e7))
    tilt = math.acos(diagonal + 1.0) if diagonal < 0.0 else math.acos(1.0 - diagonal)
    if abs(tilt - math.pi / 2.0) > eps:
        a, b = float(basis[axis, axis1]), float(basis[axis, axis2])
        inv_len = 1.0 / max(math.sqrt(a * a + b * b), 1e-38)
        a *= inv_len
        b *= inv_len
        m1, m2 = float(basis[axis1, axis]), float(basis[axis2, axis])
        return math.atan2(m2 * a - m1 * b, -m1 * a - m2 * b)
    d1 = float(basis[axis1, axis1])
    if abs(d1 - 1.0) <= eps:
        return 0.0
    return math.atan2(float(basis[axis1, axis2]), d1)


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else np.zeros(3, dtype=np.float64)


def _aim_basis_q(
    cur_p: np.ndarray,
    aim_pos: np.ndarray,
    up_type: int,
    up_vec: np.ndarray,
    up_mat: np.ndarray | None,
    has_rest: bool,
) -> np.ndarray | None:
    fwd = _norm(aim_pos - cur_p)
    if float(np.linalg.norm(fwd)) < 1e-6:
        return None
    if up_type == 2 and up_mat is not None:
        up_raw = _norm(up_mat[:3, :3] @ up_vec)
    elif up_type in (0, 3) and up_mat is not None and (float(np.linalg.norm(up_vec)) < 1e-6 or (up_type == 0 and not has_rest)):
        up_raw = _norm(up_mat[:3, 3] - cur_p)
    else:
        up_raw = _norm(up_vec)
    if float(np.linalg.norm(up_raw)) < 1e-6:
        up_raw = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    up = _norm(up_raw - fwd * float(np.dot(up_raw, fwd)))
    if float(np.linalg.norm(up)) < 1e-6:
        ortho = np.array([0.0, 0.0, 1.0]) if abs(fwd[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        up = _norm(ortho - fwd * float(np.dot(ortho, fwd)))
    side = _norm(np.cross(fwd, up))
    return _mat_to_q(np.column_stack([side, fwd, up]))


class BoneConstraintSolver:
    """Evaluates Source 2 `.vmdl` `AnimConstraintList` constraints on model-space bone matrices."""

    def __init__(self, asset: Any, definitions: list[dict[str, Any]]) -> None:
        skel = asset.skeleton
        by_lower = {b.name.lower(): b.index for b in skel.bones}
        children: dict[int, list[int]] = {}
        for b in skel.bones:
            if b.parent >= 0:
                children.setdefault(b.parent, []).append(b.index)

        def descendants(idx: int) -> list[int]:
            out, stack = [], list(children.get(idx, ()))
            while stack:
                c = stack.pop()
                out.append(c)
                stack.extend(children.get(c, ()))
            return sorted(out)

        rest_raw = getattr(skel, "rest_w_mat", None)
        rest_mat = (
            np.asarray(rest_raw, dtype=np.float64)
            if rest_raw is not None and len(rest_raw) == len(skel.bones)
            else None
        )
        has_rest = rest_mat is not None

        self._constraints: list[dict[str, Any]] = []
        self._handled: set[int] = set()
        for d in definitions:
            slaves = []
            ok = True
            for s in d["slaves"]:
                idx = by_lower.get(s["bone"].lower())
                if idx is None:
                    ok = False
                    break
                slaves.append({
                    "bone": idx,
                    "name": s["bone"].lower(),
                    "parent": skel.bones[idx].parent,
                    "weight": float(s["weight"]),
                    "descendants": descendants(idx),
                })
            if not ok:
                continue
            targets = []
            for t in d["targets"]:
                idx = by_lower.get(t["bone"].lower())
                if idx is None:
                    ok = False
                    break
                oq = _euler_pyr_to_q(t["angles"])
                op = np.asarray(t["origin"], dtype=np.float64)
                targets.append({
                    "bone": idx,
                    "parent": skel.bones[idx].parent,
                    "weight": float(t["weight"]),
                    "pos": op,
                    "rot": oq,
                    "inv_rot": anim_core.qconj(oq),
                    "has_offset": bool(np.linalg.norm(op) > 1e-4 or abs(float(oq[3])) < 0.9999),
                })
            if not ok:
                continue

            kind = d["kind"]
            up_type = int(d.get("up_type", 0))
            up_vec = np.asarray(d.get("up_vector", [0.0, 0.0, 0.0]), dtype=np.float64)
            has_up_tgt = bool(len(targets) > 1 and (targets[-1]["weight"] == 0.0 or up_type in (0, 2)))

            if kind == "TiltTwist":
                t0 = targets[0]
                s0 = slaves[0]
                if rest_mat is not None:
                    q_tr = _mat_to_q(rest_mat[t0["bone"], :3, :3])
                    if t0["parent"] >= 0:
                        q_tr = anim_core.qmul(anim_core.qconj(_mat_to_q(rest_mat[t0["parent"], :3, :3])), q_tr)
                    t0["rest_local_inv"] = anim_core.qconj(q_tr)
                    q_sr = _mat_to_q(rest_mat[s0["bone"], :3, :3])
                    if s0["parent"] >= 0:
                        q_sr = anim_core.qmul(anim_core.qconj(_mat_to_q(rest_mat[s0["parent"], :3, :3])), q_sr)
                    s0["rest_local"] = q_sr
                else:
                    t0["rest_local_inv"] = t0["inv_rot"]
                    s0["rest_local"] = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
            elif kind == "Aim":
                aim_targets = targets[:-1] if has_up_tgt else targets
                w_tot = sum(t["weight"] for t in aim_targets)
                for s in slaves:
                    s["aim_rest_off"] = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
                    if rest_mat is not None and w_tot > 1e-6:
                        aim_pos_r = sum(rest_mat[t["bone"], :3, 3] * t["weight"] for t in aim_targets) / w_tot
                        up_m_r = rest_mat[targets[-1]["bone"]] if has_up_tgt else None
                        q_aim_r = _aim_basis_q(rest_mat[s["bone"], :3, 3], aim_pos_r, up_type, up_vec, up_m_r, True)
                        if q_aim_r is not None:
                            s["aim_rest_off"] = anim_core.qmul(anim_core.qconj(q_aim_r), _mat_to_q(rest_mat[s["bone"], :3, :3]))
            elif kind == "Orient":
                for s in slaves:
                    if rest_mat is not None:
                        q_sr = _mat_to_q(rest_mat[s["bone"], :3, :3])
                        s["orient_offs"] = [
                            anim_core.qmul(anim_core.qconj(_mat_to_q(rest_mat[t["bone"], :3, :3])), q_sr)
                            for t in targets
                        ]
                    else:
                        s["orient_offs"] = None
            elif kind in ("Point", "Parent"):
                for s in slaves:
                    if rest_mat is not None:
                        p_sr = rest_mat[s["bone"], :3, 3]
                        q_sr = _mat_to_q(rest_mat[s["bone"], :3, :3])
                        s["pos_offs"] = [
                            anim_core.qrot(
                                anim_core.qconj(_mat_to_q(rest_mat[t["bone"], :3, :3])),
                                p_sr - rest_mat[t["bone"], :3, 3],
                            )
                            for t in targets
                        ]
                        s["orient_offs"] = [
                            anim_core.qmul(anim_core.qconj(_mat_to_q(rest_mat[t["bone"], :3, :3])), q_sr)
                            for t in targets
                        ]
                    else:
                        s["pos_offs"] = None
                        s["orient_offs"] = None

            for s in slaves:
                self._handled.add(s["bone"])
            self._constraints.append({
                **d,
                "slaves": slaves,
                "targets": targets,
                "has_rest": has_rest,
                "has_up_tgt": has_up_tgt,
                "up_vec_arr": up_vec,
            })

    @property
    def count(self) -> int:
        return len(self._constraints)

    def handles(self, bone_idx: int) -> bool:
        return bone_idx in self._handled

    @staticmethod
    def _write_back(w_mat: np.ndarray, slave: dict[str, Any], new_pos: np.ndarray, new_rot: np.ndarray, prev_mat: np.ndarray) -> None:
        idx = slave["bone"]
        new_m = np.eye(4, dtype=np.float64)
        new_m[:3, :3] = anim_core.qto_mat(new_rot)
        new_m[:3, 3] = new_pos
        if slave["descendants"]:
            delta = new_m @ np.linalg.inv(prev_mat)
            desc = slave["descendants"]
            w_mat[desc] = np.einsum("ij,njk->nik", delta, w_mat[desc])
        w_mat[idx] = new_m

    @staticmethod
    def _target_pose(t: dict[str, Any], w_mat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        M = w_mat[t["bone"]].astype(np.float64)
        p = M[:3, 3].copy()
        q = _mat_to_q(M[:3, :3])
        if t["has_offset"]:
            p = p + anim_core.qrot(q, t["pos"])
            q = anim_core.qmul(q, t["rot"])
        return p, q

    def evaluate(self, w_mat: np.ndarray, skip_bones: frozenset[str] | set[str] | None = None) -> None:
        """Evaluate all constraints in compiled order on `(M, 4, 4)` `w_mat` in place."""
        for c in self._constraints:
            kind = c["kind"]
            slaves = c["slaves"]
            if skip_bones and all(s["name"] in skip_bones for s in slaves):
                continue

            if kind == "TiltTwist":
                s = slaves[0]
                if skip_bones and s["name"] in skip_bones:
                    continue
                t = c["targets"][0]
                q_tgt = _mat_to_q(w_mat[t["bone"], :3, :3])
                if t["parent"] >= 0:
                    q_pa = _mat_to_q(w_mat[t["parent"], :3, :3])
                    q_tgt = anim_core.qmul(anim_core.qconj(q_pa), q_tgt)
                ang = _twist_angle(anim_core.qmul(t["rest_local_inv"], q_tgt), c["input_axis"]) * s["weight"]
                axis_vec = np.zeros(3, dtype=np.float64)
                axis_vec[max(0, min(2, c["slave_axis"]))] = 1.0
                local_q = anim_core.qmul(anim_core.qaxis(axis_vec, math.degrees(ang)), s["rest_local"])
                prev_m = w_mat[s["bone"]].astype(np.float64).copy()
                if s["parent"] >= 0:
                    pa_q = _mat_to_q(w_mat[s["parent"], :3, :3])
                    new_q = anim_core.qmul(pa_q, local_q)
                else:
                    new_q = local_q
                self._write_back(w_mat, s, prev_m[:3, 3], new_q, prev_m)

            elif kind == "Orient":
                for s in slaves:
                    if skip_bones and s["name"] in skip_bones:
                        continue
                    q_blend, w_tot = None, 0.0
                    offs = s.get("orient_offs")
                    for ti, t in enumerate(c["targets"]):
                        if offs is not None:
                            q_t = anim_core.qmul(_mat_to_q(w_mat[t["bone"], :3, :3]), offs[ti])
                        else:
                            _p, q_t = self._target_pose(t, w_mat)
                        tw = t["weight"]
                        if q_blend is None:
                            q_blend, w_tot = q_t, tw
                        else:
                            w_tot += tw
                            if w_tot > 1e-6:
                                q_blend = _slerp(q_blend, q_t, tw / w_tot)
                    if q_blend is None:
                        continue
                    wt = w_tot * s["weight"]
                    if abs(wt) <= 1e-4:
                        continue
                    prev_m = w_mat[s["bone"]].astype(np.float64).copy()
                    cur_q = _mat_to_q(prev_m[:3, :3])
                    new_q = q_blend if abs(wt - 1.0) <= 1e-4 else _slerp(cur_q, q_blend, wt)
                    self._write_back(w_mat, s, prev_m[:3, 3], new_q, prev_m)

            elif kind == "Point":
                for s in slaves:
                    if skip_bones and s["name"] in skip_bones:
                        continue
                    pos_sum, w_tot = np.zeros(3, dtype=np.float64), 0.0
                    offs = s.get("pos_offs")
                    for ti, t in enumerate(c["targets"]):
                        if offs is not None:
                            Mt = w_mat[t["bone"]].astype(np.float64)
                            p_t = Mt[:3, 3] + anim_core.qrot(_mat_to_q(Mt[:3, :3]), offs[ti])
                        else:
                            p_t, _q = self._target_pose(t, w_mat)
                        pos_sum += p_t * t["weight"]
                        w_tot += t["weight"]
                    if w_tot <= 1e-6:
                        continue
                    target_pos = pos_sum / w_tot
                    wt = w_tot * s["weight"]
                    if abs(wt) <= 1e-4:
                        continue
                    prev_m = w_mat[s["bone"]].astype(np.float64).copy()
                    cur_q = _mat_to_q(prev_m[:3, :3])
                    new_p = target_pos if abs(wt - 1.0) <= 1e-4 else (1.0 - wt) * prev_m[:3, 3] + wt * target_pos
                    self._write_back(w_mat, s, new_p, cur_q, prev_m)

            elif kind == "Parent":
                for s in slaves:
                    if skip_bones and s["name"] in skip_bones:
                        continue
                    pos_sum, q_blend, w_tot = np.zeros(3, dtype=np.float64), None, 0.0
                    poffs, ooffs = s.get("pos_offs"), s.get("orient_offs")
                    for ti, t in enumerate(c["targets"]):
                        if poffs is not None and ooffs is not None:
                            Mt = w_mat[t["bone"]].astype(np.float64)
                            qt_raw = _mat_to_q(Mt[:3, :3])
                            p_t = Mt[:3, 3] + anim_core.qrot(qt_raw, poffs[ti])
                            q_t = anim_core.qmul(qt_raw, ooffs[ti])
                        else:
                            p_t, q_t = self._target_pose(t, w_mat)
                        tw = t["weight"]
                        pos_sum += p_t * tw
                        if q_blend is None:
                            q_blend, w_tot = q_t, tw
                        else:
                            w_tot += tw
                            if w_tot > 1e-6:
                                q_blend = _slerp(q_blend, q_t, tw / w_tot)
                    if q_blend is None or w_tot <= 1e-6:
                        continue
                    target_pos = pos_sum / w_tot
                    wt = w_tot * s["weight"]
                    if abs(wt) <= 1e-4:
                        continue
                    prev_m = w_mat[s["bone"]].astype(np.float64).copy()
                    cur_q = _mat_to_q(prev_m[:3, :3])
                    new_p = target_pos if abs(wt - 1.0) <= 1e-4 else (1.0 - wt) * prev_m[:3, 3] + wt * target_pos
                    new_q = q_blend if abs(wt - 1.0) <= 1e-4 else _slerp(cur_q, q_blend, wt)
                    self._write_back(w_mat, s, new_p, new_q, prev_m)

            elif kind == "Aim":
                targets = c["targets"]
                has_up_tgt = c["has_up_tgt"]
                if has_up_tgt:
                    if len(targets) <= 1:
                        continue
                    aim_targets = targets[:-1]
                    up_mat = w_mat[targets[-1]["bone"]].astype(np.float64)
                else:
                    aim_targets = targets
                    up_mat = None
                pos_sum, w_tot = np.zeros(3, dtype=np.float64), 0.0
                for t in aim_targets:
                    if c["has_rest"]:
                        p_t = w_mat[t["bone"], :3, 3].astype(np.float64)
                    else:
                        p_t, _q = self._target_pose(t, w_mat)
                    pos_sum += p_t * t["weight"]
                    w_tot += t["weight"]
                if w_tot <= 1e-6:
                    continue
                aim_pos = pos_sum / w_tot
                for s in slaves:
                    if skip_bones and s["name"] in skip_bones:
                        continue
                    wt = w_tot * s["weight"]
                    if abs(wt) <= 1e-4:
                        continue
                    prev_m = w_mat[s["bone"]].astype(np.float64).copy()
                    cur_p = prev_m[:3, 3]
                    cur_q = _mat_to_q(prev_m[:3, :3])
                    q_aim = _aim_basis_q(cur_p, aim_pos, c["up_type"], c["up_vec_arr"], up_mat, c["has_rest"])
                    if q_aim is None:
                        continue
                    aim_q = anim_core.qmul(q_aim, s["aim_rest_off"])
                    new_q = aim_q if abs(wt - 1.0) <= 1e-4 else _slerp(cur_q, aim_q, wt)
                    self._write_back(w_mat, s, cur_p, new_q, prev_m)


def solver_for(game: Any, model_path: str, asset: Any) -> BoneConstraintSolver | None:
    """Create and cache a `BoneConstraintSolver` for `model_path`, or `None` if it has no constraints."""
    if game is None or not model_path or not asset.skeleton.bones:
        return None
    defs = _SOLVER_CACHE.get(model_path)
    if defs is None:
        try:
            vmdl_dir = game.decompile(model_path)
            vmdl = next(iter(vmdl_dir.rglob("*.vmdl")), None)
            defs = parse_vmdl_constraints(vmdl.read_text("utf-8", errors="replace")) if vmdl else []
        except (RuntimeError, OSError):
            defs = []
        _SOLVER_CACHE[model_path] = defs
    if not defs:
        return None
    solver = BoneConstraintSolver(asset, defs)
    return solver if solver.count > 0 else None
