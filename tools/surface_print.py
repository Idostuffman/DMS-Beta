"""Puts pictures onto a part of a model: laid around its shape and painted into the part's own texture."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

EDGE = 2.0
LAYER = 512


def raster(uv: np.ndarray, w: int, h: int, grow: float = EDGE) -> tuple[np.ndarray, np.ndarray]:
    """(triangle of each pixel or -1, its weights for the corners) for triangles on a texture; `uv`: (n, 3, 2) from 0 to 1, top left origin."""
    face = np.full((h, w), -1, np.int32)
    bary = np.zeros((h, w, 3), np.float32)
    p = uv * np.array([w, h]) - 0.5
    d = (p[:, 1, 1] - p[:, 2, 1]) * (p[:, 0, 0] - p[:, 2, 0]) + (p[:, 2, 0] - p[:, 1, 0]) * (p[:, 0, 1] - p[:, 2, 1])
    good = np.abs(d) > 1e-9
    side = [np.linalg.norm(p[:, (k + 1) % 3] - p[:, (k + 2) % 3], axis=1) for k in range(3)]
    height = [np.abs(d) / np.maximum(s, 1e-9) for s in side]
    for far in ((grow, 0.0) if grow else (0.0,)):
        lo = np.maximum(np.ceil(p.min(axis=1) - far), 0).astype(int)
        hi = np.minimum(np.floor(p.max(axis=1) + far), [w - 1, h - 1]).astype(int)
        todo = np.nonzero(good & (hi >= lo).all(axis=1))[0]
        for tri in np.array_split(todo, max(1, int((hi - lo + 1)[todo, 1].sum() // 500_000) + 1)):

            rows = (hi - lo + 1)[tri, 1]
            i = np.repeat(tri, rows)
            y = np.arange(len(i)) - np.repeat(np.cumsum(rows) - rows, rows) + lo[i, 1]
            q, dd = p[i], d[i]
            ax, bx = (q[:, 1, 1] - q[:, 2, 1]) / dd, (q[:, 2, 1] - q[:, 0, 1]) / dd
            a0 = ((q[:, 2, 0] - q[:, 1, 0]) * (y - q[:, 2, 1])) / dd - ax * q[:, 2, 0]
            b0 = ((q[:, 0, 0] - q[:, 2, 0]) * (y - q[:, 2, 1])) / dd - bx * q[:, 2, 0]
            left, right = lo[i, 0].astype(float), hi[i, 0].astype(float)
            for n, (at0, by) in enumerate(((a0, ax), (b0, bx), (1 - a0 - b0, -ax - bx))):
                need = -(far + 1e-3) / np.maximum(height[n][i], 1e-6) - at0
                flat = np.abs(by) < 1e-12
                x = need / np.where(flat, 1.0, by)
                left = np.where(~flat & (by > 0), np.maximum(left, np.ceil(x - 1e-7)), left)
                right = np.where(~flat & (by < 0), np.minimum(right, np.floor(x + 1e-7)), right)
                right = np.where(flat & (need > 0), left - 1, right)
            wide = np.maximum(right - left + 1, 0).astype(int)
            for r in np.array_split(np.arange(len(i)), max(1, int(wide.sum() // 4_000_000) + 1)):
                k = np.repeat(r, wide[r])
                x = np.arange(len(k)) - np.repeat(np.cumsum(wide[r]) - wide[r], wide[r]) + left[k].astype(int)
                a, b = a0[k] + ax[k] * x, b0[k] + bx[k] * x
                face[y[k], x] = i[k]
                bary[y[k], x] = np.stack([a, b, 1 - a - b], axis=1)
    return face, bary


def _samples(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(triangle, weights) of points spread over triangles; `tri`: (n, 3, 2) in pixels, about one point for each pixel."""
    edge = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2).max(axis=1)
    fine = np.clip(np.ceil(edge), 1, 24).astype(int)
    who, at = [], []
    for k in np.unique(fine):
        i, j = (x.ravel() for x in np.mgrid[0:k, 0:k])
        low = i + j < k
        up = i + j < k - 1
        a = np.concatenate([(i[low] + 1 / 3) / k, (i[up] + 2 / 3) / k])
        b = np.concatenate([(j[low] + 1 / 3) / k, (j[up] + 2 / 3) / k])
        of = np.nonzero(fine == k)[0]
        who.append(np.repeat(of, len(a)))
        at.append(np.tile(np.column_stack([a, b, 1 - a - b]), (len(of), 1)))
    order = np.argsort(np.concatenate(who), kind="stable")
    return np.concatenate(who)[order], np.concatenate(at)[order]


def layers(uv: np.ndarray, corners: np.ndarray, grid: int = 256) -> np.ndarray:
    """Sorts the triangles of one texture area into layers that don't lie on top of each other. Sleeves and mirrored halves are often folded"""
    n = len(uv)
    out = np.zeros(n, int)
    who, w = _samples(uv * grid)
    p = np.floor(((uv[who] * w[..., None]).sum(axis=1) % 1.0) * grid).astype(int) % grid
    cell = p[:, 1] * grid + p[:, 0]
    pos = (corners[who] * w[..., None]).sum(axis=1)
    count = np.bincount(who, minlength=n)
    inch = np.linalg.norm(corners[:, 0] - corners[:, 1], axis=1).sum() / max(np.linalg.norm(uv[:, 0] - uv[:, 1], axis=1).sum() * grid, 1e-6)
    apart = max(1.0, 0.02 * float(np.ptp(corners.reshape(-1, 3), axis=0).max()), 3 * inch) ** 2
    held = np.full((grid * grid, 3), np.inf)

    def clash(on: np.ndarray) -> np.ndarray:
        """Which of these samples' triangles lie on a pixel that shows another place."""
        d = ((held[cell[on]] - pos[on]) ** 2).sum(axis=1)
        return np.bincount(who[on], (d > apart) & np.isfinite(d), n) > 0.2 * count

    held[cell] = pos
    if not clash(np.arange(len(who))).any():
        return out
    _u, vert = np.unique(np.round(np.concatenate([corners, uv], axis=2).reshape(-1, 5), 4), axis=0, return_inverse=True)
    vert = vert.reshape(n, 3)
    first = np.concatenate([[0], np.cumsum(count)])
    area = np.abs((uv[:, 1, 0] - uv[:, 0, 0]) * (uv[:, 2, 1] - uv[:, 0, 1]) - (uv[:, 2, 0] - uv[:, 0, 0]) * (uv[:, 1, 1] - uv[:, 0, 1]))
    todo = np.ones(n, bool)

    def span(t: np.ndarray) -> np.ndarray:
        c = count[t]
        return np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c) + np.repeat(first[t], c)

    for layer in range(8):
        held[:] = np.inf
        free, touched = todo.copy(), np.zeros(vert.max() + 1, bool)
        for _seed in range(60):
            if not free.any():
                break
            new = np.array([np.where(free, area, -1).argmax()])
            while len(new):
                free[new] = False
                on = span(new)
                bad = clash(on)[new]
                on = on[~bad[np.searchsorted(new, who[on])]]
                held[cell[on]] = pos[on]
                bad |= clash(on)[new]
                got = new[~bad]
                out[got], todo[got] = layer, False
                touched[vert[got]] = True
                new = np.nonzero(free & touched[vert].any(axis=1))[0]
        if not todo.any():
            break
    out[todo] = 7
    return out


def doubled(uv: np.ndarray, corners: np.ndarray, tile: np.ndarray, grid: int = 512) -> float:
    """Share of a surface whose pixels show another place of it as well: many small parts lie on a few pixels of one colour."""
    who, w = _samples(uv * grid)
    p = np.floor(((uv[who] * w[..., None]).sum(axis=1) % 1.0) * grid).astype(int) % grid
    _c, cell = np.unique((tile[who] * grid + p[:, 1]) * grid + p[:, 0], return_inverse=True)
    pos = (corners[who] * w[..., None]).sum(axis=1)
    order = np.argsort(cell.ravel(), kind="stable")
    start = np.concatenate([[0], np.nonzero(np.diff(cell.ravel()[order]))[0] + 1])
    wide = np.linalg.norm(np.maximum.reduceat(pos[order], start) - np.minimum.reduceat(pos[order], start), axis=1)[cell.ravel()]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    share = (area / np.bincount(who, minlength=len(uv)))[who]
    return float((share * (wide > max(0.5, 0.1 * float(np.ptp(corners.reshape(-1, 3), axis=0).max())))).sum() / max(share.sum(), 1e-9))


class Layout:
    """Where a part lies on its texture. When two areas share the same pixels (a left and a right half, often), a picture on one would show on the"""

    def __init__(self, uv: np.ndarray, chart: np.ndarray, corners: np.ndarray | None = None) -> None:
        """`uv`: (n, 3, 2); `chart`: the texture area of each triangle; `corners` (n, 3, 3): given when a picture is laid on the part, to take"""
        ids, chart = np.unique(chart, return_inverse=True)
        chart = chart.ravel()
        if corners is not None:
            layer = np.zeros(len(chart), int)
            for c in range(len(ids)):
                if (on := np.nonzero(chart == c)[0]).size > 1:
                    layer[on] = layers(uv[on], corners[on])
            ids, chart = np.unique(chart * 8 + layer, return_inverse=True)
            chart = chart.ravel()
        base = np.array([np.floor(uv[chart == c].reshape(-1, 2).min(axis=0) + 1e-4) for c in range(len(ids))]) if len(ids) else np.zeros((0, 2))
        flat = uv - base[chart][:, None]
        self.tile = np.zeros(len(ids), int)
        used: list[np.ndarray] = []
        order = np.argsort(-np.bincount(chart, minlength=len(ids)))
        for c in order:
            face, _b = raster(flat[chart == c] % 1.0 if (flat[chart == c] > 1.001).any() else flat[chart == c], LAYER, LAYER, 0.0)
            on = face >= 0
            thin = np.asarray(Image.fromarray(on).filter(ImageFilter.MinFilter(3)))
            n = next((k for k, u in enumerate(used) if (u & thin).sum() <= max(2, 0.01 * thin.sum())), len(used))
            if n == len(used):
                used.append(on.copy())
            else:
                used[n] |= on
            self.tile[c] = n
        count = max(1, len(used))
        self.nx = 1 if count == 1 else 2 if count <= 4 else 4
        self.ny = 1 if count <= 2 else 2 if count <= 8 else 4
        self.crowded = count > 16
        self.tile = np.minimum(self.tile, self.nx * self.ny - 1)
        self.shift = -base[chart]
        self.own = self.tile[chart]
        self.poor = self.crowded or corners is not None and len(uv) > 0 and doubled(uv, corners, self.own) > 0.25
        self.lo, self.span = np.zeros(2), np.ones(2)
        if count > 1:
            lo, hi = np.floor(flat.reshape(-1, 2).min(axis=0) * 32 - 0.25) / 32, np.ceil(flat.reshape(-1, 2).max(axis=0) * 32 + 0.25) / 32
            self.lo, self.span = lo, np.maximum(hi - lo, 1 / 32)

    @property
    def changed(self) -> bool:
        return self.nx * self.ny > 1

    def uv(self, uv: np.ndarray) -> np.ndarray:
        """The triangles' new places."""
        if not self.changed:
            return uv
        at = (uv + self.shift[:, None] - self.lo) / self.span
        return (at + np.column_stack([self.own % self.nx, self.own // self.nx])[:, None]) / [self.nx, self.ny]

    def picture(self, im: np.ndarray) -> np.ndarray:
        """A texture of the old layout in the new one."""
        if not self.changed:
            return im
        h, w = im.shape[:2]
        x = (round(self.lo[0] * w) + np.arange(max(1, round(self.span[0] * w)))) % w
        y = (round(self.lo[1] * h) + np.arange(max(1, round(self.span[1] * h)))) % h
        return np.tile(im[np.ix_(y, x)], (self.ny, self.nx) + (1,) * (im.ndim - 2))


class Unwrapped:
    """A new layout for a part whose own one leaves no room for a picture: many models have one dot of a small picture for every triangle, or no"""

    changed, poor, nx, ny = True, False, 1, 1

    def __init__(self, uv: np.ndarray, corners: np.ndarray) -> None:
        """Both (n, 3, ...), as for `Layout`."""
        from model_parts import groups
        self.old, self.span = uv, np.ones(2)
        n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        axis = np.abs(n).argmax(axis=1)
        side = 2 * axis + (n[np.arange(len(n)), axis] > 0)
        _u, at = np.unique(np.round(corners.reshape(-1, 3), 3), axis=0, return_inverse=True)
        links = at.reshape(-1, 3) * 6 + side[:, None]
        _u, area = np.unique(groups(int(links.max(initial=0)) + 1, links)[links[:, 0]], return_inverse=True)
        area = area.ravel()
        flat = np.take_along_axis(corners, np.array([[1, 2], [0, 2], [0, 1]])[axis][:, None], axis=2)
        lo, hi = np.full((area.max(initial=0) + 1, 2), np.inf), np.full((area.max(initial=0) + 1, 2), -np.inf)
        np.minimum.at(lo, area, flat.min(axis=1))
        np.maximum.at(hi, area, flat.max(axis=1))
        size = np.maximum(hi - lo, 1e-4)
        k, spot = 1 / max(float(size.max()), math.sqrt(float(size.prod(axis=1).sum()))), None
        while spot is None:
            k *= 0.93
            spot = self._shelves(size * k)
        self.new = (flat - lo[area][:, None]) * k + spot[area][:, None]
        self._kept: tuple[int, np.ndarray, np.ndarray] | None = None

    @staticmethod
    def _shelves(size: np.ndarray, gap: float = 1 / 256) -> np.ndarray | None:
        """Where each area goes, in rows from the highest to the lowest; None when they don't fit."""
        gap = min(gap, 0.15 / math.sqrt(len(size)))
        out, x, y, high = np.zeros_like(size), gap, gap, 0.0
        for i in np.argsort(-size[:, 1]).tolist():
            w, h = size[i].tolist()
            if x + w + gap > 1:
                x, y, high = gap, y + high + gap, 0.0
            if y + h + gap > 1 or x + w + gap > 1:
                return None
            out[i] = x, y
            x, high = x + w + gap, max(high, h)
        return out

    def uv(self, _uv: np.ndarray) -> np.ndarray:
        return self.new

    def picture(self, im: np.ndarray) -> np.ndarray:
        h, w = im.shape[:2]
        n = min(2048, max(1024, h, w))
        if self._kept is None or self._kept[0] != n:
            face, bary = raster(self.new, n, n)
            on = face >= 0
            b = np.clip(bary[on], 0, 1)
            self._kept = n, on, (self.old[face[on]] * (b / np.maximum(b.sum(axis=1, keepdims=True), 1e-6))[..., None]).sum(axis=1)
        at = self._kept[2] % 1.0
        got = im[np.minimum((at[:, 1] * h).astype(int), h - 1), np.minimum((at[:, 0] * w).astype(int), w - 1)]
        out = np.empty((n, n, *im.shape[2:]), im.dtype)
        out[:] = got.mean(axis=0).astype(im.dtype) if len(got) else 0
        out[self._kept[1]] = got
        return out


class Canvas:
    """The texture of one part at one size: the point and direction of the surface under every pixel."""

    def __init__(self, uv: np.ndarray, corners: np.ndarray, normals: np.ndarray, w: int, h: int) -> None:
        """`uv`: (n, 3, 2) in the final layout; `corners` and `normals`: (n, 3, 3)."""
        wrapped = uv - np.floor(uv.min(axis=1, keepdims=True) + 1e-4)
        face, bary = raster(wrapped, w, h)
        self.w, self.h = w, h
        self.y, self.x = np.nonzero(face >= 0)
        f, b = face[self.y, self.x], np.clip(bary[self.y, self.x], -1, 2)[..., None]
        self.pos = (corners[f] * b).sum(axis=1).astype(np.float32)
        n = (normals[f] * b).sum(axis=1)
        self.nor = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)).astype(np.float32)


def frame(n: Any, turn: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(to the right, upwards, outwards) of a picture that lies on a surface with this normal, seen from the front."""
    n = np.asarray(n, float)
    n = n / max(np.linalg.norm(n), 1e-9)
    up = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.95 else np.array([-np.sign(n[2]), 0.0, 0.0])
    right = np.cross(up, n)
    right /= np.linalg.norm(right)
    up = np.cross(n, right)
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    return right * c + up * s, up * c - right * s, n


def turned(deg: Any) -> np.ndarray:
    x, y, z = np.radians(np.asarray(deg or [0, 0, 0], float))
    rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def spot(p: dict[str, Any]) -> np.ndarray:
    """3D centre of the picture, including any 3D move offset."""
    return np.asarray(p.get("at") or (0, 0, 0), float) + np.asarray(p.get("move") or (0, 0, 0), float)


def basis(p: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(right, up, outward) of the picture after its in-plane turn and 3D rotation."""
    right, up, n = frame(p["normal"], float(p.get("turn") or 0))
    if rot := p.get("rot"):
        r = turned(rot)
        right, up, n = r @ right, r @ up, r @ n
    return right, up, n


def bends(pts: np.ndarray, nor: np.ndarray, at: np.ndarray, right: np.ndarray, up: np.ndarray, n: np.ndarray, reach: float) -> tuple[float, float]:
    """How strongly the surface around a point curves to the sides and upwards (1 / radius)."""
    d = pts - at
    x, y, z = d @ right, d @ up, d @ n
    near = (np.abs(x) < reach) & (np.abs(y) < reach) & (nor @ n > 0.05) & (np.abs(z) < reach)
    if near.sum() < 12:
        return 0.0, 0.0
    x, y, z = x[near], y[near], z[near]
    a = np.column_stack([-x * x / 2, -y * y / 2, x, y, np.ones(len(x))])
    a *= (w := np.exp(-((x * x + y * y) / (reach * reach))))[:, None]
    got = np.linalg.lstsq(a, z * w, rcond=None)[0]
    top = 1.0 / max(1.2, 0.35 * reach)
    return float(np.clip(got[0], 0, top)), float(np.clip(got[1], 0, top))


def _sample(im: np.ndarray, u: np.ndarray, v: np.ndarray, repeat: bool) -> np.ndarray:
    """Smoothly between the pixels; `u`, `v` from 0 to 1. Colours are weighted with their opacity."""
    h, w = im.shape[:2]
    x, y = u * w - 0.5, v * h - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[:, None].astype(np.float32), (y - y0)[:, None].astype(np.float32)
    fix = (lambda i, n: i % n) if repeat else (lambda i, n: np.clip(i, 0, n - 1))
    get = lambda i, j: im[fix(j, h), fix(i, w)]  # noqa: E731
    return (get(x0, y0) * (1 - fx) + get(x0 + 1, y0) * fx) * (1 - fy) + (get(x0, y0 + 1) * (1 - fx) + get(x0 + 1, y0 + 1) * fx) * fy


def _ready(im: Image.Image, pixels: float) -> np.ndarray:
    """The picture as floats with its colours multiplied by the opacity, made smaller when the texture can't show all of it."""
    k = min(1.0, max(pixels, 4.0) / im.width)
    size = (max(1, round(im.width * k)), max(1, round(im.height * k)))
    a = np.asarray(im.convert("RGBA").convert("RGBa").resize(size, Image.Resampling.LANCZOS) if size != im.size else im.convert("RGBA").convert("RGBa"))
    return a.astype(np.float32) / 255


def mirrored(p: dict[str, Any]) -> dict[str, Any]:
    """The same picture on the other side of the body."""
    flip = lambda v: [v[0], -v[1], v[2]]  # noqa: E731
    out = {**p, "at": flip(p["at"]), "normal": flip(p["normal"]), "turn": -float(p.get("turn") or 0)}
    if p.get("move"):
        out["move"] = flip(p["move"])
    if p.get("rot"):
        rx, ry, rz = p["rot"]
        out["rot"] = [-rx, ry, -rz]
    return out


def paint(canvas: Canvas, base: np.ndarray, prints: list[tuple[dict[str, Any], Image.Image]]) -> np.ndarray:
    """`base` (h, w, 4) with the pictures on it. A print: at, normal, width (inches), turn, tall (height by width, 1 = as the picture is), mode"""
    out = base.copy()
    if not len(canvas.x):
        return out
    y, x = canvas.y, canvas.x
    first = out[y, x, :3].astype(np.float32) / 255
    now = first.copy()
    fabric = None
    span = np.ptp(canvas.pos, axis=0).max()
    for p, im in prints:
        sx, sy, sz = (max(0.01, float(x)) for x in (p.get("size") or (1, 1, 1)))
        base_w = float(p.get("width") or 6)
        width = max(0.05, base_w * sy)
        tall = max(0.05, base_w * im.height / im.width * float(p.get("tall") or 1) * sz)
        dense = max(canvas.w, canvas.h) * min(1.0, 1.6 * width / max(span, 1e-3)) * 1.5
        pic = _ready(im, dense)
        if p.get("flip"):
            pic = pic[:, ::-1]
        for one in [p, mirrored(p)] if p.get("both") and p.get("mode") != "pattern" else [p]:
            if p.get("mode") == "pattern":
                on, c = _pattern(canvas, one, pic, width, tall)
            else:
                on, c = _place(canvas, one, pic, width, tall)
            if not len(on):
                continue
            a = c[:, 3:] * float(p.get("opacity", 1.0))
            rgb = c[:, :3] / np.maximum(c[:, 3:], 1e-4)
            shade = float(p.get("shade", 0.5))
            if shade:
                if fabric is None:
                    fabric = _fabric(base)[y, x]
                rgb = np.clip(rgb * (1 + (fabric[on] - 1) * shade)[:, None], 0, 1)
            now[on] = now[on] * (1 - a) + rgb * a
    out[y, x, :3] = np.clip(now * 255 + 0.5, 0, 255).astype(np.uint8)
    return out


def _fabric(base: np.ndarray) -> np.ndarray:
    """Folds, seams and dirt of the original: how much lighter or darker each pixel is than what surrounds it."""
    g = Image.fromarray(base[..., :3]).convert("L")
    soft = np.asarray(g.filter(ImageFilter.GaussianBlur(max(2, base.shape[1] / 40))), np.float32)
    return np.clip((np.asarray(g, np.float32) + 24) / (soft + 24), 0.35, 1.8)


def _place(canvas: Canvas, p: dict[str, Any], pic: np.ndarray, width: float, tall: float) -> tuple[np.ndarray, np.ndarray]:
    right, up, n = basis(p)
    kx, ky = _turned(p)
    at = spot(p)
    sx = max(0.01, float((p.get("size") or (1, 1, 1))[0]))
    deep = float(p.get("depth") or max(1.5, 0.4 * min(width, tall))) * sx
    far = math.hypot(width, tall) / 2 + deep
    near = np.nonzero((np.abs(canvas.pos - at) < far).all(axis=1))[0]
    d = canvas.pos[near] - at
    x, y, z = d @ right, d @ up, d @ n
    nor = canvas.nor[near]
    u, zx, ax = _unroll(x, z, kx)
    v, zy, ay = _unroll(y, z, ky)
    off = z + (1 - np.cos(ax)) / max(kx, 1e-9) * (kx > 1e-4) + (1 - np.cos(ay)) / max(ky, 1e-9) * (ky > 1e-4)
    out = n + right * np.sin(ax)[:, None] + up * np.sin(ay)[:, None]
    facing = (nor * out).sum(axis=1) / np.maximum(np.linalg.norm(out, axis=1), 1e-6)
    s, t = u / width + 0.5, 0.5 - v / tall
    ok = (s > 0) & (s < 1) & (t > 0) & (t < 1) & (facing > 0.12) & (np.abs(off) < deep) & (zx > 0) & (zy > 0)
    c = _sample(pic, s[ok], t[ok], False)
    return near[ok], c * np.clip((facing[ok] - 0.12) / 0.12, 0, 1)[:, None]


def _turned(p: dict[str, Any]) -> tuple[float, float]:
    """The bend along the picture's own sides. It is kept for the unturned picture, so turning doesn't change the surface."""
    kx, ky = (float(k) * float(p.get("wrap", 1.0)) for k in (p.get("bend") or (0, 0)))
    c, s = math.cos(math.radians(float(p.get("turn") or 0))) ** 2, math.sin(math.radians(float(p.get("turn") or 0))) ** 2
    return kx * c + ky * s, kx * s + ky * c


def _unroll(x: np.ndarray, z: np.ndarray, k: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Along a sheet bent with radius 1/k: (distance from the middle along it, distance from its axis, angle)."""
    if k < 1e-4:
        return x, np.ones_like(x), np.zeros_like(x)
    r = 1 / k
    a = np.arctan2(x, r + z)
    return a * r, np.hypot(x, r + z), a


def _pattern(canvas: Canvas, p: dict[str, Any], pic: np.ndarray, width: float, tall: float) -> tuple[np.ndarray, np.ndarray]:
    """All over the part, from the three directions it can be seen from, each where it looks at the surface most directly."""
    t = math.radians(float(p.get("turn") or 0))
    c, s = math.cos(t), math.sin(t)
    at = spot(p)
    d, n = canvas.pos - at, canvas.nor
    if rot := p.get("rot"):
        r = turned(rot)
        d, n = d @ r, n @ r
    w = np.abs(n) ** 10
    w /= np.maximum(w.sum(axis=1, keepdims=True), 1e-9)
    out = np.zeros((len(d), 4), np.float32)
    for axis, (r, u) in enumerate(((1, 2), (0, 2), (1, 0))):
        on = w[:, axis] > 0.01
        side = np.where(n[on, axis] < 0, -1, 1)
        x, y = (d[on, r], -d[on, u] * side) if axis == 2 else (d[on, r] * side * (-1 if axis == 1 else 1), d[on, u])
        x, y = x * c + y * s, y * c - x * s
        out[on] += _sample(pic, (x / width + 0.5) % 1, (0.5 - y / tall) % 1, True) * w[on, axis][:, None]
    return np.arange(len(d)), out


def fit(points: np.ndarray, normals: np.ndarray, at: np.ndarray, normal: np.ndarray, aspect: float, share: float = 0.5) -> dict[str, Any]:
    """Size and bend for a new picture at a point of a part. `points`, `normals`: of the part's surface; `aspect`: width by height."""
    right, up, n = frame(normal)
    d = points - at
    seen = normals @ n > 0.1
    seen = seen if seen.sum() > 8 else np.ones(len(d), bool)
    wide = 2 * np.percentile(np.abs(d[seen] @ right), 90)
    high = 2 * np.percentile(np.abs(d[seen] @ up), 90)
    width = max(0.5, share * min(wide, high * aspect))
    kx, ky = bends(points, normals, at, right, up, n, max(1.5, 0.75 * max(width, width / aspect)))
    return {"at": [round(float(c), 3) for c in at], "normal": [round(float(c), 4) for c in n], "width": round(float(width), 2), "bend": [round(kx, 5), round(ky, 5)]}
