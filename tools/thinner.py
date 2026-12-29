"""Fewer points for a mesh: for formats that can't hold all of them, and for imports that would make the game slow."""

from __future__ import annotations

from typing import Any

import numpy as np

VERSION = 1


def weld(v: np.ndarray, n: np.ndarray, uv: np.ndarray, group: np.ndarray, angle: float = 40.0) -> tuple[np.ndarray, np.ndarray]:
    """(for each point the one that takes its place, the normals): points at the same place of the shape and the texture become one when they face nearly the same way."""
    a = np.column_stack([np.round(v, 3), np.round(uv, 4), group])
    _u, first, back = np.unique(a, axis=0, return_index=True, return_inverse=True)
    back = back.reshape(-1)
    mean = np.zeros((len(first), 3))
    np.add.at(mean, back, n)
    mean /= np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9)
    near = (mean[back] * n).sum(1) > np.cos(np.radians(angle / 2))
    whole = np.ones(len(first), bool)
    np.logical_and.at(whole, back, near)
    to = np.where(whole[back], first[back], np.arange(len(v)))
    out = n.astype(float).copy()
    out[first[whole]] = mean[whole]
    return to, out


def spots(v: np.ndarray, n: np.ndarray, own: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Which points `thin` keeps together. Those at one place are, but not the two sides of a double wall, which would hold each other fast, and"""
    place = np.unique(np.round(v, 3), axis=0, return_index=True, return_inverse=True)
    at, side = place[2].reshape(-1).astype(np.int64), np.zeros(len(v), np.int64)
    side[(n * n[place[1]][at]).sum(1) < -0.2] = 1
    lab = np.unique((at * 2 + side) * (int(own.max()) + 1) + own, return_inverse=True)[1].reshape(-1).astype(np.int64)
    a, b = _edges(tri).T
    a, b = np.where(at[a] < at[b], a, b), np.where(at[a] < at[b], b, a)
    a, b = a[at[a] != at[b]], b[at[a] != at[b]]
    where = at[a] * len(v) + at[b]
    for way in (where * 4 + side[a] * 2 + side[b], where):
        _u, back, count = np.unique(lab[a] * len(v) + lab[b], return_inverse=True, return_counts=True)
        one = np.nonzero(count[back.reshape(-1)] == 1)[0]
        one = one[np.argsort(way[one], kind="stable")]
        meet = np.nonzero(way[one][1:] == way[one][:-1])[0]
        i, j = one[meet], one[meet + 1]
        x, y = np.concatenate([lab[a[i]], lab[b[i]]]), np.concatenate([lab[a[j]], lab[b[j]]])
        to = np.arange(int(lab.max()) + 1)
        while len(x) and (to[x] != to[y]).any():
            low = np.minimum(to[x], to[y])
            np.minimum.at(to, x, low)
            np.minimum.at(to, y, low)
            to = to[to]
        lab = to[lab]
    return np.unique(lab, return_inverse=True)[1].reshape(-1)


def _cross(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    return np.cross(b - a, c - a)


def thin(v: np.ndarray, tri: np.ndarray, spot: np.ndarray, target: int, hangs: np.ndarray | None = None, rounds: int = 80, stop: Any = None) -> tuple[np.ndarray, np.ndarray]:
    """(the triangles that are left when only about `target` points are used, which of `tri` they were). `spot`: which points are at the same place;"""
    tri, N, S = tri.astype(np.int64), len(v), int(spot.max()) + 1
    at = np.zeros((S, 3))
    at[spot] = v / max(np.ptp(v, axis=0).max(), 1e-9)
    bone = np.zeros(S, int)
    if hangs is not None:
        bone[spot] = hangs
    left = np.nonzero(_real(spot[tri]))[0]
    tri = tri[left]
    P = spot[tri]
    c = _cross(at[P[:, 0]], at[P[:, 1]], at[P[:, 2]])
    area = np.linalg.norm(c, axis=1)
    f = c / np.maximum(area, 1e-20)[:, None]
    Q = np.zeros((S, 4, 4))

    def flat(normal: np.ndarray, on: np.ndarray, weight: np.ndarray, *who: np.ndarray) -> None:
        plane = np.column_stack([normal, -(normal * on).sum(1)])
        for i in _some(len(plane)):
            K = (plane[i][:, :, None] * plane[i][:, None, :]) * weight[i][:, None, None]
            for x in who:
                np.add.at(Q, x[i], K)

    flat(f, at[P[:, 0]], area, *P.T)

    a, b, side = _edges(P), _edges(tri), np.tile(f, (3, 1))
    for key, strong in ((np.sort(a, 1) @ np.array([S, 1]), 2.0), (np.sort(b, 1) @ np.array([N, 1]), 0.3)):
        _u, back, count = np.unique(key, return_inverse=True, return_counts=True)
        one = count[back.reshape(-1)] == 1
        run = at[a[one, 1]] - at[a[one, 0]]
        wall = np.cross(run, side[one])
        size = np.linalg.norm(wall, axis=1)
        flat(wall / np.maximum(size, 1e-20)[:, None], at[a[one, 0]], strong * size ** 2, a[one, 0], a[one, 1])
    h = np.column_stack([at, np.ones(S)])
    before, share = 0, 0.35
    for turn in range(rounds):
        used = np.nonzero(np.bincount(tri.reshape(-1), minlength=N))[0]
        over = len(used) - target
        if over <= 0 or len(used) == before or stop is not None and stop.is_set():
            break
        before = len(used)
        P = spot[tri]
        e, d = _edges(P), _edges(tri)
        uniq, count = _count(np.sort(e, 1) @ np.array([S, 1]))
        ends = np.column_stack([uniq // S, uniq % S])
        rim = np.zeros(S, bool)
        rim[ends[count == 1].reshape(-1)] = True
        odd = np.zeros(S, bool)
        odd[ends[count > 2].reshape(-1)] = True

        pair = _count(np.concatenate([d @ np.array([N, 1]), d @ np.array([1, N])]))[0]
        come, goes = pair // N, pair % N
        way = spot[come] * S + spot[goes]
        by = np.argsort(way, kind="stable")
        come, goes, way = come[by], goes[by], way[by]
        next_ = np.concatenate([[True], way[1:] != way[:-1]])
        first = np.nonzero(next_)[0]
        ways, many = way[first], np.diff(np.append(first, len(way)))
        next_[1:] |= come[1:] != come[:-1]
        kinds = np.add.reduceat(next_.astype(int), first)
        points = np.bincount(spot[used], minlength=S)
        u, w = ways // S, ways % S
        near = count[np.searchsorted(uniq, np.minimum(u, w) * S + np.maximum(u, w))]
        ok = (many == kinds) & (kinds == points[u]) & ~odd[u] & (~rim[u] | (near == 1))
        u, w, first, many, near = u[ok], w[ok], first[ok], many[ok], near[ok]
        if not len(u):
            break
        long = ((at[u] - at[w]) ** 2).sum(1)
        cost = np.concatenate([np.einsum("ni,nij,nj->n", h[w[i]], Q[u[i]] + Q[w[i]], h[w[i]]) for i in _some(len(u))]) + 1e-7 * long + (bone[u] != bone[w]) * 1e-6 * long ** 0.5
        order = np.lexsort((cost, u))
        nth = np.arange(len(order)) - np.searchsorted(u[order], u[order])
        order = order[nth < 3]
        some = max(min(8 * over, int(share * len(order))), 8000)
        more = some < len(order) and share < 1
        order = order[np.argsort(cost[order], kind="stable")][:some]
        u, w, first, many, near = u[order], w[order], first[order], many[order], near[order]

        corner = P.reshape(-1)
        by = np.argsort(corner, kind="stable")
        start, end = np.searchsorted(corner[by], u), np.searchsorted(corner[by], u, side="right")
        n = end - start
        who = np.repeat(np.arange(len(u)), n)
        T = P[by[np.repeat(start, n) + np.arange(len(who)) - np.repeat(np.cumsum(n) - n, n)] // 3]
        U, W = u[who], w[who]
        shared = (T == W[:, None]).any(1)
        new = np.where(T == U[:, None], W[:, None], T)
        good = np.bincount(who, ~shared & np.concatenate([_turns(at, T[i], new[i]) for i in _some(len(T))]), len(u)) == 0
        go = good[who]
        who, T, U = who[go], T[go], U[go]

        ring = np.where(T[:, [0]] == U[:, None], T[:, [1, 2]], np.where(T[:, [1]] == U[:, None], T[:, [0, 2]], T[:, [0, 1]]))
        rk = _count(np.concatenate([who * S + ring[:, 0], who * S + ring[:, 1]]))[0]
        k, r = rk // S, rk % S
        edge = np.minimum(r, w[k]) * S + np.maximum(r, w[k])
        touch = (r != w[k]) & (uniq[np.minimum(np.searchsorted(uniq, edge), len(uniq) - 1)] == edge)
        good &= np.bincount(k, touch, len(u)) == near
        ids = np.nonzero(good)[0]
        if more and len(ids) < 0.02 * over:
            before, share = 0, min(1.0, 2 * share)
        if not len(ids):
            if more:
                continue
            break
        _x, best = np.unique(u[ids], return_index=True)
        ids = np.sort(ids[best])
        rank = np.full(S, 4.0 * S)
        rank[u[ids]] = np.argsort(np.argsort((ids.astype(np.int64) * 2654435761 + turn * 40503) % 2 ** 32, kind="stable"), kind="stable")
        low = rank.copy()
        np.minimum.at(low, ends[:, 0], rank[ends[:, 1]])
        np.minimum.at(low, ends[:, 1], rank[ends[:, 0]])
        ids = ids[rank[u[ids]] <= low[u[ids]]]
        ids = ids[np.cumsum(many[ids]) <= max(over, many[ids[0]])]
        to = np.arange(N)
        go = np.repeat(first[ids], many[ids]) + np.arange(many[ids].sum()) - np.repeat(np.cumsum(many[ids]) - many[ids], many[ids])
        to[come[go]] = goes[go]
        np.add.at(Q, w[ids], Q[u[ids]])
        tri = to[tri]
        whole = _real(spot[tri])
        tri, left = tri[whole], left[whole]
    return tri, left


def _turns(at: np.ndarray, was: np.ndarray, now: np.ndarray) -> np.ndarray:
    """Triangles that would face another way, or be nothing but a line."""
    x, y = _cross(*(at[was[:, i]] for i in range(3))), _cross(*(at[now[:, i]] for i in range(3)))
    lx, ly = np.linalg.norm(x, axis=1), np.linalg.norm(y, axis=1)
    return ((x * y).sum(1) < 0.5 * lx * ly) | (ly < 1e-4 * lx)


def _some(n: int) -> list[slice]:
    """A few at a time: a 4 x 4 matrix for each of millions would fill the memory."""
    return [slice(i, i + (1 << 17)) for i in range(0, n, 1 << 17)]


def _count(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The different numbers in order and how often each is there, as np.unique gives them, only much faster for millions."""
    x = np.sort(x)
    at = np.nonzero(np.concatenate([[True], x[1:] != x[:-1]]) if len(x) else x)[0]
    return x[at], np.diff(np.append(at, len(x)))


def _real(P: np.ndarray) -> np.ndarray:
    return (P[:, 0] != P[:, 1]) & (P[:, 1] != P[:, 2]) & (P[:, 0] != P[:, 2])


def _edges(t: np.ndarray) -> np.ndarray:
    return np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
