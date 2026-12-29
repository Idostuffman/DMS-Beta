"""Reads models and pictures of older Source games (Team Fortress 2, Left 4 Dead 2, Source Filmmaker and others) that are installed on this PC."""

from __future__ import annotations

import io
import json
import re
import struct
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import numpy as np
from PIL import Image

import extract_abrams_skel
import modkit


def _err(text: str) -> Exception:
    return modkit.ModError(text)


class Content:
    """The files of one game: its VPKs and loose folders, the first one that has a file wins."""

    def __init__(self, roots: list[Path], sounds: bool = False) -> None:
        """`sounds`: the packs of sounds, which are kept apart, instead of the others."""
        self.sounds = sounds
        self.roots = [r for r in roots if r.is_dir()]
        self._packs: list[tuple[Path, int, dict[str, Any]]] | None = None
        self._lock = threading.Lock()

    @property
    def packs(self) -> list[tuple[Path, int, dict[str, Any]]]:
        with self._lock:
            if self._packs is None:
                self._packs = []
                for r in self.roots:
                    for v in sorted(r.glob("*_dir.vpk")):
                        if ("_sound_" in v.name) == self.sounds:
                            try:
                                self._packs.append((v, *extract_abrams_skel.read_vpk_index(v)))
                            except (OSError, RuntimeError, struct.error):
                                continue
            return self._packs

    def names(self) -> Iterator[str]:
        for _v, _o, idx in self.packs:
            yield from idx

    def read(self, rel: str) -> bytes | None:
        rel = re.sub(r"/+", "/", rel.replace("\\", "/")).lower().strip("/")
        for r in self.roots:
            if (p := r / rel).is_file():
                return p.read_bytes()
        for v, off, idx in self.packs:
            if e := idx.get(rel):
                archive, at, n, pre = e
                src = v if archive == 0x7FFF else v.with_name(re.sub(r"_dir\.vpk$", f"_{archive:03d}.vpk", v.name))
                with src.open("rb") as f:
                    f.seek(at + (off if archive == 0x7FFF else 0))
                    return pre + f.read(n)
        return None


_BLOCK = {13: (8, 1), 20: (8, 1), 14: (16, 2), 15: (16, 3)}
_PLAIN = {0: "RGBA", 1: "ABGR", 2: "RGB", 3: "BGR", 5: "L", 6: "LA", 11: "GBAR", 12: "BGRA", 16: "BGRX"}


def picture(vtf: bytes) -> Image.Image:
    """The first and largest picture of a VTF, as RGBA."""
    if vtf[:4] != b"VTF\0" or len(vtf) < 64:
        raise _err("This texture is damaged.")
    w, h = struct.unpack_from("<HH", vtf, 16)
    frames, fmt = max(1, struct.unpack_from("<H", vtf, 24)[0]), struct.unpack_from("<i", vtf, 52)[0]
    if fmt in _BLOCK:
        per, kind = _BLOCK[fmt]
        n = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * per
    elif fmt in _PLAIN:
        n = w * h * len(_PLAIN[fmt])
    else:
        raise _err(f"This texture has a format this editor can't read ({fmt}).")
    data = vtf[len(vtf) - n * frames:][:n]
    if len(data) < n or n * frames > len(vtf):
        raise _err("This texture is cut off.")
    if fmt in _BLOCK:
        return Image.frombytes("RGBA", (w, h), data, "bcn", kind)
    order = _PLAIN[fmt]
    a = np.frombuffer(data, np.uint8).reshape(h, w, len(order))
    if order[0] == "L":
        rgb, alpha = np.repeat(a[..., :1], 3, axis=2), a[..., 1:2] if len(order) > 1 else None
    else:
        rgb, alpha = a[..., [order.index(c) for c in "RGB"]], a[..., order.index("A"):][..., :1] if "A" in order else None
    return Image.fromarray(np.concatenate([rgb, alpha if alpha is not None else np.full((h, w, 1), 255, np.uint8)], axis=2), "RGBA")


def keyvalues(text: str) -> dict[str, Any]:
    """Valve's KeyValues, keys in lower case. A key that comes twice keeps its blocks merged."""
    tok = [m[1] if m[1] is not None else m[2] if m[2] else m[0] for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([^\s{}"]+)|[{}]', re.sub(r"(?m)(^|\s)//.*$", r"\1", text))]
    quoted = [m[0][0] == '"' for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([^\s{}"]+)|[{}]', re.sub(r"(?m)(^|\s)//.*$", r"\1", text))]
    i = 0

    def block(top: bool = False) -> dict[str, Any]:
        nonlocal i
        out: dict[str, Any] = {}
        while i < len(tok):
            if tok[i] == "}" and not quoted[i]:
                i += 1
                return out
            key = tok[i].lower()
            i += 1
            if i < len(tok) and tok[i].startswith("[$") and not quoted[i]:
                i += 1
            if i >= len(tok):
                break
            if tok[i] == "{" and not quoted[i]:
                i += 1
                v: Any = block()
                if isinstance(out.get(key), dict):
                    v = {**out[key], **v}
            else:
                v = tok[i]
                i += 1
            out[key] = v
        return out
    return block(True)


def material(c: Content, name: str, folders: list[str]) -> dict[str, Any]:
    """{"color", "normal": pictures, "alpha": "" | "MASK" | "BLEND", "both": both sides} of a model's material."""
    for f in [*folders, ""]:
        raw = c.read(f"materials/{f}/{name}.vmt")
        if raw is not None:
            break
    else:
        return {}
    for _depth in range(4):
        kv = keyvalues(raw.decode("utf-8", "replace"))
        shader = next(iter(kv), "")
        vals = kv.get(shader) if isinstance(kv.get(shader), dict) else {}
        if shader != "patch":
            break
        raw, more = c.read(str(vals.get("include", ""))) or b"", {**(vals.get("insert") or {}), **(vals.get("replace") or {})}
        if not raw:
            return {}
        kv = keyvalues(raw.decode("utf-8", "replace"))
        shader = next(iter(kv), "")
        if shader != "patch":
            vals = {**(kv.get(shader) or {}), **more}
            break
    out: dict[str, Any] = {"both": str(vals.get("$nocull", "0")) == "1", "alpha": "", "shine": str(vals.get("$phong", "0")) == "1"}

    def tex(key: str) -> Image.Image | None:
        rel = str(vals.get(key) or "")
        data = c.read(f"materials/{re.sub(r'[.]vtf$', '', rel, flags=re.I)}.vtf") if rel else None
        try:
            return picture(data) if data else None
        except modkit.ModError:
            return None
    im = tex("$basetexture")
    if im:
        a = im.getchannel("A")
        if str(vals.get("$alphatest", "0")) == "1":
            out["alpha"] = "MASK"
        elif str(vals.get("$translucent", "0")) == "1" and a.getextrema()[0] < 250:
            out["alpha"] = "BLEND"
        c2 = [float(x) for x in re.findall(r"[\d.]+", str(vals.get("$colortint_base") or vals.get("$color2") or ""))][:3]
        if len(c2) == 3 and max(c2) > 0:
            tint = np.array(c2) / (255 if "{" in str(vals.get("$colortint_base") or vals.get("$color2")) or max(c2) > 1 else 1)
            rgb = np.asarray(im.convert("RGB"), float)
            if str(vals.get("$blendtintbybasealpha", "0")) == "1":
                m = np.asarray(a, float)[..., None] / 255
                rgb = rgb * (1 - m + m * tint)
            else:
                rgb = rgb * tint
            im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
        im = im.convert("RGB") if not out["alpha"] else im
        out["color"] = im
    if (n := tex("$bumpmap")) is not None and n.size[0] > 8:
        x = np.asarray(n.convert("RGB")).copy()
        x[..., 1] = 255 - x[..., 1]
        out["normal"] = Image.fromarray(x)
    return out


@dataclass
class Mesh:
    material: str
    v: np.ndarray
    n: np.ndarray
    uv: np.ndarray
    tri: np.ndarray
    bones: np.ndarray
    weights: np.ndarray
    part: str = ""


@dataclass
class Model:
    name: str
    bones: list[str]
    parents: list[int]
    pose: np.ndarray
    folders: list[str]
    meshes: list[Mesh] = field(default_factory=list)

    def at(self, bone: int) -> np.ndarray:
        """Where a bone is, in the model's space."""
        m = self.pose[bone]
        return -m[:, :3].T @ m[:, 3]

    def under(self, name: str) -> set[int]:
        """The bone of this name and everything that hangs on it."""
        out = {i for i, b in enumerate(self.bones) if b.lower() == name.lower()}
        for i, p in enumerate(self.parents):
            if p in out:
                out.add(i)
        return out


def _text(d: bytes, at: int) -> str:
    return d[at:d.index(b"\0", at)].decode("utf-8", "replace")


def bones(d: bytes) -> tuple[list[str], list[int]]:
    n, at = struct.unpack_from("<ii", d, 156)
    return [_text(d, at + 216 * i + struct.unpack_from("<i", d, at + 216 * i)[0]) for i in range(n)], [struct.unpack_from("<i", d, at + 216 * i + 4)[0] for i in range(n)]


def model(c: Content, rel: str) -> Model:
    """A .mdl with its finest meshes."""
    stem = re.sub(r"\.mdl$", "", rel)
    d, vvd = c.read(rel), c.read(stem + ".vvd")
    vtx = next((x for e in (".dx90.vtx", ".vtx", ".dx80.vtx", ".sw.vtx") if (x := c.read(stem + e))), None)
    if not d or not vvd or not vtx:
        raise _err(f"{Path(rel).name} is not complete in the game's files.")
    try:
        return _model(d, vvd, vtx, rel)
    except (struct.error, IndexError, ValueError) as exc:
        raise _err(f"{Path(rel).name} has a form this editor can't read ({exc}).") from None


def _model(d: bytes, vvd: bytes, vtx: bytes, rel: str) -> Model:
    if d[:4] != b"IDST" or vvd[:4] != b"IDSV":
        raise ValueError("not a Source model")
    names, parents = bones(d)
    nb, bat = struct.unpack_from("<ii", d, 156)
    pose = np.stack([np.frombuffer(d, "<f4", 12, bat + 216 * i + 96).reshape(3, 4) for i in range(nb)]).astype(float)
    ntex, tat, ncd, cdat, nref, _nfam, skin, nbody, body = struct.unpack_from("<9i", d, 204)
    mats = [_text(d, tat + 64 * i + struct.unpack_from("<i", d, tat + 64 * i)[0]).replace("\\", "/").lower() for i in range(ntex)]
    folders = [_text(d, struct.unpack_from("<i", d, cdat + 4 * i)[0]).replace("\\", "/").strip("/").lower() for i in range(ncd)]
    refs = struct.unpack_from(f"<{nref}h", d, skin) if nref else ()

    nfix, fixat, vat, tanat = struct.unpack_from("<4i", vvd, 48)
    raw = np.frombuffer(vvd, np.uint8, (tanat - vat if tanat > vat else len(vvd) - vat) // 48 * 48, vat).reshape(-1, 48)
    if nfix:
        fix = np.frombuffer(vvd, "<i4", nfix * 3, fixat).reshape(-1, 3)
        raw = np.concatenate([raw[s:s + n] for _lod, s, n in fix])
    f = lambda a, b: np.ascontiguousarray(raw[:, a:b]).view("<f4").astype(float)  # noqa: E731
    w, v, n, uv = f(0, 12), f(16, 28), f(28, 40), f(40, 48)
    bi, cnt = raw[:, 12:15].astype(int), raw[:, 15]
    w = np.where(np.arange(3)[None] < cnt[:, None], w, 0)
    bi = np.where(np.arange(3)[None] < cnt[:, None], bi, 0)
    w /= np.maximum(w.sum(axis=1, keepdims=True), 1e-9)
    out = Model(rel, names, parents, pose, folders)
    xb = struct.unpack_from("<i", vtx, 32)[0]
    for b in range(nbody):
        part_at = body + 16 * b
        nmod, _base, mod_at = struct.unpack_from("<3i", d, part_at + 4)
        xbp = xb + 8 * b
        xm0 = xbp + struct.unpack_from("<i", vtx, xbp + 4)[0]
        if not nmod:
            continue
        k = 0
        mod = part_at + mod_at + 148 * k
        nmesh, mesh_at = struct.unpack_from("<2i", d, mod + 72)
        first = struct.unpack_from("<i", d, mod + 84)[0] // 48
        xm = xm0 + 8 * k
        lod = xm + struct.unpack_from("<i", vtx, xm + 4)[0]
        xmesh0 = lod + struct.unpack_from("<i", vtx, lod + 4)[0]
        for m in range(nmesh):
            at = mod + mesh_at + 116 * m
            mat, _mi, _nv, voff = struct.unpack_from("<4i", d, at)
            xmesh = xmesh0 + 9 * m
            ng, gat = struct.unpack_from("<2i", vtx, xmesh)
            tris = []
            for g in range(ng):
                tris.append(_group(vtx, xmesh + gat, g, ng, len(v)))
            tri = np.concatenate(tris) if tris else np.zeros(0, int)
            if not len(tri):
                continue
            tri = tri + first + voff
            used, back = np.unique(tri, return_inverse=True)
            if used[-1] >= len(v):
                raise ValueError("vertex numbers")
            name = mats[refs[mat]] if refs and mat < len(refs) and refs[mat] < len(mats) else mats[min(mat, len(mats) - 1)] if mats else ""
            out.meshes.append(Mesh(name, v[used], n[used], uv[used], back.reshape(-1, 3)[:, ::-1], bi[used], w[used], _text(d, part_at + struct.unpack_from("<i", d, part_at)[0]).lower()))
    if not out.meshes:
        raise ValueError("no meshes")
    return out


def _group(vtx: bytes, base: int, g: int, ng: int, limit: int) -> np.ndarray:
    for size in (25, 33):
        at = base + size * g
        try:
            nv, vo, ni, io_ = struct.unpack_from("<4i", vtx, at)
            if not (0 <= nv <= 65536 and 0 <= ni <= 3_000_000 and ni % 3 == 0 and vo >= 0 and io_ >= 0):
                continue
            idx = np.frombuffer(vtx, "<u2", ni, at + io_).astype(int)
            ids = np.ascontiguousarray(np.frombuffer(vtx, np.uint8, nv * 9, at + vo).reshape(-1, 9)[:, 4:6]).view("<u2")[:, 0].astype(int)
            if ni and (idx.max() >= nv or ids.max() >= limit):
                continue
            return ids[idx]
        except (struct.error, ValueError):
            continue
    raise ValueError("triangle lists")


def _quat(m: np.ndarray) -> list[float]:
    """x, y, z, w of a rotation, from the biggest of the four for exactness."""
    k = np.array([[m[0, 0] - m[1, 1] - m[2, 2], 0, 0, 0], [m[0, 1] + m[1, 0], m[1, 1] - m[0, 0] - m[2, 2], 0, 0], [m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], m[2, 2] - m[0, 0] - m[1, 1], 0],
                  [m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], m[0, 0] + m[1, 1] + m[2, 2]]])
    return [float(x) for x in np.linalg.eigh(k)[1][:, -1]]


def joints(m: Model, front: np.ndarray) -> list[dict[str, Any]]:
    """The skeleton for `glb`; `front` turns the model as its points were turned."""
    turn = front[[1, 2, 0]]
    world = []
    for p in m.pose:
        w = np.eye(4)
        w[:3, :3], w[:3, 3] = turn @ p[:, :3].T, turn @ (-p[:, :3].T @ p[:, 3]) * 0.0254
        world.append(w)
    return [{"name": n, "parent": p, "world": w} for n, p, w in zip(m.bones, m.parents, world)]


def glb(meshes: list[dict[str, Any]], extras: dict[str, Any] | None = None, skeleton: list[dict[str, Any]] | None = None) -> bytes:
    """A .glb from {"name", "v", "n", "uv", "tri", "color": picture or (r, g, b) linear, "normal", "alpha", "both", "metal", "rough", "glow"}."""
    name = str((extras or {}).get("name") or "") if skeleton else "accessory"
    blob, views, acc, images, textures, mats, prims = bytearray(), [], [], [], [], [], []

    def view(data: bytes, target: int | None = None) -> int:
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), **({"target": target} if target else {})})
        blob.extend(data)
        return len(views) - 1

    def array(a: np.ndarray, kind: str, comp: int, target: int) -> int:
        d: dict[str, Any] = {"bufferView": view(a.tobytes(), target), "componentType": comp, "count": len(a) if kind != "SCALAR" else a.size, "type": kind}
        if kind == "VEC3" and target == 34962:
            d.update(min=[float(x) for x in a.min(axis=0)], max=[float(x) for x in a.max(axis=0)])
        acc.append(d)
        return len(acc) - 1

    def image(im: Image.Image) -> int:
        b = io.BytesIO()
        im.save(b, "PNG")
        images.append({"bufferView": view(b.getvalue()), "mimeType": "image/png"})
        textures.append({"source": len(images) - 1})
        return len(textures) - 1

    for i, m in enumerate(meshes):
        pbr: dict[str, Any] = {"metallicFactor": float(m.get("metal", 0)), "roughnessFactor": float(m.get("rough", 0.8))}
        c = m.get("color")
        if isinstance(c, Image.Image):
            pbr["baseColorTexture"] = {"index": image(c)}
        else:
            pbr["baseColorFactor"] = [*(float(x) for x in (c or (0.6, 0.6, 0.6))), 1.0]
        mat: dict[str, Any] = {"name": re.sub(r"\W+", "_", Path(m.get("name") or f"part_{i}").name), "pbrMetallicRoughness": pbr, "doubleSided": bool(m.get("both"))}
        if m.get("alpha"):
            mat["alphaMode"] = m["alpha"]
        if isinstance(m.get("normal"), Image.Image):
            mat["normalTexture"] = {"index": image(m["normal"])}
        if m.get("glow"):
            mat["emissiveFactor"] = [float(x) for x in m["glow"]]
        mats.append(mat)
        turn = lambda a: np.stack([a[:, 1], a[:, 2], a[:, 0]], axis=1).astype("<f4")  # noqa: E731
        held = {}
        if skeleton:
            four = lambda a, t: np.pad(np.asarray(a), ((0, 0), (0, 1))).astype(t)  # noqa: E731
            held = {"JOINTS_0": array(four(m["bones"], "<u2"), "VEC4", 5123, 34962), "WEIGHTS_0": array(four(m["weights"], "<f4"), "VEC4", 5126, 34962)}
        prims.append({"attributes": {**held, "POSITION": array(turn(m["v"]) * np.float32(0.0254), "VEC3", 5126, 34962), "NORMAL": array(turn(m["n"]), "VEC3", 5126, 34962),
                                     "TEXCOORD_0": array(np.asarray(m["uv"], "<f4"), "VEC2", 5126, 34962)},
                      "indices": array(np.asarray(m["tri"], "<u4").reshape(-1), "SCALAR", 5125, 34963), "material": i})
    g = {"asset": {"version": "2.0", "generator": "Deadlock Modding Studio"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": name}],
         "meshes": [{"primitives": prims, "name": name}], "materials": mats, "accessors": acc, "bufferViews": views, **({"extras": extras} if extras else {})}
    if images:
        g.update(images=images, textures=textures)
    if skeleton:
        for i, b in enumerate(skeleton):
            local = np.linalg.inv(skeleton[b["parent"]]["world"]) @ b["world"] if b["parent"] >= 0 else b["world"]
            g["nodes"].append({"name": b["name"], "translation": local[:3, 3].tolist(), "rotation": _quat(local[:3, :3])})
            up = g["nodes"][b["parent"] + 1] if b["parent"] >= 0 else None
            up.setdefault("children", []).append(i + 1) if up else g["scenes"][0]["nodes"].append(i + 1)
        back = np.stack([np.linalg.inv(b["world"]).T for b in skeleton]).astype("<f4")
        acc.append({"bufferView": view(back.tobytes()), "componentType": 5126, "count": len(back), "type": "MAT4"})
        g["skins"] = [{"joints": list(range(1, len(skeleton) + 1)), "inverseBindMatrices": len(acc) - 1}]
        g["nodes"][0]["skin"] = 0
    while len(blob) % 4:
        blob.append(0)
    g["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(g).encode()
    js += b" " * (-len(js) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(blob)) + struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob)
