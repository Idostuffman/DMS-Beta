"""Vectorised animation core: batched quaternions, FK, spline tracks, IK, retargeting, loop finding & key reduction."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

IDENT = np.array([0.0, 0.0, 0.0, 1.0])
UP = np.array([0.0, 0.0, 1.0])


def qnorm(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    n = np.linalg.norm(q, axis=-1, keepdims=True)
    return np.where(n > 1e-9, q / np.maximum(n, 1e-9), IDENT)


def qconj(q: np.ndarray) -> np.ndarray:
    return np.asarray(q, dtype=np.float64) * np.array([-1.0, -1.0, -1.0, 1.0])


def qmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    ax, ay, az, aw = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bx, by, bz, bw = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ], axis=-1)


def qrot(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    u, w = q[..., :3], q[..., 3:4]
    t = 2.0 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def qaxis(axis: Sequence[float] | np.ndarray, deg: float | np.ndarray) -> np.ndarray:
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.maximum(np.linalg.norm(axis, axis=-1, keepdims=True), 1e-9)
    h = np.radians(np.asarray(deg, dtype=np.float64))[..., None] * 0.5
    s, c = np.sin(h), np.cos(h)
    return np.concatenate([np.broadcast_to(axis * s, np.broadcast_shapes(axis.shape, s.shape[:-1] + (3,))), np.broadcast_to(c, np.broadcast_shapes(axis.shape[:-1] + (1,), c.shape))], axis=-1)


def qfrom_to(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Shortest-arc rotation taking direction a to direction b."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    a, b = np.broadcast_arrays(a, b)
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-9)
    d = np.sum(a * b, axis=-1, keepdims=True)
    q = np.concatenate([np.cross(a, b), 1.0 + d], axis=-1)

    ref = np.where(np.abs(a[..., :1]) < 0.8, np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]))
    alt = np.concatenate([np.cross(a, ref), np.zeros_like(d)], axis=-1)
    return qnorm(np.where(d < -0.99999, alt, q))


def qslerp(a: np.ndarray, b: np.ndarray, t: float | np.ndarray) -> np.ndarray:
    a, b = qnorm(a), qnorm(b)
    t = np.asarray(t, dtype=np.float64)
    if t.ndim == a.ndim - 1 and t.ndim > 0:
        t = t[..., None]
    d = np.sum(a * b, axis=-1, keepdims=True)
    b = np.where(d < 0.0, -b, b)
    d = np.clip(np.abs(d), 0.0, 1.0)
    th = np.arccos(d)
    s = np.sin(th)
    near = s < 1e-4
    s = np.where(near, 1.0, s)
    wa = np.where(near, 1.0 - t, np.sin((1.0 - t) * th) / s)
    wb = np.where(near, t, np.sin(t * th) / s)
    return qnorm(wa * a + wb * b)


def qangle(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Angle in degrees between two rotations."""
    d = np.abs(np.sum(qnorm(a) * qnorm(b), axis=-1))
    return np.degrees(2.0 * np.arccos(np.clip(d, 0.0, 1.0)))


def qtwist(q: np.ndarray, axis: np.ndarray) -> np.ndarray:
    """Component of q that twists around axis."""
    q = np.asarray(q, dtype=np.float64)
    p = np.sum(q[..., :3] * axis, axis=-1, keepdims=True) * axis
    return qnorm(np.concatenate([p, q[..., 3:4]], axis=-1))


def qto_mat(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    m = np.empty(q.shape[:-1] + (3, 3))
    m[..., 0, 0] = 1 - 2 * (y * y + z * z); m[..., 0, 1] = 2 * (x * y - w * z); m[..., 0, 2] = 2 * (x * z + w * y)
    m[..., 1, 0] = 2 * (x * y + w * z); m[..., 1, 1] = 1 - 2 * (x * x + z * z); m[..., 1, 2] = 2 * (y * z - w * x)
    m[..., 2, 0] = 2 * (x * z - w * y); m[..., 2, 1] = 2 * (y * z + w * x); m[..., 2, 2] = 1 - 2 * (x * x + y * y)
    return m


def euler_to_q(e: np.ndarray) -> np.ndarray:
    """Degrees, R = Rz @ Ry @ Rx (matches rig_engine.euler_xyz_to_quat)."""
    h = np.radians(np.asarray(e, dtype=np.float64)) * 0.5
    cx, cy, cz = np.cos(h[..., 0]), np.cos(h[..., 1]), np.cos(h[..., 2])
    sx, sy, sz = np.sin(h[..., 0]), np.sin(h[..., 1]), np.sin(h[..., 2])
    return np.stack([
        sx * cy * cz - cx * sy * sz,
        cx * sy * cz + sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
        cx * cy * cz + sx * sy * sz,
    ], axis=-1)


def q_to_euler(q: np.ndarray) -> np.ndarray:
    m = qto_mat(qnorm(q))
    sy = np.clip(-m[..., 2, 0], -1.0, 1.0)
    ry = np.arcsin(sy)
    lock = np.abs(sy) > 1.0 - 1e-7
    rx = np.where(lock, np.arctan2(-m[..., 1, 2], m[..., 1, 1]), np.arctan2(m[..., 2, 1], m[..., 2, 2]))
    rz = np.where(lock, 0.0, np.arctan2(m[..., 1, 0], m[..., 0, 0]))
    return np.degrees(np.stack([rx, ry, rz], axis=-1))


class Rig:
    """Skeleton in array form. `bones` is the usual list of {index, name, parent, pos, rot} dicts (parents first)."""

    def __init__(self, bones: list[dict[str, Any]]) -> None:
        self.bones = bones
        self.n = len(bones)
        self.names = [b["name"] for b in bones]
        self.idx = {n: i for i, n in enumerate(self.names)}
        self.parent = np.array([int(b["parent"]) for b in bones], dtype=np.int64)
        self.pos = np.array([b["pos"] for b in bones], dtype=np.float64).reshape(-1, 3)
        self.rot = qnorm(np.array([b["rot"] for b in bones], dtype=np.float64).reshape(-1, 4))
        depth = np.zeros(self.n, dtype=np.int64)
        for i, p in enumerate(self.parent):
            if p >= 0:
                depth[i] = depth[p] + 1
        self.levels = [np.nonzero(depth == d)[0] for d in range(int(depth.max()) + 1)] if self.n else []
        self.rest_wp, self.rest_wq = self.fk(self.pos, self.rot)

    def __contains__(self, name: str) -> bool:
        return name in self.idx

    def fk(self, lp: np.ndarray, lq: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Local (…,N,3)/(…,N,4) -> world."""
        wp, wq = np.array(lp, dtype=np.float64), np.array(lq, dtype=np.float64)
        for lv in self.levels[1:]:
            pa = self.parent[lv]
            pq = wq[..., pa, :]
            wp[..., lv, :] = wp[..., pa, :] + qrot(pq, lp[..., lv, :])
            wq[..., lv, :] = qmul(pq, lq[..., lv, :])
        return wp, qnorm(wq) if self.n else wq

    def fk_to(self, lp: np.ndarray, lq: np.ndarray, end: int) -> tuple[np.ndarray, np.ndarray]:
        """Like fk, but only bone `end` and the ones that carry it are worked out; the others stay local."""
        chain = []
        while end >= 0:
            chain.append(end)
            end = int(self.parent[end])
        wp, wq = np.array(lp, dtype=np.float64), np.array(lq, dtype=np.float64)
        for pa, i in zip(chain[::-1], chain[-2::-1]):
            q = wq[..., pa, :]
            wp[..., i, :] = wp[..., pa, :] + qrot(q, wp[..., i, :])
            wq[..., i, :] = qmul(q, wq[..., i, :])
        wq[..., chain, :] = qnorm(wq[..., chain, :])
        return wp, wq

    def world_to_local_rot(self, wq: np.ndarray) -> np.ndarray:
        pa = np.maximum(self.parent, 0)
        lq = qmul(qconj(wq[..., pa, :]), wq)
        return qnorm(np.where((self.parent < 0)[:, None], wq, lq))

    def children(self, i: int) -> list[int]:
        return [int(c) for c in np.nonzero(self.parent == i)[0]]


class BaseMotion:
    """An existing animation under edited keys. It supplies what the keys leave out: bone lengths, cloth, props and foot targets."""

    def __init__(self, rig: Rig, lp: np.ndarray, lq: np.ndarray, names: Sequence[str], held: Sequence[tuple[int, int]] = ()) -> None:
        """`held`: bones that hang off another bone in the animation's skeleton than in `rig`, as (bone, that other bone)."""
        self.held = list(held)
        self.rig, self.lp, self.lq, self.count = rig, np.asarray(lp, float), qnorm(np.asarray(lq, float)), len(lp)
        low = {n.lower(): i for i, n in enumerate(rig.names)}
        want = {n.lower() for n in names}
        self.keyed = np.array([n.lower() in want for n in rig.names], bool)
        self.pelvis = low.get("pelvis", -1)
        wp, wq = rig.fk(self.lp, self.lq)
        self.props = props_off_root(rig)
        self.follow = [(low[t], low[b]) for t, b in (("leg_l_iktarget", "ankle_l"), ("leg_r_iktarget", "ankle_r"), ("arm_l_iktarget", "hand_l"), ("arm_r_iktarget", "hand_r"))
                       if t in low and b in low]
        for i in self.props:
            if (h := holding_hand(rig, i, wp, wq)) is not None:
                self.follow.append((i, h))

    def zero(self, u: float) -> np.ndarray:
        """The local rotations a key of 0 stands for."""
        return np.where(self.keyed[:, None], self.rig.rot, self.at(np.float64(u))[1])

    def at(self, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Local pose at a part (0..1) of the clip's length."""
        x = np.clip(u, 0.0, 1.0) * (self.count - 1)
        i = np.minimum(np.floor(x + 1e-9).astype(int), max(0, self.count - 2))
        j, t = np.minimum(i + 1, self.count - 1), np.clip(x - i, 0.0, 1.0)[..., None, None]
        a, b = self.lq[i], self.lq[j]
        b = np.where(np.sum(a * b, -1, keepdims=True) < 0, -b, b)
        return self.lp[i] * (1 - t) + self.lp[j] * t, qnorm(a * (1 - t) + b * t)

    def merge(self, u: np.ndarray, lp: np.ndarray, lq: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """`lp`/`lq`: the keys on the rest pose, one pose or one for each `u`."""
        rig = self.rig
        bp, bq = self.at(np.asarray(u, float))
        op, oq = bp + (lp - rig.pos), np.where(self.keyed[:, None], lq, qmul(bq, qmul(qconj(rig.rot), lq)))
        if self.pelvis >= 0 and self.keyed[self.pelvis]:
            op[..., self.pelvis, :] = lp[..., self.pelvis, :]
        oq = qnorm(oq)
        if self.follow:
            wbp, wbq = rig.fk(bp, bq)
            wp, wq = rig.fk(op, oq)
            for i, h in self.follow:
                turn = qmul(wq[..., h, :], qconj(wbq[..., h, :]))
                p, q = wp[..., h, :] + qrot(turn, wp[..., i, :] - wbp[..., h, :]), qmul(turn, wq[..., i, :])
                pa = rig.parent[i]
                if pa >= 0:
                    inv = qconj(wq[..., pa, :])
                    p, q = qrot(inv, p - wp[..., pa, :]), qmul(inv, q)
                op[..., i, :], oq[..., i, :] = p, q
        if self.held:
            wbp, wbq = rig.fk(bp, bq)
            for i, h in self.held:
                wp, wq = rig.fk(op, qnorm(oq))
                turn, pa = qmul(wq[..., h, :], qconj(wbq[..., h, :])), rig.parent[i]
                inv = qconj(wq[..., pa, :])
                op[..., i, :] = qrot(inv, wp[..., h, :] + qrot(turn, wbp[..., i, :] - wbp[..., h, :]) - wp[..., pa, :])
                oq[..., i, :] = qmul(inv, qmul(turn, qmul(wbq[..., i, :], qmul(qconj(rig.rot[i]), lq[..., i, :]))))
        return op, qnorm(oq)


def base_time(base: dict[str, Any], frame: Any, total: int) -> Any:
    """Which part (0..1) of the animation under the keys belongs to a frame. Cutting or adding time at the end must not change its speed."""
    if base.get("time"):
        at = np.array(base["time"], float)
        return np.interp(np.asarray(frame, float), at[:, 0], at[:, 1])
    return np.minimum(np.asarray(frame, float) / max(1, base.get("frames") or total), 1.0)


def under(rig: Rig, i: int, top: int) -> bool:
    while i >= 0 and i != top:
        i = int(rig.parent[i])
    return i == top


def props_off_root(rig: Rig) -> list[int]:
    """Guns, books and other things that hang off the root instead of the body."""
    body = next((i for i, n in enumerate(rig.names) if n.lower() == "pelvis"), -1)
    out = []
    for i, n in enumerate(rig.names):
        pa = int(rig.parent[i])
        if pa < 0 or rig.parent[pa] >= 0 or "IK" in n.upper() or n.startswith("$") or under(rig, body, i) or under(rig, i, body):
            continue
        out.append(i)
    return out


def props_of(rig: Rig) -> list[int]:
    """Those, and what hangs on the hands without being a finger."""
    hung = [i for i, n in enumerate(rig.names) if rig.parent[i] >= 0 and rig.names[rig.parent[i]].lower() in ("hand_r", "hand_l")
            and not any(w in n.lower() for w in ("finger", "thumb", "twist", "ik")) and not n.startswith("$")]
    return props_off_root(rig) + hung


def carrier(rig: Rig, top: int) -> int:
    """The bone of a prop that shows where it is: a gun's pivot can be far away from the gun."""
    return next((k for k in range(rig.n) if rig.names[k].lower() == "weapon" and under(rig, k, top)), top)


def holding_hand(rig: Rig, top: int, wp: np.ndarray, wq: np.ndarray) -> int | None:
    """The hand that holds a prop during a clip (F,N world arrays): the nearest one, and the one it moves along with."""
    low = {n.lower(): i for i, n in enumerate(rig.names)}
    hands = [low[h] for h in ("hand_r", "hand_l") if h in low]
    held = [k for k in range(rig.n) if under(rig, k, top)]
    if not hands or min(np.linalg.norm(wp[0, held] - wp[0, h], axis=1).min() for h in hands) >= 16:
        return None
    k = carrier(rig, top)

    def loose(h: int) -> float:
        at = qrot(qconj(wq[:, h]), wp[:, k] - wp[:, h])
        return float(np.linalg.norm(at[0]) + np.linalg.norm(at - at[0], axis=1).mean())

    return min(hands, key=loose)


_RIG_CACHE: dict[int, tuple[Any, Rig]] = {}


def rig_for(bones: list[dict[str, Any]]) -> Rig:
    hit = _RIG_CACHE.get(id(bones))
    if hit is not None and hit[0] is bones:
        return hit[1]
    r = Rig(bones)
    if len(_RIG_CACHE) > 32:
        _RIG_CACHE.clear()
    _RIG_CACHE[id(bones)] = (bones, r)
    return r


INTERP_MODES = ("smooth", "linear", "ease", "step")
Modes = str | list[str]


def key_modes(keys: Sequence[dict[str, Any]], default: str) -> Modes:
    """The way from each key to the next; a key without its own "i" follows the clip's setting."""
    if not any(k.get("i") for k in keys):
        return default
    out = [k.get("i") or default for k in keys]
    return out if any(m != out[0] for m in out) else out[0]


def join_slope(mine: np.ndarray, other: np.ndarray, h0: Any, h1: Any, mode: Any) -> np.ndarray:
    """Slope of a smooth segment at the key it shares with a segment of kind `mode`: a common one with another smooth segment,"""
    same, mode = mine * other > 0.0, np.asarray(mode)

    w0, w1 = 2.0 * h1 + h0, h1 + 2.0 * h0
    den = np.where(same, w0 * other + w1 * mine, 1.0)
    both = np.where(same, (w0 + w1) * mine * other / np.where(np.abs(den) < 1e-12, 1.0, den), 0.0)
    line = np.where(same, np.sign(other) * np.minimum(np.abs(other), 3.0 * np.abs(mine)), 0.0)
    return np.where(mode == "smooth", both, np.where(mode == "linear", line, 0.0))


def segment(u: np.ndarray, a: np.ndarray, b: np.ndarray, h: np.ndarray, m0: np.ndarray, m1: np.ndarray, mode: np.ndarray) -> np.ndarray:
    """The curve between two keys at 0..1, for each row its own kind."""
    u2, u3 = u * u, u * u * u
    out = (2 * u3 - 3 * u2 + 1) * a + (u3 - 2 * u2 + u) * h * m0 + (3 * u2 - 2 * u3) * b + (u3 - u2) * h * m1
    out = np.where(mode == "linear", a + (b - a) * u, out)
    out = np.where(mode == "ease", a + (b - a) * (0.5 - 0.5 * np.cos(math.pi * u)), out)
    return np.where(mode == "step", np.where(u >= 1.0, b, a), out)


def seam(first: np.ndarray, last: np.ndarray, turns: bool = False) -> float:
    """Whether a loop's last key is its first one again: 0 when not, -1 when a rotation arrives there with the other sign, else 1."""
    if np.abs(first - last).max() < 1e-2:
        return 1.0
    return -1.0 if turns and np.abs(first + last).max() < 1e-2 else 0.0


def hermite_tangents(t: np.ndarray, v: np.ndarray, loop: float | None = None, turns: bool = False) -> np.ndarray:
    """Auto-clamped tangents: smooth through keys, flat at peaks and holds, never overshooting."""
    k = len(t)
    m = np.zeros_like(v)
    if k < 2:
        return m
    h = np.maximum(np.diff(t), 1e-6)
    d = np.diff(v, axis=0) / h[:, None]

    def blend(d0: np.ndarray, d1: np.ndarray, h0: Any, h1: Any) -> np.ndarray:

        same = d0 * d1 > 0.0
        w0, w1 = 2.0 * h1 + h0, h1 + 2.0 * h0
        den = np.where(same, w0 * d1 + w1 * d0, 1.0)
        return np.where(same, (w0 + w1) * d0 * d1 / np.where(np.abs(den) < 1e-12, 1.0, den), 0.0)

    if k > 2:
        m[1:-1] = blend(d[:-1], d[1:], h[:-1, None], h[1:, None])
    if loop and k > 2 and abs((t[-1] - t[0]) - loop) < 0.51 and (s := seam(v[0], v[-1], turns)):
        m[0], m[-1] = blend(d[-1] * s, d[0], h[-1], h[0]), blend(d[-1], d[0] * s, h[-1], h[0])
    return m


def _mixed_curve(t: np.ndarray, v: np.ndarray, i: np.ndarray, u: np.ndarray, modes: list[str], loop: float | None, turns: bool) -> np.ndarray:
    kind = np.array(modes[:-1])[:, None]
    h = np.maximum(np.diff(t), 1e-6)[:, None]
    d = np.diff(v, axis=0) / h
    start, end = np.zeros_like(d), np.zeros_like(d)
    start[1:] = join_slope(d[1:], d[:-1], h[1:], h[:-1], kind[:-1])
    end[:-1] = join_slope(d[:-1], d[1:], h[:-1], h[1:], kind[1:])
    if loop and len(t) > 2 and abs((t[-1] - t[0]) - loop) < 0.51 and (s := seam(v[0], v[-1], turns)):
        start[0] = join_slope(d[0], d[-1] * s, h[0], h[-1], kind[-1])
        end[-1] = join_slope(d[-1], d[0] * s, h[-1], h[0], kind[0])
    return segment(u, v[i], v[i + 1], h[i], start[i], end[i], kind[i])


def sample_curve(t: np.ndarray, v: np.ndarray, x: np.ndarray, mode: Modes = "smooth", loop: float | None = None, turns: bool = False) -> np.ndarray:
    """Sample keyed values (K,C) at frames x (F,) -> (F,C). `turns`: they are rotations, where q and -q are the same."""
    x = np.atleast_1d(np.asarray(x, dtype=np.float64))
    if len(t) == 1:
        return np.repeat(v[:1], len(x), axis=0)
    i = np.clip(np.searchsorted(t, x, side="right") - 1, 0, len(t) - 2)
    h = np.maximum(t[i + 1] - t[i], 1e-6)
    u = np.clip((x - t[i]) / h, 0.0, 1.0)[:, None]
    a, b = v[i], v[i + 1]
    if not isinstance(mode, str):
        return _mixed_curve(t, v, i, u, mode, loop, turns)
    if mode == "step":
        return np.where(u >= 1.0, b, a)
    if mode == "linear":
        return a + (b - a) * u
    if mode == "ease":
        s = 0.5 - 0.5 * np.cos(math.pi * u)
        return a + (b - a) * s
    m = hermite_tangents(t, v, loop, turns)
    u2, u3 = u * u, u * u * u
    hh = h[:, None]
    return (2 * u3 - 3 * u2 + 1) * a + (u3 - 2 * u2 + u) * hh * m[i] + (3 * u2 - 2 * u3) * b + (u3 - u2) * hh * m[i + 1]


def continuous(q: np.ndarray) -> np.ndarray:
    """Flip signs so consecutive quaternions stay in one hemisphere."""
    q = np.array(q, dtype=np.float64)
    if len(q) > 1:
        s = np.where(np.sum(q[1:] * q[:-1], axis=-1) < 0.0, -1.0, 1.0)
        q[1:] *= np.cumprod(s, axis=0)[..., None]
    return q


def sample_rot(t: np.ndarray, q: np.ndarray, x: np.ndarray, mode: Modes = "smooth", loop: float | None = None) -> np.ndarray:
    return qnorm(sample_curve(t, continuous(q), x, mode, loop, True))


def reduce_keys(values: np.ndarray, tol: float, is_rot: bool, loop: float | None = None, max_step: int = 24) -> list[int]:
    """Pick the fewest frames whose spline reproduces `values` (F,C) within tol (degrees or inches)."""
    f = len(values)
    if f <= 2:
        return list(range(f))
    v = continuous(values) if is_rot else np.asarray(values, dtype=np.float64)
    spread = qangle(v, v[:1]).max() if is_rot else np.linalg.norm(v - v[:1], axis=1).max()
    if spread <= tol:
        return [0, f - 1]
    keys = set(range(0, f, max_step)) | {0, f - 1}
    frames = np.arange(f, dtype=np.float64)
    for _ in range(40):
        ks = np.array(sorted(keys))
        if is_rot:
            err = qangle(sample_rot(ks.astype(float), v[ks], frames, "smooth", loop), v)
        else:
            err = np.linalg.norm(sample_curve(ks.astype(float), v[ks], frames, "smooth", loop) - v, axis=1)
        added = False
        for a, b in zip(ks[:-1], ks[1:]):
            if b - a > 1:
                seg = err[a + 1:b]
                j = int(seg.argmax())
                if seg[j] > tol:
                    keys.add(int(a + 1 + j))
                    added = True
        if not added:
            break
    return sorted(keys)


def two_bone_ik(
    rig: Rig, wp: np.ndarray, wq: np.ndarray,
    upper: int, lower: int, end: int,
    target: np.ndarray, end_rot: np.ndarray | None = None, pole: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve world rotations so `end` reaches `target`. Works on (3,) or (F,3) targets."""
    a, b, c = wp[..., upper, :], wp[..., lower, :], wp[..., end, :]
    l1 = np.linalg.norm(b - a, axis=-1, keepdims=True)
    l2 = np.linalg.norm(c - b, axis=-1, keepdims=True)
    to = target - a
    dist = np.linalg.norm(to, axis=-1, keepdims=True)
    d = np.clip(dist, np.abs(l1 - l2) + 0.05, (l1 + l2) * 0.9985)
    n = to / np.maximum(dist, 1e-6)

    bend = (b - a) if pole is None else np.broadcast_to(np.asarray(pole, dtype=np.float64), n.shape)
    if pole is None:
        cur = (c - a) / np.maximum(np.linalg.norm(c - a, axis=-1, keepdims=True), 1e-6)
        bend = bend - np.sum(bend * cur, axis=-1, keepdims=True) * cur
        bend = qrot(qfrom_to(cur, n), bend)
    bend = bend - np.sum(bend * n, axis=-1, keepdims=True) * n
    bl = np.linalg.norm(bend, axis=-1, keepdims=True)
    fwd = np.array([1.0, 0.0, 0.0]) - n[..., :1] * n
    bend = np.where(bl > 1e-4, bend / np.maximum(bl, 1e-6), fwd / np.maximum(np.linalg.norm(fwd, axis=-1, keepdims=True), 1e-6))

    cos_a = np.clip((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d), -1.0, 1.0)
    mid = a + n * (l1 * cos_a) + bend * (l1 * np.sqrt(np.maximum(0.0, 1.0 - cos_a * cos_a)))
    tip = a + n * d

    q_up = qnorm(qmul(qfrom_to(b - a, mid - a), wq[..., upper, :]))
    dir_low_now = qrot(qmul(q_up, qconj(wq[..., upper, :])), c - b)
    q_lo = qnorm(qmul(qmul(qfrom_to(dir_low_now, tip - mid), qmul(q_up, qconj(wq[..., upper, :]))), wq[..., lower, :]))
    q_end = wq[..., end, :] if end_rot is None else end_rot
    return q_up, q_lo, q_end


LIMBS: dict[str, tuple[str, str, str]] = {
    "hand_L": ("arm_upper_L", "arm_lower_L", "hand_L"),
    "hand_R": ("arm_upper_R", "arm_lower_R", "hand_R"),
    "ankle_L": ("leg_upper_L", "leg_lower_L", "ankle_L"),
    "ankle_R": ("leg_upper_R", "leg_lower_R", "ankle_R"),
}


def solve_limb(rig: Rig, lp: np.ndarray, lq: np.ndarray, end_name: str, target: np.ndarray,
               end_rot: np.ndarray | None = None, pole: np.ndarray | None = None) -> np.ndarray:
    """IK one limb; returns updated local rotations (same shape as lq). The end bone keeps its world rotation."""
    u, l, e = (rig.idx[n] for n in LIMBS[end_name])
    wp, wq = rig.fk_to(lp, lq, e)
    qu, ql, qe = two_bone_ik(rig, wp, wq, u, l, e, np.asarray(target, dtype=np.float64), end_rot, pole)
    out = np.array(lq, dtype=np.float64)
    out[..., u, :] = qmul(qconj(wq[..., rig.parent[u], :]), qu)

    out[..., l, :] = qmul(qconj(qu), ql)
    out[..., e, :] = qmul(qconj(ql), qe)
    return qnorm(out)


def stands(rig: Rig, before: tuple[np.ndarray, np.ndarray], after: tuple[np.ndarray, np.ndarray], end_name: str) -> np.ndarray:
    """Whether a foot is in the same place in two poses, rather than on its way to another."""
    e = rig.idx[end_name]
    return _stood(rig, end_name, *(tuple(x[:, e] for x in rig.fk_to(*k, e)) for k in (before, after)))


def _stood(rig: Rig, end_name: str, a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    leg = sum(float(np.linalg.norm(rig.pos[rig.idx[n]])) for n in LIMBS[end_name][1:])
    return (np.linalg.norm(b[0] - a[0], axis=1) <= 0.05 * leg) & (qangle(a[1], b[1]) <= 25.0)


def hold_between(rig: Rig, lp: np.ndarray, lq: np.ndarray, before: tuple[np.ndarray, np.ndarray], after: tuple[np.ndarray, np.ndarray],
                 w: np.ndarray, end_name: str) -> tuple[np.ndarray, np.ndarray]:
    """Keep a foot planted on the way from one key to the next: (local rotations, which frames were changed). `before` and `after` are the poses"""
    e = rig.idx[end_name]
    p, _q = rig.fk_to(lp, lq, e)
    (pa, qa), (pb, qb) = (tuple(x[:, e] for x in rig.fk_to(*k, e)) for k in (before, after))
    target, turn, w = pa + (pb - pa) * w[:, None], qslerp(qa, qb, w), np.asarray(w)
    on = _stood(rig, end_name, (pa, qa), (pb, qb)) & (w > 1e-6) & (w < 1 - 1e-6)
    on &= np.linalg.norm(p[:, e] - pa, axis=1) > 1e-4
    if not on.any():
        return lq, on
    out = lq.copy()
    out[on] = solve_limb(rig, lp[on], lq[on], end_name, target[on], end_rot=turn[on])
    return out, on


def find_loop(lq: np.ndarray, root: np.ndarray, core: Sequence[int], min_fraction: float = 0.55) -> tuple[int, int, float]:
    """Longest (start, end) whose poses *and velocities* match, so end wraps onto start without a pop."""
    f = len(lq)
    feat = np.concatenate([qto_mat(lq[:, list(core)])[..., :2].reshape(f, -1), root * 0.05], axis=1)
    w = 2
    pad = np.pad(feat, ((w, w), (0, 0)), mode="edge")
    win = np.concatenate([pad[k:k + f] for k in range(2 * w + 1)], axis=1)
    sq = np.sum(win * win, axis=1)
    d = np.sqrt(np.maximum(sq[:, None] + sq[None, :] - 2.0 * win @ win.T, 0.0) / (win.shape[1]))
    s, e = np.meshgrid(np.arange(f), np.arange(f), indexing="ij")
    ok = (e - s >= max(8, int(f * min_fraction))) & (s >= w) & (e < f - w)
    if not ok.any():
        return 0, f - 1, float(d[0, -1])
    dd = np.where(ok, d, np.inf)
    best = float(dd.min())
    good = dd <= max(best * 1.25, best + 0.004)
    length = np.where(good, e - s, -1)
    i, j = np.unravel_index(int(length.argmax()), length.shape)
    return int(i), int(j), float(d[i, j])


LOOP_BLEND = 8


def loop_meets(p0: np.ndarray, q0: np.ndarray, p1: np.ndarray, q1: np.ndarray, body: np.ndarray) -> bool:
    """Whether the last pose is close enough to the first to loop as it is."""
    return not body.any() or bool(qangle(q0, q1)[body].max() <= 1.0 and np.abs(p0 - p1)[body].max() <= 0.5)


def lead_home(p: np.ndarray, q: np.ndarray, p0: np.ndarray, q0: np.ndarray, p1: np.ndarray, q1: np.ndarray, w: float) -> tuple[np.ndarray, np.ndarray]:
    """One pose of close_loop: `w` 0..1 of the way through the last frames, from a clip that begins with p0/q0 and ends with p1/q1."""
    w = w * w * (3 - 2 * w)
    return p + (p0 - p1) * w, qslerp(q, qmul(q0, qmul(qconj(q1), q)), np.full(len(q), w))


def close_loop(lp: np.ndarray, lq: np.ndarray, blend: int = LOOP_BLEND) -> tuple[np.ndarray, np.ndarray]:
    """Spread the leftover start/end mismatch over the last few frames so last == first exactly."""
    lp, lq = np.array(lp), np.array(lq)
    n = min(blend, len(lq) - 1)
    for k in range(n + 1):
        i = len(lq) - 1 - n + k
        w = k / n
        w = w * w * (3 - 2 * w)
        lp[i] = lp[i] + (lp[0] - lp[-1]) * w if k < n else lp[0]
        if k < n:
            lq[i] = qslerp(lq[i], qmul(lq[0], qmul(qconj(lq[-1]), lq[i])), np.full(lq.shape[1], w))
        else:
            lq[i] = lq[0]
    return lp, lq


def tracks_to_local(bones: list[dict[str, Any]], tracks: dict[str, Any], n_frames: int | np.ndarray, mode: str = "smooth",
                    loop: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate editable tracks on every frame, or at the given ones -> local positions and rotations."""
    rig = rig_for(bones)
    x = np.arange(n_frames, dtype=np.float64) if isinstance(n_frames, int) else np.asarray(n_frames, dtype=np.float64)
    n_frames = len(x)
    lp = np.repeat(rig.pos[None], n_frames, axis=0)
    lq = np.repeat(rig.rot[None], n_frames, axis=0)

    def arrays(keys: list[dict[str, Any]], fld: str) -> tuple[np.ndarray, np.ndarray, Modes]:
        ks = sorted(keys, key=lambda k: float(k["frame"]))
        return np.array([float(k["frame"]) for k in ks]), np.array([k[fld] for k in ks], dtype=np.float64), key_modes(ks, mode)

    offsets = dict(tracks.get("bones_pos") or {})
    if tracks.get("pelvis_pos"):
        offsets["pelvis"] = tracks["pelvis_pos"]
    for name, keys in offsets.items():
        if keys and name in rig.idx:
            t, v, how = arrays(keys, "v")
            lp[:, rig.idx[name]] += sample_curve(t, v, x, how, loop)
    for name, keys in (tracks.get("bones") or {}).items():
        if keys and name in rig.idx:
            t, e, how = arrays(keys, "r")
            i = rig.idx[name]
            lq[:, i] = qmul(rig.rot[i], sample_rot(t, euler_to_q(e), x, how, loop))
    return lp, qnorm(lq)


def local_to_tracks(bones: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray, names: Sequence[str],
                    tol_deg: float = 0.6, tol_pos: float = 0.12, loop: bool = False) -> dict[str, Any]:
    """Fit editable keys to a baked clip. Curves stay within the tolerance of every original frame."""
    rig = rig_for(bones)
    f = len(lq)
    span = float(f - 1) if loop else None
    out: dict[str, Any] = {"pelvis_pos": [], "bones": {}}
    if "pelvis" in rig.idx:
        i = rig.idx["pelvis"]
        v = lp[:, i] - rig.pos[i]
        if np.abs(v).max() > 1e-3:
            out["pelvis_pos"] = [{"frame": k, "v": [round(float(c), 3) for c in v[k]]} for k in reduce_keys(v, tol_pos, False, span)]
    for name in names:
        i = rig.idx.get(name)
        if i is None:
            continue
        d = continuous(qmul(qconj(rig.rot[i]), lq[:, i]))
        if qangle(d, IDENT).max() < 0.2:
            continue
        e = q_to_euler(d)
        out["bones"][name] = [{"frame": k, "r": [round(float(c), 3) for c in e[k]]} for k in reduce_keys(d, tol_deg, True, span)]
    return out


def frames_to_arrays(bones: list[dict[str, Any]], frames: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    rig = rig_for(bones)
    lp = np.array([[fr[n][0] if n in fr else rig.pos[i] for i, n in enumerate(rig.names)] for fr in frames], dtype=np.float64)
    lq = np.array([[fr[n][1] if n in fr else rig.rot[i] for i, n in enumerate(rig.names)] for fr in frames], dtype=np.float64)
    return lp, qnorm(lq)


def arrays_to_frames(bones: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray) -> list[dict[str, Any]]:
    names = rig_for(bones).names
    return [dict(zip(names, zip(p, q))) for p, q in zip(lp.tolist(), lq.tolist())]


def simulate_chain(rig: Rig, lp: np.ndarray, lq: np.ndarray, chain: Sequence[int], fps: float,
                   looping: bool, floor: float = 1.5, stiffness: float = 0.22, damping: float = 0.86) -> np.ndarray:
    """Follow-through for a bone chain: lags behind the body, keeps its length and never sinks into the floor."""
    chain = list(chain)
    if len(chain) < 3:
        return lq
    wp, wq = rig.fk(lp, lq)
    goal = wp[:, chain]
    seg = np.linalg.norm(np.diff(goal[0], axis=0), axis=1)
    n = len(chain)
    stiff = (stiffness * np.linspace(1.0, 0.25, n))[:, None]
    grav = -386.0 / (fps * fps) * 0.12
    p = goal[0].copy()
    prev = p.copy()
    out = np.empty_like(goal)

    order = list(range(len(goal) - 1)) * 4 if looping else [0] * 30 + list(range(len(goal)))
    for f in order:
        vel = (p - prev) * damping
        prev = p.copy()
        p = p + vel
        p[:, 2] += grav
        p += (goal[f] - p) * stiff
        for _ in range(6):
            p[0], p[1] = goal[f, 0], goal[f, 1]
            p[:, 2] = np.maximum(p[:, 2], floor)
            p[0], p[1] = goal[f, 0], goal[f, 1]
            for i in range(1, n - 1):
                d = p[i + 1] - p[i]
                p[i + 1] = p[i] + d * (seg[i] / max(1e-6, float(np.linalg.norm(d))))
        out[f] = p
    if looping:
        w = np.linspace(1.0, 0.0, min(8, len(out)))[::-1][:, None, None] ** 2
        out[-len(w):-1] += (w * (out[0] - (2 * out[-2] - out[-3])))[:-1]
        out[-1] = out[0]
    lq = np.array(lq)

    par = wq[:, rig.parent[chain[0]]]
    for i in range(n - 1):
        b = chain[i]
        cur = qnorm(qmul(par, lq[:, b]))
        rest_dir = qrot(cur, lp[:, chain[i + 1]])
        new = qnorm(qmul(qfrom_to(rest_dir, out[:, i + 1] - out[:, i]), cur))
        lq[:, b] = qmul(qconj(par), new)
        par = new
    return qnorm(lq)


TF2_BODY = {
    "bip_pelvis": "pelvis", "bip_spine_0": "spine_0", "bip_spine_1": "spine_1", "bip_spine_2": "spine_2",
    "bip_spine_3": "spine_3", "bip_neck": "neck_0", "bip_head": "head",
    **{f"bip_{h}_{s}": f"{a}_{s}" for s in "LR" for h, a in {
        "collar": "clavicle", "upperArm": "arm_upper", "lowerArm": "arm_lower", "hand": "hand",
        "hip": "leg_upper", "knee": "leg_lower", "foot": "ankle", "toe": "ball"}.items()},
}
TF2_FINGERS = {f"bip_{f}_{j}_{s}": f"finger_{f}_{j}_{s}" for s in "LR" for f in ("thumb", "index", "middle", "ring", "pinky") for j in range(3)}


_AIM = {
    **{f"arm_upper_{s}": f"arm_lower_{s}" for s in "LR"}, **{f"arm_lower_{s}": f"hand_{s}" for s in "LR"},
    **{f"leg_upper_{s}": f"leg_lower_{s}" for s in "LR"}, **{f"leg_lower_{s}": f"ankle_{s}" for s in "LR"},
    **{f"hand_{s}": f"finger_middle_0_{s}" for s in "LR"},
    **{f"finger_{f}_{j}_{s}": f"finger_{f}_{j + 1}_{s}" for s in "LR" for f in ("thumb", "index", "middle", "ring", "pinky") for j in range(2)},
}
Q_YUP_TO_ZUP = np.array([0.5, 0.5, 0.5, 0.5])


def retarget_tf2(src_bones: list[dict[str, Any]], src_frames: list[list[tuple[list[float], list[float]]]],
                 dst_bones: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    """Retarget decoded TF2 frames to a Deadlock skeleton. Returns local (F,N,3) positions and (F,N,4) rotations."""
    src = Rig([{"name": b["name"], "parent": b["parent"], "pos": b["pos"], "rot": b.get("quat", b.get("rot"))} for b in src_bones])
    slp = np.array([[p for p, _ in fr] for fr in src_frames], dtype=np.float64)
    slq = qnorm(np.array([[q for _, q in fr] for fr in src_frames], dtype=np.float64))
    swp, swq = src.fk(slp, slq)

    ref_p, ref_q = qrot(Q_YUP_TO_ZUP, src.rest_wp), qnorm(qmul(Q_YUP_TO_ZUP, src.rest_wq))
    names = {**TF2_BODY, **TF2_FINGERS}
    return retarget_world(ref_p, ref_q, swp, swq, {d: src.idx[s] for s, d in names.items() if s in src.idx}, dst_bones)


def upright(ref_p: np.ndarray, pairs: dict[str, int]) -> np.ndarray:
    """Rotation that turns a source bind pose Z-up and facing +X, judged from where its hips and head are."""
    if any(n not in pairs for n in ("leg_upper_L", "leg_upper_R", "ankle_L", "ankle_R", "pelvis")):
        return IDENT.copy()
    p = {n: ref_p[i] for n, i in pairs.items()}
    up = p["pelvis"] - (p["ankle_L"] + p["ankle_R"]) * 0.5

    k = int(np.abs(up).argmax())
    axis = np.zeros(3)
    axis[k] = np.sign(up[k])
    q = qfrom_to(axis, UP)
    left = qrot(q, p["leg_upper_L"] - p["leg_upper_R"])
    return qmul(qaxis(UP, 90.0 - math.degrees(math.atan2(left[1], left[0]))), q)


def retarget_world(ref_p: np.ndarray, ref_q: np.ndarray, swp: np.ndarray, swq: np.ndarray,
                   pairs: dict[str, int], dst_bones: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    """Retarget world-space motion given the source bind pose and a {hero bone: source index} map (all Z-up, +X forward)."""
    dst = rig_for(dst_bones)
    f = len(swp)
    pairs = {d: i for d, i in pairs.items() if d in dst.idx}
    if "pelvis" not in pairs:
        raise RuntimeError("No matching pelvis/hips bone in this animation or hero, so it cannot be retargeted.")

    target_w: dict[int, np.ndarray] = {}
    for name, si in pairs.items():
        di = dst.idx[name]
        base = dst.rest_wq[di]
        aim = _AIM.get(name) or (_AIM_LAST.get(name))
        a_from, a_to = (name, aim) if name in _AIM else (aim, name)
        if aim and a_from in pairs and a_to in pairs:
            dd = dst.rest_wp[dst.idx[a_to]] - dst.rest_wp[dst.idx[a_from]]
            sd = ref_p[pairs[a_to]] - ref_p[pairs[a_from]]
            base = qmul(qfrom_to(dd, sd), base)
        elif name[:-1] == "hand_" and all(f"{n}_{name[-1]}" in pairs for n in ("arm_lower", "hand")):
            lo = f"arm_lower_{name[-1]}"
            base = qmul(qfrom_to(dst.rest_wp[di] - dst.rest_wp[dst.idx[lo]], ref_p[si] - ref_p[pairs[lo]]), base)
        target_w[di] = qnorm(qmul(qmul(swq[:, si], qconj(ref_q[si])), base))

    lp = np.repeat(dst.pos[None], f, axis=0)
    lq = np.repeat(dst.rot[None], f, axis=0)
    wq = np.empty((f, dst.n, 4))
    for i in range(dst.n):
        pa = dst.parent[i]
        parent_q = wq[:, pa] if pa >= 0 else np.broadcast_to(IDENT, (f, 4))
        if i in target_w:
            wq[:, i] = target_w[i]
            lq[:, i] = qmul(qconj(parent_q), target_w[i])
        else:
            wq[:, i] = qmul(parent_q, lq[:, i])
    lq = qnorm(lq)

    pel = dst.idx["pelvis"]
    sp = pairs["pelvis"]
    feet = [s for s in "LR" if f"ankle_{s}" in pairs]
    if feet:
        s_leg = ref_p[sp, 2] - np.mean([ref_p[pairs[f"ankle_{s}"], 2] for s in feet])
        d_leg = dst.rest_wp[pel, 2] - np.mean([dst.rest_wp[dst.idx[f"ankle_{s}"], 2] for s in feet])
        scale = d_leg / max(1e-4, s_leg)
    else:
        scale = 1.0
    off_w = (swp[:, sp] - ref_p[sp]) * scale
    pa = dst.parent[pel]
    lp[:, pel] += qrot(qconj(dst.rest_wq[pa]), off_w) if pa >= 0 else off_w

    for s in feet:
        end = f"ankle_{s}"
        if not all(n in dst.idx for n in LIMBS[end]):
            continue
        ei, si = dst.idx[end], pairs[end]
        tgt = dst.rest_wp[ei] + (swp[:, si] - ref_p[si]) * scale

        ankle_q = target_w[ei]
        down = qconj(dst.rest_wq[ei])
        sole_pts = [np.array([dst.rest_wp[ei, 0] - 3.5, dst.rest_wp[ei, 1], 0.0])]
        if f"ball_{s}" in dst.idx:
            bp = dst.rest_wp[dst.idx[f"ball_{s}"]]
            sole_pts.append(np.array([bp[0], bp[1], 0.0]))
        low = np.min([(tgt + qrot(ankle_q, qrot(down, pt - dst.rest_wp[ei])))[:, 2] for pt in sole_pts], axis=0)
        tgt[:, 2] += np.maximum(0.0, -low)
        lq = solve_limb(dst, lp, lq, end, tgt, end_rot=ankle_q)
        if f"ball_{s}" in target_w:
            b = dst.idx[f"ball_{s}"]
            lq[:, b] = qnorm(qmul(qconj(ankle_q), target_w[b]))
    return lp, lq


_AIM_LAST = {f"finger_{f}_2_{s}": f"finger_{f}_1_{s}" for s in "LR" for f in ("thumb", "index", "middle", "ring", "pinky")}


def on_the_spot(rig: Rig, lp: np.ndarray, least: float = 12.0) -> np.ndarray:
    """A walk without its way forward: the game moves the hero itself. A way shorter than `least` inches is a step or a lean, and stays."""
    pel = rig.idx.get("pelvis")
    if pel is None or len(lp) < 3:
        return lp
    way = lp[-1, pel] - lp[0, pel]
    way[2] = 0.0
    if np.linalg.norm(way) < least:
        return lp
    lp = lp.copy()
    lp[:, pel] -= np.linspace(0, 1, len(lp))[:, None] * way
    return lp


def girth(rig: Rig) -> float:
    """How broad this hero is, 1 for Abrams."""
    a, b = (rig.idx.get(f"arm_upper_{s}") for s in "LR")
    return 1.0 if a is None or b is None else float(np.clip(np.linalg.norm(rig.rest_wp[a] - rig.rest_wp[b]) / 29.7, 0.5, 1.0))


def push_arms_out(rig: Rig, lp: np.ndarray, lq: np.ndarray, radius: float = 11.5, hand_radius: float = 12.5) -> np.ndarray:
    """Keep elbows and hands outside the torso (a capsule from hips to upper chest)."""
    need = ("spine_0", "spine_3", "hand_L", "arm_upper_L", "arm_lower_L", "hand_R")
    if any(n not in rig.idx for n in need):
        return lq
    for s in "LR":
        up, lo, ha = (rig.idx[n] for n in LIMBS[f"hand_{s}"])
        wp, wq = rig.fk(lp, lq)
        a, b = wp[:, rig.idx["spine_0"]], wp[:, rig.idx["spine_3"]]
        a = a + (a - b) * 0.25

        fwd = qrot(qmul(wq[:, rig.idx["spine_2"]], qconj(rig.rest_wq[rig.idx["spine_2"]])), np.array([1.0, 0.0, 0.0]))
        a, b = a + fwd * 2.5, b + fwd * 2.5

        def pushed(p: np.ndarray, r: float) -> tuple[np.ndarray, np.ndarray]:
            ab = b - a
            t = np.clip(np.sum((p - a) * ab, axis=1) / np.sum(ab * ab, axis=1), 0.0, 1.0)[:, None]
            d = p - (a + ab * t)
            l = np.linalg.norm(d, axis=1, keepdims=True)
            depth = np.maximum(0.0, r - l)
            k = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0
            depth = np.convolve(np.pad(depth[:, 0], 2, mode="edge"), k, mode="valid")[:, None]
            return p + d / np.maximum(l, 1e-6) * depth, depth[:, 0]

        hand_t, dep = pushed(wp[:, ha], hand_radius)

        mid = 0.5 * (wp[:, lo] + wp[:, ha])
        mid_t, dep2 = pushed(mid, radius)
        hand_t = hand_t + (mid_t - mid)
        if max(dep.max(), dep2.max()) > 0.05:
            lq = solve_limb(rig, lp, lq, f"hand_{s}", hand_t, end_rot=wq[:, ha])
    return lq
