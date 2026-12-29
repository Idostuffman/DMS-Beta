"""Single things of the Sandbox and the Hideout, moved, turned, resized or hidden for the local game. Only turns bytes into bytes: tools/map_light.py writes the map."""

from __future__ import annotations

import json
import math
import re
import struct
import tempfile
import zlib
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import numpy as np

from tools import map_ents, map_light, map_parts, map_scene

V = 1
PLACES = map_light.PLACES
NODE = "worldnodes/n0.vwnod_c"
ENTITIES = map_light.ENTITIES
MOST = 300
SIZES = 0.1, 10.0
AWAY = 6000.0
FAR = 16300.0
ROOM = 256.0
BAKED = 0x20000
ONE = np.eye(4)
CLASSES = ("prop_dynamic", "citadel_prop_dynamic", "prop_physics", "citadel_shop_prop_dynamic", "destroyable_building", "citadel_breakable_prop", "citadel_hideout_button")
SHOP = "citadel_shop_prop_dynamic"
Change = dict[str, Any]


_W = re.compile
_HIDDEN = _W(r"/tools/|/solids/|models/editor|dev/black|cosmic_veil|models/null")
_AIR = _W(r"smoke|cloud|fog_plane|abstract_additive_gradient|factory_dust|factory_flame|funnel|fireworks_null")
_SKYLINE = _W(r"models/backdrop/|hotel_doorman_sky")
_GLASS = _W(r"glass_structure_trans|glass_transparent|glass_singlesided|glass_objects|glass_indus|water_harbor|phonebooth_glass|/window")
_CLOSED = _W(r"door|gate(?!w)|grate(?!d)|hatch|elevator|shutter|blocker|curtain|window|frosted|_pane|fence|barrier|barricade|railing|ladder|stair|roof|chimney|cloth_01_layer|awning")
_WALLS = _W(r"stone_tile|stone_block|/brick/|/concrete/|marble|park_wall|models/pipes|corrugated|/roofs|brownstone|/glass/|arch_trim|street_curb|/tile/|church_wall|roof_spike|watertower|blockout|bridge_|metal/grate|hideout_archway|hideout_floor|floors_wood|snowdrift")
_TRIMS = _W(r"_blend|abstract_painted_trim_01|painted_trim|_trim_tint|trim_ornated|varnished_trim|painted_02_trim_01|concrete_trim|/arch_")
_WHEELS = _W(r"classic_car|classic_truck|vechicle|/bus_|subway")
_LAMP = _W(r"lamp|lantern|candle|sconce|stringlights|light_caged|light_mounted|search_light|light_ball")
_PLANT = _W(r"foliage|props_nature|plant_|fern|shrub|ivy|grass_atlas|leaves|park_tree|mushroom|joe_pye|mistletoe|winter_berries|hibiscus")
_SMALL = _W(r"models/props|models/hideout/(?!materials/hideout_vertex)|models/winter|models/items|models/particle|models/shop|statue|crate|cardboard|barrel|trash|newspaper|bench|chair|ornament|teleporter|voting|bounce_pad|urn|rug_|_rug|vase|satellite|item_container|shop_|ghosts_|pigeon|familiar|skull|ceramic")
_RUG = _W(r"rug_|_rug|/rug")
_GAME = _W(r"button|teleport|bounce_pad|_rank|badge|plaque|vot(?:ed|ing)_|sticker|reward|gift|xmas|fortune|tickertape")
SIZE = {"small": 230.0, "plant": 500.0, "lamp": 500.0}
SLIM = {"lamp": 160.0}
PLAIN = 170.0, 300
SHEET = 12.0, 30.0
PANEL = 26.0, 48.0
NEAR, BESIDE = 12.0, 1.0
APART, MANY = 3, 12

WHY = {
    "build": "This is part of the building. Walls, floors, streets and roofs stay as they are.",
    "closed": "Doors, windows, fences and everything that closes a way stay as they are.",
    "large": "This is too large. Only small things, plants and lamps can be changed.",
    "sheet": "This is a flat surface and there may be a hole behind it, so it stays as it is.",
    "spread": "The map keeps this as one piece with things at many other places, so it can't be changed by itself.",
    "part": "The map keeps a part of this as one piece with things at many other places. That part would stay behind, so all of it stays as it is.",
    "glass": "Glass and water stay as they are.",
    "sticker": "This is painted onto a wall or the floor, so it can't be changed by itself.",
    "skyline": "The skyline stays as it is.",
    "air": "Smoke and clouds stay as they are.",
    "hidden": "This can't be seen in the game, so it stays as it is.",
    "game": "The game needs this thing where it is: it is a button, it moves, it belongs to your account, or something happens there.",
}


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _strange(why: str) -> Exception:
    return _err(f"The things of this map can't be changed: {why}.\nDeadlock was probably updated. Leave them as they are until there is a new version of Deadlock Modding Studio.")


def _map(place: Any) -> str:
    if not isinstance(place, str) or place not in PLACES:
        raise _err("Things can only be moved in the Sandbox and in the Hideout, not in the map of real matches.")
    return PLACES[place][1]


class _Node(map_ents._File):
    """The world node: the same kind of file as the entity file, only without the end mark after the packed parts."""

    def __init__(self, data: bytes) -> None:
        self.bare = self._ends(data)
        super().__init__(self._marked(data) if self.bare else data)

    @staticmethod
    def _place(data: bytes) -> tuple[int, int, int]:
        """(where the entry of DATA is, where DATA begins, its length)"""
        _s, _h, _v, off, n = struct.unpack_from("<IHHII", data)
        entry = next(q + 4 for i in range(min(n, 64)) if data[(q := 8 + off + 12 * i):q + 4] == b"DATA")
        o, length = struct.unpack_from("<II", data, entry)
        return entry, entry + o, length

    @classmethod
    def _ends(cls, data: bytes) -> bool:
        """The packed parts reach to the end of the file."""
        _e, start, length = cls._place(data)
        h = dict(zip(map_ents.HEAD, struct.unpack_from("<25I", data, start + 20)))
        return 120 + h["a_packed"] + h["b_packed"] == length

    @classmethod
    def _marked(cls, data: bytes) -> bytes:
        entry, _s, length = cls._place(data)
        out = bytearray(data + map_ents.END)
        struct.pack_into("<I", out, 0, len(out))
        struct.pack_into("<I", out, entry + 4, length + 4)
        return bytes(out)

    def put(self, new: list[tuple[Any, Any]]) -> bytes:
        out = super().put(new)
        if not self.bare:
            return out
        entry, _s, length = self._place(out)
        out = bytearray(out[:-4])
        struct.pack_into("<I", out, 0, len(out))
        struct.pack_into("<I", out, entry + 4, length - 4)
        return bytes(out)


def _open(data: bytes, node: bool = False) -> Any:
    try:
        return (_Node if node else map_ents._File)(data)
    except ValueError as exc:
        raise _strange(f"its file is built differently than expected ({exc})") from None
    except (IndexError, KeyError, TypeError, AttributeError, struct.error, RecursionError, StopIteration):
        raise _strange("its file is built differently than expected") from None


def _write(f: Any, change: Callable[[Any], Any]) -> tuple[dict[str, int], list[bytearray]]:
    """(head, both parts) of the world node with its tree written anew, for changes that need more room. `change(v)` gives the new content of a value or None:"""
    E, h, a, b = map_ents, f.head, f.parts[0][0], f.parts[1][0]
    rows = [{1: bytearray(), 2: bytearray(), 4: bytearray(), 8: bytearray()} for _ in range(2)]
    words: dict[str, int] = {}
    many, at = struct.unpack_from("<I", a, E._Row(a, 0, (h["a1"], h["a2"], h["a4"], h["a8"])).at[4])[0], 0
    for i in range(many):
        to = a.index(b"\0", at)
        words.setdefault(a[at:to].decode("utf-8", "replace"), i)
        at = to + 1
    rows[0][1] += a[:at]
    rows[0][4] += struct.pack("<I", many)
    sizes: list[int] = []
    types, n = bytearray(), Counter()

    def add(part: int, size: int, form: str, x: Any) -> None:
        rows[part][size] += struct.pack("<" + form, x)

    def scalar(v: Any, part: int, x: Any) -> int:
        """Stores a value and gives its type."""
        k = v.kind
        if x is None:
            x = v.value
        else:
            k = (13 if x else 14) if isinstance(x, bool) else E.DOUBLE if isinstance(x, float) else k
            if k != v.kind and v.kind not in ((13, 14) if isinstance(x, bool) else (E.DOUBLE, 17, 18)):
                raise ValueError(f"type {v.kind} can't be written")
        if k in E.VALUES:
            add(part, *E.VALUES[k], x)
        elif k == 6:
            rows[part][4] += f.parts[v.part][0][v.at:v.at + 4]
        elif k not in E.FIXED:
            raise ValueError(f"type {k}")
        return k

    def put(v: Any, part: int) -> None:
        flag = b[v.mark] & 0xC0
        spot, extra = len(types), b[v.mark + 1:v.mark + 2] if flag & 0x80 else b""
        types.append(0)
        types.extend(extra)
        new = change(v)
        if isinstance(new, tuple):
            m = new[1]
            if v.kind != 8 or v.value or part != 1 or not 0 < len(m) < 256 or any(len(r) != 12 for r in m):
                raise ValueError("a list of matrices can't be written")
            k = 24
            types.append(25)
            add(1, 1, "B", len(m))
            for r in m:
                types.append(E.DOUBLE)
                add(1, 1, "B", 12)
                rows[0][8] += struct.pack("<12d", *r)
            n.update(arrays=1 + len(m), lists=1, items=len(m))
        elif v.kind == 9:
            k = 9
            members(v, part)
        elif v.kind in (8, 10, 24, 25):
            k, count = v.kind, len(v.value)
            add(part, *((1, "B") if k in (24, 25) else (4, "I")), count)
            n["arrays"] += 1
            if k == 8:
                for x in v.value:
                    put(x, part)
            else:
                elem = b[v.mark + 1 + len(extra)]
                if elem & 0x80:
                    raise ValueError("a list with marked types")
                types.append(elem)
                typed(v, 0 if k == 25 else part)
            if k != 25 or count > 100:
                n.update(lists=1, items=count or 1)
        else:
            k = scalar(v, part, new)
        types[spot] = k | flag

    def typed(v: Any, part: int) -> None:
        """The members of a list that share one type. Lists in it still say each what they hold."""
        for x in v.value:
            if x.kind in (24, 25):
                add(part, 1, "B", len(x.value))
                n["arrays"] += 1
                if not x.value:
                    raise ValueError("an empty list in a list")
                types.append(b[x.value[0].mark])
                typed(x, 0 if x.kind == 25 else part)
            elif isinstance(x.value, (list, dict)):
                if x.kind != 9:
                    raise ValueError(f"a list of type {x.kind}")
                members(x, part)
            elif (new := change(x)) is not None and x.kind not in (E.DOUBLE, 11, 12):
                raise ValueError(f"type {x.kind} in a list can't be written")
            else:
                scalar(x, part, new)

    def members(v: Any, part: int) -> None:
        sizes.append(len(v.value))
        n["members"] += len(v.value)
        for name, x in v.value.items():
            add(part, 4, "I", words[name])
            put(x, part)

    put(f.root, 1)
    parts = [bytearray(), bytearray(struct.pack(f"<{len(sizes)}I", *sizes))]
    for p, r in zip(parts, rows):
        for size in (1, 2, 4, 8):
            if r[size]:
                p += bytes(-len(p) % size) + r[size]
    parts[1] += types + E.END
    h = dict(h)
    for i, k in ((0, "a"), (1, "b")):
        for size in (1, 2, 4, 8):
            h[f"{k}{size}"] = len(rows[i][size]) // size
    h.update(types=len(types), counts=min(len(sizes), 0xFFFF) | min(n["arrays"], 0xFFFF) << 16, objects=len(sizes), members=n["members"] + 1, lists=n["lists"], items=n["items"])
    return h, parts


def _same(f: Any) -> bool:
    """Written anew without a change, the file is the same: then this version of the map is understood."""
    h, parts = _write(f, lambda _v: None)
    return h == f.head and bytes(parts[0]) == f.parts[0][0] and bytes(parts[1]) == f.parts[1][0]


def _anew(f: Any, change: Callable[[Any], Any]) -> bytes:
    """The changed world node as a file. Packed without looking for repeats: about 200 KB larger, and nothing can go wrong."""
    E = map_ents
    h, parts = _write(f, change)
    packed = [E.pack(bytes(p), np.zeros(len(p), np.int64)) for p in parts]
    h["a_size"], h["b_size"], h["a_packed"], h["b_packed"] = *map(len, parts), *map(len, packed)
    h["size"], h["packed"] = h["a_size"] + h["b_size"], h["a_packed"] + h["b_packed"]
    block = E.KV3 + struct.pack("<25I", *(h[k] for k in E.HEAD)) + b"".join(packed) + (b"" if f.bare else E.END)
    before = bytearray(f.before)
    struct.pack_into("<I", before, 0, len(before) + len(block))
    struct.pack_into("<I", before, f.entry + 4, len(block))
    return bytes(before) + block


def _rows(m: Any) -> np.ndarray:
    """3 x 4 numbers as a 4 x 4 matrix."""
    return np.vstack([np.asarray(m, float).reshape(3, 4), [0, 0, 0, 1]])


def _here(place: str, models: Any) -> None:
    """Refuses a file of another map, whatever it is called: a map's own models carry its name."""
    found = set(re.findall(r"maps/(\w+)/", " ".join(map(str, models))))
    if not found or not found <= {_map(place)}:
        raise _err("Things can only be moved in the Sandbox and in the Hideout, not in the map of real matches.") if found else _strange("its things are not where they were")


def _still(place: str, f: _Node) -> dict[str, dict[str, Any]]:
    """The pieces of the world node: {id: {"model", "matrix", "draw", "level": 0 = seen at every distance, else a set of bits, 1 = from near, "own", "key": what is the same for pieces of one thing}}"""
    r, out = f.root.value, {}
    _here(place, [o.value["m_renderableModel"].value for k in ("m_sceneObjects", "m_aggregateSceneObjects") for o in r[k].value])
    for i, o in enumerate(r["m_sceneObjects"].value):
        o, m = o.value, _rows(o.value["m_vTransform"].plain())
        out[f"s{i}"] = {"model": o["m_renderableModel"].value, "matrix": m, "draw": None, "level": 0, "own": not np.allclose(m, ONE, atol=1e-4), "key": None}
    for i, a in enumerate(r["m_aggregateSceneObjects"].value):
        a, at = a.value, 0
        for k, p in enumerate(a["m_aggregateMeshes"].value):
            p, m = p.value, ONE
            if own := p["m_bHasTransform"].value:
                m, at = _rows(a["m_fragmentTransforms"].value[at].plain()), at + 1
            lod = p["m_nLODSetupIndex"].value
            origin = a["m_lodSetups"].value[lod].value["m_vLODOrigin"].plain() if lod >= 0 else None
            key = ("place", *np.round(m, 2).ravel()) if own else ("lod", *np.round(origin, 1)) if origin else None
            out[f"a{i}.{k}"] = {"model": a["m_renderableModel"].value, "matrix": m, "draw": p["m_nDrawCallIndex"].value, "level": p["m_nLODGroupMask"].value, "own": bool(own), "key": key}
    return out


def _loose(place: str, f: Any) -> dict[str, dict[str, Any]]:
    """The loose things that have a shape: {id: {"model", "class", "name", "up": what it hangs on, "place", "angles", "scales", "solid"}}"""
    out, ents = {}, f.entities()
    _here(place, [e["model"].value for e in ents if "model" in e])
    for i, e in enumerate(ents):
        g = lambda k, std=None: e[k].plain() if k in e else std  # noqa: E731,B023
        if g("classname") in CLASSES:
            out[f"e{i}"] = {"model": g("model") or "", "class": g("classname"), "name": g("targetname") or "", "up": g("parentname") or "", "place": g("origin"), "angles": g("angles"), "scales": g("scales", [1.0] * 3), "solid": str(g("solid", 0)) not in ("0", "None", "")}
    return out


def turned(angles: Any) -> np.ndarray:
    """pitch, yaw and roll in degrees as a matrix: its columns are forward, left and up."""
    return map_parts._turn(angles).T


def angles_of(m: np.ndarray) -> list[float]:
    """The other way."""
    flat = math.hypot(m[0, 0], m[1, 0])
    if flat > 1e-6:
        a = math.atan2(-m[2, 0], flat), math.atan2(m[1, 0], m[0, 0]), math.atan2(m[2, 1], m[2, 2])
    else:
        a = math.atan2(-m[2, 0], flat), math.atan2(-m[0, 1], m[1, 1]), 0.0
    return [math.degrees(x) for x in a]


def _stands(e: dict[str, Any]) -> np.ndarray:
    m = ONE.copy()
    m[:3, :3], m[:3, 3] = turned(e["angles"]) @ np.diag(e["scales"]), e["place"]
    return m


def _islands(v: np.ndarray, tri: np.ndarray, gap: float = NEAR) -> list[tuple[np.ndarray, np.ndarray, int]]:
    """[(lo, hi, triangles)] of the parts of a shape that lie at least `gap` apart, the largest first."""
    _u, same = np.unique(np.round(v, 1), axis=0, return_inverse=True)
    t = same.reshape(-1)[tri]
    name = np.arange(t.max() + 1)
    while True:
        low, new = name[t].min(1), name.copy()
        for k in range(3):
            np.minimum.at(new, t[:, k], low)
        new = new[new]
        if (new == name).all():
            break
        name = new
    c, (_n, part) = v[tri], np.unique(name[t[:, 0]], return_inverse=True)
    many = np.bincount(part)

    def boxes(lo: np.ndarray, hi: np.ndarray, part: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        a, b = np.full((part.max() + 1, 3), np.inf), np.full((part.max() + 1, 3), -np.inf)
        np.minimum.at(a, part, lo)
        np.maximum.at(b, part, hi)
        return a, b

    lo, hi = boxes(c.min(1), c.max(1), part)
    _n, part = np.unique(np.floor((lo + hi) / 2 / gap), axis=0, return_inverse=True)
    while True:
        part = part.reshape(-1)
        lo, hi, many = *boxes(lo, hi, part), np.bincount(part, many)
        near = [(lo[:, 0] - hi[i:i + 256, None, 0] < gap) & (lo[i:i + 256, None, 0] - hi[:, 0] < gap) for i in range(0, len(lo), 256)]
        for i, x in enumerate(near):
            for k in (1, 2):
                x &= (lo[:, k] - hi[256 * i:256 * i + 256, None, k] < gap) & (lo[256 * i:256 * i + 256, None, k] - hi[:, k] < gap)
        name = np.arange(len(lo))
        while True:
            new = np.concatenate([np.where(x, name, len(lo)).min(1) for x in near])
            new = new[new]
            if (new == name).all():
                break
            name = new
        _n, part = np.unique(name, return_inverse=True)
        if len(_n) == len(lo):
            break
    return sorted(((a, b, int(k)) for a, b, k in zip(lo, hi, many)), key=lambda x: (-float((x[1] - x[0]).max()), -x[2]))


def _kind(x: dict[str, Any]) -> tuple[str, str]:
    """(what a piece is, why it may not be changed or ""), by its materials, its model and its size. `x["islands"]` is only there after the first look."""
    names = [m.removesuffix(".vmat") for m in x["mat"]] or [x["model"]]
    file, side = x["model"], np.sort(x["hi"] - x["lo"])
    outside = "/worldnodes/" not in file
    every, some = (lambda r: all(r.search(n) for n in names)), (lambda r: any(r.search(n) for n in names) or outside and bool(r.search(file)))
    if every(_HIDDEN) or not side[2]:
        return "hidden", "hidden"
    if "overlay" in file.rsplit("/", 1)[-1] or every(_W("overlay")):
        return "sticker", "sticker"
    if some(_SKYLINE):
        return "skyline", "skyline"
    if every(_AIR) or outside and _AIR.search(file):
        return "air", "air"
    kind = "lamp" if some(_LAMP) else "plant" if some(_PLANT) else "small"
    if every(_GLASS):
        return "glass", "glass"
    if some(_GAME):
        return "game", "game"
    if some(_CLOSED):
        return "build", "closed"
    if kind == "small" and some(_WALLS):
        return "build", "build"
    said = kind != "small" or some(_SMALL)
    if some(_WHEELS):
        return "small", "large"
    if not said and (x["tri"] < PLAIN[1] or some(_TRIMS) if not x["own"] else outside and _TRIMS.search(file)):
        return "build", "build"
    if "islands" not in x:
        return kind, ""
    boxes = [(a, b) for a, b, _n in x["islands"]]
    if not said and max((b - a).max() for a, b in boxes) > PLAIN[0]:
        return "build", "build"
    if not said and not x["own"] and any((d := np.sort(b - a))[0] < PANEL[0] and d[1] > PANEL[1] and (b - a)[2] > PANEL[0] for a, b in boxes):
        return "build", "sheet"
    return kind, _fits(kind, boxes, any(_RUG.search(n) for n in names))


def _fits(kind: str, boxes: list[tuple[np.ndarray, np.ndarray]], rug: bool = False) -> str:
    """Why the parts of a piece are too large, a surface or too many, "" when they are not, "sheet?" when they lie flat and there has to be a floor under them."""
    if len(boxes) > MANY:
        return "spread"
    side = [np.sort(hi - lo) for lo, hi in boxes]
    flat = [(lo, hi) for (lo, hi), s in zip(boxes, side) if s[0] < SHEET[0] and s[1] > SHEET[1]]
    if any(hi[2] - lo[2] >= SHEET[0] for lo, hi in flat):
        return "sheet"
    if any(s[2] > (400.0 if rug else SIZE[kind]) or s[1] > (400.0 if rug else SLIM.get(kind, 1e9)) for s in side):
        return "large"
    return "sheet?" if flat else ""


def _shapes(game: Any, place: str, still: dict[str, Any], loose: dict[str, Any], tmp: Path) -> dict[str, dict[str, Any]]:
    """Every piece that has a shape: what `_still` says, and "mat", "v": its points, "tri3": its triangles, "lo", "hi", "tri": how many, in the map."""
    src, name = map_light._source(game, place), _map(place)
    ctrl = map_parts._controls(game._cli("-i", str(src), "-f", f"maps/{name}/worldnodes/", "-b", "CTRL", "--threads", "4"))
    calls = map_parts._calls(game._cli("-i", str(src), "-f", f"maps/{name}/worldnodes/", "-b", "MDAT", "--threads", "4"))
    if not ctrl or not calls:
        raise _strange("its shapes were not found")
    by: dict[str, list[str]] = {}
    for uid, x in [*still.items(), *loose.items()]:
        if x["model"]:
            by.setdefault(x["model"], []).append(uid)
    far = map_parts._outside(game, [n for n in by if n + "_c" not in ctrl], tmp)
    lib, out = map_parts._decoder(game.blender), {}
    with map_parts._File(src) as file:
        for n, ids in by.items():
            own = n + "_c" in ctrl and n + "_c" in calls
            if not own and n not in far:
                continue
            model = map_parts._Model(file.read(n + "_c"), ctrl[n + "_c"], calls[n + "_c"], lib, 1.0) if own else None
            mats = [c[5] for c in calls[n + "_c"]] if own else far[n][1]
            for uid in ids:
                x = still.get(uid) or {**loose[uid], "matrix": _stands(loose[uid]), "own": True, "level": 0, "key": None, "draw": None}
                parts = [x["draw"]] if x["draw"] is not None else range(len(mats))
                some = [model.part(k, only_place=True) if model else far[n][0][k] for k in parts]
                some = [(k, p) for k, p in zip(parts, some) if len(p["tri"])]
                if not some:
                    continue
                first = np.cumsum([0, *(len(p["v"]) for _k, p in some)])
                v = np.concatenate([p["v"] for _k, p in some]) @ x["matrix"][:3, :3].T + x["matrix"][:3, 3]
                out[uid] = {**x, "mat": [mats[k] for k, _p in some], "v": v, "tri3": np.concatenate([p["tri"].astype(np.int64) + f for (_k, p), f in zip(some, first)]), "lo": v.min(0), "hi": v.max(0), "tri": sum(len(p["tri"]) for _k, p in some)}
    return out


def _net(game: Any, place: str, tmp: Path) -> tuple[np.ndarray, list[list[float]]]:
    """(the triangles players bump into, [lo, hi] of the walls that hold the players)"""
    game._cli("-i", str(map_light._source(game, place)), "-f", f"maps/{_map(place)}/world_physics.vmdl_c", "-o", str(tmp / "net") + "/", "-d", "--gltf_export_format", "glb", "-q")
    f = next((tmp / "net").rglob("world_physics_physics.glb"), None)
    if f is None:
        raise _strange("what one bumps into was not found")
    d = np.fromfile(f, np.uint8)
    long = int(d[12:16].view("<u4")[0])
    head = json.loads(d[20:20 + long].tobytes())
    tags = {n.get("name"): [t.lower() for t in (n.get("extras") or {}).get("InteractAs") or []] for n in head["nodes"]}
    tri, room = [], []
    for p in map_scene._parts(head, d[28 + long:], set()):
        t = tags.get(p["name"], [])
        if "playerclip" in t and "citadel_skyclip" not in t:
            room.append(p["v"])
        if not t or {"solid", "contents_solid", "playerclip", "window", "passbullets"} & set(t):
            tri.append(p["v"][p["tri"]])
    if not tri or not room:
        raise _strange("what one bumps into was not found")
    r = np.concatenate(room)
    return np.concatenate(tri), [(r.min(0) - ROOM).tolist(), (r.max(0) + ROOM).tolist()]


def _inside(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> float:
    """Which part of box a is in box b. Flat ones count as an inch thick."""
    lo, hi = a[0] - 0.5, a[1] + 0.5
    return float(np.prod(np.maximum(0, np.minimum(hi, b[1]) - np.maximum(lo, b[0])) / (hi - lo)))


def _touch(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> bool:
    """Two boxes stand in, on or beside each other: along two sides most of the smaller one is covered, along the third there is no gap."""
    over = np.minimum(a[1], b[1]) - np.maximum(a[0], b[0])
    part = np.sort(over / np.maximum(np.minimum(a[1] - a[0], b[1] - b[0]), 1.0))
    return bool((over > -BESIDE).all() and part[1] >= 0.6)


def _covered(x: dict[str, Any], floor: list[dict[str, Any]]) -> bool:
    """There is a floor right under all of a rug."""
    p = np.concatenate([x["v"], x["v"][x["tri3"]].mean(1)])
    lo, hi = x["lo"] - [0, 0, NEAR], x["hi"] + [0, 0, 1]
    good = np.zeros(len(p), bool)
    for f in floor:
        if (f["lo"] > hi).any() or (f["hi"] < lo).any():
            continue
        c = f["v"][f["tri3"]]
        for a, b, d in c[((c.min(1) <= hi) & (c.max(1) >= lo)).all(1)]:
            k = (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])
            if abs(k) < 1e-6:
                continue
            u = ((p[:, 0] - a[0]) * (d[1] - a[1]) - (p[:, 1] - a[1]) * (d[0] - a[0])) / k
            w = ((b[0] - a[0]) * (p[:, 1] - a[1]) - (b[1] - a[1]) * (p[:, 0] - a[0])) / k
            z = a[2] + u * (b[2] - a[2]) + w * (d[2] - a[2])
            good |= (u > -1e-4) & (w > -1e-4) & (u + w < 1 + 1e-4) & (z <= p[:, 2] + 1) & (z >= p[:, 2] - NEAR)
    return bool(good.all())


def _order(uid: str) -> tuple[int, ...]:
    return ("esa".index(uid[0]), *map(int, uid[1:].split(".")))


def _group(pieces: dict[str, dict[str, Any]], loose: dict[str, Any]) -> list[list[str]]:
    """What belongs together:"""
    up = {n: n for n in pieces}

    def root(n: str) -> str:
        while up[n] != n:
            up[n] = up[up[n]]
            n = up[n]
        return n

    keys: dict[Any, str] = {}
    for n, x in pieces.items():
        if x["key"] is not None:
            up[root(n)] = root(keys.setdefault(x["key"], n))
    main = {n: x["islands"][0][:2] for n, x in pieces.items() if "islands" in x and x["kind"][0] in SIZE}
    baked = sorted((n for n in main if not pieces[n]["own"] and not pieces[n]["why"] and n[0] != "e"), key=_order)
    boxes = {n: main[n] for n in baked}
    for n in baked:
        if (r := root(n)) != n:
            boxes[r] = tuple(f([boxes.get(r, main[n])[i], main[n][i]], 0) for i, f in enumerate((np.min, np.max)))
    going = True
    while going:
        going = False
        for i, a in enumerate(baked):
            for b in baked[i + 1:]:
                if root(a) == root(b) or not _touch(main[a], main[b]):
                    continue
                p, q = boxes[root(a)], boxes[root(b)]
                both = np.minimum(p[0], q[0]), np.maximum(p[1], q[1])
                soft = {pieces[a]["kind"][0], pieces[b]["kind"][0]} <= {"plant", "lamp"}
                if _fits("plant" if soft else "small", [both]) in ("", "sheet", "sheet?"):
                    up[root(b)] = root(a)
                    boxes[root(a)] = both
                    going = True
    tops = {}
    for n in main:
        if pieces[n]["own"] and pieces[n]["kind"] == ("plant", "") and n[0] != "e":
            tops.setdefault(root(n), []).append(n)
    tops = {r: (np.min([main[n][0] for n in L], 0), np.max([main[n][1] for n in L], 0)) for r, L in tops.items()}
    for n in baked:
        over = [r for r, box in tops.items() if min(box[1] - box[0]) > SHEET[0] and _inside(main[n], box) >= 0.8]
        if over and root(n) not in over:
            up[root(n)] = min(over, key=lambda r: float(np.prod(tops[r][1] - tops[r][0])))
    hosts = [n for n in loose if n in pieces and (pieces[n]["why"] == "game" or loose[n]["class"] == SHOP) and min(pieces[n]["hi"] - pieces[n]["lo"]) > SHEET[0]]
    for h in hosts:
        for n in main:
            if n[0] != "e" and _inside(main[n], (pieces[h]["lo"], pieces[h]["hi"])) >= 0.6 and len(pieces[n]["islands"]) <= MANY:
                up[root(n)] = root(h)
    out: dict[str, list[str]] = {}
    for n in sorted(pieces, key=_order):
        out.setdefault(root(n), []).append(n)
    return list(out.values())


def _make(game: Any, place: str) -> dict[str, Any]:
    """{"stamp", "room": where the players are, "things"}, out of the installed game. A few seconds."""
    node, ents = map_light.read_file(game, place, NODE), map_light.read_file(game, place, ENTITIES)
    f = _open(node, True)
    try:
        if not _same(f):
            raise ValueError("its list of things is written in another way")
        still, loose = _still(place, f), _loose(place, _open(ents))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error) as exc:
        raise _strange(f"its things are written differently than expected ({exc})") from None
    game.cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=game.cache, prefix="things_", ignore_cleanup_errors=True) as t:
        tmp = Path(t)
        pieces = _shapes(game, place, still, loose, tmp)
        net, room = _net(game, place, tmp)
    for n, x in pieces.items():
        kind, why = _kind(x)
        if n in loose:
            e = loose[n]
            if e["class"] == SHOP:
                why = ""
            elif e["class"] not in ("prop_dynamic", "citadel_prop_dynamic") or e["name"] or e["up"] or _CLOSED.search(e["model"].rsplit("/", 1)[-1]):
                kind, why = "game", "game"
        x["kind"], x["why"] = (kind, why), why
        if n in loose and why == "game":
            x["islands"] = [(x["lo"], x["hi"], x["tri"])]
        elif not why:
            x["islands"] = [(x["lo"], x["hi"], x["tri"])] if x["own"] else _islands(x["v"], x["tri3"])
            if n not in loose or loose[n]["class"] != SHOP:
                x["kind"] = _kind(x)
                x["why"] = x["kind"][1]
    floor = [x for x in pieces.values() if x["kind"][0] == "build"]
    for x in pieces.values():
        if x["why"] == "sheet?":
            x["why"] = "" if _covered(x, floor) else "sheet"
    net = net[np.argsort(net[:, :, 0].min(1))]
    low, high = net.min(1), net.max(1)
    width = np.linalg.norm(np.cross(net[:, 1] - net[:, 0], net[:, 2] - net[:, 0]), axis=1) / 2

    def bumps(lo: np.ndarray, hi: np.ndarray) -> bool:
        """Part of the net has the size and the place of this box."""
        a, b = np.searchsorted(low[:, 0], (lo[0] - 4, hi[0] + 4))
        k = a + np.flatnonzero(((low[a:b] > lo - 4) & (high[a:b] < hi + 4)).all(1))
        d = np.maximum(hi - lo, 1)
        return len(k) > 0 and float(width[k].sum()) > 0.07 * 2 * (d[0] * d[1] + d[1] * d[2] + d[0] * d[2]) and bool((high[k].max(0) - low[k].min(0) > [0.25, 0.25, 0.4] * d).all())

    blocks: dict[str, bool] = {}

    def walls(model: str) -> bool:
        """A model has something one bumps into."""
        if model not in blocks:
            try:
                d = game.read(model + "_c")
                _s, _h, _v, off, n = struct.unpack_from("<IHHII", d)
                blocks[model] = any(d[8 + off + 12 * i:12 + off + 12 * i] == b"PHYS" for i in range(min(n, 64)))
            except (RuntimeError, struct.error):
                blocks[model] = False
        return blocks[model]

    fixed = [(n, x["lo"], x["hi"]) for n, x in pieces.items() if x["why"] and x["kind"][0] in (*SIZE, "glass") and n[0] != "e"]
    fixed = [(a, b) for n, lo, hi in fixed for a, b in ([(i[0], i[1]) for i in _islands(pieces[n]["v"], pieces[n]["tri3"])] if (hi - lo).max() > NEAR else [(lo, hi)])]
    away = np.array([a for a, _b in fixed]), np.array([b for _a, b in fixed])

    def left(lo: np.ndarray, hi: np.ndarray) -> bool:
        """Something that can't be changed stands inside of this box."""
        a, b = away[0] - 0.5, away[1] + 0.5
        return bool(fixed) and bool((np.prod(np.maximum(0, np.minimum(hi + 4, b) - np.maximum(lo - 4, a)) / (b - a), axis=1) >= 0.6).any())

    out: dict[str, Any] = {}
    for ids in _group(pieces, loose):
        x, whys = pieces[ids[0]], [pieces[n]["why"] for n in ids]
        near = [n for n in ids if not pieces[n]["level"] or pieces[n]["level"] & 1] or ids
        kinds = Counter(pieces[n]["kind"][0] for n in near)
        shop = ids[0] in loose and loose[ids[0]]["class"] == SHOP
        why = "game" if "game" in whys else "" if shop else next((w for w in ("closed", "build", "large", "sheet", "spread", "skyline", "sticker", "hidden", "air") if w in whys), "glass" if set(whys) == {"glass"} else "")
        kind = "game" if why == "game" else "small" if shop else next((k for k in ("build", "plant", "lamp", "small") if k in kinds), kinds.most_common(1)[0][0])
        isles = [(pieces[n]["islands"] if "islands" in pieces[n] else [(pieces[n]["lo"], pieces[n]["hi"], 0)]) for n in ids]
        if why:
            lo, hi, also = np.min([pieces[n]["lo"] for n in ids], 0), np.max([pieces[n]["hi"] for n in ids], 0), []
        else:
            lo, hi = np.min([i[0][0] for i in isles], 0), np.max([i[0][1] for i in isles], 0)
            also = []
            for a, b, _n in (y for i in isles for y in i[1:]):
                if (np.maximum(a - hi, lo - b) < NEAR).all():
                    lo, hi = np.minimum(lo, a), np.maximum(hi, b)
                elif not any((np.maximum(a - d, c - b) < NEAR).all() for c, d in also):
                    also.append((a, b))
            also = [[a.round(2).tolist(), b.round(2).tolist()] for a, b in also]
            if len(also) >= APART:
                why = "spread"
            elif not shop:
                why = _fits(kind, [(lo, hi)], any(_RUG.search(m) for n in ids for m in pieces[n]["mat"])).rstrip("?")
                why = "" if why == "sheet" else why
                if not why and ids[0] not in loose and left(lo, hi):
                    why = "part"
        goes = {("goes" if loose[n]["solid"] and walls(loose[n]["model"]) else "none") if n in loose else "stays" if not why and bumps(*pieces[n]["islands"][0][:2]) else "none" for n in ids}
        solid = "part" if {"goes", "stays"} <= goes else next((s for s in ("stays", "goes") if s in goes), "none")
        out[ids[0]] = {"id": ids[0], "ids": ids, "kind": kind, "model": x["model"], "own": x["own"], "lo": lo.round(2).tolist(), "hi": hi.round(2).tolist(), "also": also, "matrix": x["matrix"].tolist(), "may": not why, "why": WHY[why] if why else "", "solid": solid}
    seen = {n for x in out.values() for n in x["ids"]}
    for n in [*still, *loose]:
        if n not in seen:
            out[n] = {"id": n, "ids": [n], "kind": "game" if n in loose else "hidden", "model": (still.get(n) or loose[n])["model"], "own": True, "lo": None, "hi": None, "also": [], "matrix": (still[n]["matrix"] if n in still else _stands(loose[n])).tolist(), "may": False, "why": WHY["game" if n in loose else "hidden"], "solid": "none"}
    return {"stamp": _stamp(node, ents), "room": room, "things": dict(sorted(out.items(), key=lambda x: _order(x[0])))}


def _stamp(node: bytes, ents: bytes) -> str:
    return f"{zlib.crc32(ents, zlib.crc32(node)):08x}"


def _known(game: Any, place: str) -> dict[str, Any]:
    """What `_make` says, kept for each version of the map."""
    import modkit  # noqa: F401
    from kit_base import load_cached
    _map(place)
    try:
        st = map_light._source(game, place).stat()
    except OSError:
        raise _err(f"The map of the {PLACES[place][0]} could not be read. {map_light.LATE}") from None
    return load_cached(game.cache / "map_things" / f"{place}_{V}_{zlib.crc32(repr((st.st_size, st.st_mtime_ns)).encode()):08x}.pkl", lambda: _make(game, place))


def things(game: Any, place: str) -> dict[str, dict[str, Any]]:
    """Everything in this map, {id: thing}, see the top of this file."""
    return _known(game, place)["things"]


def stamp(game: Any, place: str) -> str:
    """Which version of the map the ids belong to. Kept with the changes: after an update the same number can be another thing."""
    return _known(game, place)["stamp"]


def _matrix(c: Any, what: str) -> np.ndarray:
    """A change as a matrix, checked as far as that goes without the map."""
    if isinstance(c, str):
        if c != "hide":
            raise _err(f"What to do with {what} can't be read.")
        d = ONE.copy()
        d[2, 3] = -AWAY
        return d
    if not isinstance(c, (list, tuple)) or len(c) != 16 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not abs(x) <= 1e6 for x in c):
        raise _err(f"The new place of {what} can't be read.")
    d = np.array(c, float).reshape(4, 4)
    if not np.allclose(d[3], [0, 0, 0, 1], atol=1e-6):
        raise _err(f"The new place of {what} can't be read.")
    d[3] = 0, 0, 0, 1
    if np.linalg.det(d[:3, :3]) <= 0:
        raise _err(f"{what[:1].upper() + what[1:]} is mirrored or flat now, and the game can't show it like that. Give it a size above 0 in all directions.")
    s = np.linalg.svd(d[:3, :3], compute_uv=False)
    if s[0] > SIZES[1] * 1.0001 or s[-1] < SIZES[0] * 0.9999:
        raise _err(f"{what[:1].upper() + what[1:]} is too large or too small now. It can be made up to {SIZES[1]:g} times as large and down to a tenth.")
    return d


def _corners(lo: Any, hi: Any) -> np.ndarray:
    return np.array([[(lo, hi)[i >> k & 1][k] for k in range(3)] + [1.0] for i in range(8)])


def _skewed(m: np.ndarray) -> float:
    """How far the three directions of a matrix are from standing upright on each other."""
    n = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-12)
    return float(np.abs(n.T @ n - np.eye(3)).max())


def _name(x: dict[str, Any] | None, uid: str) -> str:
    return {"plant": "the plant ", "lamp": "the lamp "}.get((x or {}).get("kind", ""), "the thing ") + uid


def check(place: str, changes: Any, game: Any = None) -> Change:
    """The changes from anywhere, in range and in order; what changes nothing falls out. With the game it is also asked whether the map has these things, whether they may be changed and where they end up,"""
    _map(place)
    if changes is None:
        return {}
    if not isinstance(changes, dict) or len(changes) > MOST:
        raise _err("The changed things can't be read." if not isinstance(changes, dict) else f"These are too many things: at most {MOST} can be changed.")
    known = _known(game, place) if game is not None and changes else None
    whose = {n: x for x in known["things"].values() for n in x["ids"]} if known else {}
    got: dict[str, tuple[Any, np.ndarray]] = {}
    for uid, c in changes.items():
        if not isinstance(uid, str) or not re.fullmatch(r"[se][0-9]{1,6}|a[0-9]{1,6}\.[0-9]{1,6}", uid):
            raise _err("One of the things has a name that can't be read. Load the map in Blender again.")
        x = whose.get(uid)
        d = _matrix(c, what := _name(x, uid))
        if known:
            if x is None:
                raise _err(f"The {PLACES[place][0]} has no thing called {uid}. Deadlock was probably updated: load the map in Blender again and move your things anew.")
            if not x["may"]:
                if np.allclose(d, ONE, atol=1e-6):
                    continue
                raise _err(f"{what[:1].upper() + what[1:]} can't be changed. {x['why']}")
            old, box = np.array(x["matrix"]), _corners(x["lo"], x["hi"])
            new = box @ d.T
            if c != "hide":
                if np.abs(new - box).max() < 0.02:
                    d, c = ONE, None
                elif _skewed(d @ old) > max(2e-3, 2 * _skewed(old)):
                    raise _err(f"{what[:1].upper() + what[1:]} is slanted now, and the game can't show it like that. In Blender, resize it along its own directions, or before you turn it.")
                else:
                    mid, lo, hi = new.mean(0)[:3], np.minimum(known["room"][0], box.min(0)[:3] - ROOM), np.maximum(known["room"][1], box.max(0)[:3] + ROOM)
                    if (mid < lo).any() or (mid > hi).any() or np.abs(new[:, :3]).max() > FAR:
                        raise _err(f"{what[:1].upper() + what[1:]} would be outside of the map. Move it back a bit.")
            uid = x["id"]
            if uid in got and np.abs(box @ (got[uid][1] - d).T).max() > 0.05:
                raise _err(f"The parts of {_name(x, uid)} were moved in different ways. They are one thing in the map, so they have to stay together.")
        elif c != "hide" and np.allclose(d[:3, :3], ONE[:3, :3], atol=1e-7) and np.abs(d[:3, 3]).max() < 1e-3:
            c = None
        got[uid] = c if c in ("hide", None) else [float(v) for v in d.ravel()], d
    return {k: c for k, (c, _d) in sorted(got.items(), key=lambda x: _order(x[0])) if c is not None}


def _change_still(place: str, data: bytes, want: dict[str, np.ndarray]) -> bytes:
    """The world node with these pieces changed."""
    f = _open(data, True)
    all_, r = _still(place, f), f.root.value
    new: dict[int, tuple[Any, Any]] = {}
    big = False

    def number(v: Any, x: Any) -> None:
        new[id(v)] = v, float(np.float32(x))

    def lies(flags: Any) -> None:
        if isinstance(flags.value, int) and flags.value & BAKED:
            new[id(flags)] = flags, flags.value & ~BAKED

    for i, o in enumerate(r["m_sceneObjects"].value):
        if (d := want.get(f"s{i}")) is None:
            continue
        for row, line in zip(o.value["m_vTransform"].value, d @ all_[f"s{i}"]["matrix"]):
            for v, x in zip(row.value, line):
                number(v, x)
        lies(o.value["m_nObjectTypeFlags"])
        place_ = o.value["m_vLightingOrigin"].value
        p = np.array([v.value for v in place_])
        if np.abs(p).max() < 1e6:
            for v, x in zip(place_, (d @ [*p, 1])[:3]):
                number(v, x)
    for i, a in enumerate(r["m_aggregateSceneObjects"].value):
        a = a.value
        pieces = [p.value for p in a["m_aggregateMeshes"].value]
        mine = {k: want[f"a{i}.{k}"] for k in range(len(pieces)) if f"a{i}.{k}" in want}
        if not mine:
            continue
        old, lists = [all_[f"a{i}.{k}"] for k in range(len(pieces))], a["m_fragmentTransforms"]
        now = [mine.get(k, ONE) @ x["matrix"] for k, x in enumerate(old)]
        if all(x["own"] for x in old):
            for k in mine:
                for v, x in zip(lists.value[k].value, now[k][:3].ravel()):
                    number(v, x)
        elif not any(x["own"] for x in old) and not lists.value:

            big = True
            new[id(lists)] = lists, ("matrices", [[float(np.float32(x)) for x in m[:3].ravel()] for m in now])
            for p in pieces:
                new[id(p["m_bHasTransform"])] = p["m_bHasTransform"], True
            for flags in (a["m_allFlags"], a["m_anyFlags"], *(p["m_objectFlags"] for p in pieces)):
                lies(flags)
        else:
            raise _strange("some pieces of a thing have a place and some have not")
        for k, d in mine.items():
            if (lod := pieces[k]["m_nLODSetupIndex"].value) >= 0:
                if any(p["m_nLODSetupIndex"].value == lod and (q not in mine or not np.allclose(mine[q], d)) for q, p in enumerate(pieces)):
                    raise _strange("the shapes for near and for far don't belong together")
                place_ = a["m_lodSetups"].value[lod].value["m_vLODOrigin"].value
                for v, x in zip(place_, (d @ [*(v.value for v in place_), 1])[:3]):
                    number(v, x)
    new = {k: (v, x) for k, (v, x) in new.items() if v.value != x}
    if not new:
        return data
    out = _anew(f, lambda v: new[id(v)][1] if id(v) in new else None) if big else f.put(list(new.values()))
    E = map_ents
    for v, x in new.values():
        v.value = [E._Value(25, [E._Value(E.DOUBLE, y, 0, 0, 0, False) for y in r], 0, 1, 0, False) for r in x[1]] if isinstance(x, tuple) else x
    g = _open(out, True)
    if repr(g.root.plain()) != repr(f.root.plain()):
        raise _err("The things could not be changed: the new file is not as it should be. Nothing was written.")
    _moved(all_, _still(place, g), want)
    return out


def _moved(old: dict[str, Any], new: dict[str, Any], want: dict[str, np.ndarray]) -> None:
    """Looks once more, by where everything stands: these pieces and no others."""
    if list(old) != list(new) or any(np.abs((want[n] @ x["matrix"] if n in want else x["matrix"]) - new[n]["matrix"]).max() > (0.02 if n in want else 1e-3) or x["model"] != new[n]["model"] for n, x in old.items()):
        raise _err("The things could not be changed: some are not where they should be. Nothing was written.")


def _change_loose(place: str, data: bytes, want: dict[str, np.ndarray]) -> bytes:
    """The entity file with these loose things changed."""
    f = _open(data)
    all_, ents = _loose(place, f), f.entities()
    new = []
    for uid, d in want.items():
        e, x = ents[int(uid[1:])], all_[uid]
        m = d[:3, :3] @ turned(x["angles"]) @ np.diag(x["scales"])
        size = np.linalg.norm(m, axis=0)
        t = m / size
        if _skewed(m) > 3e-3 or np.linalg.det(t) < 0 or min(x["scales"]) <= 0:
            raise _err(f"The thing {uid} is slanted or mirrored now, and the game can't show it like that.")
        at = (d @ [*x["place"], 1])[:3]
        for key, was, now in (("origin", x["place"], at), ("angles", x["angles"], angles_of(t)), ("scales", x["scales"], size)):
            if key == "angles" and np.allclose(turned(was), t, atol=1e-5) or key != "angles" and np.allclose(was, now, atol=1e-4):
                continue
            new += [(v, float(np.float32(y))) for v, y in zip(e[key].value, now)]
    new = [(v, x) for v, x in new if v.value != x]
    if not new:
        return data
    out = f.put(new)
    for v, x in new:
        v.value = x
    g = _open(out)
    if repr(g.root.plain()) != repr(f.root.plain()):
        raise _err("The things could not be changed: the new file is not as it should be. Nothing was written.")
    see = lambda L: {n: {**x, "matrix": _stands(x)} for n, x in L.items() if x["angles"] is not None}  # noqa: E731
    _moved(see(all_), see(_loose(place, g)), want)
    return out


def change(game: Any, place: str, changes: Any, ents: bytes | None = None, of: str | None = None) -> dict[str, bytes]:
    """{path in the map: its bytes} for the two files, with these things changed; without changes the game's own bytes. Always from the game's own map, never from a changed one."""
    name = _map(place)
    node, own = map_light.read_file(game, place, NODE), map_light.read_file(game, place, ENTITIES)
    ents = own if ents is None else ents
    want: dict[str, np.ndarray] = {}
    if changes:
        known = _known(game, place)
        if known["stamp"] != _stamp(node, own) or of is not None and of != known["stamp"]:
            raise _err(f"Deadlock was updated since you moved things in the {PLACES[place][0]}, and they can't be told apart any more. Load the map in Blender again and move them anew.")
        for uid, c in check(place, changes, game).items():
            d = _matrix(c, uid)
            want.update({n: d for n in known["things"][uid]["ids"]})
    try:
        loose = {n: d for n, d in want.items() if n[0] == "e"}
        if loose:
            a, b = _loose(place, _open(own)), _loose(place, _open(ents))
            if a != b:
                raise _err("The things could not be changed: some of them were moved already. Nothing was written.")
            ents = _change_loose(place, ents, loose)
        if len(want) > len(loose):
            node = _change_still(place, node, {n: d for n, d in want.items() if n[0] != "e"})
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error) as exc:
        raise _strange(f"its things can't be written ({exc})") from None
    return {f"maps/{name}/{NODE}": node, f"maps/{name}/{ENTITIES}": ents}


def told(thing: dict[str, Any], c: Any = "hide") -> list[str]:
    """What somebody should know who changes this thing like this, in sentences."""
    if not thing["may"]:
        return [thing["why"]]
    hide, how = c == "hide", thing["solid"]
    out = [{"stays": "You still bump into its old place." if hide else "You still bump into its old place, and at the new one you can walk through it.",
            "goes": "You can walk through its old place." if hide else "You bump into it at its new place.",
            "part": "You still bump into parts of it at its old place.",
            "none": "" if hide else "You can walk through it."}[how]]
    if any(n[0] != "e" for n in thing["ids"]):
        out.append("Its shadow stays on the wall and on the floor.")
        if not hide and not thing["own"]:
            out.append("It keeps the light of its old place, and a side that stood against a wall is black.")
    if thing["kind"] == "lamp":
        out.append("Its light stays where it was. The light is a lamp of its own on the map.")
    if thing["also"]:
        out.append("A small part at another place goes along, because the map keeps both as one piece.")
    return [x for x in out if x]


_TO = ONE.copy()
_TO[:3, :3] = map_parts.AXES * map_parts.INCH
_BACK = ONE.copy()
_BACK[:3, :3] = map_parts.AXES.T / map_parts.INCH


def for_blender(game: Any, place: str, folder: Path) -> None:
    """Adds to a package of tools/map_parts.py what may be changed for the game: "stamp", and "may" {number: [the thing it belongs to, "" or why not]}."""
    d, all_ = json.loads((folder / "parts.json").read_text(encoding="utf-8")), things(game, place)
    may = {i: [t["id"], "" if t["may"] else t["why"]] for t in all_.values() for i in t["ids"]}
    with np.load(folder / d["files"]["things"], allow_pickle=False) as z:
        d["may"] = {i: may[i] for i in z["id"].tolist() if i in may}
    d["stamp"] = stamp(game, place)
    map_parts._write(folder / "parts.json", json.dumps(d))


def from_blender(old: Any, new: Any) -> list[float]:
    """The change of a thing whose object had the matrix_world `old` in Blender and has `new` now (4 rows of 4 numbers each)."""
    a, b = (np.asarray(m, float) for m in (old, new))
    if a.shape != (4, 4) or b.shape != (4, 4) or not np.isfinite(a).all() or not np.isfinite(b).all() or abs(np.linalg.det(a[:3, :3])) < 1e-12:
        raise _err("The place of a thing in Blender can't be read.")
    return [float(x) for x in (_BACK @ b @ np.linalg.inv(a) @ _TO).ravel()]


def to_blender(c: Any, old: Any) -> list[list[float]]:
    """The other way: the matrix_world of an object that had `old`, with this change."""
    return (_TO @ _matrix(c, "the thing") @ _BACK @ np.asarray(old, float)).tolist()
