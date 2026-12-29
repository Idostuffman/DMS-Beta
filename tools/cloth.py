"""The proxy maker: a light, one-sided net for any piece of clothing, for the game's cloth simulation."""

from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

MOST = 500
FEWEST = 40
SPACING = 2.0
_CELLS = 1_300_000
_BAND = 0.35
_TIGHT = 0.02


@dataclass
class Proxy:
    v: np.ndarray
    faces: np.ndarray
    hold: np.ndarray
    depth: np.ndarray
    part: np.ndarray
    n: np.ndarray

    def triangles(self) -> np.ndarray:
        """The faces with every quad cut in two."""
        f = self.faces
        return np.concatenate([f[:, :3], f[f[:, 3] >= 0][:, [0, 2, 3]]])


def make(v: np.ndarray, tri: np.ndarray, body: np.ndarray | None = None, held: str = "top", share: float = 0.12, points: int = 250) -> Proxy:
    """The proxy of a piece of clothing. `held`: "top" holds the highest `share` of each piece, "body" holds each piece where it is sewn to or nearest to `body`,"""
    if held not in ("top", "body"):
        raise ValueError(f"Unknown way to hold cloth: {held}")
    v, tri = _clean(v, tri)
    body = np.zeros((0, 3)) if body is None else np.asarray(body, np.float64).reshape(-1, 3)
    body = body[np.isfinite(body).all(1)]
    if held == "body" and not len(body):
        raise ValueError("There is no body to hold this clothing. Choose to hold it at the top instead.")
    points = int(np.clip(points, FEWEST, MOST))
    area = float(_area(v, tri).sum())
    cell = np.sqrt(area / 1.5 / 0.87 / np.clip(area / 1.5 / 0.87 / SPACING ** 2, FEWEST, points)) / 4.5
    cell = min(cell, 1.0)
    found: list[tuple[int, np.ndarray, np.ndarray, np.ndarray]] = []
    for k in (1.0, 1.12, 0.9, 1.25, 0.82, 0.6, 0.36):
        if k < 0.8 and found:
            break
        pos, faces, spread = _skin(v, tri, body, k * cell)
        if len(faces):
            found.append((_tunnels(pos, faces), pos, faces, spread))
            if not found[-1][0]:
                break
    if not found:
        raise ValueError("This part has no surface that could move like cloth. Choose a skirt, a cape, hair or another part that hangs down.")
    _t, pos, faces, spread = min(found, key=lambda x: x[0])
    size = float(_area(pos, faces).sum())
    goal = int(np.clip(size / 0.87 / SPACING ** 2, FEWEST, points))
    pos, faces = _drop_crumbs(pos, faces, goal)
    gap = np.sqrt(size / 0.87 / goal)
    p, t = _thin(pos, faces, goal, gap)
    p, t = _settle(p, t, v, tri, spread, gap)
    p, t = _thin(p, _flip(p, t), 3, gap, 0.35 * gap)
    t = _flip(p, t)
    for _ in range(4):
        side = np.linalg.norm(p[t] - np.roll(p[t], 1, axis=1), axis=2)
        flat = (_area(p, t) < 2e-3 * np.median(side) ** 2) | (side.min(1) < 0.12 * np.median(side))
        if not flat.any() or flat.all():
            break
        p, t = _split_pinched(p, t[~flat])
    if len(p) > MOST:
        raise ValueError("This part is made of too many small pieces to move like cloth. Choose fewer pieces at once.")
    part = _groups(len(p), t[:, 0], t[:, 1], t[:, 2])
    grip = _hold(p, t, part, v, tri, body, held, float(np.clip(share, 0.01, 0.9)), gap)
    if grip.mean() > 0.9:
        raise ValueError("It lies flat, so nothing of it hangs down." + (" Under \"Held at\", choose the place where it touches the body." if held == "top" else ""))
    return Proxy(p, _quads(p, t), grip.astype(np.float64), _depth(p, t, part, grip), part, _normals(p, t))


def hold_of(proxy: Proxy, v: np.ndarray) -> np.ndarray:
    """How freely each visible point moves (the compiler's `cloth_enable`): 0 at the held seam, 1 where the cloth is free. Read off at the nearest place of the proxy,"""
    v = np.asarray(v, np.float64).reshape(-1, 3)
    tri = proxy.triangles()
    face, bary = _nearest(v, proxy.v, tri)
    free = 1 - (proxy.hold[tri[face]] * bary).sum(1)
    x = np.clip((free - 0.1) / 0.8, 0, 1)
    return x * x * (3 - 2 * x)


def _area(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    return np.linalg.norm(np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]), axis=1) / 2


def _unit(a: np.ndarray) -> np.ndarray:
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def _sum(n: int, at: np.ndarray, a: np.ndarray) -> np.ndarray:
    return np.stack([np.bincount(at, a[:, k], n) for k in range(a.shape[1])], 1)


def _normals(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    c = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    return _unit(_sum(len(v), tri.T.reshape(-1), np.tile(c, (3, 1))))


def _groups(n: int, *linked: np.ndarray) -> np.ndarray:
    """Numbers 0.. of the connected pieces; the n-th entries of all lists are linked with each other."""
    lab = np.arange(n)
    a, b = np.concatenate(linked[:-1]), np.concatenate(linked[1:])
    while True:
        low = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, lab[a], low)
        np.minimum.at(new, lab[b], low)
        while (new[new] != new).any():
            new = new[new]
        new = new[lab]
        if (new == lab).all():
            return np.unique(lab, return_inverse=True)[1].reshape(-1)
        lab = new


def _edges(tri: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(edges (e, 2), how many triangles each has, the edge of each side of each triangle, sides 01 12 20 one after another, those sides as they run)."""
    side = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    lo, hi = side.min(1).astype(np.int64), side.max(1)
    key, back, count = np.unique(lo * n + hi, return_inverse=True, return_counts=True)
    return np.stack([key // n, key % n], 1), count, back.reshape(-1), side


def _clean(v: np.ndarray, tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    v, tri = np.asarray(v, np.float64).reshape(-1, 3), np.asarray(tri).reshape(-1, 3).astype(np.int64)
    tri = tri[((tri >= 0) & (tri < len(v))).all(1)]
    tri = tri[np.isfinite(v[tri]).all((1, 2))]
    if len(tri):
        tri = tri[_area(v, tri) > 1e-7]
    if not len(tri) or _area(v, tri).sum() < 0.5:
        raise ValueError("This part is too small or empty, so it cannot move like cloth.")
    used, back = np.unique(tri, return_inverse=True)
    return v[used], back.reshape(-1, 3)


def _samples(v: np.ndarray, tri: np.ndarray, step: float) -> np.ndarray:
    """Points all over the triangles, no two neighbours further apart than `step`."""
    c = v[tri]
    long = np.linalg.norm(c - np.roll(c, 1, axis=1), axis=2).max(1)
    many = np.clip(np.ceil(long / step), 1, 400).astype(int)
    out = [c.mean(1)]
    for m in np.unique(many):
        i, j = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing="ij")
        k = i + j <= m
        b = np.stack([i[k], j[k], m - i[k] - j[k]], 1) / m
        out.append(np.einsum("sk,tkx->tsx", b, c[many == m]).reshape(-1, 3))
    return np.concatenate(out)


def _nearest(q: np.ndarray, v: np.ndarray, tri: np.ndarray, near: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """(triangle, weights of its corners) of the place on a coarse mesh nearest to each point. Looked for around the nearest corners and middles."""
    mid = v[tri].mean(1)
    star = defaultdict(set)
    for f, t in enumerate(tri.tolist()):
        for c in t:
            star[c].add(f)
    wide = max(map(len, star.values()))
    ring = np.zeros((len(v), wide), int)
    for c, fs in star.items():
        ring[c] = (list(fs) * wide)[:wide]
    face, bary = np.zeros(len(q), int), np.zeros((len(q), 3))
    near_v, near_f = min(near, len(v)), min(near, len(tri))
    lone = np.setdiff1d(np.arange(len(v)), tri)
    for s in range(0, len(q), 4000):
        p = q[s:s + 4000]
        dv = (p ** 2).sum(1)[:, None] - 2 * p @ v.T + (v ** 2).sum(1)
        dv[:, lone] = np.inf
        df = (p ** 2).sum(1)[:, None] - 2 * p @ mid.T + (mid ** 2).sum(1)
        cand = np.concatenate([ring[np.argpartition(dv, near_v - 1, 1)[:, :near_v]].reshape(len(p), -1), np.argpartition(df, near_f - 1, 1)[:, :near_f]], 1)
        b, d = _closest(np.broadcast_to(p[:, None], (*cand.shape, 3)), *(v[tri[cand, k]] for k in range(3)))
        best = d.argmin(1)
        row = np.arange(len(p))
        face[s:s + 4000], bary[s:s + 4000] = cand[row, best], b[row, best]
    return face, bary


def _closest(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(weights of a, b, c, squared distance) of the place of each triangle nearest to its point."""
    dot = lambda x, y: (x * y).sum(-1)  # noqa: E731
    ab, ac, ap = b - a, c - a, p - a
    d00, d01, d11, d20, d21 = dot(ab, ab), dot(ab, ac), dot(ac, ac), dot(ap, ab), dot(ap, ac)
    den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
    y, z = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    w = np.stack([1 - y - z, y, z], -1)
    out = (w < 0).any(-1)
    best = np.where(out, np.inf, dot(ap - y[..., None] * ab - z[..., None] * ac, ap - y[..., None] * ab - z[..., None] * ac))
    zero = np.zeros_like(y)
    for o, e, put in ((ap, ab, lambda t: (1 - t, t, zero)), (ap, ac, lambda t: (1 - t, zero, t)), (p - b, c - b, lambda t: (zero, 1 - t, t))):
        t = np.clip(dot(o, e) / np.maximum(dot(e, e), 1e-18), 0, 1)
        d = dot(o - t[..., None] * e, o - t[..., None] * e)
        better = d < best
        w = np.where(better[..., None], np.stack(put(t), -1), w)
        best = np.where(better, d, best)
    return w, best


def _skin(v: np.ndarray, tri: np.ndarray, body: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points, triangles, points spread over the clothing): one fine, clean layer on the outer side of the clothing."""
    lo, hi = v[tri].min((0, 1)), v[tri].max((0, 1))
    while np.prod(np.ceil((hi - lo) / cell) + 7) > _CELLS:
        cell *= 1.1
    lo = lo - 3.37 * cell
    dims = tuple(np.ceil((hi - lo) / cell).astype(int) + 4)
    spread = _samples(v, tri, 0.7 * cell)
    at = np.ravel_multi_index(np.floor((spread - lo) / cell).astype(int).T, dims)
    full, back, count = np.unique(at, return_inverse=True, return_counts=True)
    middle = _sum(len(full), back.reshape(-1), spread) / count[:, None]
    who = np.full(dims, -1, np.int32)
    who.reshape(-1)[full] = np.arange(len(full))
    solid = who >= 0

    behind = _outward_by_block(middle, lo, cell, spread, body)
    for t in np.arange(0.7 * cell, max(2.5, 3 * cell), 0.7 * cell):
        c = np.clip(np.floor((middle - behind * t - lo) / cell).astype(int), 2, np.array(dims) - 3)
        solid[c[:, 0], c[:, 1], c[:, 2]] = True
    solid = _no_diagonals(solid)
    corner, quad = _faces_of(solid)
    if not len(quad):
        return np.zeros((0, 3)), np.zeros((0, 3), int), spread
    grid = np.stack(np.unravel_index(corner, tuple(d + 1 for d in dims)), 1)
    spot = lo + grid * cell

    best, laid = np.full(len(grid), np.inf), spot.copy()
    for off in np.stack(np.meshgrid(*[np.arange(-2, 2)] * 3, indexing="ij"), -1).reshape(-1, 3):
        c = np.clip(grid + off, 0, np.array(dims) - 1)
        w = who[c[:, 0], c[:, 1], c[:, 2]]
        d = np.where(w >= 0, ((middle[w] - spot) ** 2).sum(1), np.inf)
        k = d < best
        best[k], laid[k] = d[k], middle[w[k]]
    tris = np.concatenate([quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]])
    link = np.unique(np.sort(np.concatenate([quad[:, [0, 1]], quad[:, [1, 2]], quad[:, [2, 3]], quad[:, [3, 0]]]), 1), axis=0)
    n = len(spot)
    a, b = np.concatenate([link[:, 0], link[:, 1]]), np.concatenate([link[:, 1], link[:, 0]])
    ways = np.maximum(np.bincount(a, minlength=n), 1)[:, None]
    even = spot
    for _ in range(3):
        even = (even + _sum(n, a, even[b]) / ways) / 2
    nor = _normals(even, tris)
    out = _outward_by_block(spot, lo, cell, spread, body)
    pull = (nor * out).sum(1)
    back = ((spot - laid) * out).sum(1) < -0.8 * cell
    back |= best > (2.2 * cell) ** 2
    for t in np.arange(0.8 * cell, 4 * cell, 0.7 * cell):
        c = np.clip(np.floor((spot - out * t - lo) / cell).astype(int), 0, np.array(dims) - 1)
        back &= who[c[:, 0], c[:, 1], c[:, 2]] < 0
    pull[_covered(spot, out, solid, lo, cell) | back] = -1.0
    own = np.where(back, 0.4, 0.03)

    stiff = np.exp(-8 * (1 - (nor[a] * nor[b]).sum(1)))
    total = np.bincount(a, stiff, n) + own
    side = pull
    for _ in range(90):
        side = (np.bincount(a, stiff * side[b], n) + own * pull) / total
    keep = side[quad].mean(1) > 0
    keep = _no_islands(quad, keep, n)
    quad = quad[keep]
    if not len(quad):
        return np.zeros((0, 3)), np.zeros((0, 3), int), spread
    turn = (quad[:, 0] % 2) > 0
    tris = np.concatenate([quad[~turn][:, [0, 1, 2]], quad[~turn][:, [0, 2, 3]], quad[turn][:, [0, 1, 3]], quad[turn][:, [1, 2, 3]]])
    laid, tris = _split_pinched(laid, tris)
    laid, tris = _fill_holes(laid, tris, cell)
    return _unfold(_smooth(laid, tris, 12), tris), tris, spread


def _no_diagonals(solid: np.ndarray) -> np.ndarray:
    """Fills cells until no two of them touch only along an edge, so the skin around them never has an edge with four faces."""
    for _ in range(40):
        before = np.count_nonzero(solid)
        for x, y in ((0, 1), (0, 2), (1, 2)):
            s = np.moveaxis(solid, (x, y), (0, 1))
            a, b, c, d = s[:-1, :-1], s[1:, :-1], s[:-1, 1:], s[1:, 1:]
            hit = a & d & ~b & ~c
            b |= hit
            hit = b & c & ~a & ~d
            a |= hit
        if np.count_nonzero(solid) == before:
            break
    return solid


def _faces_of(solid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(numbers of the grid corners in use, quads between them) of the skin of the filled cells, seen from outside."""
    size = tuple(d + 1 for d in solid.shape)
    quads = []
    for ax in range(3):
        s = np.moveaxis(solid, ax, 0)
        for flip in (False, True):
            here = np.argwhere(s[:-1] & ~s[1:] if not flip else s[1:] & ~s[:-1])
            ring = []
            for du, dw in ((0, 0), (1, 0), (1, 1), (0, 1)):
                g = np.insert(here[:, 1:] + [du, dw], ax, here[:, 0] + 1, axis=1)
                ring.append(np.ravel_multi_index(g.T, size))
            q = np.stack(ring, 1)
            quads.append(q[:, ::-1] if flip != (ax == 1) else q)
    q = np.concatenate(quads)
    corner, back = np.unique(q, return_inverse=True)
    return corner, back.reshape(-1, 4)


def _outward(spot: np.ndarray, spread: np.ndarray, body: np.ndarray) -> np.ndarray:
    """For each place the direction away from the body, or from the middle of the clothing when no body is known."""
    some = spread[::max(1, len(spread) // 5000)]
    x, y = some[:, 0], some[:, 1]
    sol = np.linalg.lstsq(np.stack([x, y, np.ones(len(x))], 1), x * x + y * y, rcond=None)[0]
    mid = sol[:2] / 2
    wide = np.sqrt(max(sol[2] + mid @ mid, 1e-6))
    span = np.ptp(some, axis=0)
    thin = np.linalg.eigvalsh(np.cov(some[:, :2].T))
    if wide > 1.5 * max(span[:2].max(), 1.0) + 2 or thin[0] < 0.002 * thin[1]:
        mid = np.zeros(2)
    elif np.hypot(x, y).min() > 1.5:
        turn = np.sort(np.arctan2(y - mid[1], x - mid[0]))
        if np.diff(turn, append=turn[0] + 2 * np.pi).max() > np.radians(210) or np.percentile(np.hypot(x - mid[0], y - mid[1]), 1) < 0.35 * wide:
            mid = np.zeros(2)
    top, low = some[:, 2].max() - min(0.5 * wide, 0.5 * span[2]), some[:, 2].min()
    line = np.column_stack([np.tile(mid, (12, 1)), np.linspace(low, top, 12)])

    def away(points: np.ndarray, power: float) -> np.ndarray:
        got = np.zeros_like(spot)
        for s in range(0, len(spot), 4000):
            d = spot[s:s + 4000, None] - points
            got[s:s + 4000] = (d / np.maximum((d ** 2).sum(2), 0.25)[..., None] ** power).sum(1)
        return _unit(got)

    out = away(line, 2.5)
    if len(body):
        near = body[((body > some.min(0) - 12) & (body < some.max(0) + 12)).all(1)]
        if len(near):
            _u, first = np.unique(np.floor(near / 2.5).astype(int), axis=0, return_index=True)
            out = 0.6 * out + away(near[first[::1 + len(first) // 700]], 1.5)
    return _unit(out + [0.0, 0.03, 0.08])


def _outward_by_block(spot: np.ndarray, lo: np.ndarray, cell: float, spread: np.ndarray, body: np.ndarray) -> np.ndarray:
    """`_outward`, worked out once for each block of 3 x 3 x 3 cells."""
    _b, first, count = np.unique(np.floor((spot - lo) / (3 * cell)).astype(np.int64) @ np.array([1, 1 << 20, 1 << 40]), return_inverse=True, return_counts=True)
    first = first.reshape(-1)
    return _outward(_sum(len(count), first, spot) / count[:, None], spread, body)[first]


def _covered(spot: np.ndarray, out: np.ndarray, solid: np.ndarray, lo: np.ndarray, cell: float) -> np.ndarray:
    """Which places of the skin have another layer of the clothing in front of them."""
    left, hit = np.zeros(len(spot), bool), np.zeros(len(spot), bool)
    top = np.array(solid.shape) - 1
    for t in np.arange(0.6 * cell, max(3.5, 5 * cell), 0.7 * cell):
        c = np.floor((spot + out * t - lo) / cell).astype(int)
        inside = ((c >= 0) & (c <= top)).all(1)
        c = np.clip(c, 0, top)
        s = solid[c[:, 0], c[:, 1], c[:, 2]] & inside
        hit |= s & left
        left |= ~s
    return hit


def _no_islands(quad: np.ndarray, keep: np.ndarray, n: int) -> np.ndarray:
    """Tiny spots that ended up on the other side than all around them change over."""
    keep = keep.copy()
    for kind, most in ((False, 8), (True, 60)):
        mine = np.flatnonzero(keep == kind)
        if len(mine) and len(mine) < len(keep):
            lab = _groups(n, *quad[mine].T)[quad[mine, 0]]
            keep[mine[np.bincount(lab)[lab] < min(most, 0.01 * len(keep))]] = not kind
    return keep


def _split_pinched(v: np.ndarray, tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sheets that touch in one point only get a point each. Edges with more than two triangles are opened by leaving triangles out."""
    _e, count, back, _s = _edges(tri, len(v))
    bad = count[back].reshape(3, -1).max(0) > 2
    tri = tri[~bad]
    many = len(tri)
    _e, count, back, side = _edges(tri, len(v))
    order = np.argsort(back, kind="stable")
    first = np.concatenate([[0], np.cumsum(count)[:-1]])[count == 2]
    s, r = order[first], order[first + 1]
    after = lambda x: (x + many) % (3 * many)  # noqa: E731  a side starts at one corner of its triangle and ends at the next
    same = side[s, 0] == side[r, 0]
    fan = _groups(3 * many, np.concatenate([s, after(s)]), np.concatenate([np.where(same, r, after(r)), np.where(same, after(r), r)]))
    _f, one = np.unique(fan, return_index=True)
    return v[tri.T.reshape(-1)[one]], fan.reshape(3, -1).T


def _fill_holes(v: np.ndarray, tri: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """Closes small holes and narrow cracks, as they appear where layers cross. The longest border of a piece stays."""
    _e, count, back, side = _edges(tri, len(v))
    rim = side[count[back] == 1]
    if not len(rim):
        return v, tri
    lab = _groups(len(v), *rim.T)[rim[:, 0]]
    piece = _groups(len(v), *tri.T)
    long = np.bincount(lab, np.linalg.norm(v[rim[:, 0]] - v[rim[:, 1]], axis=1))
    longest = np.zeros(piece.max() + 1)
    np.maximum.at(longest, piece[rim[:, 0]], long[lab])
    mid = _sum(len(long), lab, v[rim[:, 0]]) / np.maximum(np.bincount(lab), 1)[:, None]
    open_ = np.linalg.norm(_sum(len(long), lab, np.cross(v[rim[:, 0]] - mid[lab], v[rim[:, 1]] - mid[lab])), axis=1)
    fill = (long[lab] <= 14 * cell) | ((long[lab] <= 80 * cell) & (open_[lab] < 2.5 * cell * long[lab]))
    fill &= (long[lab] < 0.5 * longest[piece[rim[:, 0]]])
    if not fill.any():
        return v, tri
    ids, spot = np.unique(lab[fill], return_inverse=True)
    spot, a = spot.reshape(-1), rim[fill]
    return np.concatenate([v, mid[ids]]), np.concatenate([tri, np.stack([a[:, 1], a[:, 0], len(v) + spot], 1)])


def _rim(tri: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(all edges, which of them are at a border, which points are at a border)."""
    edge, count, _b, _s = _edges(tri, n)
    on = np.zeros(n, bool)
    on[edge[count == 1]] = True
    return edge, count == 1, on


def _unfold(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Pulls places tight where the sheet doubles back on itself, as between the folds of a pleat."""
    a, b = np.concatenate([tri, tri[:, ::-1]]).reshape(-1), np.concatenate([np.roll(tri, 1, 1), np.roll(tri, 1, 1)[:, ::-1]]).reshape(-1)
    n = len(v)
    for _ in range(4):
        flat = _unit(_cross(v, tri))
        usual = _normals(v, tri)
        for _k in range(12):
            usual = _unit(usual + _sum(n, a, usual[b]) / 3)
        back = (flat * usual[tri].sum(1)).sum(1) < 0.6
        if not back.any():
            break
        loose = np.zeros(n)
        loose[tri[back]] = 1
        for _k in range(4):
            loose = np.maximum(loose, np.bincount(a, loose[b], n) > 0)
        v = _smooth(v, tri, 60, loose > 0)
    return v


def _smooth(v: np.ndarray, tri: np.ndarray, times: int, only: np.ndarray | None = None) -> np.ndarray:
    """Evens the cells' steps out. The border follows only itself, so it does not creep inwards."""
    edge, rim, on = _rim(tri, len(v))
    ok = np.concatenate([edge[~on[edge[:, 0]]], edge[~on[edge[:, 1]]][:, ::-1], edge[rim], edge[rim][:, ::-1]])
    if only is not None:
        ok = ok[only[ok[:, 0]]]
    ways = np.bincount(ok[:, 0], minlength=len(v))[:, None]
    for _ in range(times):
        v = np.where(ways > 0, (v + _sum(len(v), ok[:, 0], v[ok[:, 1]]) / np.maximum(ways, 1)) / 2, v)
    return v


def _drop_crumbs(v: np.ndarray, tri: np.ndarray, goal: int) -> tuple[np.ndarray, np.ndarray]:
    """Only pieces that matter: the visible points of the others hang on the nearest large one."""
    lab = _groups(len(v), *tri.T)[tri[:, 0]]
    size = np.bincount(lab, _area(v, tri))
    order = np.argsort(-size)
    good = np.zeros(len(size), bool)
    good[order[:max(1, goal // 6)]] = True
    good &= size > 0.012 * size.max()
    tri = tri[good[lab]]
    used, back = np.unique(tri, return_inverse=True)
    return v[used], back.reshape(-1, 3)


def _corners(v: np.ndarray, tri: np.ndarray, reach: float) -> np.ndarray:
    """Which border points are real corners, such as the lower ones of a cape: seen over `reach` inches, not over the cells' small steps."""
    edge, rim, _on = _rim(tri, len(v))
    near = defaultdict(list)
    for a, b in edge[rim].tolist():
        near[a].append(b)
        near[b].append(a)
    bend = np.zeros(len(v))
    for c, two in near.items():
        if len(two) != 2:
            continue
        ends = []
        for k in two:
            last, now, way = c, k, 0.0
            while True:
                way += float(np.abs(v[now] - v[last]).max())
                if way >= reach or now == c or len(near[now]) != 2:
                    break
                last, now = now, next((x for x in near[now] if x != last), c)
            ends.append(_unit(v[now] - v[c]))
        bend[c] = 1 + float(ends[0] @ ends[1])
    corner = bend > 0.55
    for c in np.argsort(-bend):
        if corner[c]:
            corner[(np.abs(v - v[c]).max(1) < reach) & (bend <= bend[c])] = False
            corner[c] = True
        elif bend[c] <= 0.55:
            break
    return corner


def _thin(v: np.ndarray, tri: np.ndarray, goal: int, gap: float, short: float = np.inf) -> tuple[np.ndarray, np.ndarray]:
    """Joins the ends of the shortest edges until `goal` points are left or all are longer than `short`. An edge is only joined where the sheet stays a sheet, with the same borders and holes."""
    _e, _r, on = _rim(tri, len(v))
    fixed = _corners(v, tri, 0.9 * gap).tolist()
    on = on.tolist()
    pos = [tuple(p) for p in v.tolist()]
    face = {i: t for i, t in enumerate(map(tuple, tri.tolist()))}
    star: list[set[int]] = [set() for _ in pos]
    for i, t in face.items():
        for c in t:
            star[c].add(i)
    alive = [bool(s) for s in star]
    left = sum(alive)
    stamp = [0] * len(pos)

    def far(a: tuple[float, ...], b: tuple[float, ...]) -> float:
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2

    def normal(a: tuple[float, ...], b: tuple[float, ...], c: tuple[float, ...]) -> tuple[float, float, float]:
        x, y, z, p, q, r = b[0] - a[0], b[1] - a[1], b[2] - a[2], c[0] - a[0], c[1] - a[1], c[2] - a[2]
        return y * r - z * q, z * p - x * r, x * q - y * p

    heap = [(far(pos[a], pos[b]) * (1.6 if on[a] and on[b] else 1.0), a, b, 0, 0) for a, b in _e.tolist()]
    heapq.heapify(heap)
    wait: list[tuple[float, int, int, int, int]] = []
    limit = (1.7 * gap) ** 2
    while left > goal:
        if not heap:
            if not wait or limit > (3 * gap) ** 2:
                break
            heap, wait, limit = [w for w in wait if alive[w[1]] and alive[w[2]]], [], limit * 2
            heapq.heapify(heap)
            continue
        cost, a, b, sa, sb = heapq.heappop(heap)
        if cost > short * short:
            break
        if not alive[a] or not alive[b] or stamp[a] != sa or stamp[b] != sb:
            continue
        both = star[a] & star[b]
        if not both or (on[a] and on[b] and len(both) != 1) or (fixed[a] and fixed[b]):
            continue
        na, nb = {c for f in star[a] for c in face[f]} - {a}, {c for f in star[b] for c in face[f]} - {b}
        if len(na & nb) != len(both):
            continue
        ring = (na | nb) - {a, b}
        if len(ring) < 3 and not (on[a] or on[b]) or len(star[a]) + len(star[b]) - 2 * len(both) < 1:
            continue
        if on[a] == on[b] and fixed[a] == fixed[b]:
            p, q = pos[a], pos[b]
            new = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (p[2] + q[2]) / 2)
        else:
            new = pos[a] if fixed[a] or (on[a] and not fixed[b] and not on[b]) else pos[b]
        if max(far(new, pos[c]) for c in ring) > limit:
            wait.append((cost, a, b, sa, sb))
            continue
        good = True
        for f in star[a] ^ star[b]:
            t = face[f]
            old = normal(*(pos[c] for c in t))
            now = normal(*(new if c == a or c == b else pos[c] for c in t))
            d = old[0] * now[0] + old[1] * now[1] + old[2] * now[2]
            if d <= 0 or d * d < 0.09 * (old[0] ** 2 + old[1] ** 2 + old[2] ** 2) * (now[0] ** 2 + now[1] ** 2 + now[2] ** 2):
                good = False
                break
        if not good:
            wait.append((cost * 1.5, a, b, sa, sb))
            continue
        for f in both:
            for c in face.pop(f):
                star[c].discard(f)
        for f in star[b]:
            face[f] = tuple(a if c == b else c for c in face[f])
        star[a] |= star[b]
        star[b] = set()
        alive[b], pos[a] = False, new
        on[a], fixed[a] = on[a] or on[b], fixed[a] or fixed[b]
        stamp[a] += 1
        left -= 1
        for c in ring:
            heapq.heappush(heap, (far(new, pos[c]) * (1.6 if on[a] and on[c] else 1.0), a, c, stamp[a], stamp[c]))
    t = np.array(list(face.values()), int)
    used, back = np.unique(t, return_inverse=True)
    return np.array(pos)[used], back.reshape(-1, 3)


def _tunnels(v: np.ndarray, tri: np.ndarray) -> int:
    """How many tunnels (as in the handle of a cup) a clean sheet has. A good proxy has none."""
    lab = _groups(len(v), *tri.T)
    edge, rim, on = _rim(tri, len(v))
    loops = len(np.unique(_groups(len(v), *edge[rim].T)[on])) if rim.any() else 0
    return int(2 * (lab.max() + 1) - loops - (len(v) - len(edge) + len(tri))) // 2


def _flip(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Turns the edge between two triangles where the other diagonal gives better ones."""
    tri = tri.copy()
    corner = lambda o, x, y: np.arccos(np.clip((_unit(v[x] - v[o]) * _unit(v[y] - v[o])).sum(1), -1, 1))  # noqa: E731
    look = lambda x, y, z: _unit(np.cross(v[y] - v[x], v[z] - v[x]))  # noqa: E731
    for _ in range(4):
        edge, _c, two, f, g, a, b, c, d = _pairs(tri, len(v))
        ways = np.bincount(edge.reshape(-1), minlength=len(v))
        old, new = (look(a, b, c), look(b, a, d)), (look(a, d, c), look(d, b, c))
        near = np.min([(x * y).sum(1) for x in old for y in new], 0)
        gain = corner(c, a, b) + corner(d, a, b)
        good = (gain > np.pi + 0.05) & (c != d) & ((old[0] * old[1]).sum(1) > 0.6) & (near > 0.5)
        have, done, turned = set(map(tuple, edge.tolist())), np.zeros(len(tri), bool), 0
        for k in np.flatnonzero(good)[np.argsort(-gain[good])]:
            i, j, p, q, x, y = (int(z[k]) for z in (f, g, a, b, c, d))
            if done[i] or done[j] or (min(x, y), max(x, y)) in have or ways[p] <= 3 or ways[q] <= 3:
                continue
            tri[i], tri[j] = (p, y, x), (y, q, x)
            done[i] = done[j] = True
            have.add((min(x, y), max(x, y)))
            ways[[p, q]] -= 1
            turned += 1
        if not turned:
            break
    return tri


def _pairs(tri: np.ndarray, n: int) -> tuple[np.ndarray, ...]:
    """(edges, triangles at each, the edges with two; for those: both triangles f and g, the edge a-b as it runs in f, the third corners c of f and d of g)."""
    edge, count, back, side = _edges(tri, n)
    order, many = np.argsort(back, kind="stable"), len(tri)
    two = np.flatnonzero(count == 2)
    start = np.concatenate([[0], np.cumsum(count)[:-1]])[two].astype(int)
    s, r = order[start], order[start + 1]
    f, g = s % many, r % many
    return edge, count, two, f, g, side[s, 0], side[s, 1], tri[f, (s // many + 2) % 3], tri[g, (r // many + 2) % 3]


def _settle(p: np.ndarray, t: np.ndarray, v: np.ndarray, tri: np.ndarray, spread: np.ndarray, gap: float) -> tuple[np.ndarray, np.ndarray]:
    """Evens the net out and lays it onto the clothing."""
    p, t = _relax(p, t, _corners(p, t, 0.5 * gap), 4)
    p = _reach_out(_lay(p, t, v, tri, gap), t, spread, gap)
    p, t = _relax(p, t, _corners(p, t, 0.5 * gap), 2)
    return _lay(p, t, v, tri, gap), t


def _relax(p: np.ndarray, t: np.ndarray, corner: np.ndarray, times: int) -> tuple[np.ndarray, np.ndarray]:
    """Spreads the points evenly without leaving the sheet; border points only slide along the border, corners stay."""
    for _ in range(times):
        t = _flip(p, t)
        edge, rim, on = _rim(t, len(p))
        n = _normals(p, t)
        ok = np.concatenate([edge[~on[edge[:, 0]]], edge[~on[edge[:, 1]]][:, ::-1], edge[rim], edge[rim][:, ::-1]])
        ways = np.maximum(np.bincount(ok[:, 0], minlength=len(p)), 1)[:, None]
        step = _sum(len(p), ok[:, 0], p[ok[:, 1]]) / ways - p
        along = np.zeros((len(p), 3, 3))
        one, two = edge[rim].T
        d = _unit(p[two] - p[one])
        for k in (one, two):
            np.add.at(along, k, d[:, :, None] * d[:, None, :])
        side = np.linalg.eigh(along)[1][:, :, 2]
        step = np.where(on[:, None], (step * side).sum(1, keepdims=True) * side, step - (step * n).sum(1, keepdims=True) * n)
        p = _safe(p, p + np.where(corner[:, None], 0, 0.5 * step), t)
    return p, t


def _lay(p: np.ndarray, t: np.ndarray, v: np.ndarray, tri: np.ndarray, gap: float) -> np.ndarray:
    """The net on the outer side of the clothing, its border on the hem."""
    n = _normals(p, t)
    edge, _r, on = _rim(t, len(p))
    _e, count, back, side = _edges(t, len(p))
    push = np.zeros_like(p)
    lone = side[count[back] == 1]
    d = _unit(np.cross(_unit(p[lone[:, 1]] - p[lone[:, 0]]), n[lone[:, 0]] + n[lone[:, 1]]))
    for k in (0, 1):
        np.add.at(push, lone[:, k], d)
    new = _onto(p, n, _unit(push) * min(1.0, 0.5 * gap), on, v, tri, 0.6 * gap)

    ways = np.maximum(np.bincount(edge.reshape(-1), minlength=len(p)), 1)
    for _ in range(3):
        rise = ((new - p) * n).sum(1)
        usual = (np.bincount(edge[:, 0], rise[edge[:, 1]], len(p)) + np.bincount(edge[:, 1], rise[edge[:, 0]], len(p))) / ways
        odd = ~on & (np.abs(rise - usual) > 0.15 * gap)
        new[odd] += ((usual - rise)[:, None] * n)[odd]
    return _safe(p, new, t)


def _reach_out(p: np.ndarray, t: np.ndarray, spread: np.ndarray, gap: float) -> np.ndarray:
    """Pulls border points to tips and corners of the clothing that the net does not reach yet."""
    some = spread[::max(1, len(spread) // 5000)]
    on = _rim(t, len(p))[2]
    for _ in range(3):
        face, w = _nearest(some, p, t, 2)
        off = np.linalg.norm((p[t[face]] * w[..., None]).sum(1) - some, axis=1)
        owner = t[face, w.argmax(1)]
        far = np.flatnonzero((off > 0.35 * gap) & (off < 1.5 * gap) & on[owner] & (w.min(1) < 1e-6))
        if not len(far):
            break
        far = far[np.argsort(off[far])]
        new = p.copy()
        new[owner[far]] = some[far]
        p = _safe(p, new, t)
    return p


def _safe(p: np.ndarray, new: np.ndarray, t: np.ndarray) -> np.ndarray:
    """The new places, but the old ones around triangles that would turn over or close up."""
    old = _cross(p, t)
    for _ in range(8):
        now = _cross(new, t)
        size, was = np.linalg.norm(now, axis=1), np.linalg.norm(old, axis=1)
        bad = ((old * now).sum(1) < 0.35 * size * was) | (size < 0.15 * was)
        if not bad.any():
            return new
        new = new.copy()
        new[t[bad]] = 0.5 * new[t[bad]] + 0.5 * p[t[bad]]
    new[np.unique(t[bad])] = p[np.unique(t[bad])]
    return new if (np.linalg.norm(_cross(new, t), axis=1) > 1e-6).all() else p


def _cross(v: np.ndarray, t: np.ndarray) -> np.ndarray:
    return np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])


def _onto(p: np.ndarray, n: np.ndarray, push: np.ndarray, on: np.ndarray, v: np.ndarray, tri: np.ndarray, reach: float) -> np.ndarray:
    """Each point on the clothing: inner ones on the outermost layer in the direction they look, border ones at the edge of the cloth beside them."""
    a, b, c = (v[tri[:, k]] for k in range(3))
    mid = (a + b + c) / 3
    wide = np.sqrt(np.max([((x - mid) ** 2).sum(1) for x in (a, b, c)], 0))
    new = p.copy()
    for i in range(len(p)):
        away = p[i] - mid
        long = np.sqrt((away ** 2).sum(1))
        if not on[i]:
            d = n[i]
            depth = away @ d
            near = np.flatnonzero((long ** 2 - depth ** 2 <= (wide + 1e-6) ** 2) & (np.abs(depth) <= reach + wide))
            if len(near):
                e, f, o = b[near] - a[near], c[near] - a[near], p[i] - a[near]
                h = np.cross(d, f)
                det = (e * h).sum(1)
                det = np.where(np.abs(det) < 1e-12, 1e-12, det)
                q = np.cross(o, e)
                x, y, far = (o * h).sum(1) / det, q @ d / det, (f * q).sum(1) / det
                hit = far[(x >= -1e-6) & (y >= -1e-6) & (x + y <= 1 + 1e-6) & (np.abs(far) <= reach)]
                if len(hit):
                    new[i] = p[i] + d * hit.max()
                    continue
        goal = p[i] + push[i]
        long = np.sqrt(((goal - mid) ** 2).sum(1))
        near = np.flatnonzero(long - wide <= (long + wide).min() + 1e-9)
        w, d2 = _closest(np.broadcast_to(goal, (len(near), 3)), a[near], b[near], c[near])
        k = near[d2.argmin()]
        place = w[d2.argmin()] @ v[tri[k]]
        if np.linalg.norm(place - p[i]) <= 1.5 * max(reach, 1.0):
            new[i] = place
    return new


def _quads(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Pairs of triangles that make a good quad become one; the cloth bends more evenly that way."""
    f, g, a, b, c, d = _pairs(tri, len(v))[3:]
    many = len(tri)
    ring = np.stack([a, d, b, c], 1)
    p = v[ring]
    to = _unit(np.roll(p, -1, 1) - p)
    worst = np.abs((to * np.roll(to, 1, 1)).sum(2)).max(1)
    nor = _unit(_cross(v, tri))
    turn = np.stack([(np.cross(np.roll(to, 1, 1)[:, k], to[:, k]) * (nor[f] + nor[g])).sum(1) for k in range(4)], 1)
    good = (worst < 0.62) & ((nor[f] * nor[g]).sum(1) > 0.85) & (turn > 0.2).all(1)
    used, out = np.zeros(many, bool), []
    for k in np.argsort(worst):
        if good[k] and not used[f[k]] and not used[g[k]]:
            used[f[k]] = used[g[k]] = True
            out.append(ring[k])
    rest = tri[~used]
    return np.concatenate([np.array(out, int).reshape(-1, 4), np.column_stack([rest, np.full(len(rest), -1)])]).astype(int)


def _loops(tri: np.ndarray, n: int) -> list[np.ndarray]:
    """The points of each border."""
    edge, rim, on = _rim(tri, n)
    if not rim.any():
        return []
    lab = _groups(n, *edge[rim].T)
    return [np.flatnonzero(on & (lab == k)) for k in np.unique(lab[on])]


def _hold(p: np.ndarray, t: np.ndarray, part: np.ndarray, v: np.ndarray, tri: np.ndarray, body: np.ndarray, held: str, share: float, gap: float) -> np.ndarray:
    grip = np.zeros(len(p), bool)
    if held == "body":
        near = _far(p, body)
        some = body[((body > v.min(0) - 1) & (body < v.max(0) + 1)).all(1)]
        seam = _same_points(v, tri, some)
        if len(seam):
            face, w = _nearest(seam, p, t)
            sewn = np.zeros(len(p), bool)
            sewn[t[face][w > 0.12]] = True
    for k in range(part.max() + 1):
        mine = np.flatnonzero(part == k)
        z = p[mine, 2]
        tall = max(float(np.ptp(z)), 1e-6)
        if held == "body":
            if len(seam) and 0 < sewn[mine].sum() < 0.7 * len(mine):
                grip[mine] = sewn[mine]
                continue
            cost = near[mine] + 0.35 * (z.max() - z)
            best = mine[np.argsort(cost)[:max(2, int(round(share * len(mine))))]]
            tube = sum(part[r[0]] == k and len(r) > 4 for r in _loops(t, len(p))) > 1
            around = _all_around(p[mine], cost, some, tube)
            grip[best if around is None else np.r_[mine[around], best[p[best, 2] >= z.max() - _BAND * tall]]] = True
            continue
        grip[mine] = z >= z.max() - share * tall
        rims = [r for r in _loops(t, len(p)) if part[r[0]] == k and len(r) > 4]
        if len(rims) > 1:
            waist = max(rims, key=lambda r: p[r, 2].mean())
            if p[waist, 2].min() > z.max() - 0.5 * tall:
                grip[waist] = True
        if grip[mine].sum() < 2:
            grip[mine[np.argsort(-z)[:2]]] = True
    return grip


def _all_around(p: np.ndarray, cost: np.ndarray, body: np.ndarray, tube: bool, sides: int = 16) -> np.ndarray | None:
    """For a piece that goes around the body, like a skirt: the best point on every side, so that a waist that is wider than the body isn't held on one side only."""
    low = p[:, 2].max() - _BAND * np.ptp(p[:, 2])
    top, inside = np.flatnonzero(p[:, 2] >= low), body[(body[:, 2] >= low) & (body[:, 2] <= p[:, 2].max())]
    if len(top) < 6:
        return None
    mid = (p[top, :2].min(0) + p[top, :2].max(0)) / 2
    way = lambda q: np.arctan2(q[:, 1] - mid[1], q[:, 0] - mid[0])  # noqa: E731
    inside = inside[np.linalg.norm(inside[:, :2] - mid, axis=1) < 1.1 * np.median(np.linalg.norm(p[top, :2] - mid, axis=1))]
    for a in (way(p[top]), *([] if tube else [way(inside)])):
        a = np.sort(a)
        if not len(a) or np.diff(np.r_[a, a[0] + 2 * np.pi]).max() > np.radians(120):
            return None
    side = ((way(p[top]) / (2 * np.pi) + 0.5) * sides).astype(int) % sides
    order = np.argsort(cost[top], kind="stable")
    return top[order[np.unique(side[order], return_index=True)[1]]]


def _far(p: np.ndarray, body: np.ndarray) -> np.ndarray:
    """How far each point is from the nearest one of the body."""
    best = np.full(len(p), np.inf)
    for s in range(0, len(body), 5000):
        b = body[s:s + 5000]
        best = np.minimum(best, ((p ** 2).sum(1)[:, None] - 2 * p @ b.T + (b ** 2).sum(1)).min(1))
    return np.sqrt(np.maximum(best, 0))


def _same_points(v: np.ndarray, tri: np.ndarray, body: np.ndarray) -> np.ndarray:
    """The points of the clothing where a point of the body is too: the seam along which it was cut off. A single one is chance, a seam has its neighbours in it too."""
    if not len(body):
        return np.zeros((0, 3))
    got = np.zeros(len(v), bool)
    for off in (0.0, 0.5):
        a, b = (np.floor(x / (2 * _TIGHT) + off).astype(np.int64) @ np.array([1, 1 << 21, 1 << 42]) for x in (v, body))
        got |= np.isin(a, b)
    edge = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    return v[np.unique(edge[got[edge].all(1)])]


def _depth(p: np.ndarray, t: np.ndarray, part: np.ndarray, grip: np.ndarray) -> np.ndarray:
    """The way along the cloth from where it is held, 1 at the end farthest from it."""
    edge = _edges(t, len(p))[0]
    long = np.linalg.norm(p[edge[:, 0]] - p[edge[:, 1]], axis=1)
    way = np.where(grip, 0.0, np.inf)
    for _ in range(len(p)):
        new = way.copy()
        np.minimum.at(new, edge[:, 0], way[edge[:, 1]] + long)
        np.minimum.at(new, edge[:, 1], way[edge[:, 0]] + long)
        if (new == way).all():
            break
        way = new
    most = np.zeros(part.max() + 1)
    np.maximum.at(most, part, way)
    return way / np.maximum(most[part], 1e-9)
