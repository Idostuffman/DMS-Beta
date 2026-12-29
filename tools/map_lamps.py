"""Which part of a map's baked light comes from which lamp: an estimate."""

from __future__ import annotations

import contextlib
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

import numpy as np

SIDE = 2048
FINE = 4096
KEPT = 1550.003 / math.pi ** 2
STAYS = 0.15
LEAST = 0.01
SKIPS = (0.0, 8.0, 16.0, 32.0)
AXES = np.concatenate([np.eye(3), -np.eye(3)]).astype(np.float32)


def _boxes(lo: np.ndarray, hi: np.ndarray, most: int) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """(which box, x, y) for all whole numbers in many small boxes, in portions of about `most`. Boxes of alike size go together."""
    size = hi - lo + 1
    good = (size > 0).all(1)
    if not good.any():
        return
    k = np.ceil(np.log2(np.maximum(size, 1))).astype(np.int64)
    key = k[:, 0] * 32 + k[:, 1]
    for c in np.unique(key[good]):
        w, h = 1 << int(c // 32), 1 << int(c % 32)
        who = np.flatnonzero(good & (key == c))
        gx, gy = (g.ravel() for g in np.meshgrid(np.arange(w), np.arange(h)))
        n = max(1, most // (w * h))
        for i in range(0, len(who), n):
            s = who[i:i + n]
            x, y = lo[s, 0][:, None] + gx, lo[s, 1][:, None] + gy
            t, j = np.nonzero((x <= hi[s, 0][:, None]) & (y <= hi[s, 1][:, None]))
            yield s[t], x[t, j], y[t, j]


def where(pieces: Iterable[tuple[np.ndarray, np.ndarray, np.ndarray]], check: Callable[[], None] = lambda: None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(place, direction, 1 where there is a surface) for each block. A piece has the places, directions and coordinates in the light picture of its triangles' corners: [triangle, 3, ...]."""
    cells = SIDE * SIDE
    acc, f = np.zeros((7, cells), np.float32), FINE // SIDE

    def add(v: np.ndarray, n: np.ndarray, t: np.ndarray, w: tuple[Any, Any, Any], cell: np.ndarray, weight: float) -> None:
        for k in range(3):
            np.add.at(acc[k], cell, (weight * (w[0] * v[t, 0, k] + w[1] * v[t, 1, k] + w[2] * v[t, 2, k])).astype(np.float32))
            np.add.at(acc[3 + k], cell, (weight * (w[0] * n[t, 0, k] + w[1] * n[t, 1, k] + w[2] * n[t, 2, k])).astype(np.float32))
        np.add.at(acc[6], cell, np.float32(weight))

    for v, n, uv in pieces:
        check()
        q = uv.astype(np.float64) * FINE - 0.5
        lo, hi = np.ceil(q.min(1) - 1e-6).astype(np.int64).clip(0, FINE - 1), np.floor(q.max(1) + 1e-6).astype(np.int64).clip(-1, FINE - 1)
        e1, e2 = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        area = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        hi[area == 0] = -1
        for t, x, y in _boxes(lo, hi, 1 << 21):
            dx, dy = x - q[t, 0, 0], y - q[t, 0, 1]
            b, c = (dx * e2[t, 1] - dy * e2[t, 0]) / area[t], (dy * e1[t, 0] - dx * e1[t, 1]) / area[t]
            m = np.flatnonzero((b >= -1e-4) & (c >= -1e-4) & (b + c <= 1.0001))
            if len(m):
                b, c = b[m], c[m]
                add(v, n, t[m], (1 - b - c, b, c), (y[m] // f) * SIDE + x[m] // f, 1.0)
        mid = (uv.mean(1) * SIDE).astype(np.int64).clip(0, SIDE - 1)
        add(v, n, np.arange(len(v)), (1 / 3, 1 / 3, 1 / 3), mid[:, 1] * SIDE + mid[:, 0], 1e-4)
    there = acc[6] > 0
    for _ in range(2):
        grid, more = there.reshape(SIDE, SIDE), []
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            more.append(np.roll(grid, (dy, dx), (0, 1)).ravel() & ~there)
        rim = more[0] | more[1] | more[2] | more[3]
        for (dy, dx), m in zip(((0, 1), (0, -1), (1, 0), (-1, 0)), more):
            to = np.flatnonzero(m)
            was = (to // SIDE - dy) % SIDE * SIDE + (to % SIDE - dx) % SIDE
            acc[:, to] += acc[:, was] / np.maximum(acc[6, was], 1e-9) * np.float32(1e-6)
        there = there | rim
    acc[:3] /= np.maximum(acc[6], 1e-12)
    acc[3:6] /= np.maximum(np.sqrt((acc[3:6] ** 2).sum(0)), 1e-20)
    return acc[:3].T.copy(), acc[3:6].T.copy(), there


class Things:
    """All triangles that can throw a shadow: [triangle, 3, 3] in inches."""

    def __init__(self, v: np.ndarray) -> None:
        self.v = v
        lo, hi = v.min(1), v.max(1)
        self.mid, self.wide = (lo + hi) / 2, np.linalg.norm(hi - lo, axis=1) / 2

    def around(self, at: np.ndarray, far: float, size: int) -> np.ndarray:
        """[how much around the lamp is left out (SKIPS), side of a cube, y, x]: how far away the first thing is."""
        at = np.asarray(at, np.float32)
        d = self.mid - at
        a = self.v[np.flatnonzero(np.einsum("ij,ij->i", d, d) < (far + self.wide) ** 2)] - at
        out = np.full((len(SKIPS), 6 * size * size), 4 * far, np.float32)
        for side in range(6):
            ax, s = side // 2, 1 - 2 * (side % 2)
            u, v = ((1, 2), (2, 0), (0, 1))[ax]
            top = (a[:, :, ax] * s).max(1)
            t = a[np.flatnonzero((top > 1e-3) & (a[:, :, u].min(1) <= top) & (a[:, :, u].max(1) >= -top) & (a[:, :, v].min(1) <= top) & (a[:, :, v].max(1) >= -top))]
            z = t[:, :, ax] * s
            front, z = z.min(1) > 1e-3, np.maximum(z, 1e-3)
            lo, hi = np.empty((len(t), 2), np.int64), np.empty((len(t), 2), np.int64)
            for i, k in enumerate((u, v)):
                q = t[:, :, k] / z
                lo[:, i] = np.ceil((np.where(front, q.min(1), -1).clip(-1, 1.1) + 1) * (size / 2) - 0.5).clip(0, size)
                hi[:, i] = np.floor((np.where(front, q.max(1), 1).clip(-1.1, 1) + 1) * (size / 2) - 0.5).clip(-1, size - 1)
            some = (hi >= lo).all(1)
            t, lo, hi = t[some][:, :, (ax, u, v)].astype(np.float64) * (s, 1, 1), lo[some], hi[some]
            if not len(t):
                continue
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            off, edges = np.einsum("ij,ij->i", n, t[:, 0]), [np.cross(t[:, i], t[:, (i + 1) % 3]) for i in range(3)]
            for i, x, y in _boxes(lo, hi, 1 << 19):
                p, q = (x + 0.5) * (2 / size) - 1, (y + 0.5) * (2 / size) - 1
                w = [e[i, 0] + p * e[i, 1] + q * e[i, 2] for e in edges]
                m = np.flatnonzero((w[0] >= 0) & (w[1] >= 0) & (w[2] >= 0) | (w[0] <= 0) & (w[1] <= 0) & (w[2] <= 0))
                i, p, q = i[m], p[m], q[m]
                turn = n[i, 0] + p * n[i, 1] + q * n[i, 2]
                turn[turn == 0] = 1e-12
                dist, cell = (off[i] / turn * np.sqrt(1 + p * p + q * q)).astype(np.float32), (side * size + y[m]) * size + x[m]
                for o, skip in zip(out, SKIPS):
                    hit = dist > skip
                    np.minimum.at(o, cell[hit], dist[hit])
        return out.reshape(len(SKIPS), 6, size, size)


def _free(cube: np.ndarray, rel: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """0 to 1 for places seen from the lamp: nothing stands in between."""
    size, rows = cube.shape[1], np.arange(len(rel))
    ax = np.abs(rel).argmax(1)
    z = rel[rows, ax]
    side, z = ax * 2 + (z < 0), np.maximum(np.abs(z), 1e-6)
    x = (rel[rows, np.array([1, 2, 0])[ax]] / z + 1) * (size / 2) - 0.5
    y = (rel[rows, np.array([2, 0, 1])[ax]] / z + 1) * (size / 2) - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy, need, out = x - x0, y - y0, dist * (1 - 3 / size) - 2, 0.0
    for i, wx in ((0, 1 - fx), (1, fx)):
        for j, wy in ((0, 1 - fy), (1, fy)):
            out = out + wx * wy * (cube[side, (y0 + j).clip(0, size - 1), (x0 + i).clip(0, size - 1)] >= need)
    return out


def shape(lamp: dict[str, Any], rel: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """0 to 1: how much of the lamp's light goes to these places, seen from the lamp."""
    ends = max(lamp["skirt"] * lamp["range"], 1e-3)
    out = ((lamp["range"] - dist) / ends).clip(0, 1)
    ahead = rel @ np.asarray(lamp["forward"], np.float32)
    if lamp["kind"] == "barn":
        b = lamp["barn"]
        wide = 1 + b["spread"] * np.maximum(ahead, 0)
        for size, shear, soft, axis in zip(b["size"], b["shear"], b["soft"], ("left", "up")):
            off = np.abs(rel @ np.asarray(lamp[axis], np.float32) - shear * (wide - 1)) / np.maximum(size * wide, 1e-3)
            out = out * ((1 - off) / max(soft, 0.02)).clip(0, 1)
        out = out * (ahead / max(b["near"] * lamp["range"], 1e-3)).clip(0, 1)
    elif lamp["outer"] < 180:
        inner, outer = math.cos(math.radians(lamp["inner"])), math.cos(math.radians(lamp["outer"]))
        x = ((ahead / np.maximum(dist, 1e-3) - outer) / max(inner - outer, 1e-3)).clip(0, 1)
        out = out * x * x * (3 - 2 * x)
    if lamp["kind"] == "rect":
        out = out * np.maximum(ahead / np.maximum(dist, 1e-3), 0)
    return out


def _one(lamp: dict[str, Any], things: Things, at: np.ndarray, facing: np.ndarray, old: np.ndarray, skip: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(which places, the light for each colour there). At places with a surface `facing` is its direction. `skip`: which of SKIPS counts; without it, what fits the light that is there."""
    here = np.asarray(lamp["at"], np.float32)
    full = KEPT * lamp["strength"] * np.asarray(lamp["color"], np.float32)
    far = lamp["range"]
    who = np.flatnonzero((np.abs(at[:, 0] - here[0]) < far) & (np.abs(at[:, 1] - here[1]) < far) & (np.abs(at[:, 2] - here[2]) < far))
    none = np.zeros(0, np.int64), np.zeros((0, 3), np.float32)
    if not len(who) or not full.any():
        return none
    rel = at[who] - here
    dist = np.maximum(np.sqrt(np.einsum("ij,ij->i", rel, rel)), 2.0)
    light = -np.einsum("ij,ij->i", rel, facing[who]) / dist
    m = np.flatnonzero((light > 0) & (dist < far))
    who, rel, dist, light = who[m], rel[m], dist[m], light[m]
    light = light * shape(lamp, rel, dist) / (dist ** 2 + (4 * np.prod(lamp["barn"]["size"]) / math.pi if lamp["kind"] == "barn" else 0))
    m = np.flatnonzero((light[:, None] * full > LEAST * old[who]).any(1))
    if not len(m):
        return none
    who, rel, dist, light = who[m], rel[m], dist[m], light[m]
    cubes = things.around(here, float(dist.max()) + 1, 128 if far < 1000 else 256)
    is_, best = old[who].sum(1), None
    for cube in cubes if skip is None else cubes[skip:skip + 1]:
        got = light * _free(cube, rel, dist)
        fits = float(np.corrcoef(np.minimum(got * full.sum(), is_), is_)[0, 1]) if got.any() and got.std() > 0 and is_.std() > 0 else -1.0
        if best is None or fits > best[0] + 0.05:
            best = fits, got
    light = best[1]
    m = np.flatnonzero((light[:, None] * full > LEAST * old[who]).any(1))
    return who[m], (light[m, None] * full).astype(np.float32)


def shares(lamps: list[dict[str, Any]], things: Things, at: np.ndarray, facing: np.ndarray, old: np.ndarray, check: Callable[[], None] = lambda: None, done: Callable[[int], None] = lambda n: None, first: int | None = None) -> tuple["Shares", dict[str, float]]:
    """The parts of all baked lamps at these places, and how well they explain the light at the `first` ones of them."""
    total, found, lock, n = np.zeros_like(old), [None] * len(lamps), threading.Lock(), 0
    large = threading.Lock()

    def work(i: int) -> None:
        nonlocal n
        check()
        if lamps[i]["baked"]:
            with large if lamps[i]["range"] > 700 else contextlib.nullcontext():
                who, light = _one(lamps[i], things, at, facing, old)
            with lock:
                total[who] += light
            found[i] = who, light
        with lock:
            n += 1
            done(n)

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        jobs = [pool.submit(work, i) for i in range(len(lamps))]
        try:
            for j in jobs:
                j.result()
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    grey, sums = old[:first].sum(1), total[:first].sum(1)
    lit = grey > 1e-4
    strong = lit & (sums > 0.5 * grey)
    ratio = np.log2(grey[strong] / sums[strong]) if strong.any() else np.zeros(1)
    said = {"all": round(float(np.minimum(total[:first], old[:first]).sum() / max(float(old[:first].sum()), 1e-9)), 3),
            "strong": round(float(strong.sum() / max(lit.sum(), 1)), 3),
            "is": round(2 ** float(np.median(ratio)), 2),
            "off": round(float(np.median(np.abs(ratio - np.median(ratio)))), 2),
            "over": round(float((lit & (sums > 1.5 * grey)).sum() / max(lit.sum(), 1)), 3)}
    keep = np.minimum(1, (1 - STAYS) * old / np.maximum(total, 1e-12))
    blocks, parts, alls, start = [], [], [], [0]
    for got in found:
        if got is not None:
            who, light = got
            light = light * keep[who]
            p, q = (np.floor((a / np.maximum(b, 1e-12)).clip(0, 1) * 255 + 0.5 * (a > 0)).clip(0, 255).astype(np.uint8) for a, b in ((light, old[who]), (light.sum(1), old[who].sum(1))))
            m = p.max(1) >= 2
            blocks.append(who[m].astype(np.uint32))
            parts.append(p[m])
            alls.append(q[m])
        start.append(sum(map(len, blocks)))
    return Shares([x["id"] for x in lamps], np.array(start), np.concatenate(blocks or [np.zeros(0, np.uint32)]), np.concatenate(parts or [np.zeros((0, 3), np.uint8)]), np.concatenate(alls or [np.zeros(0, np.uint8)])), said


def live(lamps: list[dict[str, Any]], things: Things, at: np.ndarray, facing: np.ndarray, there: np.ndarray | None = None, check: Callable[[], None] = lambda: None) -> list[tuple[np.ndarray, np.ndarray] | None]:
    """What the lamps the game shines with while playing add at these places: (which ones, the light for each colour) for each lamp, None for the others."""
    out: list[tuple[np.ndarray, np.ndarray] | None] = []
    for lamp in lamps:
        check()
        if not lamp["live"]:
            out.append(None)
            continue
        who, light = _one(lamp, things, at, facing, np.zeros_like(at), SKIPS.index(16.0))
        m = light.max(1, initial=0) > 1e-4
        if there is not None:
            m &= there[who]
        out.append((who[m], light[m]))
    return out


def turned(own: Any, want: Any) -> tuple[float, np.ndarray]:
    """(factor, rest) for a lamp with the light `own` that should give `want`, both linear: factor * own + rest * (red + green + blue of own) is what it should give."""
    c, w = np.asarray(own, np.float64), np.asarray(want, np.float64)
    if not c.max(initial=0) > 0:
        return 1.0, np.zeros(3)
    g = float((w[c > 0] / c[c > 0]).min())
    rest = w - g * c
    rest[rest < 5e-4 * c.max()] = 0
    return (g, rest / c.sum()) if rest.any() else (float(w.max() / c.max()), rest)


class Shares:
    """`ids`; lamp number i has blocks[start[i]:start[i + 1]], as many rows [red, green, blue] of parts and as many of alls, its part of the three together. Both are 0 to 255."""

    def __init__(self, ids: list[str], start: np.ndarray, blocks: np.ndarray, parts: np.ndarray, alls: np.ndarray) -> None:
        self.ids, self.start, self.blocks, self.parts, self.alls = list(ids), start.astype(np.int64), blocks, parts, alls

    def save(self, f: Path) -> None:
        with f.open("wb") as h:
            np.savez_compressed(h, ids=np.array(self.ids), start=self.start, blocks=self.blocks, parts=self.parts, alls=self.alls)

    @classmethod
    def load(cls, f: Path) -> "Shares":
        with np.load(f, allow_pickle=False) as z:
            return cls([str(x) for x in z["ids"]], z["start"], z["blocks"], z["parts"], z["alls"])

    def split(self, places: list[np.ndarray]) -> list["Shares"]:
        """One for each picture, when the places were those of several, one after the other. `places`: the blocks' numbers in each."""
        out, low = [], 0
        for who in places:
            m = (self.blocks >= low) & (self.blocks < low + len(who))
            out.append(Shares(self.ids, np.concatenate([[0], np.cumsum(m)])[self.start], who[self.blocks[m] - low].astype(np.uint32), self.parts[m], self.alls[m]))
            low += len(who)
        return out

    def count(self, uid: str) -> int:
        i = self.ids.index(uid)
        return int(self.start[i + 1] - self.start[i])

    def gains(self, lamps: dict[str, tuple[Any, Any]], count: int) -> tuple[np.ndarray, np.ndarray | None]:
        """What the light becomes when these lamps give another light, {number: (the light it has, the one it should have)}. For each [block, colour]:"""
        out, more = np.ones((count, 3), np.float32), None
        for uid, (own, want) in lamps.items():
            if uid in self.ids:
                i = self.ids.index(uid)
                s = slice(self.start[i], self.start[i + 1])
                g, rest = turned(own, want)
                out[self.blocks[s]] += self.parts[s] * np.float32((g - 1) / 255)
                if rest.any():
                    more = np.zeros((count, 3), np.float32) if more is None else more
                    more[self.blocks[s]] += self.alls[s, None] * (rest / 255).astype(np.float32)
        return out.clip(0, None, out=out), more


def probes(volumes: list[dict[str, Any]], size: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    """(place, direction) for each block of the picture with the light for heroes; its size is in pixels. Six pictures lie one above the other, one for each of AXES. Direction 0: nothing is there."""
    w, h, deep = size
    bw, bh, layers = (w + 3) // 4, (h + 3) // 4, deep // 6
    at, many = np.zeros((layers, bh, bw, 3), np.float64), np.zeros((layers, bh, bw, 1))
    for v in volumes:
        n, first = np.asarray(v["size"]), np.asarray(v["first"])
        i = np.stack(np.meshgrid(*(np.arange(k) for k in n), indexing="ij"), -1).reshape(-1, 3)
        p = (np.asarray(v["lo"]) + (i + 0.5) / n * (np.asarray(v["hi"]) - v["lo"])) @ np.asarray(v["turn"]) + v["at"]
        c = i + first
        if (c < 0).any() or (c >= (w, h, layers)).any():
            continue
        np.add.at(at, (c[:, 2], c[:, 1] // 4, c[:, 0] // 4), p)
        np.add.at(many, (c[:, 2], c[:, 1] // 4, c[:, 0] // 4), 1)
    at = (at / np.maximum(many, 1)).reshape(-1, 3).astype(np.float32)
    there = many.reshape(-1) > 0
    return np.tile(at, (6, 1)), np.repeat(AXES, len(at), 0) * np.tile(there, 6)[:, None]
