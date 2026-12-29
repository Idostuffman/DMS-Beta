"""Hats, glasses, wings and backpacks for any hero: where they sit on a body, and the user's own collection of them."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, ClassVar

import numpy as np

SPOTS = {"hat": "On the head", "eyes": "In front of the eyes", "mouth": "On the face", "neck": "Around the neck", "chest": "On the chest", "back": "On the back",
         "shoulder_l": "On the left shoulder", "shoulder_r": "On the right shoulder", "waist": "At the waist", "hand_l": "In the left hand", "hand_r": "In the right hand"}


@dataclass
class Spot:
    bone: int
    at: np.ndarray
    size: float


BONES = {"head": (r"head", r"\w+_head"), "neck": (r"neck_\d", r"\w*neck_\d", r"spine_3"), "chest": (r"spine_3", r"\w*spine_3", r"\w*spine_2", r"\w*spine\w*"), "waist": (r"pelvis", r"\w+_pelvis"),
         "hand_l": (r"hand_l", r"\w*(?:hand|wrist)_l"), "hand_r": (r"hand_r", r"\w*(?:hand|wrist)_r"),
         "shoulder_l": (r"arm_upper_l", r"\w*arm_upper_l", r"\w*clavicle_l"), "shoulder_r": (r"arm_upper_r", r"\w*arm_upper_r", r"\w*clavicle_r")}
LOOSE = r"hair|braid|ponytail|tail_|bag|pack|quiver|tank|canister|wing|arm|elbow|wrist|hand|finger|sleeve|scarf|bench|fur|stake|gun|weapon|\$cloth|head|jaw|horn"


def _bone(names: list[str], key: str) -> int:
    for pat in BONES[key]:
        if hit := [i for i, n in enumerate(names) if re.fullmatch(pat, n)]:
            return hit[-1] if key in ("neck",) else hit[0]
    return -1


class Body:
    """A hero's measures, or those of any other figure with the same axes."""

    def __init__(self, names: list[str], parents: list[int], at: np.ndarray, v: np.ndarray, on: np.ndarray, fix: dict[str, Any] | None = None) -> None:
        """`v`: points of the body, `on`: the bone each one follows most. `fix`: corrections by hand, {spot: [x, y, z, factor]}."""
        self.names, self.parents, self.at, self.v, self.on, self.fix = names, parents, at, v, on, fix or {}
        self._head: tuple[np.ndarray, np.ndarray] | None = None
        self.eyes: float | None = None
        self.eye_bones = True

    @classmethod
    def of_source1(cls, m: Any) -> "Body":
        """A player of an older Source game, turned to our axes."""
        body_ = [x for x in m.meshes if not re.search(r"hat|helmet|head(phones|set)|grenade|backpack|weapon", x.part)]
        v = np.concatenate([x.v[:, [2, 0, 1]] for x in body_])
        on = np.concatenate([x.bones[np.arange(len(x.v)), x.weights.argmax(axis=1)] for x in body_])
        out = cls([b.lower() for b in m.bones], m.parents, np.stack([m.at(i) for i in range(len(m.bones))])[:, [2, 0, 1]], v, on)
        if eyes := [x.v[:, 1].mean() for x in body_ if "eyeball" in x.material]:
            out.eyes = float(np.mean(eyes))
        return out

    @classmethod
    def of(cls, asset: Any, fix: dict[str, Any] | None = None) -> "Body":
        prims = [p for p in asset.primitives if p.shown and not p.is_default_prop and len(p.v_rest)] or [p for p in asset.primitives if len(p.v_rest)]
        v = np.concatenate([p.v_rest[(u := np.unique(p.indices))] for p in prims]).astype(float)
        on = np.concatenate([p.joint_indices[(u := np.unique(p.indices)), p.joint_weights[u].argmax(axis=1)] for p in prims]).astype(int)
        at = np.linalg.inv(np.asarray(asset.skeleton.inv_rest_w_mat, float))[:, :3, 3]
        return cls([b.name.lower() for b in asset.skeleton.bones], [b.parent for b in asset.skeleton.bones], at, v, on, fix)

    def _under(self, root: int, stop: str = "") -> list[int]:
        out = {root}
        for i, p in enumerate(self.parents):
            if p in out and not (stop and re.search(stop, self.names[i])):
                out.add(i)
        return list(out)

    def head(self) -> tuple[int, np.ndarray, np.ndarray]:
        """(bone, lower and upper corner of the skull without long hair, ears or a hat's brim)"""
        b = _bone(self.names, "head")
        if b < 0:
            b = max(range(len(self.names)), key=lambda i: self.at[i][2])
        if self._head is None:
            p = self.v[self.on == b]
            if len(p) < 60:
                p = self.v[np.isin(self.on, self._under(b, r"hair|braid|tail|ribbon|ear|hat|cape|scarf"))]
            if len(p) < 30:
                p = self.at[b] + np.array([[-4.5, -4.7, -2], [5, 4.7, 9.5]])
            p = p[np.linalg.norm(p - np.median(p, axis=0), axis=1) < 2.2 * max(5.0, float(np.median(np.linalg.norm(p - np.median(p, axis=0), axis=1))))]
            lo, hi = np.percentile(p, 1.5, axis=0), np.percentile(p, 98.5, axis=0)
            self._head = lo, hi
        return b, *self._head

    def _surface(self, bone: int, z: float, side: int, wide: float = 3.0, tall: float = 3.0) -> float | None:
        """How far the body and its clothes reach forwards (side 1) or backwards (-1) from a bone at this height, without hair and what is carried."""
        cat = self.names[bone].startswith("cat_")
        ok = np.array([not re.search(LOOSE, n) and n.startswith("cat_") == cat for n in self.names])
        x = self.at[bone][0]
        p = self.v[ok[self.on] & (np.abs(self.v[:, 2] - z) < tall) & (np.abs(self.v[:, 1] - self.at[bone][1]) < wide) & ((self.v[:, 0] - x) * side > 0) & (np.abs(self.v[:, 0] - x) < 24)]
        return float(np.percentile(p[:, 0], 88 if side > 0 else 12)) if len(p) > 6 else None

    def spot(self, name: str) -> Spot:
        b, lo, hi = self.head()
        size, tall = float(np.clip(hi[1] - lo[1], 6, 40)), hi[2] - lo[2]
        chest = _bone(self.names, "chest")
        chest = chest if chest >= 0 else b
        if name == "hat":
            s = Spot(b, np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2] + 0.7 * tall]), size)
        elif name in ("eyes", "mouth"):
            own = set(self._under(b))
            eyes = [i for i, n in enumerate(self.names) if self.eye_bones and i in own and re.fullmatch(r"(\w+_)?eye(_0)?_[lr]", n) and (self.at[i] > lo - 2).all() and (self.at[i] < hi + 2).all()]
            z = float(self.at[eyes][:, 2].mean()) if eyes else lo[2] + 0.48 * tall
            z = self.eyes if self.eyes is not None else z
            z = z if name == "eyes" else z - 0.22 * tall
            p = self.v[(self.on == b) & (np.abs(self.v[:, 2] - z) < 0.8) & (np.abs(self.v[:, 1] - self.at[b][1]) < 0.35 * size)]
            x = float(np.percentile(p[:, 0], 97)) if len(p) > 4 else hi[0] - 0.08 * (hi[0] - lo[0])
            s = Spot(b, np.array([x, (lo[1] + hi[1]) / 2, z]), size)
        elif name == "neck":
            n = _bone(self.names, "neck")
            n = n if n >= 0 else chest
            at = np.array([*self.at[n][:2], (self.at[n][2] + self.at[b][2]) / 2 if n != chest else lo[2]])
            x = self._surface(n, at[2], 1, 1.5, 1.2)
            s = Spot(n, at, size * float(np.clip((x - at[0] + 0.4) / (0.325 * size), 1, 1.6)) if x is not None else size)
        elif name in ("chest", "back"):
            z, side = float(self.at[chest][2]), 1 if name == "chest" else -1
            x = self._surface(chest, z, side)
            arms = [a for k in ("shoulder_l", "shoulder_r") if (a := _bone(self.names, k)) >= 0]
            wide = float(abs(self.at[arms[0]][1] - self.at[arms[-1]][1])) if len(arms) > 1 else 14.0
            s = Spot(chest, np.array([x if x is not None else self.at[chest][0] + 5 * side, self.at[chest][1], z]), float(np.clip(wide, 8, 40)))
        else:
            i = _bone(self.names, name)
            i = i if i >= 0 else chest
            at = self.at[i].copy()
            if name.startswith("shoulder"):
                p = self.v[np.linalg.norm(self.v[:, :2] - at[:2], axis=1) < 2.5]
                p = p[np.abs(p[:, 2] - at[2]) < 8]
                at[2] = float(np.percentile(p[:, 2], 95)) if len(p) else at[2] + 3
            s = Spot(i, at, size)
        if f := self.fix.get(name):
            s = Spot(s.bone, s.at + np.array(f[:3], float), s.size * (f[3] if len(f) > 3 else 1))
        return s


FIXES: dict[str, dict[str, list[float]]] = {
    "lash": {"eyes": [-1.2, 0, 2.7], "mouth": [-0.4, 0, 1.6]},
    "chrono": {"eyes": [2.6, 0, 1.2, 1.1], "mouth": [3.0, 0, 1.0, 1.1]},
    "nano_catform_model": {"eyes": [-0.8, 0, 1.1, 0.85], "back": [8.0, 0, 5.0, 0.7]},
}


def body(asset: Any) -> Body:
    """Kept with the asset, as measuring takes a moment."""
    got = asset.__dict__.get("_body")
    if got is None:
        stem = re.sub(r"\W.*", "", re.split(r"[/\\]", str(asset.vpk_path))[-1])
        got = asset.__dict__["_body"] = Body.of(asset, FIXES.get(stem))
    return got


def dressed_body(hero: Any, prims: list[dict[str, Any]], gone: Any) -> Body:
    """The measures of the user's own body on this hero. `prims`: its pieces as `model_swap.fit` gives them, `gone`: mesh parts it takes the place of."""
    import model_swap
    was, v, on = body(hero), [], []
    for p in hero.primitives:
        if p.shown and not p.is_default_prop and len(p.v_rest) and not model_swap.part_of(p.mesh_name, list(gone)):
            u = np.unique(p.indices)
            v.append(p.v_rest[u])
            on.append(p.joint_indices[u, p.joint_weights[u].argmax(axis=1)])
    kept, rng = len(v), np.random.default_rng(1)
    for d in prims:
        t = d["idx"]
        area = np.linalg.norm(np.cross(d["v"][t[:, 1]] - d["v"][t[:, 0]], d["v"][t[:, 2]] - d["v"][t[:, 0]]), axis=1) + 1e-9
        pick, w = t[rng.choice(len(t), 6000, p=area / area.sum())], rng.dirichlet((1, 1, 1), 6000)
        v.append((d["v"][pick] * w[..., None]).sum(axis=1))
        near = pick[np.arange(6000), w.argmax(axis=1)]
        on.append(d["j"][near, d["w"][near].argmax(axis=1)])
    out = Body(was.names, was.parents, was.at, np.concatenate(v).astype(float), np.concatenate(on).astype(int), was.fix)
    head = out._under(_bone(was.names, "head")) if _bone(was.names, "head") >= 0 else []
    own = [np.isin(x, head).sum() for x in on]
    if sum(own[kept:]) > 600 and not sum(own[:kept]) > 200:
        out.fix, out.eye_bones = {}, False
    return out


def place(prims: list[Any], hero: Any, how: dict[str, Any], turned: Any, own: Body | None = None) -> list[dict[str, Any]]:
    """The primitives of an accessory where it sits on this hero, in the form `model_swap.fit` gives them. `own`: the user's own body. One that was put"""
    import model_swap
    by_hand = not how.get("body") and (how.get("move") or how.get("size"))
    s = (own if own and not by_hand else body(hero)).spot(how["spot"])
    ox, oy, oz, size = how.get("from") or _middle(prims, how["spot"])
    k = s.size / max(size, 1e-6)
    m = turned(how.get("turn")) @ np.diag(np.maximum(np.asarray(how.get("size") or [1, 1, 1], float), 0.01)) * k
    at = s.at + np.asarray(how.get("move") or [0, 0, 0], float)
    out = [model_swap._prim(p, p.v_rest.astype(float), p.n_rest.astype(float), p.joint_indices, p.joint_weights) for p in prims]
    for d in out:
        d["v"] = (d["v"] - np.array([ox, oy, oz])) @ m.T + at
        n = d["n"] @ np.linalg.inv(m)
        d["n"] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        d["j"], d["w"] = np.full((len(d["v"]), 1), s.bone), np.ones((len(d["v"]), 1))
    return out


def _middle(prims: list[Any], spot: str) -> list[float]:
    """For a file that says nothing about itself: a hat sits on its lower edge, wings hang on their front."""
    from model_base import measured
    lo, hi = measured(prims)
    mid = (lo + hi) / 2
    at = {"hat": [mid[0], mid[1], lo[2]], "eyes": [hi[0], mid[1], mid[2]], "mouth": [hi[0], mid[1], mid[2]], "back": [hi[0], mid[1], mid[2]], "chest": [lo[0], mid[1], mid[2]],
          "shoulder_l": [mid[0], mid[1], lo[2]], "shoulder_r": [mid[0], mid[1], lo[2]]}.get(spot, list(mid))
    span = max(hi[1] - lo[1], 0.25 * (hi[0] - lo[0]), 0.25 * (hi[2] - lo[2]), 1e-3)
    return [*map(float, at), float(span / {"hat": 1.05, "eyes": 0.9, "back": 1.0}.get(spot, 0.8))]


def _even(v: np.ndarray, span: float) -> bool:
    """The model is the same on the left and on the right of its own middle, apart from a detail or two."""
    pick = v[np.linspace(0, len(v) - 1, min(len(v), 400)).astype(int)] * [1, -1, 1]
    rest = v[np.linspace(0, len(v) - 1, min(len(v), 6000)).astype(int)]
    near = np.array([((rest - p) ** 2).sum(axis=1).min() for p in pick]) ** 0.5
    return bool((near < 0.05 * span).mean() > 0.6)


def _crown(prims: list[Any], lo: np.ndarray, hi: np.ndarray) -> float:
    """How wide a hat is above its brim: the middle of several cuts through it."""
    t = np.concatenate([p.v_rest[p.indices.reshape(-1, 3)] for p in prims]).astype(float)
    a, b = np.concatenate([t[:, i] for i in (0, 1, 2)]), np.concatenate([t[:, i] for i in (1, 2, 0)])
    wide = []
    for h in lo[2] + np.linspace(0.35, 0.75, 9) * (hi[2] - lo[2]):
        on = (a[:, 2] < h) != (b[:, 2] < h)
        if on.any():
            p, q = a[on], b[on]
            y = p[:, 1] + (h - p[:, 2]) / (q[:, 2] - p[:, 2]) * (q[:, 1] - p[:, 1])
            wide.append(np.ptp(y))
    return float(np.median(wide)) if wide else 0.0


def measure(prims: list[Any], spot: str) -> list[float]:
    """Like `_middle`, which files worn since before this keep, but a brim or something on one side don't count."""
    from model_base import measured
    out = _middle(prims, spot)
    v = np.concatenate([p.v_rest for p in prims]).astype(float)
    lo, hi = measured(prims)
    span = float((hi - lo).max())
    if 0 < abs(out[1]) < 0.25 * (hi[1] - lo[1]) and _even(v, span):
        out[1] = 0.0
    if spot == "hat" and 0.2 * (hi[1] - lo[1]) < (crown := _crown(prims, lo, hi)) < 0.8 * (hi[1] - lo[1]):
        out[3] = crown / 1.05
    return out


@dataclass
class Thing:
    key: str
    name: str
    spot: str
    file: Path
    at: list[float] = field(default_factory=list)
    points: ClassVar[int] = 0

    def take(self) -> dict[str, Any]:
        """Into the project's files, as the "model" of a part."""
        import model_swap
        import modkit
        return {"file": modkit.keep_import(self.file, self.name), "add": True, "spot": self.spot, "from": self.at or measure(model_swap.load_source(self.file, "").primitives, self.spot)}

    @property
    def picture(self) -> Path:
        return self.file.with_suffix(".png")


def _folder() -> Path:
    import modkit
    return modkit.IMPORTS / "accessories"


def mine() -> list[Thing]:
    """The user's own collection."""
    try:
        rows = json.loads((_folder() / "list.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Thing(r["key"], r["name"], r["spot"], _folder() / r["file"], r.get("at") or []) for r in rows if (_folder() / r["file"]).is_file()]


def _store(things: list[Thing]) -> None:
    import modkit
    modkit.save_bytes(_folder() / "list.json", json.dumps([{**asdict(t), "file": t.file.name} for t in things], indent=1, ensure_ascii=False).encode())


def keep(data: bytes, name: str, spot: str, at: list[float] | None = None) -> Thing:
    """A .glb into the user's collection. The same one twice stays one."""
    import hashlib

    import modkit
    h = hashlib.sha1(data).hexdigest()[:10]
    t = Thing(f"mine:{h}", name, spot, _folder() / f"{h}.glb", at or [])
    modkit.save_bytes(t.file, data)
    _store([*(x for x in mine() if x.key != t.key), t])
    return t


def forget(key: str) -> None:
    things = mine()
    _store([t for t in things if t.key != key])
    for t in things:
        if t.key == key:
            t.file.unlink(missing_ok=True)
            t.picture.unlink(missing_ok=True)


def swap(old: Thing, new: Thing) -> None:
    """The collection has the new version in place of the old one."""
    if old.key != new.key:
        _store([t for t in mine() if t.key != old.key])
        old.file.unlink(missing_ok=True)
        old.picture.unlink(missing_ok=True)


def add_file(file: Path, name: str, spot: str, blender: str) -> Thing:
    """A model of any size: a heavy one is made lighter when it is put on."""
    import model_swap
    prims = model_swap.load_source(file, blender).primitives
    got = model_swap.to_glb(file, blender)
    if got.suffix.lower() != ".glb":
        with tempfile.TemporaryDirectory() as tmp:
            out = keep(_plain(prims, Path(tmp)), name, spot)
    else:
        out = keep(got.read_bytes(), name, spot)
    out.points = model_swap.points(prims)
    return out


def _look(p: Any) -> dict[str, Any]:
    """A primitive the way source1.glb and thumb.render take it."""
    from PIL import Image
    s = p.surface or {}
    pic = Image.frombytes("RGBA", tuple(p.texture_rgba[:2]), bytes(p.texture_rgba[2])) if p.texture_rgba else None
    norm = s.get("normal")
    return {"name": p.material_name or p.mesh_name, "v": p.v_rest, "n": p.n_rest, "uv": p.uvs if p.uvs is not None else np.zeros((len(p.v_rest), 2), np.float32), "tri": p.indices.reshape(-1, 3),
            "color": pic if pic is not None else tuple(p.base_color[:3]), "alpha": "MASK" if p.alpha_mode == "MASK" or p.blend == "mask" else None, "both": p.both_sides,
            "normal": Image.fromarray(norm).convert("RGB") if isinstance(norm, np.ndarray) else None, "metal": m if isinstance(m := s.get("metal"), float) else 0.0,
            "rough": r if isinstance(r := s.get("rough"), float) else 0.8, "glow": p.glow}


def _plain(prims: list[Any], _tmp: Path) -> bytes:
    import source1
    return source1.glb([_look(p) for p in prims])


def draw(file: Path, blender: str = "", spot: str = "") -> Any:
    """Its picture for the library."""
    import model_swap
    import thumb
    looks = [_look(p) for p in model_swap.light(model_swap.load_source(file, blender).primitives, {})[0]]
    for d in looks:
        if not hasattr(d["color"], "convert"):
            d["color"] = np.clip(np.array(d["color"], float), 0, 1) ** (1 / 2.2)
    return thumb.render(looks, yaw=205 if spot == "back" else 30, pitch=14)


def of_part(asset: Any, parts: Any, sel: dict[str, np.ndarray], name: str) -> Thing:
    """A piece of a hero, such as a hat, into the collection, to be worn by any other hero."""
    import source1
    out, on = [], []
    for k, m in sel.items():
        r = parts.regions[k]
        tri = r.tri[m]
        used, back = np.unique(tri, return_inverse=True)
        d = _look(r.prim)
        out.append({**d, "v": d["v"][used], "n": d["n"][used], "uv": d["uv"][used], "tri": back.reshape(-1, 3)})
        on.append(r.prim.joint_indices[used, r.prim.joint_weights[used].argmax(axis=1)])
    v = np.concatenate([d["v"] for d in out]).astype(float)
    b = body(asset)
    spot = where(b, v, np.concatenate(on))
    s = b.spot(spot)
    return keep(source1.glb(out, {"name": name}), name, spot, [*map(float, s.at), float(s.size)])


def where(b: Body, v: np.ndarray, on: np.ndarray) -> str:
    """The spot a piece of a body belongs to."""
    mid = v.mean(axis=0)
    bone, lo, hi = b.head()
    head = set(b._under(bone))
    if np.mean([i in head for i in on.tolist()]) > 0.5:
        up = (mid[2] - lo[2]) / max(hi[2] - lo[2], 1e-6)
        eyes = b.spot("eyes").at
        if mid[0] > (lo[0] + hi[0]) / 2 and abs(mid[2] - eyes[2]) < 0.13 * (hi[2] - lo[2]) and np.ptp(v[:, 2]) < 0.5 * (hi[2] - lo[2]):
            return "eyes"
        return "mouth" if up < 0.4 and mid[0] > (lo[0] + hi[0]) / 2 else "hat"
    spots = {k: b.spot(k) for k in ("neck", "chest", "back", "shoulder_l", "shoulder_r", "waist", "hand_l", "hand_r")}
    return min(spots, key=lambda k: float(np.linalg.norm(spots[k].at - mid)))
