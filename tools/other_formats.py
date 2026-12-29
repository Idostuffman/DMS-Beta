"""Heroes and animations for programs other than Blender: out as FBX, GLB or SMD, and back again."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import tempfile
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

import cloth_fix
from tools import anim_core, blender_link

FPS = blender_link.FPS
Clips = list[tuple[str, Callable[[], Any]]]
qmul, qconj, qrot, qnorm = anim_core.qmul, anim_core.qconj, anim_core.qrot, anim_core.qnorm


def _err(text: str) -> Exception:
    return blender_link._err(text)


def _bodies(asset: Any, motion: Any, held: dict[int, int]) -> np.ndarray:
    """World matrices (frames, bones) in the game's inches at 30 pictures per second. Cloth that the game moves itself follows the body."""
    skel, rig = asset.skeleton, asset.skeleton.rig
    pos, rot = blender_link.at_rate(motion.pos, motion.rot, motion.fps)
    wp, wq = rig.fk(pos, rot)
    has_collider = getattr(skel, "_cloth_collider", None) is not None
    still_cloth = []
    if skel._cloth is not None:
        cloth = skel._cloth[0]
        still_cloth = [i for i in cloth if np.abs(pos[:, i] - rig.pos[i]).max() < 1e-3 and anim_core.qangle(rot[:, i], rig.rot[i]).max() < 0.1]
    if has_collider or still_cloth:
        if skel._cloth is not None and not still_cloth:
            cloth = skel._cloth[0]
            saved_p, saved_q = wp[:, cloth].copy(), wq[:, cloth].copy()
            wp, wq = cloth_fix.solve_frames(asset, wp, wq, fps=float(FPS))
            wp[:, cloth], wq[:, cloth] = saved_p, saved_q
        else:
            wp, wq = cloth_fix.solve_frames(asset, wp, wq, fps=float(FPS))
    return blender_link._mats(wp, wq)


def _parents(rig: Any, held: dict[int, int]) -> np.ndarray:
    """What each bone hangs from in the file: a gun hangs from the hand that holds it, so it goes along when the hand is moved."""
    p = np.array(rig.parent, int)
    for i, h in held.items():
        p[i] = h
    return p


def _local(w: np.ndarray, parent: np.ndarray, base: np.ndarray | None = None) -> np.ndarray:
    """(..., bones, 4, 4) world -> as seen from the parent. `base`: what the topmost ones stand on."""
    out = np.linalg.inv(np.eye(4) if base is None else base) @ w
    kids = parent >= 0
    out[..., kids, :, :] = np.linalg.inv(w[..., parent[kids], :, :]) @ w[..., kids, :, :]
    return out


def _stopped(stop: threading.Event | None) -> None:
    if stop is not None and stop.is_set():
        raise blender_link.Stopped("Stopped.")


def _names(clips: Clips) -> list[str]:
    out: list[str] = []
    for n, _m in clips:
        n, base, k = n[:58], n[:55], 2
        while n.lower() in {x.lower() for x in out}:
            n, k = f"{base} {k}", k + 1
        out.append(n)
    return out


def _open(glb: Path) -> tuple[dict[str, Any], bytearray]:
    raw = glb.read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    return json.loads(raw[20:20 + n]), bytearray(raw[28 + n:28 + n + struct.unpack_from("<I", raw, 20 + n)[0]]) if len(raw) > 28 + n else bytearray()


def _save(g: dict[str, Any], blob: bytearray, out: Path) -> None:
    blob += b"\0" * (-len(blob) % 4)
    g["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(blob)) + struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def _view(g: dict[str, Any], blob: bytearray, data: bytes, target: int = 0) -> int:
    blob += b"\0" * (-len(blob) % 4)
    g.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), **({"target": target} if target else {})})
    blob += data
    return len(g["bufferViews"]) - 1


def _array(g: dict[str, Any], blob: bytearray, a: np.ndarray, kind: str, comp: int = 5126, target: int = 0, span: bool = False) -> int:
    d: dict[str, Any] = {"bufferView": _view(g, blob, a.tobytes(), target), "componentType": comp, "count": len(a), "type": kind}
    if span:
        d.update(min=np.atleast_1d(a.min(0)).tolist(), max=np.atleast_1d(a.max(0)).tolist())
    g.setdefault("accessors", []).append(d)
    return len(g["accessors"]) - 1


def _mat_to_quat_xyzw(m: np.ndarray) -> list[float]:
    t = float(m[0, 0] + m[1, 1] + m[2, 2])
    if t > 0:
        s = 0.5 / max(1e-12, (t + 1.0) ** 0.5)
        return [float((m[2, 1] - m[1, 2]) * s), float((m[0, 2] - m[2, 0]) * s), float((m[1, 0] - m[0, 1]) * s), float(0.25 / s)]
    if m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * max(1e-12, (1.0 + m[0, 0] - m[1, 1] - m[2, 2]) ** 0.5)
        return [float(0.25 * s), float((m[0, 1] + m[1, 0]) / s), float((m[0, 2] + m[2, 0]) / s), float((m[2, 1] - m[1, 2]) / s)]
    if m[1, 1] > m[2, 2]:
        s = 2.0 * max(1e-12, (1.0 + m[1, 1] - m[0, 0] - m[2, 2]) ** 0.5)
        return [float((m[0, 1] + m[1, 0]) / s), float(0.25 * s), float((m[1, 2] + m[2, 1]) / s), float((m[0, 2] - m[2, 0]) / s)]
    s = 2.0 * max(1e-12, (1.0 + m[2, 2] - m[0, 0] - m[1, 1]) ** 0.5)
    return [float((m[0, 2] + m[2, 0]) / s), float((m[1, 2] + m[2, 1]) / s), float(0.25 * s), float((m[1, 0] - m[0, 1]) / s)]


def export_asset_glb(asset: Any, out: Path) -> None:
    """Write a LoadedAsset (Source 2 Z-up inches) as a self-contained binary glTF 2.0 (.glb) in Y-up meters."""
    from app.universal_glb import M_GLTF_TO_S2, R_GLTF_TO_S2

    inv_s2 = np.linalg.inv(M_GLTF_TO_S2)
    r_s2g = R_GLTF_TO_S2.T.astype(np.float32)
    bones = asset.skeleton.bones
    n_bones = len(bones)
    jw = np.einsum("ij,njk->nik", inv_s2, asset.skeleton.rest_w_mat.astype(np.float64)) if n_bones else np.zeros((0, 4, 4))
    nodes: list[dict[str, Any]] = []
    kids: dict[int, list[int]] = {}
    for i, b in enumerate(bones):
        kids.setdefault(b.parent, []).append(i)
    for i, b in enumerate(bones):
        loc = (np.linalg.inv(jw[b.parent]) @ jw[i]) if b.parent >= 0 else jw[i]
        nd: dict[str, Any] = {"name": b.name, "translation": [float(x) for x in loc[:3, 3]], "rotation": _mat_to_quat_xyzw(loc[:3, :3])}
        if kids.get(i):
            nd["children"] = kids[i]
        nodes.append(nd)

    blob = bytearray()
    g: dict[str, Any] = {"asset": {"version": "2.0", "generator": "Deadlock Modding Studio"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": nodes, "meshes": [], "materials": []}
    if n_bones:
        ibm = np.linalg.inv(jw).transpose(0, 2, 1).astype(np.float32)
        g["skins"] = [{"joints": list(range(n_bones)), "inverseBindMatrices": _array(g, blob, ibm, "MAT4")}]
        g["scenes"][0]["nodes"].extend(kids.get(-1, []))

    tex_cache: dict[tuple[str, int, int, bytes | None, tuple[float, ...], str, float, bool], int] = {}
    by_mesh: dict[str, list[Any]] = {}
    for p in asset.primitives:
        if p.shown:
            by_mesh.setdefault(p.mesh_name or "mesh", []).append(p)

    for mname, prims in by_mesh.items():
        g_prims = []
        for p in prims:
            v = (np.asarray(p.v_rest, np.float32) * 0.0254) @ r_s2g.T
            n = np.asarray(p.n_rest, np.float32) @ r_s2g.T
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            uv = np.asarray(p.uvs, np.float32) if p.uvs is not None else np.zeros((len(v), 2), np.float32)
            idx = np.asarray(p.indices, np.uint32).reshape(-1)
            attrs: dict[str, int] = {
                "POSITION": _array(g, blob, np.ascontiguousarray(v, np.float32), "VEC3", 5126, 34962, True),
                "NORMAL": _array(g, blob, np.ascontiguousarray(n, np.float32), "VEC3", 5126, 34962),
                "TEXCOORD_0": _array(g, blob, np.ascontiguousarray(uv, np.float32), "VEC2", 5126, 34962),
            }
            if n_bones and len(p.joint_indices):
                ji = np.asarray(p.joint_indices, np.uint16)
                jw_ = np.asarray(p.joint_weights, np.float32)
                k = ji.shape[1]
                if k < 4:
                    ji = np.pad(ji, ((0, 0), (0, 4 - k)))
                    jw_ = np.pad(jw_, ((0, 0), (0, 4 - k)))
                elif 4 < k < 8:
                    ji = np.pad(ji, ((0, 0), (0, 8 - k)))
                    jw_ = np.pad(jw_, ((0, 0), (0, 8 - k)))
                jw_ = jw_ / np.maximum(jw_.sum(1, keepdims=True), 1e-9)
                attrs["JOINTS_0"] = _array(g, blob, np.ascontiguousarray(ji[:, :4], np.uint16), "VEC4", 5123, 34962)
                attrs["WEIGHTS_0"] = _array(g, blob, np.ascontiguousarray(jw_[:, :4], np.float32), "VEC4", 5126, 34962)
                if ji.shape[1] > 4:
                    attrs["JOINTS_1"] = _array(g, blob, np.ascontiguousarray(ji[:, 4:8], np.uint16), "VEC4", 5123, 34962)
                    attrs["WEIGHTS_1"] = _array(g, blob, np.ascontiguousarray(jw_[:, 4:8], np.float32), "VEC4", 5126, 34962)
            raw_tex = bytes(p.texture_rgba[2]) if p.texture_rgba is not None else None
            tw, th = (p.texture_rgba[0], p.texture_rgba[1]) if p.texture_rgba is not None else (0, 0)
            mkey = (p.material_name, tw, th, raw_tex, tuple(p.base_color), p.alpha_mode, float(p.cutoff), bool(p.both_sides))
            if mkey not in tex_cache:
                mat: dict[str, Any] = {
                    "name": p.material_name or "material",
                    "pbrMetallicRoughness": {"baseColorFactor": [float(c) for c in p.base_color], "metallicFactor": 0.0, "roughnessFactor": 0.8},
                    "alphaMode": p.alpha_mode if p.alpha_mode in ("OPAQUE", "MASK", "BLEND") else "OPAQUE",
                    "doubleSided": bool(p.both_sides),
                }
                if mat["alphaMode"] == "MASK":
                    mat["alphaCutoff"] = float(p.cutoff)
                if p.blend == "blend" and p.opacity < 0.5:
                    mat["alphaMode"] = "BLEND"
                    mat["pbrMetallicRoughness"]["baseColorFactor"][3] = min(float(mat["pbrMetallicRoughness"]["baseColorFactor"][3]), 0.18)
                    mat["pbrMetallicRoughness"]["roughnessFactor"] = min(float(mat["pbrMetallicRoughness"]["roughnessFactor"]), 0.08)
                if raw_tex is not None:
                    buf = io.BytesIO()
                    Image.frombytes("RGBA", (tw, th), raw_tex).save(buf, "PNG", compress_level=3)
                    g.setdefault("images", []).append({"bufferView": _view(g, blob, buf.getvalue()), "mimeType": "image/png", "name": p.material_name})
                    g.setdefault("textures", []).append({"source": len(g["images"]) - 1})
                    mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": len(g["textures"]) - 1}
                    if p.material_name.split(".")[0].lower() == "dynamo_void":
                        mat["emissiveTexture"] = {"index": len(g["textures"]) - 1}
                        mat["emissiveFactor"] = [1.0, 1.0, 1.0]
                tex_cache[mkey] = len(g["materials"])
                g["materials"].append(mat)
            g_prims.append({"attributes": attrs, "indices": _array(g, blob, idx, "SCALAR", 5125, 34963), "material": tex_cache[mkey]})
        mi = len(g["meshes"])
        g["meshes"].append({"name": mname, "primitives": g_prims})
        ni = len(nodes)
        nodes.append({"name": mname, "mesh": mi, **({"skin": 0} if n_bones else {})})
        g["scenes"][0]["nodes"].append(ni)
    _save(g, blob, out)


def times(im: Image.Image, color: Any) -> Image.Image:
    """The picture in the game's tint, as the studio's own view draws it."""
    c = [min(1.0, max(0.0, float(x))) for x in color[:3]]
    if min(c) > 0.999:
        return im
    a = np.asarray(im.convert("RGBA")).astype(np.float32)
    a[..., :3] *= c
    return Image.fromarray((a + 0.5).astype(np.uint8))


def _pieces(prims: list[Any], picture: dict[str, Image.Image | None]) -> tuple[list[Any], dict[str, tuple[Any, Image.Image, bool]]]:
    """The game stores the colours of some parts in their points, which other programs often don't show: here they go into pictures."""
    out: list[Any] = [None] * len(prims)
    made: dict[str, tuple[Any, Image.Image, bool]] = {}
    for name in dict.fromkeys(p.material_name for p in prims if p.vcolors is not None):
        at = [i for i, p in enumerate(prims) if p.material_name == name]
        group = [prims[i] for i in at]

        clear = group[0].blend in ("blend", "add")
        called = lambda n: (name if n == 1 else f"{name}_color{n}") if clear else f"{name}_painted{n if n > 1 else ''}"  # noqa: E731, B023
        tris = [p.indices.reshape(-1, 3).astype(np.int64) for p in group]
        color = np.concatenate([p.vcolors[t][..., :3].mean(1) if p.vcolors is not None else np.tile(np.array(p.base_color[:3]) * 255.0, (len(t), 1)) for p, t in zip(group, tris)])
        whose = np.repeat(np.arange(len(group)), [len(t) for t in tris])
        im = (picture.get(name) or Image.new("RGBA", (4, 4), (255, 255, 255, 255))).convert("RGBA")
        for i in at:
            out[i] = []
        if not len(color):
            continue
        if max(b - a for a, b in im.getextrema()) <= 3:
            for bits in (8, 6, 5, 4):
                cells, face = np.unique(np.round(color / 255 * (2 ** bits - 1)), axis=0, return_inverse=True)
                if len(cells) <= 4096:
                    break
            face = face.reshape(-1)
            side = 2 ** int(np.ceil(np.log2(len(cells)) / 2))
            own = np.asarray(im)[0, 0]
            a = np.zeros((side * side, 4), np.uint8)
            a[:, 3] = own[3]
            a[:len(cells), :3] = np.round(cells / (2 ** bits - 1) * own[:3])
            made[called(1)] = (group[0], Image.fromarray(a.reshape(side, side, 4).repeat(8, 0).repeat(8, 1)), True)
            for k, (i, t) in enumerate(zip(at, tris)):
                pair, new = np.unique(t * len(cells) + face[whose == k][:, None], return_inverse=True)
                c = pair % len(cells)
                out[i].append((called(1), pair // len(cells), np.stack([(c % side + 0.5) / side, (c // side + 0.5) / side], 1).astype(np.float32), new.reshape(-1).astype(np.uint32)))
            continue
        few = np.unique(np.round(color), axis=0)
        mid = few[np.linspace(0, len(few) - 1, min(8, len(few))).astype(int)]
        for _ in range(12):
            near = ((color[:, None] - mid[None]) ** 2).sum(2).argmin(1)
            mid = np.array([color[near == i].mean(0) if (near == i).any() else m for i, m in enumerate(mid)])
        near = ((color[:, None] - mid[None]) ** 2).sum(2).argmin(1)
        for n, c in enumerate(np.unique(near), 1):
            made[called(n)] = (group[0], times(im, mid[c] / 255), False)
            for k, (i, t) in enumerate(zip(at, tris)):
                if (mine := near[whose == k] == c).any():
                    out[i].append((called(n), None, None, t[mine].reshape(-1).astype(np.uint32)))
    return out, made


def painted(prims: list[Any], picture: dict[str, Image.Image | None]) -> tuple[list[Any], dict[str, tuple[Any, Image.Image, bool]]]:
    """All primitives, those with colours in their points on pictures; and the new materials as in `_pieces`."""
    out = []
    plan, made = _pieces(prims, picture)
    for p, pieces in zip(prims, plan):
        if pieces is None:
            out.append(p)
        for name, v, uv, tri in pieces or []:
            q = replace(p, material_name=name, vcolors=None, indices=tri)
            out.append(q if v is None else replace(q, v_rest=p.v_rest[v], n_rest=p.n_rest[v], joint_indices=p.joint_indices[v], joint_weights=p.joint_weights[v], uvs=uv))
    return out, made


def _rows(g: dict[str, Any], blob: bytearray, i: int, v: np.ndarray) -> int:
    """These rows of a list in the file, as a new list."""
    acc = g["accessors"][i]
    view = g["bufferViews"][acc["bufferView"]]
    size = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[acc["componentType"]] * {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    step, start = view.get("byteStride") or size, view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    raw = np.frombuffer(bytes(blob[start:start + step * (acc["count"] - 1) + size]).ljust(step * acc["count"], b"\0"), np.uint8).reshape(-1, step)[v, :size]
    wide = -(-size // 4) * 4
    raw = np.pad(raw, ((0, 0), (0, wide - size)))
    new = {k: acc[k] for k in ("componentType", "type", "normalized", "min", "max") if k in acc}
    g["accessors"].append({**new, "bufferView": _view(g, blob, raw.tobytes(), 34962), "count": len(v)})
    if wide != size:
        g["bufferViews"][-1]["byteStride"] = wide
    return len(g["accessors"]) - 1


def color(g: dict[str, Any], blob: bytearray, asset: Any, split: bool = True) -> None:
    """Puts the game's tints, and the colours in its points, into the pictures of an open GLB."""
    from app.universal_glb import _read_accessor
    looks: dict[str, Any] = {}
    for p in asset.primitives:
        if p.shown and (p.material_name not in looks or p.vcolors is not None):
            looks[p.material_name] = p
    mats = g.get("materials", [])

    def image(m: dict[str, Any]) -> Image.Image | None:
        tex = (m.get("pbrMetallicRoughness") or {}).get("baseColorTexture")
        img = g["images"][g["textures"][tex["index"]]["source"]] if tex else {}
        if "bufferView" not in img:
            return None
        v = g["bufferViews"][img["bufferView"]]
        start = v.get("byteOffset", 0)
        return Image.open(io.BytesIO(bytes(blob[start:start + v["byteLength"]]))).convert("RGBA")

    def wear(m: dict[str, Any], im: Image.Image, name: str, hard: bool = False) -> None:
        buf = io.BytesIO()
        im.save(buf, "PNG", compress_level=3)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        g.setdefault("images", []).append({"bufferView": _view(g, blob, buf.getvalue()), "mimeType": "image/png", "name": name})
        tex = {"source": len(g["images"]) - 1}
        if hard:
            g.setdefault("samplers", []).append({"magFilter": 9728, "minFilter": 9728})
            tex["sampler"] = len(g["samplers"]) - 1
        g.setdefault("textures", []).append(tex)
        pbr["baseColorTexture"] = {**({} if hard else pbr.get("baseColorTexture", {})), "index": len(g["textures"]) - 1}
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, (pbr.get("baseColorFactor") or [1.0] * 4)[3]]

    for m in mats:
        p = looks.get(m.get("name", ""))
        if p is not None and p.vcolors is None and min(p.base_color[:3]) < 0.999 and (im := image(m)):
            wear(m, times(im, p.base_color), f"{m['name']}_color")
    paint = {i for i, m in enumerate(mats) if (p := looks.get(m.get("name", ""))) is not None and p.vcolors is not None}
    prims = [pr for mesh in g.get("meshes", []) for pr in mesh["primitives"] if pr.get("material") in paint and pr.get("mode", 4) == 4 and "indices" in pr]
    if not prims:
        return
    stand = []
    for pr in prims:
        p = looks[mats[pr["material"]]["name"]]
        c = None
        if "COLOR_0" in pr["attributes"]:
            c = np.clip(np.asarray(_read_accessor(g, blob, pr["attributes"]["COLOR_0"]), np.float32)[:, :3] * np.array(p.base_color[:3], np.float32) * 255 + 0.5, 0, 255).astype(np.uint8)
        stand.append(replace(p, vcolors=c, indices=np.asarray(_read_accessor(g, blob, pr["indices"])).reshape(-1).astype(np.uint32)))
    if not split:
        done = {}
        for pr, p in zip(prims, stand):
            if p.vcolors is not None:
                i = pr["attributes"]["COLOR_0"]
                key = (i, pr["material"])
                if key not in done:
                    c = np.ones((len(p.vcolors), 4), "<f4")
                    c[:, :3] = (p.vcolors / 255.0) ** 2.2
                    done[key] = _array(g, blob, c, "VEC4", target=34962)
                pr["attributes"]["COLOR_0"] = done[key]
        for i in paint:
            if "pbrMetallicRoughness" in mats[i]:
                mats[i]["pbrMetallicRoughness"].pop("baseColorFactor", None)
        return
    plan, made = _pieces(stand, {mats[i]["name"]: image(mats[i]) for i in paint})
    at = {}
    for name, (p, im, palette) in made.items():
        first = next(m for m in mats if m.get("name") == p.material_name)
        m = json.loads(json.dumps({**first, "name": name}))
        if palette:
            for k in ("normalTexture", "occlusionTexture", "emissiveTexture"):
                m.pop(k, None)
            m.pop("emissiveFactor", None)
            (m.get("extensions") or {}).pop("KHR_materials_emissive_strength", None)
            m["pbrMetallicRoughness"].pop("metallicRoughnessTexture", None)
            m["pbrMetallicRoughness"].update(metallicFactor=0, roughnessFactor=0.8)
        wear(m, im.convert("RGB") if p.blend == "opaque" else im, name, palette)
        at[name] = m
    where = {}
    for name, m in at.items():
        k = next((i for i in paint if mats[i]["name"] == name), None)
        if k is None:
            k = len(mats)
            mats.append(m)
        else:
            mats[k] = m
        where[name] = k
    new = {}
    for pr, pieces in zip(prims, plan):
        got = []
        for name, v, uv, tri in pieces:
            q = {**pr, "material": where[name], "indices": _array(g, blob, tri.astype("<u4"), "SCALAR", 5125, 34963), "attributes": {k: i for k, i in pr["attributes"].items() if not k.startswith("COLOR_")}}
            if v is not None:
                q["attributes"] = {k: _rows(g, blob, i, v) for k, i in q["attributes"].items() if not k.startswith("TEXCOORD_")}
                q["attributes"]["TEXCOORD_0"] = _array(g, blob, uv.astype("<f4"), "VEC2", target=34962)
                q.pop("targets", None)
            got.append(q)
        new[id(pr)] = got
    for mesh in g["meshes"]:
        mesh["primitives"] = [q for pr in mesh["primitives"] for q in new.get(id(pr), [pr])]


def recolor(file: Path, asset: Any) -> None:
    """A hero's GLB with the right colours, for Blender: every part keeps its material."""
    g, blob = _open(file)
    color(g, blob, asset, split=False)
    _save(g, blob, file)


def tint(pictures: dict[str, Path], asset: Any) -> None:
    """The same for picture files of its materials."""
    for name, c in {p.material_name: p.base_color for p in asset.primitives if p.vcolors is None and min(p.base_color[:3]) < 0.999}.items():
        if f := pictures.get(name) or pictures.get(name.lower()):
            times(Image.open(f), c).save(f)


def _inches() -> np.ndarray:
    """The game's inches with z up -> metres with y up, as a GLB has them."""
    from app.universal_glb import M_GLTF_TO_S2
    return np.linalg.inv(M_GLTF_TO_S2)


def glb(src: Path, out: Path, asset: Any, clips: Clips, pictures: dict[str, Path] | None = None, idle: Any = None,
        step: Callable[[str], None] = lambda _t: None, stop: threading.Event | None = None) -> None:
    """`src`: the hero as the game's files give it, everything inside. `idle`: how the hero stands, which shows the hand that holds the gun."""
    g, blob = _open(src)
    rig = asset.skeleton.rig
    nodes = g["nodes"]
    hidden = {p.mesh_name for p in asset.primitives if not p.shown} - {p.mesh_name for p in asset.primitives if p.shown}
    drop = {i for i, n in enumerate(nodes) if "mesh" in n and hidden & {n.get("name", ""), g["meshes"][n["mesh"]].get("name", "")}}
    for i in drop:
        nodes[i].pop("mesh"), nodes[i].pop("skin", None)
    for s in g.get("scenes", []):
        s["nodes"] = [i for i in s["nodes"] if i not in drop or nodes[i].get("children")]
    glass_mats = {p.material_name for p in asset.primitives if p.blend == "blend" and p.opacity < 0.5}
    for m in g.get("materials", []):
        mname = m.get("name", "")
        pbr = m.setdefault("pbrMetallicRoughness", {})
        if f := (pictures or {}).get(mname):
            g.setdefault("images", []).append({"bufferView": _view(g, blob, f.read_bytes()), "mimeType": "image/png", "name": f.stem})
            g.setdefault("textures", []).append({"source": len(g["images"]) - 1})
            pbr["baseColorTexture"] = {**pbr.get("baseColorTexture", {}), "index": len(g["textures"]) - 1}
            if mname.split(".")[0].lower() == "dynamo_void":
                m["emissiveTexture"] = {"index": len(g["textures"]) - 1}
                m["emissiveFactor"] = [1.0, 1.0, 1.0]
        if mname in glass_mats:
            m["alphaMode"] = "BLEND"
            bcf = list(pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]))
            bcf[3] = min(float(bcf[3]), 0.18)
            pbr["baseColorFactor"] = bcf
            pbr["roughnessFactor"] = min(float(pbr.get("roughnessFactor", 1.0)), 0.08)
    color(g, blob, asset)
    at = {n.get("name", "").lower(): i for i, n in enumerate(nodes) if "mesh" not in n}
    node = [at.get(n.lower(), -1) for n in rig.names]
    if clips and rig.n > 1:
        held = blender_link.in_hands(rig, idle)
        got = []
        for k, (_n, motion) in enumerate(clips):
            _stopped(stop)
            step(f"reading {k + 1} {len(clips)}")
            m = motion()
            held = held or blender_link.in_hands(rig, m)
            got.append(_bodies(asset, m, held))
        up = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        for i, h in held.items():
            if node[i] >= 0 and node[h] >= 0:
                if node[i] in up:
                    kids = nodes[up[node[i]]]["children"]
                    kids.remove(node[i])
                    if not kids:
                        del nodes[up[node[i]]]["children"]
                nodes[node[h]].setdefault("children", []).append(node[i])
        parent = _parents(rig, held)
        C = _inches()
        rest = C @ blender_link._mats(rig.rest_wp, rig.rest_wq)
        size = np.linalg.norm(C[:3, 0])
        rest[..., :3, :3] /= size
        base = np.eye(4)
        lies = idle if idle is not None else None
        first = blender_link._mats(*rig.fk(lies.pos[:1], lies.rot[:1])) if lies is not None else got[0][:1]
        spin = np.eye(4)
        spin[:3, :3] = C[:3, :3] / size
        turn = _turns(rig, nodes, node, up, rest)

        def seen(w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            f = w.copy()
            f[..., :3, 3] = w[..., :3, 3] @ C[:3, :3].T + C[:3, 3]
            f[..., :3, :3] = spin[:3, :3] @ w[..., :3, :3] @ turn
            loc = _local(f, parent, base)
            return loc[..., :3, 3].astype("<f4"), qnorm(blender_link._to_q(blender_link._rigid(loc[..., :3, :3]))).astype("<f4")

        lp, lq = seen(first)
        inside = [k for k in range(rig.n) if any(anim_core.under(rig, k, i) for i in held)]
        for k in inside:
            if node[k] >= 0:
                nodes[node[k]].pop("matrix", None)
                nodes[node[k]].update(translation=lp[0, k].tolist(), rotation=lq[0, k].tolist())
        g["animations"] = []
        for k, (name, w) in enumerate(zip(_names(clips), got)):
            _stopped(stop)
            step(f"{k + 1} {len(clips)}")
            p, q = seen(w)
            for f in range(1, len(q)):
                q[f] *= np.where((q[f] * q[f - 1]).sum(-1, keepdims=True) < 0, -1, 1).astype("<f4")
            every, once = _array(g, blob, (np.arange(len(p)) / FPS).astype("<f4"), "SCALAR", span=True), _array(g, blob, np.zeros(1, "<f4"), "SCALAR", span=True)
            samplers, channels = [], []
            for i in range(rig.n):
                if node[i] < 0:
                    continue
                for path, v, kind in (("translation", p[:, i], "VEC3"), ("rotation", q[:, i], "VEC4")):
                    still = np.abs(v - v[0]).max() < 1e-6
                    samplers.append({"input": once if still else every, "output": _array(g, blob, np.ascontiguousarray(v[:1] if still else v), kind), "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": node[i], "path": path}})
            g["animations"].append({"name": name, "samplers": samplers, "channels": channels})
    _save(g, blob, out)


def _turns(rig: Any, nodes: list[dict[str, Any]], node: list[int], up: dict[int, int], rest: np.ndarray) -> np.ndarray:
    """How the file's joints are turned against the game's bones: not at all, except for a few roots."""
    from app.universal_glb import _trs_to_mat4
    world: dict[int, np.ndarray] = {}

    def of(i: int) -> np.ndarray:
        if i not in world:
            world[i] = (of(up[i]) if i in up else np.eye(4)) @ _trs_to_mat4(nodes[i])
        return world[i]

    out = np.tile(np.eye(3), (rig.n, 1, 1))
    for k, i in enumerate(node):
        if i >= 0:
            out[k] = rest[k, :3, :3].T @ of(i)[:3, :3]
    return blender_link._rigid(out)


_TO_FBX = r"""
import bpy, sys, json
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps, sc.render.fps_base = job["fps"], 1.0
print("DMS_STEP model", flush=True)
bpy.ops.import_scene.gltf(filepath=job["glb"])
arm = max((o for o in bpy.data.objects if o.type == "ARMATURE"), key=lambda o: len(o.data.bones), default=None)
if arm:
    arm.name = arm.data.name = job["name"]
    for b in arm.pose.bones: b.custom_shape = None
    ad = arm.animation_data
    if ad:
        acts = [(s.action, s.action_slot if hasattr(s, "action_slot") else None) for t in ad.nla_tracks for s in t.strips if s.action]
        for t in list(ad.nla_tracks): ad.nla_tracks.remove(t)
        for a in list(bpy.data.actions):
            if a not in [x for x, _s in acts]: bpy.data.actions.remove(a)
        for a, slot in acts:
            a.use_fake_user = True
        if acts:
            ad.action = acts[0][0]
            if acts[0][1] is not None: ad.action_slot = acts[0][1]
        low = {n.lower(): n for n in job["clips"]}
        for a, _s in acts:  # the importer adds the armature's name
            a.name = next((low[k] for k in sorted(low, key=len, reverse=True) if a.name.lower().startswith(k)), a.name)
keep = {"ARMATURE", "MESH"}
for o in list(bpy.data.objects):
    if o.type == "MESH" and arm and not any(m.type == "ARMATURE" for m in o.modifiers) and o.parent is None and not o.vertex_groups and o.name.startswith("Icosphere"): bpy.data.objects.remove(o)
for im in bpy.data.images:
    if im.packed_file or im.has_data: im.name = im.name.rsplit("/", 1)[-1]
print("DMS_STEP saving", flush=True)
n = len(job["clips"])
from io_scene_fbx import export_fbx_bin as ex
was = ex.fbx_animations_do
def told(*a, **k):
    told.n += 1
    if told.n <= n: print("DMS_STEP", told.n, n, flush=True)
    return was(*a, **k)
told.n = 0
ex.fbx_animations_do = told
bpy.ops.export_scene.fbx(filepath=job["out"], object_types=keep, add_leaf_bones=False, bake_anim=n > 0, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
                         bake_anim_use_all_actions=True, bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0, path_mode="COPY", embed_textures=True, mesh_smooth_type="FACE")
print("DMS_DONE", flush=True)
"""


def fbx(blender: str, src: Path, out: Path, name: str, clips: list[str], step: Callable[[str], None] | None = None, stop: threading.Event | None = None) -> None:
    """A GLB from `glb` as FBX."""
    with tempfile.TemporaryDirectory(prefix="dms_fbx_") as tmp:
        t = Path(tmp)
        log = blender_link._run(blender, _TO_FBX, {"glb": str(src), "out": str(t / "out.fbx"), "name": name, "clips": clips, "fps": FPS}, t, step, stop)
        if "DMS_DONE" not in log or not (t / "out.fbx").exists():
            raise _err("Blender could not make the FBX file.\n" + blender_link._why(log))
        put(t / "out.fbx", out)


def put(made: Path, out: Path) -> None:
    """Only a finished file takes the place of an older one."""
    part = out.with_name(out.name + ".new")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, part)
        os.replace(part, out)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise _err(f"{out.name} could not be saved.\nLook whether another program has it open and whether there is room on the disk. ({exc.strerror or exc})") from None


def put_folder(made: Path, out: Path) -> None:
    try:
        shutil.copytree(made, out)
    except OSError as exc:
        raise _err(f"The folder {out.name} could not be saved.\nLook whether there is room on the disk. ({exc})") from None


def _head(rig: Any, parent: np.ndarray) -> str:
    return "version 1\nnodes\n" + "".join(f'{i} "{n}" {parent[i]}\n' for i, n in enumerate(rig.names)) + "end\n"


def _frames(w: np.ndarray, parent: np.ndarray) -> str:
    loc = _local(w, parent)
    p, r = loc[..., :3, 3], np.radians(anim_core.q_to_euler(blender_link._to_q(blender_link._rigid(loc[..., :3, :3]))))
    out = ["skeleton\n"]
    for f in range(len(w)):
        out.append(f"time {f}\n")
        out += ["%d %.6f %.6f %.6f %.6f %.6f %.6f\n" % (i, *p[f, i], *r[f, i]) for i in range(w.shape[1])]
    return "".join(out) + "end\n"


def smd(folder: Path, asset: Any, clips: Clips, pictures: dict[str, Path] | None = None, idle: Any = None,
        step: Callable[[str], None] = lambda _t: None, stop: threading.Event | None = None, project_texture: Callable[[str], Any] = lambda _m: None) -> list[Path]:
    """A folder with one file for each part and each animation, as the Source tools want them. `project_texture(material)` -> (w, h, rgba) or None."""
    rig = asset.skeleton.rig
    held = blender_link.in_hands(rig, idle)
    got = []
    for k, (_n, motion) in enumerate(clips):
        _stopped(stop)
        step(f"reading {k + 1} {len(clips)}")
        m = motion()
        held = held or blender_link.in_hands(rig, m)
        got.append(_bodies(asset, m, held))
    parent = _parents(rig, held)
    head, done = _head(rig, parent), []
    rest = blender_link._mats(rig.rest_wp, rig.rest_wq)[None]
    folder.mkdir(parents=True, exist_ok=True)
    shown = [p for p in asset.primitives if p.shown]
    plain: dict[str, Image.Image | None] = {}
    for p in shown:
        if p.material_name not in plain:
            if own := (pictures or {}).get(p.material_name):
                plain[p.material_name] = Image.open(own)
            else:
                tex = project_texture(p.material_name) or p.texture_rgba
                plain[p.material_name] = Image.frombytes("RGBA", (tex[0], tex[1]), bytes(tex[2])) if tex else None
    shown, made = painted(shown, plain)
    parts: dict[str, list[Any]] = {}
    for p in shown:
        parts.setdefault(p.mesh_name, []).append(p)
    for name, prims in parts.items():
        _stopped(stop)
        f = folder / (re.sub(r"[^A-Za-z0-9_-]+", "_", name.split(".")[-1]) + ".smd")
        f.write_text(head + _frames(rest, parent) + "triangles\n" + "".join(_triangles(p) for p in prims) + "end\n", encoding="utf-8")
        done.append(f)
    for p in shown:
        f = folder / f"{_picture(p.material_name)}.png"
        if not f.exists() and (im := made[p.material_name][1] if p.material_name in made else plain.get(p.material_name)):
            (im if p.material_name in made else times(im, p.base_color)).convert("RGB").save(f)
    for k, (name, w) in enumerate(zip(_names(clips), got)):
        _stopped(stop)
        step(f"{k + 1} {len(clips)}")
        f = folder / "animations" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.smd"
        f.parent.mkdir(exist_ok=True)
        f.write_text(head + _frames(w, parent), encoding="utf-8")
        done.append(f)
    return done


def _picture(material: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", material) or "material"


def _triangles(p: Any) -> str:
    v, n = p.v_rest, p.n_rest
    uv = p.uvs if p.uvs is not None else np.zeros((len(v), 2))
    corner = []
    for i in range(len(v)):
        js = [(int(j), float(w)) for j, w in zip(p.joint_indices[i], p.joint_weights[i]) if w > 0.0005] or [(int(p.joint_indices[i][0]), 1.0)]
        total = sum(w for _j, w in js)
        links = " ".join(f"{j} {w / total:.6f}" for j, w in js)
        corner.append("%d %.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f %d %s\n" % (js[0][0], *v[i], *n[i], uv[i][0], 1 - uv[i][1], len(js), links))
    name = _picture(p.material_name) + ".png\n"
    return "".join(name + corner[a] + corner[b] + corner[c] for a, b, c in p.indices.reshape(-1, 3).tolist())


def smd_holds(file: Path) -> tuple[bool, bool]:
    """(has an animation, has a 3D mesh)"""
    text = file.read_text(encoding="utf-8", errors="replace")
    solid = bool(re.search(r"^\s*triangles\s*$", text, re.M))
    return not solid or len(re.findall(r"^\s*time\s+\d+", text, re.M)) > 1, solid


def _nodes(file: Path) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray, dict[int, int]]:
    """(names, parents, local places, local turns, {number in the file: position here}) of every frame in an SMD."""
    from tools import import_tf2_taunt
    try:
        named, frames = import_tf2_taunt.parse_smd_animation(file)
        above = import_tf2_taunt.parse_smd_parents(file)
    except (ValueError, IndexError):
        raise _err(f"{file.name} is damaged. Export it again.") from None
    if not named or not frames:
        raise _err(f"{file.name} has no skeleton in it. Export it again.")
    ids = sorted(named)
    slot = {s: i for i, s in enumerate(ids)}
    pos, ang = np.zeros((len(frames), len(ids), 3)), np.zeros((len(frames), len(ids), 3))
    for f, fr in enumerate(frames):
        if f:
            pos[f], ang[f] = pos[f - 1], ang[f - 1]
        for s, (p, r) in fr.items():
            if s in slot:
                pos[f, slot[s]], ang[f, slot[s]] = p, r
    return [named[s] for s in ids], np.array([slot.get(above.get(s, -1), -1) for s in ids]), pos, anim_core.euler_to_q(ang), slot


def _world(parent: np.ndarray, pos: np.ndarray, rot: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    wp, wq, done = pos.copy(), rot.copy(), set()

    def go(i: int) -> None:
        if i in done:
            return
        done.add(i)
        if (p := int(parent[i])) >= 0:
            go(p)
            wp[:, i], wq[:, i] = wp[:, p] + qrot(wq[:, p], pos[:, i]), qmul(wq[:, p], rot[:, i])
    for i in range(len(parent)):
        go(i)
    return wp, wq


def _beside(file: Path, material: str) -> tuple[str, bytes, str]:
    """(name of a material, its picture, the picture that was looked for and is not there). Pictures lie next to the file, called like the materials."""
    stem = Path(material.replace("\\", "/")).name
    stem = stem.rsplit(".", 1)[0] if re.search(r"\.(png|tga|jpe?g|bmp|vmt|vtf|vmat)$", stem, re.I) else stem
    pic = next((f for e in (".png", ".tga", ".jpg", ".jpeg", ".bmp") for f in (file.with_name(stem + e), file.parent.parent / (stem + e)) if f.is_file()), None)
    if not pic:
        return stem, b"", Path(material).name if re.search(r"\.(png|tga|jpe?g|bmp)$", material, re.I) else f"{stem}.png"
    buf = io.BytesIO()
    try:
        Image.open(pic).convert("RGBA").save(buf, "PNG")
    except (OSError, ValueError):
        raise _err(f"The picture {pic.name} next to {file.name} can't be read. Save it again as PNG.") from None
    return stem, buf.getvalue(), ""


def smd_model(file: Path, out: Path) -> list[list[str]]:
    """An SMD with a mesh as GLB. Returns [picture that is not there, material, mesh, what it is for]."""
    names, parent, pos, rot, slot = _nodes(file)
    w = blender_link._mats(*_world(parent, pos[:1], rot[:1]))[0]
    lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
    start = next((i for i, x in enumerate(lines) if x.strip() == "triangles"), None)
    if start is None:
        raise _err(f"{file.name} has no 3D mesh in it. If it only holds an animation, import it on the Animations page.")
    mats: dict[str, list[str]] = {}
    i = start + 1
    while i + 3 < len(lines) and lines[i].strip() != "end":
        if lines[i].strip():
            mats.setdefault(lines[i].strip(), []).extend(lines[i + 1:i + 4])
            i += 4
        else:
            i += 1
    if not mats:
        raise _err(f"{file.name} has no 3D mesh in it. Export it again.")
    meshes, lost = [], []
    for mat, rows in mats.items():
        spots: dict[str, int] = {}
        tri = np.array([spots.setdefault(r, len(spots)) for r in rows], "<u4")
        try:
            data = [[float(x) for x in r.split()] for r in spots]
            v = np.array([d[:9] for d in data])
            j, k = np.zeros((len(v), 8), int), np.zeros((len(v), 8))
            for a, d in enumerate(data):
                links = sorted(zip(d[10::2], d[11::2]), key=lambda x: -x[1])[:8] if len(d) > 9 else []
                rest = 1.0 - sum(x for _b, x in links)
                links = [*links, (d[0], rest)][:8] if rest > 1e-3 else links
                for c, (b, x) in enumerate(links):
                    j[a, c], k[a, c] = slot[int(b)], x
        except (ValueError, IndexError, KeyError):
            raise _err(f"{file.name} is damaged. Export it again.") from None
        stem, picture, gone = _beside(file, mat)
        lost += [[gone, stem, file.stem, "colour"]] if gone else []
        meshes.append({"name": stem, "v": v[:, 1:4], "n": v[:, 4:7], "uv": np.stack([v[:, 7], 1 - v[:, 8]], 1), "tri": tri, "j": j, "w": k / np.maximum(k.sum(1, keepdims=True), 1e-9), "picture": picture})
    skinned(out, file.stem, names, parent, w, meshes)
    return lost


_LISTS = {"v": ("position$0", "positions", "position"), "n": ("normal$0", "normals", "normal"), "uv": ("texcoord$0", "textureCoordinates", "texcoord"),
          "j": ("blendindices$0", "jointIndices"), "w": ("blendweights$0", "jointWeights"), "painted": ("cloth_enable$0",)}


def dmx_holds(file: Path) -> tuple[bool, bool]:
    """(has an animation, has a 3D mesh)"""
    if b"DmeMesh" not in file.read_bytes():
        return True, False
    from tools import dmx_anim
    try:
        els = dmx_anim.read(file)
        solid = any(e.kind == "DmeMesh" and _of(e, "faceSets") for e in els)
        return not solid or any(e.kind == "DmeChannelsClip" and _of(e, "channels") for e in els), solid
    except (IndexError, KeyError, AttributeError, TypeError) as exc:
        raise ValueError(str(exc)) from None


def _of(e: Any, key: str) -> Any:
    return e.attrs[key][1] if e is not None and key in e.attrs else None


def _matrix(t: Any) -> np.ndarray:
    """A DmeTransform as 4x4."""
    m = np.eye(4)
    if t is not None:
        q = np.asarray(_of(t, "orientation") or (0, 0, 0, 1), float)
        m = blender_link._mats(np.asarray(_of(t, "position") or (0, 0, 0), float)[None], (q / (np.linalg.norm(q) or 1))[None])[0]
        m[:3, :3] *= float(_of(t, "scale") or 1)
    return m


def _upright(model: Any) -> np.ndarray:
    """What turns the file's axes into the game's (front +x, left +y, up +z). Read as the CSDK's own compiler does, which was tried with all twelve ways."""
    system = _of(model, "axisSystem")
    up, front = int(_of(system, "upAxis") or 0), int(_of(system, "forwardParity") or 1)
    if not up:
        up, front = {"X": 1, "Y": 2}.get(str(_of(model, "upAxis") or "").upper(), 3), 2 if str(_of(model, "upAxis") or "").upper() == "Y" else 1
    if up not in (1, 2, 3) or abs(front) not in (1, 2):
        return np.eye(4)
    e = np.eye(3)
    to = e[[k for k in range(3) if k != up - 1][abs(front) - 1]] * np.sign(front)
    out = np.eye(4)
    out[:3, :3] = to, np.cross(e[up - 1], to), e[up - 1]
    return out


def dmx_model(file: Path, out: Path) -> list[list[str]]:
    """A model in Valve's DMX format, from Blender Source Tools, the CSDK or an unpacked game file, as GLB. Joints, weights and materials stay as they are, sizes are inches."""
    from tools import dmx_anim
    try:
        names, parent, world, meshes = _dmx_parts(dmx_anim.read(file))
    except (ValueError, IndexError, KeyError, AttributeError, TypeError, struct.error) as exc:
        raise _err(f"{file.name} is damaged, or not a model in a form the studio knows. Export it again, as DMX, FBX or GLB.\n({exc})") from None
    if not meshes:
        raise _err(f"{file.name} has no 3D mesh in it. If it only holds an animation, import it on the Animations page.")
    lost, looks = [], {}
    for d in meshes:
        if d["name"] not in looks:
            looks[d["name"]] = _beside(file, d["name"])
        path = d["name"].lower()
        d["name"], d["picture"], gone = looks[d["name"]]
        if gone:
            lost.append([gone, d["name"], d["mesh"], "game" if path.endswith(".vmat") and "/" in path else "colour"])
    skinned(out, file.stem, names, parent, world, meshes)
    return lost


def _dmx_parts(els: list[Any]) -> tuple[list[str], np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """(joints, their parents, where they stand (4x4), meshes as `skinned` takes them), the right way up."""
    root = els[0] if els else None
    models = [m for m in (_of(root, "skeleton"), _of(root, "model"), *(e for e in els if e.kind == "DmeModel")) if m is not None and m.kind == "DmeModel"]
    models = list({id(m): m for m in models}.values())
    if not models:
        raise ValueError("no model is in it")
    turn = _upright(models[0])
    listed = _of(models[0], "jointList") or _of(models[0], "jointTransforms") or []
    base = _of(next(iter(_of(models[0], "baseStates") or []), None), "transforms") or []
    if len(base) < sum(x is not None and x.kind != "DmeDag" for x in listed):
        base = []
    rest = {id(x): b for x, b in zip(listed, base) if x is not None and b is not None}
    known = {id(x) for x in listed if x is not None}
    names: list[str] = []
    parent: list[int] = []
    world: list[np.ndarray] = []
    slot: dict[int, int] = {}
    solid: list[tuple[Any, Any, np.ndarray, int]] = []
    seen: set[int] = set()
    todo = [(m, -1, np.eye(4), np.eye(4)) for m in reversed(models)]
    while todo:
        e, pa, above, above_rest = todo.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        t, shape = _of(e, "transform"), _of(e, "shape")
        here, here_rest = above @ _matrix(t), above_rest @ _matrix(rest.get(id(e), rest.get(id(t), t)))
        if e.kind == "DmeJoint" or e.kind == "DmeDag" and shape is None and (id(e) in known or id(t) in known):
            slot[id(e)] = slot[id(t)] = me = len(names)
            names.append(e.name or f"joint_{me}")
            parent.append(pa)
            world.append(turn @ here_rest)
            pa = me
        if shape is not None and shape.kind == "DmeMesh":
            solid.append((e, shape, turn @ here, pa))
        todo += [(c, pa, here, here_rest) for c in reversed(_of(e, "children") or [])]
    if not names:
        names, parent, world = ["root"], [-1], [np.eye(4)]
    to = np.array([slot.get(id(x), -1) for x in listed] or [-1], int)
    meshes = [d for dag, shape, at, pa in solid for d in _dmx_mesh(dag, shape, at, max(pa, 0), to)]
    if any(not np.isfinite(d["v"]).all() for d in meshes) or not np.isfinite(world).all():
        raise ValueError("it has broken positions")
    return names, np.array(parent), np.array(world), meshes


def _dmx_mesh(dag: Any, shape: Any, at: np.ndarray, holder: int, to: np.ndarray) -> list[dict[str, Any]]:
    """One entry for each material of a mesh. `holder`: the joint for points that name none, `to`: the file's joint numbers -> ours."""
    data = next((s for s in (_of(shape, "bindState"), *(_of(shape, "baseStates") or []), _of(shape, "currentState")) if s is not None), None)
    got: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for k in ("v", "n", "uv", "painted"):
        if key := next((x for x in _LISTS[k] if _of(data, x) is not None and _of(data, x + "Indices") is not None), ""):
            a = np.asarray(_of(data, key), float)
            got[k] = a.reshape(len(a), -1), np.asarray(_of(data, key + "Indices"), int).reshape(-1)
    if "v" not in got or not len(got["v"][0]):
        return []
    points = len(got["v"][0])
    j, w = (next((np.asarray(_of(data, x)).reshape(-1) for x in _LISTS[k] if _of(data, x) is not None), None) for k in ("j", "w"))
    many = int(_of(data, "jointCount") or (len(j) // points if j is not None else 0))
    J, W = np.full((points, 8), holder), np.zeros((points, 8))
    if many and j is not None and len(j) >= points * many:
        j = j[:points * many].reshape(points, many).astype(int)
        w = np.ones((points, many)) / many if w is None or len(w) < points * many else w[:points * many].reshape(points, many).astype(float)
        if j.max() >= len(to) or j.min() < 0:
            raise ValueError("it uses joints that are not there")
        j, w = to[j], np.where(np.isfinite(w), np.maximum(w, 0), 0)
        w = np.where(j < 0, 0.0, w)
        top = np.argsort(-w, axis=1, kind="stable")[:, :8]
        n = top.shape[1]
        W[:, :n] = np.take_along_axis(w, top, 1)
        J[:, :n] = np.where(W[:, :n] > 0, np.take_along_axis(j, top, 1), holder)
    total = W.sum(1, keepdims=True)
    W = np.where(total > 1e-6, W / np.maximum(total, 1e-9), np.eye(1, 8))
    for k in ("n", "uv", "painted"):
        if k in got and len(got[k][1]) != len(got["v"][1]):
            raise ValueError("its lists do not fit together")
    flip = np.linalg.det(at[:3, :3]) < 0
    tris: dict[str, list[np.ndarray]] = {}
    for fs in _of(shape, "faceSets") or []:
        run = np.asarray(_of(fs, "faces"), int).reshape(-1)
        mat = _of(fs, "material")
        ends = np.flatnonzero(np.append(run, -1) < 0)
        size = np.diff(np.concatenate([[-1], ends])) - 1
        for n in np.unique(size[size >= 3]):
            face = run[(ends[size == n] - n)[:, None] + np.arange(n)]
            fan = np.stack([np.stack([face[:, 0], face[:, i], face[:, i + 1]], 1) for i in range(1, n - 1)], 1).reshape(-1, 3)
            tris.setdefault(str(_of(mat, "mtlName") or getattr(mat, "name", "") or "material"), []).append(fan[:, ::-1] if flip else fan)
    out = []
    for name, some in tris.items():
        corner = np.concatenate(some)
        keys = [got[k][1][corner.reshape(-1)] for k in ("v", "n", "uv", "painted") if k in got]
        rows, tri = np.unique(np.stack(keys, 1), axis=0, return_inverse=True)
        pick = dict(zip([k for k in ("v", "n", "uv", "painted") if k in got], rows.T))
        n = got["n"][0][pick["n"]][:, :3] @ np.linalg.inv(at[:3, :3]) if "n" in got else np.zeros((len(rows), 3))
        uv = got["uv"][0][pick["uv"]][:, :2].copy() if "uv" in got else np.zeros((len(rows), 2))
        if _of(data, "flipVCoordinates"):
            uv[:, 1] = 1 - uv[:, 1]
        d = {"name": name, "mesh": dag.name or shape.name or "mesh", "v": got["v"][0][pick["v"]][:, :3] @ at[:3, :3].T + at[:3, 3], "n": n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9),
             "uv": uv, "tri": tri.reshape(-1), "j": J[pick["v"]], "w": W[pick["v"]]}
        if "painted" in got:
            d["painted"] = got["painted"][0][pick["painted"]][:, 0]
        out.append(d)
    return out


def skinned(out: Path, name: str, names: list[str], parent: np.ndarray, world: np.ndarray, meshes: list[dict[str, Any]]) -> None:
    """A GLB of {"name": of the material, "mesh": which it belongs to (else all are one, called `name`), "painted": how much each point swings, "v", "n", "uv", "tri", "j" and "w": eight bones for each point, "picture": bytes, "color", "both", "cut": see-through where the"""
    C = _inches()
    spin = C[:3, :3] / np.linalg.norm(C[:3, 0])
    g: dict[str, Any] = {"asset": {"version": "2.0", "generator": "Deadlock Modding Studio"}, "scene": 0, "nodes": [], "meshes": [], "materials": []}
    blob = bytearray()
    prims: dict[str, list[dict[str, Any]]] = {}
    for d in meshes:
        j, k = d["j"].astype("<u2"), d["w"].astype("<f4")
        attr = {"POSITION": _array(g, blob, (d["v"] @ C[:3, :3].T).astype("<f4"), "VEC3", target=34962, span=True),
                "NORMAL": _array(g, blob, (d["n"] @ spin.T).astype("<f4"), "VEC3", target=34962), "TEXCOORD_0": _array(g, blob, d["uv"].astype("<f4"), "VEC2", target=34962)}
        for c in range(1 + bool(k[:, 4:].any())):
            attr[f"JOINTS_{c}"] = _array(g, blob, np.ascontiguousarray(j[:, 4 * c:4 * c + 4]), "VEC4", 5123, 34962)
            attr[f"WEIGHTS_{c}"] = _array(g, blob, np.ascontiguousarray(k[:, 4 * c:4 * c + 4]), "VEC4", target=34962)
        if d.get("painted") is not None:
            attr["_CLOTH_ENABLE"] = _array(g, blob, d["painted"].astype("<f4").reshape(-1, 1), "SCALAR", target=34962)
        m: dict[str, Any] = {"name": d["name"], "doubleSided": bool(d.get("both")), "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.8}}
        if d["picture"]:
            kind = "image/jpeg" if d["picture"][:2] == b"\xff\xd8" else "image/png"
            g.setdefault("images", []).append({"bufferView": _view(g, blob, d["picture"]), "mimeType": kind, "name": d["name"]})
            g.setdefault("textures", []).append({"source": len(g["images"]) - 1})
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": len(g["textures"]) - 1}
        elif d.get("color"):
            m["pbrMetallicRoughness"]["baseColorFactor"] = [*(float(min(1, max(0, x))) for x in d["color"]), 1.0]
        if d.get("cut"):
            m["alphaMode"] = "MASK"
        g["materials"].append(m)
        prims.setdefault(d.get("mesh") or name, []).append({"attributes": attr, "indices": _array(g, blob, d["tri"].reshape(-1).astype("<u4"), "SCALAR", 5125, 34963), "material": len(g["materials"]) - 1})
    joint = np.tile(np.eye(4), (len(names), 1, 1))
    joint[:, :3, :3], joint[:, :3, 3] = spin @ world[:, :3, :3], world[:, :3, 3] @ C[:3, :3].T
    local = _local(joint, parent)
    q = qnorm(blender_link._to_q(blender_link._rigid(local[:, :3, :3])))
    g["nodes"] = [{"name": n, "translation": local[b, :3, 3].tolist(), "rotation": q[b].tolist()} for b, n in enumerate(names)]
    for b, p in enumerate(parent.tolist()):
        if p >= 0:
            g["nodes"][p].setdefault("children", []).append(b)
    back = np.linalg.inv(joint).transpose(0, 2, 1).astype("<f4")
    g["skins"] = [{"joints": list(range(len(names))), "inverseBindMatrices": _array(g, blob, back, "MAT4")}]
    g["meshes"] = [{"name": n, "primitives": p} for n, p in prims.items()]
    g["nodes"] += [{"name": n, "mesh": i, "skin": 0} for i, n in enumerate(prims)]
    g["scenes"] = [{"nodes": [*[b for b, p in enumerate(parent.tolist()) if p < 0], *range(len(names), len(g["nodes"]))]}]
    out.parent.mkdir(parents=True, exist_ok=True)
    _save(g, blob, out)


BODY = re.compile(r"(pelvis|spine_\d|neck_0|head|(clavicle|(arm|leg)_(upper|lower)|hand|ankle|ball)_[lr])$")


def plain(name: str) -> str:
    """The bone's name without what programs put around it: "abrams:hand_L", "hand_L.001", "FBXASC036cloth"."""
    name = re.sub(r"FBXASC(\d{3})", lambda m: chr(int(m[1])), name)
    name = re.sub(r"^.*[:|]|\.\d{3}$", "", name).lower()
    if name.startswith("bip_"):
        from tools import sfm_link
        name = sfm_link.OURS.get(name, name).lower()
    return name


def _fit(p: np.ndarray, q: np.ndarray) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    """(turn, size, move, how far each is off then) that puts the points `p` on `q`. A few that lie wrong don't count."""
    use = np.ones(len(p), bool)
    for _ in range(4):
        a, b = p[use], q[use]
        ac, bc = a.mean(0), b.mean(0)
        u, d, vt = np.linalg.svd((b - bc).T @ (a - ac))
        fix = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
        R = u @ fix @ vt
        k = float((d * np.diag(fix)).sum() / max(1e-12, ((a - ac) ** 2).sum()))
        t = bc - R @ ac * k
        off = np.linalg.norm(p @ R.T * k + t - q, axis=1)
        good = off < max(0.3, 4 * float(np.median(off)))
        if good.sum() < 6 or (good == use).all():
            break
        use = good
    return R, k, t, off


class Recognised:
    """What a file with an animation is, seen from the hero's bones."""

    def __init__(self) -> None:
        self.own = False
        self.size, self.up = 1.0, ""
        self.missing: list[str] = []
        self.renamed: dict[str, str] = {}
        self.doubt: list[float] | None = None
        self.names: list[str] = []
        self.moved: np.ndarray | None = None

    def said(self, bone: Callable[[str], str]) -> list[str]:
        out = []
        large = "in centimetres" if 80 < self.size < 125 else "in inches" if 30 < self.size < 50 else "in millimetres" if 800 < self.size < 1250 else \
            f"{self.size:.0f} times too large" if self.size > 1.5 else f"{1 / self.size:.0f} times too small" if self.size < 0.67 else ""
        if large or self.up:
            out.append(f"The file was {' and '.join(x for x in (large, self.up) if x)}. That is put right.")
        if self.renamed:
            some = list(self.renamed.items())
            out.append(f"{len(some)} bone{'s have' if len(some) > 1 else ' has'} another name in the file and {'were' if len(some) > 1 else 'was'} recognised by {'their' if len(some) > 1 else 'its'} place: "
                       + ", ".join(f"{bone(a)} is called \"{b}\"" for a, b in some[:3]) + (f" and {len(some) - 3} more" if len(some) > 3 else "") + ".")
        if self.missing:
            m = [bone(x) for x in self.missing]
            out.append(f"Missing in the file: {', '.join(m[:5])}{f' and {len(m) - 5} more' if len(m) > 5 else ''}. {'They move' if len(m) > 1 else 'It moves'} as in the game, everything else as in your file.")
        return out


def _lies(R: np.ndarray) -> str:
    """How a body stood before `R` put it upright. Which way it faces is different in every program and says nothing."""
    up = R.T @ [0, 0, 1.0]
    if up[2] < -0.7:
        return "upside down"
    return "lying on its side" if up[2] < 0.7 else ""


def _axes_match(parent: np.ndarray, wp: np.ndarray, wq: np.ndarray, at: dict[int, int], rig: Any) -> float:
    """The size, when every bone sits on its parent just as the hero's does, whatever the pose; else 0. For files without a rest pose."""
    a, b = [], []
    for k, i in at.items():
        pa = int(rig.parent[k])
        if pa in at and parent[i] == at[pa] and BODY.match(rig.names[k].lower()) and rig.names[k].lower() != "pelvis":
            a.append(qrot(qconj(wq[0, at[pa]]), wp[0, i] - wp[0, at[pa]]))
            b.append(rig.pos[k])
    if len(a) < 10:
        return 0.0
    a, b = np.array(a), np.array(b)
    k = float((a * b).sum() / max(1e-12, (b * b).sum()))
    return k if k > 0 and np.linalg.norm(a / k - b, axis=1).max() < 0.5 else 0.0


def recognise(asset: Any, names: list[str], rest: tuple[np.ndarray, np.ndarray] | None, wp: np.ndarray, wq: np.ndarray, parent: np.ndarray | None = None, unit: float = 1.0) -> Recognised:
    """`rest`, `wp`, `wq`: world places and turns with z up. `unit`: how long an inch is in a file that is right."""
    out, rig = Recognised(), asset.skeleton.rig
    low = {n.lower(): i for i, n in enumerate(rig.names)}
    at: dict[int, int] = {}
    for i, n in enumerate(names):
        if (k := low.get(plain(n))) is not None:
            at.setdefault(k, i)
    props = {k for t in anim_core.props_of(rig) for k in range(rig.n) if anim_core.under(rig, k, t)}
    solid = [k for k in at if BODY.match(rig.names[k].lower())]
    limbs = [k for k in at if k not in props and not rig.names[k].startswith("$") and "ik" not in rig.names[k].lower()]
    if len(solid) < 8 or len(limbs) < 12:
        return out
    mode = ""
    if rest is not None:
        R, k, t, _off = _fit(rest[0][[at[i] for i in limbs]], rig.rest_wp[limbs])
        off = np.linalg.norm(rest[0][[at[i] for i in solid]] @ R.T * k + t - rig.rest_wp[solid], axis=1)
        if k > 0 and (off < 1.0).mean() > 0.8 and np.median(off) < 0.5:
            mode = "rest"
    if not mode and parent is not None and (scale := _axes_match(parent, wp, wq, at, rig)):

        mode, R, k, t = "axes", np.eye(3) if rest is None else np.array([[0.0, -1, 0], [1, 0, 0], [0, 0, 1]]), 1 / scale, np.zeros(3)
    if not mode:
        return out
    out.own, out.size = True, 1 / (k * unit)
    turn = blender_link._to_q(R[None])[0]
    if mode == "rest":
        out.up = _lies(R)
        rp = rest[0] @ R.T * k + t
    want = [x for x in range(rig.n) if x not in at and not rig.names[x].startswith("$") and "ik" not in rig.names[x].lower()]
    free = [i for i in range(len(names)) if i not in at.values() and plain(names[i]) not in low]

    def beside(i: int, x: int, pa: int) -> bool:
        """Whether bone `i` of the file sits where the hero's bone `x` belongs."""
        if parent is not None and parent[i] != at[pa]:
            return False
        if mode == "rest":
            return bool(np.linalg.norm(rp[i] - rig.rest_wp[x]) < 0.25)
        return bool(np.linalg.norm(qrot(qconj(wq[0, at[pa]]), wp[0, i] - wp[0, at[pa]]) * k - rig.pos[x]) < 0.25)

    for x in want:
        pa = int(rig.parent[x])
        if pa not in at:
            continue
        near = [i for i in free if beside(i, x, pa)]
        twins = [y for y in want if y != x and y not in at and rig.parent[y] == pa and np.linalg.norm(rig.rest_wp[y] - rig.rest_wp[x]) < 0.25]
        if len(near) == 1 and not twins:
            at[x] = near[0]
            free.remove(near[0])
            out.renamed[rig.names[x]] = names[near[0]].split(":")[-1].split("|")[-1]
    out.missing = [n for i, n in enumerate(rig.names) if i not in at and i not in props and (BODY.match(n.lower()) or re.match(r"finger|jaw|eye_[lr]$", n, re.I))]
    if any(n.lower().startswith("bip_") for n in names):
        out.missing = [n for n in out.missing if BODY.match(n.lower())]
    p, q = qrot(turn, wp) * k + t, qmul(turn, wq)
    pairs = sorted(at.items())
    ks, js = [a for a, _b in pairs], [b for _a, b in pairs]
    if mode == "rest":
        r0 = blender_link._mats(rp[js], qmul(turn, rest[1])[js])
    else:
        r0 = blender_link._mats(rig.rest_wp[ks], rig.rest_wq[ks])
    out.moved = blender_link._mats(p[:, js], qnorm(q[:, js])) @ np.linalg.inv(r0)
    if mode == "rest":
        gap = np.linalg.norm(rp[js] - rig.rest_wp[ks], axis=1) > 1.0
        out.missing += [rig.names[a] for a, far in zip(ks, gap) if far and BODY.match(rig.names[a].lower())]
        keep = [i for i, far in enumerate(gap) if not far]
        ks, out.moved = [ks[i] for i in keep], out.moved[:, keep]
    out.names = [rig.names[k_] for k_ in ks]
    return out


def _stands(rig: Any, world: dict[str, np.ndarray]) -> np.ndarray | None:
    """(frames, 3, 3): which way front, left and up of the body point."""
    if not {"pelvis", "head", "leg_upper_l", "leg_upper_r"} <= set(world):
        return None
    up = world["head"] - world["pelvis"]
    up = up / np.maximum(np.linalg.norm(up, axis=1, keepdims=True), 1e-9)
    left = world["leg_upper_l"] - world["leg_upper_r"]
    left = left - up * (left * up).sum(1, keepdims=True)
    left /= np.maximum(np.linalg.norm(left, axis=1, keepdims=True), 1e-9)
    return np.stack([np.cross(left, up), left, up], 2)


def _doubt(asset: Any, got: Recognised, theirs: Any) -> list[float] | None:
    """The quarter turn that makes the hero stand as in the game, when it is turned like that all the time in the file."""
    rig = asset.skeleton.rig
    at = {n.lower(): i for i, n in enumerate(rig.names)}
    mine = {n.lower(): (got.moved[:, j] @ [*rig.rest_wp[at[n.lower()]], 1.0])[:, :3] for j, n in enumerate(got.names)}
    gp, _gq = rig.fk(theirs.pos, theirs.rot)
    a, b = _stands(rig, mine), _stands(rig, {n: gp[:, i] for n, i in at.items()})
    if a is None or b is None:
        return None
    A, B = blender_link._rigid(a.mean(0)[None])[0], blender_link._rigid(b.mean(0)[None])[0]
    angle = lambda m: np.degrees(np.arccos(np.clip((np.trace(m, axis1=-2, axis2=-1) - 1) / 2, -1, 1)))  # noqa: E731
    if angle(a @ A.T).max() > 60:
        return None
    best = min(_quarters(), key=lambda Q: angle((Q @ A @ B.T)[None])[0])
    if np.allclose(best, np.eye(3)) or angle((best @ A @ B.T)[None])[0] > 35 or angle((A @ B.T)[None])[0] < 55:
        return None
    return [round(float(x), 6) for x in blender_link._to_q(best[None])[0]]


def _quarters() -> list[np.ndarray]:
    out = []
    for a in np.vstack([np.eye(3), -np.eye(3)]):
        for b in np.vstack([np.eye(3), -np.eye(3)]):
            if abs(a @ b) < 0.5:
                out.append(np.stack([a, b, np.cross(a, b)], 1))
    return out


def _from_the_set(game: Any, asset: Any, got: Recognised, clip: str) -> None:
    """A hero that stood somewhere on a film set comes back to where the game's animation starts, onto the ground."""
    import modkit
    from app.mod_preview import Motion
    rig, low = asset.skeleton.rig, {n.lower(): i for i, n in enumerate(got.names)}
    own = {n.lower(): i for i, n in enumerate(rig.names)}
    if "pelvis" not in low:
        return
    at = lambda n: (got.moved[0, low[n]] @ [*rig.rest_wp[own[n]], 1.0])[:3]  # noqa: E731
    if clip:
        m = Motion(asset, *modkit.clip_motion(game, clip))
        home = rig.fk(m.pos[:1], m.rot[:1])[0][0]
    else:
        home = rig.rest_wp
    off = at("pelvis") - home[own["pelvis"]]
    if np.linalg.norm(off[:2]) < 100 and abs(off[2]) < 80:
        return
    if feet := [n for n in ("ankle_l", "ankle_r") if n in low]:
        off[2] = min(at(n)[2] for n in feet) - min(home[own[n], 2] for n in feet)
    got.moved[:, :, :3, 3] -= off


def look(game: Any, asset: Any, file: Path, action: str = "", clip: str = "", place: str = "") -> Recognised:
    """Reads an animation file and says what it is. With a `clip` it is also compared with how the hero stands there. `place`: only where it starts is taken from that clip."""
    from tools import taunt_studio_pipeline as pipe
    if file.suffix.lower() == ".smd":
        names, parent, pos, rot, _slot = _nodes(file)
        got = recognise(asset, names, None, *_world(parent, pos, rot), parent)
    elif file.suffix.lower() == ".dmx":
        from tools import dmx_anim
        try:
            names, parent, pos, rot = dmx_anim.animation(file)
        except (ValueError, IndexError, KeyError, AttributeError, TypeError, struct.error) as exc:
            raise _err(f"{file.name} could not be read: {exc}.\nExport the animation in Source Filmmaker again, as DMX.") from None
        got = recognise(asset, names, None, *_world(parent, pos, rot), parent)
        if got.own:
            _from_the_set(game, asset, got, clip or place)
        else:
            raise _err(f"{file.name} was not made with this hero. Open the hero it was made with, then drop it again.")
    elif file.suffix.lower() in (".fbx", ".glb", ".gltf", ".blend"):
        d = pipe._read_with_blender(file, game.blender, FPS, action)
        rest, fr = d["rest"], d["frames"]
        if not (np.isfinite(rest).all() and np.isfinite(fr).all()):
            raise _err(f"{file.name} has broken bone positions. Export it again.")
        got = recognise(asset, d["names"], (rest[:, :3], rest[:, 3:]), fr[..., :3], fr[..., 3:], np.array(d["parents"]), 0.0254)
    else:
        return Recognised()
    if got.own and clip:
        import modkit
        from app.mod_preview import Motion
        got.doubt = _doubt(asset, got, Motion(asset, *modkit.clip_motion(game, clip)))
    return got


def motion(game: Any, e: dict[str, Any], found: dict[str, Any] | None = None) -> tuple[float, list[str], np.ndarray, np.ndarray]:
    """(pictures per second, bones, local places, local turns) of an animation edit whose file was made on the hero's own bones."""
    import model_swap
    import modkit
    asset = model_swap.hero_asset(game, e["exact"]["model"])
    got = look(game, asset, modkit.source_path(e["file"]), e.get("action") or "", place=e["path"])
    if not got.own:
        raise _err(f"{Path(e['file']).name} has other bones than the hero. Import it again.")
    moved = got.moved
    if e["exact"].get("turn"):
        Q = np.eye(4)
        Q[:3, :3] = anim_core.qto_mat(np.array(e["exact"]["turn"], float))
        moved = Q @ moved
    if found is not None:
        found.update(own=True, seen=got)
    return FPS, *_on_clip(game, asset, e, got.names, moved, found)


def _on_clip(game: Any, asset: Any, e: dict[str, Any], names: list[str], moved: np.ndarray, found: dict[str, Any] | None) -> tuple[list[str], np.ndarray, np.ndarray]:
    import modkit
    from app.mod_preview import Motion
    from tools import taunt_studio_pipeline as pipe
    rig, clip = asset.skeleton.rig, e["path"]
    at = {n: j for j, n in enumerate(names)}
    left = []
    for top in anim_core.props_of(rig):
        ks = [k for k in range(rig.n) if anim_core.under(rig, k, top)]
        have = [k for k in ks if rig.names[k] in at]
        base = moved[:, at[rig.names[int(rig.parent[top])]]] if rig.names[int(rig.parent[top])] in at else np.eye(4)
        off = max((np.abs((np.linalg.inv(base) @ moved[:, at[rig.names[k]]] - np.eye(4))[:, :3, :3]).max() * 20
                   + np.linalg.norm((np.linalg.inv(base) @ moved[:, at[rig.names[k]]] @ [*rig.rest_wp[k], 1.0])[:, :3] - rig.rest_wp[k], axis=1).max() for k in have), default=0.0)
        if off < 1.0:
            left.append(ks)
    gone = {rig.names[k] for ks in left for k in ks}
    keep = [j for j, n in enumerate(names) if n not in gone]
    fps, cb, op, oq = modkit.clip_motion(game, clip)
    helpers = None
    if asset.skeleton._twist:
        m = Motion(asset, fps, cb, op, oq)
        p, q = blender_link.at_rate(m.pos, m.rot, m.fps)
        if len(q) == len(moved):
            helpers = {i: q[:, i].astype(float) for h in asset.skeleton._twist for i in h[:2]}
    bones, lp, lq = blender_link.motion_of(game, asset, clip, moved[:, keep], [names[j] for j in keep], was=helpers)
    src = anim_core.rig_for(bones)
    low = {n.lower(): i for i, n in enumerate(src.names)}
    op, oq = blender_link.at_rate(op, oq, fps, count=len(lp))
    if left:
        a, b = src.fk(op, oq), src.fk(lp, lq)
        for ks in left:
            mine = [low[rig.names[k].lower()] for k in ks if rig.names[k].lower() in low]
            h = anim_core.holding_hand(src, mine[0], *a) if mine else None
            if h is None:
                continue
            inv = qconj(a[1][:, h])
            for i in sorted(mine):
                p, q = b[0][:, h] + qrot(b[1][:, h], qrot(inv, a[0][:, i] - a[0][:, h])), qmul(b[1][:, h], qmul(inv, a[1][:, i]))
                pa = int(src.parent[i])
                back = qconj(b[1][:, pa])
                lp[:, i], lq[:, i] = qrot(back, p - b[0][:, pa]), qnorm(qmul(back, q))
                b[0][:, i], b[1][:, i] = p, q
    pel = low.get("pelvis")
    way = lambda p: float(np.linalg.norm((p[-1, pel] - p[0, pel])[:2])) if pel is not None else 0.0  # noqa: E731
    if e.get("on_spot") and way(lp) > way(op) + pipe.WALK:
        before = way(lp)
        lp = anim_core.on_the_spot(src, lp, pipe.WALK if e["on_spot"] is True else e["on_spot"])
        if found is not None:
            found["way"] = before - way(lp)
    return [b["name"] for b in bones], lp, lq


def same(asset: Any, a: Any, b: Any) -> bool:
    """Whether two animations that the preview can play look alike."""
    rig = asset.skeleton.rig
    a, b = (blender_link.at_rate(x.pos, x.rot, x.fps) for x in (a, b))
    if len(a[0]) != len(b[0]):
        return False
    a, b = rig.fk(*a), rig.fk(*b)
    use = [i for i, n in enumerate(rig.names) if not n.startswith("$") and "ik" not in n.lower()]
    return bool(np.linalg.norm(a[0][:, use] - b[0][:, use], axis=2).max() < 0.15 and anim_core.qangle(a[1][:, use], b[1][:, use]).max() < 1.0)


__all__ = ["FPS", "Recognised", "dmx_holds", "dmx_model", "fbx", "glb", "look", "motion", "plain", "put", "put_folder", "recognise", "same", "smd", "smd_holds", "smd_model"]
