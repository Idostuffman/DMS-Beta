"""Motion Editor on planted feet: leg keys that make the leg look as wanted on every frame of the clip, not only at the keys."""

from __future__ import annotations

from typing import Any, Callable

import numpy as np

from app import channels as chn
from app import plant
from tools import anim_core as ac

FADE = 6
CLOSE = 0.12


class Leg:
    """One planted leg as it was before the edit."""

    def __init__(self, skel: Any, old: dict[str, Any], end: str, total: int, mode: str, loop: float | None, under: Any = None, times: Any = None) -> None:
        self.skel, self.end, self.mode, self.loop, self.under, self.times = skel, end, mode, loop, under, times
        rig = skel.rig
        self.bones, self.tip, self.x = ac.LIMBS[end], rig.idx[end], np.arange(total + 1)
        self.ids = [rig.idx[b] for b in self.bones]
        self.names = plant.above(rig, end)
        self.old = {b: list(chn.get_keys(old, f"bone:{b}")) for b in self.bones}
        self.zero = under.zero(times(self.x)) if under else np.broadcast_to(rig.rot, (total + 1, *rig.rot.shape))
        lp, lq, held, still = plant.solve(skel, self._part(old), [end], self.x, mode, loop, under, times)
        self.held = end in still and bool(still[end].any())
        self.shown = self._turns(lq)
        if not self.held:
            return
        self.pos, self.rot = (a[:, self.tip] for a in rig.fk_to(lp, lq, self.tip))
        keys = plant.key_frames(old, self.names)
        rest = np.nonzero(still[end] | (self.x <= keys[0]) | (self.x >= keys[-1]))[0]
        far = np.abs(self.x[:, None] - rest[None]).min(axis=1) / FADE
        w = np.clip(1 - far, 0.0, 1.0)
        self.stands = w * w * (3 - 2 * w)

    def _part(self, tracks: dict[str, Any]) -> dict[str, Any]:
        return {"pelvis_pos": tracks.get("pelvis_pos"), "bones": {n: k for n in self.names if (k := (tracks.get("bones") or {}).get(n))}}

    def _turns(self, lq: np.ndarray) -> np.ndarray:
        return ac.qmul(ac.qconj(self.zero[:, self.ids]), lq[:, self.ids])

    def posed(self, bone: str, blend: Callable[[list[dict[str, Any]]], list[dict[str, Any]]], goal: np.ndarray) -> None:
        """Put an edit of one of its bones into `goal`; `blend` works on keys, which are the shown pose of every frame here."""
        j = self.bones.index(bone)
        turns = ac.q_to_euler(ac.continuous(self.shown[:, j]))
        keys = sorted(blend([{"frame": int(f), "r": turns[f].tolist(), "i": "linear"} for f in self.x]), key=lambda k: int(k["frame"]))
        goal[:, j] = ac.euler_to_q(np.array([k["r"] for k in keys], dtype=np.float64))

    def under_body(self, tracks: dict[str, Any]) -> np.ndarray:
        """The leg's rotations that keep the foot where it was after the body above it moved."""
        rig = self.skel.rig
        lp, lq = ac.tracks_to_local(self.skel.bone_dicts, self._part(tracks), self.x, self.mode, self.loop)
        if self.under:
            lp, lq = self.under.merge(self.times(self.x), lp, lq)
        lq = lq.copy()
        lq[:, self.ids] = ac.qmul(self.zero[:, self.ids], self.shown)
        p, q = (a[:, self.tip] for a in rig.fk_to(lp, lq, self.tip))
        to, turn = p + (self.pos - p) * self.stands[:, None], ac.qslerp(q, self.rot, self.stands)
        off = (np.linalg.norm(to - p, axis=1) > 1e-3) | (ac.qangle(turn, q) > 1e-2)
        if off.any():
            lq[off] = ac.solve_limb(rig, lp[off], lq[off], self.end, to[off], end_rot=turn[off])
        return self._turns(lq)

    def show(self, tracks: dict[str, Any], goal: np.ndarray) -> None:
        """While dragging: the goal itself, a key on every frame. `fit` makes few keys of it at the end."""
        for j, b in enumerate(self.bones):
            turns = ac.q_to_euler(ac.continuous(goal[:, j]))
            chn.set_keys(tracks, f"bone:{b}", [{"frame": int(f), "r": turns[f].tolist(), "i": "linear"} for f in self.x])

    def fit(self, tracks: dict[str, Any], goal: np.ndarray) -> None:
        """Write the keys of the leg into `tracks`, whose body is final: the old ones where they still do, and as many new ones as it takes."""
        last = len(self.x) - 1
        points: dict[str, chn.Points] = {}
        for j, b in enumerate(self.bones):
            points[b] = {int(k["frame"]): (ac.euler_to_q(np.array(k["r"], dtype=np.float64)), k.get("i") or self.mode, bool(k.get("i"))) for k in self.old[b]}
            points[b] = points[b] or {0: (goal[0, j], self.mode, False)}
        for _ in range(16):
            for b in self.bones:
                chn.set_keys(tracks, f"bone:{b}", [chn.point_key(f"bone:{b}", f, points[b][f], self.mode) for f in sorted(points[b])])
            _lp, lq, _h, _s = plant.solve(self.skel, self._part(tracks), [self.end], self.x, self.mode, self.loop, self.under, self.times)
            err = ac.qangle(self._turns(lq), goal).max(axis=1)
            bad = np.nonzero(err > CLOSE)[0]
            if not len(bad):
                return
            at = sorted({f for p in points.values() for f in p})
            add = {int(f) for f in bad if f in at}
            for a, b in zip([-1, *at], [*at, last + 1]):
                part = bad[(bad > a) & (bad < b)]
                if len(part):
                    add |= {int(part[err[part].argmax()])} | {int(f) for f in part if (f - a) % 5 == 0}
            for j, b in enumerate(self.bones):
                for f in sorted(add):
                    before = max((k for k in points[b] if k < f), default=None)
                    kind, own = points[b][before][1:] if before is not None else (self.mode, False)
                    if kind not in ("linear", "smooth"):
                        kind = "smooth"
                        if before is not None:
                            points[b][before] = (points[b][before][0], kind, True)
                    if f in points[b]:
                        kind, own = points[b][f][1:]
                    points[b][f] = (goal[f, j], kind, own or kind != self.mode)
