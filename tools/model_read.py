"""Reads any GLB, FBX, OBJ, BLEND and so on into one form, with its pictures, surfaces and weights. What only Blender can read goes through Blender first."""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import struct
import subprocess
import tempfile
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import numpy as np
from PIL import Image

from app.universal_glb import _TYPE_COUNTS, M_GLTF_TO_S2, _read_accessor, _trs_to_mat4, AssetPrimitive, BoneDef, LoadedAsset, RigSkeleton
from tools import blender_link, cache_care, taunt_studio_pipeline as pipe
from model_base import _Damaged, _err, _nearest, _thin, material_slug, parts


_TO_GLB_HEAD = blender_link.NO_MAP + r"""
import bpy, sys, re, os
src, out = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = src.rsplit(".", 1)[-1].lower()
if ext == "blend":
    bpy.ops.wm.open_mainfile(filepath=src)
    leave_map()
    for o in [o for o in bpy.data.objects if "dms_actor" in o]: bpy.data.objects.remove(o)  # heroes on a stage
elif ext == "fbx": bpy.ops.import_scene.fbx(filepath=src, use_anim=False)
elif ext == "obj": bpy.ops.wm.obj_import(filepath=src)
elif ext == "stl": bpy.ops.wm.stl_import(filepath=src)
elif ext == "ply": bpy.ops.wm.ply_import(filepath=src)
else: bpy.ops.import_scene.gltf(filepath=src)
"""
_EXPORT_OPEN_BLEND = r"""
SOLID = {"MESH", "CURVE", "SURFACE", "FONT", "META"}
def faces(o):
    if o.type not in SOLID: return False
    if o.type == "MESH" and o.data.polygons: return True
    try: return bool(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().polygons)
    except RuntimeError: return False
if not any(faces(o) for o in bpy.data.objects): raise SystemExit("NOMESH")

# What the pictures come from, and which are missing. One that lies beside the file now is taken from there
gone = {}
for im in bpy.data.images:
    if im.source not in {"FILE", "TILED", "SEQUENCE"} or not im.users: continue
    if im.packed_file: continue
    f = bpy.path.abspath(im.filepath, library=im.library)
    name = os.path.basename(im.filepath.replace("\\", "/")) or im.name
    if not os.path.isfile(f) and not im.library:
        near = next((x for x in (os.path.join(os.path.dirname(src), d, name) for d in ("", "textures", "Textures")) if os.path.isfile(x)), None)
        if near:
            im.filepath = f = near
            im.reload()
    if os.path.isfile(f): print("DMS_PIC\t" + os.path.abspath(f))
    else: gone[im] = name

def upstream(sock, seen):
    # the picture nodes behind a socket, nearest first
    todo, found = [l.from_node for l in sock.links], []
    while todo:
        n = todo.pop(0)
        if n in seen: continue
        seen.add(n)
        if n.type == "TEX_IMAGE" and n.image: found.append(n)
        if n.type == "GROUP" and n.node_tree:
            todo += [x for x in n.node_tree.nodes if x.type == "GROUP_OUTPUT"]
        todo += [l.from_node for i in n.inputs for l in i.links]
    return found

# Where a missing picture was used: in which material, on which object, and what for
SLOTS = (("Base Color", "colour"), ("Color", "colour"), ("Normal", "bumps"), ("Roughness", "shine"), ("Metallic", "metal"), ("Emission Color", "glow"), ("Emission", "glow"), ("Alpha", "holes"))
def used_for(m, im):
    for n in m.node_tree.nodes if m.node_tree else ():
        if n.type.startswith("BSDF") or n.type == "EMISSION":
            for key, what in SLOTS:
                if key in n.inputs and any(t.image == im for t in upstream(n.inputs[key], set())): return what
    return "other"
for im, name in gone.items():
    print("DMS_GONE\t" + name)
    for m in bpy.data.materials:
        if not m.node_tree or not any(t.image == im for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL" for i in n.inputs for t in upstream(i, set())): continue
        for o in bpy.data.objects:
            if o.type in SOLID and any(s.material == m for s in o.material_slots):
                print("DMS_LOST\t" + "\t".join((name, m.name, o.name, used_for(m, im))))

# A colour made by nodes (noise, a ramp, a tinted picture) becomes a picture of its own
SIMPLE = {"TEX_IMAGE", "RGB", "VERTEX_COLOR", "ATTRIBUTE"}
def made_by_nodes(m):
    if not m or not m.node_tree: return None
    end = next((n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if end is None or not end.inputs["Surface"].links: return None
    b = end.inputs["Surface"].links[0].from_node
    s = b.inputs["Base Color"] if b.type == "BSDF_PRINCIPLED" else b.inputs["Color"] if b.type in {"BSDF_DIFFUSE", "EMISSION", "BSDF_TOON"} else None
    if s is None or not s.links or s.links[0].from_node.type in SIMPLE: return None
    n = s.links[0].from_node  # the points' colours times one plain colour: the file can hold that as it is
    if n.type == "MIX" and not ("Alpha" in b.inputs and b.inputs["Alpha"].links) and getattr(n, "blend_type", "") == "MULTIPLY":
        into = [l.from_node for i in n.inputs for l in i.links]
        if len(into) == 2 and {x.type for x in into} == {"VERTEX_COLOR", "TEX_IMAGE"} and all(max(x.image.size) <= 4 for x in into if x.type == "TEX_IMAGE" and x.image): return None
    return end, b, s

def bake(o):
    view, me = bpy.context.view_layer, o.data
    slots = [(i, s.material) for i, s in enumerate(o.material_slots) if made_by_nodes(s.material) and any(p.material_index == i for p in me.polygons)]
    if not slots: return
    if me.users > 1:
        me = o.data = me.copy()
    old = next((l for l in me.uv_layers if l.active_render), None)
    pics = {i: upstream(made_by_nodes(m)[2], set()) for i, m in slots}
    if old is not None and me.uv_layers.active is not old: me.uv_layers.active = old
    flat = [0.0] * (2 * len(me.loops))
    if old is not None: old.data.foreach_get("uv", flat)
    fits = old is not None and all(pics.values()) and flat and min(flat) > -0.01 and max(flat) < 1.01
    uv = old if fits else me.uv_layers.new(name="dms_baked")  # on the picture's own map, the bumps stay where they are
    if uv is None: raise RuntimeError("no room for another UV map")
    name, first = uv.name, old.name if old is not None else ""  # adding a layer moves the others in memory
    for x in view.objects: x.select_set(False)
    view.objects.active = o
    o.select_set(True)
    me.uv_layers.active = me.uv_layers[name]
    if not fits:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.01)
        bpy.ops.object.mode_set(mode="OBJECT")
    todo = []
    for i, _m in slots:
        m = o.material_slots[i].material = _m.copy()
        nt = m.node_tree
        end, b, s = made_by_nodes(m)
        size = max([512, *(min(2048, max(p.image.size)) for p in pics[i])])
        im = bpy.data.images.new("baked_" + m.name, size, size)
        glow, t, at = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeUVMap")
        at.uv_map, t.image = name, im
        nt.links.new(at.outputs[0], t.inputs[0])
        shader = end.inputs["Surface"].links[0].from_socket
        nt.links.new(s.links[0].from_socket, glow.inputs["Color"])
        nt.links.new(glow.outputs[0], end.inputs["Surface"])
        nt.nodes.active = t
        todo.append((m, nt, end, b, s, t, glow, shader))
    # materials that are not baked need a target too, or the baker complains
    spare = bpy.data.images.new("dms_spare", 8, 8)
    extra = []
    for k in range(len(o.material_slots)):
        q = o.material_slots[k].material
        if q and q.node_tree and all(q is not x[0] for x in todo):
            z = q.node_tree.nodes.new("ShaderNodeTexImage"); z.image = spare; q.node_tree.nodes.active = z; extra.append((q.node_tree, z))
    done = False
    try:
        bpy.ops.object.bake(type="EMIT", margin=8, use_clear=True)
        done = True
    finally:
        for nt, z in extra: nt.nodes.remove(z)
        for m, nt, end, b, s, t, glow, shader in todo:
            nt.links.new(shader, end.inputs["Surface"])
            nt.nodes.remove(glow)
            if done:
                t.image.pack()
                if b.type == "BSDF_PRINCIPLED": nt.links.new(t.outputs["Color"], s)
                else:
                    new = nt.nodes.new("ShaderNodeBsdfPrincipled")
                    nt.links.new(t.outputs["Color"], new.inputs["Base Color"])
                    nt.links.new(new.outputs[0], end.inputs["Surface"])
        if first:
            me.uv_layers[first].active_render = True

todo = [o for o in bpy.context.view_layer.objects if o.type == "MESH" and o.visible_get() and any(made_by_nodes(s.material) for s in o.material_slots)]
if todo:
    try:
        sc = bpy.context.scene
        sc.render.engine, sc.cycles.samples, sc.cycles.device = "CYCLES", 1, "CPU"
        sc.render.bake.use_selected_to_active = False
    except Exception as exc:
        print("bake", exc); todo = []
for o in todo:
    was = [s.material for s in o.material_slots]
    try: bake(o)
    except Exception as exc:
        print("bake", o.name, exc)
        if bpy.context.mode != "OBJECT": bpy.ops.object.mode_set(mode="OBJECT")
        for s, m in zip(o.material_slots, was): s.material = m
        for m in was:
            if made_by_nodes(m): print("DMS_SIMPLE\t" + m.name)

# The exporter only understands a picture plugged straight into a Principled shader; make every other material look like that
for m in bpy.data.materials:
    if not m.node_tree: continue
    nt = m.node_tree
    end = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if end is None or not end.inputs["Surface"].links: continue
    bsdf = end.inputs["Surface"].links[0].from_node
    base = bsdf.inputs["Base Color"] if bsdf.type == "BSDF_PRINCIPLED" else None
    if base and (not base.links or base.links[0].from_node.type == "TEX_IMAGE"): continue
    pics = upstream(base or end.inputs["Surface"], set())
    pic = next((n for n in pics if not re.search(r"norm|nrm|rough|metal|spec|height|bump|mask|matcap|_ao|_n\b|_r\b", n.image.name, re.I)), pics[0] if pics else None)
    col = next((i.default_value[:] for n in [bsdf, *nt.nodes] for i in n.inputs if i.type == "RGBA" and not i.links and "olor" in i.name), (0.8, 0.8, 0.8, 1.0))
    if base is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs[0], end.inputs["Surface"])
        base = bsdf.inputs["Base Color"]
        base.default_value = col
    if pic:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = pic.image
        nt.links.new(t.outputs["Color"], base)

shown = ext == "blend" and any(o.type in SOLID and o.visible_get() for o in bpy.context.view_layer.objects)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_animations=False, export_yup=True, export_morph=False, export_apply=True,
                          export_influence_nb=8, export_vertex_color="ACTIVE", use_visible=shown)
"""
_TO_GLB = _TO_GLB_HEAD + _EXPORT_OPEN_BLEND
_NEEDS_BLENDER = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_meshopt_compression"}


def _open_gltf(path: Path) -> tuple[dict[str, Any], bytes]:
    """The JSON and one joined data block of a .glb or .gltf, with everything it keeps in other files pulled in. A picture that is not there leaves its name in "extras"."""
    raw, blob = path.read_bytes(), b""
    if path.suffix.lower() == ".gltf":
        g = json.loads(raw.decode("utf-8-sig"))
    else:
        if raw[:4] != b"glTF" or len(raw) < 20:
            raise _Damaged("it isn't a GLB file")
        if struct.unpack_from("<I", raw, 4)[0] != 2:
            raise _Damaged("it is an old GLB version")
        pos, g = 12, None
        while pos + 8 <= len(raw):
            n, kind = struct.unpack_from("<I4s", raw, pos)
            if pos + 8 + n > len(raw):
                raise _Damaged("the file is cut off")
            if kind == b"JSON" and g is None:
                g = json.loads(raw[pos + 8:pos + 8 + n].decode("utf-8"))
            elif kind == b"BIN\0" and not blob:
                blob = raw[pos + 8:pos + 8 + n]
            pos += 8 + n
        if g is None:
            raise _Damaged("it has no content")

    def outside(uri: str) -> bytes | None:
        if uri.startswith("data:"):
            return base64.b64decode(uri.split(",", 1)[1])
        f = path.parent / unquote(uri).replace("\\", "/")
        f = f if f.is_file() else path.parent / f.name
        return f.read_bytes() if f.is_file() else None

    parts, at, size = [], [], 0
    for i, b in enumerate(g.get("buffers") or []):
        d = outside(b["uri"]) if "uri" in b else blob if i == 0 else None
        if d is None:
            raise _err(f"{path.name} is only part of a model: it needs {unquote(b.get('uri', 'its .bin file'))} next to it.\n"
                       "Import it from its original folder, or export the model as a single .glb file.")
        d += b"\0" * (-len(d) % 4)
        parts.append(d)
        at.append(size)
        size += len(d)
    for v in g.get("bufferViews") or []:
        v["byteOffset"], v["buffer"] = v.get("byteOffset", 0) + at[v.get("buffer", 0)], 0
    for im in g.get("images") or []:
        if "uri" not in im:
            continue
        uri = im.pop("uri")
        if (d := outside(uri)) is None:
            im["extras"] = {"dms_gone": Path(unquote(uri).replace("\\", "/")).name}
        else:
            im["bufferView"] = len(g.setdefault("bufferViews", []))
            g["bufferViews"].append({"buffer": 0, "byteOffset": size, "byteLength": len(d)})
            d += b"\0" * (-len(d) % 4)
            parts.append(d)
            size += len(d)
    return g, b"".join(parts)


def _write_glb(g: dict[str, Any], blob: bytes, out: Path) -> None:
    g["buffers"] = [{"byteLength": len(blob)}]
    for im in g.get("images") or []:
        if "mimeType" not in im and "bufferView" in im:
            im["mimeType"] = "image/png" if blob[g["bufferViews"][im["bufferView"]]["byteOffset"]:][:4] == b"\x89PNG" else "image/jpeg"
    j = json.dumps(g).encode()
    j += b" " * (-len(j) % 4)
    out.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(j) + len(blob), len(j), b"JSON") + j + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def glb_cache_target(src: Path) -> Path:
    """The cached GLB path `to_glb` uses for `src`."""
    import modkit
    st = src.stat()
    ext = src.suffix.lower()
    beside = [(f.name, f.stat().st_mtime_ns) for f in sorted(src.parent.iterdir()) if f.suffix.lower() in (".png", ".tga", ".jpg", ".jpeg", ".bmp")] if ext in (".smd", ".dmx") else ""
    key = hashlib.sha1(f"{src.resolve()}|{st.st_size}|{st.st_mtime_ns}|{_TO_GLB}{_FORM}{beside}".encode()).hexdigest()[:16]
    return modkit.CACHE / "models" / f"{key}.glb"


def write_glb_note(out: Path, log: str) -> None:
    """Save the sidecar JSON recording texture paths and any missing/simplified materials from a Blender export log."""
    said = lambda k: list(dict.fromkeys(ln.split("\t", 1)[1].strip() for ln in log.splitlines() if ln.startswith(k + "\t")))  # noqa: E731
    out.with_suffix(".json").write_text(json.dumps({"pictures": [[f, *_state(Path(f))] for f in said("DMS_PIC")], "gone": said("DMS_GONE"), "lost": [ln.split("\t") for ln in said("DMS_LOST")], "simple": said("DMS_SIMPLE")}), encoding="utf-8")


def to_glb(src: Path, blender: str) -> Path:
    """Any supported model file as one self-contained GLB; other formats go through Blender once and are cached."""
    import modkit
    ext = src.suffix.lower()
    if ext not in (".glb", ".gltf", ".fbx", ".obj", ".blend", ".stl", ".ply", ".smd", ".dmx"):
        raise _err(f"{ext or 'This file'} models are not supported. Use GLB, FBX, OBJ, GLTF, SMD, DMX or BLEND.")
    if not src.is_file():
        raise _err(f"{src.name} is missing. Import it again.")
    st = src.stat()
    if not st.st_size:
        raise _err(f"{src.name} is empty. Export it again.")
    beside = [(f.name, f.stat().st_mtime_ns) for f in sorted(src.parent.iterdir()) if f.suffix.lower() in (".png", ".tga", ".jpg", ".jpeg", ".bmp")] if ext in (".smd", ".dmx") else ""
    key = hashlib.sha1(f"{src.resolve()}|{st.st_size}|{st.st_mtime_ns}|{_TO_GLB}{_FORM}{beside}".encode()).hexdigest()[:16]
    out = modkit.CACHE / "models" / f"{key}.glb"
    note = out.with_suffix(".json")
    if out.exists() and (ext == ".gltf" or note.exists()) and not _repainted(out, src):
        cache_care.touch(out)
        cache_care.touch(note)
        return out
    tmp = out.with_name(f"{key}_{uuid.uuid4().hex[:6]}.glb")
    if ext in (".smd", ".dmx"):
        from tools import other_formats
        lost = other_formats.smd_model(src, tmp) if ext == ".smd" else other_formats.dmx_model(src, tmp)
        out.with_suffix(".json").write_text(json.dumps({"lost": lost}), encoding="utf-8")
        os.replace(tmp, out)
        return out
    if ext in (".glb", ".gltf"):
        g, blob = _open_gltf(src)
        if not _NEEDS_BLENDER & set(g.get("extensionsUsed") or []):
            if ext == ".glb":
                return src
            out.parent.mkdir(parents=True, exist_ok=True)
            _write_glb(g, blob, tmp)
            os.replace(tmp, out)
            return out
    if not blender or not Path(blender).exists():
        raise _err(f"Reading {'this compressed' if ext in ('.glb', '.gltf') else ext} {'file' if ext in ('.glb', '.gltf') else 'files'} needs Blender (free). "
                   "Set its path in Settings, or export the model as plain .glb instead.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dms_model_") as folder:
        script = Path(folder) / "convert.py"
        script.write_text(_TO_GLB, encoding="utf-8")
        log = pipe.run_blender(blender, script, src, tmp)
    if not tmp.exists():
        if "NOMESH" in log:
            raise _err(f"{src.name} has no 3D mesh in it" + (". Export it again." if ext in (".obj", ".stl", ".ply") else ". If it only holds an animation, import it on the Animations page. Otherwise unhide your model in Blender and save again."))
        raise _err(pipe.blender_problem(src, log))
    write_glb_note(out, log)
    os.replace(tmp, out)
    return out


_FORM = 4

_UNPACK = """import sys, zstandard
with open(sys.argv[1], "rb") as f, zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True) as r, open(sys.argv[2], "wb") as out:
    while part := r.read(1 << 20):
        out.write(part)
"""


def _unpacked(src: Path, blender: str, to: Path) -> bool:
    """Writes the plain form of a .blend that is compressed with zstd. Python 3.12 can't read those, but the Python inside Blender can, and it starts at once."""
    exe = next(iter(sorted(Path(blender).parent.glob("*/python/bin/python.exe"), reverse=True)), None) if blender else None
    if exe is None:
        return False
    try:
        return subprocess.run([str(exe), "-I", "-c", _UNPACK, str(src), str(to)], capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@lru_cache(maxsize=16)
def _blend_kinds(src: Path, _stamp: tuple[int, ...], blender: str) -> frozenset[str] | None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        plain = Path(tmp) / "plain.blend"
        found = blend_holds(plain) if _unpacked(src, blender, plain) else None
    return None if found is None else frozenset(found)


def blend_holds(src: Path, blender: str = "") -> set[str] | None:
    """The kinds of data in a Blender file, such as "ME" (mesh), "AR" (armature) and "AC" (animation), read without starting Blender. None: it can't be"""
    out: set[str] = set()
    try:
        with src.open("rb") as raw:
            start = raw.read(4)
        if start == b"\x28\xb5\x2f\xfd":
            kinds = _blend_kinds(src, tuple(_state(src)), blender)
            return None if kinds is None else set(kinds)
        packed = start[:2] == b"\x1f\x8b"
        with (gzip.open(src, "rb") if packed else src.open("rb")) as f:
            head = f.read(12)
            if head[:7] != b"BLENDER":
                return None
            new = head[7:9].isdigit()
            wide, order = new or head[7:8] == b"-", "<" if new or head[8:9] == b"v" else ">"
            f.seek(17 if new else 12)
            size = 32 if new else 24 if wide else 20
            while len(block := f.read(size)) == size:
                code = block[:4].rstrip(b"\0").decode("latin-1")
                if code == "ENDB":
                    return out
                out.add(code)
                f.seek(struct.unpack_from("<q", block, 16)[0] if new else struct.unpack_from(order + "I", block, 4)[0], 1)
    except (OSError, EOFError, ValueError, struct.error, zlib.error):
        pass
    return None


def _state(f: Path) -> list[int]:
    try:
        return [(st := f.stat()).st_size, st.st_mtime_ns]
    except OSError:
        return [0, 0]


def _about(glb: Path) -> dict[str, Any]:
    try:
        return json.loads(glb.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _repainted(glb: Path, src: Path) -> bool:
    """A picture lying next to the model file is another one now, or one that was missing has come."""
    d = _about(glb)
    if src.suffix.lower() == ".gltf":
        lost = [x[0] for x in _in_glb(glb)[0]]
    else:
        lost = d.get("gone") or []
    return any(_state(Path(f)) != was for f, *was in d.get("pictures") or []) or any((src.parent / sub / n).is_file() for n in lost for sub in ("", "textures"))


def _in_glb(glb: Path) -> tuple[list[list[str]], list[list[str]], dict[str, str]]:
    """What a GLB says about its looks: pictures that are not there, as in the note beside it, [material, mesh] of those that never had one, and the plain"""
    try:
        with glb.open("rb") as f:
            n = struct.unpack("<4sIII4s", f.read(20))[3]
            g = json.loads(f.read(n))
    except (OSError, ValueError, struct.error):
        return [], [], {}
    images, textures, listed = g.get("images") or [], g.get("textures") or [], g.get("materials") or []
    lost: list[list[str]] = []
    plain: list[list[str]] = []
    tone: dict[str, str] = {}
    seen = set()
    nodes: dict[int, str] = {}
    for x in g.get("nodes") or []:
        if "mesh" in x:
            nodes.setdefault(x["mesh"], x.get("name") or "")

    def gone(t: dict[str, Any] | None) -> str:
        """The name of the picture behind this slot when it isn't in the file."""
        i = textures[t["index"]].get("source") if t and t.get("index", -1) < len(textures) else None
        im = images[i] if i is not None and i < len(images) else {}
        return "" if "bufferView" in im else (im.get("extras") or {}).get("dms_gone") or (Path(unquote(uri)).name if not (uri := im.get("uri", "data:")).startswith("data:") and not (glb.parent / unquote(uri)).is_file() else "")

    for i, mesh in enumerate(g.get("meshes") or []):
        name = str(mesh.get("name") or nodes.get(i) or f"mesh {i + 1}")
        for p in mesh.get("primitives") or []:
            k = p.get("material")
            if (i, k) in seen:
                continue
            seen.add((i, k))
            m = listed[k] if k is not None and k < len(listed) else {}
            pbr, old = m.get("pbrMetallicRoughness") or {}, (m.get("extensions") or {}).get("KHR_materials_pbrSpecularGlossiness") or {}
            base = pbr.get("baseColorTexture") or old.get("diffuseTexture")
            called = m.get("name") or (f"material {k + 1}" if k is not None else "")
            tone[called] = _colour(pbr.get("baseColorFactor") or old.get("diffuseFactor"))
            for t, what in ((base, "colour"), (m.get("normalTexture"), "bumps"), (pbr.get("metallicRoughnessTexture"), "shine"), (m.get("emissiveTexture"), "glow")):
                if pic := gone(t):
                    lost.append([pic, called, name, what])
            if not base and "COLOR_0" not in (p.get("attributes") or {}):
                plain.append([called, name])
    return lost, plain, tone


def _colour(c: list[float] | None) -> str:
    """New materials are white, in Blender light grey."""
    c = [1.0] * 3 if c is None else [float(x) for x in c[:3]]
    return "white" if min(c) > 0.95 else "light grey" if max(c) - min(c) < 0.02 and 0.55 < c[0] else ""


def lost_looks(src: Path, blender: str) -> str:
    """What of the model's colours did not arrive, for the user; "" when all did. For files that `to_glb` has read."""
    glb = to_glb(src, blender)
    d, (lost, plain, tone), out = _about(glb), _in_glb(glb), []
    few = lambda names: ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")  # noqa: E731
    lost = [x for x in lost + (d.get("lost") or []) if x[3] != "other"]
    colour, rest = ([x for x in lost if (x[3] == "colour") == c and x[3] != "game"] for c in (True, False))
    spot = lambda x: f"\"{x[1]}\" on the part {x[2]}" if x[1] else f"the part {x[2]}"  # noqa: E731
    beside = "with its pictures beside it" + (", or use File > External Data > Pack Resources in Blender first" if src.suffix.lower() == ".blend" else "")
    if colour:
        now = {tone.get(x[1], "") for x in colour}
        look = f"plain {now.pop()}" if len(now) == 1 and "" not in now else "in one plain colour"
        one = len(colour) == 1
        out.append((f"{spot(colour[0])[:1].upper()}{spot(colour[0])[1:]} has no picture, because {colour[0][0]} was not found. It is {look} for now. " if one else
                    f"{len(colour)} places have no picture, because the files were not found: {few([f'{spot(x)} ({x[0]})' for x in colour])}. They are {look} for now. ")
                   + f"Pick the part and choose a picture, or import the file again {beside}.")
    if rest:
        what = {"bumps": "bumps", "shine": "shine", "metal": "metal", "glow": "glow", "holes": "see-through spots"}
        out.append(f"{'This picture was' if len(rest) == 1 else 'These pictures were'} not found either: " * bool(colour) + f"{'This picture was' if len(rest) == 1 else 'These pictures were'} not found: " * (not colour)
                   + few([f"{x[0]}, for the {what.get(x[3], 'look')} of {spot(x)}" for x in rest]) + f". The colours are not touched by it. To have {'it' if len(rest) == 1 else 'them'} too, import the file again {beside}.")
    if known := list(dict.fromkeys(x[1] for x in lost if x[3] == "game")):
        out.append(f"The file only has the names of these materials of the game: {few(known)}. On the hero they belong to they look as always. Elsewhere they are plain white until you choose a picture.")

    done = {x[1] for x in lost if x[3] in ("colour", "game")}
    never = [x for x in plain if x[0] not in done and (tone.get(x[0]) or src.suffix.lower() != ".glb")]
    if never:
        names = list(dict.fromkeys(f"\"{x[0]}\"" if x[0] else f"the part {x[1]}" for x in never))
        out.append(f"No picture is in the file for {few(names)}, so {'it shows' if len(names) == 1 else 'they show'} one plain colour. That is fine, and you can choose a picture at any time.")
    if simple := d.get("simple"):
        out.append(f"These materials are too complicated to bring over whole: {few(simple)}.")
    return " ".join(out)


def _compact(p: AssetPrimitive) -> AssetPrimitive:
    """Without the points no triangle uses. Some files keep one long list of points for all their pieces, and each would count it whole."""
    p.painted = getattr(p, "painted", None)
    used, idx = np.unique(p.indices, return_inverse=True)
    if len(used) != len(p.v_rest):
        for k in ("v_rest", "n_rest", "uvs", "joint_indices", "joint_weights", "vcolors", "painted"):
            if (x := getattr(p, k, None)) is not None:
                setattr(p, k, np.ascontiguousarray(x[used]))
        p.indices = idx.reshape(-1).astype(np.uint32)
    return p


def load_source(src: Path, blender: str) -> LoadedAsset:
    try:
        a = _read_glb(to_glb(src, blender), f"import::{src}")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error, np.linalg.LinAlgError, RecursionError) as exc:
        why = f" ({exc})" if isinstance(exc, _Damaged) else ""
        raise _err(f"{src.name} is damaged or uses features this editor can't read{why}. Export it again as plain .glb.") from exc
    except OSError as exc:
        raise _err(f"{src.name} could not be opened ({exc.strerror or exc}).") from None
    if not a.primitives:
        raise _err(f"{src.name} has no 3D mesh in it. If it only holds an animation, import it on the Animations page.")
    return a


def _accessor(g: dict[str, Any], blob: bytes, i: int) -> np.ndarray:
    acc = g["accessors"][i]
    if "sparse" not in acc and "bufferView" in acc:
        return _read_accessor(g, blob, i)
    kind = {k: acc[k] for k in ("type", "componentType", "normalized") if k in acc}
    one = lambda a: _read_accessor({**g, "accessors": [a]}, blob, 0)  # noqa: E731
    out = np.array(one({**kind, "count": acc["count"], "bufferView": acc["bufferView"], "byteOffset": acc.get("byteOffset", 0)})) if "bufferView" in acc else \
        np.zeros((acc["count"], _TYPE_COUNTS[acc["type"]]), np.float32)
    if sp := acc.get("sparse"):
        out[one({"type": "SCALAR", "count": sp["count"], **sp["indices"]}).astype(int)] = one({**kind, "count": sp["count"], **sp["values"]})
    return out


def _vmat(m: dict[str, Any]) -> tuple[str, float] | None:
    """(the game's material this one was unpacked from, where its holes begin), as the unpacker notes it in a GLB. Blender keeps the note."""
    note = (m.get("extras") or {}).get("vmat")
    name = note.get("Name") if isinstance(note, dict) else None
    return (name, float(m.get("alphaCutoff", 0.5))) if isinstance(name, str) and name.endswith(".vmat") else None


def _picture(g: dict[str, Any], blob: bytes, tex: int, limit: int = 2048) -> tuple[Image.Image, Image.Image] | None:
    """Colour and alpha of a texture, apart: many game textures keep a mask in alpha, which must not darken the colour."""
    t = g["textures"][tex]
    src = t.get("source", (t.get("extensions") or {}).get("EXT_texture_webp", {}).get("source"))
    img = g["images"][src] if src is not None else {}
    if "bufferView" not in img:
        return None
    v = g["bufferViews"][img["bufferView"]]
    try:
        im = Image.open(io.BytesIO(blob[v["byteOffset"]:v["byteOffset"] + v["byteLength"]]))
        if im.mode.startswith("I"):
            im = Image.fromarray((np.asarray(im) >> 8).astype(np.uint8))
        im = im.convert("RGBA")
    except Exception:
        return None
    size = tuple(max(1, round(s * min(1, limit / max(im.size)))) for s in im.size)
    rgb, a = im.convert("RGB"), im.getchannel("A")
    return (rgb, a) if size == im.size else (rgb.resize(size, Image.Resampling.BILINEAR), a.resize(size, Image.Resampling.BILINEAR))


def surface_of(g: dict[str, Any], blob: bytes, m: dict[str, Any]) -> dict[str, Any]:
    """Bumps, shine and glow of a GLB material: {"normal", "rough", "metal", "ao": picture or number, "glow": (picture of its colour, strength)}."""
    pbr, ext = m.get("pbrMetallicRoughness") or {}, m.get("extensions") or {}
    old = ext.get("KHR_materials_pbrSpecularGlossiness") or {}
    lies = lambda t: (t.get("texCoord", 0), json.dumps((t.get("extensions") or {}).get("KHR_texture_transform") or {}, sort_keys=True))  # noqa: E731
    first = next((t for t in (pbr.get("baseColorTexture"), old.get("diffuseTexture")) if t), None)

    def picture(t: dict[str, Any] | None) -> np.ndarray | None:
        if not t or first and lies(t) != lies(first) or not first and lies(t) != (0, "{}"):
            return None
        got = _picture(g, blob, t["index"])
        return np.asarray(got[0]) if got else None

    out: dict[str, Any] = {}
    if (a := picture(m.get("normalTexture"))) is not None:
        n = a.astype(np.float32) / 127.5 - 1
        n[..., :2] *= float(m["normalTexture"].get("scale", 1.0))
        n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
        out["normal"] = ((n + 1) * 127.5 + 0.5).astype(np.uint8)
    both = picture(pbr.get("metallicRoughnessTexture"))
    metal, rough = pbr.get("metallicFactor"), pbr.get("roughnessFactor")
    if both is not None:
        out["rough"] = (both[..., 1] * min(1.0, float(1.0 if rough is None else rough))).astype(np.uint8)
        out["metal"] = (both[..., 2] * min(1.0, float(1.0 if metal is None else metal))).astype(np.uint8)
        if not both[..., 1:].any():
            out["rough"], out["metal"] = 0.8, 0.0
    else:
        out["rough"] = float(rough if rough is not None else 1 - old["glossinessFactor"] * 0.8 if "glossinessFactor" in old else 0.8)
        out["metal"] = float(metal or 0.0)
    if (a := picture(m.get("occlusionTexture"))) is not None:
        k = float(m["occlusionTexture"].get("strength", 1.0))
        out["ao"] = (255 - (255 - a[..., 0].astype(np.float32)) * k).astype(np.uint8)
    factor = np.clip(np.array(m.get("emissiveFactor") or [0, 0, 0], np.float32), 0, 1)
    if factor.max() > 0.004:
        a = picture(m.get("emissiveTexture"))
        if a is None and m.get("emissiveTexture"):
            return out
        a = np.full((4, 4, 3), 255, np.uint8) if a is None else a
        a = (((a / 255.0) ** 2.2 * factor) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)
        if a.max() > 8:
            out["glow"] = (a, float((ext.get("KHR_materials_emissive_strength") or {}).get("emissiveStrength", 1.0)))
    return out


def glowing(rgb: np.ndarray, glow: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(colour picture, how much each spot glows). The game lets a spot glow in its own colour, so that colour is taken over there."""
    a = np.asarray(Image.fromarray(glow).resize((rgb.shape[1], rgb.shape[0]), Image.Resampling.BILINEAR), np.float32)
    top = a.max(axis=2, keepdims=True)
    k = np.clip(top / 255 * 1.5, 0, 1)
    return (rgb * (1 - k) + a * (255 / np.maximum(top, 1)) * k + 0.5).astype(np.uint8), top[..., 0].astype(np.uint8)


def _smooth_normals(v: np.ndarray, tri: np.ndarray) -> np.ndarray:
    _u, at = np.unique(np.round(v, 4), axis=0, return_inverse=True)
    at, c = at.reshape(-1), v[tri]
    f, out = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), np.zeros((len(_u), 3))
    for k in range(3):
        np.add.at(out, at[tri[:, k]], f)
    return out[at]


def _paint(v: list[np.ndarray], tri: np.ndarray, col: np.ndarray) -> tuple[list[np.ndarray], np.ndarray, np.ndarray, tuple[int, int, bytes]]:
    """Turn vertex colours into a small palette picture: every triangle gets one flat colour of it."""
    c = np.clip(col[tri].mean(1), 0, 1) ** (1 / 2.2)
    for bits in (8, 6, 5, 4):
        q = np.round(c * (2 ** bits - 1)).astype(int)
        cells, face = np.unique(q, axis=0, return_inverse=True)
        if len(cells) <= 4096:
            break
    side = 2 ** int(np.ceil(np.log2(max(1, len(cells)) ** 0.5)))
    im = np.zeros((side * side, 4), np.uint8)
    im[:, 3] = 255
    im[:len(cells), :3] = np.round(cells * 255 / (2 ** bits - 1))
    im = im.reshape(side, side, 4).repeat(8, 0).repeat(8, 1)
    pair, new = np.unique(tri.astype(np.int64) * len(cells) + face.reshape(-1, 1), return_inverse=True)
    cell = pair % len(cells)
    return [x[pair // len(cells)] for x in v], new.reshape(-1, 3), np.stack([(cell % side + 0.5) / side, (cell // side + 0.5) / side], 1), (side * 8, side * 8, im.tobytes())


def _read_glb(path: Path, key: str) -> LoadedAsset:
    """Any GLB as the shape its maker sees in the bind pose, in game units: Z up, inches, +X forward."""
    g, blob = _open_gltf(path)
    nodes, skins = g.get("nodes") or [], g.get("skins") or []
    up = [-1] * len(nodes)
    for i, n in enumerate(nodes):
        for c in n.get("children") or []:
            up[c] = i
    order, todo = [], [i for i, p in enumerate(up) if p < 0]
    kids: dict[int, list[int]] = {}
    for i, p in enumerate(up):
        kids.setdefault(p, []).append(i)
    while todo:
        order.append(i := todo.pop())
        todo += kids.get(i, [])
    world: dict[int, np.ndarray] = {}
    for i in order:
        world[i] = (world[up[i]] if up[i] >= 0 else M_GLTF_TO_S2) @ _trs_to_mat4(nodes[i])

    def above(i: int, among: Any) -> int:
        while i >= 0 and i not in among:
            i = up[i]
        return i


    bind: dict[int, np.ndarray] = {}
    place: dict[int, np.ndarray] = {}
    rank = {n: i for i, n in enumerate(order)}
    for s in sorted(range(len(skins)), key=lambda s: -len(skins[s]["joints"])):
        js = skins[s]["joints"]
        inv = np.tile(np.eye(4), (len(js), 1, 1))
        if "inverseBindMatrices" in skins[s]:
            inv = _accessor(g, blob, skins[s]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(np.float64)
        k = next((k for k, j in enumerate(js) if j in bind), None)
        if k is None:
            k = min(range(len(js)), key=lambda k: rank[js[k]])
            top = above(js[k], bind)
            here = bind[top] @ np.linalg.inv(world[top]) @ world[js[k]] if top >= 0 else world[js[k]]
        else:
            here = bind[js[k]]
        place[s] = here @ inv[k]
        for j, m in zip(js, np.linalg.inv(inv)):
            bind.setdefault(j, place[s] @ m)
    joints = [i for i in order if i in bind]
    slot = {n: b for b, n in enumerate(joints)}
    bones = []
    for b, n in enumerate(joints):
        pa = above(up[n], bind)
        at = bind[n][:3, 3] - (bind[pa][:3, 3] if pa >= 0 else 0)
        bones.append(BoneDef(b, nodes[n].get("name") or f"bone_{b}", slot.get(pa, -1), [float(x) for x in at], [0.0, 0.0, 0.0, 1.0]))
    loose_bone = {slot[n] for n in joints if nodes[n].get("name", "").startswith("neutral_bone")}
    skeleton = RigSkeleton(bones or [BoneDef(0, "root", -1, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0])])

    mats, used = [], set()
    listed = g.get("materials") or []
    base = [(m.get("pbrMetallicRoughness") or {}).get("baseColorTexture") or ((m.get("extensions") or {}).get("KHR_materials_pbrSpecularGlossiness") or {}).get("diffuseTexture") for m in listed]
    with ThreadPoolExecutor(4) as pool:
        pics = [pool.submit(_picture, g, blob, t["index"]) if t else None for t in base]
        looks = [pool.submit(surface_of, g, blob, m) for m in listed]
    for i, m in enumerate(listed):
        old = (m.get("extensions") or {}).get("KHR_materials_pbrSpecularGlossiness") or {}
        pbr = m.get("pbrMetallicRoughness") or {}
        tex, factor = pbr.get("baseColorTexture") or old.get("diffuseTexture"), pbr.get("baseColorFactor") or old.get("diffuseFactor") or [1.0] * 4
        name = m.get("name") or f"material_{i + 1}"
        while material_slug(name) in used:
            name += "_2"
        used.add(material_slug(name))
        mats.append({"name": name, "tex": tex, "pic": pics[i].result() if pics[i] else None, "color": tuple(float(c) for c in factor),
                     "alpha": m.get("alphaMode", "OPAQUE"), "cut": float(m.get("alphaCutoff", 0.5)), "both": bool(m.get("doubleSided")), "uv": [],
                     "surface": looks[i].result(), "vmat": _vmat(m)})
    plain = {"name": "default", "tex": None, "pic": None, "color": (0.8, 0.8, 0.8, 1.0), "alpha": "OPAQUE", "cut": 0.5, "both": True, "uv": []}

    out: list[tuple[AssetPrimitive, dict[str, Any]]] = []
    live = set()
    todo = list((g.get("scenes") or [{}])[g.get("scene", 0)].get("nodes") or [])
    while todo:
        live.add(i := todo.pop())
        todo += kids.get(i, [])
    for ni in order:
        nd = nodes[ni]
        if "mesh" not in nd or (live and ni not in live):
            continue
        mesh, skin = g["meshes"][nd["mesh"]], nd.get("skin")
        held = above(ni, bind)
        full = place[skin] if skin is not None else bind[held] @ np.linalg.inv(world[held]) @ world[ni] if held >= 0 else world[ni]
        if abs(np.linalg.det(full[:3, :3])) < 1e-12:
            continue
        nmat, flip = np.linalg.inv(full[:3, :3]), np.linalg.det(full[:3, :3]) < 0
        for pr in mesh.get("primitives") or []:
            at, mode = pr.get("attributes") or {}, pr.get("mode", 4)
            if "POSITION" not in at or mode < 4:
                continue
            v = _accessor(g, blob, at["POSITION"]).astype(np.float64) @ full[:3, :3].T + full[:3, 3]
            if not np.isfinite(v).all():
                raise _Damaged("it has broken vertex positions")
            idx = _accessor(g, blob, pr["indices"]).astype(np.int64) if "indices" in pr else np.arange(len(v))
            if mode == 4:
                tri = idx[:len(idx) // 3 * 3].reshape(-1, 3)
            else:
                k = np.arange(max(0, len(idx) - 2))
                tri = idx[np.stack([k * 0, k + 1, k + 2] if mode == 6 else [k, k + 1 + k % 2, k + 2 - k % 2], 1)]
            if len(tri) and tri.max() >= len(v):
                raise _Damaged("it has broken triangles")
            tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
            if not len(tri):
                continue
            tri = tri[:, ::-1] if flip else tri
            n = _accessor(g, blob, at["NORMAL"]).astype(np.float64) @ nmat if "NORMAL" in at else np.zeros_like(v)
            bad = ~(np.linalg.norm(n, axis=1) > 1e-9)
            if bad.any():
                n[bad] = _smooth_normals(v, tri)[bad]
                n[~(np.linalg.norm(n, axis=1) > 1e-12)] = [0.0, 0.0, 1.0]
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            m = mats[pr["material"]] if pr.get("material") is not None else plain
            uv = None
            if m["tex"]:
                move = (m["tex"].get("extensions") or {}).get("KHR_texture_transform") or {}
                chan = f"TEXCOORD_{move.get('texCoord', m['tex'].get('texCoord', 0))}"
                uv = _accessor(g, blob, at[chan]).astype(np.float64) if chan in at else None
                if uv is not None and move:
                    t = float(move.get("rotation", 0.0))
                    uv = uv * move.get("scale", [1.0, 1.0]) @ np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]]) + move.get("offset", [0.0, 0.0])
            elif "TEXCOORD_0" in at:
                uv = _accessor(g, blob, at["TEXCOORD_0"]).astype(np.float64)
            if skin is not None and "JOINTS_0" in at and "WEIGHTS_0" in at:
                more = [k for k in range(4) if f"JOINTS_{k}" in at and f"WEIGHTS_{k}" in at]
                j = np.concatenate([_accessor(g, blob, at[f"JOINTS_{k}"]).astype(np.int64) for k in more], 1)
                w = np.concatenate([_accessor(g, blob, at[f"WEIGHTS_{k}"]).astype(np.float64) for k in more], 1)
                w = np.where(np.isfinite(w), np.maximum(w, 0.0), 0.0)
                j = np.array([slot[x] for x in skins[skin]["joints"]])[np.where(w > 0, j, 0)]
                w[np.isin(j, list(loose_bone))] = 0.0
                if w.shape[1] > 8:
                    top = np.argsort(-w, axis=1)[:, :8]
                    j, w = np.take_along_axis(j, top, 1), np.take_along_axis(w, top, 1)
            else:
                j, w = np.full((len(v), 1), slot.get(held, 0)), np.full((len(v), 1), 1.0 if held >= 0 or not bones else 0.0)
            painted = _accessor(g, blob, at["_CLOTH_ENABLE"]).astype(np.float32).reshape(-1) if "_CLOTH_ENABLE" in at else None
            pic = None
            if "COLOR_0" in at and (not m["pic"] or max(b - a for a, b in m["pic"][0].getextrema()) <= 3 and (m["alpha"] == "OPAQUE" or m["pic"][1].getextrema()[0] > 250)):
                col = _accessor(g, blob, at["COLOR_0"]).astype(np.float64)[:, :3] * np.array(m["color"][:3])
                if m["pic"]:
                    col = col * (np.array(m["pic"][0].getpixel((0, 0))) / 255) ** 2.2
                if np.ptp(col, axis=0).max() > 0.02 or col.min() < 0.9:
                    (v, n, j, w), tri, uv, pic = _paint([v, n, j, w], tri, col)
            if uv is not None and m["pic"]:
                m["uv"].append(uv[tri])
            name = str(mesh.get("name") or nd.get("name") or f"mesh_{ni}")
            p = AssetPrimitive(f"{name} ({m['name']})", name, m["name"], v, n, None if uv is None else np.ascontiguousarray(uv, np.float32), tri.reshape(-1).astype(np.uint32),
                               j, w, (1.0, 1.0, 1.0, 1.0) if pic else m["color"], pic, "OPAQUE", False)
            p.double_sided = m["both"]
            p.painted = painted if pic is None else None
            p.vmat = m.get("vmat") if "COLOR_0" not in at else None
            p.surface = {k: v for k, v in (m.get("surface") or {}).items() if uv is not None and pic is None or not isinstance(v, (np.ndarray, tuple))} or None
            out.append((p, {**m, "pic": None, "surface": None, "own": True} if pic else m))
    _fill_weights([p for p, _m in out])
    for m in mats:
        glow = (m.get("surface") or {}).get("glow")
        if m["pic"] is None:
            if glow:
                h, w = max(4, glow[0].shape[0]), max(4, glow[0].shape[1])
                flat = (np.clip(np.array(m["color"][:3]), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
                m["rgba"] = (w, h, np.dstack([glowing(np.tile(flat, (h, w, 1)), glow[0])[0], np.full((h, w), 255, np.uint8)]).tobytes())
                m["own"] = True
            continue
        rgb, a = m["pic"]
        if glow:
            rgb = Image.fromarray(glowing(np.asarray(rgb), glow[0])[0])
        im = np.dstack([np.asarray(rgb), np.full((rgb.height, rgb.width), 255, np.uint8)])
        if m["alpha"] != "OPAQUE" and m["uv"]:
            al = np.clip(np.asarray(a) * (0.5 / max(0.01, m["cut"])), 0, 255).astype(np.uint8)
            if _is_cutout(al, np.concatenate(m["uv"]), m["alpha"] == "MASK"):
                im[..., 3], m["cutout"] = al, True
        m["rgba"] = (rgb.width, rgb.height, im.tobytes())
    for p, m in out:
        if m.get("own") and p.surface and "glow" in p.surface:
            p.texture_rgba, p.base_color = m["rgba"], (1.0, 1.0, 1.0, 1.0)
        elif m.get("rgba") and not m.get("own"):
            p.texture_rgba, p.alpha_mode = m["rgba"], "MASK" if m.get("cutout") else "OPAQUE"
        for k, t in (("v_rest", np.float32), ("n_rest", np.float32), ("joint_indices", np.int32), ("joint_weights", np.float32)):
            setattr(p, k, np.ascontiguousarray(getattr(p, k), t))
        p.reach = p.v_rest.min(0), p.v_rest.max(0)
        _compact(p)
    return LoadedAsset(key, skeleton, [p for p, _m in out])


def _is_cutout(alpha: np.ndarray, uv: np.ndarray, sure: bool) -> bool:
    """Is this alpha a hole pattern (hair, lace), or a gloss or metal mask that the exporter took for transparency?"""
    rng = np.random.default_rng(1)
    uv = uv[rng.choice(len(uv), 20000, replace=False)] if len(uv) > 20000 else uv
    p = np.einsum("tsk,tkc->tsc", rng.dirichlet((1, 1, 1), (len(uv), 24)), uv) % 1.0
    h, w = alpha.shape
    solid = (alpha[(p[..., 1] * h).astype(int) % h, (p[..., 0] * w).astype(int) % w] > 127).mean(1)
    clear, mixed = (solid == 0).mean(), ((solid > 0) & (solid < 1)).mean()
    return bool(0.02 < solid.mean() < 0.995 and (sure or mixed > 0.3 * clear))


def _fill_weights(prims: list[AssetPrimitive]) -> None:
    """Vertices without weights, and loose parts next to a rigged body, move with the nearest vertices that have some."""
    good = [p.joint_weights.sum(1) > 1e-4 for p in prims]
    if prims and not all(ok.all() for ok in good) and sum(ok.sum() for ok in good) > 8:
        k = max(p.joint_weights.shape[1] for p in prims)
        pad = lambda x: np.pad(x, ((0, 0), (0, k - x.shape[1])))  # noqa: E731
        hv, hj, hw = (np.concatenate(x) for x in zip(*((p.v_rest[ok], pad(p.joint_indices)[ok], pad(p.joint_weights)[ok]) for p, ok in zip(prims, good))))
        for p, ok in zip(prims, good):
            if not ok.all():
                j, w = _nearest(p.v_rest[~ok].astype(np.float32), *_thin(hv.astype(np.float32), hj, hw), int(hj.max()) + 1)
                p.joint_indices, p.joint_weights = np.pad(pad(p.joint_indices), ((0, 0), (0, max(0, 4 - k)))), np.pad(pad(p.joint_weights), ((0, 0), (0, max(0, 4 - k))))
                p.joint_weights[~ok] = 0.0
                p.joint_indices[~ok, :4], p.joint_weights[~ok, :4] = j, w
    for p in prims:
        s = p.joint_weights.sum(1, keepdims=True)
        p.joint_weights = np.where(s > 1e-4, p.joint_weights / np.maximum(s, 1e-9), np.eye(1, p.joint_weights.shape[1]))
