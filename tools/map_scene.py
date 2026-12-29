"""The Sandbox or the Hideout as a folder for Blender: the map itself, its baked light and its lamps."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import tempfile
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np

from tools import map_ents, map_lamps, map_light, stage

V = 3
PLACES = map_light.PLACES
LIGHT = 4096
PICTURE = 512
FILES = ("scene.glb", "light.exr", "lamps.json", "view.npz", "map.json")
OWN = ("shares.npz", "heroes.npz")
NEEDED = 2_900_000_000
NO_SHADOW = 0x20
WALLS, HEROES = "lightmaps/directional_irradiance_sh2_dc.vtex_c", "lightmaps/env_light_probe_volume_atlas.vtex_c"
_LOCK = threading.Lock()
_KIND = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_MANY = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
Stop = threading.Event | None


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _late(place: str, why: str = "") -> Exception:
    return _err(f"The map of the {PLACES[place][0]} could not be read. {map_light.LATE}" + (f"\n({why})" if why else ""))


def _data(text: str) -> Any:
    """The DATA of a file, as the unpacker prints it."""
    t = text[text.index("\n{", text.index("<!-- kv3")):text.rindex("}") + 1]
    t = re.sub(r"(?m)^(\s*)(\w+) =", r'\1"\2":', t)
    t = re.sub(r'\b[a-z_|]+:"', '"', t)
    t = re.sub(r'(?m)([\w"\]}])[ \t]*\n(?=\s*")', r"\1,\n", t)
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", t), strict=False)


def _layouts(text: str) -> set[str]:
    """The models whose surfaces have a place in the light picture. In the game that is always the fourth set of coordinates (number 3), stored as two whole numbers of 16 bits;"""
    out = set()
    for b in re.split(r"^\[\d+/\d+\] ", text, flags=re.M)[1:]:
        if re.search(r'm_pSemanticName = "texcoord"\s+m_nSemanticIndex = 3\s+m_Format = 35\b', b):
            out.add(b.split("\n", 1)[0].strip().rsplit("/", 1)[-1].removesuffix(".vmdl_c"))
    return out


def _marks(nodes: dict[str, Any]) -> tuple[set[str], set[str]]:
    """(what throws no shadow, what is only there for far away), by the names the unpacker gives."""
    def flags(x: Any) -> int:
        return x if isinstance(x, int) else NO_SHADOW * ("NO_SHADOWS" in str(x))

    name = lambda a: a["m_renderableModel"].rsplit("/", 1)[-1].removesuffix(".vmdl")  # noqa: E731
    bright, far = set(), set()
    for a in nodes["m_aggregateSceneObjects"]:
        for i, x in enumerate(a["m_aggregateMeshes"]):
            one = f"{name(a)}_fragment{i + 1}"
            if flags(x["m_objectFlags"]) & NO_SHADOW:
                bright.add(one)
            if x["m_nLODGroupMask"] and not x["m_nLODGroupMask"] & 1:
                far.add(one)
    return bright | {name(a) for a in nodes["m_sceneObjects"] if flags(a["m_nObjectTypeFlags"]) & NO_SHADOW}, far


def _turned(n: dict[str, Any]) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    if "rotation" in n:
        x, y, z, w = n["rotation"]
        m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, :3] = m[:3, :3] * np.array(n.get("scale", (1, 1, 1)))
    m[:3, 3] = n.get("translation", (0, 0, 0))
    return m


def _parts(d: dict[str, Any], blob: np.ndarray, lit: set[str]) -> list[dict[str, Any]]:
    """Every piece of the map: {"name", "key", "moves", "mat", "v", "n", "uv", "uv2": its second set of coordinates or None, "at" in the light picture or None, "tri"}, in the game's axes and inches."""
    def array(i: int) -> np.ndarray:
        a = d["accessors"][i]
        b, t, n = d["bufferViews"][a["bufferView"]], np.dtype(_KIND[a["componentType"]]), _MANY[a["type"]]
        at, step = b.get("byteOffset", 0) + a.get("byteOffset", 0), b.get("byteStride") or t.itemsize * n
        raw = blob[at:at + step * (a["count"] - 1) + t.itemsize * n]
        return np.ndarray((a["count"], n), t, raw, strides=(step, t.itemsize))

    out: list[dict[str, Any]] = []

    def walk(i: int, up: np.ndarray) -> None:
        n = d["nodes"][i]
        m = up @ _turned(n)
        name = n.get("name") or ""
        key = re.sub(r"(_fragment\d+|\.[^.]*)$", "", name)
        for p in d["meshes"][n["mesh"]]["primitives"] if "mesh" in n else ():
            a = p["attributes"]
            if "indices" not in p or "POSITION" not in a or p.get("mode", 4) != 4:
                continue
            used, tri = np.unique(array(p["indices"]).reshape(-1), return_inverse=True)
            last = max((int(k[9:]) for k in a if k.startswith("TEXCOORD_")), default=0)
            v = array(a["POSITION"])[used] @ m[:3, :3].T + m[:3, 3]
            nor = array(a["NORMAL"])[used] @ np.linalg.inv(m[:3, :3]) if "NORMAL" in a else np.zeros_like(v)
            nor = nor / np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-9)
            tri = tri.reshape(-1, 3).astype(np.uint32)
            if np.linalg.det(m[:3, :3]) < 0:
                tri = tri[:, ::-1]
            out.append({"name": name, "key": key, "moves": "skin" in n, "mat": p.get("material"), "v": (v[:, [2, 0, 1]] / 0.0254).astype(np.float32), "n": nor[:, [2, 0, 1]].astype(np.float32),
                        "uv": array(a["TEXCOORD_0"])[used].astype(np.float32) if "TEXCOORD_0" in a else np.zeros((len(used), 2), np.float32),
                        "uv2": array(a["TEXCOORD_1"])[used].astype(np.float32) if last > 1 or last and key not in lit else None,
                        "at": array(a[f"TEXCOORD_{last}"])[used].astype(np.float32) if last and key in lit else None, "tri": tri,
                        "color": _paint(array(a["COLOR_0"])[used]) if "COLOR_0" in a else None})
        for c in n.get("children", ()):
            walk(c, m)

    for r in d["scenes"][d.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    del walk
    return out


def _paint(c: np.ndarray) -> np.ndarray | None:
    """The colour painted on the points as four bytes, None when it is white everywhere, or black: then nobody painted it."""
    if c.dtype.kind == "f":
        c = np.rint(c.clip(0, 1) * 255)
    c = np.concatenate([c[:, :3].astype(np.uint8), np.full((len(c), 1), 255, np.uint8)], 1)
    return None if (c == 255).all() or not c[:, :3].any() else c


def _why_not(p: dict[str, Any], mat: dict[str, Any], far: set[str]) -> str:
    """Why a piece is left out, "" when it stays."""
    if p["moves"]:
        return "things that move"
    if p["name"] in far:
        return "simpler shapes for far away"
    shader = (mat.get("extras") or {}).get("vmat", {}).get("ShaderName", "")
    if "overlay" in shader or "overlay" in p["name"]:
        return "pictures lying on walls and floor"
    if mat.get("alphaMode") == "BLEND":
        return "glass, smoke and water"
    if not mat or "/tools/" in str((mat.get("extras") or {}).get("vmat", {}).get("Name", "")) or "sky" in shader:
        return "invisible things and the sky"
    return ""


def _picture(f: Path, clear: bool) -> tuple[bytes, str] | None:
    from PIL import Image
    try:
        with Image.open(f) as im:
            im = im.convert("RGBA" if clear else "RGB")
            im.thumbnail((PICTURE, PICTURE), Image.Resampling.BOX)
            b = io.BytesIO()
            im.save(b, "PNG") if clear else im.save(b, "JPEG", quality=88)
    except (OSError, ValueError):
        return None
    return b.getvalue(), "image/png" if clear else "image/jpeg"


def _lit_from_inside(mat: dict[str, Any]) -> dict[str, Any] | None:
    """The light behind a window: a glass with one or two pictures behind it, of which the material says how bright they are. None when nothing shines there."""
    v = (mat.get("extras") or {}).get("vmat", {})
    if v.get("ShaderName") != "environment_parallax_layered.vfx":
        return None
    num, vec, tex = (v.get(k) or {} for k in ("FloatParams", "VectorParams", "TextureParams"))
    out: dict[str, Any] = {"glass": tex.get("g_tMask"), "covers": tex.get("g_tMask2"), "layers": []}
    for n, mask in ((2, "TextureSelfIllumMask2"), (3, "TextureLayer3SelfIllumMask")):
        level, part = float(num.get(f"g_flEmissiveLevel{n}") or 0), vec.get(mask)
        if not tex.get(f"g_tColor{n}") or part is not None and not part[0] > 0:
            level = 0.0
        out["layers"].append({"picture": tex.get(f"g_tColor{n}"), "light": [level * float(x) for x in (vec.get(f"g_vEmissiveTint{n}") or (1, 1, 1))[:3]],
                              "part": None if part is None else float(part[0])})
    return out if any(max(x["light"]) > 0.02 for x in out["layers"]) else None


def _inside_names(w: dict[str, Any]) -> list[str]:
    return [x for x in (w["glass"], w["covers"], *(a["picture"] for a in w["layers"])) if x]


def _inside(w: dict[str, Any], files: dict[str, Path]) -> tuple[bytes, float] | None:
    """That light as one picture and how strong it is: the second layer lies behind the first, and what is dirty on the glass hides a part of both."""
    from PIL import Image

    def read(name: str | None) -> np.ndarray | None:
        if not name or name not in files:
            return None
        with Image.open(files[name]) as im:
            im = im.convert("RGBA")
            return np.dstack([np.asarray(x.resize((PICTURE, PICTURE), Image.Resampling.BOX), np.float32) / 255 for x in im.split()])

    try:
        glass, covers, total = read(w["glass"]), read(w["covers"]), np.zeros((PICTURE, PICTURE, 3), np.float32)
        front = np.ones((PICTURE, PICTURE), np.float32) if covers is None else covers[:, :, 0]
        for a, there in zip(w["layers"], (front, 1 - front)):
            if max(a["light"]) > 0 and (p := read(a["picture"])) is not None:
                total += stage.linear(p[:, :, :3]) * np.float32(a["light"]) * (there * (p[:, :, 3] if a["part"] is None else a["part"]))[:, :, None]
    except (OSError, ValueError):
        return None
    if glass is not None:
        total *= 1 - glass[:, :, 0].mean()
    most = float(total.max())
    if most < 0.01:
        return None
    x = total / most
    b = io.BytesIO()
    Image.fromarray(np.rint(255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * x.clip(1e-9) ** (1 / 2.4) - 0.055)).clip(0, 255).astype(np.uint8)).save(b, "JPEG", quality=88)
    return b.getvalue(), most


def _groups(parts: list[dict[str, Any]]) -> dict[tuple[int, bool], list[dict[str, Any]]]:
    """What becomes one object: {(material, with baked light): pieces}"""
    out: dict[tuple[int, bool], list[dict[str, Any]]] = {}
    for p in parts:
        out.setdefault((p["mat"], p["at"] is not None), []).append(p)
    return out


def _glb(parts: list[dict[str, Any]], d: dict[str, Any], src: Path, check: Callable[[], None], inside: dict[int, tuple[bytes, float]] | None = None) -> bytes:
    """One object for each material, and one more when a material is used with and without baked light. `inside`: the light behind windows, for the numbers of their materials."""
    groups = _groups(parts)
    wanted, glows = {}, {}
    for i in sorted({k[0] for k in groups}):
        m = d["materials"][i]
        tex = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if tex is not None and (uri := d["images"][d["textures"][tex["index"]]["source"]].get("uri")):
            wanted[i] = (uri, m.get("alphaMode") == "MASK")
        num = (m.get("extras") or {}).get("vmat", {}).get("FloatParams", {})
        if "emissiveTexture" in m and (num.get("g_flSelfIllumScale1") or 0) > 0.05 and (uri := d["images"][d["textures"][m["emissiveTexture"]["index"]]["source"]].get("uri")):
            glows[i] = (uri, False), {"glow": float(num["g_flSelfIllumScale1"]), "own": float(num.get("g_flSelfIllumAlbedoFactor1", 1))}
    todo = sorted({*wanted.values(), *(k for k, _more in glows.values())})
    with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        got = dict(zip(todo, pool.map(lambda x: (check(), _picture(src / x[0], x[1]))[1], todo)))
    blob, views, acc, images, textures, mats, meshes, nodes = [], [], [], [], [], [], [], []
    size = points = 0

    def view(b: bytes, target: int | None = None) -> int:
        nonlocal size
        views.append({"buffer": 0, "byteOffset": size, "byteLength": len(b), **({"target": target} if target else {})})
        b += bytes(-len(b) % 4)
        blob.append(b)
        size += len(b)
        return len(views) - 1

    def array(a: np.ndarray, target: int = 34962, **more: Any) -> int:
        kind = {v: k for k, v in _KIND.items()}[a.dtype.str.replace("|", "")]
        acc.append({"bufferView": view(a.tobytes(), target), "componentType": kind, "count": len(a), "type": "SCALAR" if a.ndim == 1 else f"VEC{a.shape[1]}", **more})
        return len(acc) - 1

    where: dict[tuple[str, bool], int] = {}
    for k in todo:
        if got[k]:
            images.append({"bufferView": view(got[k][0]), "mimeType": got[k][1], "name": Path(k[0]).stem})
            textures.append({"source": len(images) - 1, "sampler": 0})
            where[k] = len(textures) - 1
    rooms = {}
    for i in sorted({k[0] for k in groups} & set(inside or {})):
        images.append({"bufferView": view(inside[i][0]), "mimeType": "image/jpeg", "name": f"{d['materials'][i].get('name') or i} inside"})
        textures.append({"source": len(images) - 1, "sampler": 0})
        rooms[i] = len(textures) - 1
    for (i, baked), some in groups.items():
        m = d["materials"][i]
        pbr: dict[str, Any] = {"metallicFactor": 0.0, "roughnessFactor": 0.9}
        if m.get("pbrMetallicRoughness", {}).get("baseColorFactor"):
            pbr["baseColorFactor"] = m["pbrMetallicRoughness"]["baseColorFactor"]
        if wanted.get(i) in where:
            pbr["baseColorTexture"] = {"index": where[wanted[i]]}
        clear = m.get("alphaMode") == "MASK"
        shine, own = {}, {}
        if i in glows and glows[i][0] in where:
            shine, own = {"emissiveTexture": {"index": where[glows[i][0]]}, "emissiveFactor": [min(1.0, max(0.0, x)) for x in m.get("emissiveFactor", (1, 1, 1))]}, glows[i][1]
        if i in rooms and all(p["uv2"] is not None for p in some):
            shine, own = {"emissiveTexture": {"index": rooms[i], "texCoord": 1 + baked}, "emissiveFactor": [1, 1, 1]}, {"glow": inside[i][1], "own": 0.0, "inside": 1 + baked}
        name = m.get("name") or f"material {i}"
        mats.append({"name": name, "pbrMetallicRoughness": pbr, "doubleSided": bool(m.get("doubleSided")), "extras": {"baked": int(baked), "painted": int(any(p["color"] is not None for p in some)), **own}, **shine, **({"alphaMode": "MASK", "alphaCutoff": m.get("alphaCutoff", 0.5)} if clear else {})})
        more: dict[str, Any] = {}
        first = np.cumsum([0, *(len(p["v"]) for p in some)])
        v = np.concatenate([p["v"] for p in some])[:, [1, 2, 0]] * np.float32(0.0254)
        a = {"POSITION": array(v.astype("<f4"), min=v.min(0).tolist(), max=v.max(0).tolist()), "NORMAL": array(np.concatenate([p["n"] for p in some])[:, [1, 2, 0]].astype("<f4")),
             "TEXCOORD_0": array(np.concatenate([p["uv"] for p in some]).astype("<f4"))}
        if baked:
            a["TEXCOORD_1"] = array(np.rint(np.concatenate([p["at"] for p in some]).clip(0, 1) * 65535).astype("<u2"), normalized=True)
        else:
            a["_LIGHT"] = array(np.concatenate([p["light"] for p in some]).astype("<f4"))
            more = {"extras": {"first": points}}
            points += len(v)
        if "inside" in own:
            a[f"TEXCOORD_{1 + baked}"] = array(np.concatenate([p["uv2"] for p in some]).astype("<f4"))
        if any(p["color"] is not None for p in some):
            a["COLOR_0"] = array(np.concatenate([p["color"] if p["color"] is not None else np.full((len(p["v"]), 4), 255, np.uint8) for p in some]), normalized=True)
        tri = np.concatenate([p["tri"] + np.uint32(n) for p, n in zip(some, first)]).reshape(-1)
        meshes.append({"name": name, "primitives": [{"attributes": a, "indices": array(tri.astype("<u4"), 34963), "material": len(mats) - 1}]})
        nodes.append({"mesh": len(meshes) - 1, "name": name, **more})
    g = {"asset": {"version": "2.0", "generator": "Deadlock Modding Studio"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes, "materials": mats,
         "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": size}], "samplers": [{"wrapS": 10497, "wrapT": 10497}], **({"images": images, "textures": textures} if images else {})}
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    return b"".join([struct.pack("<4sII", b"glTF", 2, 28 + len(js) + size), struct.pack("<I4s", len(js), b"JSON"), js, struct.pack("<I4s", size, b"BIN\0"), *blob])


def _volumes(ents: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The rooms the game keeps the light for heroes for, large ones first."""
    out = []
    for e in ents:
        e = {k.lower(): v for k, v in e.items()}
        if e["classname"] != "env_combined_light_probe_volume" or "light_probe_size_x" not in e:
            continue
        p, y, r = np.radians(stage._nums(e, "angles", (0, 0, 0)))
        cp, sp, cy, sy, cr, sr = np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r)
        out.append({"at": np.array(stage._nums(e, "origin", (0, 0, 0))), "lo": np.array(stage._nums(e, "box_mins", (0, 0, 0))), "hi": np.array(stage._nums(e, "box_maxs", (0, 0, 0))),
                    "turn": np.array([[cp * cy, cp * sy, -sp], [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp], [cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp]]),
                    "size": [int(stage._num(e, f"light_probe_size_{c}", 0)) for c in "xyz"], "first": [int(stage._num(e, f"light_probe_atlas_{c}", 0)) for c in "xyz"]})
    return sorted((v for v in out if min(v["size"]) > 0), key=lambda v: -np.prod(v["hi"] - v["lo"]))


def _around(volumes: list[dict[str, Any]], light: np.ndarray, v: np.ndarray, n: np.ndarray, blocks: np.ndarray | None = None, each: np.ndarray | None = None) -> np.ndarray:
    """The light for heroes at points with a direction; black outside of all rooms. `blocks` [point, 3] gets the numbers of the three blocks of the picture it comes from, `each` [point, 3, colour] the light from each."""
    layers, out = len(light) // 6, np.zeros((len(v), 3), np.float32)
    for room in volumes:
        p = (v - room["at"].astype(np.float32)) @ room["turn"].T.astype(np.float32)
        inside = np.flatnonzero(((p > room["lo"]) & (p < room["hi"])).all(1))
        if not len(inside):
            continue
        many = np.array(room["size"])
        i = ((p[inside] - room["lo"]) / (room["hi"] - room["lo"]) * many).astype(np.int64).clip(0, many - 1) + room["first"]
        if (i[:, 2] >= layers).any() or (i[:, 1] >= light.shape[1]).any() or (i[:, 0] >= light.shape[2]).any():
            continue
        got = 0
        for axis in range(3):
            k = n[inside, axis]
            z = i[:, 2] + layers * (axis + 3 * (k < 0))
            one = (k * k)[:, None] * light[z, i[:, 1], i[:, 0]]
            got = got + one
            if each is not None:
                each[inside, axis] = one
            if blocks is not None:
                blocks[inside, axis] = (z * (light.shape[1] // 4) + i[:, 1] // 4) * (light.shape[2] // 4) + i[:, 0] // 4
        out[inside] = got
    return out


def _part_at(own: map_lamps.Shares, i: int, count: int, blocks: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """[point, 3]: the light lamp number i has baked at points that take theirs from three blocks each, and [point] how much that is in all; `weight` [point, 3 blocks, colour] is the light from each."""
    table, s = np.zeros((count, 4), np.float32), slice(own.start[i], own.start[i + 1])
    table[own.blocks[s]] = np.column_stack([own.parts[s], own.alls[s]]) / np.float32(255)
    return sum(weight[:, axis] * table[blocks[:, axis], :3] for axis in range(3)), sum(weight[:, axis].sum(1) * table[blocks[:, axis], 3] for axis in range(3))


def _view(f: Path, lamps: list[dict[str, Any]], walls: tuple[np.ndarray, map_lamps.Shares, list[Any]], points: tuple[np.ndarray, list[Any], list[Any]]) -> None:
    """Writes view.npz. `walls`: the baked light of the blocks, the lamps' parts of it, and what the live ones add: (blocks, light) for each. `points`: the baked light there, what each lamp has baked, and what the live ones add."""
    def packed(old: np.ndarray, found: list[Any]) -> tuple[np.ndarray, ...]:
        start, who_, parts, alls = [0], [], [], []
        for got in found:
            if got is not None and len(got[0]):
                who, light = got[:2]
                p, q = (np.floor((a / np.maximum(b, 1e-12)).clip(0, 1) * 255 + 0.5).astype(np.uint8) for a, b in ((light, old[who]), (got[2] if len(got) > 2 else light.sum(1), old[who].sum(1))))
                m = p.max(1) >= 2
                who_.append(who[m].astype(np.uint32))
                parts.append(p[m])
                alls.append(q[m])
            start.append(sum(map(len, who_)))
        return np.array(start), np.concatenate(who_ or [np.zeros(0, np.uint32)]), np.concatenate(parts or [np.zeros((0, 3), np.uint8)]), np.concatenate(alls or [np.zeros(0, np.uint8)])

    def total(old: np.ndarray, live: list[Any]) -> np.ndarray:
        out = old.copy()
        for got in live:
            if got is not None:
                out[got[0]] += got[1]
        return out

    old, own, live = walls
    baked = [(own.blocks[s], own.parts[s] / np.float32(255) * old[own.blocks[s]], own.alls[s] / np.float32(255) * old[own.blocks[s]].sum(1)) for s in (slice(own.start[i], own.start[i + 1]) for i in range(len(lamps)))]
    a = packed(total(old, live), [x or y for x, y in zip(live, baked)])
    old2, baked2, live2 = points
    light = total(old2, live2)
    b = packed(light, [x or y for x, y in zip(live2, baked2)])
    with f.open("wb") as h:
        np.savez_compressed(h, ids=np.array([x["id"] for x in lamps]), live=np.array([x["live"] for x in lamps], bool), start=a[0], blocks=a[1], parts=a[2], alls=a[3], light=light.clip(0, 65000).astype(np.float16), start2=b[0], points=b[1], parts2=b[2], alls2=b[3])


def _corners(parts: list[dict[str, Any]]) -> Iterator[tuple[np.ndarray, ...]]:
    """The corners of the triangles, for `map_lamps.where`: pieces of at most 100,000, small ones together."""
    some: list[tuple[np.ndarray, ...]] = []
    for p in parts:
        for i in range(0, len(p["tri"]), 100_000):
            some.append(tuple(p[k][p["tri"][i:i + 100_000]] for k in ("v", "n", "at")))
            if sum(len(x[0]) for x in some) > 50_000:
                yield tuple(np.concatenate(x) for x in zip(*some))
                some.clear()
    if some:
        yield tuple(np.concatenate(x) for x in zip(*some))


def _start(ents: list[dict[str, str]]) -> dict[str, Any]:
    """Where the players begin."""
    e = next((e for e in ents if e["classname"] == "info_team_spawn"), {})
    return {"at": stage._nums(e, "origin", (0, 0, 0)), "turn": stage._nums(e, "angles", (0, 0, 0))[1]}


def _alone(game: Any, src: Path, to: Path, check: Callable[[], None]) -> tuple[Path, Path]:
    """(a copy of the map, a folder that names only the game's own files), both in `to`. The unpacker looks into the folder of the game that a map lies in, and there it finds the user's mods too:"""
    copy, own = to / "map" / src.name, to / "game"
    copy.parent.mkdir(parents=True)
    own.mkdir()
    with src.open("rb") as a, copy.open("wb") as b:
        while part := a.read(1 << 24):
            check()
            b.write(part)
    folder = Path(game.pak).parent
    where = "".join(f'\t\t\tGame "{p.as_posix()}"\n' for p in (folder, folder.parent / "core"))
    (own / "gameinfo.gi").write_text(f'"GameInfo"\n{{\n\tFileSystem\n\t{{\n\t\tSearchPaths\n\t\t{{\n{where}\t\t}}\n\t}}\n}}\n', encoding="utf-8")
    return copy, own


def _windows(game: Any, d: dict[str, Any], own: Path, to: Path) -> dict[int, tuple[bytes, float]]:
    """The light behind the windows, for the numbers of their materials. The map's own unpacking leaves out the pictures it takes."""
    found = {i: w for i, m in enumerate(d["materials"]) if (w := _lit_from_inside(m))}
    names = {x for w in found.values() for x in _inside_names(w)}
    paths = {k.rsplit("/", 1)[-1][:-2]: k for k in game.files if k.endswith(".vtex_c") and k.rsplit("/", 1)[-1][:-2] in names} if names else {}
    if not paths:
        return {}
    (to / "in").mkdir(parents=True)
    for n, k in paths.items():
        (to / "in" / f"{n}_c").write_bytes(game.read(k))
    game._cli("-i", str(to / "in"), "--recursive", "-o", f"{to}/", "-d", "--game", str(own), "-q")
    files = {n: f for n in paths if (f := to / f"{n[:-5]}.png").is_file()}
    return {i: got for i, w in found.items() if (got := _inside(w, files))}


def _write(game: Any, place: str, out: Path, log: Callable[[str], None], stop: Stop) -> None:
    m, name = PLACES[place][1], PLACES[place][0]
    check = lambda: map_light._check_stop(stop)  # noqa: E731
    pak = str(map_light._source(game, place))
    lamps = map_ents.read_lamps(map_light.read_file(game, place, map_light.ENTITIES))
    ents = stage._entities(game, place)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="raw_", ignore_cleanup_errors=True) as tmp:
        log(f"Unpacking the map of the {name}")
        copy, own_files = _alone(game, Path(pak), Path(tmp), check)
        told = game._cli("-i", str(copy), "-f", f"maps/{m}/world.vwrld_c", "-o", tmp + "/", "-d", "--game", str(own_files), "--gltf_export_format", "gltf", "--gltf_export_materials", "-q")
        copy.unlink(missing_ok=True)
        check()
        file = next(Path(tmp).rglob("world.gltf"), None)
        if file is None:
            raise _late(place, told.strip().splitlines()[-1] if told.strip() else "")
        lit = _layouts(game._cli("-i", pak, "-f", f"maps/{m}/worldnodes/", "-b", "CTRL", "--threads", "4"))
        no_shadow, far = _marks(_data(game._cli("-i", pak, "-f", f"maps/{m}/worldnodes/n0.vwnod_c", "-b", "DATA")))
        check()
        log("Sorting the pieces of the map")
        d = json.loads(file.read_text(encoding="utf-8"))
        parts = _parts(d, np.memmap(file.parent / d["buffers"][0]["uri"], np.uint8, "r"), lit)
        left: dict[str, int] = {}
        kept = []
        for p in parts:
            if why := _why_not(p, d["materials"][p["mat"]] if p["mat"] is not None else {}, far):
                left[why] = left.get(why, 0) + len(p["tri"])
            elif len(p["tri"]):
                kept.append(p)
        del parts
        if not any(p["at"] is not None for p in kept):
            raise _late(place, "no surface with baked light was found")
        volumes = _volumes(ents)
        heroes = map_light.light_of(map_light.read_file(game, place, HEROES), 4, stop).astype(np.float32)
        for p in kept:
            if p["at"] is None:
                p["light"] = _around(volumes, heroes, p["v"], p["n"])
        check()
        log("Writing the map with its pictures")
        (out / "scene.glb").write_bytes(_glb(kept, d, file.parent, check, _windows(game, d, own_files, Path(tmp) / "inside")))
        check()
    count = sum(len(p["tri"]) for p in kept)
    baked = [p for p in kept if p["at"] is not None]
    solid = [p for p in kept if p["name"] not in no_shadow and p["key"] not in no_shadow and d["materials"][p["mat"]].get("alphaMode") != "MASK"]
    things = map_lamps.Things(np.concatenate([p["v"][p["tri"]] for p in solid]))
    log("Reading the baked light")
    del solid
    at, facing, there = map_lamps.where(_corners(baked), check)
    loose = [p for some in (g for (_m, on), g in _groups(kept).items() if not on) for p in some]
    v2, n2 = (np.concatenate([p[k] for p in loose] or [np.zeros((0, 3), np.float32)]) for k in ("v", "n"))
    from2, weight = np.zeros((len(v2), 3), np.int64), np.zeros((len(v2), 3, 3), np.float32)
    light2 = _around(volumes, heroes, v2, n2, from2, weight)
    del kept, baked, loose
    light = map_light.light_of(map_light.read_file(game, place, WALLS), LIGHT // map_lamps.SIDE, stop)[0]
    if light.shape != (LIGHT, LIGHT, 3):
        raise _late(place, "the light picture has another size")
    check()
    n = LIGHT // map_lamps.SIDE
    old = np.empty((map_lamps.SIDE, map_lamps.SIDE, 3), np.float32)
    for i in range(0, LIGHT, 256):
        old[i // n:(i + 256) // n] = light[i:i + 256].astype(np.float32).reshape(256 // n, n, map_lamps.SIDE, n, 3).mean((1, 3))
    old = old.reshape(-1, 3)
    log("Adding the lamps that shine while playing")
    live, live2 = map_lamps.live(lamps, things, at, facing, there, check), map_lamps.live(lamps, things, v2, n2, None, check)
    for got in live:
        if got is not None:
            y, x = got[0] // map_lamps.SIDE * n, got[0] % map_lamps.SIDE * n
            for i in range(n * n):
                light[y + i // n, x + i % n] += got[1].astype(light.dtype)
    (out / "light.exr").write_bytes(stage.write_exr(light))
    del light
    check()
    walls = np.flatnonzero(there & (old.max(1) > 1e-5))
    at2, facing2 = map_lamps.probes(volumes, (heroes.shape[2], heroes.shape[1], heroes.shape[0]))
    old2 = heroes.reshape(len(heroes), heroes.shape[1] // 4, 4, heroes.shape[2] // 4, 4, 3).mean((2, 4)).reshape(-1, 3)
    del heroes
    rooms = np.flatnonzero(facing2.any(1) & (old2.max(1) > 1e-5))
    at, facing, old = np.concatenate([at[walls], at2[rooms]]), np.concatenate([facing[walls], facing2[rooms]]), np.concatenate([old[walls], old2[rooms]])
    count2 = len(old2)
    block_old = np.zeros((map_lamps.SIDE ** 2, 3), np.float32)
    block_old[walls] = old[:len(walls)]
    del at2, facing2, old2, there

    def done(i: int) -> None:
        if i % 10 == 0 or i == len(lamps):
            log(f"Finding out which lamp lights what: {i} of {len(lamps)}")

    both, fits = map_lamps.shares(lamps, things, at, facing, old, check, done, len(walls))
    got, own = both.split([walls, rooms])
    got.save(out / "shares.npz")
    own.save(out / "heroes.npz")
    baked2: list[Any] = []
    for i, lamp in enumerate(lamps):
        check()
        part, much = _part_at(own, i, count2, from2, weight) if lamp["baked"] and own.start[i + 1] > own.start[i] else (np.zeros((0, 3), np.float32), np.zeros(0, np.float32))
        who = np.flatnonzero(part.max(1, initial=0) > 0)
        baked2.append((who, part[who], much[who]))
    _view(out / "view.npz", lamps, (block_old, got, live), (light2, baked2, live2))
    for i, lamp in enumerate(lamps):
        lamp["blocks"] = int(got.start[i + 1] - got.start[i])
    sun = next((stage._sun(e) for e in ents if e["classname"] == "light_environment" and stage._on(e)), None)
    (out / "lamps.json").write_text(json.dumps({"lamps": lamps, "sun": sun, "kept": map_lamps.KEPT}, indent=1), encoding="utf-8")
    (out / "map.json").write_text(json.dumps({"v": V, "place": place, "name": name, "game": game.version(), "side": map_lamps.SIDE, "light": LIGHT, "triangles": count, "start": _start(ents), "left_out": left, "fits": fits,
                                              "sizes": {f: (out / f).stat().st_size for f in (*FILES, *OWN) if f != "map.json"}}, indent=1), encoding="utf-8")


def _whole(folder: Path) -> bool:
    """A finished folder with all its files, none of them cut off."""
    try:
        d = json.loads((folder / "map.json").read_text(encoding="utf-8"))
        return d["v"] == V and all((folder / f).stat().st_size == d["sizes"][f] for f in (*FILES, *OWN) if f != "map.json")
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _kept(game: Any, place: str, log: Callable[[str], None], stop: Stop) -> Path:
    """The finished folder for this version of the map."""
    map_light._map(place)
    try:
        st = map_light._source(game, place).stat()
    except OSError:
        raise _late(place) from None
    root = game.cache / "map_scene"
    out = root / f"{place}_{V}_{zlib.crc32(repr((st.st_size, st.st_mtime_ns)).encode()):08x}"
    while not _LOCK.acquire(timeout=0.2):
        map_light._check_stop(stop)
    try:
        if not _whole(out):
            root.mkdir(parents=True, exist_ok=True)
            for old in root.glob("new_*"):
                if time.time() - old.stat().st_mtime > 3600:
                    shutil.rmtree(old, ignore_errors=True)
            if (free := shutil.disk_usage(root).free) < NEEDED:
                raise _err(f"There is not enough room on the disk with the studio: {NEEDED / 1e9:.1f} GB are needed for a moment and {free / 1e9:.1f} GB are free. Make some room and try again.")
            tmp = Path(tempfile.mkdtemp(prefix="new_", dir=root))
            try:
                (tmp / "in").mkdir()
                _write(game, place, tmp / "in", log, stop)
                shutil.rmtree(out, ignore_errors=True)
                try:
                    os.replace(tmp / "in", out)
                except OSError:
                    if not _whole(out):
                        raise
                for old in root.glob(f"{place}_*"):
                    if old != out:
                        shutil.rmtree(old, ignore_errors=True)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    except (ValueError, KeyError, IndexError, TypeError, struct.error) as exc:
        raise _late(place, f"{type(exc).__name__}: {exc}") from None
    except OSError as exc:
        import modkit
        raise modkit.disk_full(exc) or _err(f"The map of the {PLACES[place][0]} could not be written.\n({exc})") from None
    finally:
        _LOCK.release()
    return out


def ready(game: Any, place: str) -> bool:
    """It is already made for this version of the map, so `make` only copies."""
    map_light._map(place)
    try:
        st = map_light._source(game, place).stat()
    except OSError:
        return False
    return _whole(game.cache / "map_scene" / f"{place}_{V}_{zlib.crc32(repr((st.st_size, st.st_mtime_ns)).encode()):08x}")


def shares(game: Any, place: str, log: Callable[[str], None] = print, stop: Stop = None) -> dict[str, map_lamps.Shares]:
    """For `map_light`: what each lamp has baked on "walls" and for "heroes"."""
    src = _kept(game, place, log, stop)
    try:
        return {"walls": map_lamps.Shares.load(src / "shares.npz"), "heroes": map_lamps.Shares.load(src / "heroes.npz")}
    except (OSError, ValueError, KeyError, zlib.error) as exc:
        shutil.rmtree(src, ignore_errors=True)
        raise _err(f"What the lamps of the {PLACES[place][0]} light could not be read, so it will be made again. Please try once more.\n({exc})") from None


def make(game: Any, place: str, folder: Path | str, log: Callable[[str], None] = print, stop: Stop = None) -> Path:
    """Writes the map of a place, "sandbox" or "hideout", into that folder and returns it. The first time takes a minute or two, later it is there at once."""
    src, out = _kept(game, place, log, stop), Path(folder)
    sizes = lambda d: {f: (d / f).stat().st_size for f in FILES if (d / f).is_file()}  # noqa: E731
    try:
        if sizes(out) == sizes(src) and (out / "map.json").read_bytes() == (src / "map.json").read_bytes():
            return out
        out.mkdir(parents=True, exist_ok=True)
        (out / "map.json").unlink(missing_ok=True)
        for f in FILES:
            map_light._check_stop(stop)
            part = out / f"{f}.{os.getpid()}.part"
            part.unlink(missing_ok=True)
            try:
                try:
                    os.link(src / f, part)
                except OSError:
                    shutil.copyfile(src / f, part)
                os.replace(part, out / f)
            finally:
                part.unlink(missing_ok=True)
    except OSError as exc:
        import modkit
        raise modkit.disk_full(exc) or _err(f"The map of the {PLACES[place][0]} could not be written for Blender.\n({exc})") from None
    return out
