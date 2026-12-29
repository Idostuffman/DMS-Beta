"""Jiggle bone physics solver ported from Source 2 Viewer (ValveResourceFormat)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from cloth_fix import _rot_between

_JIGGLE_CHAIN_RE = re.compile(r"(hair|ribbon|ponytail|tress|earring|charm|tassel|tail|cape|collar|scarf|tie|dangle)", re.I)
_JIGGLE_SKIP_RE = re.compile(r"(head|twist|helper|ik|target|root|skirt|dress|\$cloth|purse|bag|offset|vol_fix|attach|strap)", re.I)
_PINNED_CACHE: dict[str, set[str]] = {}
_MAX_DT = 0.25
_STEP_CAP_DT = 0.05
_GRAVITY = np.array([0.0, 0.0, -386.0], dtype=np.float64)


@dataclass
class JiggleParams:
    bone: int
    length: float = 6.0
    stiffness: float = 140.0
    damping: float = 24.0
    angle_limit_deg: float = 22.0
    gravity_scale: float = 0.08
    local_axis: tuple[float, float, float] = (1.0, 0.0, 0.0)


@dataclass
class _JiggleState:
    initialized: bool = False
    base_pos: np.ndarray | None = None
    tip_pos: np.ndarray | None = None
    tip_vel: np.ndarray | None = None


class JiggleBoneSolver:
    """Damped tip-spring pendulum simulation for dangling hero bones (hair, ribbons, charms)."""

    def __init__(self, asset: Any, entries: list[JiggleParams], colliders: list[dict[str, Any]] | None = None) -> None:
        self.entries = entries
        self.colliders = colliders or []
        skel = asset.skeleton
        children: dict[int, list[int]] = {}
        for b in skel.bones:
            if b.parent >= 0:
                children.setdefault(b.parent, []).append(b.index)

        self.descendants: list[list[int]] = []
        for e in entries:
            out, stack = [], list(children.get(e.bone, ()))
            while stack:
                c = stack.pop()
                out.append(c)
                stack.extend(children.get(c, ()))
            self.descendants.append(sorted(out))

        self.states = [_JiggleState() for _ in entries]
        n = len(entries)
        self._bone_idx = np.array([e.bone for e in entries], dtype=np.int32)
        self._lengths = np.array([e.length for e in entries], dtype=np.float64)
        self._stiffness = np.array([e.stiffness for e in entries], dtype=np.float64)
        self._damping = np.array([e.damping for e in entries], dtype=np.float64)
        rad_lim = np.radians([e.angle_limit_deg for e in entries])
        self._cos_lim = np.cos(rad_lim)
        self._sin_lim = np.sin(rad_lim)
        self._grav_s = np.array([e.gravity_scale for e in entries], dtype=np.float64)
        axes = np.array([e.local_axis for e in entries], dtype=np.float64) if n else np.zeros((0, 3), dtype=np.float64)
        an = np.sqrt((axes * axes).sum(axis=1, keepdims=True))
        self._local_fwd = np.where(an > 1e-6, axes / np.maximum(an, 1e-6), np.array([[1.0, 0.0, 0.0]], dtype=np.float64)) if n else axes
        self._desc_arr = [np.array(d, dtype=np.int32) for d in self.descendants]


        depths: dict[int, int] = {}
        for b in skel.bones:
            depths[b.index] = 0 if b.parent < 0 else depths.get(b.parent, 0) + 1
        by_depth: dict[int, list[int]] = {}
        for idx_e, e in enumerate(entries):
            by_depth.setdefault(depths.get(e.bone, 0), []).append(idx_e)
        self._levels: list[np.ndarray] = [np.array(by_depth[d], dtype=np.int32) for d in sorted(by_depth)]

        if self.colliders:
            self._c_bones = np.array([c["bone"] for c in self.colliders], dtype=np.int32)
            self._c_a = np.array([c["a"] for c in self.colliders], dtype=np.float64)
            self._c_b = np.array([c["b"] for c in self.colliders], dtype=np.float64)
            self._c_ra = np.array([c["ra"] for c in self.colliders], dtype=np.float64)
            self._c_dr = np.array([c["rb"] - c["ra"] for c in self.colliders], dtype=np.float64)
        else:
            self._c_bones = np.zeros((0,), dtype=np.int32)
            self._c_a = np.zeros((0, 3), dtype=np.float64)
            self._c_b = np.zeros((0, 3), dtype=np.float64)
            self._c_ra = np.zeros((0,), dtype=np.float64)
            self._c_dr = np.zeros((0,), dtype=np.float64)


        if n and len(self._c_bones):
            rest_m = np.asarray(skel.rest_w_mat, dtype=np.float64)
            Mc_r = rest_m[self._c_bones]
            p0_r = np.einsum("kij,kj->ki", Mc_r[:, :3, :3], self._c_a) + Mc_r[:, :3, 3]
            p1_r = np.einsum("kij,kj->ki", Mc_r[:, :3, :3], self._c_b) + Mc_r[:, :3, 3]
            ab_r = p1_r - p0_r
            ab2_r = np.maximum(1e-9, (ab_r * ab_r).sum(axis=1))
            Me_r = rest_m[self._bone_idx]
            fwds_r = np.einsum("aij,aj->ai", Me_r[:, :3, :3], self._local_fwd)
            fn_r = np.sqrt((fwds_r * fwds_r).sum(axis=1, keepdims=True))
            fwds_r = np.where(fn_r > 1e-6, fwds_r / np.maximum(fn_r, 1e-6), np.array([[1.0, 0.0, 0.0]]))
            tips_r = Me_r[:, :3, 3] + fwds_r * self._lengths[:, None]
            diff0_r = tips_r[:, None, :] - p0_r[None, :, :]
            t_r = np.clip((diff0_r * ab_r[None, :, :]).sum(axis=2) / ab2_r[None, :], 0.0, 1.0)
            cl_r = p0_r[None, :, :] + t_r[:, :, None] * ab_r[None, :, :]
            rad_r = self._c_ra[None, :] + t_r * self._c_dr[None, :] + 0.35
            dist_r = np.linalg.norm(tips_r[:, None, :] - cl_r, axis=2)
            self._col_active = dist_r >= rad_r
        else:
            self._col_active = np.ones((n, len(self._c_bones)), dtype=bool)

        self._init = np.zeros((n,), dtype=bool)
        self._tip = np.zeros((n, 3), dtype=np.float64)
        self._vel = np.zeros((n, 3), dtype=np.float64)

    def reset(self) -> None:
        self._init[:] = False
        self._tip[:] = 0.0
        self._vel[:] = 0.0
        for st in self.states:
            st.initialized = False
            st.base_pos = None
            st.tip_pos = None
            st.tip_vel = None

    def evaluate(
        self,
        w_mat: np.ndarray,
        dt: float,
        skip_bones: frozenset[int] | set[int] | None = None,
    ) -> None:
        """Step jiggle bones on `(M, 4, 4)` model-space `w_mat` in place."""
        if not self.entries:
            return
        if dt <= 0.0 or dt > _MAX_DT:
            self.reset()
            return
        dt = min(dt, _STEP_CAP_DT)
        substeps = max(1, min(3, int(math.ceil(dt * 90.0))))
        h = dt / substeps

        has_col = len(self._c_bones) > 0
        if has_col:
            Mc = w_mat[self._c_bones].astype(np.float64, copy=False)
            p0 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._c_a) + Mc[:, :3, 3]
            p1 = np.einsum("kij,kj->ki", Mc[:, :3, :3], self._c_b) + Mc[:, :3, 3]
            ab = p1 - p0
            ab2 = np.maximum(1e-9, (ab * ab).sum(axis=1))

        for lv in self._levels:
            if skip_bones:
                active_mask = np.array([int(self._bone_idx[i]) not in skip_bones for i in lv.tolist()], dtype=bool)
                if (~active_mask).any():
                    self._init[lv[~active_mask]] = False
                active = lv[active_mask]
                if len(active) == 0:
                    continue
            else:
                active = lv

            bones = self._bone_idx[active]
            Ms = w_mat[bones].astype(np.float64)
            bases = Ms[:, :3, 3]
            fwds = np.einsum("aij,aj->ai", Ms[:, :3, :3], self._local_fwd[active])
            fn = np.sqrt((fwds * fwds).sum(axis=1, keepdims=True))
            fwds = np.where(fn > 1e-6, fwds / np.maximum(fn, 1e-6), np.array([[1.0, 0.0, 0.0]], dtype=np.float64))
            lens = self._lengths[active]
            goals = bases + fwds * lens[:, None]

            uninit = ~self._init[active]
            if uninit.any():
                ua = active[uninit]
                self._tip[ua] = goals[uninit]
                self._vel[ua] = 0.0
                self._init[ua] = True
                if uninit.all():
                    continue
                keep = ~uninit
                active = active[keep]
                bones = bones[keep]
                Ms = Ms[keep]
                bases = bases[keep]
                fwds = fwds[keep]
                lens = lens[keep]
                goals = goals[keep]

            tip = self._tip[active].copy()
            vel = self._vel[active].copy()
            stiff = self._stiffness[active][:, None]
            damp = self._damping[active][:, None]
            cl_lim = self._cos_lim[active]
            sl_lim = self._sin_lim[active]
            grav = np.outer(self._grav_s[active], _GRAVITY)

            for _ in range(substeps):
                vel += ((goals - tip) * stiff - vel * damp + grav) * h
                tip += vel * h
                delta = tip - bases
                dist = np.sqrt((delta * delta).sum(axis=1, keepdims=True))
                dir_v = np.where(dist > 1e-6, delta / np.maximum(dist, 1e-6), fwds)
                dot = (dir_v * fwds).sum(axis=1)
                over = dot < cl_lim
                if over.any():
                    perp = dir_v[over] - fwds[over] * dot[over, None]
                    pn = np.sqrt((perp * perp).sum(axis=1, keepdims=True))
                    ok = pn[:, 0] > 1e-6
                    if ok.any():
                        idx_o = np.nonzero(over)[0][ok]
                        dir_v[idx_o] = fwds[idx_o] * cl_lim[idx_o, None] + (perp[ok] / pn[ok]) * sl_lim[idx_o, None]
                tip = bases + dir_v * lens[:, None]
                if has_col:
                    diff0 = tip[:, None, :] - p0[None, :, :]
                    t = np.clip((diff0 * ab[None, :, :]).sum(axis=2) / ab2[None, :], 0.0, 1.0)
                    cl = p0[None, :, :] + t[:, :, None] * ab[None, :, :]
                    rad = self._c_ra[None, :] + t * self._c_dr[None, :] + 0.35
                    diff = tip[:, None, :] - cl
                    d2 = (diff * diff).sum(axis=2)
                    pen = np.where(self._col_active[active], rad - np.sqrt(d2), -1e9)
                    max_k = pen.argmax(axis=1)
                    max_p = pen[np.arange(len(active)), max_k]
                    hits = np.nonzero(max_p > 0.0)[0]
                    for hi in hits:
                        ki = int(max_k[hi])
                        cd = math.sqrt(float(d2[hi, ki]))
                        n = diff[hi, ki] / cd if cd > 1e-6 else fwds[hi]
                        pushed = cl[hi, ki] + n * rad[hi, ki] - bases[hi]
                        pn2 = math.sqrt(float(pushed[0] * pushed[0] + pushed[1] * pushed[1] + pushed[2] * pushed[2]))
                        if pn2 > 1e-6:
                            tip[hi] = bases[hi] + (pushed / pn2) * lens[hi]

            final_dir = tip - bases
            fd = np.sqrt((final_dir * final_dir).sum(axis=1, keepdims=True))
            ok_f = fd[:, 0] > 1e-6
            final_dir = np.where(ok_f[:, None], final_dir / np.maximum(fd, 1e-6), fwds)
            vel -= final_dir * (vel * final_dir).sum(axis=1, keepdims=True)
            self._tip[active] = tip
            self._vel[active] = vel

            for idx_l, i in enumerate(active.tolist()):
                if not ok_f[idx_l]:
                    continue
                b = int(bones[idx_l])
                cur_M = Ms[idx_l]
                cur_base = bases[idx_l]
                cur_fwd = fwds[idx_l]
                tdir = final_dir[idx_l]
                dot_c = float(cur_fwd[0] * tdir[0] + cur_fwd[1] * tdir[1] + cur_fwd[2] * tdir[2])
                if dot_c > 1.0 - 1e-7:
                    continue
                R = _rot_between(cur_fwd, tdir)
                w_mat[b, :3, :3] = (R @ cur_M[:3, :3]).astype(w_mat.dtype)
                desc = self._desc_arr[i]
                if len(desc):
                    d_pos = w_mat[desc, :3, 3].astype(np.float64) - cur_base
                    w_mat[desc, :3, 3] = (cur_base + d_pos @ R.T).astype(w_mat.dtype)
                    w_mat[desc, :3, :3] = np.einsum("ij,njk->nik", R, w_mat[desc, :3, :3]).astype(w_mat.dtype)


def _pinned_chain_bones(game: Any, model_path: str) -> set[str]:
    """Return lowercased bone names marked `simulate = false` in `.vmdl` `ClothChain` blocks."""
    if model_path and model_path in _PINNED_CACHE:
        return _PINNED_CACHE[model_path]
    pinned: set[str] = set()
    if game is not None and model_path:
        try:
            text = (game.decompile(model_path) / model_path.removesuffix("_c")).read_text("utf-8", errors="replace")
            for m in re.finditer(r'joint_name\s*=\s*"([^"]+)"[^}]*\bsimulate\s*=\s*false\b', text):
                pinned.add(m[1].lower())
        except (RuntimeError, OSError):
            pass
    if model_path:
        _PINNED_CACHE[model_path] = pinned
    return pinned


def solver_for(game: Any, model_path: str, asset: Any) -> JiggleBoneSolver | None:
    """Create a `JiggleBoneSolver` for secondary dangling bone chains on `asset`."""
    import cloth_fix
    skel = asset.skeleton
    if not skel.bones:
        return None
    pinned = _pinned_chain_bones(game, model_path)
    children: dict[int, list[int]] = {}
    for b in skel.bones:
        if b.parent >= 0:
            children.setdefault(b.parent, []).append(b.index)
    entries: list[JiggleParams] = []
    rest = skel.rest_w_pos
    for b in skel.bones:
        if not _JIGGLE_CHAIN_RE.search(b.name) or _JIGGLE_SKIP_RE.search(b.name) or b.name.lower() in pinned:
            continue
        kids = children.get(b.index, ())
        if not kids:
            continue
        delta = rest[kids[0]] - rest[b.index]
        raw_len = float(np.linalg.norm(delta))
        length = max(2.5, min(14.0, raw_len))
        if raw_len > 1e-6:
            v_local = skel.rest_w_mat[b.index, :3, :3].T @ (delta / raw_len)
            local_axis = (float(v_local[0]), float(v_local[1]), float(v_local[2]))
        else:
            local_axis = (1.0, 0.0, 0.0)
        entries.append(JiggleParams(bone=b.index, length=length, local_axis=local_axis))
    if not entries:
        return None
    colliders = cloth_fix.body_shapes(game, model_path, asset)
    return JiggleBoneSolver(asset, entries, colliders)
