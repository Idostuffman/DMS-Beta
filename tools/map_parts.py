"""The map of real matches for Blender, whole or in parts, with every thing on its own. Only for pictures and videos: nothing here can write a map for the game."""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import tempfile
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np

from tools import map_ents, map_lamps, map_light, map_scene, stage

V = 1
PLACES = {"match": ("map of real matches", "dl_midtown"), "sandbox": ("Sandbox", "new_player_basics"), "hideout": ("Hideout", "dl_hideout")}
KINDS = {"build": "Buildings and streets", "small": "Small objects", "plant": "Plants", "lamp": "Lamps and candles", "skyline": "Skyline far away", "sticker": "Signs, dirt and lines on walls and floor"}
PICTURES = {"full": 512, "small": 128, "none": 0}
DETAIL = ("full", "light")
EDGE = 10752.0
FAR = 16384.0
LEAST = 256.0
BOXES = 32
PORTION = 1_500_000
CELL = 256.0
LONG = 300.0
INCH = 0.0254
AXES = np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]], np.float32)
KEEPS = 200, 10, 0.2, 400
SPARE = 2_000_000_000
PER_TRIANGLE = {"full": 36, "light": 38}
Log = Callable[[str], None]
Stop = threading.Event | None
_LOCK = threading.RLock()


AREAS = (("york", "York, yellow lane", 1, (3, 13, 14)), ("broadway", "Broadway, blue lane", 4, (4, 15, 16)), ("greenwich", "Greenwich, green lane", 6, (5, 17, 18)), ("pit", "Middle with the pit", None, (10,)),
         ("base_king", "Base of the Hidden King", None, (1,)), ("base_mother", "Base of the Archmother", None, (2,)),
         ("jungle_plaza", "Jungle, York to Broadway, north: Plaza", None, (8, 19)), ("jungle_lot", "Jungle, York to Broadway, south: Haunted Lot", None, (6,)),
         ("jungle_theater", "Jungle, Broadway to Greenwich, north: Theater", None, (9,)), ("jungle_chinatown", "Jungle, Broadway to Greenwich, south: Chinatown", None, (7, 20)),
         ("canal_york", "Canal at York", None, (12,)), ("canal_park", "Canal at the park", None, (11,)))
REST = ("around", "Around the map")
LANES = {1: (241, 204, 48), 4: (41, 177, 204), 6: (89, 178, 71)}
SHARE, PATCH = 0.02, 40000.0
PIT, DEEP = 10, -256.0


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _late(place: str, why: str = "") -> Exception:
    return _err(f"The {_called(place)} could not be read. {map_light.LATE}" + (f"\n({why})" if why else ""))


def _called(place: str) -> str:
    return PLACES[place][0] if place == "match" else f"map of the {PLACES[place][0]}"


def _place(place: Any) -> str:
    if not isinstance(place, str) or place not in PLACES:
        raise _err("Deadlock Modding Studio doesn't know this map.")
    return place


def _some(v: Any, known: Any, what: str) -> list[str]:
    if not isinstance(v, (list, tuple)) or len(v) > 100 or not all(isinstance(x, str) for x in v):
        raise _err(f"The choice of {what} can't be read.")
    if odd := [x for x in v if x not in known]:
        raise _err(f"The studio doesn't know these {what}: {', '.join(x[:40] for x in odd[:5])}.")
    return [k for k in known if k in v]


def check(choice: Any) -> dict[str, Any]:
    """The choice, complete and in range. It may come from anywhere."""
    if not isinstance(choice, dict) or not all(isinstance(k, str) for k in choice):
        raise _err("What was chosen of the map can't be read.")
    if odd := set(choice) - {"place", "areas", "boxes", "kinds", "pictures", "detail"}:
        raise _err(f"What was chosen of the map can't be read. It has unknown parts: {', '.join(x[:40] for x in sorted(odd)[:5])}.")
    place = _place(choice.get("place", "match"))
    areas = choice.get("areas", [])
    if areas != "all":
        if place != "match" and areas:
            raise _err(f"The {_called(place)} has no areas. It comes as a whole or in boxes.")
        areas = _some(areas, [a[0] for a in AREAS] + [REST[0]], "areas")
    boxes = choice.get("boxes") or []
    if not isinstance(boxes, (list, tuple)) or len(boxes) > BOXES:
        raise _err(f"The boxes can't be read. At most {BOXES} can be drawn.")
    out = []
    for b in boxes:
        if not isinstance(b, (list, tuple)) or len(b) != 4 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not -2 * FAR <= x <= 2 * FAR for x in b):
            raise _err("One of the boxes can't be read. Draw it again.")
        x0, y0, x1, y1 = (float(x) for x in (min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])))
        if min(x1 - x0, y1 - y0) < LEAST:
            raise _err("One of the boxes is too small. Draw it larger.")
        out.append([x0, y0, x1, y1])
    if not areas and not out:
        raise _err("Nothing of the map is chosen yet. Choose an area, draw a box, or take the full map.")
    kinds = _some(choice.get("kinds", [k for k in KINDS if k != "skyline"]), list(KINDS), "kinds of things")
    if not kinds:
        raise _err("No kind of things is chosen. Switch on at least one, for example buildings and streets.")
    pictures, detail = choice.get("pictures", "small"), choice.get("detail", "full")
    if not isinstance(pictures, str) or pictures not in PICTURES:
        raise _err("The colour pictures can only be full, small or none.")
    if not isinstance(detail, str) or detail not in DETAIL:
        raise _err("The detail can only be full or light.")
    return {"place": place, "areas": areas, "boxes": out, "kinds": kinds, "pictures": pictures, "detail": detail}


_FORM = {6: ("<f4", 3), 16: ("<f4", 2), 28: ("u1", 4), 34: ("<f2", 2), 35: ("<u2", 2), 37: ("<i2", 2), 42: ("<u4", 1)}


@lru_cache(4)
def _decoder(blender: str) -> Any:
    """The game packs its shapes with meshoptimizer, and Blender brings its reader along."""
    f = Path(blender).parent / "blender.shared/meshoptimizer.dll"
    if not blender or not Path(blender).is_file():
        raise _err("Blender was not found.\nPress Settings, then \"Check My Setup\".")
    try:
        lib = ctypes.CDLL(str(f))
        for n in ("meshopt_decodeVertexBuffer", "meshopt_decodeIndexBuffer"):
            f_ = getattr(lib, n)
            f_.restype, f_.argtypes = ctypes.c_int, [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    except (OSError, AttributeError):
        raise _err("This Blender is too old for the map. Install Blender 5.2 or newer and choose it in Settings, \"Check My Setup\".") from None
    return lib


class _File:
    """The game's map file, only read."""

    def __init__(self, f: Path, stop: Stop = None) -> None:
        self.f, self.stop = f.open("rb"), stop
        self.head, self.at = map_light._index(self.f)

    def __enter__(self) -> "_File":
        return self

    def __exit__(self, *_: Any) -> None:
        self.f.close()

    def read(self, rel: str) -> bytes:
        e = self.at[rel]
        return e.first + b"".join(map_light._pieces(self.f, 28 + self.head[2] + e.at, e.size, self.stop))


def _blocks(text: str) -> Iterator[tuple[str, str]]:
    """(file, what the unpacker says about it)"""
    for m in re.finditer(r"^\[\d+/\d+\] (\S+)[^\n]*\n(.*?)(?=^\[\d+/\d+\] |\Z)", text, flags=re.M | re.S):
        yield m[1], m[2]


def _controls(text: str) -> dict[str, dict[str, Any]]:
    """{model: how its buffers are laid out}, for those with one mesh."""
    out = {}
    for name, b in _blocks(text):
        if "<!-- kv3" in b:
            m = map_scene._data(b)["embedded_meshes"]
            if len(m) == 1:
                out[name] = {"v": [[x["m_nBlockIndex"], x["m_nElementCount"], x["m_nElementSizeInBytes"], x["m_bMeshoptCompressed"],
                                    [[y["m_pSemanticName"].upper(), y["m_nSemanticIndex"], y["m_Format"], y["m_nOffset"]] for y in x["m_inputLayoutFields"]]] for x in m[0]["m_vertexBuffers"]],
                             "i": [[x["m_nBlockIndex"], x["m_nElementCount"], x["m_nElementSizeInBytes"], x["m_bMeshoptCompressed"]] for x in m[0]["m_indexBuffers"]]}
    return out


def _calls(text: str) -> dict[str, list[list[Any]]]:
    """{model: [[first index, how many, first point, buffers of points, buffer of indices, material] for each part]}"""
    out = {}
    for name, b in _blocks(text):
        L = []
        for c in b.split("\n\t\t\t\t\tm_flUvDensity = ")[1:]:
            n = lambda k: int(re.search(rf"\n\t{{5}}{k} = (-?\d+)", c)[1])  # noqa: E731,B023
            h = lambda k: [int(x) for x in re.findall(r"m_hBuffer = (\d+)", re.search(rf"\n\t{{5}}{k} = *\n\t{{5}}([\[{{].*?\n\t{{5}}[\]}}])", c, re.S)[1])]  # noqa: E731,B023
            mat = re.search(r'\n\t{5}m_material = \w+:"([^"]*)"', c)
            L.append([n("m_nStartIndex"), n("m_nIndexCount"), n("m_nBaseVertex"), h("m_vertexBuffers"), h("m_indexBuffer")[0], mat[1] if mat else ""])
        if L:
            out[name] = L
    return out


def _normals(a: np.ndarray) -> np.ndarray:
    """A direction out of its packed form: 10 bits each for x and y of an octahedron."""
    a = a.reshape(-1)
    x, y = (a >> 12 & 1023) / np.float32(1023) * 2 - 1, (a >> 22) / np.float32(1023) * 2 - 1
    z = 1 - np.abs(x) - np.abs(y)
    t = np.clip(-z, 0, 1)
    n = np.stack([x + np.where(x >= 0, -t, t), y + np.where(y >= 0, -t, t), z], 1).astype(np.float32)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


class _Model:
    """One of the map's own models."""

    def __init__(self, data: bytes, ctrl: dict[str, Any], calls: list[list[Any]], lib: Any, scale: float) -> None:
        _s, _h, _v, off, n = struct.unpack_from("<IHHII", data)
        self.d, self.ctrl, self.calls, self.lib, self.scale, self.kept = data, ctrl, calls, lib, scale, {}
        self.blocks = [(q + 4 + struct.unpack_from("<I", data, q + 4)[0], struct.unpack_from("<I", data, q + 8)[0]) for q in range(8 + off, 8 + off + 12 * n, 12)]

    def _raw(self, kind: str, i: int) -> np.ndarray:
        if (kind, i) not in self.kept:
            block, n, size, packed = self.ctrl[kind][i][:4]
            o, s = self.blocks[block]
            raw = self.d[o:o + s]
            if packed:
                out = np.empty(n * size, np.uint8)
                if (self.lib.meshopt_decodeVertexBuffer if kind == "v" else self.lib.meshopt_decodeIndexBuffer)(out.ctypes.data, n, size, raw, s):
                    raise ValueError("a shape is packed in another way")
            else:
                out = np.frombuffer(raw, np.uint8, n * size)
            self.kept[kind, i] = out.reshape(n, size)
        return self.kept[kind, i]

    def part(self, k: int, only_place: bool = False) -> dict[str, Any]:
        """{"v", "n", "uv", "uv2": the second set of coordinates, "at" in the light picture, "color", "mix", "tri"} in the game's axes and inches; what it doesn't have is None."""
        first, many, base, vbs, ib, _mat = self.calls[k]
        raw = self._raw("i", ib)
        tri = raw.reshape(-1).view("<u2" if raw.shape[1] == 2 else "<u4")[first:first + many].astype(np.int64) + base
        lo, hi = int(tri.min()), int(tri.max()) + 1
        used = np.zeros(hi - lo, bool)
        used[tri - lo] = True
        t = (np.cumsum(used) - 1)[tri - lo].reshape(-1, 3).astype(np.uint32)
        out: dict[str, Any] = {k: None for k in ("v", "n", "uv", "uv2", "at", "color", "mix")}
        out["tri"] = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
        for vb in vbs:
            r = None
            for name, i, form, off in self.ctrl["v"][vb][4]:
                what = {("POSITION", 0): "v", ("NORMAL", 0): "n", ("TEXCOORD", 0): "uv", ("TEXCOORD", 1): "uv2", ("TEXCOORD", 3): "at", ("COLOR", 0): "color", ("TEXCOORD", 4): "mix"}.get((name, i))
                if what is None or only_place and what not in ("v", "at") or what == "n" and form != 42 or what == "at" and form != 35 or what in ("color", "mix") and form != 28:
                    continue
                r = self._raw("v", vb)[lo:hi][used] if r is None else r
                kind, n = _FORM[form]
                a = np.ascontiguousarray(r[:, off:off + np.dtype(kind).itemsize * n]).view(kind).reshape(-1, n)
                if what == "n":
                    a = _normals(a)
                elif form == 35:
                    a = a.astype(np.float32) * np.float32(self.scale / 65535)
                elif form == 37:
                    a = np.maximum(a.astype(np.float32) / 32767, -1)
                elif form != 28:
                    a = a.astype(np.float32)
                out[what] = a[:, 0] if what == "mix" else a
        if out["at"] is not None and not out["at"].any():
            out["at"] = None
        return out


class _Shapes:
    """All pieces, of the map's own models and of those that lie elsewhere in the game."""

    def __init__(self, game: Any, place: str, src: Path, stop: Stop = None) -> None:
        self.file = _File(_source(game, place), stop)
        self.lib = _decoder(game.blender)
        d = json.loads((src / "models.json").read_text(encoding="utf-8"))
        self.models, self.calls, self.ctrl, self.scale = d["models"], d["calls"], d["ctrl"], d["scale"]
        self.outside = np.load(src / "outside.npz", allow_pickle=False)
        self.now: tuple[int, Any] = (-1, None)

    def __enter__(self) -> "_Shapes":
        return self

    def __exit__(self, *_: Any) -> None:
        self.file.f.close()
        self.outside.close()

    def part(self, model: int, k: int, only_place: bool = False) -> dict[str, Any]:
        if self.ctrl[model] is None:
            return {w: self.outside[key] if (key := f"{model}_{k}_{w}") in self.outside.files else None for w in ("v", "n", "uv", "uv2", "at", "color", "mix", "tri")}
        if self.now[0] != model:
            self.now = model, _Model(self.file.read(self.models[model]), self.ctrl[model], self.calls[model], self.lib, self.scale)
        return self.now[1].part(k, only_place)


def _source(game: Any, place: str) -> Path:
    f = Path(game.pak).parent / "maps" / f"{PLACES[place][1]}.vpk"
    if not f.is_file():
        raise _err(f"This Deadlock version has no file for the {_called(place)}.")
    return f


def _value(s: str) -> Any:
    s = re.sub(r'^[a-z_|]+:"', '"', s.strip())
    if s in ("true", "false"):
        return s == "true"
    if s[:1] == '"':
        return s[1:-1]
    if s[:1] == "[":
        return [_value(x) for x in s[1:-1].split(",") if x.strip()]
    try:
        return float(s)
    except ValueError:
        return None


def _things_in(game: Any, place: str) -> list[dict[str, Any]]:
    """Everything loose in the map, in the order of the file, as plain values."""
    m = PLACES[place][1]
    text = game._cli("-i", str(_source(game, place)), "-f", f"maps/{m}/entities/default_ents.vents_c", "-b", "DATA")
    out = []
    for b in re.split(r"^\t{4}values = *$", text, flags=re.M)[1:]:
        out.append({k: _value(v) for k, v in re.findall(r"^\t{5}([^\s=]+) = (.+)$", b[:b.find("\n\t\t\t\t}")], re.M)})
    if not out:
        raise _late(place, "the loose things")
    return out


def _numbers(e: dict[str, Any], key: str, std: tuple[float, ...]) -> list[float]:
    v = e.get(key)
    v = v if isinstance(v, list) else re.findall(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", v) if isinstance(v, str) else [v]
    try:
        v = [float(x) for x in v]
    except (TypeError, ValueError):
        return list(std)
    return v if len(v) == len(std) and all(map(math.isfinite, v)) else list(std)


def _turn(angles: list[float]) -> np.ndarray:
    """Rows: forward, left and up of the game's angles."""
    p, y, r = np.radians(angles)
    cp, sp, cy, sy, cr, sr = np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r)
    return np.array([[cp * cy, cp * sy, -sp], [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp], [cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp]])


def _lamps(ents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """All lamps, as `map_ents.read_lamps` gives them; that one can't read the match map, which is packed in another way."""
    out = []
    one = lambda e, k, std: _numbers(e, k, (std,))[0]  # noqa: E731
    for e in ents:
        if e.get("classname") not in ("light_omni2", "light_barn", "light_rect") or not e.get("hammerUniqueId"):
            continue
        how, t = int(one(e, "directlight", 0)) if e.get("enabled") in (True, "true", "1") else 0, _turn(_numbers(e, "angles", (0, 0, 0)))
        x = {"id": str(e["hammerUniqueId"]), "kind": e["classname"].removeprefix("light_").rstrip("2"), "at": _numbers(e, "origin", (0, 0, 0)),
             "color": stage.linear([v / 255 for v in _numbers(e, "color", (255, 255, 255))]).tolist(), "strength": map_ents.CANDELA * 2 ** one(e, "brightness", 0) * one(e, "brightnessscale", 1), "range": one(e, "range", 512),
             "forward": t[0].tolist(), "left": t[1].tolist(), "up": t[2].tolist(), "baked": how == 1, "live": how in (2, 3), "skirt": min(1.0, max(0.0, one(e, "skirt", 0.1)))}
        if x["kind"] == "barn":
            a, b, c = _numbers(e, "size_params", (1, 1, 0))
            x["barn"] = {"size": [a, b], "spread": c, "shear": _numbers(e, "shear", (0, 0)), "soft": [one(e, "soft_x", 0.25), one(e, "soft_y", 0.25)], "near": one(e, "skirt_near", 0.05)}
        else:
            x["outer"] = one(e, "outer_angle", 180.0)
            x["inner"] = min(x["outer"], one(e, "inner_angle", 180.0))
        out.append(x)
    return out


def _inside(xy: np.ndarray, poly: Any, grow: float = 0.0) -> np.ndarray:
    """Which places lie in a convex outline, counterclockwise, widened by `grow`."""
    q = np.asarray(poly, np.float32)
    ok = np.ones(len(xy), bool)
    for a, b in zip(q, np.roll(q, -1, 0)):
        d = b - a
        ok &= (d[0] * (xy[:, 1] - a[1]) - d[1] * (xy[:, 0] - a[0])) >= -grow * np.hypot(*d)
    return ok


def _hull(p: np.ndarray) -> list[tuple[float, float]]:
    """The outline of points seen from above, counterclockwise."""
    q = sorted(set(map(tuple, np.round(np.asarray(p, float)[:, :2], 1).tolist())))

    def half(q: list[tuple[float, float]]) -> list[tuple[float, float]]:
        r: list[tuple[float, float]] = []
        for x in q:
            while len(r) > 1 and (r[-1][0] - r[-2][0]) * (x[1] - r[-2][1]) - (r[-1][1] - r[-2][1]) * (x[0] - r[-2][0]) <= 1:
                r.pop()
            r.append(x)
        return r[:-1]
    return half(q) + half(q[::-1])


def _districts(game: Any, place: str, ents: list[dict[str, Any]], tmp: Path) -> dict[int, list[Any]]:
    """{number: the convex outlines of one of the parts the game itself divides the map into}"""
    from tools import dmx_mesh
    es = [e for e in ents if e.get("classname") == "citadel_trigger_in_map_district" and e.get("model")]
    if not es:
        return {}
    game._cli("-i", str(_source(game, place)), "-f", ",".join(sorted({e["model"] + "_c" for e in es})), "-o", str(tmp / "areas") + "/", "-d", "-q")
    hulls: dict[str, list[Path]] = {}
    for f in sorted((tmp / "areas").rglob("*_hull*.dmx")):
        hulls.setdefault(f.name.split("_hull")[0], []).append(f)
    out: dict[int, list[Any]] = {}
    for e in es:
        for f in hulls.get(Path(e["model"]).stem, ()):
            v = np.concatenate([np.asarray(x["position$0"], float) for x in dmx_mesh.read(f) if x.kind == "DmeVertexData"])
            out.setdefault(int(_numbers(e, "district_number", (0,))[0]), []).append(_hull(v @ _turn(_numbers(e, "angles", (0, 0, 0))) + _numbers(e, "origin", (0, 0, 0))))
    return out


def _paths(ents: list[dict[str, Any]]) -> dict[int, list[list[float]]]:
    """{lane: the places its zip line goes through}"""
    lane = {e.get("hammerUniqueId"): int(_numbers(e, "lane_number", (0,))[0]) for e in ents if e.get("classname") == "citadel_zipline_path"}
    path: dict[int, list[tuple[float, list[float]]]] = {}
    for e in ents:
        if e.get("classname") == "citadel_zipline_path_node" and (n := lane.get(e.get("path_uniqueid"))):
            path.setdefault(n, []).append((_numbers(e, "path_Index", (0,))[0], _numbers(e, "origin", (0, 0, 0))))
    return {n: [x for _i, x in sorted(L)] for n, L in path.items()}


def _start_of(path: list[list[float]], polys: list[Any]) -> dict[str, Any] | None:
    """Where the zip line comes into its lane, and which way it goes from there."""
    xy = np.array([p[:2] for p in path], np.float32)
    k = np.flatnonzero(np.any([_inside(xy, p) for p in polys], 0)) if polys else []
    if not len(k) or k[0] + 1 >= len(path):
        return None
    a, b = path[k[0]], path[k[0] + 1]
    return {"at": a, "turn": round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), 1)}


def _outline(polys: list[Any], eps: float = 1.5) -> list[list[list[float]]]:
    """The closed lines around several convex outlines together: what of each edge has none of the others on its outer side."""
    P, seg = [np.asarray(p, float) for p in polys], []
    for i, p in enumerate(P):
        for a, b in zip(p, np.roll(p, -1, 0)):
            d = b - a
            long = np.hypot(*d)
            if long < 1e-6:
                continue
            t = [0.0, 1.0]
            for j, q in enumerate(P):
                for c, e in zip(q, np.roll(q, -1, 0)) if j != i else ():
                    f = e - c
                    k = d[0] * f[1] - d[1] * f[0]
                    if abs(k) > 1e-9:
                        u, w = ((c - a)[0] * f[1] - (c - a)[1] * f[0]) / k, ((c - a)[0] * d[1] - (c - a)[1] * d[0]) / k
                        if -1e-6 <= w <= 1 + 1e-6 and 0 < u < 1:
                            t.append(u)
                    for z in (c, e):
                        u = float((z - a) @ d / long / long)
                        if 0 < u < 1 and abs(d[0] * (z - a)[1] - d[1] * (z - a)[0]) / long < eps:
                            t.append(u)
            t, out = sorted(t), np.array([d[1], -d[0]]) / long * eps
            for u, w in zip(t, t[1:]):
                if (w - u) * long < 0.5:
                    continue
                m = (a + d * (u + w) / 2)[None]
                if not any(_inside(m + out, q)[0] for j, q in enumerate(P) if j != i) and not any(j < i and _inside(m, q, 0.01)[0] and _inside(m - out, q)[0] for j, q in enumerate(P)):
                    seg.append((a + d * u, a + d * w))
    loops = []
    while seg:
        a, b = seg.pop(0)
        line = [a, b]
        while seg:
            k = min(range(len(seg)), key=lambda n: np.hypot(*(seg[n][0] - line[-1])))
            if np.hypot(*(seg[k][0] - line[-1])) > min(12.0, np.hypot(*(line[0] - line[-1])) + 1e-6):
                break
            line.append(seg.pop(k)[1])
        q = [line[0]]
        for x in line[1:]:
            if np.hypot(*(x - q[-1])) > 3:
                q.append(x)
        if len(q) > 1 and np.hypot(*(q[0] - q[-1])) <= 12:
            q.pop()
        keep = [y for x, y, z in zip([q[-1]] + q[:-1], q, q[1:] + q[:1]) if abs((y - x)[0] * (z - y)[1] - (y - x)[1] * (z - y)[0]) > 2 * max(np.hypot(*(z - x)), 1)]
        if len(keep) > 2:
            loops.append([[round(float(v), 1) for v in y] for y in keep])
    return loops


def _middle(loops: list[Any], polys: list[Any], hole: list[Any], n: int = 140) -> list[int]:
    """A place for the name: the one furthest from every line."""
    q = np.concatenate([np.asarray(x) for x in loops])
    g = np.stack(np.meshgrid(*[np.linspace(a, b, n) for a, b in zip(q.min(0), q.max(0))]), -1).reshape(-1, 2)
    k = np.zeros(len(g), bool)
    for p in polys:
        k |= _inside(g, p)
    for p in hole:
        k &= ~_inside(g, p)
    g = g[k]
    far = np.full(len(g), 1e9)
    for x in [*loops, *[[list(y) for y in p] for p in hole]]:
        for a, b in zip(np.asarray(x, float), np.roll(np.asarray(x, float), -1, 0)):
            d = b - a
            t = np.clip(((g - a) @ d) / max(d @ d, 1e-9), 0, 1)
            far = np.minimum(far, np.hypot(*(g - a - t[:, None] * d).T))
    best = g[far > far.max() * 0.97]
    return [round(float(v)) for v in best[np.hypot(*(best - best.mean(0)).T).argmin()]]


def _from_above(areas: list[dict[str, Any]], step: float = 16.0) -> np.ndarray:
    """The map as a picture: bit i is set where area i is. The pit has bit 31, as it also needs the height."""
    n = int(2 * EDGE / step)
    g = (np.arange(n) + 0.5) * step - EDGE
    xy, t = np.stack(np.meshgrid(g, g), -1).reshape(-1, 2).astype(np.float32), np.zeros(n * n, np.uint32)
    for i, a in enumerate(areas):
        for p in a["convex"]:
            t[_inside(xy, p)] |= np.uint32(1 << (31 if a["key"] == "pit" else i))
    return t.reshape(n, n)


_W = re.compile
_HIDDEN = _W(r"/tools/|/solids/|models/editor|dev/black|cosmic_veil")
_AIR = _W(r"smoke|cloud|fog_plane|abstract_additive_gradient|factory_dust|factory_flame|funnel|fireworks_null")
_PEOPLE = _W(r"ghosts_passive|ghosts_eyes|pigeon$")
_SKYLINE = _W(r"models/backdrop/|hotel_doorman_sky")
_TREE = _W(r"tree_leaves|fir_leaves|park_tree|tree_large")
_LAMP = _W(r"lamp|lantern|candle|sconce|stringlights|light_caged|light_mounted|search_light|light_glass|conservatory_light|ceiling_light|light_ball")
_PLANT = _W(r"foliage|props_nature|plant_|fern|shrub|ivy|grass_atlas|leaves_01$|leaves_garden|mushroom|joe_pye|mistletoe|winter_berries|hibiscus")
_CLEAR = _W(r"glass_structure_trans|glass_transparent|glass_singlesided|glass_objects|water_harbor|phonebooth_glass|window_frame01a_glass")
_WHEELS = _W(r"classic_car|classic_truck|vechicle|shop_platform")
_SMALL = _W(r"models/props|models/hideout|models/winter|models/items|materials/signage|/signage|broadway/signs|sign_|statue|crate|cardboard|barrel|trash|newspaper|bench|chair|fence|materials/cards|cloth|ornaments|materials/models/particle"
            r"|chinatown_(?:clam|crab|king|squid|tuna|scale|banner|bell_large)|teleporter|voting|bounce_pad|amber_hand|urn|rug_|vase|satellite|item_container|shop_|herochange|arch_fairfax_center_flag")
_WALLS = _W(r"stone_tile|stone_block|/brick/|/concrete/|marble|park_wall|models/pipes|corrugated|/roofs|brownstone|/window|/glass/|arch_trim|street_curb|/tile/|church_wall|roof_spike|watertower|blockout|bridge_|metal/grate|metal_trim_tint|hideout_archway|hideout_floor|floors_wood")
_PLAIN = _W(r"materials/simple/|abstract_painted_trim_prop|materials/flat/|hideout_vertex")
_BIG = 700.0
_WHOLE = 1300.0
_FITS = 12.0, 160.0
_FINE = 300


def _kind(L: list[dict[str, Any]], mats: dict[str, Any]) -> str:
    """The kind of one thing, out of KINDS, or "" for what is not loaded. `L`: its pieces."""
    names = [x["mat"].removesuffix(".vmat") for x in L]
    size, tri = float((np.max([x["hi"] for x in L], 0) - np.min([x["lo"] for x in L], 0)).max()), sum(x["tri"] for x in L)
    has = lambda r: next((n for n in names if r.search(n)), "")  # noqa: E731
    every = lambda r: all(r.search(n) for n in names)  # noqa: E731
    shader = [(mats.get(x["mat"]) or {}).get("shader", "") for x in L]
    file, own = L[0]["file"], L[0]["own"]
    outside = "/worldnodes/" not in file
    if every(_HIDDEN) or not size:
        return ""
    if "overlay" in file.rsplit("/", 1)[-1] or all("overlay" in s for s in shader):
        return "sticker"
    if has(_SKYLINE):
        return "skyline"
    if every(_AIR) or outside and _AIR.search(file):
        return ""
    if has(_PEOPLE):
        return "small"
    if has(_TREE):
        return "plant"
    if own and size <= _WHOLE and (has(_WHEELS) or len(L) > 2 and tri > 10000):
        return "small"
    if outside and _LAMP.search(file.rsplit("/", 1)[-1]) or (w := has(_LAMP)) and (size < _BIG or not w.endswith("/prop_billboard_lamp_bulb_03")):
        return "lamp"
    if has(_PLANT):
        return "plant"
    if every(_CLEAR):
        return "build"
    if size < _BIG and not every(_WALLS) and (has(_SMALL) or outside and _SMALL.search(file)):
        return "small"
    if _FITS[0] <= size <= _FITS[1] and (own and not every(_WALLS) or tri >= _FINE and every(_PLAIN)):
        return "small"
    return "build"


def _materials(game: Any, names: list[str]) -> dict[str, dict[str, Any]]:
    """{name: {"shader", "t": pictures, "v": rows of numbers, "f": numbers}} as they are in the game."""
    out: dict[str, dict[str, Any]] = {}
    lots: list[list[str]] = [[]]
    for n in names:
        if n + "_c" in game.files:
            if sum(map(len, lots[-1])) > 20000:
                lots.append([])
            lots[-1].append(n + "_c")
    for lot in filter(None, lots):
        for f, b in _blocks(game._cli("-i", str(game.pak), "-f", ",".join(lot), "-b", "DATA", "--threads", "4")):
            b = b.partition("m_dynamicParams")[0]
            got = lambda what: re.findall(r'm_name = "([^"]*)"\s+' + what + " = (.*)", b)  # noqa: E731,B023
            out[f.removesuffix("_c")] = {"shader": (re.search(r'm_shaderName = "([^"]*)"', b) or ["", ""])[1], "t": {k: _value(v) for k, v in got("m_pValue")}, "v": {k: _value(v) for k, v in got("m_value")},
                                         "f": {k: float(v) for k, v in [*got("m_flValue"), *got("m_nValue")]}}
    return out


def _texture(game: Any, rel: str, most: int) -> Any:
    """One size of a picture of the game, the largest with at most so many points, without unpacking the others."""
    from PIL import Image
    if rel not in game.files:
        return None
    archive, offset, size, first = game.files[rel]

    def read(a: int, n: int) -> bytes:
        out = first[a:a + n]
        if len(out) < n and size:
            a = max(0, a - len(first))
            with open(game.dir / ("pak01_dir.vpk" if archive == 0x7FFF else f"pak01_{archive:03d}.vpk"), "rb") as f:
                f.seek(offset + a + (game.offset if archive == 0x7FFF else 0))
                out += f.read(min(n - len(out), size - a))
        return out
    d = read(0, 8192)
    whole, _h, _v, off, n = struct.unpack_from("<IHHII", d)
    at = next((q + 4 + struct.unpack_from("<I", d, q + 4)[0] for q in range(8 + off, 8 + off + 12 * n, 12) if d[q:q + 4] == b"DATA"), None)
    if at is None:
        return None
    w, h, deep, form, mips = struct.unpack_from("<HHHBB", d, at + 20)
    kind = {1: (71, 8), 2: (77, 16), 19: (95, 16), 20: (98, 16), 21: (83, 16), 27: (80, 8)}.get(form)
    if kind is None or deep != 1:
        return _slow(game, rel, most)
    sizes = [(max(1, w >> k), max(1, h >> k)) for k in range(mips)]
    long = [((a + 3) // 4) * ((b + 3) // 4) * kind[1] for a, b in sizes]
    k = next((k for k in range(mips) if max(sizes[k]) <= most), mips - 1)
    if len(first) + size != whole + sum(long):
        return _slow(game, rel, most)
    raw = read(whole + sum(long[k + 1:]), long[k])
    a, b = sizes[k]
    head = b"DDS " + struct.pack("<7I44x2I4s5I5I5I", 124, 0x1007, b, a, len(raw), 1, 1, 32, 4, b"DX10", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0, kind[0], 3, 0, 1, 0)
    im = Image.open(io.BytesIO(head + raw))
    im.load()
    if form == 27:
        return im.convert("L").convert("RGBA")
    return im.convert("RGBA")


def _slow(game: Any, rel: str, most: int) -> Any:
    """The same through the unpacker, for the few that are kept in another way."""
    from PIL import Image
    with tempfile.TemporaryDirectory(dir=game.cache, ignore_cleanup_errors=True) as tmp:
        game._cli("-i", str(game.pak), "-f", rel, "-o", tmp + "/", "-d", "-q")
        f = next((f for f in Path(tmp).rglob("*") if f.suffix.lower() in (".png", ".jpg", ".tga")), None)
        if f is None:
            return None
        with Image.open(f) as im:
            im = im.convert("RGBA")
            im.thumbnail((most, most), Image.Resampling.BOX)
            return im


def _surface(m: dict[str, Any]) -> dict[str, Any]:
    """What is needed of a material: {"how", "opacity", "sides", "plain", "layers": [{"file", "tint", "adjust", "mask"}], "glow": {...} or None}"""
    t, v, f, kind = m["t"], m["v"], m["f"], m["shader"].removesuffix(".vfx")
    env = kind in ("environment_blend", "environment_layer")
    row = lambda k, std: ([float(x) for x in v[k][:3]] if isinstance(v.get(k), list) and len(v[k]) >= 3 else list(std))  # noqa: E731
    first = lambda *ks: next((k for k in ks if k in t), None)  # noqa: E731
    on = lambda k: f.get(k, 0) > 0  # noqa: E731

    def layer(n: int) -> dict[str, Any]:
        k = first(f"g_tColor{n}") if env else first("g_tColor", "g_tColor1", "g_tLayer1Color", "g_tColorA")
        tint = first(f"g_vColorTint{n}") or (f"g_vColorTint{n}" if f"g_vColorTint{n}" in v else "g_vColorTint")
        return {"file": t.get(k) if k else None, "tint": row(tint, (1, 1, 1)), "adjust": row(f"g_vAlbedoContrastSaturationBrightness{n}", (1, 1, 1)), "mask": "alpha" if env else t.get("g_tTintMask", "")}
    how = "solid"
    if on("F_ADDITIVE_BLEND"):
        how = "add"
    elif on("F_TRANSLUCENT") or on("F_GLASS") or on("F_ADVANCED_TRANSLUCENCY") or kind == "citadel_overlay":
        how = "clear"
    elif on("F_ALPHA_TEST"):
        how = "cut"
    glow = None
    if env and on("g_fLayerSelfIllumScale1"):
        glow = {"file": t.get("g_tPacked1"), "tint": row("g_vLayerSelfIllumTint1", (1, 1, 1)), "times": f["g_fLayerSelfIllumScale1"], "own": 1.0}
    elif kind == "citadel_overlay" and on("g_flSelfIllumScale"):
        glow = {"file": t.get("g_tSelfIllumTintMask"), "tint": row("g_vSelfIllumTint", (1, 1, 1)), "times": f["g_flSelfIllumScale"], "own": f.get("g_flSelfIllumAlbedoFactor", 0.0)}
    elif on("F_SELF_ILLUM") and on("g_flSelfIllumScale1"):
        glow = {"file": t.get("g_tSelfIllumMask"), "tint": row("g_vSelfIllumTint1", (1, 1, 1)), "times": f["g_flSelfIllumScale1"], "own": f.get("g_flSelfIllumAlbedoFactor1", 0.0)}
    elif kind == "environment_parallax_layered":
        rooms = []
        for n, mask in ((2, "TextureSelfIllumMask2"), (3, "TextureLayer3SelfIllumMask")):
            part = v.get(mask)
            level = 0.0 if not t.get(f"g_tColor{n}") or part and not part[0] > 0 else f.get(f"g_flEmissiveLevel{n}", 0.0)
            rooms.append({"file": t.get(f"g_tColor{n}"), "light": [level * x for x in row(f"g_vEmissiveTint{n}", (1, 1, 1))], "part": part[0] if part else None})
        if any(max(x["light"]) > 0.02 for x in rooms):
            glow = {"glass": t.get("g_tMask"), "covers": t.get("g_tMask2"), "rooms": rooms, "own": 0.0, "second": on("g_bLayer2UseSecondaryUV" if max(rooms[0]["light"]) > 0.02 else "g_bLayer3UseSecondaryUV")}
    return {"how": how, "opacity": f.get("g_flOpacityScale1", f.get("g_flOpacityScale", 1.0)) if how in ("clear", "add") else 1.0, "sides": 2 if on("F_RENDER_BACKFACES") else 1, "plain": int(on("F_UNLIT")),
            "layers": [layer(1), *([layer(2)] if kind == "environment_blend" else [])], "glow": glow}


def _adjusted(a: np.ndarray, tint: list[float], adjust: list[float], mask: np.ndarray | None) -> np.ndarray:
    """A picture [y, x, 3], 0 to 1 as it is stored, with the material's own contrast, saturation, brightness and tint."""
    contrast, saturation, brightness = adjust
    if contrast != 1:
        a = (a - 0.5) * contrast + 0.5
    if saturation != 1:
        a = (g := a @ np.float32([0.2126, 0.7152, 0.0722]))[..., None] + (a - g[..., None]) * saturation
    a = np.clip(a * brightness, 0, 1)
    if min(tint) < 1 or max(tint) > 1:
        lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
        c = stage.linear(tint).astype(np.float32)
        lin = np.clip(lin * (c if mask is None else 1 + mask[..., None] * (c - 1)), 0, 1)
        a = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return a.astype(np.float32)


def _write(to: Path, text: str) -> None:
    """All of a file or nothing, also when several write it at once."""
    part = to.with_name(f"{to.name}.{os.getpid()}.{threading.get_ident()}.part")
    part.write_text(text, encoding="utf-8")
    _swap(part, to)


def _swap(part: Path, to: Path) -> None:
    for i in range(20):
        try:
            os.replace(part, to)
            return
        except PermissionError:
            if i == 19:
                part.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def _picture(game: Any, s: dict[str, Any], how: str, size: int, out: Path) -> dict[str, Any]:
    """Makes the colour picture of one layer. {"file", "mask", "mean": linear}; the file is None when the picture is of one colour, which is most of the small ones."""
    from PIL import Image
    name = f"{hashlib.blake2b(json.dumps([s, how != 'solid', size]).encode(), digest_size=9).hexdigest()}"
    note = out / f"{name}.json"
    try:
        known = json.loads(note.read_text(encoding="utf-8"))
        if known["file"] is None or (out / known["file"]).is_file():
            return known
    except (OSError, ValueError, KeyError, TypeError):
        pass
    im = _texture(game, s["file"] + "_c", size) if s["file"] else None
    if im is None:
        return {"file": None, "mask": 0, "mean": np.clip(stage.linear(s["tint"]), 0, 1).tolist(), "clear": 1.0}
    a = np.asarray(im, np.float32) / 255
    rgb, alpha = a[..., :3], a[..., 3]
    mask = None
    if s["mask"] == "alpha":
        mask = alpha
    elif s["mask"]:
        m = _texture(game, s["mask"] + "_c", size)
        if m is not None and (m := np.asarray(m.resize(im.size), np.float32)[..., 0] / 255).min() < 0.98:
            mask = m
    if mask is not None and mask.min() > 0.98:
        mask = None
    rgb = _adjusted(rgb, s["tint"], s["adjust"], mask)
    holes = how != "solid"
    keep = alpha if holes else mask
    flat = float(np.ptp(rgb, (0, 1)).max()) < 0.012 and (keep is None or float(np.ptp(keep)) < 0.012)
    d = {"file": None, "mask": int(not holes and mask is not None), "mean": [round(float(x), 5) for x in stage.linear(rgb.mean((0, 1)))], "clear": round(float(keep.mean()), 4) if keep is not None else 1.0}
    if flat and size:
        pass
    else:
        x = np.rint(np.dstack([rgb, keep] if keep is not None else [rgb]) * 255).astype(np.uint8)
        d["file"] = f"{re.sub(r'[^a-z0-9_]+', '_', Path(s['file']).stem.lower())[:60]}_{name}.{'png' if keep is not None else 'jpg'}"
        part = out / f"{name}.{os.getpid()}.{threading.get_ident()}.part"
        im = Image.fromarray(x)
        im.save(part, "PNG") if keep is not None else im.save(part, "JPEG", quality=88)
        _swap(part, out / d["file"])
    _write(note, json.dumps(d))
    return d


def _glow_picture(game: Any, g: dict[str, Any], size: int, out: Path) -> tuple[str | None, list[float]]:
    """(picture, strength for each colour): what glows, and how much."""
    if "rooms" in g:
        return _behind(game, g, size, out)
    c = (stage.linear(g["tint"]) * g["times"]).tolist()
    if not g["file"]:
        return None, c
    from PIL import Image
    name = f"glow_{hashlib.blake2b(json.dumps([g['file'], size]).encode(), digest_size=9).hexdigest()}.png"
    if not (out / name).is_file():
        im = _texture(game, g["file"] + "_c", size)
        if im is None:
            return None, [0.0] * 3
        im = im.getchannel("R")
        if (e := im.getextrema())[1] - e[0] < 4:
            return None, [x * e[1] / 255 for x in c]
        part = out / f"{name}.{os.getpid()}.{threading.get_ident()}.part"
        im.save(part, "PNG")
        _swap(part, out / name)
    return name, c


def _behind(game: Any, g: dict[str, Any], size: int, out: Path) -> tuple[str | None, list[float]]:
    """The light behind a window as one picture and how strong it is, as `map_scene._inside`: the second layer lies behind the first, and what is dirty on the glass hides a part of both."""
    from PIL import Image
    name = f"room_{hashlib.blake2b(json.dumps([g, size]).encode(), digest_size=9).hexdigest()}"
    try:
        d = json.loads((out / f"{name}.json").read_text(encoding="utf-8"))
        if d["file"] is None or (out / d["file"]).is_file():
            return d["file"], d["glow"]
    except (OSError, ValueError, KeyError, TypeError):
        pass

    def read(rel: str | None) -> np.ndarray | None:
        im = _texture(game, rel + "_c", size) if rel else None
        return None if im is None else np.dstack([np.asarray(x.resize((size, size), Image.Resampling.BOX), np.float32) / 255 for x in im.split()])
    glass, covers, total = read(g["glass"]), read(g["covers"]), np.zeros((size, size, 3), np.float32)
    front = np.ones((size, size), np.float32) if covers is None else covers[:, :, 0]
    for a, there in zip(g["rooms"], (front, 1 - front)):
        if max(a["light"]) > 0 and (p := read(a["file"])) is not None:
            total += stage.linear(p[:, :, :3]).astype(np.float32) * np.float32(a["light"]) * (there * (p[:, :, 3] if a["part"] is None else a["part"]))[:, :, None]
    if glass is not None:
        total *= 1 - glass[:, :, 0].mean()
    most = float(total.max())
    d = {"file": None, "glow": [0.0] * 3}
    if most >= 0.01:
        d = {"file": f"{name}.jpg", "glow": [most] * 3}
        x = total / most
        part = out / f"{name}.{os.getpid()}.{threading.get_ident()}.part"
        Image.fromarray(np.rint(255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * x.clip(1e-9) ** (1 / 2.4) - 0.055)).clip(0, 255).astype(np.uint8)).save(part, "JPEG", quality=88)
        _swap(part, out / d["file"])
    _write(out / f"{name}.json", json.dumps(d))
    return d["file"], d["glow"]


def _dressed(game: Any, mats: list[tuple[str, dict[str, Any] | None, int]], pictures: str, out: Path, log: Log, stop: Stop) -> list[dict[str, Any]]:
    """The materials as they go to Blender. Their pictures are made where they are missing."""
    size, done, lock = PICTURES[pictures], [0], threading.Lock()
    out.mkdir(parents=True, exist_ok=True)

    def work(x: tuple[str, dict[str, Any] | None, int]) -> dict[str, Any]:
        map_light._check_stop(stop)
        name, m, lit = x
        d: dict[str, Any] = {"name": name.rsplit("/", 1)[-1].removesuffix(".vmat") or "material", "lit": lit, "how": "solid", "color": [0.5, 0.5, 0.5]}
        if m is not None:
            s = _surface(m)
            d.update({k: s[k] for k in ("how", "opacity", "sides", "plain")})
            for i, a in enumerate(s["layers"][:2]):
                got = _picture(game, a, s["how"], size or 16, out)
                if i == 0:
                    d["color"], d["mask"] = [1.0] * 3 if got["file"] and size else got["mean"], got["mask"] if size else 0
                    if not got["file"] or not size:
                        d["opacity"] = d["opacity"] * got["clear"] if s["how"] in ("clear", "add", "cut") else 1.0
                    if not size and s["how"] == "cut":
                        d["how"], d["opacity"] = "solid", 1.0
                if got["file"] and size:
                    d["picture2" if i else "picture"] = got["file"]
                elif i:
                    d["color2"] = got["mean"]
            if s["glow"]:
                f, d["glow"] = _glow_picture(game, s["glow"], size or 16, out)
                d["own"] = min(1.0, max(0.0, s["glow"]["own"]))
                if f and size:
                    d["glow_picture"], d["glow_mask"] = f, int("rooms" not in s["glow"])
                    if s["glow"].get("second"):
                        d["glow_uv"] = "UVInside"
                elif f:
                    from PIL import Image
                    with Image.open(out / f) as im:
                        a = np.asarray(im, float) / 255
                        d["glow"] = (np.array(d["glow"]) * (stage.linear(a).mean((0, 1)) if "rooms" in s["glow"] else a.mean())).tolist()
        with lock:
            done[0] += 1
            if done[0] % 50 == 0:
                log(f"Making the colour pictures: {done[0]} of {len(mats)}")
        return d
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        jobs = [pool.submit(work, x) for x in mats]
        try:
            return [j.result() for j in jobs]
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def _outside(game: Any, names: list[str], tmp: Path) -> dict[str, tuple[list[dict[str, Any]], list[str]]]:
    """Models that are not in the map's own file: {name: (its parts as `_Model.part` gives them, their materials)}"""
    names = [n for n in names if n + "_c" in game.files]
    if not names:
        return {}
    files = ",".join(n + "_c" for n in names)
    mats = {k.removesuffix("_c"): [c[5] for c in L] for k, L in _calls(game._cli("-i", str(game.pak), "-f", files, "-b", "MDAT", "--threads", "4")).items()}
    game._cli("-i", str(game.pak), "-f", files, "-o", str(tmp / "outside") + "/", "-d", "--gltf_export_format", "glb", "--threads", "4", "-q")
    out = {}
    for n in names:
        f = tmp / "outside" / (n.removesuffix(".vmdl") + ".glb")
        if not f.is_file():
            continue
        d = np.fromfile(f, np.uint8)
        long = int(d[12:16].view("<u4")[0])
        if len(d) < 28 + long:
            continue
        got = [p for p in map_scene._parts(json.loads(d[20:20 + long].tobytes()), d[28 + long:], set()) if len(p["tri"])]
        for p in got:
            t = p["tri"]
            p["tri"] = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
        if got:
            m = mats.get(n, [])
            out[n] = got, [m[i] if i < len(m) else "" for i in range(len(got))]
    return out


def _loose(ents: list[dict[str, Any]], words: str) -> list[tuple[str, str, np.ndarray, list[int]]]:
    """(id, model, 3 x 4 matrix, colour) of what is set into the map loose: doors, crates, the shops. `words`: scripts/misc.vdata, which says what a crate looks like."""
    out = []
    crate: dict[str, tuple[str, float]] = {}
    for m in re.finditer(r"^\t(\w+) = *\n\t\{\n(.*?)^\t\}", words, re.M | re.S):
        if k := re.search(r'm_hModel = \w+:"([^"]+\.vmdl)"', m[2]):
            s = re.search(r"m_flModelScale = ([\d.]+)", m[2])
            crate[m[1]] = k[1], float(s[1]) if s else 1.0
    for i, e in enumerate(ents):
        kind = e.get("classname")
        if kind not in ("prop_dynamic", "citadel_prop_dynamic", "prop_physics", "citadel_shop_prop_dynamic", "destroyable_building", "citadel_breakable_prop", "citadel_hideout_button") or e.get("StartDisabled") in (True, "true", "1") or e.get("rendermode") == "kRenderNone":
            continue
        model, more = (e["model"], 1.0) if e.get("model") else crate.get(str(e.get("subclass_name")), ("", 1.0))
        if model:
            m = np.empty((3, 4))
            m[:, :3] = _turn(_numbers(e, "angles", (0, 0, 0))).T * np.array(_numbers(e, "scales", (1, 1, 1))) * more
            m[:, 3] = _numbers(e, "origin", (0, 0, 0))
            out.append((f"e{i}", model, m, [int(x) for x in _numbers(e, "rendercolor", (255, 255, 255))]))
    return out


def _script(game: Any, rel: str, tmp: Path) -> str:
    if rel + "_c" not in game.files:
        return ""
    game._cli("-i", str(game.pak), "-f", rel + "_c", "-o", str(tmp / "words") + "/", "-d", "-q")
    f = tmp / "words" / rel
    return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""


def _write_list(game: Any, place: str, out: Path, log: Log, stop: Stop) -> None:
    """Step 1: everything that is in the map, where, how heavy, and what it is. No shape is kept, only those of models outside of the map's file."""
    check_ = lambda: map_light._check_stop(stop)  # noqa: E731
    lib, name = _decoder(game.blender), PLACES[place][1]
    pak = str(_source(game, place))
    tmp = out / "tmp"
    tmp.mkdir()
    log(f"Reading what is in the {_called(place)}")
    ctrl = _controls(game._cli("-i", pak, "-f", f"maps/{name}/worldnodes/", "-b", "CTRL", "--threads", "4"))
    check_()
    calls = _calls(game._cli("-i", pak, "-f", f"maps/{name}/worldnodes/", "-b", "MDAT", "--threads", "4"))
    check_()
    node = map_scene._data(game._cli("-i", pak, "-f", f"maps/{name}/worldnodes/n0.vwnod_c", "-b", "DATA"))
    scale = re.findall(r"m_vLightmapUvScale = \[ ([\d.]+)", game._cli("-i", pak, "-f", f"maps/{name}/world.vwrld_c", "-b", "DATA"))
    check_()
    ents = _things_in(game, place)
    loose = _loose(ents, _script(game, "scripts/misc.vdata", tmp))
    check_()
    still, many = node["m_sceneObjects"], node["m_aggregateSceneObjects"]
    names = list(dict.fromkeys([a["m_renderableModel"] for a in [*still, *many]] + [x[1] for x in loose]))
    far = _outside(game, [n for n in names if n + "_c" not in ctrl], tmp)
    check_()
    names = [n for n in names if n in far or n + "_c" in ctrl and n + "_c" in calls]
    number = {n: i for i, n in enumerate(names)}
    kept = {f"{number[n]}_{k}_{w}": p[w] for n, (parts, _m) in far.items() for k, p in enumerate(parts) for w in ("v", "n", "uv", "color", "tri") if p[w] is not None}
    with (out / "outside.npz").open("wb") as f:
        np.savez(f, **kept)
    del kept
    (out / "models.json").write_text(json.dumps({"models": [n + "_c" for n in names], "ctrl": [ctrl.get(n + "_c") for n in names], "calls": [calls[n + "_c"] if n + "_c" in ctrl else None for n in names],
                                                 "scale": float(scale[-1]) if scale else 1.0}, separators=(",", ":")), encoding="utf-8")
    mat = [far[n][1] if n in far else [c[5] for c in calls[n + "_c"]] for n in names]
    del calls, ctrl


    rows: list[dict[str, Any]] = []
    other = {(x["m_nSceneObjectIndex"], x["m_nDrawCallIndex"]): x["m_pMaterial"] for x in node.get("m_materialOverrides") or [] if not x.get("m_nSubSceneObject")}
    eye = np.eye(3, 4)

    def add(uid: str, group: Any, model: str, k: int, m: Any, tint: Any, material: str = "") -> None:
        m = None if m is None or np.allclose(m, eye, atol=1e-6) else np.asarray(m, np.float64).reshape(3, 4)
        rows.append({"id": uid, "group": group, "model": number[model], "call": k, "file": model, "M": m, "tint": tuple(int(x) for x in tint), "mat": material or mat[number[model]][k], "own": m is not None})
    for i, a in enumerate(still):
        n = a["m_renderableModel"]
        for k in range(len(mat[number[n]])) if n in number else ():
            add(f"s{i}", f"s{i}", n, k, a["m_vTransform"], np.rint(np.array(a["m_vTintColor"][:3]) * 255), other.get((i, k), ""))
    for i, a in enumerate(many):
        n, at = a["m_renderableModel"], 0
        for k, x in enumerate(a["m_aggregateMeshes"]):
            m = None
            if x["m_bHasTransform"]:
                m, at = np.asarray(a["m_fragmentTransforms"][at], float).reshape(-1)[:12].reshape(3, 4), at + 1
            if n in number and (not x["m_nLODGroupMask"] or x["m_nLODGroupMask"] & 1):
                add(f"a{i}.{k}", f"a{i}.{k}" if m is None else tuple(np.round(m, 2).ravel()), n, x["m_nDrawCallIndex"], m, x["m_vTintColor"])
    for uid, n, m, tint in loose:
        for k in range(len(mat[number[n]])) if n in number else ():
            add(uid, uid, n, k, m, tint)
    del node, still, many

    hull = _districts(game, place, ents, tmp)
    areas = [{"key": key, "name": name_, "lane": lane, "convex": [p for i in ds for p in hull.get(i, ())]} for key, name_, lane, ds in AREAS] if hull else []
    known = {i for a in AREAS for i in a[3]}
    if areas and (new := [p for i, ps in hull.items() if i not in known for p in ps]):
        areas[-1]["convex"] += new
    above = _from_above(areas) if areas else None
    step = 2 * EDGE / len(above) if areas else 1.0
    pit = next((i for i, a in enumerate(areas) if a["key"] == "pit"), 0)

    def in_areas(mid: np.ndarray) -> np.ndarray:
        k = np.floor((mid[:, :2] + EDGE) / step).astype(np.int64)
        ok, bits = ((k >= 0) & (k < len(above))).all(1), np.zeros(len(mid), np.uint32)
        bits[ok] = above[k[ok, 1], k[ok, 0]]
        deep = (bits >> 31 > 0) & (mid[:, 2] < DEEP)
        return np.where(deep, np.uint32(1 << pit), bits & np.uint32(0x7FFFFFFF))

    log("Looking at every thing")
    rows.sort(key=lambda x: (x["model"], x["call"]))
    t = time.time()
    cells: dict[Any, set[tuple[int, int]]] = {}
    with _Shapes(game, place, out, stop) as shapes:
        last, p = None, {}
        for n, x in enumerate(rows):
            if (key := (x["model"], x["call"])) != last:
                p, last = shapes.part(*key, only_place=True), key
            v, tri = p["v"], p["tri"]
            if not len(tri):
                x["tri"] = 0
                continue
            x["local"] = v.min(0), v.max(0)
            if x["M"] is not None:
                v = v @ x["M"][:, :3].T.astype(np.float32) + x["M"][:, 3].astype(np.float32)
            c = v[tri]
            wide = np.linalg.norm(np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1) / 2 + 1e-6
            lo, hi = v.min(0), v.max(0)
            x.update(tri=len(tri), pts=len(v), lo=lo, hi=hi, area=float(wide.sum()), lit=int(p["at"] is not None), into=np.zeros(len(areas) + 1))
            if areas:
                b = in_areas(c.mean(1))
                x["into"][:-1] = [wide[(b >> i & 1) > 0].sum() for i in range(len(areas))]
                x["into"][-1] = wide[b == 0].sum()
            if (hi - lo)[:2].max() > CELL:
                a, z = np.floor(c[:, :, :2].min(1) / CELL).astype(int), np.floor(c[:, :, :2].max(1) / CELL).astype(int)
                small, some = (a == z).all(1), cells.setdefault(x["group"], set())
                some.update(map(tuple, np.unique(a[small], axis=0).tolist()))
                for q, r in np.unique(np.concatenate([a[~small], z[~small]], 1), axis=0).reshape(-1, 2, 2).tolist():
                    some.update((i, j) for i in range(q[0], r[0] + 1) for j in range(q[1], r[1] + 1))
            if time.time() - t > 2:
                t = time.time()
                log(f"Looking at every thing: {n * 100 // len(rows)} %")
                check_()
    check_()
    log("Sorting the things")
    mats = _materials(game, sorted({x["mat"] for x in rows}))
    groups: dict[Any, list[dict[str, Any]]] = {}
    order = lambda uid: (uid[0], *map(int, uid[1:].split(".")))  # noqa: E731
    for x in sorted((x for x in rows if x["tri"]), key=lambda x: (order(x["id"]), x["call"])):
        groups.setdefault(x["group"], []).append(x)
    kinds, matnames, mesh_of, meshes, slots = list(KINDS), {}, {}, [], []
    T: dict[str, list[Any]] = {k: [] for k in ("id", "more", "kind", "areas", "mesh", "matrix", "lo", "hi", "tint", "pairs")}
    first = [0]
    G = np.eye(4)
    G[:3, :3] = AXES * INCH
    back, left = np.linalg.inv(G), 0
    for group, L in groups.items():
        if not (kind := _kind(L, mats)):
            left += sum(x["tri"] for x in L)
            continue
        ids = list(dict.fromkeys(x["id"] for x in L))
        same = len({x["tint"] for x in L}) == 1
        key = tuple((x["model"], x["call"], () if same else x["tint"]) for x in L)
        m = np.vstack([L[0]["M"], [0, 0, 0, 1]]) if L[0]["M"] is not None else np.eye(4)
        if key not in mesh_of:
            lo, hi = np.min([x["local"][0] for x in L], 0), np.max([x["local"][1] for x in L], 0)
            mid = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]] if L[0]["M"] is None else [0.0, 0.0, 0.0]
            mesh_of[key] = len(meshes)
            meshes.append({"parts": key, "mid": mid, "tri": sum(x["tri"] for x in L), "pts": sum(x["pts"] for x in L), "area": sum(x["area"] for x in L) * INCH ** 2})
        n = mesh_of[key]
        put = np.eye(4)
        put[:3, 3] = meshes[n]["mid"]
        into, whole = np.sum([x["into"] for x in L], 0), sum(x["area"] for x in L)
        ok = [bool(v > 0 and (v / whole >= SHARE or v >= PATCH)) for v in into]
        if areas and not any(ok[:-1]):
            ok[-1] = True
        elif areas:
            ok[-1] = into[-1] > whole / 2
        else:
            ok = [True]
        lo, hi = np.min([x["lo"] for x in L], 0), np.max([x["hi"] for x in L], 0)
        for k, v in (("id", ids[0]), ("more", " ".join(ids[1:])), ("kind", kinds.index(kind)), ("areas", sum(1 << i for i, y in enumerate(ok) if y)), ("mesh", n), ("matrix", G @ m @ put @ back), ("lo", lo), ("hi", hi),
                     ("tint", [*(np.array(L[0]["tint"] if same else (255, 255, 255)) / 255), 1.0])):
            T[k].append(v)
        T["pairs"] += [(len(T["id"]) - 1, *c) for c in sorted(cells.get(group, ()))]
        slots += [matnames.setdefault((x["mat"], x["lit"]), len(matnames)) for x in L]
        first.append(len(slots))
    if not T["id"]:
        raise _late(place, "nothing was found in it")
    check_()

    log("Reading the light around the things")
    del rows, groups, cells, mesh_of
    rooms = map_scene._volumes(stage._entities(game, place))
    with _File(_source(game, place), stop) as file:
        heroes = map_light.light_of(file.read(f"maps/{name}/{map_scene.HEROES}"), 4, stop)
    lo, hi = np.array(T["lo"], np.float32), np.array(T["hi"], np.float32)
    around, dark = np.zeros((len(lo), 6, 3), np.float32), np.ones(len(lo), bool)

    def light_at(who: np.ndarray, spot: tuple[float, float, float]) -> np.ndarray:
        at, out = lo[who] + (hi - lo)[who] * np.float32(spot), np.empty((len(who), 6, 3), np.float32)
        for s in range(6):
            nor = np.zeros_like(at)
            nor[:, s // 2] = 1 - 2 * (s % 2)
            out[:, s] = map_scene._around(rooms, heroes, at, nor)
        return out
    long, seen = np.flatnonzero((hi - lo).max(1) > LONG), 0
    total = np.zeros((len(long), 6, 3), np.float32)
    for x in (1 / 6, 0.5, 5 / 6):
        for y in (1 / 6, 0.5, 5 / 6):
            for h in (0.25, 0.75):
                got = light_at(long, (x, y, h))
                total += got
                seen = seen + (got.max((1, 2)) >= 1e-4)
        check_()
    around[long], dark[long] = total / np.maximum(seen, 1)[:, None, None], seen == 0
    for spot in ((0.5, 0.5, 0.5), (0.5, 0.5, 1.02), (-0.02, 0.5, 0.6), (1.02, 0.5, 0.6), (0.5, -0.02, 0.6), (0.5, 1.02, 0.6)):
        who = np.flatnonzero(dark)
        around[who] = light_at(who, spot)
        dark[who] = around[who].max((1, 2)) < 1e-4
    if dark.any() and not dark.all():
        around[dark] = np.median(around[~dark], 0)
    names_ = list(matnames)
    np.savez_compressed(out / "list.npz", **{k: np.array(T[k]) for k in ("id", "more")}, kind=np.array(T["kind"], np.uint8), areas=np.array(T["areas"], np.uint32), mesh=np.array(T["mesh"], np.int32), matrix=np.array(T["matrix"], np.float32),
                        lo=lo, hi=hi, tint=np.array(T["tint"], np.float32), around=around.astype(np.float16), dark=dark, pairs=np.array(T["pairs"], np.int32).reshape(-1, 3), slot=np.array(first, np.int64), slots=np.array(slots, np.int32),
                        mesh_tri=np.array([m["tri"] for m in meshes], np.int64), mesh_pts=np.array([m["pts"] for m in meshes], np.int64), mesh_area=np.array([m["area"] for m in meshes], np.float32))
    (out / "meshes.json").write_text(json.dumps([[m["parts"], [round(float(x), 3) for x in m["mid"]]] for m in meshes], separators=(",", ":")), encoding="utf-8")
    (out / "materials.json").write_text(json.dumps([[k, mats.get(k), lit] for k, lit in names_], separators=(",", ":")), encoding="utf-8")
    (out / "lamps.json").write_text(json.dumps(_lamps(ents)), encoding="utf-8")
    paths = _paths(ents)
    hole = next((a["convex"] for a in areas if a["key"] == "pit"), [])
    said = []
    for a in areas:
        if a["convex"]:
            o = _outline(a["convex"])
            said.append({"key": a["key"], "name": a["name"], "lane": a["lane"], "color": LANES.get(a["lane"]), "outline": o, "label": _middle(o, a["convex"], hole if a["key"] == "broadway" else [])})
        else:
            said.append({"key": a["key"], "name": a["name"], "lane": a["lane"], "color": None, "outline": [], "label": None})
    for a in said:
        if a["lane"] in paths and (got := _start_of(paths[a["lane"]], next(b["convex"] for b in areas if b["key"] == a["key"]))):
            a["start"] = got
    said.append({"key": REST[0], "name": REST[1] if areas else "The whole map", "lane": None, "color": None, "outline": [], "label": None})
    d = {"v": V, "place": place, "name": PLACES[place][0], "game": game.version(), "areas": said, "kinds": [{"key": k, "name": n} for k, n in KINDS.items()], "start": map_scene._start([{k: " ".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in e.items()} for e in ents if e.get("classname") == "info_team_spawn"]),
         "left_out": left, "low": [-EDGE] * 2, "high": [EDGE] * 2}
    if areas and (im := _texture(game, "panorama/images/minimap/base/minimap_midtown_mid_psd.vtex_c", 1024)) is not None:
        im.save(out / "above.png")
        d["picture"] = "above.png"
    shutil.rmtree(tmp, ignore_errors=True)
    (out / "list.json").write_text(json.dumps(d), encoding="utf-8")


def _folder(game: Any, place: str) -> Path:
    try:
        st = _source(game, place).stat()
    except OSError:
        raise _late(place) from None
    return game.cache / "map_parts" / f"{place}_{V}_{zlib.crc32(repr((st.st_size, st.st_mtime_ns)).encode()):08x}"


def _room(root: Path, need: float, what: str) -> None:
    """Says no before anything is written when the disk is too full."""
    if (free := shutil.disk_usage(root).free) < need + SPARE:
        raise _err(f"There is not enough room on the disk with the studio. {what} needs {need / 1e9:.1f} GB, {SPARE / 1e9:.0f} GB should stay free, and {free / 1e9:.1f} GB are free now. Make some room, or choose fewer areas or light detail.")


def _failed(place: str, exc: Exception) -> Exception:
    """The error in words for the user."""
    if not isinstance(exc, OSError) or isinstance(exc, FileNotFoundError):
        return _late(place, f"{type(exc).__name__}: {exc}")
    import modkit
    return modkit.disk_full(exc) or _err(f"The {_called(place)} could not be written.\n({exc})")


_BAD = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error, zlib.error)


def _listed(game: Any, place: str, log: Log, stop: Stop) -> Path:
    """The folder with the list for this version of the map. Made when it is missing."""
    out = _folder(game, _place(place))
    while not _LOCK.acquire(timeout=0.2):
        map_light._check_stop(stop)
    try:
        if not (out / "list.json").is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            for old in out.parent.glob("new_*"):
                if time.time() - old.stat().st_mtime > 3600:
                    shutil.rmtree(old, ignore_errors=True)
            _room(out.parent, 200_000_000, "The list of what is in the map")
            tmp = Path(tempfile.mkdtemp(prefix="new_", dir=out.parent))
            try:
                (tmp / "in").mkdir()
                _write_list(game, place, tmp / "in", log, stop)
                shutil.rmtree(out, ignore_errors=True)
                try:
                    os.replace(tmp / "in", out)
                except OSError:
                    if not (out / "list.json").is_file():
                        raise
                for old in out.parent.glob(f"{place}_*"):
                    if old != out:
                        shutil.rmtree(old, ignore_errors=True)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    except _BAD as exc:
        raise _failed(place, exc) from None
    finally:
        _LOCK.release()
    return out


@lru_cache(2)
def _table(src: Path) -> dict[str, np.ndarray]:
    with np.load(src / "list.npz", allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def pick(z: dict[str, np.ndarray], keys: list[str], choice: dict[str, Any]) -> np.ndarray:
    """Which things a checked choice means, [bool]. `keys`: the areas in their order. Plain numpy, so the add-on can do the same with weigh.npz."""
    out = np.ones(len(z["kind"]), bool)
    if choice["areas"] != "all":
        out = (z["areas"] & np.uint32(sum(1 << keys.index(k) for k in choice["areas"] if k in keys))) > 0
        at, size = (z["lo"] + z["hi"])[:, :2] / 2, (z["hi"] - z["lo"])[:, :2].max(1)
        who, c = z["pairs"][:, 0], z["pairs"][:, 1:] * CELL
        for x0, y0, x1, y1 in choice["boxes"]:
            out |= (size <= CELL) & (at[:, 0] >= x0) & (at[:, 0] < x1) & (at[:, 1] >= y0) & (at[:, 1] < y1)
            out[who[(c[:, 0] + CELL > x0) & (c[:, 0] < x1) & (c[:, 1] + CELL > y0) & (c[:, 1] < y1)]] = True
    return out & np.isin(z["kind"], [list(KINDS).index(k) for k in choice["kinds"]])


def _lighter(z: dict[str, np.ndarray]) -> np.ndarray:
    """Which part of the triangles of each mesh stays with light detail; 1 where it isn't worth it."""
    n = np.maximum(z["mesh_tri"], 1)
    part = np.where(n > KEEPS[3], np.clip((KEEPS[0] + KEEPS[1] * z["mesh_area"]) / n, KEEPS[2], 1), 1.0)
    return np.where(part < 0.8, part, 1.0)


def free_memory() -> int:
    """MB that are free on this computer, 0 when that can't be found out."""
    class All(ctypes.Structure):
        _fields_ = [("len", ctypes.c_uint32), ("load", ctypes.c_uint32), *((k, ctypes.c_uint64) for k in ("total", "free", "tp", "ap", "tv", "av", "ae"))]
    a = All()
    a.len = ctypes.sizeof(a)
    try:
        return a.free // 1_000_000 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(a)) else 0
    except (AttributeError, OSError):
        return 0


def heavy(things: int, meshes: int, triangles: int, pictures: int, points: int) -> dict[str, Any]:
    """What a choice needs in Blender 5.2, measured there. {"mb": memory with the pictures shown, "solid_mb": without, "seconds": to load}"""
    k, t = 1e-3, triangles * 1e-6
    base = 335 + 34.4 * k * things + 39.1 * k * meshes + 122.5 * t
    return {"solid_mb": round(base + 530 + 225 * t + 23 * k * meshes), "mb": round(base + 2130 + 280 * t + 23 * k * meshes + 640 + 4.6e-6 * pictures * points ** 2), "seconds": round(1.5 + 0.17 * k * things + 0.03 * k * meshes + 0.8 * t, 1)}


def _have(src: Path, detail: str) -> dict[int, str]:
    """{mesh: the file it is in}, of what is already made."""
    out: dict[int, str] = {}
    for f in sorted((src / "lib").glob(f"{detail}_*.json")):
        if f.with_suffix(".blend").is_file():
            out.update(dict.fromkeys(json.loads(f.read_text(encoding="utf-8")), f.stem))
    return out


def weigh(game: Any, choice: Any, log: Log = lambda s: None, stop: Stop = None) -> dict[str, Any]:
    """How heavy a choice is, without building it:"""
    c = check(choice)
    src = _listed(game, c["place"], log, stop)
    z, keys = _table(src), [a["key"] for a in json.loads((src / "list.json").read_text(encoding="utf-8"))["areas"]]
    on = pick(z, keys, c)
    mesh = np.unique(z["mesh"][on])
    n = z["mesh_tri"] * (_lighter(z) if c["detail"] == "light" else 1)
    have = np.array(sorted(_have(src, c["detail"])), np.int64)
    new = np.setdiff1d(mesh, have)
    mats = _slots_of(z, np.flatnonzero(on))[1]
    out = {"things": int(on.sum()), "meshes": len(mesh), "triangles": int(n[mesh].sum()), "all_triangles": int(n[z["mesh"][on]].sum()), "free_mb": free_memory()}
    out.update(heavy(out["things"], out["meshes"], out["triangles"], len(np.unique(mats)), PICTURES[c["pictures"]]))
    out["first"] = {"triangles": int(z["mesh_tri"][new].sum()), "disk_mb": round(float(n[new].sum()) * PER_TRIANGLE[c["detail"]] / 1e6), "seconds": round(float(z["mesh_tri"][new].sum()) * (4e-6 if c["detail"] == "light" else 3e-6) + 3 * bool(len(new)))}
    out["warning"] = _warn(out)
    return out


def _warn(w: dict[str, Any]) -> str:
    need, free = w["mb"], w["free_mb"]
    if not w["things"]:
        return "There is nothing of these kinds in what you chose."
    if not free or need < 0.7 * free:
        return ""
    much = f"This choice needs about {need / 1000:.1f} GB of memory, and {free / 1000:.1f} GB are free."
    return much + (" It will probably not fit. Choose fewer areas, light detail or no pictures." if need > free else " It may get slow. Close other programs or choose fewer areas.")


def _slots_of(z: dict[str, np.ndarray], rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(where each thing's materials begin, the materials) for some of the things."""
    many = z["slot"][rows + 1] - z["slot"][rows]
    start = np.concatenate([[0], np.cumsum(many)])
    return start, z["slots"][np.repeat(z["slot"][rows] - start[:-1], many) + np.arange(start[-1])]


_LIB = '''
import bpy, json, math, os, sys
import numpy as np
job = json.load(open(sys.argv[-1], encoding="utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
A = {k: np.load(os.path.join(job["pack"], k + ".npy"), mmap_mode="r") for k in ("rows", "part", "v", "n", "uv", "uv2", "at", "color", "tri", "slot")}
ob = None

def mesh(i, corners):
    """corners: everything hangs on the corners of the triangles, which is what simplifying keeps. Else on the points, which takes less room."""
    num, v0, nv, a0, na, t0, nt, slots, u0, nu = (int(x) for x in A["rows"][i])
    me, tri = bpy.data.meshes.new("m%d" % num), np.array(A["tri"][t0:t0 + nt], np.intc).ravel()
    me.vertices.add(nv); me.vertices.foreach_set("co", np.array(A["v"][v0:v0 + nv]).ravel())
    me.loops.add(nt * 3); me.polygons.add(nt)
    me.polygons.foreach_set("loop_start", np.arange(0, nt * 3, 3, np.intc)); me.attributes[".corner_vert"].data.foreach_set("value", tri)
    if slots > 1: me.polygons.foreach_set("material_index", np.array(A["slot"][t0:t0 + nt], np.intc))
    me.uv_layers.new(name="UVMap", do_init=False).uv.foreach_set("vector", np.array(A["uv"][v0:v0 + nv])[tri].ravel())
    if nu: me.uv_layers.new(name="UVInside", do_init=False).uv.foreach_set("vector", np.array(A["uv2"][u0:u0 + nu])[tri].ravel())
    c = np.array(A["color"][v0:v0 + nv], np.float32) / 255
    k = me.color_attributes.new("Color", "BYTE_COLOR", "CORNER" if corners else "POINT"); k.data.foreach_set("color_srgb", (c[tri] if corners else c).ravel())
    if na:
        at = np.array(A["at"][a0:a0 + na])
        if corners: me.uv_layers.new(name="Light", do_init=False).uv.foreach_set("vector", at[tri].ravel())
        else: me.attributes.new("Light", "FLOAT2", "POINT").data.foreach_set("vector", at.ravel())
    me.update(calc_edges=True)
    if not corners: me.attributes.new("custom_normal", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.array(A["n"][v0:v0 + nv]).ravel())
    for _ in range(slots): me.materials.append(None)
    me.validate()
    return me

def simple(me, part):
    global ob
    if ob is None:
        ob = bpy.data.objects.new("work", me); bpy.context.scene.collection.objects.link(ob)
        w = ob.modifiers.new("w", "WELD"); w.merge_threshold = 1e-4
        d = ob.modifiers.new("d", "DECIMATE"); d.use_collapse_triangulate = True
    ob.data = me; ob.modifiers["d"].ratio = part
    deps = bpy.context.evaluated_depsgraph_get(); deps.update()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(deps), depsgraph=deps); ob.data = blank
    if not 0 < len(new.polygons) <= .85 * len(me.polygons): bpy.data.meshes.remove(new); return None
    new.set_sharp_from_angle(angle=math.radians(35)); new.validate()
    while len(new.materials) < len(me.materials): new.materials.append(None)
    return new

blank, made, tris = bpy.data.meshes.new("blank"), [], 0
for i in range(len(A["rows"])):
    part, new = float(A["part"][i]), None
    if part < 1:
        me = mesh(i, True); new = simple(me, part); name = me.name
        bpy.data.meshes.remove(me)
        if new: new.name = name
    me = new or mesh(i, False)
    made.append(me); tris += len(me.polygons)
    if i % 100 == 99: print("DMS_STEP %d" % (i + 1), flush=True)
bpy.data.libraries.write(job["out"], set(made), fake_user=True, compress=True)
print("DMS_MADE %d %d" % (len(made), tris))
'''


def _joined(shapes: _Shapes, parts: list[Any], mid: list[float], blend: list[bool], rooms: list[bool]) -> dict[str, np.ndarray]:
    """One mesh out of its pieces, in Blender's axes and metres around its own middle. Numbers of the picture's places go from below up, as Blender wants them."""
    out: dict[str, list[np.ndarray]] = {k: [] for k in ("v", "n", "uv", "uv2", "at", "color", "tri", "slot")}
    got = [shapes.part(p[0], p[1]) for p in parts]
    lit, first = any(p["at"] is not None for p in got), 0
    for i, (p, (_m, _k, tint)) in enumerate(zip(got, parts)):
        n = len(p["v"])
        out["v"].append((p["v"] - np.float32(mid)) @ AXES.T * np.float32(INCH))
        out["n"].append((p["n"] if p["n"] is not None else np.tile(np.float32([0, 0, 1]), (n, 1))) @ AXES.T)
        uv = np.array(p["uv"] if p["uv"] is not None else np.zeros((n, 2), np.float32), np.float32)
        out["uv"].append(np.stack([uv[:, 0], 1 - uv[:, 1]], 1))
        if any(rooms):
            uv = np.array(p["uv2"], np.float32) if rooms[i] and p["uv2"] is not None else uv
            out["uv2"].append(np.stack([uv[:, 0], 1 - uv[:, 1]], 1))
        if lit:
            at = p["at"] if p["at"] is not None else np.zeros((n, 2), np.float32)
            out["at"].append(np.stack([at[:, 0], 1 - at[:, 1]], 1))
        c = np.full((n, 4), 255, np.uint8)
        if p["color"] is not None and p["color"][:, :3].any():
            c[:, :3] = p["color"][:, :3]
        if tint:
            a = stage.linear(c[:, :3] / 255) * stage.linear(np.array(tint) / 255)
            c[:, :3] = np.rint(np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055) * 255)
        c[:, 3] = p["mix"] if p["mix"] is not None and blend[i] else 0
        out["color"].append(c)
        out["tri"].append(p["tri"] + np.uint32(first))
        out["slot"].append(np.full(len(p["tri"]), i, np.uint8))
        first += n
    return {k: np.concatenate(v) if v else np.zeros((0, 2), np.float32) for k, v in out.items()}


def _build(game: Any, src: Path, place: str, detail: str, want: np.ndarray, log: Log, stop: Stop) -> dict[int, str]:
    """Makes the shapes that are missing, a file at a time. {mesh: file}. What is finished stays when it is stopped."""
    from tools import blender_link
    lib, have = src / "lib", _have(src, detail)
    new = [int(m) for m in want if int(m) not in have]
    if not new:
        return have
    lib.mkdir(exist_ok=True)
    for old in src.glob("work_*"):
        if time.time() - old.stat().st_mtime > 3600:
            shutil.rmtree(old, ignore_errors=True)
    z, meshes = _table(src), json.loads((src / "meshes.json").read_text(encoding="utf-8"))
    tri, part = z["mesh_tri"], _lighter(z) if detail == "light" else np.ones(len(z["mesh_tri"]))
    mats = json.loads((src / "materials.json").read_text(encoding="utf-8"))
    blend, rooms = [bool(m and m["shader"].startswith("environment_blend")) for _n, m, _l in mats], [bool(m and (g := _surface(m)["glow"]) and g.get("second")) for _n, m, _l in mats]
    who = np.zeros(len(tri), np.int64)
    who[z["mesh"][::-1]] = np.arange(len(z["mesh"]))[::-1]
    whole = int(tri[new].sum())
    _room(src, float((tri * part)[new].sum()) * PER_TRIANGLE[detail] + 250e6, "This part of the map")
    lots: list[list[int]] = [[]]
    room = 0
    for m in sorted(new, key=lambda m: (meshes[m][0][0][0], m)):
        if lots[-1] and room + tri[m] > PORTION:
            lots.append([])
            room = 0
        lots[-1].append(m)
        room += int(tri[m])
    ready, lock, reading = [0], threading.Lock(), threading.Lock()

    def tell(more: int = 0) -> None:
        with lock:
            ready[0] += more
            log(f"Making the shapes: {ready[0] * 100 // max(whole, 1)} %")

    def work(lot: list[int]) -> None:
        name = f"{detail}_{hashlib.blake2b(repr(lot).encode(), digest_size=8).hexdigest()}"
        tmp = Path(tempfile.mkdtemp(prefix="work_", dir=src))
        try:
            with reading:
                map_light._check_stop(stop)
                rows, at, all_ = [], [0, 0, 0, 0], {k: [] for k in ("v", "n", "uv", "uv2", "at", "color", "tri", "slot")}
                for m in lot:
                    parts, mid = meshes[m]
                    s = z["slot"][who[m]]
                    of = z["slots"][s:s + len(parts)]
                    p = _joined(shapes, parts, mid, [blend[x] for x in of], [rooms[x] for x in of])
                    rows.append([m, at[0], len(p["v"]), at[1], len(p["at"]), at[2], len(p["tri"]), len(parts), at[3], len(p["uv2"])])
                    at = [n + len(p[k]) for n, k in zip(at, ("v", "at", "tri", "uv2"))]
                    for k in all_:
                        all_[k].append(p[k])
                map_light._check_stop(stop)
                for k in list(all_):
                    np.save(tmp / f"{k}.npy", np.concatenate(all_.pop(k)))
                np.save(tmp / "rows.npy", np.array(rows, np.int64))
                np.save(tmp / "part.npy", part[lot].astype(np.float32))
            said = blender_link._run(game.blender, _LIB, {"pack": str(tmp), "out": str(tmp / "lib.blend")}, tmp, None, stop)
            if "DMS_MADE" not in said or not (tmp / "lib.blend").is_file():
                raise _err("Blender could not make the shapes of the map.\n" + "\n".join(said.strip().splitlines()[-6:]))
            os.replace(tmp / "lib.blend", lib / f"{name}.blend")
            (tmp / "lib.json").write_text(json.dumps(lot), encoding="utf-8")
            os.replace(tmp / "lib.json", lib / f"{name}.json")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        tell(int(tri[lot].sum()))
    tell()
    free = free_memory()
    with _Shapes(game, place, src, stop) as shapes, ThreadPoolExecutor(3 if free > 12000 else 2 if free > 7000 else 1) as pool:
        jobs = [pool.submit(work, lot) for lot in lots]
        try:
            for j in jobs:
                j.result()
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    return _have(src, detail)


def _light(game: Any, src: Path, place: str, log: Log, stop: Stop) -> Path:
    """The baked light on surfaces as one picture."""
    f = src / "light.exr"
    if not f.is_file():
        log("Reading the baked light")
        _room(src, 200e6, "The light")
        with _File(_source(game, place), stop) as file:
            a = map_light.light_of(file.read(f"maps/{PLACES[place][1]}/{map_scene.WALLS}"), map_scene.LIGHT // map_lamps.SIDE, stop)[0]
        if a.shape != (map_scene.LIGHT, map_scene.LIGHT, 3):
            raise _late(place, "the light picture has another size")
        part = src / f"light.{os.getpid()}.part"
        part.write_bytes(stage.write_exr(a))
        os.replace(part, f)
    return f


class _Near(map_lamps.Things):
    """The same as `map_lamps.Things` for a map with many millions of triangles: sorted by where they are, so that a lamp only looks at those around it, and kept in steps of half an inch, which takes half the memory."""
    WIDE = 512.0

    def __init__(self, v: np.ndarray) -> None:
        self.v = v if v.dtype == np.int16 else self.packed(v)
        key = np.empty(len(v), np.int16)
        for i in range(0, len(v), 1_000_000):
            c, mid, wide = self._about(self.v[i:i + 1_000_000])
            at = np.floor((mid[:, :2] + FAR) / self.WIDE).astype(np.int16).clip(0, 63)
            key[i:i + len(c)] = np.where(wide > self.WIDE / 2, 64 * 64, at[:, 1] * 64 + at[:, 0])
        o = np.argsort(key, kind="stable")
        self.v, self.start = self.v[o], np.searchsorted(key[o], np.arange(64 * 64 + 2))

    @staticmethod
    def packed(v: np.ndarray) -> np.ndarray:
        return np.rint(v * 2).clip(-32768, 32767).astype(np.int16)

    @staticmethod
    def _about(v: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        c = v.astype(np.float32) / 2
        lo, hi = c.min(1), c.max(1)
        return c, (lo + hi) / 2, np.linalg.norm(hi - lo, axis=1) / 2

    def around(self, at: np.ndarray, far: float, size: int) -> np.ndarray:
        a, b = (np.floor((np.asarray(at[:2]) + s * (far + self.WIDE / 2) + FAR) / self.WIDE).astype(np.int64).clip(0, 63) for s in (-1, 1))
        s = [slice(self.start[y * 64 + a[0]], self.start[y * 64 + b[0] + 1]) for y in range(a[1], b[1] + 1)] + [slice(self.start[64 * 64], None)]
        few = map_lamps.Things.__new__(map_lamps.Things)
        few.v, few.mid, few.wide = self._about(np.concatenate([self.v[i] for i in s]))
        return few.around(at, far, size)


def _parts_of(lamps: list[dict[str, Any]], things: map_lamps.Things, at: np.ndarray, facing: np.ndarray, old: np.ndarray, check_: Callable[[], None], done: Callable[[int], None], first: int, least: float) -> tuple[map_lamps.Shares, dict[str, float]]:
    """The same as `map_lamps.shares`, in half the memory: the large map has thousands of lamps, and each reaches many places. Parts below `least` of the light at a place are left out."""
    total, found, lock, n = np.zeros_like(old), [None] * len(lamps), threading.Lock(), 0
    large = threading.Lock()

    def work(i: int) -> None:
        nonlocal n
        check_()
        if lamps[i]["baked"]:
            with large if lamps[i]["range"] > 700 else contextlib.nullcontext():
                who, light = map_lamps._one(lamps[i], things, at, facing, old)
            part = light / np.maximum(old[who], 1e-12)
            m = part.max(1, initial=0) >= least
            with lock:
                total[who] += light
            found[i] = who[m].astype(np.uint32), part[m].clip(0, 1e4).astype(np.float16)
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
    many = max(int(lit.sum()), 1)
    said = {"all": round(float(np.minimum(total[:first], old[:first]).sum() / max(float(old[:first].sum()), 1e-9)), 3), "strong": round(float(strong.sum() / many), 3), "is": round(2 ** float(np.median(ratio)), 2),
            "off": round(float(np.median(np.abs(ratio - np.median(ratio)))), 2), "over": round(float((lit & (sums > 1.5 * grey)).sum() / many), 3)}
    del grey, sums, lit, strong, ratio
    keep = np.minimum(1, (1 - map_lamps.STAYS) * old / np.maximum(total, 1e-12))
    light_of_all = old.sum(1)
    out: list[Any] = []
    start = [0]
    for i, got in enumerate(found):
        found[i] = None
        if got is not None:
            who, part = got
            now = part * keep[who]
            whole = (now * old[who]).sum(1) / np.maximum(light_of_all[who], 1e-12)
            p, q = (np.floor(a.clip(0, 1) * 255 + 0.5 * (a > 0)).clip(0, 255).astype(np.uint8) for a in (now, whole))
            m = p.max(1) >= max(2, int(least * 255))
            out.append((who[m], p[m], q[m]))
            start.append(start[-1] + int(m.sum()))
        else:
            start.append(start[-1])
    empty = np.zeros(0, np.uint32), np.zeros((0, 3), np.uint8), np.zeros(0, np.uint8)
    return map_lamps.Shares([x["id"] for x in lamps], np.array(start), *(np.concatenate([e, *(x[k] for x in out)]) for k, e in enumerate(empty))), said


def _share(game: Any, src: Path, place: str, log: Log, stop: Stop) -> None:
    """Finds out which lamp lights what: view.npz, and light_live.exr with what the lamps add that the game shines with while playing."""
    check_ = lambda: map_light._check_stop(stop)  # noqa: E731
    z, meshes = _table(src), json.loads((src / "meshes.json").read_text(encoding="utf-8"))
    mats = json.loads((src / "materials.json").read_text(encoding="utf-8"))
    lamps = json.loads((src / "lamps.json").read_text(encoding="utf-8"))
    solid = np.array([not m or _surface(m)["how"] == "solid" for _n, m, _l in mats])
    back = np.linalg.inv(AXES * INCH)
    users: dict[int, list[int]] = {}
    for i, m in enumerate(z["mesh"].tolist()):
        users.setdefault(m, []).append(i)
    shadow: list[np.ndarray] = []
    kinds = list(KINDS)
    least = 8.0 if place == "match" else 3.0
    casts = ~np.isin(z["kind"], [kinds.index("sticker"), kinds.index("skyline")])

    def corners() -> Iterator[tuple[np.ndarray, ...]]:
        some: list[tuple[np.ndarray, ...]] = []
        with _Shapes(game, place, src, stop) as shapes:
            for k, m in enumerate(sorted(users, key=lambda m: meshes[m][0][0][0])):
                if k % 1000 == 0:
                    log(f"Finding out where the light picture lies: {k * 100 // len(users)} %")
                parts, mid = meshes[m]
                for j, (model, call, _tint) in enumerate(parts):
                    p = None
                    for i in users[m]:
                        slot = z["slots"][z["slot"][i] + j]
                        if not (casts[i] and solid[slot] or mats[slot][2]):
                            continue
                        p = p or shapes.part(model, call)
                        g = z["matrix"][i].astype(np.float64)
                        turn = back @ g[:3, :3] @ np.linalg.inv(back)
                        v = (p["v"] - np.float32(mid)) @ turn.T.astype(np.float32) + (back @ g[:3, 3]).astype(np.float32)
                        c = v[p["tri"]]
                        if casts[i] and solid[slot]:
                            shadow.append(_Near.packed(c[(c.max(1) - c.min(1)).max(1) > least]))
                        if p["at"] is not None and p["n"] is not None:
                            n = p["n"] @ np.linalg.inv(turn).astype(np.float32)
                            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
                            some.append((c, n[p["tri"]], p["at"][p["tri"]]))
                if sum(len(x[0]) for x in some) > 50_000:
                    yield tuple(np.concatenate(x) for x in zip(*some))
                    some.clear()
        if some:
            yield tuple(np.concatenate(x) for x in zip(*some))
    at, facing, there = map_lamps.where(corners(), check_)
    v = np.concatenate(shadow)
    shadow.clear()
    things = _Near(v)
    del v
    check_()
    log("Reading the baked light")
    side, n = map_lamps.SIDE, map_scene.LIGHT // map_lamps.SIDE
    with _File(_source(game, place), stop) as file:
        light = map_light.light_of(file.read(f"maps/{PLACES[place][1]}/{map_scene.WALLS}"), n, stop)[0]
    old = np.empty((side, side, 3), np.float32)
    for i in range(0, map_scene.LIGHT, 256):
        old[i // n:(i + 256) // n] = light[i:i + 256].astype(np.float32).reshape(256 // n, n, side, n, 3).mean((1, 3))
    old = old.reshape(-1, 3)
    rows = len(z["id"])
    middle = np.repeat((z["lo"] + z["hi"]) / 2, 6, 0)
    faces = np.tile(np.float32([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]), (rows, 1))
    around = z["around"].astype(np.float32).reshape(-1, 3)
    log("Finding out what the lamps add that shine while playing")
    live = map_lamps.live(lamps, things, at, facing, there, check_)
    live2 = map_lamps.live(lamps, things, middle, faces, None, check_)
    for got in live:
        if got is not None:
            y, x = got[0] // side * n, got[0] % side * n
            for i in range(n * n):
                light[y + i // n, x + i % n] += got[1].astype(light.dtype)
    part = src / f"live.{os.getpid()}.part"
    part.write_bytes(stage.write_exr(light))
    del light
    check_()
    walls = np.flatnonzero(there & (old.max(1) > 1e-5))
    said = [0.0]

    def done(i: int) -> None:
        if time.time() - said[0] > 1 or i == len(lamps):
            said[0] = time.time()
            log(f"Finding out which lamp lights what: {i} of {len(lamps)}")
    both, fits = _parts_of(lamps, things, np.concatenate([at[walls], middle]), np.concatenate([facing[walls], faces]), np.concatenate([old[walls], around]), check_, done, len(walls), 0.03 if place == "match" else map_lamps.LEAST)
    got, own = both.split([walls, np.arange(rows * 6)])
    block = np.zeros_like(old)
    block[walls] = old[walls]
    baked2 = [(own.blocks[s], own.parts[s] / np.float32(255) * around[own.blocks[s]]) for s in (slice(own.start[i], own.start[i + 1]) for i in range(len(lamps)))]
    map_scene._view(src / f"view.{os.getpid()}.part", lamps, (block, got, live), (around, baked2, live2))
    os.replace(part, src / "light_live.exr")
    (src / "shares.json").write_text(json.dumps({"fits": fits, "blocks": np.diff(got.start).tolist()}), encoding="utf-8")
    os.replace(src / f"view.{os.getpid()}.part", src / "view.npz")


def _link(src: Path, to: Path) -> None:
    """The same file under a second name: Blender only reads it, and it takes no room."""
    if to.is_file() and to.stat().st_size == src.stat().st_size:
        return
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(f"{to.name}.{os.getpid()}.part")
    part.unlink(missing_ok=True)
    try:
        try:
            os.link(src, part)
        except OSError:
            shutil.copyfile(src, part)
        os.replace(part, to)
    finally:
        part.unlink(missing_ok=True)


def _tidy(src: Path) -> None:
    """Half written files go: those of this program, and old ones that a power cut left."""
    for f in [*src.glob("*.part"), *(src / "pics").glob("*.part")]:
        try:
            if f".{os.getpid()}." in f.name or time.time() - f.stat().st_mtime > 3600:
                f.unlink()
        except OSError:
            pass


def ready(game: Any, place: str = "match") -> bool:
    """The list of the map is made, so `areas` and `weigh` answer at once."""
    return (_folder(game, _place(place)) / "list.json").is_file()


def areas(game: Any, place: str = "match", folder: Path | str | None = None, log: Log = lambda s: None, stop: Stop = None) -> dict[str, Any]:
    """What can be chosen: {"areas": [{"key", "name", "lane", "color", "outline": closed lines, "label": where the name goes, "start" of a lane {at, turn}}], "kinds": [{"key", "name"}],"""
    src = _listed(game, place, log, stop)
    d = json.loads((src / "list.json").read_text(encoding="utf-8"))
    d["map"] = src.name
    if folder is not None:
        out = Path(folder)
        try:
            z = _table(src)
            out.mkdir(parents=True, exist_ok=True)
            if d.get("picture"):
                _link(src / d["picture"], out / d["picture"])
            with (out / "weigh.part").open("wb") as f:
                np.savez_compressed(f, **{k: z[k] for k in ("kind", "areas", "mesh", "lo", "hi", "pairs", "mesh_tri", "slot", "slots")}, light_tri=(z["mesh_tri"] * _lighter(z)).astype(np.int64))
            os.replace(out / "weigh.part", out / "weigh.npz")
            _write(out / "areas.json", json.dumps(d))
        except _BAD as exc:
            raise _failed(place, exc) from None
    return {**d, "picture": str(src / d["picture"]) if d.get("picture") else None}


def make(game: Any, choice: Any, folder: Path | str, log: Log = print, stop: Stop = None) -> Path:
    """Writes what was chosen into that folder and returns it; see the top of this file for what is in it. Only what no earlier choice needed is made, the rest is linked."""
    c, out = check(choice), Path(folder)
    place = c["place"]
    src = _listed(game, place, log, stop)
    while not _LOCK.acquire(timeout=0.2):
        map_light._check_stop(stop)
    try:
        d, z = json.loads((src / "list.json").read_text(encoding="utf-8")), _table(src)
        on = np.flatnonzero(pick(z, [a["key"] for a in d["areas"]], c))
        if not len(on):
            raise _err("There is nothing of these kinds in what you chose. Choose more areas or more kinds of things.")
        want = np.unique(z["mesh"][on])
        have = _build(game, src, place, c["detail"], want, log, stop)
        map_light._check_stop(stop)
        start, slots = _slots_of(z, on)
        used, slots = np.unique(slots, return_inverse=True)
        mats = json.loads((src / "materials.json").read_text(encoding="utf-8"))
        log("Making the colour pictures")
        dressed = _dressed(game, [tuple(mats[i]) for i in used], c["pictures"], src / "pics", log, stop)
        light = _light(game, src, place, log, stop)
        if (src / "light_live.exr").is_file() and (src / "view.npz").is_file():
            light = src / "light_live.exr"
        log("Reading the sun, the sky and the fog")
        stage.make(game, place, src / "stage")
        map_light._check_stop(stop)

        log("Putting it together for Blender")
        libs = sorted({have[int(m)] for m in want})
        lib_of = np.full(len(z["mesh_tri"]), -1, np.int32)
        lib_of[want] = [libs.index(have[int(m)]) for m in want]
        to = out / src.name
        for f in libs:
            _link(src / "lib" / f"{f}.blend", to / "lib" / f"{f}.blend")
        for m in dressed:
            for k in ("picture", "picture2", "glow_picture"):
                if m.get(k):
                    _link(src / "pics" / m[k], to / "pics" / m[k])
                    m[k] = f"{src.name}/pics/{m[k]}"
        for f in (src / "stage").iterdir():
            _link(f, to / "stage" / f.name)
        _link(light, to / light.name)
        files = {"libs": [f"{src.name}/lib/{f}.blend" for f in libs], "light": f"{src.name}/{light.name}", "stage": f"{src.name}/stage"}
        lamps = json.loads((src / "lamps.json").read_text(encoding="utf-8"))
        if light.name == "light_live.exr":
            _link(src / "view.npz", to / "view.npz")
            files["view"] = f"{src.name}/view.npz"
            for x, n in zip(lamps, json.loads((src / "shares.json").read_text(encoding="utf-8"))["blocks"]):
                x["blocks"] = n
        sun = next((stage._sun(e) for e in stage._entities(game, place) if e["classname"] == "light_environment" and stage._on(e)), None)
        _write(to / "lamps.json", json.dumps({"lamps": lamps, "sun": sun, "kept": map_lamps.KEPT}))
        files["lamps"] = f"{src.name}/lamps.json"
        name = f"things_{hashlib.blake2b(json.dumps(c, sort_keys=True).encode(), digest_size=8).hexdigest()}.npz"
        with (to / f"{name}.part").open("wb") as f:
            np.savez_compressed(f, **{k: z[k][on] for k in ("id", "more", "kind", "areas", "mesh", "matrix", "lo", "hi", "tint", "around")}, rows=on, slot=start, slots=slots.astype(np.int32), lib_of=lib_of)
        os.replace(to / f"{name}.part", to / name)
        files["things"] = f"{src.name}/{name}"
        tri = z["mesh_tri"] * (_lighter(z) if c["detail"] == "light" else 1)
        said = {"v": V, "place": place, "name": d["name"], "game": d["game"], "map": src.name, "choice": c, "kinds": list(KINDS), "areas": [a["key"] for a in d["areas"]], "side": map_scene.LIGHT, "start": d["start"], "materials": dressed, "files": files,
                "counts": {"things": len(on), "meshes": len(want), "triangles": int(tri[want].sum()), "all_triangles": int(tri[z["mesh"][on]].sum())}}
        _write(out / "parts.json", json.dumps(said))
        for old in to.glob("things_*.npz"):
            if old.name != name and time.time() - old.stat().st_mtime > 3600:
                old.unlink(missing_ok=True)
    except _BAD as exc:
        raise _failed(place, exc) from None
    finally:
        _tidy(src)
        _LOCK.release()
    return out


def lamps(game: Any, place: str = "match", log: Log = print, stop: Stop = None) -> None:
    """Finds out which part of the baked light is from which lamp, so that a change of a lamp can be shown. Takes some minutes, once per version of the map; the next `make` then brings it along."""
    src = _listed(game, place, log, stop)
    while not _LOCK.acquire(timeout=0.2):
        map_light._check_stop(stop)
    try:
        if not (src / "view.npz").is_file():
            _room(src, 400e6, "The light of the lamps")
            _share(game, src, place, log, stop)
    except _BAD as exc:
        raise _failed(place, exc) from None
    finally:
        _tidy(src)
        _LOCK.release()


def size(game: Any) -> dict[str, int]:
    """{place: bytes on the disk} of what is kept for later. Files that a folder of Blender shares with it are counted here too."""
    out = {}
    for d in (game.cache / "map_parts").glob("*"):
        place = d.name.split("_")[0]
        out[place] = out.get(place, 0) + sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    return out


def clear(game: Any, place: str | None = None) -> int:
    """Deletes what is kept, for one place or for all, and returns the bytes. It is made again when it is wanted. Scenes in Blender go on working, as their folder has the files under its own names."""
    if place is not None:
        _place(place)
    got = sum(n for p, n in size(game).items() if place in (None, p))
    with _LOCK:
        _table.cache_clear()
        for d in (game.cache / "map_parts").glob("*" if place is None else f"{place}_*"):
            shutil.rmtree(d, ignore_errors=True)
    return got
