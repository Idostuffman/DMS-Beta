"""The 3D preview of the mod window: the chosen hero with the project's changes on it, and animation playback."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
from OpenGL import GL
from PIL import Image
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

import accessories
import anim_tex
import cloth_build
import cloth_fix
import cloth_sim
import cloth_surface
import model_swap
import vrf_constraints
import part_edit
import model_parts
import modkit
from app import full_text
from app import mod_core as core
from app.icons import get_icon
from app.scene_graph import EvaluatedObject, SceneObject
from app.theme import C
from app.universal_glb import AssetPrimitive, LoadedAsset
from app.viewport_3d import Viewport3D
from app.widgets import lap, SegmentedToggle
from tools import anim_core, taunt_clips
from tools import taunt_studio_pipeline as pipe

ACCESSORY = "application/x-deadlock-accessory"

DRAG_SIZE = 512
_ASSET_LOCK = threading.Lock()


def mesh_part(name: str) -> str:
    """The game part an imported mesh is called after; Blender adds .001 to names."""
    return model_swap.base_part(re.sub(r"\.\d{3}$", "", name).split(".")[-1])


class Cloth:
    """One part that swings, as the preview shows it: the same hidden mesh as in the game, moved by cloth_sim."""

    def __init__(self, made: cloth_build.Swing, shapes: list[dict[str, Any]], rest: np.ndarray, bound: list[tuple[int, cloth_sim.Binding]]) -> None:
        """`bound`: (which of the prims that swing, how its points hang on the mesh)."""
        self.made, self.shapes, self.rest, self.bound = made, shapes, rest, bound
        self.loose = self._now = made.loose
        self.sim = self._sim()
        self.x: np.ndarray | None = None

    def _sim(self) -> cloth_sim.Sim:
        p, v = self.made.proxy, cloth_build.values(self.made.proxy.hold, self.made.proxy.depth, self.loose)
        return cloth_sim.Sim(p.v, p.faces, p.hold, v["cloth_goal_strength_v2"], v["cloth_collision_radius"], self.shapes, gravity=cloth_build.GRAVITY, rest_bones=self.rest,
                             stray=v["cloth_stray_radius"])

    def move(self, world: np.ndarray, turn: np.ndarray, dt: float, fresh: bool, hang: float) -> np.ndarray:
        """`turn`: how each bone moved from its rest pose. `fresh`: start again in this pose. `hang`: seconds to let it hang there."""
        if self._now != self.loose:
            self._now, new = self.loose, self._sim()
            self.sim._pull, self.sim._damp, self.sim._leash = new._pull, new._damp, new._leash
        at = cloth_sim.carried(self.made.proxy.v, self.made.joints, self.made.weights, turn)
        x = self.sim.reset(at, world) if fresh else self.sim.step(at, world, dt)
        self.x = self.sim.settle(at, world, hang) if hang > 0 else x
        if not np.isfinite(self.x).all():
            raise ArithmeticError("cloth")
        return self.x


class Cloths:
    """All parts of a shown model that swing. Only one thread may move them."""

    HANG, BIT = 1.0, 0.2

    def __init__(self, cloths: list[Cloth], said: dict[str, str], stamp: tuple[str, str] = ("", "")) -> None:
        """`said`: {id of a part that stays stiff here: why}. `stamp`: what they were made for, see Look.stamp."""
        self.cloths, self.said, self.stamp = cloths, said, stamp
        self.fresh, self.left = True, 0.0

    def copy(self) -> "Cloths":
        """For another window, which moves them by itself."""
        out = Cloths([Cloth(c.made, c.shapes, c.rest, c.bound) for c in self.cloths], dict(self.said), self.stamp)
        out.tune({c.made.id: c.loose for c in self.cloths})
        return out

    def tune(self, loose: dict[str, float]) -> bool:
        """How loose each part is now, without making anything again. True: something changed."""
        new = [c for c in self.cloths if loose.get(c.made.id, c.loose) != c.loose]
        for c in new:
            c.loose = loose[c.made.id]
        if new:
            self.left = self.HANG
        return bool(new)

    def move(self, asset: LoadedAsset, world: np.ndarray, bufs: list[Any], dt: float = 0.0) -> None:
        """Puts the points of the swinging parts where the cloth is, `dt` seconds after the last pose; 0: in a pose that stands still."""
        fresh, self.fresh = self.fresh, False
        if dt > 0:
            self.left = 0.0
        elif fresh:
            self.left = self.HANG
        hang = min(self.left, self.BIT)
        self.left = round(self.left - hang, 6)
        turn = np.matmul(world, asset.skeleton.inv_rest_w_mat)
        for c in self.cloths:
            if c.made.id in self.said:
                continue
            try:
                self._hang(c, c.move(world, turn, dt, fresh, hang), asset, bufs)
            except (ArithmeticError, ValueError, IndexError, np.linalg.LinAlgError):
                self.said[c.made.id] = stays_stiff(c.made.name)

    def dress(self, asset: LoadedAsset, bufs: list[Any]) -> None:
        """The same for points that were made again, without moving on."""
        for c in self.cloths:
            if c.x is not None and c.made.id not in self.said:
                self._hang(c, c.x, asset, bufs)

    @staticmethod
    def _hang(c: Cloth, x: np.ndarray, asset: LoadedAsset, bufs: list[Any]) -> None:
        for k, bound in c.bound:
            if (i := asset.sways[k][0]) >= 0:
                bufs[i] = bound.apply(x, *bufs[i])


def stays_stiff(name: str) -> str:
    return f'"{name}" could not be shown swinging, so it is stiff in this view. In the game it swings.'


class Look:
    """Everything the preview needs to know about one hero. Made and used on worker threads."""

    def __init__(self, game: core.SafeGame, hero: dict[str, Any]) -> None:
        self.game, self.hero = game, hero
        with _ASSET_LOCK:
            asset = model_swap.hero_asset(game, hero["model"])
        if getattr(asset.skeleton, "_cloth_collider", None) is None:
            asset.skeleton._cloth_collider = cloth_fix.collider_for(game, hero["model"], asset)
        if getattr(asset.skeleton, "_bone_constraints", None) is None:
            asset.skeleton._bone_constraints = vrf_constraints.solver_for(game, hero["model"], asset)
        for p, k in zip(asset.primitives, model_parts.keys(asset.primitives)):
            p.key = k
        self.asset = asset
        self._pieces: model_parts.Parts | None = None
        self._pieces_lock = threading.Lock()
        self._pictures: dict[tuple[str, int], Image.Image] = {}
        self._skins: dict[str, Any] = {}
        self.materials = game.materials(hero["model"])
        self.by_stem = {Path(m).stem.split(".")[0].lower(): m for m in self.materials}
        self.parts = model_swap.parts(asset)
        self.visible = LoadedAsset(asset.vpk_path, asset.skeleton, [p for p in asset.primitives if p.shown])
        self.visible._surface_guard = cloth_surface.guard_for(game, hero["model"], self.visible)
        self.variants = {mesh_part(p.mesh_name) for p in asset.primitives if not p.shown} - {mesh_part(p.mesh_name) for p in self.visible.primitives}
        self.used = [m for m in dict.fromkeys(self.by_stem.get(p.material_name.lower(), "") for p in self.visible.primitives) if m]
        self.base: dict[str, tuple[int, int, Any]] = {}
        self.alpha: dict[str, str] = {}
        for p in asset.primitives:
            m = self.by_stem.get(p.material_name.lower())
            if m and p.texture_rgba:
                self.base.setdefault(m, p.texture_rgba)
                self.alpha.setdefault(m, p.alpha_mode)
        self._mats: dict[str, core.Material] = {}
        self._sources: dict[str, LoadedAsset] = {}
        self._lock = threading.Lock()
        self.original = self.copy_of(self.visible)
        self._last_plan: part_edit.Plan | None = None
        self._own_pieces: dict[str, model_parts.Parts] = {}
        self._last_textures: dict[tuple[str, str], Any] = {}
        self._more_sources: dict[str, LoadedAsset] = {}
        self._cloths: list[Cloths] = []
        self._shapes: list[dict[str, Any]] | None = None

    @staticmethod
    def copy_of(asset: LoadedAsset) -> LoadedAsset:
        """Own primitives: the animation editor shares the loaded asset but has another OpenGL context."""
        out = LoadedAsset(asset.vpk_path, asset.skeleton, [replace(p, gl_tex_id=0, gl_extra_tex={}) for p in asset.primitives])
        out.sways = getattr(asset, "sways", [])
        out._surface_guard = getattr(asset, "_surface_guard", None)
        return out

    def material(self, path: str, mods: list[Any] | tuple[Any, ...] = ()) -> core.Material:
        """`mods`: merged mods it starts from, see modkit.with_mods."""
        game = modkit.with_mods(self.game, path, list(mods)) if mods else self.game
        key = path if game is self.game else f"{path}|{game.cache.name}"
        with self._lock:
            if key in self._mats:
                return self._mats[key]
        m = core.Material(game, path)
        with self._lock:
            return self._mats.setdefault(key, m)

    def source(self, file: str, for_part: bool = False) -> LoadedAsset:
        """The imported model; `fit` drops parts from the asset it gets, so it is handed a fresh list every time."""
        with self._lock:
            a = self._sources.get(file) or self._more_sources.get(file)
        if a is None:
            a = model_swap.load_source(modkit.source_path(file), self.game.blender)
            with self._lock:
                if for_part:
                    while len(self._more_sources) > 7:
                        self._more_sources.pop(next(iter(self._more_sources)))
                    self._more_sources[file] = a
                else:
                    self._sources = {file: a}
        out = LoadedAsset(a.vpk_path, a.skeleton, list(a.primitives))
        return out

    @property
    def pieces(self) -> model_parts.Parts:
        """The parts that can be picked; the first time takes about half a second."""
        with self._pieces_lock:
            if self._pieces is None:
                self._pieces = model_parts.Parts(self.asset)
            return self._pieces

    def pieces_of(self, e: dict[str, Any]) -> model_parts.Parts:
        """The parts that can be picked while this model edit is on: the hero's own ones, and those of the user's body."""
        if not e.get("file"):
            return self.pieces
        stamp = json.dumps({k: v for k, v in e.items() if v and k in ("file", "skip", "fit", "replace", "own_materials", "cloth", "thick", "all_points")}, sort_keys=True)
        with self._lock:
            got = self._own_pieces.get(stamp)
        if got is None:
            got = part_edit.with_own(self.pieces, self.source(e["file"]), self.asset, e)
            for k in got.own:
                got.regions[k].made_from = stamp
            with self._lock:
                while len(self._own_pieces) > 2:
                    self._own_pieces.pop(next(iter(self._own_pieces)))
                self._own_pieces[stamp] = got
        return got

    def skin_of(self, region: model_parts.Region) -> str:
        """The game's material a part has; "" for a piece of the user's own body with pictures of its own."""
        skin = getattr(region, "skin", None)
        return self.by_stem.get(region.key.split("|")[1] if skin is None else skin, "")

    def import_picture(self, file: str, limit: int = 2048) -> Image.Image:
        """An imported picture, kept for the next step of the mouse."""
        with self._lock:
            im = self._pictures.get((file, limit))
        if im is None:
            im = modkit.open_picture(modkit.source_path(file))
            if max(im.size) > limit:
                im = im.convert("RGBa").resize([max(1, round(s * limit / max(im.size))) for s in im.size], Image.Resampling.LANCZOS).convert("RGBA")
            with self._lock:
                while len(self._pictures) > 6:
                    self._pictures.pop(next(iter(self._pictures)))
                self._pictures[file, limit] = im
        return im

    def part_texture(self, dress: part_edit.Dress, part: dict[str, Any], skin: dict[str, Any], limit: int) -> tuple[int, int, Any] | None:
        """The own texture of a part. `skin`: the edit of the whole material."""
        path = self.skin_of(dress.region)
        stamp = json.dumps([path, skin], sort_keys=True)
        base = self._skins.get(stamp) if path or not hasattr(dress.region, "skin") else part_edit.own_picture(dress.region.prim)
        if base is None:
            t = self.texture(path, skin) if path else None
            t = t or dress.region.prim.texture_rgba or (4, 4, bytes(int(255 * min(1, c) ** (1 / 2.2)) for c in (*dress.region.prim.base_color[:3], 1.0)) * 16)
            base = np.frombuffer(t[2], np.uint8).reshape(t[1], t[0], 4) if isinstance(t[2], (bytes, bytearray)) else np.asarray(t[2])
            with self._lock:
                while len(self._skins) > 5:
                    self._skins.pop(next(iter(self._skins)))
                self._skins[stamp] = base
        out = dress.paint(part, base, lambda f: self.import_picture(f, limit), limit)
        return out.shape[1], out.shape[0], np.ascontiguousarray(out)

    def compose(self, e: dict[str, Any]) -> tuple[LoadedAsset, list[str], str]:
        """(edited model, the game material of each of its primitives, kind of fit). A part with a look of its own has the owner"""
        prims: list[dict[str, Any]] = []
        kind, hidden = "", list(e.get("hide") or [])
        if e.get("file"):
            replaced = list(e.get("replace") or [])
            kind, prims = model_swap.fit(self.source(e["file"]), self.asset, e, replaced)
            hidden += replaced
        a = self.copy_of(model_swap.preview_asset(self.visible, prims, hidden))
        owners = [self.by_stem.get(p.material_name.lower(), "") for p in a.primitives]
        pieces = self.pieces_of(e)
        for k, p in enumerate(a.primitives[len(a.primitives) - len(prims):], len(a.primitives) - len(prims)):
            p.key = pieces.own[k - len(a.primitives) + len(prims)]
            stem = pieces.regions[p.key].skin
            owners[k] = self.by_stem.get(stem, "")
            if owners[k]:
                own = next((q for q in self.asset.primitives if q.material_name.lower() == stem), None)
                p.texture_rgba, p.base_color = self.texture(owners[k], {}), own.base_color if own else (1.0, 1.0, 1.0, 1.0)
                if own:
                    p.blend, p.opacity, p.cutoff, p.both_sides, p.glow = own.blend, own.opacity, own.cutoff, own.both_sides, own.glow
            elif p.texture_rgba is None:
                c = tuple(int(255 * min(1, c) ** (1 / 2.2)) for c in p.base_color[:3]) + (255,)
                p.texture_rgba, p.base_color = (4, 4, bytes(c) * 16), (1.0, 1.0, 1.0, 1.0)
        if e.get("parts"):
            body = accessories.dressed_body(self.asset, prims, hidden) if prims else None
            a, owners = self._with_parts(a, owners, e, set(hidden), pieces, body)
        a.pieces = pieces
        if not prims and not hidden and not e.get("parts"):
            a._surface_guard = getattr(self.visible, "_surface_guard", None)
        if prims:
            a.space = part_edit.own_space(kind, e)
        return a, owners, kind

    def _with_parts(self, a: LoadedAsset, owners: list[str], e: dict[str, Any], hidden: set[str], pieces: model_parts.Parts,
                    body: Any) -> tuple[LoadedAsset, list[str]]:
        last, sways = self._last_plan, []
        solid = cloth_build.carriers(a.skeleton.bones) if any(p.get("swing") for p in e["parts"]) else None
        plan = part_edit.Plan(pieces, e["parts"], hidden, last if last and last.parts is pieces else None)
        prims: list[AssetPrimitive] = []
        own: list[str] = []
        for p, o in zip(a.primitives, owners):
            if p.key not in plan.groups:
                prims.append(p)
                own.append(o)
                continue
            tri = pieces.regions[p.key].tri
            if plan.rest[p.key].any():
                f = plan.rest[p.key]
                prims.append(replace(p, indices=tri[f].reshape(-1).astype(np.uint32), faces=np.nonzero(f)[0]))
                own.append(o)
            for g in plan.groups[p.key]:
                if g.gone:
                    continue
                mine = p.key.startswith(part_edit.OWN)
                q = part_edit.split(p, tri, g.faces, None if mine else g.move, plan.uv(g))
                if mine and g.move is not None:
                    at = part_edit.split(pieces.regions[p.key].prim, tri, g.faces, None, plan.uv(g)).v_rest
                    q.v_rest, q.n_rest = (np.ascontiguousarray(x) for x in part_edit.moved_own(q.v_rest, q.n_rest, at, g.move, part_edit.own_space(pieces.kind, e)))
                if g.look:
                    old = self._last_textures.get((g.look.id, p.key))
                    q.texture_rgba, q.base_color, q.vcolors = old or q.texture_rgba, (1.0, 1.0, 1.0, q.base_color[3]), q.vcolors
                if g.swing:
                    q.joint_indices = solid[q.joint_indices]
                    sways.append((len(prims), g.swing))
                prims.append(q)
                own.append(f"part:{g.look.id}:{p.key}" if g.look else o)
        mine = [(pieces.regions[p.key].prim.v_rest, p.v_rest) for p in a.primitives if p.key.startswith(part_edit.OWN)] if plan.models else []
        stand = part_edit.own_stand(pieces.kind, e, mine) if mine else None
        for part, sel in plan.models:
            made = part_edit.place_model(self.source(part["model"]["file"], True), self.asset, pieces, part, sel, body, stand)
            extra = model_swap.preview_asset(LoadedAsset("", a.skeleton, []), made, []).primitives
            for q in extra:
                q.key = f"model:{part['id']}"
                if swing := part_edit.swing_of(part):
                    q.joint_indices = solid[q.joint_indices]
                    sways.append((len(prims), swing))
                if part["model"].get("game") and (same := next((x for x in self.asset.primitives if model_swap.material_slug(x.material_name) == q.material_name), None)):
                    path = self.by_stem.get(same.material_name.lower(), "")
                    q.texture_rgba, q.base_color = self.texture(path, {}) if path else same.texture_rgba, same.base_color
                    q.blend, q.opacity, q.cutoff, q.both_sides, q.glow = same.blend, same.opacity, same.cutoff, same.both_sides, same.glow
                    prims.append(q)
                    own.append(path or f"model:{part['id']}")
                    continue
                if q.texture_rgba is None:
                    c = tuple(int(255 * min(1, max(0, c)) ** (1 / 2.2)) for c in q.base_color[:3]) + (255,)
                    q.texture_rgba, q.base_color = (4, 4, bytes(c) * 16), (1.0, 1.0, 1.0, 1.0)
                prims.append(q)
                own.append(f"model:{part['id']}")
        self._last_plan = plan
        out = LoadedAsset(a.vpk_path, a.skeleton, prims)
        out.plan = plan
        out.sways = sways
        if sways:
            out.stamp = self.stamp(out, e)
        return out, own


    @staticmethod
    def stamp(a: LoadedAsset, e: dict[str, Any]) -> tuple[str, str]:
        """(of the whole figure, of the parts that swing). When both are the same, the cloth is too."""
        parts = [{**{k: p.get(k) for k in ("id", "sel", "with", "hide", "model", *part_edit.MOVES)}, "held": (p.get("swing") or {}).get("held")} for p in e["parts"] if p.get("on", True)]
        h = hashlib.sha1()
        for i, s in a.sways:
            p = a.primitives[i]
            h.update(f"{s['id']} {s['held']} {len(p.v_rest)}".encode())
            for x in (p.v_rest, p.indices, p.joint_indices, p.joint_weights):
                h.update(np.ascontiguousarray(x).data)
        return json.dumps([{k: v for k, v in e.items() if k != "parts"}, parts], sort_keys=True), h.hexdigest()

    def known_cloths(self, a: LoadedAsset, near: bool = False) -> Cloths | None:
        """Those that were made for this model before. `near`: other parts of the figure may have changed."""
        if not getattr(a, "sways", None):
            return None
        with self._lock:
            return next((c for c in reversed(self._cloths) if c.stamp[1] == a.stamp[1] and (near or c.stamp[0] == a.stamp[0])), None)

    def bump_into(self) -> list[dict[str, Any]]:
        """The shapes of the hero that keep cloth out of the body, as in the game. Not the arms: beside a hip they would pinch a skirt."""
        if self._shapes is None:
            names = [b.name for b in self.asset.skeleton.bones]
            try:
                text = (self.game.decompile(self.hero["model"]) / self.hero["model"].removesuffix("_c")).read_text("utf-8", errors="replace")
                got = cloth_sim.shapes_of(text, names) + cloth_build.missing_shapes(text, self.asset)
            except (RuntimeError, OSError):
                got = cloth_sim.leg_shapes(self.asset)
            self._shapes = [s for s in got if not re.match(r"arm|hand|finger|thumb|wrist|elbow|weapon", names[s["bone"]].lower())]
        return self._shapes

    def cloths(self, a: LoadedAsset) -> Cloths:
        """Finds out how the parts of this model swing, with the same steps as the build. Takes a second or more for each."""
        if got := self.known_cloths(a):
            return got
        how, said, made = dict(a.sways), {}, []
        ids = {s["id"]: s["name"] for _i, s in a.sways}
        body = [i for i, p in enumerate(a.primitives) if p.key.startswith((part_edit.OWN, "model:"))]
        rest, bones = a.plan.standing(), a.skeleton.bones

        def work(only: str = "") -> list[cloth_build.Swing]:
            prims = []
            for i in body:
                p, s = a.primitives[i], how.get(i)
                d = {"v": p.v_rest, "idx": p.indices.reshape(-1, 3), "j": p.joint_indices, "w": p.joint_weights}
                prims.append({**d, "swing": s} if s and only in ("", s["id"]) else d)
            return cloth_build.swing_parts(prims, rest, bones)

        try:
            made = work()
        except modkit.ModError as exc:
            if len(ids) == 1:
                said = {k: str(exc) for k in ids}
            for k in ids if not said else ():
                try:
                    made += work(k)
                except modkit.ModError as why:
                    said[k] = str(why)
        at, cloths = {i: k for k, (i, _s) in enumerate(a.sways)}, []
        for s in made:
            bound = [(at[body[i]], cloth_sim.follow(s.proxy.v, s.proxy.faces, (p := a.primitives[body[i]]).v_rest, much, p.n_rest)) for i, much in s.enable.items()]
            cloths.append(Cloth(s, self.bump_into(), a.skeleton.rest_w_mat, bound))
        out = Cloths(cloths, said, a.stamp)
        with self._lock:
            self._cloths = [*self._cloths[-3:], out]
        return out

    def texture(self, path: str, e: dict[str, Any], size: int = 0) -> tuple[int, int, Any] | None:
        """The picture the preview shows for a material, made from the same source picture as the build."""
        base = self.base.get(path)
        game, e = modkit.as_worn(self.game, path, e)
        custom = (e.get("textures") or {})
        color = core.changed_colors(e.get("color"))
        mat = self.material(path) if game is self.game else self._modded(path, game)
        if game is self.game and base and not color and not custom.get(mat.key):
            return base
        see_through = base is not None and self.alpha.get(path) != "OPAQUE"
        pic = mat.picture(mat.key, custom.get(mat.key, ""), size)
        if pic is None:
            return base
        out = modkit.recolor(pic, color)
        if out is pic:
            out = pic.copy()
        out[..., 3] = 255
        if see_through:
            a = Image.fromarray(np.frombuffer(base[2], np.uint8).reshape(base[1], base[0], 4)[..., 3])
            out[..., 3] = np.asarray(a.resize((out.shape[1], out.shape[0])))
        return out.shape[1], out.shape[0], np.ascontiguousarray(out)

    def texture_frames(self, path: str, e: dict[str, Any], size: int = 512) -> tuple[list[tuple[int, int, Any]], float] | None:
        """All frames for an animated GIF/WebP skin texture, or None if the texture is static."""
        base = self.base.get(path)
        game, e = modkit.as_worn(self.game, path, e)
        custom = e.get("textures") or {}
        mat = self.material(path) if game is self.game else self._modded(path, game)
        f = custom.get(mat.key, "")
        if not f or not anim_tex.is_animated(modkit.source_path(f)):
            return None
        frames, fps = anim_tex.load_frames(modkit.source_path(f), max_frames=24, max_side=size or 512)
        color = core.changed_colors(e.get("color"))
        see_through = base is not None and self.alpha.get(path) != "OPAQUE"
        alpha_img = Image.fromarray(np.frombuffer(base[2], np.uint8).reshape(base[1], base[0], 4)[..., 3]) if see_through else None
        out_frames: list[tuple[int, int, Any]] = []
        for fr in frames:
            arr = modkit.recolor(np.asarray(fr), color)
            if arr is fr:
                arr = arr.copy()
            else:
                arr = np.array(arr, copy=True)
            arr[..., 3] = np.asarray(alpha_img.resize((arr.shape[1], arr.shape[0]))) if alpha_img is not None else 255
            out_frames.append((arr.shape[1], arr.shape[0], np.ascontiguousarray(arr)))
        return out_frames, fps

    def part_texture_frames(self, dress: part_edit.Dress, part: dict[str, Any], skin: dict[str, Any], limit: int = 512) -> tuple[list[tuple[int, int, Any]], float] | None:
        """All frames for a part using an animated GIF/WebP texture or decal, or None if static."""
        anim_files = anim_tex.part_animated_files(part, modkit.source_path)
        if not anim_files:
            return None
        path = self.skin_of(dress.region)
        stamp = json.dumps([path, skin], sort_keys=True)
        base = self._skins.get(stamp) if path or not hasattr(dress.region, "skin") else part_edit.own_picture(dress.region.prim)
        if base is None:
            t = self.texture(path, skin) if path else None
            t = t or dress.region.prim.texture_rgba or (4, 4, bytes(int(255 * min(1, c) ** (1 / 2.2)) for c in (*dress.region.prim.base_color[:3], 1.0)) * 16)
            base = np.frombuffer(t[2], np.uint8).reshape(t[1], t[0], 4) if isinstance(t[2], (bytes, bytearray)) else np.asarray(t[2])
        loaded = {f: anim_tex.load_frames(modkit.source_path(f), max_frames=16, max_side=limit) for f in dict.fromkeys(anim_files)}
        n_frames = max(len(v[0]) for v in loaded.values())
        fps = max(v[1] for v in loaded.values())
        out_frames: list[tuple[int, int, Any]] = []
        for k in range(n_frames):
            def open_k(f: str, _k: int = k) -> Image.Image:
                if f in loaded:
                    fs = loaded[f][0]
                    return fs[int(_k * len(fs) / n_frames)]
                return self.import_picture(f, limit)
            out = dress.paint(part, base, open_k, limit)
            out_frames.append((out.shape[1], out.shape[0], np.ascontiguousarray(out)))
        return out_frames, fps

    def _modded(self, path: str, game: Any) -> core.Material:
        key = f"{path}|{game.cache.name}"
        with self._lock:
            m = self._mats.get(key)
        return m or self._mats.setdefault(key, core.Material(game, path))

    def motion(self, clip: str, e: dict[str, Any] | None) -> "Motion":
        scales: dict[str, np.ndarray] | None = None
        if e and e.get("wheel"):
            fps, bones, frames = taunt_clips.preview(self.game, pipe.load_manifest(), e["wheel"], self.hero)
            lp, lq = anim_core.frames_to_arrays(bones, frames)
            if self.hero.get("id") == "hero_necro":
                scales = {"jar": np.full(len(lp), 0.01)}
            return Motion(self.asset, fps, bones, lp, lq, bool(e["wheel"].get("looping")), scales=scales)
        elif e:
            fps, frames = modkit.new_motion(self.game, e)
            bones = self.game.skeleton(modkit.clip_info(self.game, clip)["skeleton"] + "_c")
            lp, lq = anim_core.frames_to_arrays(bones, frames)
            if self.hero.get("id") == "hero_necro" and clip:
                scales = modkit.clip_scales(self.game, clip)
        else:
            fps, bones, lp, lq, scales = modkit.clip_motion_scales(self.game, clip)
        return Motion(self.asset, fps, bones, lp, lq, scales=scales)


class Motion:
    """A clip on the bones of the preview model. That model has more bones than the clip's skeleton, so it goes through world space."""

    def __init__(self, asset: LoadedAsset, fps: float, bones: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray, loops: bool = False,
                 scales: dict[str, np.ndarray] | None = None) -> None:
        """`loops`: the last frame is the first one of the next round."""
        self.fps, self.count = max(1.0, float(fps)), len(lp)
        lp, lq = np.asarray(lp, float), np.asarray(lq, float)
        if self.count > 2 and np.abs(lp[-1] - lp[0]).max() < .02 and (1 - np.abs((lq[-1] * lq[0]).sum(-1))).max() < 1e-4:
            loops = True
        self.round = max(1, self.count - 1) if loops else self.count
        src = anim_core.rig_for(bones)
        wp, wq = src.fk(np.asarray(lp, float), anim_core.qnorm(np.asarray(lq, float)))
        at = {b["name"].lower(): i for i, b in enumerate(bones)}
        self.animated: frozenset[str] = frozenset(at)
        skel = asset.skeleton
        rig = skel.rig
        ratios = [
            float(rig.rest_wp[rig.idx[n], 2] / src.rest_wp[at[n.lower()], 2])
            for n in ("pelvis", "spine_0", "leg_upper_L", "leg_upper_R")
            if n in rig.idx and n.lower() in at and src.rest_wp[at[n.lower()], 2] > 5.0
        ]
        if ratios:
            scale = float(np.median(ratios))
            if abs(scale - 1.0) > 0.002:
                wp = wp * scale
        n, m = self.count, len(skel.bones)
        gp, gq, self.pos, self.rot = np.zeros((n, m, 3)), np.zeros((n, m, 4)), np.zeros((n, m, 3)), np.zeros((n, m, 4))
        for i, b in enumerate(skel.bones):
            pa, k = rig.parent[i], at.get(b.name.lower())
            op, oq = np.broadcast_to(rig.pos[i], (n, 3)).astype(float), np.broadcast_to(rig.rot[i], (n, 4)).astype(float)
            if k is None:
                gp[:, i] = op if pa < 0 else gp[:, pa] + anim_core.qrot(gq[:, pa], op)
                gq[:, i] = oq if pa < 0 else anim_core.qmul(gq[:, pa], oq)
            else:
                gp[:, i] = wp[:, k]
                turn = anim_core.qmul(anim_core.qconj(src.rest_wq[k]), rig.rest_wq[i])
                gq[:, i] = anim_core.qmul(wq[:, k], np.broadcast_to(turn, (n, 4)))
            if pa >= 0:
                inv = anim_core.qconj(gq[:, pa])
                op, oq = anim_core.qrot(inv, gp[:, i] - gp[:, pa]), anim_core.qmul(inv, gq[:, i])
            else:
                op, oq = gp[:, i], gq[:, i]
            self.pos[:, i], self.rot[:, i] = op, oq
        self.rot = anim_core.qnorm(self.rot)
        if self.count > 1 and m:
            dp = np.abs(self.pos - self.pos[0:1]).max(axis=(0, 2))
            dots = np.abs((self.rot * self.rot[0:1]).sum(axis=-1)).min(axis=0)
            self.moving: frozenset[int] = frozenset(int(i) for i in np.nonzero((dp > 0.05) | (dots < 0.99999))[0])
        else:
            self.moving = frozenset()
        self.names = [b.name for b in skel.bones]
        self._parked: dict[int, np.ndarray] = {}
        self._active_scales: dict[int, np.ndarray] = {}
        self._descendants: dict[int, list[int]] = {}
        if scales:
            by_lower = {b.name.lower(): idx for idx, b in enumerate(skel.bones)}
            has_jar_prim = any("jar" in p.material_name.lower() for p in asset.primitives)

            def descendants(root: int) -> list[int]:
                sub, added = {root}, True
                while added:
                    added = False
                    for j, bone in enumerate(skel.bones):
                        if bone.parent in sub and j not in sub:
                            sub.add(j)
                            added = True
                return sorted(sub)

            for bname, raw_s in scales.items():
                idx = by_lower.get(bname.lower())
                if idx is None:
                    continue
                arr = np.asarray(raw_s, dtype=np.float64).reshape(-1)
                if len(arr) == 0:
                    continue
                if len(arr) == 1:
                    arr = np.repeat(arr, self.count)
                elif len(arr) != self.count:
                    arr = np.interp(np.linspace(0, len(arr) - 1, self.count), np.arange(len(arr)), arr)
                self._descendants[idx] = descendants(idx)
                if bname.lower() == "jar" and float(arr.max()) < 0.1 and has_jar_prim:
                    self._parked[idx] = self._jar_floor_mat(asset, idx)
                elif float(arr.max()) >= 0.1:
                    self._active_scales[idx] = arr

    def _jar_floor_mat(self, asset: LoadedAsset, jar_idx: int) -> np.ndarray:
        """World transform placing Graves's hidden jar upright on the floor beside her."""
        pts = []
        for p in asset.primitives:
            if "jar" in p.material_name.lower():
                w_jar = np.where(p.joint_indices == jar_idx, p.joint_weights, 0.0).sum(1)
                if (w_jar > 0.5).any():
                    pts.append(p.v_rest[w_jar > 0.5])
        if pts:
            inv = asset.skeleton.inv_rest_w_mat[jar_idx]
            vl = (np.concatenate(pts, axis=0) @ inv[:3, :3].T) + inv[:3, 3]
            min_y = float(vl[:, 1].min())
        else:
            min_y = -4.169
        px = py = 0.0
        pel_idx = next((j for j, n in enumerate(self.names) if n.lower() == "pelvis"), None)
        if pel_idx is not None and self.count > 0:
            w0 = asset.skeleton.compute_fk_arrays(self.pos[0], self.rot[0])
            px, py = float(w0[pel_idx, 0, 3]), float(w0[pel_idx, 1, 3])
        ang = math.radians(20.0)
        c, s = math.cos(ang), math.sin(ang)
        mat = np.eye(4, dtype=np.float64)
        mat[:3, :3] = np.array([
            [s, 0.0, -c],
            [-c, 0.0, -s],
            [0.0, 1.0, 0.0],
        ], dtype=np.float64)
        mat[:3, 3] = np.array([px + 6.0, py - 22.0, -min_y], dtype=np.float64)
        return mat

    def pose(self, asset: LoadedAsset, frame: float, dt: float = 0.0) -> np.ndarray:
        """The bones at a frame, or anywhere between two of them."""
        i, part = int(frame), frame - int(frame)
        pos, rot = self.pos[i], self.rot[i]
        if part > 1e-3 and i + 1 < self.count:
            near = np.where((rot * self.rot[i + 1]).sum(-1, keepdims=True) < 0, -1.0, 1.0)
            pos, rot = pos + (self.pos[i + 1] - pos) * part, anim_core.qnorm(rot + (self.rot[i + 1] * near - rot) * part)
        world = asset.skeleton.compute_fk_arrays(pos, rot, skip_twist=self.animated, dt=dt)
        if self._parked or self._active_scales:
            world = world.copy()
            for idx, target in self._parked.items():
                if idx < len(world):
                    delta = (target @ np.linalg.inv(world[idx].astype(np.float64))).astype(world.dtype)
                    for c in self._descendants[idx]:
                        if c < len(world):
                            world[c] = delta @ world[c]
            for idx, arr in self._active_scales.items():
                if idx < len(world):
                    s = float(arr[i] + (arr[i + 1] - arr[i]) * part) if part > 1e-3 and i + 1 < self.count else float(arr[i])
                    s = max(1e-4, s)
                    origin = world[idx, :3, 3].copy()
                    for c in self._descendants[idx]:
                        if c < len(world):
                            world[c, :3, :3] *= s
                            if c != idx:
                                world[c, :3, 3] = origin + (world[c, :3, 3] - origin) * s
        return world


class _Overlay(QWidget):
    """Hero name, what is being shown, and how to move the camera."""

    def __init__(self, vp: "PreviewViewport") -> None:
        super().__init__(vp)
        self.vp = vp
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p, vp, w, h = QPainter(self), self.vp, self.width(), self.height()

        def text(x: float, y: float, s: str, color: str, font: QFont) -> None:
            p.setFont(full_text.squeezed(font, s, w - x - 8))
            p.setPen(QColor(0, 0, 0, 190))
            p.drawText(QPointF(x + 1, y + 1), s)
            p.setPen(QColor(color))
            p.drawText(QPointF(x, y), s)

        text(12, 24, vp.title, C["text"], QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        text(12, 43, vp.note, C["accent"], QFont("Segoe UI", 9))
        if vp.message:
            p.setFont(QFont("Segoe UI", 11))
            box = QRectF(24, 0, w - 48, h)
            p.setPen(QColor(C["text"]))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), vp.message)
        else:
            text(12, h - 10, vp.hint if vp.part_mode and vp.hint else "Drag: turn  ·  Right drag: move  ·  Wheel: zoom" + f"  ·  {vp.pick_hint}" * bool(vp.pick_hint), "#a9aeb3", QFont("Segoe UI", 8))
        p.end()


class PreviewViewport(Viewport3D):
    """The animation editor's viewport with only the parts a preview needs: left drag turns the camera, a click picks a material."""

    picked = Signal(int)
    hit = Signal(object, bool)
    over = Signal(object)
    tool_began = Signal(object)
    tool_moved = Signal(object, float, float)
    tool_ended = Signal()
    sized = Signal(float, bool)
    dropped = Signal(str, object)
    worn = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.overlay.setParent(None)
        self.overlay = _Overlay(self)
        self.show_bones, self.edit_mode, self.gizmo_mode = False, "object", "select"
        self.title = self.note = ""
        self.pick_hint = "Click a part to pick its skin"
        self.message = "Pick a hero on the left."
        self.shown: LoadedAsset | None = None
        self.flash: set[int] = set()
        self.flash_level = 0.0
        self._old_textures: list[int] = []
        self.part_mode = False
        self.grab: Any = lambda _at: ""
        self.tool = ""
        self.marks: list[tuple[dict[str, Any], tuple[float, float, float, float]]] = []
        self.outline: dict[str, Any] = {}
        self.hint = ""
        self._at: QPointF | None = None
        self._over_timer = QTimer(self, singleShot=True, interval=45)
        self._over_timer.timeout.connect(self._tell_over)
        self.setAcceptDrops(True)
        self._flash_timer = QTimer(self, interval=40)
        self._flash_timer.timeout.connect(self._fade)

    def say(self, title: str | None = None, note: str | None = None, message: str | None = None) -> None:
        self.title, self.note = self.title if title is None else title, self.note if note is None else note
        self.message = self.message if message is None else message
        self.overlay.update()

    def show_asset(self, asset: LoadedAsset | None, buffers: list[Any] | None = None) -> None:
        self.shown = asset
        self.flash.clear()
        self.eval_objects, self.loaded_assets = {}, {}
        if asset:
            none = np.zeros((0, 3), np.float32)
            obj = SceneObject(uid="hero", name="", obj_type="character", asset_vpk_path="hero")
            self.eval_objects = {"hero": EvaluatedObject(obj, True, [0.0] * 3, [0.0] * 3, [1.0] * 3, None, "", np.eye(4), [0.0] * 3, {}, {}, none, none, none, none)}
            self.loaded_assets = {"hero": asset}
            self._instance_buffers = {"hero": buffers or [(p.v_rest, p.n_rest) for p in asset.primitives]}
        self._dirty_uids.clear()
        self.update()

    def set_texture(self, p: AssetPrimitive, tex: tuple[int, int, Any]) -> None:
        if p.texture_rgba is not tex:
            self.drop_textures([p])
            p.texture_rgba = tex
            self.update()

    def drop_textures(self, prims: list[AssetPrimitive]) -> None:
        for p in prims:
            if p.gl_tex_id:
                self._old_textures.append(p.gl_tex_id)
                p.gl_tex_id = 0
            if p.gl_extra_tex:
                self._old_textures.extend(p.gl_extra_tex.values())
                p.gl_extra_tex.clear()

    def frame_all(self, asset: LoadedAsset) -> None:
        """Whole body in view, from the front and a little to the side."""
        body = [p for p in asset.primitives if not p.is_default_prop] or asset.primitives
        v = np.concatenate([p.v_rest for p in body])
        lo, hi = np.percentile(v, 0.5, axis=0), np.percentile(v, 99.5, axis=0)
        tall, wide = float(hi[2] - lo[2]), float(max(hi[0] - lo[0], hi[1] - lo[1]))
        half = math.tan(math.radians(self.fov_deg) / 2)
        aspect = max(0.3, self.width() / max(1, self.height()))
        self.target = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2])
        self.distance = max(30.0, max(tall, 0.0) * 0.62 / half, wide * 0.62 / (half * aspect))
        self.farthest = max(550.0, 2.5 * self.distance)
        self.yaw_deg, self.pitch_deg = 22.0, 6.0
        self.update()

    def highlight(self, prims: set[int]) -> None:
        self.flash, self.flash_level = set(prims), 1.0
        self._flash_timer.start()

    def _fade(self) -> None:
        self.flash_level -= 0.05
        if self.flash_level <= 0:
            self._flash_timer.stop()
            self.flash.clear()
        self.update()

    def paintGL(self) -> None:  # noqa: N802
        if self._old_textures:
            GL.glDeleteTextures(self._old_textures)
            self._old_textures = []
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        super().paintGL()
        if self.flash and self.shown:
            bufs = self._instance_buffers["hero"]
            for state in (GL.GL_LIGHTING, GL.GL_TEXTURE_2D):
                GL.glDisable(state)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glColor4f(0.94, 0.71, 0.24, 0.6 * self.flash_level)
            for i in self.flash:
                if i < len(bufs):
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, bufs[i][0])
                    idx = self.shown.primitives[i].indices
                    GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDepthFunc(GL.GL_LESS)
            GL.glDisable(GL.GL_BLEND)
        if (self.marks or self.outline) and self.shown:
            self._draw_marks()

    def _draw_marks(self) -> None:
        def draw(sel: dict[str, Any], lines: bool = False) -> None:
            for p, (v, _n) in zip(self.shown.primitives, bufs):
                m = sel.get(p.key)
                if m is None:
                    continue
                tri = p.indices.reshape(-1, 3)
                if m is not True:
                    m = m if p.faces is None else m[p.faces]
                    if len(m) != len(tri):
                        continue
                    tri = tri[m]
                idx = np.ascontiguousarray((tri[:, [0, 1, 1, 2, 2, 0]] if lines else tri).reshape(-1), np.uint32)
                if len(idx):
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v)
                    GL.glDrawElements(GL.GL_LINES if lines else GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)

        bufs = self._instance_buffers["hero"]
        for state in (GL.GL_LIGHTING, GL.GL_TEXTURE_2D):
            GL.glDisable(state)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(-1.0, -1.0)
        for state in (GL.GL_COLOR_ARRAY, GL.GL_NORMAL_ARRAY, GL.GL_TEXTURE_COORD_ARRAY):
            GL.glDisableClientState(state)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        for sel, color in self.marks:
            GL.glColor4f(*color)
            draw(sel)
        if self.outline:
            GL.glEnable(GL.GL_STENCIL_TEST)
            GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
            GL.glStencilFunc(GL.GL_ALWAYS, 1, 1)
            GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_REPLACE)
            GL.glColorMask(False, False, False, False)
            GL.glDisable(GL.GL_DEPTH_TEST)
            draw(self.outline)
            GL.glColorMask(True, True, True, True)
            GL.glStencilFunc(GL.GL_NOTEQUAL, 1, 1)
            GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_KEEP)
            GL.glLineWidth(4.0)
            GL.glColor4f(1.0, 0.62, 0.18, 0.95)
            draw(self.outline, lines=True)
            GL.glLineWidth(1.0)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDisable(GL.GL_STENCIL_TEST)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glDisable(GL.GL_BLEND)

    def _setup_lighting(self) -> None:
        super()._setup_lighting()
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, [0.55, 0.55, 0.55, 1.0])

    def pick(self, x: float, y: float) -> int:
        """The primitive under the mouse, or -1."""
        return self._ray(x, y)[0]

    def look_at(self, x: float, y: float) -> dict[str, Any] | None:
        """What is under the mouse: {"key", "face": triangle of the original, "point" and "normal" on the original model, "world": where it is shown,"""
        i, f, a, b, far = self._ray(x, y)
        if i < 0:
            return None
        p = self.shown.primitives[i]
        w = np.array([1 - a - b, a, b])
        own = p.indices.reshape(-1, 3)[f]
        face = int(f if p.faces is None else p.faces[f])
        out = {"key": p.key, "face": face, "far": far, "world": w @ self._instance_buffers["hero"][i][0][own].astype(float), "prim": i}
        at, on = p, own
        if p.key.startswith(part_edit.OWN) and (r := self.shown.pieces.regions.get(p.key)):
            at, on, out["space"] = r.prim, r.tri[face], self.shown.space
        return out | {"point": w @ at.v_rest[on].astype(float), "normal": w @ at.n_rest[on].astype(float), "joints": p.joint_indices[own], "pull": p.joint_weights[own] * w[:, None]}

    def _ray(self, x: float, y: float) -> tuple[int, int, float, float, float]:
        """(primitive, its triangle, weights of its second and third corner, distance)"""
        if not self.shown:
            return -1, 0, 0.0, 0.0, 0.0
        eye, view, proj = self._compute_camera_matrices()
        ndc = np.array([2 * x / max(1, self.width()) - 1, 1 - 2 * y / max(1, self.height()), 1.0, 1.0])
        far = np.linalg.inv(proj @ view) @ ndc
        d = far[:3] / far[3] - eye
        d /= np.linalg.norm(d)
        best, hit = np.inf, (-1, 0, 0.0, 0.0, 0.0)
        for i, (p, (v, _n)) in enumerate(zip(self.shown.primitives, self._instance_buffers["hero"])):
            t = v[p.indices.reshape(-1, 3)].astype(np.float64)
            a, e1, e2 = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
            h = np.cross(d, e2)
            det = np.einsum("ij,ij->i", e1, h)
            inv = np.divide(1.0, det, out=np.zeros_like(det), where=np.abs(det) > 1e-9)
            s = eye - a
            u = np.einsum("ij,ij->i", s, h) * inv
            q = np.cross(s, e1)
            w = (q @ d) * inv
            far_ = np.einsum("ij,ij->i", e2, q) * inv
            ok = ((inv != 0) if p.both_sides else (inv > 0)) & (u >= 0) & (w >= 0) & (u + w <= 1) & (far_ > 0.1)
            if ok.any() and (m := far_[ok].min()) < best:
                f = int(np.nonzero(ok)[0][far_[ok].argmin()])
                best, hit = m, (i, f, float(u[f]), float(w[f]), float(m))
        return hit

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press = event.position()
        if event.button() == Qt.MouseButton.LeftButton and self.part_mode and not event.modifiers() \
                and (at := self.look_at(event.position().x(), event.position().y())) and (tool := self.grab(at)):
            self._mouse_mode, self.tool = "tool", tool
            self.tool_began.emit(at)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._last_pos = event.position().toPoint()
            self._mouse_mode = "orbit"
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._at = event.position()
        if self._mouse_mode == "tool":
            d = event.position() - self._press
            at = self.look_at(event.position().x(), event.position().y()) if self.tool == "brush" else None
            self.tool_moved.emit(at, d.x(), d.y())
            return
        if self.part_mode and not event.buttons():
            if not self._over_timer.isActive():
                self._over_timer.start()
            return
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._at = None
        if self.part_mode:
            self._over_timer.start()
        super().leaveEvent(event)

    def _tell_over(self) -> None:
        if self.part_mode:
            self.over.emit(self.look_at(self._at.x(), self._at.y()) if self._at else None)

    def wheelEvent(self, event) -> None:  # noqa: N802
        held = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        if self.part_mode and held:
            step = event.angleDelta().y() or event.angleDelta().x()
            self.sized.emit(1.0 if step > 0 else -1.0, bool(held & Qt.KeyboardModifier.ShiftModifier))
            return
        super().wheelEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.shown and event.mimeData().hasFormat(ACCESSORY):
            event.acceptProposedAction()
        elif self.part_mode and self.shown and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        self._at = event.position()
        if self.part_mode and not event.mimeData().hasFormat(ACCESSORY) and not self._over_timer.isActive():
            self._over_timer.start()
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(ACCESSORY):
            key = bytes(event.mimeData().data(ACCESSORY).data()).decode()
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.worn.emit(key))
            return
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        if files:
            at = self.look_at(event.position().x(), event.position().y())
            QTimer.singleShot(0, lambda: self.dropped.emit(files[0], at))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._mouse_mode == "tool" and event.button() == Qt.MouseButton.LeftButton:
            self._mouse_mode = None
            self.tool_ended.emit()
            if self.tool == "brush":
                return
        else:
            super().mouseReleaseEvent(event)
        if self.part_mode and event.button() == Qt.MouseButton.LeftButton and (event.position() - self._press).manhattanLength() < 4:
            self.hit.emit(self.look_at(event.position().x(), event.position().y()),
                          bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)))
            return
        if event.button() == Qt.MouseButton.LeftButton and (event.position() - self._press).manhattanLength() < 4:
            if (i := self.pick(event.position().x(), event.position().y())) >= 0:
                self.picked.emit(i)


class Preview(QWidget):
    """The viewport with its buttons. It follows the project by itself; pages only call `live_material`, `live_model` and `play`."""

    material_picked = Signal(str)
    fitted = Signal(str)
    fit_failed = Signal(object)
    _posed = Signal(int, object)
    shown = Signal()
    came_round = Signal(int)
    swung = Signal()

    def __init__(self, studio: core.Studio, jobs: core.Jobs, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.studio, self.jobs = studio, jobs
        self.look: Look | None = None
        self.hero: dict[str, Any] | None = None
        self.edited: LoadedAsset | None = None
        self.owners: list[str] = []
        self.clip = ""
        self.motion: Motion | None = None
        self.idle: Motion | None = None
        self.idle_clip = ""
        self._motions: dict[str, Motion] = {}
        self._geo_key = ""
        self._parts: dict[str, dict[str, Any]] = {}
        self._painted: dict[str, str] = {}
        self._part_textures: dict[str, Any] = {}
        self._anim_texs: dict[str, tuple[list[tuple[int, int, Any]], float, int]] = {}
        self._tex_anim_t0 = time.monotonic()
        self._tex_anim_timer = QTimer(self, interval=66)
        self._tex_anim_timer.timeout.connect(self._tick_anim_texs)
        self._told: set[str] = set()
        self._pool = ThreadPoolExecutor(1, "dms_pose")
        self._pose_token = 0
        self._pose_busy = False
        self._posed.connect(self._show_pose)
        self._timer = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()
        self._time = 0.0
        self._stiff = 0
        self._stepped = 0.0
        self._walk = ""
        self._round = 0
        self.title, self._version = "", None
        self.playing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QWidget(objectName="ViewBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 3, 6, 3)
        row.setSpacing(4)
        self.compare = SegmentedToggle([("original", "Original", None), ("edited", "Edited", None)])
        self.compare.setToolTip("Compare the game's own look with yours")
        self.compare.setCurrent("edited")
        self.compare.changed.connect(lambda _k: self._switch())
        row.addWidget(self.compare)
        row.addStretch(1)
        for label, fn, tip in (("Front", lambda: self._turn(0), "Look from the front"), ("Back", lambda: self._turn(180), "Look from behind"),
                               ("Reset view", self.reset_view, "Show the whole hero again")):
            b = QToolButton(text=label)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        self.b_photo = QToolButton(text="Photo studio")
        self.b_photo.setToolTip("Take pictures and short films of the hero, with your own light and background")
        row.addWidget(self.b_photo)
        root.addWidget(bar)
        self.vp = PreviewViewport(self)
        self.vp.setMinimumSize(260, 200)
        self.vp.picked.connect(self._on_pick)
        root.addWidget(self.vp, 1)
        bar2 = QWidget(objectName="TransportBar")
        row = QHBoxLayout(bar2)
        row.setContentsMargins(6, 3, 6, 3)
        self.b_play = QToolButton(text="Play")
        self.b_play.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.b_play.setMinimumWidth(80)
        self.b_play.setMinimumHeight(24)
        self.b_play.clicked.connect(self.toggle_play)
        row.addWidget(self.b_play)
        self.b_still = QToolButton(text="Still pose")
        self.b_still.setMinimumHeight(24)
        self.b_still.setToolTip("Put the hero back into the plain standing pose")
        self.b_still.clicked.connect(self.still)
        row.addWidget(self.b_still)
        self.lbl_clip = QLabel("", objectName="Dim")
        row.addWidget(self.lbl_clip, 1)
        self.b_cloth_note = QToolButton(text="Cloth note")
        self.b_cloth_note.setMinimumHeight(24)
        self.b_cloth_note.setToolTip(
            "Deadlock runs Valve's own C++ Rubikon cloth engine in-game, not the Studio's preview solver — "
            "so minor close-up poke-throughs in this preview don't mean your exported mod is broken in-game. Click to read more."
        )
        self.b_cloth_note.clicked.connect(self._open_cloth_note)
        row.addWidget(self.b_cloth_note)
        root.addWidget(bar2)
        studio.changed.connect(self._on_change)
        self._update_bar()


    def set_hero(self, game: core.SafeGame, hero: dict[str, Any], ready: Any) -> None:
        self.still()
        self._drop()
        self.hero, self.look = hero, None
        self.vp.say(hero["name"], "", f"Loading {hero['name']}")

        def ok(look: Look) -> None:
            self.look = look
            self.vp.say(message="")
            self.refresh()
            self.vp.frame_all(look.visible)
            ready(look)
            self.jobs.run("idle", lambda: self._find_idle(look), lambda out: self._got_idle(look, out), lambda _e: None)

        def fail(exc: BaseException) -> None:
            self.vp.say(message=f"{hero['name']} could not be loaded.")
            self.jobs.on_error(exc)

        self.jobs.run("hero", lambda: Look(game, hero), ok, fail, busy=f"Loading {hero['name']}")

    @staticmethod
    def _find_idle(look: Look) -> tuple[str, Motion] | None:
        clips = [c for c in look.game.clips(look.hero) if not c.rsplit("/", 1)[1].startswith("aim")]
        for w in ("weapon_stand_idle", "stand_idle", "idle"):
            for c in sorted((c for c in clips if w in c.rsplit("/", 1)[1]), key=len):
                if not look.game.additive(c):
                    return c, look.motion(c, None)
        return None

    def _got_idle(self, look: Look, out: tuple[str, Motion] | None) -> None:
        if look is self.look and out:
            self.idle_clip, self.idle = out
            if not self.motion:
                self._pose_now()

    def _drop(self) -> None:
        self._stop_poses()
        self.jobs.cancel("swing")
        self.jobs.cancel("walk")
        self.idle, self.idle_clip, self._walk = None, "", ""
        for a in (self.look and self.look.original, self.edited):
            if a:
                self.vp.drop_textures(a.primitives)
        self.edited, self.owners, self._geo_key, self._motions = None, [], "", {}
        self._parts, self._painted, self._part_textures = {}, {}, {}
        self._anim_texs.clear()
        self._tex_anim_timer.stop()
        self.vp.marks, self.vp.outline = [], {}
        self.vp.show_asset(None)


    def _model_edit(self) -> dict[str, Any]:
        e = modkit.find_edit(self.studio.project, "model", self.look.hero["model"]) or {}
        return e if e.get("on", True) else {}

    def _material_edit(self, path: str) -> dict[str, Any]:
        e = modkit.find_edit(self.studio.project, "material", path) or {}
        return e if e.get("on", True) else {}

    def mods(self, path: str) -> dict[str, Any]:
        """Merged mods, which every material starts from (see modkit.as_worn)."""
        mods = modkit.merged(self.studio.project)
        return {"mods": mods} if mods else {}

    def _on_change(self, kind: str, path: str) -> None:
        if kind in ("", "material", "vpk"):
            self._told.clear()
        if not self.look:
            return
        if not kind:
            self.refresh()
        elif kind in ("material", "vpk"):
            for p in [path] if path else self.look.materials:
                if p in self.look.materials:
                    self.live_material(p, self._material_edit(p), 0)
            self._paint_parts()
        elif kind == "model" and path == self.look.hero["model"]:
            self.live_model(self._model_edit())
        elif kind == "animation" and path == self.clip and not self.title:
            self.play(path, self.playing)
        self._update_note()

    def refresh(self) -> None:
        self.live_model(self._model_edit())
        self._update_note()

    def live_model(self, e: dict[str, Any], dragging: bool = False) -> None:
        look = self.look
        if not look:
            return
        e = {k: v for k, v in e.items() if k not in ("id", "on", "label", "hero")}
        self._parts = {p["id"]: p for p in e.get("parts") or [] if p.get("on", True)}
        key = self._geo(e)
        if key == self._geo_key and self.edited:
            self.jobs.cancel("geo")
            self._apply_textures()
            self._tune()
            if not dragging:
                self._make_cloths()
            return
        motion, frame, now = self.motion or self.idle, self._frame(), self.cloths()

        def work() -> tuple[LoadedAsset, list[str], str, list[Any] | None]:
            out = look.compose(e)
            out[0].cloths = look.known_cloths(out[0], dragging)
            if not motion:
                return *out, None
            bufs: list[Any] = [None] * len(out[0].primitives)
            world = motion.pose(out[0], frame)
            out[0].skin_into(world, bufs)
            if (sg := getattr(out[0], "_surface_guard", None)) is not None:
                sg.apply(bufs, world)
            if now and out[0].cloths is now:
                now.dress(out[0], bufs)
            return *out, bufs

        def ok(out: tuple[LoadedAsset, list[str], str, list[Any] | None]) -> None:
            if look is not self.look:
                return
            if self.edited:
                self.vp.drop_textures(self.edited.primitives)
            self.edited, self.owners, kind, bufs = out
            self._geo_key = key
            self._switch(bufs)
            self._apply_textures()
            if (c := self.edited.cloths) and c is not now:
                self._start_cloths()
            self._tune()
            if not dragging:
                self._make_cloths()
            self.fitted.emit(kind)

        def fail(exc: BaseException) -> None:
            if look is not self.look:
                return
            if not dragging:
                if self.edited:
                    self.vp.drop_textures(self.edited.primitives)
                self._geo_key = ""
                self.edited, self.owners = look.copy_of(look.visible), [look.by_stem.get(p.material_name.lower(), "") for p in look.visible.primitives]
                self._switch()
                self._apply_textures()
            self.fit_failed.emit(exc)

        if dragging:
            self.jobs.run_live("geo", work, ok, fail)
        else:
            self.jobs.run("geo", work, ok, fail, busy="Fitting the model" if e.get("file") else "")

    def live_change(self, e: dict[str, Any], part: dict[str, Any]) -> None:
        """While something is dragged on one part of the model edit `e`."""
        if self._geo(e) == self._geo_key and not self.jobs.has("geo"):
            self.live_part(part)
        else:
            self.live_model(e, True)

    @staticmethod
    def _geo(e: dict[str, Any]) -> str:
        """Changes when the model has to be made again. How loose a part swings is told to the cloth that is there, see `_tune`."""
        e = {k: v for k, v in e.items() if k not in ("id", "on", "label", "hero")}
        parts = [{**p, "swing": {"held": p["swing"].get("held")}} if p.get("swing") else p for p in e.get("parts") or []]
        return json.dumps({**e, "parts": part_edit.shape_key(parts)}, sort_keys=True)


    def cloths(self) -> Cloths | None:
        """What swings on the edited model."""
        return getattr(self.edited, "cloths", None)

    def why_stiff(self, part: str) -> str:
        """Why a part that should swing doesn't in this view; "" when all is well."""
        c = self.cloths()
        return c.said.get(part, "") if c else ""

    def _make_cloths(self) -> None:
        """The model is there at once. Its cloth takes seconds, so it comes after."""
        a, look = self.edited, self.look
        if not getattr(a, "sways", None):
            self.jobs.cancel("swing")
            self.swung.emit()
            return
        if a.cloths and a.cloths.stamp == a.stamp:
            self.jobs.cancel("swing")
            self.swung.emit()
            return

        def ok(got: Cloths) -> None:
            if a is self.edited:
                a.cloths = got
                self._tune()
                self._start_cloths()
                self.swung.emit()

        def fail(_exc: BaseException) -> None:
            ok(Cloths([], {s["id"]: stays_stiff(s["name"]) for _i, s in a.sways}, a.stamp))

        self.jobs.run("swing", lambda: look.cloths(a), ok, fail, busy="Working out how it swings")

    def _start_cloths(self) -> None:
        """They begin anew in the pose that is shown."""
        if c := self.cloths():
            c.fresh = True
            if not self.playing and not self._pose_busy and self.showing() is self.edited:
                self._pose_now()

    def _tune(self) -> None:
        c = self.cloths()
        if c and c.tune({k: s["loose"] for k, p in self._parts.items() if (s := part_edit.swing_of(p))}) and not self.playing and not self._pose_busy:
            self._pose_now()

    @staticmethod
    def _find_walk(look: Look) -> str:
        """A clip in which the hero walks or runs forward, "" when there is none."""
        name = lambda c: c.rsplit("/", 1)[1].split(".")[0]  # noqa: E731
        clips = sorted(look.game.clips(look.hero), key=lambda c: (len(name(c)), c))
        for pat in (r"weapon_run_n", r"(run|walk)(_n)?", r"(?!.*(crouch|aim)).*_(run|walk)_n", r"(?!.*(crouch|aim|shoot|reload|lean|landing|death)).*(run|walk).*"):
            for c in clips:
                if re.fullmatch(pat, name(c)) and not look.game.additive(c):
                    return c
        return ""

    def walks(self) -> bool:
        return self.playing and bool(self._walk) and self.clip == self._walk

    def walk(self) -> None:
        """Shows the hero walking or running, or stops that again."""
        if self.walks():
            self.still()
            return
        look = self.look
        if not look:
            return

        def ok(clip: str) -> None:
            if look is not self.look:
                return
            if not clip:
                self.jobs.on_error(modkit.ModError(f"{look.hero['name']} has no animation for walking. Try another one on the Animations page."))
                return
            self._walk = clip
            self.compare_edited()
            self.play(clip)

        self.jobs.run("walk", lambda: self._walk or self._find_walk(look), ok, busy="Preparing the animation")

    def _apply_textures(self) -> None:
        for path in dict.fromkeys(self.owners):
            if path and ":" not in path:
                self.live_material(path, self._material_edit(path), 0)
        self._paint_parts()

    def _paint_parts(self) -> None:
        for d in self._dresses():
            self._paint_dress(d, 0)

    def _dresses(self) -> list[part_edit.Dress]:
        plan = getattr(self.edited, "plan", None)
        return plan.dresses if plan else []

    def live_part(self, part: dict[str, Any], size: int = 1024) -> None:
        """Paint a part that has a look of its own. `size`: of its texture while something is dragged, 0 for the best."""
        self._parts[part["id"]] = part
        self._tune()
        for d in self._dresses():
            if part["id"] in d.ids:
                self._paint_dress(d, size)

    def _paint_dress(self, d: part_edit.Dress, size: int) -> None:
        look = self.look
        if not all(i in self._parts for i in d.ids):
            return
        part = part_edit.layered([self._parts[i] for i in d.ids])
        owner = f"part:{d.id}:{d.region.key}"
        path = look.skin_of(d.region)
        skin = {k: v for k, v in self._material_edit(path).items() if k in ("color", "textures")} | (self.mods(path) if path else {})
        stamp = json.dumps([size, getattr(d.region, "made_from", ""), hashlib.sha1(d.faces.tobytes()).hexdigest(), skin, {k: part.get(k) for k in part_edit.LOOKS}], sort_keys=True)
        if self._painted.get(owner) == stamp and any(o == owner and p.texture_rgba is self._part_textures.get(owner) for p, o in zip(self.edited.primitives, self.owners)):
            self.jobs.cancel(("tex", owner))
            return

        def show(t: Any) -> None:
            if look is self.look and t:
                frames, fps = t if isinstance(t, tuple) and len(t) == 2 and isinstance(t[0], list) else ([t], 0.0)
                self._painted[owner], self._part_textures[owner] = stamp, frames[0]
                look._last_textures[d.id, d.region.key] = frames[0]
                self._set_texture(look, owner, frames[0])
                if len(frames) > 1 and fps > 0:
                    self._anim_texs[owner] = (frames, fps, 0)
                    if not self._tex_anim_timer.isActive():
                        self._tex_anim_t0 = time.monotonic()
                        self._tex_anim_timer.start()
                else:
                    self._anim_texs.pop(owner, None)
                    if not self._anim_texs:
                        self._tex_anim_timer.stop()

        def work() -> Any:
            if not size and (anim := look.part_texture_frames(d, part, skin, 512)):
                return anim
            return look.part_texture(d, part, skin, size or 2048)

        run = self.jobs.run_live if size else self.jobs.run
        run(("tex", owner), work, show, self._texture_failed)

    def turned(self, at: dict[str, Any]) -> np.ndarray:
        """How the pose turns the model at a point `look_at` gave: a (3, 3) matrix from the original to what is shown."""
        m, a = self.motion or self.idle, self.showing()
        if not m or not a or not len(a.skeleton.bones):
            return np.eye(3)
        d = np.matmul(m.pose(a, self._frame()), a.skeleton.inv_rest_w_mat)[:, :3, :3]
        u, _s, v = np.linalg.svd((d[at["joints"].reshape(-1)] * at["pull"].reshape(-1)[:, None, None]).sum(axis=0))
        return u @ v @ at.get("space", np.eye(3))

    def _frame(self) -> int:
        m = self.motion or self.idle
        return int(self._time * m.fps) % m.round if m else 0

    def live_material(self, path: str, e: dict[str, Any], size: int = DRAG_SIZE) -> None:
        look = self.look
        if not look or path not in self.owners:
            return
        e = {**e, **self.mods(path)}
        if not e and path in look.base:
            self._anim_texs.pop(path, None)
            if not self._anim_texs:
                self._tex_anim_timer.stop()
            self.jobs.cancel(("tex", path))
            self._set_texture(look, path, look.base[path])
            return

        def work() -> Any:
            if not size and (anim := look.texture_frames(path, e, 512)):
                return anim
            return look.texture(path, e, size)

        def show(t: Any) -> None:
            if t and isinstance(t, tuple) and len(t) == 2 and isinstance(t[0], list):
                frames, fps = t
                self._set_texture(look, path, frames[0])
                self._anim_texs[path] = (frames, fps, 0)
                if not self._tex_anim_timer.isActive():
                    self._tex_anim_t0 = time.monotonic()
                    self._tex_anim_timer.start()
            else:
                self._anim_texs.pop(path, None)
                if not self._anim_texs:
                    self._tex_anim_timer.stop()
                self._set_texture(look, path, t)

        run = self.jobs.run_live if size else self.jobs.run
        run(("tex", path), work, show, self._texture_failed)

    def show_material(self, path: str) -> None:
        """The part as the mod has it, after trying colours that were not kept."""
        if self.look:
            self.live_material(path, self._material_edit(path), 0)

    def _texture_failed(self, exc: BaseException) -> None:
        if str(exc) not in self._told:
            self._told.add(str(exc))
            self.jobs.on_error(exc)

    def _set_texture(self, look: Look, path: str, tex: tuple[int, int, Any] | None) -> None:
        if look is self.look and tex and self.edited:
            for p, own in zip(self.edited.primitives, self.owners):
                if own == path:
                    self.vp.set_texture(p, tex)


    def showing(self) -> LoadedAsset | None:
        return self.look and (self.look.original if self.compare.current() == "original" else self.edited)

    def compare_edited(self) -> None:
        """Changing something while the original is shown would look as if nothing happened."""
        if self.compare.current() != "edited":
            self.compare.setCurrent("edited", emit=True)

    def _reset_jiggle(self) -> None:
        if (a := self.showing()):
            if (jg := getattr(a.skeleton, "_jiggle", None)) is not None:
                jg.reset()
            if (cc := getattr(a.skeleton, "_cloth_collider", None)) is not None:
                cc.reset()

    def _switch(self, bufs: list[Any] | None = None) -> None:
        self._stop_poses()
        self.vp.show_asset(self.showing(), bufs if self.showing() is self.edited else None)
        self._update_note()
        if bufs and self.showing() is self.edited:
            return
        self._reset_jiggle()
        if c := self.cloths():
            c.fresh = True
        if self.clip:
            self.play(self.clip, self.playing, keep_time=True, version=self._version if self.title else "auto", title=self.title)
        else:
            self._pose_now()

    def _update_note(self) -> None:
        if not self.look:
            return
        n = sum(1 for m in self.look.materials if self._material_edit(m)) + bool(self._model_edit())
        n += sum(e["type"] == "animation" and e.get("on", True) and e.get("hero") == self.look.hero["id"] for e in self.studio.edits)
        self.vp.say(note="The game's own look" if self.compare.current() == "original" else
                    f"With {n} of your changes" if n > 1 else "With your change" if n else "No changes to this look yet")

    def on_screen(self) -> set[str]:
        """The game's materials that can be seen with the changes of this mod."""
        made = getattr(self.edited, "pieces", None)
        return {self.look.skin_of(made.regions[o.split(":", 2)[2]]) if o.startswith("part:") and made else o for o in self.owners}

    def highlight(self, *paths: str) -> None:
        asset = self.showing()
        if asset:
            own = self.owners if asset is self.edited else [self.look.by_stem.get(p.material_name.lower(), "") for p in asset.primitives]
            self.vp.highlight({i for i, m in enumerate(own) if m in paths})

    def highlight_part(self, part: str) -> None:
        if asset := self.showing():
            self.vp.highlight({i for i, p in enumerate(asset.primitives) if mesh_part(p.mesh_name) == part})

    def _on_pick(self, i: int) -> None:
        asset = self.showing()
        if asset and i < len(asset.primitives):
            m = self.owners[i] if asset is self.edited else self.look.by_stem.get(asset.primitives[i].material_name.lower(), "")
            m = self.look.skin_of(asset.pieces.regions[m.split(":", 2)[2]]) if m.startswith("part:") else m
            if m and ":" not in m:
                self.material_picked.emit(m)

    def _turn(self, yaw: float) -> None:
        self.vp.yaw_deg, self.vp.pitch_deg = float(yaw), 6.0
        self.vp.update()

    def reset_view(self) -> None:
        if a := self.showing():
            self.vp.frame_all(a)


    @staticmethod
    def _motion_key(clip: str, e: dict[str, Any] | None) -> str:
        return json.dumps([clip, e and {k: v for k, v in e.items() if k not in ("id", "on", "label", "hero", "scene", "from")}], sort_keys=True)

    def keep_motion(self, clip: str, e: dict[str, Any] | None, m: Motion) -> None:
        if len(self._motions) > 8:
            self._motions.pop(next(iter(self._motions)))
        self._motions[self._motion_key(clip, e)] = m

    def play(self, clip: str, run: bool = True, keep_time: bool = False, version: Any = "auto", title: str = "") -> None:
        """Show an animation of this hero. `version`: an animation edit, None for the game's own, or "auto": the project's version of it,"""
        look = self.look
        if not look:
            return
        e = None if version == "auto" else version
        if version == "auto" and self.compare.current() == "edited":
            e = modkit.find_edit(self.studio.project, "animation", clip)
            e = e if e and e.get("on", True) else None
        key = self._motion_key(clip, e)

        def ok(m: Motion) -> None:
            if look is not self.look:
                return
            self.keep_motion(clip, e, m)
            if not (keep_time and run and clip == self.clip):
                self._reset_jiggle()
                if c := self.cloths():
                    c.fresh = True
            self.clip, self.motion, self.playing, self.title, self._version = clip, m, run, title, e
            if not keep_time:
                self._time = 0.0
                self._round = 0
            self._stepped = self._time
            self._clock.start()
            self._timer.start()
            self._stop_poses()
            self._pose_now()
            self._update_bar()

        if key in self._motions:
            self.jobs.cancel("motion")
            ok(self._motions[key])
        else:
            self.jobs.run("motion", lambda: look.motion(clip, e), ok, busy="Preparing the animation")

    def toggle_play(self) -> None:
        if not self.motion:
            if self.idle_clip:
                self.play(self.idle_clip)
            return
        self.playing = not self.playing
        self._clock.start()
        self._timer.start() if self.playing else self._timer.stop()
        self._update_bar()

    def still(self) -> None:
        self.jobs.cancel("motion")
        self._timer.stop()
        self._stop_poses()
        self.clip, self.motion, self.playing, self._time, self._round, self.title = "", None, False, 0.0, 0, ""
        self._reset_jiggle()
        if c := self.cloths():
            c.fresh = True
        self.vp.show_asset(self.showing())
        self._pose_now()
        self._update_bar()

    def _stop_poses(self) -> None:
        self._pose_token += 1
        self._pose_busy = False

    def _tick(self) -> None:
        if not self.playing or not self.motion:
            self._timer.stop()
            return
        self._time += lap(self._clock)
        if (n := int(self._time * self.motion.fps) // self.motion.round) != self._round:
            self._round = n
            self.came_round.emit(n)
        if not self._pose_busy and self.isVisible():
            self._pose_now()

    def _pose_now(self) -> None:
        """Skinning takes up to 40 ms on detailed heroes, so it runs beside the window's thread."""
        asset, m, token = self.showing(), self.motion or self.idle, self._pose_token
        if not asset or not m:
            return
        frame = self._time * m.fps % m.round if self.playing and m is self.motion else self._frame()
        self._pose_busy = True
        cloths, dt = getattr(asset, "cloths", None), max(0.0, self._time - self._stepped) if self.playing else 0.0
        self._stepped = self._time

        def work() -> None:
            if token != self._pose_token:
                return
            bufs: list[Any] = [None] * len(asset.primitives)
            world = m.pose(asset, frame, dt=dt)
            if (jiggle := getattr(asset.skeleton, "_jiggle", None)) is not None:
                jiggle.evaluate(world, dt, skip_bones=m.moving)
            asset.skin_into(world, bufs)
            if (sg := getattr(asset, "_surface_guard", None)) is not None:
                sg.apply(bufs, world)
            if cloths:
                cloths.move(asset, world, bufs, dt)
            try:
                self._posed.emit(token, bufs)
            except RuntimeError:
                pass

        self._pool.submit(work)

    def _show_pose(self, token: int, bufs: list[Any]) -> None:
        if token == self._pose_token:
            self._pose_busy = False
            self.vp._instance_buffers["hero"] = bufs
            self.vp.update()
            if (c := self.cloths()) and self.showing() is self.edited:
                if len(c.said) != self._stiff:
                    self._stiff = len(c.said)
                    self.swung.emit()
                if not self.playing and (c.fresh or c.left > 0):
                    self._pose_now()

    def _update_bar(self) -> None:
        self.b_play.setIcon(get_icon("pause" if self.playing else "play", C["text"]))
        self.b_play.setText(" Pause" if self.playing else " Play")
        self.b_still.setEnabled(self.motion is not None)
        self.lbl_clip.setText(f"{self.title or core.clip_name(self.clip)}  ·  {self.motion.round / self.motion.fps:.1f} s" if self.motion else "")
        self.shown.emit()

    def _tick_anim_texs(self) -> None:
        if not self.isVisible() or not self.look or self.compare.current() != "edited" or not self._anim_texs:
            return
        now = time.monotonic() - self._tex_anim_t0
        for owner, (frames, fps, last_idx) in list(self._anim_texs.items()):
            if not frames or fps <= 0:
                continue
            idx = int(now * fps) % len(frames)
            if idx != last_idx:
                self._anim_texs[owner] = (frames, fps, idx)
                self._set_texture(self.look, owner, frames[idx])

    def _open_cloth_note(self) -> None:
        from app import help_window
        help_window.open_help(self.window(), topic="cloth_preview")

    def close_all(self) -> None:
        self._tex_anim_timer.stop()
        self._anim_texs.clear()
        self._timer.stop()
        self._stop_poses()
        self._pool.shutdown(wait=False, cancel_futures=True)
