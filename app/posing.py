"""Pose maths shared by the viewport and the editor: IK drags and pinned hands / feet (all in the hero's own space)."""

from __future__ import annotations

from typing import Iterable

import numpy as np

from app.universal_glb import RigSkeleton
from tools import anim_core as ac

MID_TO_END = {mid: end for end, (_up, mid, _e) in ac.LIMBS.items()}


def is_movable(skel: RigSkeleton, bone: str) -> bool:
    """Bones the Move tool can drag: the pelvis, hands / feet (IK) and elbows / knees (bend direction)."""
    end = MID_TO_END.get(bone, bone)
    return bone == "pelvis" or (end in ac.LIMBS and all(b in skel.rig.idx for b in ac.LIMBS[end]))


Base = tuple[ac.BaseMotion, float] | None


def pose_arrays(skel: RigSkeleton, pelvis: list[float], deltas: dict[str, list[float]], base: Base = None) -> tuple[np.ndarray, np.ndarray]:
    rig = skel.rig
    lp, lq = rig.pos.copy(), rig.rot.copy()
    if "pelvis" in rig.idx:
        lp[rig.idx["pelvis"]] += np.asarray(pelvis, dtype=np.float64)
    names = [n for n in deltas if n in rig.idx]
    if names:
        i = [rig.idx[n] for n in names]
        lq[i] = ac.qmul(rig.rot[i], ac.euler_to_q(np.array([deltas[n] for n in names], dtype=np.float64)))
    return base[0].merge(np.float64(base[1]), lp, lq) if base else (lp, lq)


def bone_values(skel: RigSkeleton, lq: np.ndarray, names: Iterable[str], base: Base = None) -> dict[str, list[float]]:
    rig = skel.rig
    zero = base[0].zero(base[1]) if base else rig.rot
    return {f"bone:{n}": [round(float(c), 3) for c in ac.q_to_euler(ac.qmul(ac.qconj(zero[rig.idx[n]]), lq[rig.idx[n]]))] for n in names}


def drag_limb(skel: RigSkeleton, pelvis: list[float], deltas: dict[str, list[float]], bone: str, point: np.ndarray, base: Base = None) -> dict[str, list[float]]:
    """Move a hand / foot to `point`, or swing an elbow / knee towards it while the hand / foot stays put."""
    rig = skel.rig
    lp, lq = pose_arrays(skel, pelvis, deltas, base)
    end = MID_TO_END.get(bone, bone)
    up, _mid, tip = ac.LIMBS[end]
    if bone == end:
        lq = ac.solve_limb(rig, lp, lq, end, point)
    else:
        wp, _wq = rig.fk(lp, lq)
        lq = ac.solve_limb(rig, lp, lq, end, wp[rig.idx[tip]], pole=np.asarray(point) - wp[rig.idx[up]])
    return bone_values(skel, lq, ac.LIMBS[end], base)


def hold_limbs(skel: RigSkeleton, before: tuple[list[float], dict[str, list[float]]], after: tuple[list[float], dict[str, list[float]]],
               ends: Iterable[str], base: Base = None) -> dict[str, list[float]]:
    """Values that keep the pinned hands / feet exactly where they were before the body moved."""
    rig = skel.rig
    wp0, wq0 = rig.fk(*pose_arrays(skel, *before, base))
    lp, lq = pose_arrays(skel, *after, base)
    out: dict[str, list[float]] = {}
    for end in ends:
        if not all(b in rig.idx for b in ac.LIMBS[end]):
            continue
        i = rig.idx[end]
        lq = ac.solve_limb(rig, lp, lq, end, wp0[i], end_rot=wq0[i])
        out.update(bone_values(skel, lq, ac.LIMBS[end], base))
    return out
