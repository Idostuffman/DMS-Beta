"""Fast pure-NumPy post-skinning cloth-vs-body surface clearance guard for Studio preview."""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from tools import cloth_fix

_BODY_BONE_RE = re.compile(r"^(pelvis|spine_\d|neck_\d|head|leg_upper_[lr]|leg_lower_[lr]|clavicle_[lr])$", re.I)
_CLOTH_BONE_NAME_RE = re.compile(r"(?:^|_)(?:skirt|cloak|scarf|apron|robe|cape|coat|dress|rope)(?:_|\d|$)", re.I)
_GUARD_CACHE: dict[tuple[str, int, tuple[int, ...]], "SurfaceGuard | None"] = {}


def _bone_segments(skel: Any) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Return `(p0_rest, p1_rest)` segment endpoints in rest world space for each skeleton bone."""
    bones = skel.bones
    rest = np.asarray(skel.rest_w_mat, dtype=np.float32)
    children: dict[int, list[int]] = {}
    for b in bones:
        if b.parent >= 0:
            children.setdefault(b.parent, []).append(b.index)
    segs: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    for b in bones:
        p0 = rest[b.index, :3, 3]
        ch = children.get(b.index, [])
        best_p1 = None
        best_len = 0.0
        for ci in ch:
            p1 = rest[ci, :3, 3]
            ln = float(np.linalg.norm(p1 - p0))
            if ln > best_len:
                best_len = ln
                best_p1 = p1
        if best_p1 is None or best_len < 0.5:
            best_p1 = p0 + rest[b.index, :3, 2] * 4.0
        segs[b.index] = (p0, best_p1)
    return segs


class SurfaceGuard:
    """Pushes skinned cloth vertices out of curved body surfaces in < 5 ms/frame."""

    def __init__(self, asset: Any, cloth_chains: list[dict[str, Any]] | None = None) -> None:
        self.ok = False
        self._n_prims = len(asset.primitives)
        self._prim_nverts = [len(p.v_rest) for p in asset.primitives]
        skel = asset.skeleton
        if not skel.bones or not asset.primitives:
            return

        cloth_set: set[int] = set(skel._cloth[0].tolist()) if skel._cloth is not None else set()
        for ch in cloth_chains or ():
            for j in ch.get("joints", ()):
                cloth_set.add(int(j["bone"]))
        for b in skel.bones:
            if _CLOTH_BONE_NAME_RE.search(b.name):
                cloth_set.add(b.index)
        if not cloth_set:
            return

        body_set = {b.index for b in skel.bones if _BODY_BONE_RE.match(b.name)} - cloth_set
        if not body_set:
            return

        cloth_arr = np.array(sorted(cloth_set), dtype=np.int32)
        body_arr = np.array(sorted(body_set), dtype=np.int32)
        segs = _bone_segments(skel)
        inv_rest = np.asarray(skel.inv_rest_w_mat, dtype=np.float32)

        b_p_l: list[np.ndarray] = []
        b_v_l: list[np.ndarray] = []
        b_pos_l: list[np.ndarray] = []
        b_nrm_l: list[np.ndarray] = []
        b_ax_l: list[np.ndarray] = []
        b_bone_l: list[np.ndarray] = []

        c_p_l: list[np.ndarray] = []
        c_v_l: list[np.ndarray] = []
        c_pos_l: list[np.ndarray] = []
        c_w_l: list[np.ndarray] = []
        tri_lists: list[tuple[int, np.ndarray]] = []

        for pi, p in enumerate(asset.primitives):
            if not p.shown or len(p.indices) == 0:
                continue
            u = np.unique(p.indices)
            ji, wi = p.joint_indices[u], p.joint_weights[u]
            cw = (np.isin(ji, cloth_arr) * wi).sum(axis=1)
            bw = (np.isin(ji, body_arr) * wi).sum(axis=1)

            bs = (bw >= 0.65) & (cw < 0.02)
            if bs.any():
                ub = u[bs]
                jib = ji[bs]
                wib = wi[bs]
                dom = jib[np.arange(len(ub)), np.argmax(wib, axis=1)]
                pos_b = p.v_rest[ub].astype(np.float32)
                nrm_b = p.n_rest[ub].astype(np.float32)
                nl = np.linalg.norm(nrm_b, axis=1, keepdims=True)
                nrm_b = np.where(nl > 1e-5, nrm_b / np.maximum(nl, 1e-5), np.array([[0.0, 0.0, 1.0]], np.float32))

                ax_pts = np.empty_like(pos_b)
                for bi in np.unique(dom):
                    m = dom == bi
                    p0, p1 = segs.get(int(bi), (pos_b[m].mean(0), pos_b[m].mean(0) + np.array([0.0, 0.0, 4.0], np.float32)))
                    ab = p1 - p0
                    ab2 = max(1e-6, float(ab @ ab))
                    t = np.clip(((pos_b[m] - p0) @ ab) / ab2, 0.0, 1.0)
                    ax_pts[m] = p0 + t[:, None] * ab

                rad = pos_b - ax_pts
                rn = np.linalg.norm(rad, axis=1)
                rad_u = rad / np.maximum(rn[:, None], 1e-5)
                outward = (rn > 0.5) & ((rad_u * nrm_b).sum(axis=1) > 0.25)
                if outward.any():
                    b_p_l.append(np.full(int(outward.sum()), pi, np.int32))
                    b_v_l.append(ub[outward].astype(np.int32))
                    b_pos_l.append(pos_b[outward])
                    b_nrm_l.append(nrm_b[outward])
                    b_ax_l.append(ax_pts[outward])
                    b_bone_l.append(dom[outward].astype(np.int32))

            cs = cw >= 0.30
            if cs.any():
                uc = u[cs]
                c_p_l.append(np.full(len(uc), pi, np.int32))
                c_v_l.append(uc.astype(np.int32))
                c_pos_l.append(p.v_rest[uc].astype(np.float32))
                c_w_l.append(np.clip((cw[cs] - 0.25) / 0.40, 0.0, 1.0).astype(np.float32))
                tri_lists.append((pi, p.indices.reshape(-1, 3)))

        if not b_pos_l or not c_pos_l:
            return

        b_p = np.concatenate(b_p_l)
        b_v = np.concatenate(b_v_l)
        b_pos = np.concatenate(b_pos_l)
        b_nrm = np.concatenate(b_nrm_l)
        b_ax = np.concatenate(b_ax_l)
        b_bone = np.concatenate(b_bone_l)

        b_step = max(2.2, float(np.linalg.norm(b_pos.max(axis=0) - b_pos.min(axis=0))) / 36.0)
        vox = np.floor(b_pos / b_step).astype(np.int64)
        _, kb = np.unique(vox, axis=0, return_index=True)
        self.b_p = b_p[kb]
        self.b_v = b_v[kb]
        self.b_bone = b_bone[kb]
        b_pos_u = b_pos[kb]
        b_nrm_u = b_nrm[kb]
        b_ax_u = b_ax[kb]
        self.b_ax_local = np.einsum("nij,nj->ni", inv_rest[self.b_bone, :3, :3], b_ax_u) + inv_rest[self.b_bone, :3, 3]

        c_p = np.concatenate(c_p_l)
        c_v = np.concatenate(c_v_l)
        c_pos = np.concatenate(c_pos_l)
        c_w = np.concatenate(c_w_l)
        cvox = np.round(c_pos * 1000.0).astype(np.int64)
        _, kc, inv_c = np.unique(cvox, axis=0, return_index=True, return_inverse=True)
        c_pos_u = c_pos[kc]
        self.cw_u = c_w[kc].astype(np.float32)

        cl_step = max(1.8, float(np.linalg.norm(c_pos_u.max(axis=0) - c_pos_u.min(axis=0))) / 48.0)
        cl_vox = np.floor(c_pos_u / cl_step).astype(np.int64)
        _, cl_rep, u_to_cl = np.unique(cl_vox, axis=0, return_index=True, return_inverse=True)
        self._cl_rep = cl_rep.astype(np.int32)
        self._u_to_cl = u_to_cl.astype(np.int32)
        self._cl_pad2 = float((cl_step * 0.9 + 5.0) ** 2)


        prim_to_u: dict[int, dict[int, int]] = {}
        for k in range(len(c_p)):
            prim_to_u.setdefault(int(c_p[k]), {})[int(c_v[k])] = int(inv_c[k])
        edges: set[tuple[int, int]] = set()
        for pi, tris in tri_lists:
            pmap = prim_to_u.get(pi)
            if not pmap:
                continue
            lut = np.full(self._prim_nverts[pi], -1, dtype=np.int32)
            for vi, ui in pmap.items():
                lut[vi] = ui
            utri = lut[tris]
            valid_t = (utri[:, 0] >= 0) & (utri[:, 1] >= 0) & (utri[:, 2] >= 0)
            for a, b, c in utri[valid_t].tolist():
                if a != b:
                    edges.add((a, b) if a < b else (b, a))
                if b != c:
                    edges.add((b, c) if b < c else (c, b))
                if c != a:
                    edges.add((c, a) if c < a else (a, c))
        if edges:
            e_arr = np.array(sorted(edges), dtype=np.int32)
            self._ea = e_arr[:, 0]
            self._eb = e_arr[:, 1]
            self._deg = np.maximum(
                np.bincount(np.concatenate([self._ea, self._eb]), minlength=len(kc)),
                1,
            ).astype(np.float32)[:, None]
        else:
            self._ea = np.zeros(0, dtype=np.int32)
            self._eb = np.zeros(0, dtype=np.int32)
            self._deg = np.ones((len(kc), 1), dtype=np.float32)

        nn_r, d2_r = self._nearest_banded(c_pos_u, b_pos_u)
        diff_r = c_pos_u - b_pos_u[nn_r]
        sd_r = (diff_r * b_nrm_u[nn_r]).sum(axis=1)
        dist_r = np.sqrt(np.maximum(0.0, d2_r))
        self.valid_u = ~((sd_r < -0.35) & (dist_r < 3.0))
        self.margin_u = np.clip(np.where(dist_r < 3.5, np.maximum(sd_r, 0.30), 0.55), 0.30, 0.70).astype(np.float32)

        self.b_by_p = {int(pi): (self.b_v[self.b_p == pi], np.nonzero(self.b_p == pi)[0]) for pi in np.unique(self.b_p)}
        rep_p = c_p[kc]
        rep_v = c_v[kc]
        self.rep_by_p = {int(pi): (rep_v[rep_p == pi], np.nonzero(rep_p == pi)[0]) for pi in np.unique(rep_p)}
        self.c_by_p = {int(pi): (c_v[c_p == pi], inv_c[c_p == pi]) for pi in np.unique(c_p)}
        self.n_b = len(kb)
        self.n_u = len(kc)
        self.ok = True

    @staticmethod
    def _nearest_banded(P: np.ndarray, Q: np.ndarray, n_bands: int = 8, pad: float = 6.5) -> tuple[np.ndarray, np.ndarray]:
        """8-band Z-slab float32 BLAS SGEMM nearest-neighbor lookup."""
        n_pts = len(P)
        nn = np.zeros(n_pts, dtype=np.int32)
        best_d2 = np.full(n_pts, np.inf, dtype=np.float32)
        zmin, zmax = float(Q[:, 2].min()), float(Q[:, 2].max())
        edges = np.linspace(zmin - 1.0, zmax + 1.0, n_bands + 1)
        q2_all = (Q * Q).sum(axis=1)
        for bi in range(n_bands):
            lo, hi = edges[bi], edges[bi + 1]
            if bi == 0:
                pm = P[:, 2] <= hi
            elif bi == n_bands - 1:
                pm = P[:, 2] > lo
            else:
                pm = (P[:, 2] > lo) & (P[:, 2] <= hi)
            if not pm.any():
                continue
            qm = (Q[:, 2] >= lo - pad) & (Q[:, 2] <= hi + pad)
            if not qm.any():
                continue
            pi = np.nonzero(pm)[0]
            qi = np.nonzero(qm)[0]
            Pb, Qb = P[pi], Q[qi]
            d2 = (Pb * Pb).sum(axis=1, keepdims=True) + q2_all[qi][None, :] - 2.0 * (Pb @ Qb.T)
            loc = d2.argmin(axis=1)
            nn[pi] = qi[loc]
            best_d2[pi] = d2[np.arange(len(pi)), loc]
        return nn, best_d2

    def apply(self, bufs: list[Any], world: np.ndarray | None = None) -> int:
        """Push skinned cloth vertices outside nearby body surfaces in place."""
        if not self.ok or len(bufs) != self._n_prims:
            return 0
        for pi in self.b_by_p:
            if bufs[pi] is None or len(bufs[pi][0]) != self._prim_nverts[pi]:
                return 0
        for pi in self.c_by_p:
            if bufs[pi] is None or len(bufs[pi][0]) != self._prim_nverts[pi]:
                return 0

        bp = np.empty((self.n_b, 3), dtype=np.float32)
        bn = np.empty((self.n_b, 3), dtype=np.float32)
        for pi, (vi, dst) in self.b_by_p.items():
            bp[dst] = bufs[pi][0][vi]
            bn[dst] = bufs[pi][1][vi]
        bl = np.linalg.norm(bn, axis=1, keepdims=True)
        bn = np.where(bl > 1e-5, bn / np.maximum(bl, 1e-5), np.array([[0.0, 0.0, 1.0]], np.float32))

        if world is not None:
            W = np.asarray(world, dtype=np.float32)
            b_ax = np.einsum("nij,nj->ni", W[self.b_bone, :3, :3], self.b_ax_local) + W[self.b_bone, :3, 3]
            b_rad = bp - b_ax
            rl = np.linalg.norm(b_rad, axis=1, keepdims=True)
            b_rad = np.where(rl > 1e-5, b_rad / np.maximum(rl, 1e-5), bn)
            bn_safe = 0.75 * bn + 0.25 * b_rad
            sl = np.linalg.norm(bn_safe, axis=1, keepdims=True)
            bn_safe = np.where(sl > 1e-5, bn_safe / np.maximum(sl, 1e-5), bn)
        else:
            bn_safe = bn

        cp = np.empty((self.n_u, 3), dtype=np.float32)
        for pi, (vi, dst) in self.rep_by_p.items():
            cp[dst] = bufs[pi][0][vi]

        bmin = bp.min(axis=0) - 5.0
        bmax = bp.max(axis=0) + 5.0
        cl_pts = cp[self._cl_rep]
        cl_in = np.all((cl_pts >= bmin - self._cl_pad2 ** 0.5) & (cl_pts <= bmax + self._cl_pad2 ** 0.5), axis=1)
        if not cl_in.any():
            return 0
        cl_sub = np.nonzero(cl_in)[0]
        _, d2_cl = self._nearest_banded(cl_pts[cl_sub], bp)
        near_cl = np.zeros(len(self._cl_rep), dtype=bool)
        near_cl[cl_sub] = d2_cl < self._cl_pad2

        cand = self.valid_u & near_cl[self._u_to_cl] & np.all((cp >= bmin) & (cp <= bmax), axis=1)
        if not cand.any():
            return 0
        cand_idx = np.nonzero(cand)[0]
        nn, d2 = self._nearest_banded(cp[cand_idx], bp)
        near = d2 < (4.5 * 4.5)
        if not near.any():
            return 0

        idx_n = cand_idx[near]
        nb = nn[near]
        diff = cp[idx_n] - bp[nb]
        nrm = bn_safe[nb]
        sd = (diff * nrm).sum(axis=1)
        pen = self.margin_u[idx_n] - sd
        hit = (pen > 0.0) & (sd > -3.5)
        if not hit.any():
            return 0

        idx_h = idx_n[hit]
        pen_c = np.minimum(pen[hit], 2.5)
        nrm_h = nrm[hit]
        disp = np.zeros((self.n_u, 3), dtype=np.float32)
        disp[idx_h] = pen_c[:, None] * nrm_h

        act = np.zeros(self.n_u, dtype=bool)
        act[idx_h] = True
        if len(self._ea):
            ea, eb, deg = self._ea, self._eb, self._deg
            for _ in range(2):
                em = act[ea] | act[eb]
                if not em.any():
                    break
                ea_s, eb_s = ea[em], eb[em]
                act[ea_s] = True
                act[eb_s] = True
                nz = np.nonzero(act)[0]
                acc = np.zeros_like(disp)
                np.add.at(acc, ea_s, disp[eb_s])
                np.add.at(acc, eb_s, disp[ea_s])
                disp[nz] = 0.55 * disp[nz] + 0.45 * (acc[nz] / deg[nz])
                comp = (disp[idx_h] * nrm_h).sum(axis=1)
                short = pen_c - comp
                need = short > 0.0
                if need.any():
                    disp[idx_h[need]] += short[need, None] * nrm_h[need]

        nz_all = np.nonzero(act)[0]
        disp[nz_all] *= self.cw_u[nz_all, None]
        for pi, (vi, ui) in self.c_by_p.items():
            d = disp[ui]
            if np.any(d):
                bufs[pi][0][vi] += d
        return int(hit.sum())


def guard_for(game: Any, model_path: str, asset: Any) -> SurfaceGuard | None:
    """Create or return a cached `SurfaceGuard` for `asset`."""
    key = (model_path or "", len(asset.primitives), tuple(len(p.v_rest) for p in asset.primitives))
    if model_path and key in _GUARD_CACHE:
        return _GUARD_CACHE[key]
    chains = cloth_fix.cloth_chains(game, model_path, asset)
    sg = SurfaceGuard(asset, cloth_chains=chains)
    res = sg if sg.ok else None
    if model_path:
        _GUARD_CACHE[key] = res
    return res
