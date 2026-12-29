"""The parts of a game model that can be picked and changed one by one: a shirt, a sleeve, glasses, a buckle."""

from __future__ import annotations

import base64
import re
import zlib
from typing import Any

import numpy as np

CLOSE = 0.35
SMALL = 45.0
ALIKE = 26.0
LEVELS = ("chart", "part", "piece", "all")

Selection = dict[str, np.ndarray]


def keys(prims: list[Any]) -> list[str]:
    """A name for every primitive that is the same in the preview and in the build."""
    seen: dict[str, int] = {}
    out = []
    for p in prims:
        k = f"{p.mesh_name.split('.')[-1]}|{p.material_name.lower()}"
        seen[k] = seen.get(k, -1) + 1
        out.append(k + (f"|{seen[k]}" if seen[k] else ""))
    return out


def pack(sel: Selection) -> dict[str, dict[str, Any]]:
    return {k: {"n": len(m), "bits": base64.b64encode(zlib.compress(np.packbits(m).tobytes(), 9)).decode()} for k, m in sel.items() if m.any()}


def unpack(sel: dict[str, dict[str, Any]]) -> Selection:
    return {k: np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(s["bits"])), np.uint8), count=s["n"]).astype(bool) for k, s in (sel or {}).items()}


def groups(n: int, links: np.ndarray) -> np.ndarray:
    """Connected things: for each of `n` the smallest number it is connected with. `links`: (m, k) numbers that belong together."""
    lab = np.arange(n)
    if not len(links):
        return lab
    while True:
        low = lab[links].min(axis=1)
        new = lab.copy()
        for k in range(links.shape[1]):
            np.minimum.at(new, links[:, k], low)
        new = new[new]
        if (new == lab).all():
            return lab
        lab = new


def _same(a: np.ndarray) -> np.ndarray:
    return np.unique(a, axis=0, return_inverse=True)[1].ravel()


def _dense(a: np.ndarray) -> np.ndarray:
    return np.unique(a, return_inverse=True)[1].ravel()


def lab(rgb: np.ndarray) -> np.ndarray:
    """0..255 sRGB -> CIE Lab."""
    c = np.asarray(rgb, float) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    x = c @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T / np.array([0.9505, 1.0, 1.089])
    f = np.where(x > 0.008856, np.cbrt(x), 7.787 * x + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


class Region:
    """One primitive of the model, divided."""

    def __init__(self, key: str, p: Any) -> None:
        self.key, self.prim = key, p
        self.tri = np.asarray(p.indices).reshape(-1, 3).astype(np.int64)
        used, back = np.unique(self.tri, return_inverse=True)
        tri = back.reshape(-1, 3)
        v = p.v_rest[used].astype(np.float64)
        self.at = _same(np.round(v, 3))
        self.weld = self.at[tri]
        uv = p.uvs[used] if p.uvs is not None else np.zeros((len(v), 2))
        t = v[tri]
        self.center = t.mean(axis=1)
        self.normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        size = np.linalg.norm(self.normal, axis=1)
        self.area = size / 2
        self.normal /= np.maximum(size, 1e-12)[:, None]
        on = _same(np.concatenate([np.round(v, 3), np.round(uv, 4)], axis=1))[tri]
        a, b = uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
        on = 2 * on + (a[:, 0] * b[:, 1] < a[:, 1] * b[:, 0])[:, None]
        self.chart = _dense(groups(on.max(initial=0) + 1, on)[on[:, 0]])
        self.piece = _dense(groups(self.at.max(initial=0) + 1, self.weld)[self.weld[:, 0]])
        self.rgb = self._colors(uv[tri].mean(axis=1))
        self.part = self._parts()

    def _colors(self, uv: np.ndarray) -> np.ndarray:
        tex = self.prim.texture_rgba
        if not tex:
            return np.tile(np.array(self.prim.base_color[:3]) * 255, (len(uv), 1))
        w, h, raw = tex
        im = np.frombuffer(raw, np.uint8).reshape(h, w, 4) if isinstance(raw, (bytes, bytearray)) else np.asarray(raw).reshape(h, w, 4)
        uv = uv % 1.0
        return im[np.minimum((uv[:, 1] * h).astype(int), h - 1), np.minimum((uv[:, 0] * w).astype(int), w - 1), :3].astype(float)

    def _seams(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(pairs of charts that touch, length of their seam, length of each chart's whole edge)"""
        e = np.concatenate([self.weld[:, [0, 1]], self.weld[:, [1, 2]], self.weld[:, [2, 0]]])
        e.sort(axis=1)
        c = np.tile(self.chart, 3)
        spot = np.zeros((self.at.max(initial=0) + 1, 3))
        used = np.unique(self.tri)
        spot[self.at] = self.prim.v_rest[used]
        long = np.linalg.norm(spot[e[:, 0]] - spot[e[:, 1]], axis=1)
        num = e[:, 0] * (len(spot) + 1) + e[:, 1]
        order = np.lexsort((c, num))
        num, c, long = num[order], c[order], long[order]
        n = self.chart.max(initial=0) + 1
        inner = np.zeros(len(num), bool)
        same = (num[1:] == num[:-1]) & (c[1:] == c[:-1])
        inner[1:] |= same
        inner[:-1] |= same
        around = np.bincount(c[~inner], long[~inner], minlength=n)
        both = (num[1:] == num[:-1]) & (c[1:] != c[:-1])
        pair = c[:-1][both] * n + c[1:][both]
        ids, back = np.unique(pair, return_inverse=True)
        return np.stack([ids // n, ids % n], axis=1), np.bincount(back.ravel(), long[1:][both], minlength=len(ids)), around

    def _parts(self) -> np.ndarray:
        n = self.chart.max(initial=0) + 1
        area = np.bincount(self.chart, self.area, minlength=n)
        w = np.maximum(self.area, 1e-9)
        color = np.stack([np.bincount(self.chart, w * self.rgb[:, k], minlength=n) for k in range(3)], axis=1) / np.bincount(self.chart, w, minlength=n)[:, None]
        pairs, seam, edge = self._seams()
        boss = np.arange(n)

        def top(i: int) -> int:
            while boss[i] != i:
                boss[i] = boss[boss[i]]
                i = boss[i]
            return i

        def join(a: int, b: int) -> None:
            a, b = (a, b) if area[a] >= area[b] else (b, a)
            color[a] = (color[a] * area[a] + color[b] * area[b]) / max(area[a] + area[b], 1e-9)
            area[a] += area[b]
            boss[b] = a

        for _round in range(12):
            links: dict[tuple[int, int], float] = {}
            for (a, b), s in zip(pairs.tolist(), seam.tolist()):
                a, b = top(a), top(b)
                if a != b:
                    k = (min(a, b), max(a, b))
                    links[k] = links.get(k, 0.0) + s
            if not links:
                break
            rim = np.zeros(n)
            for (a, b), s in links.items():
                rim[a] += s
                rim[b] += s
            tone = lab(color)
            wish = []
            for (a, b), s in links.items():
                small, big = (a, b) if area[a] < area[b] else (b, a)
                gap = float(np.linalg.norm(tone[a] - tone[b]))
                share = s / max(min(max(edge[small], rim[small]), max(edge[big], rim[big])), 1e-9)
                if gap < ALIKE and share > 0.06:
                    wish.append((gap, a, b))
                elif area[small] < min(6.0, 0.08 * area[big]) and s / max(rim[small], 1e-9) > 0.55:
                    wish.append((ALIKE + gap, a, b))
            if not wish:
                break
            hit: set[int] = set()
            for _gap, a, b in sorted(wish):
                if a not in hit and b not in hit:
                    join(a, b)
                    hit |= {a, b}
        part = _dense(np.array([top(i) for i in range(n)])[self.chart])
        return self._gather(part)

    def _gather(self, part: np.ndarray) -> np.ndarray:
        """Small loose things that lie together are one: the frame, glass and arms of a pair of glasses, or the links of a chain."""
        size = np.bincount(part, self.area)
        loose = np.bincount(self.piece, self.area)[self.piece] < SMALL
        few = np.nonzero(loose & (size[part] < SMALL))[0]
        links = touching(self.prim.v_rest[self.tri[few]].reshape(-1, 3), np.repeat(part[few], 3), CLOSE)
        return _dense(groups(len(size), links)[part])

    def label(self, level: str) -> np.ndarray:
        return np.zeros(len(self.tri), int) if level == "all" else getattr(self, level)


def touching(v: np.ndarray, who: np.ndarray, gap: float) -> np.ndarray:
    """Pairs of `who` that have points within about `gap` of each other."""
    if not len(v):
        return np.zeros((0, 2), int)
    cell = np.floor(v / gap).astype(np.int64)
    rows = np.unique(np.column_stack([cell - cell.min(axis=0) + 1, who]), axis=0)
    span = rows[:, :3].max(axis=0) + 2
    num = (rows[:, 0] * span[1] + rows[:, 1]) * span[2] + rows[:, 2]
    order = np.argsort(num, kind="stable")
    num, own = num[order], rows[order, 3]
    out = [np.zeros((0, 2), int)]
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                want = num + (dx * span[1] + dy) * span[2] + dz
                a, b = np.searchsorted(num, want, "left"), np.searchsorted(num, want, "right")
                many = b - a
                i = np.repeat(np.arange(len(num)), many)
                j = np.arange(many.sum()) - np.repeat(np.cumsum(many) - many, many) + np.repeat(a, many)
                p = np.column_stack([own[i], own[j]])
                out.append(np.unique(p[p[:, 0] < p[:, 1]], axis=0))
    return np.unique(np.concatenate(out), axis=0)


class Parts:
    """Everything that can be picked on one model."""

    def __init__(self, asset: Any) -> None:
        self.asset = asset
        self.keys = keys(asset.primitives)
        self.regions = {k: Region(k, p) for k, p in zip(self.keys, asset.primitives) if len(p.indices)}

    def pick(self, key: str, face: int, level: str = "part") -> Selection:
        """What a click on this triangle means."""
        lab_ = self.regions[key].label(level)
        return {key: lab_ == lab_[face]}

    def all_parts(self) -> list[Selection]:
        """Every part, the biggest first."""
        out = []
        for k, r in self.regions.items():
            area = np.bincount(r.part, r.area)
            out += [(float(area[i]), {k: r.part == i}) for i in range(len(area))]
        return [s for _a, s in sorted(out, key=lambda x: -x[0])]

    def alike(self, sel: Selection) -> Selection:
        """The selection and every part of the same shape: the other sleeve, all the buttons."""
        out = {k: m.copy() for k, m in sel.items()}
        for k, m in sel.items():
            r = self.regions[k]
            count, area = np.bincount(r.part), np.bincount(r.part, r.area)
            inside = np.bincount(r.part, m)
            for i in np.nonzero(inside == count)[0]:
                for k2, r2 in self.regions.items():
                    if k2.split("|")[1] != k.split("|")[1]:
                        continue
                    c2, a2 = np.bincount(r2.part), np.bincount(r2.part, r2.area)
                    same = np.nonzero((np.abs(c2 - count[i]) <= 0.04 * count[i]) & (np.abs(a2 - area[i]) <= 0.08 * area[i]))[0]
                    if len(same):
                        out[k2] = out.get(k2, np.zeros(len(r2.tri), bool)) | np.isin(r2.part, same)
        return out

    def attached(self, sel: Selection) -> Selection:
        """Small loose things that sit on the selection and on nothing else as much: buttons, buckles, badges."""
        v, who, mine = [], [], []
        for k, r in self.regions.items():
            m = sel.get(k, np.zeros(len(r.tri), bool))
            size = np.bincount(r.part, r.area)
            loose = (np.bincount(r.piece, r.area)[r.piece] < SMALL) & (size[r.part] < SMALL) & ~m
            for i in np.unique(r.part[loose]):
                f = r.part == i
                if not (f & m).any():
                    mine.append((k, f))
                    v.append(r.prim.v_rest[r.tri[f]].reshape(-1, 3))
                    who.append(np.full(len(v[-1]), len(mine) + 1))
        if not mine:
            return {}
        taken = {k: np.any([f for k2, f in mine if k2 == k], axis=0) if any(k2 == k for k2, _f in mine) else np.zeros(len(r.tri), bool) for k, r in self.regions.items()}
        for k, r in self.regions.items():
            m = sel.get(k, np.zeros(len(r.tri), bool))
            for n, f in ((0, m), (1, ~m & ~taken[k])):
                if f.any():
                    pts = np.concatenate([r.prim.v_rest[r.tri[f]].reshape(-1, 3), r.center[f]])
                    v.append(pts)
                    who.append(np.full(len(pts), n))
        v, who = np.concatenate(v), np.concatenate(who)
        near = nearest_group(v[who >= 2], who[who >= 2], v[who < 2], who[who < 2], 1.2)
        out: Selection = {}
        for n, (k, f) in enumerate(mine):
            if near.get(n + 2) == 0:
                out[k] = out.get(k, np.zeros(len(f), bool)) | f
        return out

    def points(self, sel: Selection) -> np.ndarray:
        return np.concatenate([self.regions[k].prim.v_rest[self.regions[k].tri[m]].reshape(-1, 3) for k, m in sel.items() if m.any()] or [np.zeros((0, 3))]).astype(float)

    def valid(self, sel: dict[str, dict[str, Any]]) -> Selection:
        """A kept selection, without what a game update has changed since."""
        return {k: m for k, m in unpack(sel).items() if k in self.regions and len(self.regions[k].tri) == len(m)}

    def name(self, sel: Selection) -> str:
        """A name to begin with: the colour and where on the body it is."""
        weights = np.zeros(len(self.asset.skeleton.bones))
        rgb, area = np.zeros(3), 0.0
        for k, m in sel.items():
            r = self.regions[k]
            if m.any():
                a = r.area[m] + 1e-9
                rgb += (r.rgb[m] * a[:, None]).sum(axis=0)
                area += a.sum()
                t = r.tri[m]
                j, w = r.prim.joint_indices[t], r.prim.joint_weights[t] * a[:, None, None]
                np.add.at(weights, j.ravel(), w.ravel())
        if not area:
            return "Part"
        place: dict[str, float] = {}
        for i, w in enumerate(weights):
            if w > 0:
                n = self._place(i)
                place[n] = place.get(n, 0.0) + float(w)
        return f"{color_name(rgb / area)} part, {max(place, key=place.get)}"

    def _place(self, bone: int) -> str:
        bones = self.asset.skeleton.bones
        while bone >= 0:
            n = bones[bone].name.lower()
            side = "left " if re.search(r"(_l|_l_\w+|_left)$|^l_", n) else "right " if re.search(r"(_r|_r_\w+|_right)$|^r_", n) else ""
            for words, place in PLACES:
                if any(w in n for w in words):
                    return side + place if place in SIDED else place
            bone = bones[bone].parent
        return "body"


PLACES = ((("weapon", "gun"), "weapon"), (("hand", "finger", "thumb", "wrist"), "hand"), (("elbow", "forearm", "arm_lower"), "forearm"),
          (("arm_upper", "shoulder", "clavicle"), "arm"), (("head", "jaw", "eye", "hair", "brow", "lip"), "head"), (("neck",), "neck"),
          (("ankle", "ball", "toe", "foot"), "foot"), (("knee", "leg_lower"), "lower leg"), (("leg_upper", "hip", "thigh"), "leg"),
          (("spine", "chest"), "chest"), (("pelvis",), "waist"))
SIDED = {"hand", "forearm", "arm", "foot", "lower leg", "leg"}
COLORS = {"Black": (22, 22, 24), "Dark grey": (62, 62, 64), "Grey": (120, 120, 122), "Light grey": (180, 180, 180), "White": (240, 240, 240), "Brown": (92, 62, 40),
          "Beige": (205, 180, 145), "Skin-coloured": (196, 148, 125), "Red": (175, 35, 35), "Orange": (215, 125, 30), "Yellow": (225, 200, 60), "Green": (60, 120, 60),
          "Teal": (40, 125, 125), "Blue": (50, 80, 165), "Dark blue": (28, 34, 66), "Purple": (105, 60, 130), "Pink": (215, 120, 165), "Dark red": (85, 24, 24),
          "Dark green": (35, 55, 38), "Gold": (170, 130, 60)}


def color_name(rgb: np.ndarray) -> str:
    d = np.linalg.norm(lab(np.array(list(COLORS.values()))) - lab(rgb), axis=1)
    return list(COLORS)[int(d.argmin())]


def nearest_group(v: np.ndarray, who: np.ndarray, others: np.ndarray, group: np.ndarray, reach: float) -> dict[int, int]:
    """For every `who` the group whose points are closest to its own on the whole; groups further than `reach` don't count."""
    out: dict[int, int] = {}
    order = np.argsort(others[:, 2], kind="stable")
    others, group = others[order], group[order]
    for w in np.unique(who):
        p = v[who == w]
        if len(p) > 120:
            p = p[np.linspace(0, len(p) - 1, 120).astype(int)]
        a, b = np.searchsorted(others[:, 2], [p[:, 2].min() - reach, p[:, 2].max() + reach])
        o, g = others[a:b], group[a:b]
        lo, hi = p.min(axis=0) - reach, p.max(axis=0) + reach
        near = ((o >= lo) & (o <= hi)).all(axis=1)
        o, g = o[near], g[near]
        if not len(o):
            continue
        d = np.sqrt(((p[:, None] - o[None]) ** 2).sum(axis=2))
        far = {int(n): float(np.sort(d[:, g == n].min(axis=1))[: max(1, len(p) // 3)].mean()) for n in np.unique(g)}
        best = min(far, key=far.get)
        if far[best] <= reach:
            out[int(w)] = best
    return out
