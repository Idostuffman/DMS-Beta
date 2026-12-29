"""Pose stamps and starter animations, described by where hands/feet go and solved with IK on whichever hero is loaded."""

from __future__ import annotations

from typing import Any

import numpy as np

try:
    from tools import anim_core as ac
except ImportError:
    import anim_core as ac

FINGERS = ("index", "middle", "ring", "pinky")


_FIST = {"curl": 1.0, "thumb": 0.9}
_HANDS: dict[str, dict[str, Any]] = {
    "high_fist": {"at": (0.12, 0.30, 0.86), "elbow": (0.1, 1.0, -0.2), "fingers": (0.1, 0.0, 1.0), "palm": (1.0, 0.0, 0.0), **_FIST},
    "cocked_fist": {"at": (0.30, 0.12, -0.10), "elbow": (-0.6, 0.5, -1.0), "fingers": (0.6, -0.1, 0.8), "palm": (-0.4, -0.9, 0.3), **_FIST},
    "wave_out": {"at": (0.30, 0.52, 0.42), "elbow": (-0.1, 0.7, -1.0), "fingers": (0.05, 0.45, 1.0), "palm": (1.0, 0.0, 0.0), "curl": 0.05, "thumb": 0.0},
    "wave_in": {"at": (0.32, 0.30, 0.47), "elbow": (-0.1, 0.7, -1.0), "fingers": (0.05, -0.30, 1.0), "palm": (1.0, 0.1, 0.0), "curl": 0.05, "thumb": 0.0},
    "hip": {"at": (0.12, 0.13, -0.56), "elbow": (-0.45, 1.0, 0.1), "fingers": (0.75, -0.35, -0.6), "palm": (0.1, -1.0, 0.1), "curl": 0.25, "thumb": 0.2},
    "belly": {"at": (0.52, -0.14, -0.44), "elbow": (0.0, 1.0, -0.4), "fingers": (0.25, -1.0, 0.0), "palm": (-1.0, -0.25, 0.0), "curl": 0.2, "thumb": 0.1},
    "guard_lead": {"at": (0.70, -0.16, 0.16), "elbow": (0.1, 0.35, -1.0), "fingers": (0.45, -0.25, 1.0), "palm": (-0.5, -1.0, 0.0), **_FIST},
    "guard_rear": {"at": (0.48, -0.16, 0.12), "elbow": (0.0, 0.45, -1.0), "fingers": (0.35, -0.25, 1.0), "palm": (-0.5, -1.0, 0.0), **_FIST},
    "crossed": {"at": (0.55, -0.42, -0.14), "elbow": (0.3, 1.0, -0.5), "fingers": (0.1, -1.0, 0.25), "palm": (-1.0, 0.0, 0.0), "curl": 0.35, "thumb": 0.2},
    "balance": {"at": (0.55, 0.50, -0.05), "elbow": (-0.2, 0.6, -1.0), "fingers": (0.8, 0.45, 0.2), "palm": (0.2, -0.3, -1.0), "curl": 0.2, "thumb": 0.1},
    "low_fist": {"at": (0.42, 0.26, -0.40), "elbow": (-0.7, 0.8, -0.3), "fingers": (0.9, -0.1, 0.2), "palm": (0.1, -1.0, -0.2), **_FIST},
    "horns": {"at": (0.42, 0.36, 0.42), "elbow": (0.0, 0.7, -1.0), "fingers": (0.1, 0.1, 1.0), "palm": (1.0, 0.0, 0.0), "curl": 0.95, "thumb": 0.9, "horns": 1.0},
    "point": {"at": (0.90, -0.02, 0.08), "elbow": (0.0, 0.5, -1.0), "fingers": (1.0, -0.05, 0.05), "palm": (0.0, -0.6, -1.0), "curl": 0.95, "thumb": 0.7, "point": 1.0},
}
_WIDE = {"at": (0.0, 0.08, 0.0), "yaw": 12.0, "knee": 0.35}


def _h(name: str, **over: Any) -> dict[str, Any]:
    return {**_HANDS[name], **over}


STAMPS: dict[str, dict[str, Any]] = {
    "Rest Pose": {},
    "Victory Cheer": {"pelvis": (0, 0, 0.01), "spine": (0, -12, 0), "head": (0, -14, 0), "jaw": 20,
                      "hand_L": _h("high_fist"), "hand_R": _h("high_fist"), "foot_L": _WIDE, "foot_R": _WIDE},
    "Friendly Wave": {"spine": (-3, -2, -5), "head": (6, -3, 6), "jaw": 8, "hand_R": _h("wave_out")},
    "Hands on Hips": {"spine": (0, -5, 0), "head": (0, -3, 0), "hand_L": _h("hip"), "hand_R": _h("hip"), "foot_L": _WIDE, "foot_R": _WIDE},
    "Laugh Lean Back": {"pelvis": (0.05, 0, -0.03), "pelvis_rot": (0, -4, 0), "spine": (0, -18, 0), "head": (0, -14, 0), "jaw": 26,
                        "hand_L": _h("belly"), "hand_R": _h("belly", at=(0.55, -0.12, -0.34)), "foot_L": _WIDE, "foot_R": _WIDE},
    "Fist Pump": {"pelvis": (0, 0, -0.03), "spine": (0, 6, 12), "head": (0, -8, -8), "jaw": 14,
                  "hand_R": _h("cocked_fist", at=(0.42, 0.10, 0.28)), "hand_L": _h("low_fist"), "foot_L": _WIDE, "foot_R": _WIDE},
    "Boxing Guard": {"pelvis": (0, 0, -0.08), "pelvis_rot": (0, 4, -24), "spine": (0, 10, -8), "head": (0, 2, 26),
                     "hand_L": _h("guard_lead"), "hand_R": _h("guard_rear"),
                     "foot_L": {"at": (0.20, 0.02, 0), "yaw": -8, "knee": 0.1}, "foot_R": {"at": (-0.20, 0.06, 0), "yaw": 40, "heel": 14, "knee": 0.3}},
    "Deep Squat": {"pelvis": (-0.08, 0, -0.46), "pelvis_rot": (0, 14, 0), "spine": (0, 12, 0), "head": (0, -18, 0),
                   "hand_L": _h("balance"), "hand_R": _h("balance"),
                   "foot_L": {"at": (0, 0.16, 0), "yaw": 32, "knee": 0.9}, "foot_R": {"at": (0, 0.16, 0), "yaw": 32, "knee": 0.9}},
    "Arms Crossed": {"spine": (0, -6, 0), "head": (0, 4, 0), "hand_L": _h("crossed"), "hand_R": _h("crossed", at=(0.62, -0.42, -0.24)), "foot_L": _WIDE, "foot_R": _WIDE},
    "Point at You": {"pelvis_rot": (0, 0, 14), "spine": (0, 4, 14), "head": (0, 2, -24), "jaw": 8,
                     "hand_R": _h("point"), "hand_L": _h("hip"), "foot_L": _WIDE, "foot_R": _WIDE},
}


def _merge(a: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {**a, **over}


def _kick(side: str) -> dict[str, Any]:
    other = "R" if side == "L" else "L"
    lean = -1.0 if side == "L" else 1.0
    return {"pelvis": (-0.12, 0.03 * lean, -0.36), "pelvis_rot": (3 * lean, -4, 0), "spine": (-4 * lean, 8, 6 * lean), "head": (0, -6, -6 * lean),
            "hand_L": _h("crossed"), "hand_R": _h("crossed", at=(0.62, -0.42, -0.24)),
            f"foot_{side}": {"at": (0.62, 0.05, 0.24), "yaw": 6, "heel": -38, "knee": 0.2},
            f"foot_{other}": {"at": (-0.06, 0.02, 0.0), "yaw": 18, "heel": 16, "knee": 0.7}}


_HOP = {"pelvis": (-0.08, 0, -0.28), "spine": (0, 9, 0), "head": (0, -6, 0), "hand_L": _h("crossed"), "hand_R": _h("crossed", at=(0.62, -0.42, -0.24)),
        "foot_L": {"at": (0.08, 0.05, 0.05), "yaw": 16, "heel": 12, "knee": 0.6}, "foot_R": {"at": (0.08, 0.05, 0.05), "yaw": 16, "heel": 12, "knee": 0.6}}
_BANG_UP = {"pelvis": (0, 0, -0.05), "spine": (0, -8, 0), "head": (0, -20, 0), "jaw": 16, "hand_R": _h("horns"), "hand_L": _h("low_fist"),
            "foot_L": {"at": (0.12, 0.06, 0), "yaw": 6, "knee": 0.3}, "foot_R": {"at": (-0.12, 0.08, 0), "yaw": 26, "knee": 0.3}}
_BANG_DOWN = _merge(_BANG_UP, pelvis=(-0.03, 0, -0.12), spine=(0, 24, 0), head=(0, 26, 0), jaw=8,
                    hand_R=_h("horns", at=(0.50, 0.36, 0.36)), hand_L=_h("low_fist", at=(0.46, 0.24, -0.30)))
_WAVE_A = _merge(STAMPS["Friendly Wave"], hand_L=_h("hip"))
_WAVE_B = _merge(_WAVE_A, hand_R=_h("wave_in"), head=(3, -3, 6))
_GUARD = STAMPS["Boxing Guard"]


TEMPLATES: dict[str, tuple[str, str, bool, int, list[tuple[int, dict[str, Any]]]]] = {
    "Victory Cheer": ("One-Shot", "YES!", False, 30, [
        (0, {}),
        (9, {"pelvis": (-0.04, 0, -0.17), "pelvis_rot": (0, 8, 0), "spine": (0, 18, 0), "head": (0, 8, 0),
             "hand_L": _h("cocked_fist"), "hand_R": _h("cocked_fist"), "foot_L": _WIDE, "foot_R": _WIDE}),
        (16, _merge(STAMPS["Victory Cheer"], pelvis=(0, 0, 0.05), foot_L=_merge(_WIDE, heel=24), foot_R=_merge(_WIDE, heel=24))),
        (22, _merge(STAMPS["Victory Cheer"], pelvis=(0, 0, -0.05), spine=(0, -7, 0))),
        (30, _merge(STAMPS["Victory Cheer"], spine=(4, -12, 4), head=(3, -16, 5))),
        (40, _merge(STAMPS["Victory Cheer"], pelvis=(0, 0, -0.04), spine=(0, -8, 0))),
        (50, _merge(STAMPS["Victory Cheer"], spine=(-4, -12, -4), head=(-3, -16, -5))),
        (62, {"pelvis": (0, 0, -0.04), "spine": (0, 5, 0), "head": (0, 3, 0), "hand_L": _h("low_fist"), "hand_R": _h("low_fist")}),
        (78, {}),
    ]),
    "Friendly Wave": ("Greeting", "HELLO", False, 30, [
        (0, {}), (7, {"pelvis": (0, 0, -0.03), "spine": (2, 5, 4), "head": (0, 6, 0), "hand_R": _h("low_fist", curl=0.4, thumb=0.2), "hand_L": _h("hip")}),
        (17, _WAVE_A), (24, _WAVE_B), (31, _WAVE_A), (38, _WAVE_B), (45, _WAVE_A), (52, _WAVE_B),
        (62, {"pelvis": (0, 0, -0.02), "spine": (0, 2, 0), "hand_R": _h("low_fist", curl=0.4, thumb=0.2)}), (76, {}),
    ]),
    "Squat Dance": ("Looping", "DANCE", True, 30, [
        (0, _kick("L")), (6, _HOP), (12, _kick("R")), (18, _HOP), (24, _kick("L")),
    ]),
    "Headbang": ("Looping", "ROCK", True, 30, [(0, _BANG_UP), (9, _BANG_DOWN), (18, _BANG_UP)]),
    "Shadow Boxing": ("Looping", "FIGHT", True, 30, [
        (0, _GUARD),
        (6, _merge(_GUARD, spine=(0, 12, -22), head=(0, 2, 36), hand_L=_h("guard_lead", at=(1.02, -0.22, 0.10), fingers=(1, -0.1, 0.1), palm=(0, -0.3, -1)))),
        (12, _merge(_GUARD, pelvis=(0, 0.02, -0.11))),
        (20, _merge(_GUARD, pelvis=(0.07, 0, -0.10), pelvis_rot=(0, 4, 12), spine=(0, 12, 24), head=(0, 2, -30),
                    hand_R=_h("guard_rear", at=(1.02, -0.30, 0.10), fingers=(1, -0.1, 0.1), palm=(0, -0.3, -1)),
                    foot_R={"at": (-0.20, 0.06, 0), "yaw": 10, "heel": 30, "knee": 0.2})),
        (28, _merge(_GUARD, pelvis=(0, -0.02, -0.11))),
        (36, _GUARD),
    ]),
}

_BODY = ("pelvis", "pelvis_rot", "spine", "head")
_SPINE_SHARE = (("spine_0", 0.22), ("spine_1", 0.48), ("spine_2", 0.76), ("spine_3", 1.0))


class _Body:
    """Measurements of one hero's rest pose."""

    def __init__(self, rig: ac.Rig) -> None:
        self.rig = rig
        i = rig.idx
        need = ["pelvis", "head"] + [b for l in ac.LIMBS.values() for b in l]
        missing = [n for n in need if n not in i]
        if missing:
            raise ValueError(f"This rig has no {', '.join(missing[:3])} bone, so pose stamps cannot be applied.")
        p = rig.rest_wp
        self.leg = float(p[i["pelvis"], 2] - p[i["ankle_L"], 2])
        self.hand: dict[str, dict[str, np.ndarray]] = {}
        for s, y in (("L", 1.0), ("R", -1.0)):
            m = np.array([1.0, y, 1.0])
            sh, el, ha = (p[i[n]] for n in ac.LIMBS[f"hand_{s}"])
            arm = float(np.linalg.norm(el - sh) + np.linalg.norm(ha - el))

            def knuckle(f: str) -> np.ndarray | None:
                n = f"finger_{f}_0_{s}"
                return p[i[n]] if n in i else None

            idx, mid, pin = knuckle("index"), knuckle("middle"), knuckle("pinky")
            pin = pin if pin is not None else knuckle("ring")
            fingers = (mid - ha) if mid is not None else (ha - el)
            across = (idx - pin) if idx is not None and pin is not None else np.array([1.0, 0.0, 0.0])
            palm = np.cross(fingers, across) * y
            self.hand[s] = {"arm": np.array(arm), "at": (ha - sh) / arm * m, "elbow": (el - (sh + ha) * 0.5) * m,
                            "fingers": _unit(fingers) * m, "palm": _unit(palm) * m}


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-6)


def _basis(fingers: np.ndarray, palm: np.ndarray) -> np.ndarray:
    """Rotation taking +Z to `fingers` and +X as close as possible to `palm`."""
    q = ac.qfrom_to(np.array([0.0, 0.0, 1.0]), fingers)
    f = _unit(fingers)
    want = _unit(palm - np.sum(palm * f, axis=-1, keepdims=True) * f)
    have = ac.qrot(q, np.array([1.0, 0.0, 0.0]))
    ang = np.degrees(np.arctan2(np.sum(np.cross(have, want) * f, axis=-1), np.sum(have * want, axis=-1)))
    return ac.qmul(ac.qaxis(f, ang), q)


def _flatten(spec: dict[str, Any], body: _Body) -> dict[str, np.ndarray]:
    out = {k: np.array(spec.get(k, (0.0, 0.0, 0.0)), dtype=np.float64) for k in _BODY}
    out["jaw"] = np.array([float(spec.get("jaw", 0.0))])
    for s in "LR":
        h, d = spec.get(f"hand_{s}") or {}, body.hand[s]
        for k in ("at", "elbow", "fingers", "palm"):
            v = np.array(h.get(k, d[k]), dtype=np.float64)
            out[f"h{s}_{k}"] = v if k == "at" else _unit(v)
        out[f"h{s}_grip"] = np.array([float(h.get(k, 0.0)) for k in ("curl", "thumb", "point", "horns")])
        f = spec.get(f"foot_{s}") or {}
        out[f"f{s}_at"] = np.array(f.get("at", (0.0, 0.0, 0.0)), dtype=np.float64)
        out[f"f{s}_ang"] = np.array([float(f.get(k, 0.0)) for k in ("yaw", "heel", "knee")])
    return out


def _solve(rig: ac.Rig, body: _Body, v: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Solve a batch of flattened poses (each value is (F, C)) into local transforms."""
    i = rig.idx
    f = len(v["jaw"])
    lp = np.repeat(rig.pos[None], f, axis=0)
    lq = np.repeat(rig.rot[None], f, axis=0)

    def set_world(name: str, delta: np.ndarray) -> None:
        """Give a bone the world rotation delta * rest; parents must already be set."""
        b = i[name]
        _, wq = rig.fk(lp, lq)
        pa = rig.parent[b]
        w = ac.qmul(delta, rig.rest_wq[b])
        lq[:, b] = w if pa < 0 else ac.qmul(ac.qconj(wq[:, pa]), w)

    pel = i["pelvis"]
    pa = rig.parent[pel]
    off = v["pelvis"] * body.leg
    lp[:, pel] += ac.qrot(ac.qconj(rig.rest_wq[pa]), off) if pa >= 0 else off
    q_pel = ac.euler_to_q(v["pelvis_rot"])
    set_world("pelvis", q_pel)
    q_spine = ac.euler_to_q(v["spine"])
    ident = np.broadcast_to(ac.IDENT, q_spine.shape)
    chest = ac.qmul(q_pel, q_spine)
    for name, share in _SPINE_SHARE:
        if name in i:
            set_world(name, ac.qmul(q_pel, ac.qslerp(ident, q_spine, share)))
    q_head = ac.euler_to_q(v["head"])
    if "neck_0" in i:
        set_world("neck_0", ac.qmul(chest, ac.qslerp(ident, q_head, 0.4)))
    set_world("head", ac.qmul(chest, q_head))
    if "jaw" in i:
        ax = ac.qrot(ac.qconj(rig.rest_wq[i["jaw"]]), np.array([0.0, 1.0, 0.0]))
        lq[:, i["jaw"]] = ac.qmul(rig.rot[i["jaw"]], ac.qaxis(ax, v["jaw"][:, 0]))

    for s, y in (("L", 1.0), ("R", -1.0)):
        m = np.array([1.0, y, 1.0])

        end = f"ankle_{s}"
        b = i[end]
        yaw, heel, knee = v[f"f{s}_ang"].T
        q_yaw = ac.qaxis(np.array([0.0, 0.0, 1.0]), yaw * y)
        q_foot = ac.qmul(q_yaw, ac.qaxis(np.array([0.0, 1.0, 0.0]), heel))
        tgt = rig.rest_wp[b] + v[f"f{s}_at"] * m * body.leg
        ball = i.get(f"ball_{s}")
        if ball is not None:
            arm = rig.rest_wp[ball] - rig.rest_wp[b]
            up = np.maximum(heel, 0.0)
            tgt = tgt + ac.qrot(q_yaw, arm) - ac.qrot(ac.qmul(q_yaw, ac.qaxis(np.array([0.0, 1.0, 0.0]), up)), arm)
        pole = ac.qrot(ac.qmul(q_yaw, q_pel), np.stack([np.ones(f), y * (0.08 + knee), np.zeros(f)], axis=-1))
        lq[:] = ac.solve_limb(rig, lp, lq, end, tgt, end_rot=ac.qmul(q_foot, rig.rest_wq[b]), pole=pole)
        if ball is not None:
            set_world(f"ball_{s}", ac.qmul(q_yaw, ac.qaxis(np.array([0.0, 1.0, 0.0]), np.minimum(heel, 0.0))))

        end = f"hand_{s}"
        d = body.hand[s]
        at = v[f"h{s}_at"]
        lift = np.clip(at[:, 2] - 0.2, 0.0, 0.7) * 34.0
        if f"clavicle_{s}" in i:
            set_world(f"clavicle_{s}", ac.qmul(chest, ac.qaxis(np.array([1.0, 0.0, 0.0]), lift * y)))
        wp, _ = rig.fk(lp, lq)
        up_b, lo_b, ha_b = (i[n] for n in ac.LIMBS[end])
        tgt = wp[:, up_b] + ac.qrot(chest, at * m * float(d["arm"]))
        q_h = ac.qmul(_basis(v[f"h{s}_fingers"] * m, v[f"h{s}_palm"] * m), ac.qconj(_basis(d["fingers"] * m, d["palm"] * m)))
        lq[:] = ac.solve_limb(rig, lp, lq, end, tgt, end_rot=ac.qmul(ac.qmul(chest, q_h), rig.rest_wq[ha_b]),
                              pole=ac.qrot(chest, v[f"h{s}_elbow"] * m))
        lq[:] = share_wrist_twist(rig, lq, s)

        curl, thumb, point, horns = v[f"h{s}_grip"].T
        axis = np.cross(d["fingers"] * m, d["palm"] * m)
        for fn in FINGERS:
            amt = curl * (1.0 - (point if fn == "index" else 0.0)) * (1.0 - (horns if fn in ("index", "pinky") else 0.0))
            for j, deg in enumerate((68.0, 88.0, 58.0)):
                k = i.get(f"finger_{fn}_{j}_{s}")
                if k is not None:
                    lq[:, k] = ac.qmul(rig.rot[k], ac.qaxis(ac.qrot(ac.qconj(rig.rest_wq[k]), axis), amt * deg))
        tip, base, pinky = (i.get(n) for n in (f"finger_thumb_2_{s}", f"finger_thumb_0_{s}", f"finger_pinky_0_{s}"))
        if None not in (tip, base, pinky):
            td = _unit(rig.rest_wp[tip] - rig.rest_wp[base])
            taxis = np.cross(td, _unit(rig.rest_wp[pinky] - rig.rest_wp[base]) + d["palm"] * m * 0.4)
            for j, deg in enumerate((18.0, 34.0, 44.0)):
                k = i.get(f"finger_thumb_{j}_{s}")
                if k is not None:
                    lq[:, k] = ac.qmul(rig.rot[k], ac.qaxis(ac.qrot(ac.qconj(rig.rest_wq[k]), taxis), thumb * deg))
    return lp, ac.qnorm(lq)


def share_wrist_twist(rig: ac.Rig, lq: np.ndarray, side: str, share: float = 0.5) -> np.ndarray:
    """Move part of the wrist's roll into the forearm so the wrist never wrings like a cloth."""
    lo, ha = rig.idx[f"arm_lower_{side}"], rig.idx[f"hand_{side}"]
    axis = _unit(rig.pos[ha])
    rel = ac.qmul(lq[..., ha, :], ac.qconj(rig.rot[ha]))
    tw = ac.qtwist(rel, axis)
    tw = np.where(tw[..., 3:4] < 0.0, -tw, tw)
    part = ac.qslerp(np.broadcast_to(ac.IDENT, tw.shape), tw, share)
    out = np.array(lq)
    out[..., lo, :] = ac.qmul(lq[..., lo, :], part)
    out[..., ha, :] = ac.qmul(ac.qconj(part), lq[..., ha, :])
    return out


def _track_names(rig: ac.Rig) -> list[str]:
    keep = ("pelvis", "spine_", "neck_0", "head", "jaw", "clavicle_", "arm_upper_", "arm_lower_", "hand_", "leg_upper_", "leg_lower_", "ankle_", "ball_", "finger_")
    return [n for n in rig.names if n.startswith(keep) and "TWIST" not in n and "end" not in n]


def build_pose(bones: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Pose stamp -> {"pelvis_pos": [x,y,z], "bones": {name: [rx,ry,rz]}} for this hero."""
    if not STAMPS[name]:
        return {"pelvis_pos": [0.0, 0.0, 0.0], "bones": {}}
    rig = ac.rig_for(bones)
    body = _Body(rig)
    lp, lq = _solve(rig, body, {k: v[None] for k, v in _flatten(STAMPS[name], body).items()})
    d = ac.qmul(ac.qconj(rig.rot), lq[0])
    e = ac.q_to_euler(d)
    ang = ac.qangle(d, ac.IDENT)
    pel = rig.idx["pelvis"]
    return {
        "pelvis_pos": [round(float(c), 3) for c in lp[0, pel] - rig.pos[pel]],
        "bones": {n: [round(float(c), 3) for c in e[rig.idx[n]]] for n in _track_names(rig) if ang[rig.idx[n]] > 0.05},
    }


def build_template(bones: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Starter animation: poses are interpolated as IK targets, so feet stay planted between keys."""
    subtitle, badge, looping, fps, steps = TEMPLATES[name]
    rig = ac.rig_for(bones)
    body = _Body(rig)
    flat = [_flatten(p, body) for _, p in steps]
    t = np.array([fr for fr, _ in steps], dtype=np.float64)
    last = int(steps[-1][0])
    x = np.arange(last + 1, dtype=np.float64)
    vals: dict[str, np.ndarray] = {}
    for k in flat[0]:

        lag = 1.5 if k == "head" else 1.0 if k[:2] in ("hL", "hR") else 0.0
        xs = np.mod(x - lag, last) if looping else np.clip(x - lag * np.clip((last - x) / 8.0, 0.0, 1.0), 0, last)
        vals[k] = ac.sample_curve(t, np.stack([p[k] for p in flat]), xs, "smooth", float(last) if looping else None)
    lp, lq = _solve(rig, body, vals)
    if looping:
        lp[-1], lq[-1] = lp[0], lq[0]
    return {
        "title": name, "subtitle": subtitle, "badge": badge, "looping": looping, "duration": round(last / fps, 4), "fps": fps,
        "interpolation": "smooth", "tracks": ac.local_to_tracks(bones, lp, lq, _track_names(rig), loop=looping),
    }
