"""One part of a hero in Blender, with the rest of it grey and locked."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import tempfile
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from tools import blender_link

INCH = 0.0254

_SHARED = blender_link.NO_MAP + r"""
import bpy, sys, json
import numpy as np
from mathutils import Vector, Euler

def picture_of(mat):
    # (picture, colour) of a material
    if not mat: return None, (0.6, 0.6, 0.6, 1)
    b = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if mat.node_tree else None
    if b is None: return None, tuple(mat.diffuse_color)
    todo = [l.from_node for l in b.inputs["Base Color"].links]
    while todo:
        n = todo.pop(0)
        if n.type == "TEX_IMAGE" and n.image: return n.image, (1, 1, 1, 1)
        todo += [l.from_node for i in n.inputs for l in i.links]
    return None, tuple(b.inputs["Base Color"].default_value)

def collect(folder):
    # everything but the locked rest, as it looks with its modifiers
    out, info, pics = {}, [], {}
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.context.view_layer.objects:
        if o.get("dms_locked") or "dms_actor" in o or o.type not in {"MESH", "CURVE", "SURFACE", "FONT", "META"} or not o.visible_get(): continue
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        if me is None or not len(me.polygons): continue
        me.calc_loop_triangles()
        k, M = len(info), np.array(o.matrix_world)
        co = np.zeros(3 * len(me.vertices)); me.vertices.foreach_get("co", co)
        lt = np.zeros(3 * len(me.loop_triangles), np.int32); me.loop_triangles.foreach_get("loops", lt)
        mt = np.zeros(len(me.loop_triangles), np.int32); me.loop_triangles.foreach_get("material_index", mt)
        lv = np.zeros(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", lv)
        if hasattr(me, "corner_normals"): n = np.zeros(3 * len(me.loops), np.float32); me.corner_normals.foreach_get("vector", n)
        else: me.calc_normals_split(); n = np.zeros(3 * len(me.loops), np.float32); me.loops.foreach_get("normal", n)
        uv = np.zeros(2 * len(me.loops), np.float32)
        if me.uv_layers.active: me.uv_layers.active.data.foreach_get("uv", uv)
        co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        n = n.reshape(-1, 3) @ np.linalg.inv(M[:3, :3] + np.eye(3) * 1e-12)
        lt = lt.reshape(-1, 3)
        if np.linalg.det(M[:3, :3]) < 0: lt = lt[:, ::-1]
        held = [(v.index, g.group, g.weight) for v in me.vertices for g in v.groups if g.weight > 1e-4] if o.type == "MESH" else []
        out.update({f"co{k}": co, f"n{k}": n, f"uv{k}": uv.reshape(-1, 2), f"lv{k}": lv, f"lt{k}": lt, f"mt{k}": mt, f"w{k}": np.array(held, float).reshape(-1, 3)})
        mats = []
        for i in range(max(1, len(o.material_slots))):
            m = o.material_slots[i].material if i < len(o.material_slots) else None
            im, color = picture_of(m)
            if im and im.name not in pics:
                f = f"{folder}/{len(pics)}.img"
                raw = bytes(im.packed_file.data) if im.packed_file else b""
                try:
                    if raw[:4] != b"\x89PNG" and raw[:3] != b"\xff\xd8\xff":
                        if not im.has_data and not len(im.pixels): raise RuntimeError("empty")
                        im.file_format = "PNG"; im.filepath_raw = f; im.save()
                    else: open(f, "wb").write(raw)
                    pics[im.name] = f
                except RuntimeError: pics[im.name] = ""  # its file is gone
            mats.append({"name": m.name if m else "colour", "from": m.get("dms", "") if m else "", "picture": pics.get(im.name, "") if im else "", "color": list(color)[:3],
                         "both": not m.use_backface_culling if m else True})
        info.append({"name": o.name, "groups": [g.name for g in o.vertex_groups], "materials": mats})
        e.to_mesh_clear()
    np.savez(f"{folder}/data.npz", **out)
    json.dump(info, open(f"{folder}/info.json", "w"))
"""

_MAKE = _SHARED + r"""
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
D = np.load(job["data"], allow_pickle=False)
bpy.ops.wm.read_factory_settings(use_empty=False)
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
    for x in list(block): block.remove(x)
sc = bpy.context.scene

def hold(o, held):
    # weights by the numbers of the bones; one call for all points that a bone pulls equally
    groups, same = {}, {}
    for v, b, w in held.tolist(): same.setdefault((int(b), round(w, 4)), []).append(int(v))
    for (b, w), vs in same.items():
        g = groups.get(b) or groups.setdefault(b, o.vertex_groups.new(name=job["bones"][b]))
        g.add(vs, w, "REPLACE")

def mesh(name, co, tri):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co)); me.vertices.foreach_set("co", co.astype(np.float32).ravel())
    me.loops.add(3 * len(tri)); me.loops.foreach_set("vertex_index", tri.astype(np.int32).ravel())
    me.polygons.add(len(tri)); me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(tri), 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(len(tri), bool))
    o = bpy.data.objects.new(name, me)
    return o, me

def material(name):
    m = bpy.data.materials.new(name)
    if not m.node_tree: m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = 0.8
    return m, b

mid = Vector(D["mid"].tolist())
o, me = mesh(job["name"], D["co"] - D["mid"], D["tri"])
sc.collection.objects.link(o); o.location = mid
uv = me.uv_layers.new(name="UVMap"); uv.data.foreach_set("uv", D["uv"].astype(np.float32).ravel())
for i, m in enumerate(job["materials"]):
    x, b = material(m["name"]); x["dms"] = m["name"]
    x.use_backface_culling = not m["both"]
    if m["picture"]:
        t = x.node_tree.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(m["picture"]); t.image.name = m["name"]; t.location = (-320, 260)
        x.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
        if m["cut"]: x.node_tree.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
    else: b.inputs["Base Color"].default_value = [*m["color"], 1]
    me.materials.append(x)
me.polygons.foreach_set("material_index", D["mt"].astype(np.int32))
me.normals_split_custom_set(D["n"].astype(np.float32).tolist())
groups = {}
for v, b, w in D["w"].tolist():
    g = groups.get(b) or groups.setdefault(b, o.vertex_groups.new(name=job["bones"][int(b)]))
    g.add([int(v)], w, "REPLACE")

rest = bpy.data.collections.new("The rest of the hero, locked"); sc.collection.children.link(rest)
if len(D["rest_tri"]):
    r, rm = mesh("The rest of the hero", D["rest_co"], D["rest_tri"])
    x, b = material("Grey"); b.inputs["Base Color"].default_value = (0.32, 0.33, 0.35, 1); rm.materials.append(x)
    hold(r, D["rest_w"])
    r["dms_locked"] = True; r.hide_select = True; r.lock_location = r.lock_rotation = r.lock_scale = (True,) * 3
    rest.objects.link(r)
rest.hide_select = True
o["dms_part"] = job["name"]
bpy.context.view_layer.objects.active = o; o.select_set(True)
sc["dms_part"] = json.dumps(job["info"])
for s in bpy.data.screens:
    for area in s.areas:
        if area.type != "VIEW_3D": continue
        for sp in area.spaces:
            if sp.type != "VIEW_3D": continue
            sp.shading.type = "MATERIAL"; sp.clip_start = 0.005
            v = sp.region_3d; v.view_location = mid; v.view_perspective = "PERSP"
            v.view_distance = max(0.35, job["size"] * 3.2); v.view_rotation = Euler((1.35, 0, 0.45)).to_quaternion()
bpy.ops.file.pack_all()
bpy.context.view_layer.update()
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=job["out"], compress=True)
bpy.ops.wm.open_mainfile(filepath=job["out"])
collect(job["now"])
"""

_READ = _SHARED + r"""
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
bpy.ops.wm.open_mainfile(filepath=job["file"], load_ui=False)
leave_map()
if "dms_part" not in bpy.context.scene: raise SystemExit("NOPART")
if bpy.context.mode != "OBJECT": bpy.ops.object.mode_set(mode="OBJECT")
collect(job["now"])
"""


def gather(shown: Any, owners: list[str], keep: dict[str, np.ndarray], model: str = "") -> tuple[list[Any], list[Any]]:
    """(the part, the rest) as (primitive, its triangles, whether it has a look of its own). `shown`: the model in the preview; `keep`: the triangles of the part by primitive,"""
    part, rest = [], []
    for p, own in zip(shown.primitives, owners):
        if not p.shown:
            continue
        tri = p.indices.reshape(-1, 3)
        on = np.full(len(tri), p.key == model) if model else np.zeros(len(tri), bool)
        if not model and p.key in keep:
            on = keep[p.key][np.arange(len(tri)) if p.faces is None else p.faces]
        dressed = not own or own.startswith(("part:", "model:"))
        if on.any():
            part.append((p, tri[on], dressed))
        if not on.all() and not p.is_default_prop:
            rest.append((p, tri[~on], dressed))
    if not part:
        raise blender_link._err("This part can't be seen right now, so there is nothing to edit. Show it again first.")
    return part, rest


def _spots(v: np.ndarray, tag: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(one of each place, the place of each point): so that nothing tears where the texture has a seam."""
    a = np.round(v, 4) if tag is None else np.column_stack([np.round(v, 4), tag])
    _u, first, back = np.unique(a, axis=0, return_index=True, return_inverse=True)
    return first, back.reshape(-1)


def _to_blender(v: np.ndarray) -> np.ndarray:
    return np.stack([v[:, 1], -v[:, 0], v[:, 2]], 1)


def _back(v: np.ndarray) -> np.ndarray:
    return np.stack([-v[:, 1], v[:, 0], v[:, 2]], 1)


def _coloured(part: list[Any]) -> list[tuple[Any, np.ndarray, bool, Image.Image | None, tuple[Any, ...]]]:
    """The part as (primitive, triangles, look of its own, picture, what tells its material apart), with the game's tints and the colours in its points in the pictures."""
    from tools import other_formats
    out, points = [], {}
    for p, tri, dressed in part:
        im = Image.frombytes("RGBA", (p.texture_rgba[0], p.texture_rgba[1]), bytes(p.texture_rgba[2])) if p.texture_rgba else None
        stamp = (p.material_name, dressed, id(p.texture_rgba), tuple(p.base_color))
        if p.vcolors is not None:
            points.setdefault(stamp, (im, []))[1].append((p, tri))
            continue
        if im and dressed and any(abs(c - 1) > 1e-3 for c in p.base_color[:3]):
            a = np.asarray(im).astype(float)
            a[..., :3] *= np.clip(np.array(p.base_color[:3]), 0, 1) ** (1 / 2.2)
            im = Image.fromarray(a.astype(np.uint8))
        elif im:
            im = other_formats.times(im, p.base_color)
        out.append((p, tri, dressed, im, stamp))
    for stamp, (im, those) in points.items():
        if those[0][0].blend in ("blend", "add"):
            im = im or Image.new("RGBA", (4, 4), (255, 255, 255, 255))
            im = other_formats.times(im, np.concatenate([p.vcolors[tri.reshape(-1)] for p, tri in those])[:, :3].mean(0) / 255)
            out += [(p, tri, stamp[1], im, stamp) for p, tri in those]
            continue
        prims, made = other_formats.painted([replace(p, indices=tri.reshape(-1)) for p, tri in those], {stamp[0]: im})
        out += [(q, q.indices.reshape(-1, 3), stamp[1], made[q.material_name][1], (*stamp, q.material_name)) for q in prims]
    return out


def make(blender: str, name: str, hero: Any, part: list[Any], rest: list[Any], out: Path, info: dict[str, Any], stop: threading.Event | None = None) -> None:
    """`part`, `rest`: from `gather`."""
    from model_swap import material_slug
    with tempfile.TemporaryDirectory(prefix="dms_part_") as tmp:
        t = Path(tmp)
        mats, looks = [], {}
        co, n, uv, mt, w, tris, at = [], [], [], [], [], [], 0
        for p, tri, dressed, im, stamp in _coloured(part):
            if stamp not in looks:
                looks[stamp] = len(mats)
                slug = material_slug(p.material_name)
                m = {"name": f"own_{len(mats)}_{slug}" if dressed else slug, "picture": "", "color": [float(x) for x in p.base_color[:3]], "both": bool(p.both_sides), "cut": p.blend == "mask"}
                if im:
                    (im if m["cut"] else im.convert("RGB")).save(t / f"{len(mats)}.png")
                    m["picture"] = str(t / f"{len(mats)}.png")
                mats.append(m)
            used, idx = np.unique(tri, return_inverse=True)
            idx = idx.reshape(-1)
            v = p.v_rest[used].astype(float)
            j, k = p.joint_indices[used], p.joint_weights[used]
            co.append(v)
            tris.append(idx + at)
            n.append(p.n_rest[used][idx])
            u = p.uvs[used] if p.uvs is not None else np.zeros((len(used), 2))
            uv.append(np.stack([u[:, 0], 1 - u[:, 1]], 1)[idx])
            mt.append(np.full(len(tri), looks[stamp]))
            w.append((j, k))
            at += len(used)
        co_, tri_ = np.concatenate(co), np.concatenate(tris)
        wide = max(j.shape[1] for j, _k in w)
        J = np.concatenate([np.pad(j, ((0, 0), (0, wide - j.shape[1]))) for j, _k in w])
        K = np.concatenate([np.pad(k, ((0, 0), (0, wide - k.shape[1]))) for _j, k in w]).astype(float)
        first, back = _spots(co_, J[np.arange(len(J)), K.argmax(1)])
        J, K, corner = J[first], K[first], back[tri_].reshape(-1, 3)
        good = (corner[:, 0] != corner[:, 1]) & (corner[:, 1] != corner[:, 2]) & (corner[:, 0] != corner[:, 2])
        rows, cols = np.nonzero(K > 1e-4)
        held: dict[tuple[int, int], float] = {}
        for r, c in zip(rows.tolist(), cols.tolist()):
            held[r, int(J[r, c])] = held.get((r, int(J[r, c])), 0.0) + float(K[r, c])
        loops = np.repeat(good, 3)
        b = _to_blender(co_[first]) * INCH
        away = [(p, tri.reshape(-1)) for p, tri, _d in rest]
        rco, rtri, rw = np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros((0, 3))
        if away:
            rv = np.concatenate([p.v_rest[c] for p, c in away]).astype(float)
            f2, b2 = _spots(rv)
            rco, rtri = _to_blender(rv[f2]) * INCH, b2.reshape(-1, 3)
            four = max(p.joint_indices.shape[1] for p, _c in away)
            rj, rk = (np.concatenate([np.pad(x[c], ((0, 0), (0, four - x.shape[1]))) for x, c in side])[f2] for side in
                      ([(p.joint_indices, c) for p, c in away], [(p.joint_weights, c) for p, c in away]))
            r, c = np.nonzero(rk > 1e-3)
            rw = np.column_stack([r, rj[r, c], rk[r, c]]).astype(float)
        lo, hi = b.min(0), b.max(0)
        np.savez(t / "job.npz", co=b, tri=corner[good], uv=np.concatenate(uv)[loops], n=_to_blender(np.concatenate(n))[loops], mt=np.concatenate(mt)[good],
                 w=np.array([(v, g, x) for (v, g), x in held.items()], float).reshape(-1, 3), mid=(lo + hi) / 2, rest_co=rco, rest_tri=rtri, rest_w=rw)
        now = t / "now"
        now.mkdir()
        made = t / "part.blend"
        bones = [x.name for x in hero.skeleton.bones]
        log = blender_link._run(blender, _MAKE, {"data": str(t / "job.npz"), "name": name, "materials": mats, "bones": bones, "info": info, "size": float(np.linalg.norm(hi - lo)),
                                                 "out": str(made), "now": now.as_posix()}, t, None, stop)
        if not (now / "info.json").exists():
            raise blender_link._err("Blender could not make the file.\n" + blender_link._why(log))
        got = _load(now)
        more = {"v": co_[first].astype(np.float32), "j": J, "k": K.astype(np.float32), "looks": np.array(json.dumps({m["name"]: hashlib.sha1(Path(m["picture"]).read_bytes()).hexdigest()
                                                                                                                      if m["picture"] else "" for m in mats}))}
        blender_link.remember(made, {"shape": {"part": mark(got)}, "actions": {}}, more)
        shutil.move(str(blender_link.side_file(made)), blender_link.side_file(out))
        shutil.move(str(made), out)


def _load(folder: Path) -> dict[str, Any]:
    with np.load(folder / "data.npz", allow_pickle=False) as d:
        data = {k: d[k] for k in d.files}
    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
    for o in info:
        for m in o["materials"]:
            m["picture"] = Path(m["picture"]).read_bytes() if m["picture"] and Path(m["picture"]).exists() else b""
    return {"data": data, "objects": info}


def mark(got: dict[str, Any]) -> str:
    h = hashlib.sha1()
    for k, a in sorted(got["data"].items()):
        h.update(k.encode())
        h.update((np.round(a, 5) + 0.0).tobytes())
    for o in got["objects"]:
        for m in o["materials"]:
            h.update(f"{m['from']}|{np.round(m['color'], 4).tolist()}|{m['both']}|".encode() + hashlib.sha1(m["picture"]).digest())
    return h.hexdigest()[:16]


def read(blender: str, blend: Path) -> dict[str, Any]:
    """What is in the file now."""
    with tempfile.TemporaryDirectory(prefix="dms_part_") as tmp:
        t = Path(tmp)
        copy, now = t / "read.blend", t / "now"
        now.mkdir()
        shutil.copy2(blend, copy)
        log = blender_link._run(blender, _READ, {"file": str(copy), "now": now.as_posix()}, t)
        if not (now / "info.json").exists():
            if "NOPART" in log:
                raise blender_link._err(f"{blend.name} was not made for one part of a hero.")
            raise blender_link.not_read(blend, blender, log)
        got = _load(now)
    got["marks"] = {"shape": {"part": mark(got)}, "actions": {}}
    got["changed"] = got["marks"]["shape"] != blender_link.marks(blend)["shape"]
    return got


def keep(got: dict[str, Any], blend: Path, hero: Any, out: Path) -> None:
    """What `read` gave as a GLB on the hero's own bones."""
    import model_swap
    from tools import other_formats
    with np.load(blender_link.side_file(blend), allow_pickle=False) as d:
        hv, hj, hk, looks = d["v"], d["j"], d["k"].astype(float), json.loads(str(d["looks"]))
    if not got["objects"]:
        raise blender_link._err(f"{blend.name} is empty: the part was deleted or hidden in Blender.\nTo take a part away, press \"Hide it\" in the studio.")
    bones = {b.name.lower(): i for i, b in enumerate(hero.skeleton.bones)}
    D, meshes = got["data"], []
    for i, o in enumerate(got["objects"]):
        v, lv, lt = _back(D[f"co{i}"]) / INCH, D[f"lv{i}"], D[f"lt{i}"]
        slot = np.array([bones.get(re.sub(r"\.\d{3}$", "", g).lower(), -1) for g in o["groups"]] or [-1])
        J, K = np.zeros((len(v), 8), int), np.zeros((len(v), 8))
        w = D[f"w{i}"]
        w = w[slot[w[:, 1].astype(int)] >= 0] if len(w) else w
        if len(w):
            w = w[np.lexsort((-w[:, 2], w[:, 0]))]
            who = w[:, 0].astype(int)
            nth = np.arange(len(w)) - np.searchsorted(who, who)
            ok = nth < 8
            J[who[ok], nth[ok]], K[who[ok], nth[ok]] = slot[w[ok, 1].astype(int)], w[ok, 2]
        if (new := K.sum(1) < 1e-3).any():
            j, k = model_swap._nearest(v[new].astype(np.float32), hv, hj, hk, len(hero.skeleton.bones))
            J[new, :4], K[new, :4] = j, k
        K /= np.maximum(K.sum(1, keepdims=True), 1e-9)
        n = _back(D[f"n{i}"].astype(float))
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        for m, mat in enumerate(o["materials"]):
            c = lt[np.minimum(D[f"mt{i}"], len(o["materials"]) - 1) == m].reshape(-1)
            if not len(c):
                continue
            rows = np.column_stack([lv[c], np.round(D[f"uv{i}"][c], 6), np.round(n[c], 4)])
            _u, first, back = np.unique(rows, axis=0, return_index=True, return_inverse=True)
            at = c[first]
            uv = D[f"uv{i}"][at]
            pic, was = mat["picture"], looks.get(mat["from"])
            same = was is not None and (hashlib.sha1(pic).hexdigest() if pic else "") == was
            cut = bool(pic) and Image.open(io.BytesIO(pic)).mode in ("RGBA", "LA", "PA")
            meshes.append({"name": mat["from"] if same else f"own_{i}_{m}_{model_swap.material_slug(mat['name'])}", "v": v[lv[at]], "n": n[at], "uv": np.stack([uv[:, 0], 1 - uv[:, 1]], 1),
                           "tri": back.reshape(-1), "j": J[lv[at]], "w": K[lv[at]], "picture": pic, "color": mat["color"], "both": mat["both"], "cut": cut})
    rig = hero.skeleton.rig
    other_formats.skinned(out, blend.stem, rig.names, rig.parent, blender_link._mats(rig.rest_wp, rig.rest_wq), meshes)
