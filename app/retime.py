"""Cutting, stretching and pausing a whole clip. The motion that stays is exactly the one that was there, however the keys lie."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from app import channels as chn
from app import plant
from app.scene_graph import SceneDocument, SceneObject
from tools import anim_core as ac

Assets = dict[str, Any] | None
Piece = tuple[float, float, float, float]
SHORTEST = 2
BRIDGE = 3


class _Map:
    def __init__(self, pieces: list[Piece], length: int, free: tuple[int, int] | None = None, tail: bool = True) -> None:
        self.pieces, self.length, self.free, self.tail = pieces, length, free, tail

    def back(self, x: np.ndarray) -> np.ndarray:
        """The old frame that is shown at each new one."""
        x = np.asarray(x, float)
        out = np.interp(x, [p for a in self.pieces for p in (a[0], a[2])], [p for a in self.pieces for p in (a[1], a[3])])
        n0, o0, n1, o1 = self.pieces[-1]
        return np.where(x > n1, o1 + (x - n1) * self._speed(self.pieces[-1]), out)

    @staticmethod
    def _speed(p: Piece) -> float:
        return (p[3] - p[1]) / (p[2] - p[0]) if p[2] > p[0] and p[3] > p[1] else 1.0

    def fwd(self, f: float) -> float | None:
        """Where an old frame went; None when it was cut out."""
        for p in self.pieces:
            if p[3] > p[1] and p[1] <= f <= p[3]:
                n = p[0] + (f - p[1]) / self._speed(p)
                return None if self.free and self.free[0] < n < self.free[1] else n
        first, last = self.pieces[0], self.pieces[-1]
        return first[0] + (f - first[1]) / self._speed(first) if f < first[1] else last[2] + (f - last[3]) / self._speed(last)


def _whole(x: float) -> int:
    return int(math.floor(x + 0.5 + 1e-9))


def _switches(keys: list[dict[str, Any]], m: _Map) -> list[dict[str, Any]]:
    """Visible and attached: each key counts until the next, so what was cut off still sets the start."""
    out: dict[int, dict[str, Any]] = {}
    for k in sorted(keys, key=lambda k: int(k["frame"])):
        f = m.fwd(int(k["frame"]))
        n = m.free[1] if f is None else max(0, _whole(f))
        if m.tail or n <= m.length:
            out[n] = {**k, "frame": n}
    return list(out.values())


def _curve(ch: str, keys: list[dict[str, Any]], m: _Map, marks: list[int], default: str, old_loop: float | None, new_loop: float | None,
           fixed: dict[int, np.ndarray] | None = None, free: np.ndarray | None = None) -> list[dict[str, Any]]:
    """`fixed`: values the curve gets at new frames whatever it was; `free`: new frames where something else decides about the pose."""
    fld, rot = chn.field(ch), chn.is_rotation(ch)
    keys = sorted(keys, key=lambda k: int(k["frame"]))
    t = np.array([float(k["frame"]) for k in keys])
    v = np.array([np.atleast_1d(k[fld]) for k in keys], dtype=np.float64)
    v = ac.continuous(ac.euler_to_q(v)) if rot else v
    kinds = [k.get("i") or default for k in keys]
    how = ac.key_modes(keys, default)
    sample = ac.sample_rot if rot else ac.sample_curve

    def was(x: Any) -> np.ndarray:
        return sample(t, v, m.back(np.atleast_1d(x)), how, old_loop)

    def place(n: int, val: np.ndarray) -> None:
        i = max(0, int(np.searchsorted(t, float(m.back(np.array(n))), side="right")) - 1)
        new[n] = (val, "smooth" if kinds[i] == "ease" else kinds[i], bool(keys[i].get("i")))

    new: chn.Points = {}
    lost = False
    for i, k in enumerate(keys):
        f = m.fwd(t[i])
        lost |= f is None
        n = -1 if f is None else _whole(f)
        if n < 0 or (n > m.length and not m.tail):
            continue

        sharp = {kinds[i], kinds[i - 1] if i else kinds[i]} & ({"step"} if rot else {"step", "linear"}) or i in (0, len(keys) - 1)
        new[n] = (v[i] if sharp or abs(n - f) < 1e-6 else was(n)[0], kinds[i], bool(k.get("i")))
    for n in marks:
        if n not in new and (lost or t[0] <= float(m.back(np.array(n))) < t[-1]):
            place(n, was(n)[0])
    for n, val in (fixed or {}).items():
        if n in new:
            new[n] = (val, *new[n][1:])
        else:
            place(n, val)
    if not new:
        new[0] = (was(0)[0], default, False)

    x = np.arange(max(0, min(new)), min(m.length, max(new)) + 1)
    skip = np.zeros(len(x), bool) if free is None else free[x]
    if m.free:
        skip |= (x > m.free[0]) & (x < m.free[1])
    chn.refit(new, ch, x, was(x), default, new_loop, skip)
    return [chn.point_key(ch, n, new[n], default) for n in sorted(new)]


def _legs(o: SceneObject, old: dict[str, Any], skel: Any, under: Any, m: _Map, marks: list[int], total: int, mode: str, old_loop: float | None, new_loop: float | None) -> None:
    """Planted legs stand at every new key as they were shown, not as their own curves have it."""
    x = np.arange(m.length + 1)
    then = m.back(x)
    for name in {b for e in o.planted if plant.usable(skel.rig, e) for b in plant.above(skel.rig, e)} | {""}:
        keys = sorted(chn.get_keys(old, f"bone:{name}" if name else "pelvis_pos"), key=lambda k: int(k["frame"]))
        for a, k in zip([None, *keys], keys):
            sharp = {(a or k).get("i") or mode, k.get("i") or mode} & ({"step"} if name else {"step", "linear"}) or k is keys[0] or k is keys[-1]
            if sharp and (f := m.fwd(k["frame"])) is not None and 0 <= _whole(f) <= m.length:
                then[_whole(f)] = k["frame"]
    times = lambda f: ac.base_time(o.base, f, total)  # noqa: E731
    _lp, lq, _held, still = plant.solve(skel, old, o.planted, then, mode, old_loop, under, times)
    zero = under.zero(times(then)) if under else np.broadcast_to(skel.rig.rot, lq.shape)
    for end in [e for e in o.planted if plant.usable(skel.rig, e)]:
        limb = ac.LIMBS[end]
        names = plant.above(skel.rig, end)
        on = still.get(end, np.zeros(len(x), bool))
        at = {n for n in plant.key_frames(o.tracks, [b for b in names if b not in limb])} | set(marks)
        at |= {_whole(f) for k in plant.key_frames(old, list(limb)) if (f := m.fwd(k)) is not None}
        at = sorted(n for n in at if 0 <= n <= m.length and on[n])
        for b in limb:
            keys = chn.get_keys(old, f"bone:{b}")
            if keys or at:
                i = skel.rig.idx[b]
                fixed = {n: ac.qmul(ac.qconj(zero[n, i]), lq[n, i]) for n in at}
                chn.set_keys(o.tracks, f"bone:{b}", _curve(f"bone:{b}", keys or [{"frame": 0, "r": [0.0, 0.0, 0.0]}], m, marks, mode, old_loop, new_loop, fixed, on))


def _apply(scene: SceneDocument, m: _Map, marks: list[int], assets: dict[str, Any] | None = None) -> None:
    total, old_loop, mode = scene.total_frames(), scene.loop_length(), scene.interpolation
    new_loop = float(m.length) if scene.looping else None
    for o in scene.objects:
        asset = (assets or {}).get(o.asset_vpk_path) if o.planted else None
        legs = {f"bone:{b}" for e in o.planted if plant.usable(asset.skeleton.rig, e) for b in ac.LIMBS[e]} if asset else set()
        old = dict(o.tracks, bones=dict(o.tracks.get("bones") or {}))
        for ch, keys in list(chn.channels(o.tracks)):
            if ch not in legs:
                chn.set_keys(o.tracks, ch, _curve(ch, keys, m, marks, mode, old_loop, new_loop) if chn.is_curve(ch) else _switches(keys, m))
        for b, keys in (o.tracks.get("bones_pos") or {}).items():
            if keys:
                o.tracks["bones_pos"][b] = _curve("pelvis_pos", keys, m, marks, mode, old_loop, new_loop)
        if legs:
            _legs(o, old, asset.skeleton, asset.bases.get(o.base_key()) if o.base else None, m, marks, total, mode, old_loop, new_loop)
        if o.base:
            points = {0.0, float(m.length), *(float(x) for p in m.pieces for x in (p[0], p[2]))}
            known = [p[0] for p in o.base.get("time") or [(0, 0), (o.base.get("frames") or total, 1)]]
            points |= {f for k in known if (f := m.fwd(k)) is not None and f >= 0}
            at = sorted(points)
            o.base["time"] = [[round(x, 4), round(float(u), 6)] for x, u in zip(at, ac.base_time(o.base, m.back(np.array(at)), total))]
    if scene.audio:
        start = m.fwd(float(scene.audio.get("start") or 0))
        scene.audio = {**scene.audio, "start": sum(m.free) // 2 if start is None else _whole(start)}
    scene.duration = m.length / max(1, scene.fps)


def start_here(scene: SceneDocument, f: int, assets: Assets = None) -> None:
    total = scene.total_frames()
    _apply(scene, _Map([(0, f, total - f, total)], total - f), [0], assets)


def end_here(scene: SceneDocument, f: int, assets: Assets = None) -> None:
    _apply(scene, _Map([(0, 0, f, f)], f, tail=False), [f], assets)


def stretch(scene: SceneDocument, frames: int, assets: Assets = None) -> None:
    _apply(scene, _Map([(0, 0, frames, scene.total_frames())], frames), [], assets)


def pause(scene: SceneDocument, f: int, frames: int, assets: Assets = None) -> None:
    """The pose at `f` stays for a while."""
    total = scene.total_frames()
    pieces = [(0, 0, f, f)] * (f > 0) + [(f, f, f + frames, f)] + [(f + frames, f, total + frames, total)] * (f < total)
    _apply(scene, _Map(pieces, total + frames), [f, f + frames], assets)


def cut_out(scene: SceneDocument, f: int, frames: int, assets: Assets = None) -> None:
    """Take out the frames after `f`; the motion flows across the cut."""
    total = scene.total_frames()
    if f + frames >= total:
        return end_here(scene, f, assets)
    if f <= 0:
        return start_here(scene, frames, assets)
    n = total - frames
    lo, hi = max(0, f - BRIDGE), min(n, f + BRIDGE)
    pieces = [(0, 0, lo, lo)] * (lo > 0) + [(lo, lo, hi, hi + frames)] + [(hi, hi + frames, n, total)] * (hi < n)
    _apply(scene, _Map(pieces, n, (lo, hi)), [lo, hi], assets)
