"""A small cloth simulation for the preview: a skirt or a cape that swings while an animation plays."""

from __future__ import annotations

import heapq
import math
import re
from typing import Any

import numpy as np

STEP = 1 / 360
ROUNDS = (6, 12)
JUMP = 40.0
LONGEST = 0.1
FASTEST = 400.0
GIVE = 1.01
START = 24
WRONG = -0.2
THROUGH = 2.5
SHEAR, BEND = 0.75, 0.22
AIR = 1.2
SWING = 0.22
ENDS = 10
WAYS = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if x or y or z], float)
WAYS /= np.linalg.norm(WAYS, axis=1)[:, None]


def _pairs(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(edges, diagonals of quads, pairs across an edge) as rows of two points, each once."""
    edges, shear, bend = set(), set(), set()
    over: dict[tuple[int, int], list[dict[int, int]]] = {}
    key = lambda a, b: (a, b) if a < b else (b, a)  # noqa: E731
    for f in faces.tolist():
        f = [i for k, i in enumerate(f) if i >= 0 and i not in f[:k]]
        n = len(f)
        if n < 3:
            continue
        for k in range(n):
            a, b = f[k], f[(k + 1) % n]
            edges.add(key(a, b))
            over.setdefault(key(a, b), []).append({a: f[k - 1], b: f[(k + 2) % n]})
        if n == 4:
            shear |= {key(f[0], f[2]), key(f[1], f[3])}
    for e, near in over.items():
        for i in range(len(near) - 1):
            for p in e:
                a, b = near[i][p], near[i + 1][p]
                if a != b:
                    bend.add(key(a, b))
    shear -= edges
    bend -= edges | shear
    return tuple(np.array(sorted(s), np.intp).reshape(-1, 2) for s in (edges, shear, bend))


def _colours(e: np.ndarray, n: int) -> list[np.ndarray]:
    """Rows of `e` in groups in which no point comes twice, so that a group can be done at once."""
    used: list[set[int]] = [set() for _ in range(n)]
    out: list[list[int]] = []
    for i, (a, b) in enumerate(e.tolist()):
        c = 0
        while c in used[a] or c in used[b]:
            c += 1
        used[a].add(c)
        used[b].add(c)
        if c == len(out):
            out.append([])
        out[c].append(i)
    return [np.array(c, np.intp) for c in out]


def _tethers(v: np.ndarray, links: np.ndarray, hold: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every point the nearest fixed one and the way there along the cloth (infinite without one)."""
    near: list[list[tuple[int, float]]] = [[] for _ in v]
    for (a, b), d in zip(links.tolist(), np.linalg.norm(v[links[:, 0]] - v[links[:, 1]], axis=1).tolist()):
        near[a].append((b, d))
        near[b].append((a, d))
    far, to = np.full(len(v), np.inf), np.zeros(len(v), np.intp)
    todo = [(0.0, int(i), int(i)) for i in np.flatnonzero(hold)]
    while todo:
        d, i, root = heapq.heappop(todo)
        if d >= far[i]:
            continue
        far[i], to[i] = d, root
        for j, w in near[i]:
            if d + w < far[j]:
                heapq.heappush(todo, (d + w, j, root))
    return to, far


class _Frames:
    """How a small patch around every point of a mesh is turned against its shape at rest."""

    def __init__(self, v: np.ndarray, faces: np.ndarray) -> None:
        f = np.asarray(faces, np.intp).reshape(len(faces), -1)
        if f.shape[1] == 3:
            f = np.c_[f, np.full(len(f), -1)]
        self.count = len(v)
        self.ends = np.where(f[:, 3:4] >= 0, f, f[:, [0, 1, 2, 0]])[:, [0, 2, 1, 3]]
        owner, face = f.ravel(), np.repeat(np.arange(len(f)), 4)
        order = np.argsort(owner, kind="stable")
        order = order[owner[order] >= 0]
        self.points, self.first = np.unique(owner[order], return_index=True)
        self.face = face[order]
        around: list[set[int]] = [set() for _ in v]
        for q in f.tolist():
            q = [i for i in q if i >= 0]
            for k, a in enumerate(q):
                around[a] |= {q[k - 1], q[(k + 1) % len(q)]} - {a}
        self.pull = np.zeros((len(self.points), 2), np.intp)
        for k, i in enumerate(self.points.tolist()):
            near = np.array(sorted(around[i]) or [i])
            d = np.linalg.norm(v[near][:, None] - v[near][None], axis=2)
            self.pull[k] = near[list(np.unravel_index(d.argmax(), d.shape))]
        self.rest = self._axes(np.asarray(v, float))

    def normals(self, x: np.ndarray) -> np.ndarray:
        """Of the points that have faces, not of length 1."""
        c = x[self.ends]
        n = _cross(c[:, 1] - c[:, 0], c[:, 3] - c[:, 2])
        return np.add.reduceat(n[self.face], self.first, axis=0) if len(self.points) else np.zeros((0, 3))

    def _axes(self, x: np.ndarray) -> np.ndarray:
        n = _unit(self.normals(x))
        t = x[self.pull[:, 1]] - x[self.pull[:, 0]]
        t = _unit(t - n * np.einsum("ij,ij->i", t, n)[:, None])
        return np.stack([t, _cross(n, t), n], axis=1)

    def turns(self, x: np.ndarray) -> np.ndarray:
        """(n, 3, 3) for column vectors; points without a face are not turned."""
        out = np.broadcast_to(np.eye(3), (self.count, 3, 3)).copy()
        out[self.points] = np.matmul(self._axes(x).transpose(0, 2, 1), self.rest)
        return out


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """np.cross takes four times as long on short lists."""
    ax, ay, az = a.T
    bx, by, bz = b.T
    return np.stack([ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx], axis=1)


def _unit(a: np.ndarray) -> np.ndarray:
    return a / np.maximum(np.sqrt(np.einsum("ij,ij->i", a, a)), 1e-9)[:, None]


class Sim:
    """`v`: the points at rest, `faces`: quads or triangles (then with -1 at the end), points that belong together must be one point."""

    def __init__(self, v: np.ndarray, faces: np.ndarray, hold: np.ndarray, goal: np.ndarray, radius: np.ndarray, shapes: list[dict[str, Any]],
                 gravity: float = 360.0, friction: float = 0.3, rest_bones: np.ndarray | None = None, stray: np.ndarray | None = None) -> None:
        v = np.asarray(v, float).reshape(-1, 3)
        n = self.count = len(v)
        faces = np.asarray(faces, np.intp)
        faces = faces.reshape(len(faces), -1) if len(faces) else np.zeros((0, 4), np.intp)
        goal = np.clip(np.nan_to_num(np.broadcast_to(np.asarray(goal, float), n)), 0, 1)
        self.fixed = (np.broadcast_to(np.asarray(hold, float), n) > .5) | (goal > .98)
        self.free = np.flatnonzero(~self.fixed)
        self.held = np.flatnonzero(self.fixed)
        self.radius = np.broadcast_to(np.asarray(radius, float), n).copy()
        self.gravity, self.friction = float(gravity), float(friction)
        g = goal[self.free]
        w = 20 * g / (1 - g)
        self._pull, self._damp = w * w, AIR + 2 * SWING * w
        self._leash = None if stray is None else np.maximum(np.broadcast_to(np.asarray(stray, float), n)[self.free], 1e-3)

        edges, shear, bend = _pairs(faces)
        some = lambda e: e[~(self.fixed[e[:, 0]] & self.fixed[e[:, 1]]) & (np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1) > 1e-4)]  # noqa: E731
        links = np.concatenate([edges, shear])
        self.edges = some(edges)
        self._move = (~self.fixed).astype(float)
        self._stretch = [self._group(v, self.edges[c]) for c in _colours(self.edges, n)]
        self._all = self._group(v, self.edges)[:3]
        shear, bend = some(shear), some(bend)
        soft = np.concatenate([shear, bend])
        self._soft = None
        if len(soft):
            a, b, rest, wa, wb = self._group(v, soft)
            k = np.r_[np.full(len(shear), SHEAR), np.full(len(bend), BEND)]
            own = np.r_[a, b]
            order = np.argsort(own, kind="stable")
            pts, first = np.unique(own[order], return_index=True)
            much = np.add.reduceat(np.r_[k, k][order], first)
            share = np.r_[wa[:, 0] * k, -wb[:, 0] * k][order].repeat(3).reshape(-1, 3)
            self._soft = a, b, rest, share, order % len(soft), pts, first, np.minimum(1, 1 / much).repeat(3).reshape(-1, 3)
        to, far = _tethers(v, links, self.fixed)
        t = self.free[np.isfinite(far[self.free])]
        self._tether = t, to[t], far[t] * GIVE
        self.bones = np.array([s["bone"] for s in shapes], np.intp)
        self._ends = np.array([[[*s["a"], 1], [*s["b"], 1]] for s in shapes], float).reshape(-1, 2, 4)
        self._size = np.array([[s["ra"], s["rb"]] for s in shapes], float).reshape(-1, 2)
        for i, (ends, (ra, rb)) in enumerate(zip(self._ends, self._size)):
            if np.linalg.norm(ends[1] - ends[0]) <= abs(ra - rb) + 1e-6:
                k = int(rb > ra)
                self._ends[i], self._size[i] = ends[k], self._size[i][k]
        self._rest, self._rest_ends = v, None if rest_bones is None or not len(shapes) else self._place(rest_bones)
        self._side: np.ndarray | None = None
        if self._rest_ends is not None:
            e = self._rest_ends
            deep, t = self._depth(v, self.radius, e, self._measure(e, self._size))
            way = v[:, None] - e[:, 0] - (e[:, 1] - e[:, 0]) * t[..., None]
            way /= np.maximum(np.linalg.norm(way, axis=2), 1e-6)[..., None]
            way[deep < -1.5 * self._size.max(axis=1)] = 0
            self._side = np.einsum("psj,sjk->psk", way, np.asarray(rest_bones, float)[self.bones][:, :3, :3])
        self.x = v.copy()
        self.vel = np.zeros((n, 3))
        self._at: np.ndarray | None = None
        self._was: np.ndarray | None = None

    def _group(self, v: np.ndarray, e: np.ndarray) -> tuple[np.ndarray, ...]:
        a, b = e.T
        wa, wb = self._move[a], self._move[b]
        s = np.maximum(wa + wb, 1)
        return a, b, np.linalg.norm(v[a] - v[b], axis=1), *(np.repeat((w / s)[:, None], 3, axis=1) for w in (wa, wb))


    def reset(self, targets: np.ndarray, bones: np.ndarray) -> np.ndarray:
        """Starts again at rest in this pose. Takes about 65 ms with `rest_bones`, else no more than a step."""
        t = np.nan_to_num(np.asarray(targets, float).reshape(-1, 3))
        ends = np.nan_to_num(self._place(bones))
        self.vel = np.zeros_like(t)
        if self._rest_ends is None or not len(self.free):
            self.x = t.copy()
            self._finish(ends, t, self._near(ends, ends, t))
        else:
            a, b = self._rest.mean(axis=0), t.mean(axis=0)
            u, _s, w = np.linalg.svd((self._rest - a).T @ (t - b))
            turn = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ w)) or 1]) @ w
            t0, e0 = (self._rest - a) @ turn + b, (self._rest_ends - a) @ turn + b
            self.x = t0.copy()
            for k in range(START):
                f, g = k / START, (k + 1) / START
                self._advance(t0 + (t - t0) * f, t0 + (t - t0) * g, e0 + (ends - e0) * f, e0 + (ends - e0) * g, bones, 1 / 60)
            self.vel[:] = 0
        if not np.isfinite(self.x).all():
            self.x, self.vel = t.copy(), np.zeros_like(t)
        self._at, self._was = t.copy(), ends
        return self.x.copy()

    def step(self, targets: np.ndarray, bones: np.ndarray, dt: float) -> np.ndarray:
        """The points after `dt` seconds. `targets`: where the animated body would carry each of them, `bones`: the world matrices (B, 4, 4)."""
        t = np.asarray(targets, float).reshape(-1, 3)
        if not self.count:
            return self.x.copy()
        ends = self._place(bones)
        if not np.isfinite(t).all() or not np.isfinite(ends).all():
            return self.x.copy()
        if self._at is None or np.abs(t - self._at).max() > JUMP / 2 and ((t - self._at) ** 2).sum(axis=1).max() > JUMP ** 2:
            return self.reset(t, bones)
        if not dt > 0:
            return self.x.copy()
        self._advance(self._at, t, self._was, ends, bones, min(float(dt), LONGEST))
        if not np.isfinite(self.x).all() or not np.isfinite(self.vel).all():
            return self.reset(t, bones)
        self._at, self._was = t.copy(), ends
        return self.x.copy()

    def _advance(self, t0: np.ndarray, t1: np.ndarray, e0: np.ndarray, e1: np.ndarray, bones: np.ndarray, dt: float) -> None:
        """One step, while the body goes from `t0` to `t1` and the shapes from `e0` to `e1`."""
        rounds = min(max(math.ceil(dt / STEP - 1e-6), ROUNDS[0]), ROUNDS[1])
        h, free, held = dt / rounds, self.free, self.held
        going = (t1 - t0) / dt
        near = self._near(e0, e1, np.concatenate([t0, t1, self.x]))
        ends, e0, e1 = e1, e0[near], e1[near]
        shape = self._measure(e1, self._size[near])
        surface = (e1 - e0) / rounds
        side = None if self._side is None or not len(near) else (self._side[:, near], np.asarray(bones, float)[self.bones[near], :3, :3])
        x, vel = self.x, self.vel[free]
        down = np.array([0, 0, -self.gravity * h])
        pull, damp = (h * self._pull)[:, None], (h * self._damp)[:, None]
        least = 1 / (1 + damp + h * pull)
        with_body = damp * going[free]
        for k in range(1, rounds + 1):
            f = k / rounds
            t = t0 + (t1 - t0) * f
            old = x
            vel = (vel + pull * (t[free] - x[free]) + with_body + down) * least
            x = x.copy()
            x[free] += vel * h
            x[held] = t[held]
            if self._leash is not None:
                off = x[free] - t[free]
                x[free] = t[free] + off * np.minimum(1, self._leash / np.maximum(np.sqrt(np.einsum("ij,ij->i", off, off)), 1e-9))[:, None]
            self._relax(x, k % 2 == 1)
            self._keep(x)
            if len(near):
                self._collide(x, e0 + (e1 - e0) * f, shape, old, surface, side)
            vel = (x[free] - old[free]) / h
            much = vel - going[free]
            fast = np.sqrt(np.einsum("ij,ij->i", much, much))
            if fast.max(initial=0) > FASTEST:
                vel = going[free] + much * np.minimum(1, FASTEST / np.maximum(fast, 1e-9))[:, None]
        self.x, self.vel = x, going.copy()
        self.vel[free] = vel
        self._finish(ends, t1, near)

    def settle(self, targets: np.ndarray, bones: np.ndarray, seconds: float = 1.0) -> np.ndarray:
        """Lets the cloth hang in a pose that stands still. Takes about a fifth of that time; good before the first picture."""
        for _ in range(max(1, round(seconds * 40))):
            self.step(targets, bones, 1 / 40)
        return self.x.copy()

    def stretch(self) -> float:
        """How much longer than at rest the worst edge is: 0.05 = 5 %."""
        a, b, rest = self._all
        d = self.x.take(a, axis=0) - self.x.take(b, axis=0)
        return float((np.sqrt(np.einsum("ij,ij->i", d, d)) / rest).max(initial=1.0)) - 1

    def inside(self) -> np.ndarray:
        """How deep each point is in the shapes (negative: outside). Held points are not kept out."""
        if self._was is None or not len(self._was):
            return np.full(self.count, -np.inf)
        return self._depth(self.x, self.radius, self._was, self._measure(self._was, self._size))[0].max(axis=1)


    def _relax(self, x: np.ndarray, soft: bool = True) -> None:
        if soft and self._soft:
            a, b, rest, w, pick, pts, first, much = self._soft
            d = x.take(b, axis=0) - x.take(a, axis=0)
            d *= (1 - rest / np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)), 1e-6))[:, None]
            x[pts] += np.add.reduceat(d.take(pick, axis=0) * w, first, axis=0) * much
        for a, b, rest, wa, wb in self._stretch:
            xa, xb = x.take(a, axis=0), x.take(b, axis=0)
            d = xb - xa
            d *= (1 - rest / np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)), 1e-6))[:, None]
            x[a] = xa + d * wa
            x[b] = xb - d * wb

    def _keep(self, x: np.ndarray) -> None:
        """No point gets further from what holds it than the cloth is long: a hanging skirt would need many rounds to find that out."""
        t, to, far = self._tether
        if len(t):
            root = x.take(to, axis=0)
            d = x.take(t, axis=0) - root
            x[t] = root + d * np.minimum(1, far / np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)), 1e-9))[:, None]

    def _finish(self, ends: np.ndarray, targets: np.ndarray, near: np.ndarray) -> None:
        """A few more rounds where a leg pulls the cloth tight, and nothing is left inside a shape."""
        x, ends = self.x, ends[near]
        shape = self._measure(ends, self._size[near])
        last = np.inf
        for k in range(ENDS):
            much = self.stretch()
            if much < .04 or k % 4 == 3 and much > .85 * last:
                break
            if k % 4 == 3:
                last = much
            self._relax(x, soft=False)
            if len(near):
                self._collide(x, ends, shape)
        if not len(near) or not len(self.free):
            return
        for _ in range(3):
            if not self._collide(x, ends, shape):
                return
        bad = self.free[self._depth(x[self.free], self.radius[self.free], ends, shape)[0].max(axis=1) > .05]
        if len(bad):
            many = len(WAYS)
            at, radius, way = np.repeat(x[bad], many, axis=0), np.repeat(self.radius[bad], many), np.tile(WAYS, (len(bad), 1))
            for k in range(24):
                deep = self._depth(at, radius, ends, shape)[0].max(axis=1)
                if (deep.reshape(-1, many).min(axis=1) < .02).all() and k > 3:
                    break
                at += way * (np.maximum(deep, 0) + .05 * (deep > .02))[:, None]
            a, b, _long = self._all
            around = np.array([x[np.r_[b[a == i], a[b == i]]].mean(axis=0) for i in bad.tolist()])
            off = np.linalg.norm(at - np.repeat((x[bad] + 2 * around) / 3, many, axis=0), axis=1) + 1000 * (deep > .1)
            x[bad] = at.reshape(-1, many, 3)[np.arange(len(bad)), off.reshape(-1, many).argmin(axis=1)]


    def _place(self, bones: np.ndarray) -> np.ndarray:
        """The two ends of every shape in the world."""
        if not len(self.bones):
            return np.zeros((0, 2, 3))
        return np.matmul(self._ends, np.asarray(bones, float)[self.bones].transpose(0, 2, 1))[:, :, :3]

    def _near(self, e0: np.ndarray, e1: np.ndarray, points: np.ndarray) -> np.ndarray:
        """The shapes that can touch the cloth during this step."""
        if not len(e0) or not self.count:
            return np.zeros(0, np.intp)
        both = np.concatenate([e0, e1], axis=1)
        r = self._size.max(axis=1)[:, None] + self.radius.max() + 2
        return np.flatnonzero(((both.min(axis=1) - r < points.max(axis=0)) & (both.max(axis=1) + r > points.min(axis=0))).all(axis=1))

    @staticmethod
    def _measure(ends: np.ndarray, size: np.ndarray) -> tuple[np.ndarray, ...]:
        """What stays the same of the shapes while they move: (thickness at the start, how much more at the end, length squared, lean)."""
        ab = ends[:, 1] - ends[:, 0]
        long2, wide = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), size[:, 1] - size[:, 0]
        lean = np.where(long2 > 1e-9, wide / np.sqrt(np.maximum(long2 - wide * wide, 1e-12) * long2), 0)
        return size[:, 0], wide, long2, lean

    @staticmethod
    def _depth(x: np.ndarray, radius: np.ndarray, ends: np.ndarray, shape: tuple[np.ndarray, ...]) -> tuple[np.ndarray, np.ndarray]:
        """(how deep each point is in each shape, where along the shape), both (points, shapes). Exact for capsules with two different ends."""
        thick, wide, long2, lean = shape
        a = ends[:, 0]
        ab = ends[:, 1] - a
        s = x @ ab.T
        s -= np.einsum("ij,ij->i", a, ab)
        s /= long2
        off = x @ a.T
        off *= -2
        off += np.einsum("ij,ij->i", x, x)[:, None]
        off += np.einsum("ij,ij->i", a, a)
        off -= s * s * long2
        np.maximum(off, 0, out=off)
        t = np.sqrt(off)
        t *= lean
        t += s
        np.minimum(np.maximum(t, 0, out=t), 1, out=t)
        s -= t
        s *= s
        s *= long2
        off += s
        deep = t * wide
        deep += thick
        deep += radius[:, None]
        deep -= np.sqrt(off, out=off)
        return deep, t

    def _collide(self, x: np.ndarray, ends: np.ndarray, shape: tuple[np.ndarray, ...], old: np.ndarray | None = None, surface: np.ndarray | None = None,
                 side: tuple[np.ndarray, np.ndarray] | None = None) -> bool:
        """Pushes free points out of the shapes, with `old` once and rubbing along them; False when there was nothing to do."""
        who = self.free
        for turn in range(3):
            deep, t = self._depth(x.take(who, axis=0), self.radius[who], ends, shape)
            on = np.flatnonzero((deep > 1e-3).any(axis=1))
            if not len(on):
                return turn > 0
            k = deep[on].argmax(axis=1)
            who, most, t = who[on], deep[on, k], t[on, k][:, None]
            a = ends[k, 0]
            at = x[who]
            n = at - a - (ends[k, 1] - a) * t
            far = np.sqrt(np.einsum("ij,ij->i", n, n))[:, None]
            n = np.where(far > 1e-6, n / np.maximum(far, 1e-6), [0.0, 0.0, 1.0])
            at = at + n * most[:, None]
            if old is not None:
                if self.friction:
                    slip = at - old[who] - surface[k, 0] * (1 - t) - surface[k, 1] * t
                    slip -= n * np.einsum("ij,ij->i", slip, n)[:, None]
                    at -= slip * np.minimum(1, self.friction * most / np.maximum(np.sqrt(np.einsum("ij,ij->i", slip, slip)), 1e-9))[:, None]
                if side is not None:
                    way = np.einsum("njk,nk->nj", side[1][k], side[0][who, k])
                    lost = np.flatnonzero(np.einsum("ij,ij->i", way, n) < WRONG)
                    if len(lost):
                        at[lost] = x[who[lost]] + way[lost] * THROUGH
                        old[who[lost]] = at[lost] - surface[k[lost], 0]
                x[who] = at
                return True
            x[who] = at
        return True


def carried(v: np.ndarray, joints: np.ndarray, weights: np.ndarray, D: np.ndarray) -> np.ndarray:
    """Where the body carries points that are weighted to its bones. `D`: world matrices times the inverse of those at rest."""
    m = np.einsum("nk,nkij->nij", weights, np.asarray(D, float)[joints][:, :, :3])
    return np.einsum("nij,nj->ni", m[:, :, :3], v) + m[:, :, 3]


def shapes_of(vmdl_text: str, bone_names: list[str]) -> list[dict[str, Any]]:
    """The collision shapes for cloth in a decompiled model. A box becomes up to three capsules beside each other."""
    at = {b.lower(): i for i, b in enumerate(bone_names)}
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'\{([^{}]*\b_class = "ClothShape(Capsule|Sphere|Box)"[^{}]*)\}', vmdl_text):
        text, kind = m[1], m[2]
        name = re.search(r'\bparent_bone = "([^"]*)"', text)
        bone = at.get(name[1].lower()) if name else None
        if bone is None or re.search(r"\binverted_collision = true", text):
            continue

        def numbers(key: str, count: int) -> np.ndarray:
            f = re.search(rf"\b{key} = \[?([^\]\n]*)", text)
            got = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", f[1])] if f else []
            return np.array((got + [0.0] * count)[:count])

        def add(a: np.ndarray, b: np.ndarray, ra: float, rb: float) -> None:
            if max(ra, rb) > 0:
                out.append({"bone": bone, "a": tuple(map(float, a)), "b": tuple(map(float, b)), "ra": float(ra), "rb": float(rb)})

        if kind == "Capsule":
            add(numbers("point0", 3), numbers("point1", 3), numbers("radius0", 1)[0], numbers("radius1", 1)[0])
        elif kind == "Sphere":
            c, r = numbers("center", 3), numbers("radius", 1)[0]
            add(c, c, r, r)
        else:
            half, mid = np.abs(numbers("dimensions", 3)) / 2, numbers("origin", 3)
            p, y, r = np.radians(numbers("angles", 3))
            cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
            turn = np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])
            thin, broad, tall = np.argsort(half)
            count = int(np.clip(round(half[broad] / max(half[thin], 1e-6)), 1, 3))
            r = max(half[thin], half[broad] / count)
            for s in np.linspace(-1, 1, count) * (half[broad] - r) if count > 1 else [0.0]:
                add(*(mid + turn[:, broad] * s + turn[:, tall] * e * max(half[tall] - r, 0) for e in (-1, 1)), r, r)
    return out


def leg_shapes(asset: Any) -> list[dict[str, Any]]:
    """Capsules for hips and legs, measured on the hero's skin: for heroes whose model has none for the legs."""
    skel = asset.skeleton
    at, rest, inv = skel.by_name, np.asarray(skel.rest_w_mat, float), np.asarray(skel.inv_rest_w_mat, float)
    seen, points, main = set(), [], []
    for p in asset.primitives:
        if p.is_default_prop or not getattr(p, "shown", True):
            continue
        used = np.unique(p.indices)
        key = (len(p.v_rest), p.v_rest[used[:50]].tobytes()) if len(used) else None
        if key is None or key in seen:
            continue
        seen.add(key)
        points.append(p.v_rest[used])
        main.append(p.joint_indices[used, p.joint_weights[used].argmax(axis=1)])
    if not points:
        return []
    v, main = np.concatenate(points).astype(float), np.concatenate(main)
    out: list[dict[str, Any]] = []

    def around(bone: str, a: np.ndarray, b: np.ndarray, part: tuple[float, float], usual: float) -> float:
        """How thick the body is there: most of the skin is nearer to the line from a to b."""
        ids = [i for n, i in at.items() if n == bone or n.startswith(f"{bone}_TWIST")]
        q, d = v[np.isin(main, ids)] - a, b - a
        s = q @ d / max(d @ d, 1e-9)
        q = q[(s >= part[0]) & (s <= part[1])]
        if len(q) < 12:
            return usual
        s = q @ d / max(d @ d, 1e-9)
        return float(np.clip(np.percentile(np.linalg.norm(q - s[:, None] * d, axis=1), 88), usual * .5, usual * 1.6))

    def add(bone: str, a: np.ndarray, b: np.ndarray, ra: float, rb: float) -> None:
        i = at[bone]
        la, lb = (tuple((inv[i] @ np.r_[p, 1.0])[:3].tolist()) for p in (a, b))
        out.append({"bone": i, "a": la, "b": lb, "ra": ra, "rb": rb})

    spot = lambda n: rest[at[n], :3, 3]  # noqa: E731
    for s in "LR":
        hip, knee, foot = f"leg_upper_{s}", f"leg_lower_{s}", f"ankle_{s}"
        if hip not in at or knee not in at:
            continue
        a, b = spot(hip), spot(knee)
        long = float(np.linalg.norm(b - a))
        r1 = around(hip, a, b, (.75, 1.0), long * .17)
        add(hip, a, b, around(hip, a, b, (.1, .45), long * .26), r1)
        if foot in at:
            c = spot(foot)
            add(knee, b, c, around(knee, b, c, (.1, .45), r1), around(knee, b, c, (.7, .95), r1 * .7))
    if out and "pelvis" in at and "leg_upper_L" in at and "leg_upper_R" in at:
        a, b = spot("leg_upper_L"), spot("leg_upper_R")
        wide = float(np.linalg.norm(b - a))
        skin = v[main == at["pelvis"]]
        depth = float(np.percentile(skin[:, 0], 90) - np.percentile(skin[:, 0], 10)) / 2 if len(skin) > 30 else wide * .5
        r = float(np.clip(depth, wide * .35, wide * .8))
        up = np.array([0, 0, r * .4])
        add("pelvis", a + (b - a) * .15 + up, b - (b - a) * .15 + up, r, r)
    return out


class Binding:
    """Visible points that hang on a simulated mesh, made by `follow`."""

    def __init__(self, rest: np.ndarray, frames: _Frames, who: np.ndarray, much: np.ndarray, tri: np.ndarray, share: np.ndarray, v: np.ndarray, n: np.ndarray | None) -> None:
        """`who`: the points that hang on it, `much` of them (0 to 1), `tri` and `share`: the triangle of the mesh and the place in it."""
        self.rest, self._frames, self.who = rest, frames, who
        order = np.lexsort(tri.T)
        tri, share, much = tri[order], share[order], much[order]
        self._order, self._much = who[order], None if (much >= 1).all() else much[:, None].astype(np.float32)
        first = np.flatnonzero(np.r_[True, (tri[1:] != tri[:-1]).any(axis=1)]) if len(tri) else np.zeros(0, np.intp)
        self._tri = tri[first]
        self._spans = list(zip(first.tolist(), first.tolist()[1:] + [len(order)]))
        parts = lambda a, one: np.concatenate([np.c_[a * share[:, k:k + 1], share[:, k] * one] for k in range(3)], axis=1).astype(np.float32)  # noqa: E731
        self._from = parts(v[self._order], 1)
        self._from_n = None if n is None else parts(n[self._order], 0)

    def apply(self, sim_v: np.ndarray, skinned_v: np.ndarray, skinned_n: np.ndarray | None = None) -> Any:
        """The visible points, or (points, normals) when `skinned_n` is given: new lists, what comes in stays as it is."""
        out = np.array(skinned_v, np.float32)
        normals = None if skinned_n is None else np.array(skinned_n, np.float32)
        if len(self.who):
            x = np.asarray(sim_v, float)
            turn = self._frames.turns(x)
            move = np.concatenate([turn.transpose(0, 2, 1), (x - np.einsum("nij,nj->ni", turn, self.rest))[:, None]], axis=1)
            corners = move.astype(np.float32)[self._tri].reshape(-1, 12, 3)
            self._blend(out, self._from, corners)
            if normals is not None and self._from_n is not None:
                self._blend(normals, self._from_n, corners, True)
        return out if normals is None else (out, normals)

    def _blend(self, out: np.ndarray, rows: np.ndarray, corners: np.ndarray, normals: bool = False) -> None:
        got = np.empty((len(rows), 3), np.float32)
        for (s, e), m in zip(self._spans, corners):
            np.matmul(rows[s:e], m, out=got[s:e])
        if self._much is not None:
            was = out[self._order]
            got = was + (got - was) * self._much
        if normals:
            got /= np.maximum(np.sqrt(np.einsum("ij,ij->i", got, got)), 1e-8)[:, None]
        out[self._order] = got


def follow(proxy_rest: np.ndarray, proxy_faces: np.ndarray, v_rest: np.ndarray, enable: Any = 1.0, n_rest: np.ndarray | None = None) -> Binding:
    """Hangs the visible points on the nearest place of the simulated mesh, all of them in the shape they have at rest."""
    p, v = np.asarray(proxy_rest, float), np.asarray(v_rest, float).reshape(-1, 3)
    f = np.asarray(proxy_faces, np.intp)
    f = f.reshape(len(f), -1)
    tri = f[:, :3]
    if f.shape[1] == 4:
        quad = f[f[:, 3] >= 0]
        tri = np.concatenate([tri, quad[:, [0, 2, 3]]])
    c = p[tri]
    tri = tri[np.linalg.norm(_cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1) > 1e-9]
    much = np.clip(np.nan_to_num(np.broadcast_to(np.asarray(enable, float), len(v))), 0, 1)
    who = np.flatnonzero(much > .001) if len(tri) else np.zeros(0, np.intp)
    best, share = np.zeros(len(who), np.intp), np.zeros((len(who), 3))
    if len(who):
        c = p[tri]
        mid = c.mean(axis=1)
        size = np.linalg.norm(c - mid[:, None], axis=2).max(axis=1)
        few = min(14, len(tri))
        for s in range(0, len(who), 2000):
            q = v[who[s:s + 2000]]
            d = np.sqrt(np.maximum((q * q).sum(axis=1)[:, None] - 2 * (q @ mid.T) + (mid * mid).sum(axis=1), 0)) - size
            some = np.argpartition(d, few - 1, axis=1)[:, :few]
            b = _nearest(np.repeat(q, few, axis=0), c[some.ravel()])
            off = (np.einsum("nk,nkj->nj", b, c[some.ravel()]) - np.repeat(q, few, axis=0)).reshape(-1, few, 3)
            k = np.einsum("nkj,nkj->nk", off, off).argmin(axis=1)
            row = np.arange(len(q))
            best[s:s + 2000], share[s:s + 2000] = some[row, k], b.reshape(-1, few, 3)[row, k]
    return Binding(p, _Frames(p, f), who, much[who], tri[best] if len(tri) else np.zeros((0, 3), np.intp), share, v, None if n_rest is None else np.asarray(n_rest, float))


def _nearest(q: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Shares of the three corners at the place of each triangle that is nearest to its point."""
    a, ab, ac = c[:, 0], c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
    dot = lambda x, y: np.einsum("ij,ij->i", x, y)  # noqa: E731
    aa, bb, mix = dot(ab, ab), dot(ac, ac), dot(ab, ac)
    pa, pc = dot(q - a, ab), dot(q - a, ac)
    det = np.maximum(aa * bb - mix * mix, 1e-18)
    s, t = (bb * pa - mix * pc) / det, (aa * pc - mix * pa) / det
    out = np.stack([1 - s - t, s, t], axis=1)
    miss = np.flatnonzero((out < 0).any(axis=1))
    if len(miss):
        q, c = q[miss], c[miss]
        least = np.full(len(miss), np.inf)
        for i, j in ((0, 1), (1, 2), (2, 0)):
            e = c[:, j] - c[:, i]
            s = np.clip(dot(q - c[:, i], e) / np.maximum(dot(e, e), 1e-18), 0, 1)
            off = c[:, i] + e * s[:, None] - q
            d = dot(off, off)
            on = np.flatnonzero(d < least)
            least[on] = d[on]
            new = np.zeros((len(on), 3))
            new[:, i], new[:, j] = 1 - s[on], s[on]
            out[miss[on]] = new
    return out
