"""Changes to single parts of a model. The preview and the build both start from the same plan, so they agree triangle by triangle."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image

import dmx_mesh
import model_parts
import surface_print

if TYPE_CHECKING:
    from modkit import Compiler, Game

OWN = "own:"
LOOKS = ("color", "picture", "prints")
MOVES = ("move", "turn", "size")


def has_look(e: dict[str, Any]) -> bool:
    return any(e.get(k) for k in LOOKS)


def layered(stack: list[dict[str, Any]]) -> dict[str, Any]:
    """The look of triangles that belong to several parts, given from the largest to the smallest."""
    out: dict[str, Any] = {"id": stack[-1]["id"], "name": stack[-1].get("name")}
    for p in stack:
        out.update({k: p[k] for k in ("color", "picture") if p.get(k)})
        if p.get("prints"):
            out["prints"] = [*out.get("prints", []), *p["prints"]]
    return out


def changes(p: dict[str, Any]) -> bool:
    return bool(p.get("hide") or p.get("model") or p.get("swing") or has_look(p) or any(p.get(k) for k in MOVES))


def swing_of(p: dict[str, Any]) -> dict[str, Any] | None:
    """How a part swings, as the build and the preview hang it on its triangles (d["swing"], see cloth_build.swing_parts); None when it doesn't."""
    s = p.get("swing")
    if not s:
        return None
    return {"id": p["id"], "name": p.get("name") or "This part", "loose": float(s.get("loose", 0.35)), "held": s.get("held") or "top"}


def files(e: dict[str, Any]) -> list[str]:
    """Imported files the parts of a model edit are made from."""
    out = []
    for p in e.get("parts") or []:
        out += [p.get("picture"), (p.get("model") or {}).get("file"), *(q.get("file") for q in p.get("prints") or [])]
    for m in (e.get("under") or {}).values() if e.get("type") == "model" else ():
        out += (m.get("textures") or {}).values()
    return [f for f in out if f]


def is_own(p: dict[str, Any]) -> bool:
    """This part is a piece of the user's own body."""
    return any(k.startswith(OWN) for k in p.get("sel") or {})


def with_own(parts: model_parts.Parts, source: Any, hero: Any, e: dict[str, Any]) -> model_parts.Parts:
    """`parts` and the pieces of the body in the edit. They stand where the body is before the sliders move and resize it, so a picture on one"""
    import copy

    import model_swap
    kind, prims = model_swap.fit(source, hero, {k: v for k, v in e.items() if k not in ("scale", "offset", "turn", "parts")}, e.get("replace"))
    skins = {} if e.get("own_materials") else {model_swap.material_slug(p.material_name) for p in hero.primitives} - model_swap.in_points(hero)
    out, seen = copy.copy(parts), {}
    out.regions, out.own, out.kind = dict(parts.regions), [], kind
    body = model_swap.shown(source, e)
    out.told = model_swap.told(body) if model_swap.heavy(body, e) else None
    for p, d in zip(model_swap.preview_asset(type(hero)("", hero.skeleton, []), prims, []).primitives, prims):
        k = f"{OWN}{p.mesh_name.replace('|', '_')}|{p.material_name.lower().replace('|', '_')}"
        seen[k] = seen.get(k, -1) + 1
        p.key = k + (f"|{seen[k]}" if seen[k] else "")
        r = out.regions[p.key] = model_parts.Region(p.key, p)
        name = model_swap._own_name(p.material_name, skins, kind)
        r.skin = name if name in skins else ""
        r.lighter = d["lighter"]
        out.own.append(p.key)
    return out


def own_space(kind: str, e: dict[str, Any]) -> np.ndarray:
    """From where the pieces of the user's own body are picked and measured to how the sliders of the whole body turn and size them (3 x 3)."""
    return (turned([0, 0, float(e.get("turn") or 0)]) if kind == "loose" else np.eye(3)) * float(e.get("scale") or 1)


def own_stand(kind: str, e: dict[str, Any], pairs: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    """`own_space` and how far the body was moved. `pairs`: (points as `with_own` has them, the same points where the body stands) of its pieces."""
    m = own_space(kind, e)
    return m, np.concatenate([now - rest @ m.T for rest, now in pairs]).astype(float).mean(axis=0)


def moved_own(v: np.ndarray, n: np.ndarray, rest: np.ndarray, move: Any, space: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Points and normals of a piece of that body after its own move. `v`, `n`: where the body stands now; `rest`: the same points as `with_own` has them."""
    m, off = move
    v = v + (rest @ m.T + off - rest) @ space.T
    turn = space / max(1e-9, float(np.cbrt(np.linalg.det(space))))
    n = n @ turn @ np.linalg.inv(m) @ turn.T
    return v.astype(np.float32), (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)).astype(np.float32)


def own_picture(p: Any) -> np.ndarray:
    """What a piece of the user's own body looks like, (h, w, 4): its picture in the colour the material gives it, or that colour alone."""
    tint = np.clip(np.array(p.base_color[:3], float), 0, 1) ** (1 / 2.2)
    if p.texture_rgba is None:
        return np.tile(np.array([*(int(255 * c + 0.5) for c in tint), 255], np.uint8), (4, 4, 1))
    w, h, raw = p.texture_rgba
    out = np.frombuffer(raw, np.uint8).reshape(h, w, 4) if isinstance(raw, (bytes, bytearray)) else np.asarray(raw)
    return out if (tint > 0.999).all() else (out * [*tint, 1.0]).astype(np.uint8)


def dressed(plan: "Plan", prims: list[dict[str, Any]], open_file: Any, space: np.ndarray) -> list[dict[str, Any]]:
    """The pieces of the user's own body as `model_swap.fit` gives them, divided where a part has a look of its own. A part that uses the hero's"""
    out = []
    for key, d in zip(plan.parts.own, prims):
        if key not in plan.groups:
            out.append(d)
            continue
        r = plan.parts.regions[key]

        def cut(faces: np.ndarray, uv: np.ndarray | None) -> dict[str, Any]:
            corners, back, uvs = _corners(r.tri[faces], d["uv"], uv)
            return {**d, "v": d["v"][corners], "n": d["n"][corners], "uv": uvs, "j": d["j"][corners], "w": d["w"][corners], "idx": back}  # noqa: B023

        if plan.rest[key].any():
            out.append(cut(plan.rest[key], None))
        for g in plan.groups[key]:
            if g.gone:
                continue
            new = cut(g.faces, plan.uv(g))
            if g.swing:
                new["swing"] = g.swing
            if g.move is not None:
                corners = _corners(r.tri[g.faces], d["uv"], plan.uv(g))[0]
                new["v"], new["n"] = moved_own(new["v"], new["n"], r.prim.v_rest[corners], g.move, space)
            if not g.look:
                out.append(new)
                continue
            if r.skin:
                new["dress"] = g.look
            else:
                import anim_tex
                import modkit
                anim_files = anim_tex.part_animated_files(g.look.part, modkit.source_path)
                if anim_files:
                    loaded = {f: anim_tex.load_frames(modkit.source_path(f), max_frames=16, max_side=512) for f in dict.fromkeys(anim_files)}
                    max_n = max(len(v[0]) for v in loaded.values())
                    cols, rows = anim_tex.choose_grid(min(16, max_n))
                    k_cells = cols * rows
                    fps = max(v[1] for v in loaded.values())
                    eff_fps = fps * (k_cells / max(1, max_n))
                    tile_lim = 2048 // max(cols, rows)
                    own_bg = own_picture(r.prim)
                    painted = []
                    for k in range(k_cells):
                        def open_k(f: str, _k: int = k) -> Image.Image:
                            if f in loaded:
                                fs = loaded[f][0]
                                return fs[int(_k * len(fs) / k_cells)]
                            return open_file(f)
                        painted.append(Image.fromarray(g.look.paint(g.look.part, own_bg, open_k, tile_lim)))
                    atlas, cols, rows, eff_fps = anim_tex.pack_flipbook(painted, eff_fps, max_atlas=2048, cols_rows=(cols, rows))
                    new |= {"material": f"{d['material']}_{g.look.name}", "texture": (atlas.width, atlas.height, atlas.tobytes()),
                            "color": (1.0, 1.0, 1.0, 1.0), "surface": g.look.surface(d.get("surface") or {}),
                            "flipbook": (cols, rows, eff_fps)}
                else:
                    pic = np.ascontiguousarray(g.look.paint(g.look.part, own_picture(r.prim), open_file, 2048))
                    new |= {"material": f"{d['material']}_{g.look.name}", "texture": (pic.shape[1], pic.shape[0], pic.tobytes()), "color": (1.0, 1.0, 1.0, 1.0),
                            "surface": g.look.surface(d.get("surface") or {})}
            out.append(new)
    return out


def carry(edits: list[dict[str, Any]], old: model_parts.Parts, new: model_parts.Parts, all_there: bool = False) -> tuple[list[dict[str, Any]], list[str]]:
    """(the parts on another version of the user's own body, names of those that have no place there). Pictures and colours stay where they are"""
    keys = [k for k in old.regions if k.startswith(OWN)]
    if not keys:
        return [p for p in edits if not is_own(p)], [p.get("name") or "A part" for p in edits if is_own(p)]
    start = dict(zip(keys, np.cumsum([0, *(len(old.regions[k].tri) for k in keys)])))
    center, normal = (np.concatenate([getattr(old.regions[k], a) for k in keys]) for a in ("center", "normal"))
    near: dict[str, np.ndarray] = {}
    for k in new.regions:
        if k.startswith(OWN):
            r, o = new.regions[k], old.regions.get(k)
            if o and np.array_equal(o.tri, r.tri):
                near[k] = start[k] + np.arange(len(r.tri))
            else:
                pick = np.arange(start[k], start[k] + len(o.tri)) if o else np.arange(len(center))
                near[k] = pick[_closest(r.center, r.normal, center[pick], normal[pick])]
    out, lost = [], []
    for p in edits:
        if not is_own(p):
            out.append(p)
            continue
        on = np.zeros(len(center), bool)
        for k, m in old.valid(p["sel"]).items():
            if k in start:
                on[start[k]:start[k] + len(m)] = m
        sel = {k: m for k, i in near.items() if (m := on[i]).any()}
        gone = {k: s for k, s in p["sel"].items() if k not in new.regions} if all_there else {}
        if not sel:
            (out.append(p) if gone else lost.append(p.get("name") or "A part"))
            continue
        q = {**p, "sel": {**model_parts.pack(sel), **gone}}
        if p.get("prints"):
            tri = np.concatenate([new.regions[k].prim.v_rest[new.regions[k].tri[m]] for k, m in sel.items()]).astype(float)
            was = np.concatenate([near[k][m] for k, m in sel.items()])
            to = [np.concatenate([getattr(new.regions[k], a)[m] for k, m in sel.items()]) for a in ("center", "normal", "area")]
            k = math.sqrt(to[2].sum() / max(np.concatenate([old.regions[k].area for k in keys])[on].sum(), 1e-9))
            q["prints"] = [_moved_print(x, tri, was, to, center, normal, on, k if not 0.8 < k < 1.25 else 1.0) for x in p["prints"]]
        out.append(q)
    return out, lost


def relight(edits: list[dict[str, Any]], old: model_parts.Parts, new: model_parts.Parts) -> list[dict[str, Any]]:
    """The parts when other pieces of the same body are on, or it keeps all its points or not: a model that is made lighter has other triangles then."""
    out = []
    for p in edits:
        if not is_own(p):
            out.append(p)
            continue
        sel = dict(p["sel"])
        for k, m in model_parts.unpack({k: s for k, s in sel.items() if k.startswith(OWN)}).items():
            was, now = old.regions.get(k), new.regions.get(k)
            count = next((len(r.lighter[1].indices) // 3 if r.lighter else len(r.tri) for r in (was, now) if r), 0)
            if was and was.lighter and len(m) == len(was.tri):
                if now and now.lighter and np.array_equal(was.lighter[0], now.lighter[0]):
                    continue
                m = _in_file(*was.lighter, m)
            elif len(m) != count:
                continue
            if now and now.lighter:
                m = m[now.lighter[0]]
            sel.pop(k)
            sel.update(model_parts.pack({k: m}))
        out.append({**p, "sel": sel} if sel else p)
    return out


def _in_file(left: np.ndarray, p: Any, m: np.ndarray) -> np.ndarray:
    """What was picked among the triangles that are `left` of a primitive, on all it had: the ones that went belong to what lies around them."""
    tri = p.indices.reshape(-1, 3).astype(np.int64)
    mine = np.full(len(tri), -1.0)
    mine[left] = m
    for corner in (tri, np.unique(np.round(p.v_rest, 3), axis=0, return_inverse=True)[1].reshape(-1)[tri]):
        n = int(corner.max()) + 1
        while (open_ := np.nonzero(mine < 0)[0]).size:
            known = np.nonzero(mine >= 0)[0]
            many = np.bincount(corner[known].reshape(-1), minlength=n)
            yes = np.bincount(corner[known].reshape(-1), np.repeat(mine[known], 3), minlength=n)
            c = corner[open_]
            seen = many[c].sum(1)
            if not seen.any():
                break
            mine[open_[seen > 0]] = (yes[c].sum(1) >= 0.5 * seen)[seen > 0]
    if (open_ := np.nonzero(mine < 0)[0]).size:
        t = p.v_rest[tri].astype(float)
        f = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-12)
        mine[open_] = m[_closest(t[open_].mean(1), f[open_], t[left].mean(1), f[left])]
    return mine > 0


def _closest(v: np.ndarray, n: np.ndarray, others: np.ndarray, facing: np.ndarray) -> np.ndarray:
    """For every point the nearest of the others that faces the same way."""
    pick = np.random.default_rng(1).choice(len(others), 20000, replace=False) if len(others) > 20000 else np.arange(len(others))
    o, f, out = others[pick].astype(np.float32), facing[pick].astype(np.float32), []
    v, n = v.astype(np.float32), n.astype(np.float32)
    for s in range(0, len(v), 1024):
        d = ((v[s:s + 1024] ** 2).sum(1)[:, None] + (o ** 2).sum(1) - 2 * v[s:s + 1024] @ o.T) + 4 * (1 - n[s:s + 1024] @ f.T)
        out.append(d.argmin(axis=1))
    return pick[np.concatenate(out)] if out else np.zeros(0, int)


def _moved_print(q: dict[str, Any], tri: np.ndarray, was: np.ndarray, to: list[np.ndarray], center: np.ndarray, normal: np.ndarray, on: np.ndarray, k: float) -> dict[str, Any]:
    """A picture on the changed surface. `was`: for each of its triangles `tri` the one of the older surface it stands for."""
    at, way = surface_print.spot(q), surface_print.basis(q)[2]
    mine = np.nonzero(on)[0]
    i = mine[(((center[mine] - at) ** 2).sum(axis=1) + 4 * (1 - normal[mine] @ way)).argmin()]
    same = np.nonzero(was == i)[0]
    if len(same):
        at = at + to[0][same].mean(axis=0) - center[i]
    points = _on_triangles(at, tri)
    j = (np.linalg.norm(points - at, axis=1) + 2 * (1 - to[1] @ way)).argmin()
    return {**{key: v for key, v in q.items() if key != "move"}, "at": [round(float(x), 3) for x in points[j]], "width": round(float(q.get("width") or 6) * k, 2)}


def _on_triangles(p: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """The point of each triangle that is closest to `p`."""
    best, far = tri[:, 0].copy(), np.full(len(tri), np.inf)
    for a, b in ((0, 1), (1, 2), (2, 0)):
        e = tri[:, b] - tri[:, a]
        t = np.clip(((p - tri[:, a]) * e).sum(1) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
        at = tri[:, a] + e * t[:, None]
        d = ((at - p) ** 2).sum(1)
        best[d < far], far = at[d < far], np.minimum(d, far)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    flat = p - n * ((p - tri[:, 0]) * n).sum(1, keepdims=True)
    inside = np.all([(np.cross(tri[:, b] - tri[:, a], flat - tri[:, a]) * n).sum(1) >= 0 for a, b in ((0, 1), (1, 2), (2, 0))], axis=0)
    best[inside] = flat[inside]
    return best


def turned(deg: Any) -> np.ndarray:
    x, y, z = np.radians(np.asarray(deg or [0, 0, 0], float))
    rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def middle(pts: np.ndarray) -> np.ndarray:
    return (pts.min(axis=0) + pts.max(axis=0)) / 2 if len(pts) else np.zeros(3)


def matrix(e: dict[str, Any], pivot: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """(3x3, offset) of a part that was moved, turned or resized."""
    if not any(e.get(k) for k in MOVES) and not e.get("_held"):
        return None
    m = turned(e.get("turn")) @ np.diag(np.maximum(np.asarray(e.get("size") or [1, 1, 1], float), 0.01))
    return m, pivot + np.asarray(e.get("move") or [0, 0, 0], float) - m @ pivot


class Group:
    """Triangles of one primitive that get the same treatment."""

    def __init__(self, key: str, faces: np.ndarray, move: Any, look: "Dress | None", swing: dict[str, Any] | None = None, gone: bool = False) -> None:
        """`gone`: they are hidden or replaced, and nothing else counts. `swing`: see swing_of; a group may have nothing but that."""
        self.key, self.faces, self.move, self.look, self.swing, self.gone = key, faces, move, look, swing, gone


class Dress:
    """The own material of a part on one primitive."""

    def __init__(self, region: model_parts.Region, stack: list[dict[str, Any]], faces: np.ndarray) -> None:
        """`stack`: the parts whose look it has, the largest first."""
        self.region, self.part, self.faces = region, layered(stack), faces
        self.ids = [p["id"] for p in stack]
        self.id = "+".join(self.ids)
        p, tri = region.prim, region.tri[faces]
        uv = p.uvs[tri].astype(float) if p.uvs is not None else np.zeros((len(tri), 3, 2))
        self.layout = surface_print.Layout(uv, region.chart[faces], p.v_rest[tri].astype(float) if self.part.get("prints") else None)
        if self.layout.poor and self.part.get("prints") and getattr(region, "skin", None) == "":
            self.layout = surface_print.Unwrapped(uv, p.v_rest[tri].astype(float))
        self.uv = self.layout.uv(uv)
        self.name = f"{re.sub(r'[^a-z0-9]+', '', str(self.part['id']).lower())}_{hashlib.sha1((region.key + "+".join(self.ids[:-1])).encode()).hexdigest()[:4]}"
        self._canvas: dict[tuple[int, int], surface_print.Canvas] = {}

    def size(self, w: int, h: int, limit: int, sharp: bool) -> tuple[int, int]:
        """Of the part's texture, made from an original of w x h."""
        lay = self.layout
        w, h = w * lay.span[0] * lay.nx, h * lay.span[1] * lay.ny
        k = max(1.0, min(limit, 2048) / max(w, h)) if sharp else 1.0
        return tuple(int(min(limit, max(4, 2 ** round(np.log2(max(4.0, s * k)))))) for s in (w, h))

    def surface(self, look: dict[str, Any]) -> dict[str, Any]:
        """Bumps, shine and glow of an import (see model_swap.surface_of) in the part's own layout."""
        if not self.layout.changed:
            return look
        lay = lambda x: self.layout.picture(x) if isinstance(x, np.ndarray) else (self.layout.picture(x[0]), x[1]) if isinstance(x, tuple) else x  # noqa: E731
        return {k: lay(x) for k, x in look.items() if k != "normal" or isinstance(self.layout, surface_print.Layout)}

    def canvas(self, w: int, h: int) -> surface_print.Canvas:
        if (w, h) not in self._canvas:
            p, tri = self.region.prim, self.region.tri[self.faces]
            if len(self._canvas) > 1:
                self._canvas.pop(next(iter(self._canvas)))
            self._canvas[w, h] = surface_print.Canvas(self.uv, p.v_rest[tri].astype(float), p.n_rest[tri].astype(float), w, h)
        return self._canvas[w, h]

    def paint(self, part: dict[str, Any], base: np.ndarray, open_file: Any, limit: int) -> np.ndarray:
        """`part`: as it is now; `base`: the colour picture of the original (h, w, 4). `open_file` gives the picture of an imported file."""
        import modkit
        if f := part.get("picture"):
            own = open_file(f).convert("RGBA")
            a = np.asarray(own)
            if a[..., 3].min(initial=255) == 255:
                own.putalpha(Image.fromarray(base[..., 3]).resize(own.size))
            base = np.asarray(own)
        prints = [(p, open_file(p["file"])) for p in part.get("prints") or [] if p.get("on", True)]
        w, h = self.size(base.shape[1], base.shape[0], limit, bool(prints))
        out = self.layout.picture(base)
        if out.shape[:2] != (h, w):
            out = np.asarray(modkit.resize(Image.fromarray(out), (w, h)))
        out = modkit.recolor(out, part.get("color") or {})
        return surface_print.paint(self.canvas(w, h), out, prints) if prints else out


class Plan:
    """What happens to every triangle of a model."""

    def __init__(self, parts: model_parts.Parts, edits: list[dict[str, Any]], lost: Any = (), old: "Plan | None" = None) -> None:
        """`lost`: mesh parts that aren't there any more anyway. `old`: an earlier plan whose textures can be used again."""
        self.parts, self.lost = parts, set(lost)
        self.dresses: list[Dress] = []
        self.models: list[tuple[dict[str, Any], model_parts.Selection]] = []
        self.missing: list[str] = []
        known = {d.stamp: d for d in old.dresses} if old else {}
        edits = [e for e in edits if e.get("on", True)]
        n = {k: len(r.tri) for k, r in parts.regions.items() if model_parts_base(k) not in lost}
        gone = {k: np.zeros(c, bool) for k, c in n.items()}
        mover, look, swinger = ({k: np.full(c, -1) for k, c in n.items()} for _ in range(3))
        stacks: list[tuple[int, ...]] = []
        moves: dict[int, Any] = {}
        for i, e in sorted(enumerate(edits), key=lambda x: -sum(int(m.sum()) for m in model_parts.unpack(x[1].get("sel") or {}).values())):
            sel = parts.valid(e.get("sel") or {})
            if len(sel) < len(e.get("sel") or {}) and not is_own(e):
                self.missing.append(e.get("name") or "A part")
            here = {k: m for k, m in sel.items() if k in n}
            along = [(k, m) for s in (here, parts.valid(e.get("with") or {})) for k, m in s.items() if k in n]
            moves[i] = matrix(e, middle(parts.points(sel))) if along else None
            swap = e.get("model")
            if swap:
                self.models.append((e, sel))
            for k, m in along:
                if e.get("hide") or (swap and not swap.get("add")):
                    gone[k] |= m
                if moves[i]:
                    mover[k][m] = i
                if e.get("swing") and not swap and k.startswith(OWN):
                    swinger[k][m] = i
            if has_look(e):
                for k, m in here.items():
                    for old_ in np.unique(look[k][m]).tolist():
                        new = (*(stacks[old_] if old_ >= 0 else ()), i)
                        if new not in stacks:
                            stacks.append(new)
                        look[k][m & (look[k] == old_)] = stacks.index(new)
        self.groups: dict[str, list[Group]] = {}
        self.rest: dict[str, np.ndarray] = {}
        for k in n:
            if not (gone[k].any() or (mover[k] >= 0).any() or (look[k] >= 0).any() or (swinger[k] >= 0).any()):
                continue
            out = [Group(k, gone[k], None, None, gone=True)] if gone[k].any() else []
            for a, b, c in np.unique(np.column_stack([mover[k], look[k], swinger[k]])[~gone[k]], axis=0).tolist():
                if a < 0 and b < 0 and c < 0:
                    continue
                dress = next((d for d in self.dresses if d.region.key == k and d.stack == b), None) if b >= 0 else None
                if b >= 0 and dress is None:
                    faces = (look[k] == b) & ~gone[k]
                    stack = [edits[i] for i in stacks[b]]
                    stamp = (k, tuple(p["id"] for p in stack), bool(layered(stack).get("prints")), faces.tobytes())
                    dress = known.get(stamp) or Dress(parts.regions[k], stack, faces)
                    dress.stamp, dress.stack, dress.part = stamp, b, layered(stack)
                    self.dresses.append(dress)
                out.append(Group(k, (mover[k] == a) & (look[k] == b) & (swinger[k] == c) & ~gone[k], moves[a] if a >= 0 else None, dress, swing_of(edits[c]) if c >= 0 else None))
            self.groups[k] = out
            self.rest[k] = ~gone[k] & (mover[k] < 0) & (look[k] < 0) & (swinger[k] < 0)

    def uv(self, g: Group) -> np.ndarray | None:
        return g.look.uv[g.faces[g.look.faces]] if g.look and g.look.layout.changed else None

    def standing(self) -> np.ndarray:
        """Points of the game's own model as it is still shown after all this, (n, 3). Beside them there are only the user's own pieces and the added models."""
        out = [np.zeros((0, 3))]
        for k, r in self.parts.regions.items():
            if k.startswith(OWN) or not r.prim.shown or r.prim.is_default_prop or model_parts_base(k) in self.lost:
                continue
            left = np.ones(len(r.tri), bool)
            for g in self.groups.get(k, []):
                if g.gone or g.move is not None:
                    left &= ~g.faces
                if g.move is not None:
                    out.append(r.prim.v_rest[np.unique(r.tri[g.faces])] @ g.move[0].T + g.move[1])
            out.append(r.prim.v_rest[np.unique(r.tri[left])])
        return np.concatenate(out).astype(float)


def model_parts_base(key: str) -> str:
    import model_swap
    return model_swap.base_part(key.split("|")[0])


def shape_key(edits: list[dict[str, Any]]) -> str:
    """Changes when the geometry of the preview has to be made again, and not for colours and pictures."""
    return json.dumps([{**{k: v for k, v in e.items() if k in ("id", "sel", "with", "hide", "model", "swing", "_held", *MOVES)}, "look": has_look(e), "print": bool(e.get("prints"))} for e in edits if e.get("on", True)], sort_keys=True)


def _corners(part: np.ndarray, uvs: np.ndarray | None, uv: np.ndarray | None) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """(the vertices some triangles need, the triangles counted in them, their places on the texture). `uv`: a new place for every corner."""
    if uv is None:
        corners, back = np.unique(part, return_inverse=True)
        return corners, back.reshape(-1, 3), uvs[corners] if uvs is not None else None
    flat, corners = uv.reshape(-1, 2), part.reshape(-1)
    _u, first, back = np.unique(np.column_stack([corners, np.round(flat * 65536)]), axis=0, return_index=True, return_inverse=True)
    return corners[first], back.reshape(-1, 3), flat[first].astype(np.float32)


def split(p: Any, tri: np.ndarray, faces: np.ndarray, move: Any, uv: np.ndarray | None) -> Any:
    """A primitive of its own from some triangles of one."""
    from dataclasses import replace
    corners, back, uvs = _corners(tri[faces], p.uvs, uv)
    v, n = p.v_rest[corners], p.n_rest[corners]
    if move:
        m, off = move
        v = (v @ m.T + off).astype(np.float32)
        n = n @ np.linalg.inv(m)
        n = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)).astype(np.float32)
    q = replace(p, gl_tex_id=0, faces=np.nonzero(faces)[0], v_rest=np.ascontiguousarray(v), n_rest=np.ascontiguousarray(n), uvs=None if uvs is None else np.ascontiguousarray(uvs),
                indices=np.ascontiguousarray(back.reshape(-1), np.uint32), joint_indices=np.ascontiguousarray(p.joint_indices[corners]), joint_weights=np.ascontiguousarray(p.joint_weights[corners]),
                vcolors=None if p.vcolors is None else np.ascontiguousarray(p.vcolors[corners]))
    return q


def box(prims: list[Any]) -> list[list[float]]:
    from model_base import measured
    return [x.tolist() for x in measured(prims)]


def again(how: dict[str, Any], old: Any, new: Any) -> dict[str, Any]:
    """Another version of the model that is there: keeps its settings, and its place and size are measured on the first one."""
    import accessories
    out = {k: v for k, v in how.items() if k != "skip"}
    pieces = [p for p in old.primitives if p.mesh_name not in (how.get("skip") or [])] or old.primitives
    a, b = (np.ptp(np.array(box(list(p))), axis=0).max() for p in (pieces, new.primitives))
    if not 0.2 < b / max(a, 1e-6) < 5:
        return {k: v for k, v in out.items() if k not in ("box", "from")} if not how.get("spot") else {**out, "from": accessories.measure(new.primitives, how["spot"])}
    if how.get("spot"):
        return out if out.get("from") else {**out, "from": accessories._middle(pieces, how["spot"])}
    return out if out.get("box") else {**out, "box": box(pieces)}


def angles(m: np.ndarray) -> list[float]:
    """The `turned` that gives this rotation."""
    y = np.arcsin(np.clip(-m[2, 0], -1, 1))
    x, z = np.arctan2(m[2, 1], m[2, 2]), np.arctan2(m[1, 0], m[0, 0])
    return [round(float(np.degrees(a)), 1) for a in (x, y, z)]


def place_model(source: Any, hero: Any, parts: model_parts.Parts, e: dict[str, Any], sel: model_parts.Selection, body: Any = None,
                stand: Any = None) -> list[dict[str, Any]]:
    """The primitives of an imported model where the part is, in the form `model_swap.fit` gives them. `body`: the measures of the user's own body."""
    import model_swap
    how = e["model"]
    if not (prims := model_swap.shown(source, how)):
        raise model_swap._err("Every piece of this model is turned off.")
    prims, _told = model_swap.light(prims, how)
    if how.get("spot") and not how.get("exact"):
        import accessories
        return accessories.place(prims, hero, how, turned, body)
    kind = "native" if how.get("exact") else model_swap.classify(source, hero)[0]
    pts = parts.points(sel)
    moved = matrix({k: e.get(k) for k in MOVES}, middle(pts)) if len(pts) else None
    if moved:
        pts = pts @ moved[0].T + moved[1]
    if not len(pts):
        pts = np.concatenate([p.v_rest for p in hero.primitives if p.shown and not p.is_default_prop] or [hero.primitives[0].v_rest]).astype(float)
    if kind == "native":
        out = model_swap.fit(source, hero, {"skip": how.get("skip"), "all_points": how.get("all_points"), "fit": "native", "own_materials": True})[1]
        pivot, size, mid = middle(np.concatenate([d["v"] for d in out])), 1.0, None
        mid = pivot
    else:
        lo, hi = (np.array(x, float) for x in how.get("box") or box(prims))
        plo, phi = pts.min(axis=0), pts.max(axis=0)
        if how.get("add"):
            size = max(phi[0] - plo[0], phi[1] - plo[1]) / max(hi[0] - lo[0], hi[1] - lo[1], 1e-6)
            mid = np.array([*(lo + hi)[:2] / 2, lo[2]])
            pivot = np.array([*(plo + phi)[:2] / 2, phi[2] - 0.12 * (phi[2] - plo[2])])
        else:
            size, mid, pivot = float(np.linalg.norm(phi - plo) / max(np.linalg.norm(hi - lo), 1e-6)), (lo + hi) / 2, (plo + phi) / 2
        out = [model_swap._prim(p, p.v_rest.astype(float), p.n_rest.astype(float), p.joint_indices, p.joint_weights) for p in prims]
    factor = np.asarray(how.get("size") or [1, 1, 1], float)
    m = turned(how.get("turn")) @ np.diag(np.maximum(factor, 0.01)) * size
    off = pivot + np.asarray(how.get("move") or [0, 0, 0], float)
    if kind != "native":
        hv, hj, hw = _held(parts, sel, hero)
        if moved:
            hv = (hv @ moved[0].T + moved[1]).astype(np.float32)
        stiff = not e.get("swing") and how.get("stiff", bool(how.get("add")) or np.prod(np.sort(np.ptp(pts, axis=0))[1:]) < 60)
    for d in out:
        d["v"] = (d["v"] - mid) @ m.T + off
        n = d["n"] @ np.linalg.inv(m)
        d["n"] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        if kind == "native":
            continue
        if stiff:
            total = np.zeros(len(hero.skeleton.bones))
            np.add.at(total, hj.reshape(-1), hw.reshape(-1))
            top = np.argsort(-total)[:4]
            top = top[total[top] > 0.15 * total[top[0]]]
            d["j"], d["w"] = np.tile(top, (len(d["v"]), 1)), np.tile(total[top] / total[top].sum(), (len(d["v"]), 1))
        else:
            spots, at = np.unique(d["v"].astype(np.float32), axis=0, return_inverse=True)
            j, w = model_swap._nearest(spots, hv, hj, hw, len(hero.skeleton.bones))
            d["j"], d["w"] = j[at.reshape(-1)], w[at.reshape(-1)]
    if stand and is_own(e) and not how.get("exact"):
        for d in out:
            d["v"] = d["v"] @ stand[0].T + stand[1]
            n = d["n"] @ np.linalg.inv(stand[0])
            d["n"] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return out


def _held(parts: model_parts.Parts, sel: model_parts.Selection, hero: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points of the part with what they hang on."""
    import model_swap
    got = [(parts.regions[k].prim, np.unique(parts.regions[k].tri[m])) for k, m in sel.items() if m.any()]
    got = got or [(p, np.unique(p.indices)) for p in hero.primitives if p.shown and not p.is_default_prop]
    k = max(p.joint_indices.shape[1] for p, _u in got)
    pad = lambda x: np.pad(x, ((0, 0), (0, k - x.shape[1])))  # noqa: E731
    v = np.concatenate([p.v_rest[u] for p, u in got]).astype(np.float32)
    v, j, w = model_swap._thin(v, np.concatenate([pad(p.joint_indices[u]) for p, u in got]), np.concatenate([pad(p.joint_weights[u]) for p, u in got]))
    if len(v) < 4:
        v, j, w = (np.repeat(a, 4, axis=0) for a in (v, j, w))
    return v, j, w


def write_material(game: "Game", cc: "Compiler", d: Dress, path: str, rel: str, under: dict[str, Any]) -> None:
    """A copy of the original's material for one part, with its own colour picture. `under`: the changes of the whole material (Skins page)."""
    import modkit
    game, under = modkit.as_worn(game, path, under)
    src, vals = modkit.material_source(game, path)
    modkit.true_flat_values(game, path, vals)
    vals.update({k: str(v) for k, v in (under.get("settings") or {}).items()})
    slots = modkit.texture_slots(vals)
    colour = (modkit.color_slots(vals) or ["TextureColor1"])[0]
    swaps = under.get("textures") or {}
    open_file = lambda f: modkit.open_picture(modkit.source_path(f))  # noqa: E731
    dst = cc.content / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if colour in slots or colour in swaps:
        base = np.asarray(open_file(swaps[colour]) if colour in swaps else modkit.open_picture(src / slots[colour]))
    else:
        flat = [float(x) for x in vals.get(colour, "[1 1 1 0]").strip("[] ").split()[:3]]
        base = np.tile(np.array([*(int(255 * c + 0.5) for c in flat), 255], np.uint8), (256, 256, 1))
    base = modkit.recolor(base, under.get("color") or {})
    for key in dict.fromkeys([*slots, *swaps]):
        if key == colour or not (key in swaps or (src / slots[key]).exists()):
            continue
        im = open_file(swaps[key]) if key in swaps else modkit.open_picture(src / slots[key])
        shared = f"{Path(rel).parent.as_posix()}/{Path(path).stem.split('.')[0].lower()}_{key.lower()}.png"
        vals[key] = f"{rel[:-5]}_{key.lower()}.png" if d.layout.changed else shared
        if (cc.content / vals[key]).exists():
            continue
        modkit.game_sized(Image.fromarray(d.layout.picture(np.asarray(im)))).save(cc.content / vals[key])
    vals[colour] = f"{rel[:-5]}_{colour.lower()}.png"
    import anim_tex
    anim_files = anim_tex.part_animated_files(d.part, modkit.source_path)
    if anim_files:
        loaded = {f: anim_tex.load_frames(modkit.source_path(f), max_frames=16, max_side=512) for f in dict.fromkeys(anim_files)}
        max_n = max(len(v[0]) for v in loaded.values())
        cols, rows = anim_tex.choose_grid(min(16, max_n))
        k_cells = cols * rows
        fps = max(v[1] for v in loaded.values())
        eff_fps = fps * (k_cells / max(1, max_n))
        tile_lim = 2048 // max(cols, rows)
        painted = []
        for k in range(k_cells):
            def open_k(f: str, _k: int = k) -> Image.Image:
                if f in loaded:
                    fs = loaded[f][0]
                    return fs[int(_k * len(fs) / k_cells)]
                return open_file(f)
            painted.append(Image.fromarray(d.paint(d.part, base, open_k, tile_lim)))
        atlas, cols, rows, eff_fps = anim_tex.pack_flipbook(painted, eff_fps, max_atlas=2048, cols_rows=(cols, rows))
        atlas.save(cc.content / vals[colour])
        anim_tex.apply_vmat_flipbook(vals, cols, rows, eff_fps)
    else:
        Image.fromarray(d.paint(d.part, base, open_file, 4096)).save(cc.content / vals[colour])
    modkit.write_vmat(dst, vals)


def build(game: "Game", cc: "Compiler", hero: Any, e: dict[str, Any], src: Path, meshes: dict[str, str], folder: str, lost: set[str], source: Any = None,
          prims: list[dict[str, Any]] | None = None) -> tuple[dict[str, str], set[str], list[str], list[dict[str, Any]], list[dict[str, Any]], list[Any]]:
    """(changed mesh files by mesh part, mesh parts with nothing left, materials to compile, models for a mesh that isn't the original's, the"""
    import accessories
    import cloth_build
    import model_swap
    import modkit
    pieces, prims = model_parts.Parts(hero), prims or []
    if prims and any(is_own(p) for p in e["parts"]):
        pieces = with_own(pieces, source, hero, e)
    body = accessories.dressed_body(hero, prims, lost) if prims else None
    plan = Plan(pieces, e["parts"], lost)
    if plan.missing:
        raise model_swap._err(f"The game's model has changed, so these parts have to be picked again: {', '.join(dict.fromkeys(plan.missing))}. "
                              "Click them under Changed parts on the Body and clothes page, press \"Undo all changes on this part\" and make the change once more.")
    own = {Path(m).stem.split(".")[0].lower(): m for m in game.materials(e["path"])}
    targets: list[str] = []
    skin = lambda path: (e.get("under") or {}).get(path) or {"mods": e.get("mods")}  # noqa: E731
    for d in plan.dresses:
        mine = d.region.key.startswith(OWN)
        if mine and not d.region.skin:
            continue
        path = own.get(d.region.skin if mine else d.region.key.split("|")[1])
        if not path:
            raise model_swap._err(f"The material of {d.part.get('name')} is not in the game's files, so this part can't get a look of its own.")
        rel = f"{folder}/{d.name}.vmat"
        write_material(game, cc, d, path, rel, skin(path))
        targets.append(rel)
    stand = own_stand(pieces.kind, e, [(pieces.regions[k].prim.v_rest, d["v"]) for k, d in zip(pieces.own, prims)]) if hasattr(pieces, "own") else None
    if hasattr(pieces, "own"):
        prims = dressed(plan, prims, lambda f: modkit.open_picture(modkit.source_path(f)), own_space(pieces.kind, e))
        for x in prims:
            if look := x.pop("dress", None):
                x["smd_mat"] = f"{folder}/{look.name}.vmat"
        if not prims and source is not None:
            raise model_swap._err("Every piece of your own model is hidden, so nothing would be left of the hero's body. Show at least one piece again on the Body and clothes page.")
    game_own = {model_swap.material_slug(k): m for k, m in own.items()}
    extra: dict[str, list[dict[str, Any]]] = {}
    template = ""
    seen = {k.split("|")[0] for k, r in pieces.regions.items() if r.prim.shown}
    for part, sel in plan.models:
        made_of = place_model(model_swap.load_source(modkit.source_path(part["model"]["file"]), game.blender), hero, plan.parts, part, sel, body, stand)
        home = next((b for k in sel if (b := k.split("|")[0]) in meshes and b not in lost), "")
        if not home and not e.get("file"):
            left = [b for b in meshes if model_swap.base_part(b) == b and b not in lost]
            home = next((b for b in left if b in seen), left[0] if left else "")
        made: dict[str, str] = {}
        for x in made_of:
            slug = model_swap.material_slug(x["material"])
            if part["model"].get("game") and slug in game_own:
                made[slug] = game_own[slug][:-2]
            if slug not in made:
                made[slug] = f"{folder}/{hashlib.sha1(part['model']['file'].encode()).hexdigest()[:6]}_{slug}.vmat"
                if made[slug] not in targets:
                    template = template or model_swap._look_from(game, hero, e["path"], [home] if home else [])
                    model_swap._custom_material(game, cc, template, made[slug], x)
                    targets.append(made[slug])
            x["smd_mat"] = made[slug]
            if part.get("swing"):
                x["swing"] = swing_of(part)
        extra.setdefault(home, []).extend(made_of)
    swings = cloth_build.swing_parts([*prims, *(x for xs in extra.values() for x in xs)], plan.standing(), hero.skeleton.bones)
    files_: dict[str, str] = {}
    empty: set[str] = set()
    for base in {k.split("|")[0] for k in plan.groups if not k.startswith(OWN)} | {b for b in extra if b}:
        edits = []
        for k, groups in plan.groups.items():
            mesh, stem, *num = k.split("|")
            if mesh != base:
                continue
            edits += [{"key": f"{stem}|{num[0] if num else 0}", "n": len(g.faces), "faces": g.faces, "gone": g.gone, "move": g.move, "uv": plan.uv(g),
                       "material": f"{folder}/{g.look.name}.vmat" if g.look else None} for g in groups]
        joints = dmx_mesh.joint_names(src / meshes[base])
        for x in extra.get(base, []):
            model_swap.to_joints(hero, x, joints, False)
        if added := sum(len(x["v"]) for x in extra.get(base, [])):
            total = added
            for r in (r for k, r in plan.parts.regions.items() if k.split("|")[0] == base):
                gone = [g.faces for g in plan.groups.get(r.key, []) if g.gone]
                total += len(np.unique(r.tri[~gone[0]] if gone else r.tri))
            if total > model_swap.HARD_VERTS:
                raise model_swap.too_large(total, "This hero", any((p.get("model") or {}).get("all_points") for p in e["parts"]))
        out = f"{folder}/{base}_parts.dmx"
        try:
            left = dmx_mesh.edit_geometry(src / meshes[base], cc.content / out, edits, extra.get(base, []))
        except ValueError as exc:
            raise model_swap._err(f"The parts of this model could not be separated in its source file: {exc}.") from None
        if left:
            files_[base] = out
        else:
            empty.add(base)
    return files_, empty, targets, extra.get("", []), prims, swings
