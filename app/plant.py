"""Feet that stand still between two keys: the curves only meet the floor at the keys themselves, so the leg is solved on the way."""

from __future__ import annotations

from typing import Any

import numpy as np

from app import posing
from tools import anim_core, rig_engine

FEET = ("ankle_L", "ankle_R")


def usable(rig: anim_core.Rig, end: str) -> bool:
    return all(b in rig.idx for b in anim_core.LIMBS[end])


def above(rig: anim_core.Rig, end: str) -> list[str]:
    """The foot and every bone that carries it."""
    out, i = [], rig.idx[end]
    while i >= 0:
        out.append(rig.names[i])
        i = int(rig.parent[i])
    return out


def channels(rig: anim_core.Rig, end: str) -> set[str]:
    return {"pelvis_pos", *(f"bone:{n}" for n in above(rig, end))}


def key_frames(tracks: dict[str, Any], names: list[str]) -> list[int]:
    keys = [*(tracks.get("pelvis_pos") or []), *(k for n in names for k in (tracks.get("bones") or {}).get(n) or [])]
    return sorted({int(k["frame"]) for k in keys})


def around(frames: list[int], f: float) -> tuple[int, int] | None:
    """The keys before and after a frame, or None outside of them and where no whole frame lies between them."""
    a, b = max((k for k in frames if k <= f), default=None), min((k for k in frames if k >= f), default=None)
    return None if a is None or b is None or b - a < 2 else (a, b)


def live(skel: Any, tracks: dict[str, Any], planted: list[str], f: float, mode: str, loop: float | None,
         pelvis: list[float], deltas: dict[str, list[float]], base_at: Any) -> dict[str, list[float]]:
    """The rotations of one frame with the feet held. `base_at(frame)`: the animation under the keys there, or None."""
    rig, lq = skel.rig, None
    for end in planted:
        if not usable(rig, end):
            continue
        names = above(rig, end)
        if not (ab := around(key_frames(tracks, names), f)):
            continue
        if lq is None:
            lp, lq = posing.pose_arrays(skel, pelvis, deltas, base_at(f))
        sub = {"pelvis_pos": tracks.get("pelvis_pos"), "bones": {n: k for n in names if (k := (tracks.get("bones") or {}).get(n))}}
        ends = [tuple(x[None] for x in posing.pose_arrays(skel, *rig_engine.evaluate_tracks(sub, float(k), mode, loop), base_at(k))) for k in ab]
        got, on = anim_core.hold_between(rig, lp[None], lq[None], *ends, np.array([(f - ab[0]) / (ab[1] - ab[0])]), end)
        if on[0]:
            lq = got[0]
            deltas = {**deltas, **{c[5:]: v for c, v in posing.bone_values(skel, lq, anim_core.LIMBS[end], base_at(f)).items()}}
    return deltas


def solve(skel: Any, tracks: dict[str, Any], planted: list[str], x: np.ndarray, mode: str, loop: float | None, under: Any = None,
          times: Any = None) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], dict[str, np.ndarray]]:
    """The poses at the frames `x` with the feet held: positions, rotations, and for each foot where it had to be held and where it stands"""
    rig = skel.rig
    ends = [(e, fr) for e in planted if usable(rig, e) and len(fr := key_frames(tracks, above(rig, e))) > 1]
    keyed = np.array(sorted({f for _e, fr in ends for f in fr}), float)
    x = np.asarray(x, float)
    n, every = len(x), np.concatenate([x, keyed])
    lp, lq = anim_core.tracks_to_local(skel.bone_dicts, tracks, every, mode, loop)
    if under:
        lp, lq = under.merge(times(every), lp, lq)
    held, still = {}, {}
    for end, fr in ends:
        k = np.array(fr, float)
        at = n + np.searchsorted(keyed, k)
        i = np.clip(np.searchsorted(k, x, side="right") - 1, 0, len(k) - 2)
        a, b = at[i], at[i + 1]
        w = np.clip((x - k[i]) / (k[i + 1] - k[i]), 0.0, 1.0)
        wide = k[i + 1] - k[i] >= 2
        got, on = anim_core.hold_between(rig, lp[:n], lq[:n], (lp[a], lq[a]), (lp[b], lq[b]), np.where(wide, w, 0.0), end)
        rest = anim_core.stands(rig, (lp[at[:-1]], lq[at[:-1]]), (lp[at[1:]], lq[at[1:]]), end)
        lq = np.concatenate([got, lq[n:]])
        left = np.clip(np.searchsorted(k, x, side="left") - 1, 0, len(k) - 2)
        held[end], still[end] = on, (rest[i] | rest[left]) & (x >= k[0]) & (x <= k[-1])
    return lp[:n], lq[:n], held, still


def bake(skel: Any, tracks: dict[str, Any], planted: list[str], total: int, mode: str, loop: float | None, under: Any, times: Any) -> dict[str, list[dict[str, Any]]]:
    """Keys for the legs that hold the feet on every frame, for the build."""
    rig, out, x = skel.rig, {}, np.arange(total + 1)
    _lp, lq, held, _still = solve(skel, tracks, planted, x, mode, loop, under, times)
    zero = under.zero(times(x)) if under else np.broadcast_to(rig.rot, lq.shape)
    for end, on in held.items():
        if not on.any():
            continue
        for name in anim_core.LIMBS[end]:
            j = rig.idx[name]
            d = anim_core.continuous(anim_core.qmul(anim_core.qconj(zero[:, j]), lq[:, j]))
            e = anim_core.q_to_euler(d)
            out[name] = [{"frame": f, "r": [round(float(c), 3) for c in e[f]], "i": "smooth"} for f in anim_core.reduce_keys(d, 0.1, True, loop)]
    return out
