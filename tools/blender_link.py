"""A hero as a real Blender file, and what was changed in it brought back."""

from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Callable

import numpy as np

import cloth_fix
from tools import anim_core, setup_check

EXT = ".dmsm"
FPS = 30
CLOSE = (0.2, 0.5, 1.0)
HANDLES = (("hand", "arm_lower"), ("ankle", "leg_lower"))

NO_MAP = r"""
def leave_map():
    # a map of the game may be open beside the model (maps.py in the panel): the scene with the model counts, and nothing of the map
    import bpy
    if "dms_map" in bpy.context.scene:
        to = next((s for s in bpy.data.scenes if "dms_map" not in s), None)
        for w in bpy.context.window_manager.windows:
            if to: w.scene = to
    bpy.data.batch_remove([o for o in bpy.data.objects if "dms_map" in o])
"""

_SHARED = NO_MAP + r"""
import bpy, sys, json, hashlib, os
import numpy as np
from mathutils import Matrix

SETS = {"levels", "render_levels", "thickness", "offset", "width", "segments", "ratio", "strength", "factor", "count", "use_axis", "merge_threshold", "iterations", "mode"}

def curves(act):
    try: return [c for l in act.layers for s in l.strips for bag in s.channelbags for c in bag.fcurves]
    except AttributeError: return list(act.fcurves)

def is_moving(act): return any(c.data_path.startswith("pose.bones[") for c in curves(act))

def mark_of(act):
    h = hashlib.sha1()
    for c in sorted(curves(act), key=lambda c: (c.data_path, c.array_index)):
        n = len(c.keyframe_points)
        co, kind = np.zeros(2 * n, np.float32), np.zeros(n, np.int32)
        c.keyframe_points.foreach_get("co", co); c.keyframe_points.foreach_get("interpolation", kind)
        h.update(f"{c.data_path}|{c.array_index}|{c.mute}|".encode()); h.update(co.tobytes()); h.update(kind.tobytes())
        if (kind == 2).any() or n and c.keyframe_points[0].interpolation == "BEZIER":
            for side in ("handle_left", "handle_right"):
                x = np.zeros(2 * n, np.float32); c.keyframe_points.foreach_get(side, x); h.update(np.round(x, 3).tobytes())
    if act.use_frame_range: h.update(repr(tuple(act.frame_range)).encode())
    return h.hexdigest()[:16]

def marks_of_shapes(arm):
    # {object: how it is now}; one that can't be seen counts as gone
    back, out = np.linalg.inv(np.array(arm.matrix_world)), {}
    for o in bpy.data.objects:
        if "dms_actor" in o or o.type not in {"MESH", "CURVE", "SURFACE", "FONT", "META"} or o.name not in bpy.context.view_layer.objects or not o.visible_get(): continue
        h = hashlib.sha1(f"{[(m.type, m.show_viewport, [(p.identifier, repr(getattr(m, p.identifier))) for p in m.bl_rna.properties if p.type in {'BOOLEAN', 'INT', 'FLOAT', 'ENUM'} and not p.is_readonly and not getattr(p, 'is_array', False) and p.identifier in SETS]) for m in o.modifiers]}|{[s.material.name if s.material else '' for s in o.material_slots]}".encode())
        h.update((np.round(back @ np.array(o.matrix_world), 4) + 0.0).tobytes())
        if o.type != "MESH":
            h.update(repr([[round(x, 4) for x in c] for c in o.bound_box]).encode()); out[o.name] = h.hexdigest()[:16]; continue
        me = o.data
        co = np.zeros(3 * len(me.vertices), np.float32); me.vertices.foreach_get("co", co); h.update(co.tobytes())
        for data, prop, kind in ((me.loops, "vertex_index", np.int32), (me.polygons, "material_index", np.int32)):
            x = np.zeros(len(data), kind); data.foreach_get(prop, x); h.update(x.tobytes())
        for l in me.uv_layers:
            x = np.zeros(2 * len(me.loops), np.float32); l.data.foreach_get("uv", x); h.update(x.tobytes())
        h.update(repr([g.name for g in o.vertex_groups]).encode())
        h.update(np.array([(g.group, round(g.weight, 4)) for v in me.vertices for g in v.groups], np.float32).tobytes())
        out[o.name] = h.hexdigest()[:16]
    return out

def rig_of():
    return next((o for o in bpy.data.objects if o.type == "ARMATURE" and "dms" in o), None)
"""

_MAKE = _SHARED + r"""
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
D = np.load(job["data"], allow_pickle=False)
names, S = [str(x) for x in D["names"]], D["rest"]
bpy.ops.wm.read_factory_settings(use_empty=False)
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
    for x in list(block): block.remove(x)
sc = bpy.context.scene
sc.render.fps, sc.render.fps_base = job["fps"], 1.0
print("DMS_STEP model", flush=True)
bpy.ops.import_scene.gltf(filepath=job["glb"])
arm = max((o for o in bpy.data.objects if o.type == "ARMATURE"), key=lambda o: len(o.data.bones), default=None)
whole = arm is None  # a box or a lamp: nothing in it moves
if whole:
    arm = bpy.data.objects.new("a", bpy.data.armatures.new("a")); sc.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    b = arm.data.edit_bones.new(names[0] if names else "root"); b.head, b.tail = (0, 0, 0), (0, 0, 0.1)
    bpy.ops.object.mode_set(mode="OBJECT")
arm.name = arm.data.name = job["name"]
for a in list(bpy.data.actions): bpy.data.actions.remove(a)
arm.animation_data_clear()
shapes = {b.custom_shape for b in arm.pose.bones if b.custom_shape}
for b in arm.pose.bones: b.custom_shape = None
for o in shapes: bpy.data.objects.remove(o)
for c in list(bpy.data.collections):
    if not c.all_objects: bpy.data.collections.remove(c)
have = {b.name: b for b in arm.data.bones}
low = {n.lower(): n for n in have}
at = [low.get(n.lower()) for n in names]

# How the game's inches lie in Blender: from the joints, which are the same in both
ok = [i for i, n in enumerate(at) if n and not names[i].startswith("$")]
p, q = S[ok][:, :3, 3], np.array([have[at[i]].head_local[:] for i in ok])
if len(p) < 6 or np.ptp(p, axis=0).max() < 1e-3: p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]]); q = p * 0.0254  # as every GLB of the game comes in
for _ in range(3):
    pc, qc = p.mean(0), q.mean(0)
    u, d, vt = np.linalg.svd((q - qc).T @ (p - pc))
    fix = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
    R, k = u @ fix @ vt, (d * np.diag(fix)).sum() / ((p - pc) ** 2).sum()
    off = np.linalg.norm((p - pc) @ R.T * k + qc - q, axis=1)
    good = off < max(1e-4, 4 * np.median(off))
    if good.all(): break
    p, q = p[good], q[good]
C = np.eye(4); C[:3, :3] = R * k; C[:3, 3] = qc - R @ pc * k
Ci = np.linalg.inv(C)

# Bones that point at the next joint are easier to take hold of
bpy.context.view_layer.objects.active = arm; arm.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.data.edit_bones
for a, b in job["chains"]:
    if a in low and b in low:
        x, y = eb[low[a]], eb[low[b]]
        if (y.head - x.head).length > 0.01: x.tail = y.head.copy()
for a, b in job["held"].items():  # so that a gun goes along when its hand is moved
    if a.lower() in low and b.lower() in low: eb[low[a.lower()]].use_connect = False; eb[low[a.lower()]].parent = eb[low[b.lower()]]
sized = {low[a] for a, _b in job["chains"] if a in low}
for b in eb:
    if b.name not in sized: b.length = min(max(b.length, 0.012), 0.05)
for h in job["handles"]:
    s, t = eb[low[h["bone"]]], eb.new(h["name"])
    t.head, t.tail, t.roll, t.use_deform = s.head, s.tail, s.roll, False
    t.length = 0.12
bpy.ops.object.mode_set(mode="POSE")
bones, pose = arm.data.bones, arm.pose.bones
rest = {b.name: np.array(b.matrix_local) for b in bones}

cloth = {names[i]: j for j, i in enumerate(D["cloth"].tolist())}
for n, j in cloth.items():
    if n.lower() not in low: continue
    c = pose[low[n.lower()]].constraints.new("ARMATURE"); c.name = "Follows the body"
    c.mute = bool(job.get("baked_cloth"))
    for drv, w in zip(D["drivers"].tolist(), D["weights"][j].tolist()):
        if w > 0.001 and at[drv]:
            t = c.targets.new(); t.target, t.subtarget, t.weight = arm, at[drv], w

for h in job["handles"]:
    b, l = pose[low[h["bone"]]], pose[low[h["lower"]]]
    hp = pose[h["name"]]
    hp["Use this handle"] = 1.0
    hp.id_properties_ui("Use this handle").update(min=0.0, max=1.0, description="1: the arm or leg follows this handle. 0: turn the bones yourself")
    ik = l.constraints.new("IK"); ik.name = "Follows the handle"; ik.target, ik.subtarget, ik.chain_count = arm, h["name"], 2
    cr = b.constraints.new("COPY_ROTATION"); cr.name = "Turns with the handle"; cr.target, cr.subtarget = arm, h["name"]
    for con in (ik, cr):
        dr = con.driver_add("influence").driver; dr.type = "AVERAGE"
        v = dr.variables.new(); v.type = "SINGLE_PROP"; v.targets[0].id = arm; v.targets[0].data_path = f'pose.bones["{h["name"]}"]["Use this handle"]'

groups = {g: [low[n.lower()] for n in ns if n.lower() in low] for g, ns in job["groups"]}
groups["Handles"] = [h["name"] for h in job["handles"]]
seen = {n for ns in groups.values() for n in ns}
groups["Helpers"] = [b.name for b in bones if b.name not in seen]
for c in list(arm.data.collections): arm.data.collections.remove(c)
COLOR = {"Handles": "THEME09", "Core": "THEME04", "Left Arm": "THEME01", "Left Leg": "THEME01", "Left Fingers": "THEME01", "Right Arm": "THEME03", "Right Leg": "THEME03", "Right Fingers": "THEME03"}
for g in ["Handles", *[g for g in groups if g != "Handles"]]:
    if not groups[g]: continue
    c = arm.data.collections.new(g)
    for n in groups[g]:
        c.assign(bones[n])
        if g in COLOR: bones[n].color.palette = COLOR[g]
    c.is_visible = g in ("Handles", "Core", "Left Arm", "Right Arm", "Left Leg", "Right Leg", "Left Fingers", "Right Fingers", "Guns")
arm.show_in_front = True
arm.data.display_type = "STICK"

for m in bpy.data.materials:
    mat_key = m.name.split(".")[0].lower()
    b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
    em_node = next((n for n in m.node_tree.nodes if n.type == "EMISSION"), None) if (m.node_tree and not b) else None
    start_inp = b.inputs["Base Color"] if b else (em_node.inputs["Color"] if em_node else None)
    todo, tex = [l.from_node for l in start_inp.links] if start_inp else [], None
    while todo and tex is None:
        n = todo.pop(0)
        if n.type == "TEX_IMAGE": tex = n
        else: todo += [l.from_node for i in n.inputs for l in i.links]
    if tex is None and m.node_tree:
        tex = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE"), None)
    if (f := job["pictures"].get(mat_key)) and tex:
        new = bpy.data.images.load(f)
        new.alpha_mode = tex.image.alpha_mode if tex.image else "STRAIGHT"
        tex.image = new
    if mat_key == "dynamo_void" and tex:
        if b:
            em = b.inputs.get("Emission Color") or b.inputs.get("Emission")
            if em is not None: m.node_tree.links.new(tex.outputs["Color"], em)
            if (es := b.inputs.get("Emission Strength")) is not None: es.default_value = 1.6
        elif em_node:
            m.node_tree.links.new(tex.outputs["Color"], em_node.inputs["Color"])
            if (es := em_node.inputs.get("Strength")) is not None: es.default_value = 1.6
    if mat_key in job.get("glass", ()) and m.node_tree and b:
        if hasattr(m, "blend_method"): m.blend_method = "BLEND"
        if (r := b.inputs.get("Roughness")) is not None: r.default_value = 0.07
        if (ior := b.inputs.get("IOR")) is not None: ior.default_value = 1.45
        if (ai := b.inputs.get("Alpha")) is not None:
            for lnk in list(ai.links): m.node_tree.links.remove(lnk)
            lw = m.node_tree.nodes.new("ShaderNodeLayerWeight")
            lw.inputs["Blend"].default_value = 0.28
            mr = m.node_tree.nodes.new("ShaderNodeMapRange")
            mr.inputs["To Min"].default_value = 0.04
            mr.inputs["To Max"].default_value = 0.62
            m.node_tree.links.new(lw.outputs["Fresnel"], mr.inputs["Value"])
            m.node_tree.links.new(mr.outputs["Result"], ai)
for o in bpy.data.objects:
    if o.type == "MESH":
        if any(n in job["hidden"] or n.split(".", 1)[-1] in job["hidden"] for n in (o.name.split(".00")[0], o.data.name.split(".00")[0])): o.hide_viewport = o.hide_render = True  # "punkgoat.punkgoat_bat_jitter" is listed without its model
        o.color = (1, 1, 1, 1)

# --- animations ---
def new_curve(act, slot_owner, path, i, group):
    if hasattr(act, "layers"):
        slot = act.slots[0] if len(act.slots) else act.slots.new("OBJECT", slot_owner.name)
        layer = act.layers[0] if len(act.layers) else act.layers.new("Animation")
        strip = layer.strips[0] if len(layer.strips) else layer.strips.new(type="KEYFRAME")
        bag = strip.channelbag(slot, ensure=True)
        c = bag.fcurves.new(path, index=i)
        g = bag.groups.get(group) or bag.groups.new(group); c.group = g
        return c
    return act.fcurves.new(path, index=i, action_group=group)

def quats(m):  # (n, 3, 3) -> w, x, y, z without jumps
    m = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)
    t = np.stack([m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2], m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], m[:, 1, 1] - m[:, 0, 0] - m[:, 2, 2], m[:, 2, 2] - m[:, 0, 0] - m[:, 1, 1]], 1)
    k = t.argmax(1); d = 1 + t[np.arange(len(m)), k]
    a, b, c = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    xy, xz, yz = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    rows = np.stack([np.stack(r, 1) for r in ((d, a, b, c), (a, d, xy, xz), (b, xy, d, yz), (c, xz, yz, d))], 1)
    out = rows[np.arange(len(m)), k]
    out /= np.linalg.norm(out, axis=1, keepdims=True)
    turn = np.where((out[1:] * out[:-1]).sum(1) < 0, -1.0, 1.0)
    out[1:] *= np.cumprod(turn)[:, None]
    return out

def mats(p, q):
    x, y, z, w = (q[..., i].astype(float) for i in range(4))
    out = np.zeros((*p.shape[:-1], 4, 4)); out[..., :3, 3] = p; out[..., 3, 3] = 1
    for (i, j), v in {(0, 0): 1 - 2 * (y * y + z * z), (0, 1): 2 * (x * y - z * w), (0, 2): 2 * (x * z + y * w), (1, 0): 2 * (x * y + z * w), (1, 1): 1 - 2 * (x * x + z * z),
                      (1, 2): 2 * (y * z - x * w), (2, 0): 2 * (x * z - y * w), (2, 1): 2 * (y * z + x * w), (2, 2): 1 - 2 * (x * x + y * y)}.items(): out[..., i, j] = v
    return out

BEZIER = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items["BEZIER"].value
LINEAR = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items["LINEAR"].value
order = []  # parents first
def down(b):
    order.append(b.name)
    for c in b.children: down(c)
for b in bones:
    if b.parent is None: down(b)
idx = {n: i for i, n in enumerate(at) if n}
stand_in = {h["name"]: low[h["bone"]] for h in job["handles"]}
Si = np.linalg.inv(S)
def put(act, W, keys):
    P = {}
    for n in order:
        par = bones[n].parent.name if bones[n].parent else None
        if n in stand_in: M = P[stand_in[n]] if stand_in[n] in P else None
        elif n in idx: M = C @ W[:, idx[n]] @ Si[idx[n]] @ Ci @ rest[n]
        else: M = P[par] @ (np.linalg.inv(rest[par]) @ rest[n]) if par else np.broadcast_to(rest[n], (len(W), 4, 4))
        if M is None: M = C @ W[:, idx[stand_in[n]]] @ Si[idx[stand_in[n]]] @ Ci @ rest[stand_in[n]]
        P[n] = M
        if not job.get("baked_cloth") and n in idx and names[idx[n]] in cloth: continue  # these follow by themselves
        lr = np.linalg.inv(rest[par]) @ rest[n] if par else rest[n]
        B = np.linalg.inv(lr) @ (np.linalg.inv(P[par]) @ M if par else M)
        q, loc = quats(B[:, :3, :3]), B[:, :3, 3]
        for path, v in (("location", loc), ("rotation_quaternion", q)):
            still = np.abs(v - v[0]).max() < 1e-6
            fr = keys[:1] if still else keys
            for i in range(v.shape[1]):
                c = new_curve(act, arm, f'pose.bones["{n}"].{path}', i, n)
                c.keyframe_points.add(len(fr))
                c.keyframe_points.foreach_set("co", np.stack([fr.astype(float), v[fr, i]], 1).ravel())
                smooth = len(fr) > 1 and len(fr) < len(v)
                c.keyframe_points.foreach_set("interpolation", np.full(len(fr), BEZIER if smooth else LINEAR, np.int32))
                if smooth:  # the speed it has in the game at each key; a third of the way is where Blender's handles make exactly that curve
                    x, y = fr.astype(float), v[:, i]
                    s = np.gradient(y)[fr]
                    gap = np.diff(x) / 3
                    for k in c.keyframe_points: k.handle_left_type = k.handle_right_type = "ALIGNED"
                    l, r = np.concatenate([gap[:1], gap]), np.concatenate([gap, gap[-1:]])
                    c.keyframe_points.foreach_set("handle_left", np.stack([x - l, y[fr] - s * l], 1).ravel())
                    c.keyframe_points.foreach_set("handle_right", np.stack([x + r, y[fr] + s * r], 1).ravel())
                c.update()

for b in pose: b.rotation_mode = "QUATERNION"
first = None
for j, clip in enumerate(job["clips"]):
    print(f"DMS_STEP {j + 1} {len(job['clips'])} {clip['action']}", flush=True)
    act = bpy.data.actions.new(clip["action"]); act.use_fake_user = True
    with np.load(os.path.join(job["moves"], f"{j}.npz")) as M: put(act, mats(M["p"], M["q"]), M["k"])
    act["dms_clip"] = clip["path"]
    first = first or act
    clip["action"] = act.name
if first is None and "idle" in D.files:  # the guns lie at the feet in the plain pose
    first = bpy.data.actions.new("Pose"); first.use_fake_user = True
    put(first, D["idle"], np.array([0]))
if first:
    ad = arm.animation_data_create(); ad.action = first
    if hasattr(ad, "action_slot") and ad.action_slot is None and len(first.slots): ad.action_slot = first.slots[0]
    a, b = first.frame_range
    sc.frame_start, sc.frame_end = int(a), max(int(b), 1)
sc.frame_set(0)
arm["dms"] = json.dumps({"hero": job["hero"], "model": job["model"], "c": C.tolist(), "names": names, "bones": [n for n, a in zip(names, at) if a], "fps": job["fps"], "clips": {c["action"]: c["path"] for c in job["clips"]}})
t = bpy.data.texts.new("READ ME"); t.write(job["text"])

# --- how it looks when it opens ---
mid = Matrix(C.tolist()) @ __import__("mathutils").Vector((0, 0, job["tall"] / 2))
mid = arm.matrix_world @ mid
for s in bpy.data.screens:
    for area in s.areas:
        if area.type == "VIEW_3D":
            for sp in area.spaces:
                if sp.type == "VIEW_3D":
                    sp.shading.type = "MATERIAL"; sp.clip_start = 0.01
                    r = sp.region_3d
                    r.view_location = mid; r.view_distance = job["tall"] * k * 1.7; r.view_perspective = "PERSP"
        elif area.type == "DOPESHEET_EDITOR":
            for sp in area.spaces:
                if sp.type == "DOPESHEET_EDITOR": sp.mode = "ACTION" if sp.mode != "TIMELINE" else sp.mode
if job["pose"]:
    if first is None: bpy.ops.object.mode_set(mode="OBJECT")
else: bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.file.pack_all()
print("DMS_STEP saving", flush=True)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=job["out"], compress=True)
bpy.ops.wm.open_mainfile(filepath=job["out"])  # what a later look at it will see
json.dump({"shape": marks_of_shapes(rig_of()), "actions": {a.name: mark_of(a) for a in bpy.data.actions if is_moving(a)}}, open(job["marks"], "w"))
"""

_READ = _SHARED + r"""
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
bpy.ops.wm.open_mainfile(filepath=job["file"], load_ui=False)
leave_map()
arm = rig_of()
if arm is None: raise SystemExit("NORIG")
info = json.loads(arm["dms"])
shape = marks_of_shapes(arm)
if shape != job["shape"]: print("DMS_STEP shape", flush=True)
marks = {a.name: mark_of(a) for a in bpy.data.actions if is_moving(a) and "dms_actor" not in a}  # not those of heroes on a stage
todo = [n for n, m in marks.items() if job["all"] or job["marks"].get(n) != m]
was_hidden = {o.name: o.hide_viewport for o in bpy.data.objects if o.type != "ARMATURE"}
for o in bpy.data.objects:
    if o.type != "ARMATURE": o.hide_viewport = True  # nobody looks, and bones alone are much faster
sc = bpy.context.scene
was_pose = arm.data.pose_position
arm.data.pose_position = "POSE"
bones = list(arm.pose.bones)
C, out = np.array(info["c"]), {}
Ci = np.linalg.inv(C)
rest = np.array([np.array(b.bone.matrix_local) for b in bones])
ad = arm.animation_data or arm.animation_data_create()
for t in ad.nla_tracks: t.mute = True
rate = sc.render.fps / sc.render.fps_base
for n in todo:
    act = bpy.data.actions[n]
    for b in bones:
        b.matrix_basis = Matrix()
    ad.action = act
    if hasattr(ad, "action_slot") and ad.action_slot is None and len(act.slots): ad.action_slot = act.slots[0]
    a, b = act.frame_range
    count = max(1, int(round((b - a) / rate * info["fps"])) + 1)
    P = np.zeros((count, len(bones), 4, 4))
    for f in range(count):
        x = a + f * rate / info["fps"]
        sc.frame_set(int(x // 1), subframe=float(x % 1))
        for i, pb in enumerate(bones): P[f, i] = pb.matrix
    out[n] = Ci @ P @ np.linalg.inv(rest) @ C  # from its rest pose, in the game's inches
np.savez(job["data"], bones=np.array([b.name for b in bones]), **{f"a{i}": out[n] for i, n in enumerate(todo)})
json.dump({"info": info, "shape": shape, "marks": marks, "todo": todo, "clips": {a.name: a.get("dms_clip", "") for a in bpy.data.actions},
           "count": {n: max((len(c.keyframe_points) for c in curves(bpy.data.actions[n])), default=0) for n in todo}}, open(job["out"], "w"))
if job.get("glb_out") and shape != job["shape"]:
    for o in bpy.data.objects:
        if o.name in was_hidden: o.hide_viewport = was_hidden[o.name]
    arm.data.pose_position = was_pose
    for o in [o for o in bpy.data.objects if "dms_actor" in o]: bpy.data.objects.remove(o)
    try:
        src, out, ext = job["src"], job["glb_out"], "blend"
        exec(job["export_code"])
    except (SystemExit, Exception):
        pass
"""


class Stopped(RuntimeError):
    pass


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _run(blender: str, code: str, job: dict[str, Any], folder: Path, step: Callable[[str], None] | None = None, stop: threading.Event | None = None) -> str:
    """Runs the code in Blender without a window; `step` hears how far it is. Returns what it printed."""
    if not blender or not Path(blender).is_file():
        raise _err("Blender was not found.\nPress Settings, then \"Check My Setup\".")
    script, jobs = folder / "run.py", folder / "job.json"
    script.write_text(code, encoding="utf-8")
    jobs.write_text(json.dumps(job), encoding="utf-8")
    try:
        r = subprocess.Popen([blender, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python", str(script), "--", str(jobs)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        raise _err(f"Blender did not start.\nChoose another version in Settings, \"Check My Setup\". ({exc})") from None
    lines: list[str] = []

    def listen() -> None:
        for line in r.stdout or ():
            lines.append(line)
            if step and line.startswith("DMS_STEP "):
                step(line[9:].strip())
    t = threading.Thread(target=listen, daemon=True)
    t.start()
    while r.poll() is None:
        if stop is not None and stop.is_set():
            r.kill()
            r.wait()
            raise Stopped("Stopped.")
        time.sleep(0.05)
    t.join(5)
    return "".join(lines) if r.returncode == 0 else "FAILED\n" + "".join(lines)


def _rigid(m: np.ndarray) -> np.ndarray:
    """The turn in (…, 3, 3) without any stretching."""
    u, _d, vt = np.linalg.svd(m)
    u[..., :, 2] *= np.sign(np.linalg.det(u @ vt))[..., None]
    return u @ vt


def _to_q(m: np.ndarray) -> np.ndarray:
    """(…, 3, 3) turns as x, y, z, w."""
    m = np.asarray(m, float)
    t = np.stack([m[..., 0, 0] - m[..., 1, 1] - m[..., 2, 2], m[..., 1, 1] - m[..., 0, 0] - m[..., 2, 2], m[..., 2, 2] - m[..., 0, 0] - m[..., 1, 1], m[..., 0, 0] + m[..., 1, 1] + m[..., 2, 2]], -1)
    k = t.argmax(-1)
    a, b, c = m[..., 2, 1] - m[..., 1, 2], m[..., 0, 2] - m[..., 2, 0], m[..., 1, 0] - m[..., 0, 1]
    xy, xz, yz = m[..., 0, 1] + m[..., 1, 0], m[..., 0, 2] + m[..., 2, 0], m[..., 1, 2] + m[..., 2, 1]
    d = 1.0 + np.take_along_axis(t, k[..., None], -1)[..., 0]
    rows = np.stack([np.stack([d, xy, xz, a], -1), np.stack([xy, d, yz, b], -1), np.stack([xz, yz, d, c], -1), np.stack([a, b, c, d], -1)], -2)
    return anim_core.qnorm(np.take_along_axis(rows, k[..., None, None], -2)[..., 0, :])


def _worlds(m: Any, asset: Any) -> tuple[np.ndarray, np.ndarray]:
    """World places and turns of every bone in every frame. `m`: what the preview plays."""
    return asset.skeleton.rig.fk(m.pos, m.rot)


def _mats(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    out = np.zeros((*p.shape[:-1], 4, 4))
    out[..., :3, :3], out[..., :3, 3], out[..., 3, 3] = anim_core.qto_mat(q), p, 1.0
    return out


def at_rate(pos: np.ndarray, rot: np.ndarray, fps: float, want: float = FPS, count: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """The same movement with another number of pictures per second, or in exactly `count` frames."""
    n = len(pos)
    if not count:
        if abs(fps - want) < 0.5:
            return pos, rot
        count = max(1, round((n - 1) / fps * want) + 1)
    if count == n or n < 2:
        return (pos, rot) if count == n else (np.repeat(pos[:1], count, 0), np.repeat(rot[:1], count, 0))
    return _between(pos, rot, np.linspace(0, n - 1, count))


def _between(pos: np.ndarray, rot: np.ndarray, at: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Values at the times `at`, straight between frames."""
    keys = np.arange(len(pos))
    i = np.clip(np.searchsorted(keys, at, side="right") - 1, 0, max(0, len(keys) - 2))
    a, b = keys[i], keys[np.minimum(i + 1, len(keys) - 1)]
    f = ((at - a) / np.maximum(b - a, 1))[:, None, None]
    near = np.where((rot[a] * rot[b]).sum(-1, keepdims=True) < 0, -1.0, 1.0)
    return pos[a] + (pos[b] - pos[a]) * f, anim_core.qnorm(rot[a] + (rot[b] * near - rot[a]) * f)


def _curve(v: np.ndarray, keys: np.ndarray) -> np.ndarray:
    """(frames, …) through its values at `keys` only, with the speed it has there: just what Blender draws between such keys."""
    n = len(v)
    slope = np.empty_like(v)
    slope[1:-1], slope[0], slope[-1] = (v[2:] - v[:-2]) / 2, v[1] - v[0], v[-1] - v[-2]
    at = np.arange(n)
    i = np.clip(np.searchsorted(keys, at, side="right") - 1, 0, len(keys) - 2)
    a, b = keys[i], keys[i + 1]
    h = (b - a).reshape(-1, *[1] * (v.ndim - 1)).astype(float)
    t = (at - a).reshape(h.shape) / h
    return (2 * t ** 3 - 3 * t ** 2 + 1) * v[a] + (t ** 3 - 2 * t ** 2 + t) * h * slope[a] + (3 * t ** 2 - 2 * t ** 3) * v[b] + (t ** 3 - t ** 2) * h * slope[b]


def fewer(rig: Any, pos: np.ndarray, rot: np.ndarray, held: dict[int, int] | None = None, close: tuple[float, ...] = CLOSE) -> tuple[np.ndarray, float]:
    """(the frames that are enough as keys, how many inches the others are then off at most). One key holds the whole pose, as animators set them."""
    n, every = len(pos), np.arange(len(pos))
    if n < 4:
        return every, 0.0
    lead = [i for i, x in enumerate(rig.names) if not x.startswith("$")]
    ends = [rig.idx[x] for x in ("hand_L", "hand_R", "ankle_L", "ankle_R") if x in rig.idx]
    rot = rot.copy()
    rot[1:] *= np.cumprod(np.where((rot[1:] * rot[:-1]).sum(-1, keepdims=True) < 0, -1.0, 1.0), axis=0)
    wp, _wq = rig.fk(pos, rot)

    tip = lambda p, q: np.concatenate([p[:, lead], *(p[:, lead] + anim_core.qrot(q[:, lead], np.eye(3)[a] * 2.0) for a in (0, 1))], 1)  # noqa: E731
    true = tip(wp, _wq)
    grip = []
    for i, h in (held or {}).items():
        back, q = anim_core.qconj(_wq[:, h]), anim_core.qmul(anim_core.qconj(_wq[:, h]), _wq[:, i])
        q[1:] *= np.cumprod(np.where((q[1:] * q[:-1]).sum(-1, keepdims=True) < 0, -1.0, 1.0), axis=0)
        grip.append((i, h, anim_core.qrot(back, wp[:, i] - wp[:, h]), q, [k for k in range(rig.n) if k != i and anim_core.under(rig, k, i)]))

    def off_at(k: np.ndarray) -> np.ndarray:
        cp, cq = _curve(pos, k), anim_core.qnorm(_curve(rot, k))
        ap, aq = rig.fk(cp, cq)
        for i, h, p, q, below in grip:
            ap[:, i], aq[:, i] = ap[:, h] + anim_core.qrot(aq[:, h], _curve(p, k)), anim_core.qmul(aq[:, h], anim_core.qnorm(_curve(q, k)))
            for j in below:
                pa = int(rig.parent[j])
                ap[:, j], aq[:, j] = ap[:, pa] + anim_core.qrot(aq[:, pa], cp[:, j]), anim_core.qmul(aq[:, pa], cq[:, j])
        off = np.linalg.norm(tip(ap, aq) - true, axis=2).max(1)
        if ends:
            off = np.maximum(off, np.linalg.norm(_curve(wp[:, ends], k) - wp[:, ends], axis=2).max(1))
        return off
    for near in close:
        keys = np.array([0, n - 1])
        while len(keys) <= 0.6 * n:
            off = off_at(keys)
            if off.max() <= near:
                return keys, float(off.max())
            gaps = [(a, b) for a, b in zip(keys, keys[1:]) if b - a > 1 and off[a:b + 1].max() > near]
            keys = np.unique(np.concatenate([keys, [a + 1 + int(off[a + 1:b].argmax()) for a, b in gaps]]))
    return every, 0.0


def in_hands(rig: Any, m: Any) -> dict[int, int]:
    """{gun or book that the game hangs on nothing: the hand that holds it during `m`}"""
    if m is None:
        return {}
    wp, wq = rig.fk(m.pos, m.rot)
    return {i: h for i in anim_core.props_off_root(rig) if (h := anim_core.holding_hand(rig, i, wp, wq)) is not None}


def _chains(names: list[str]) -> list[tuple[str, str]]:
    low = {n.lower(): n for n in names}
    out = []
    for s in ("_l", "_r"):
        out += [("clavicle" + s, "arm_upper" + s), ("arm_upper" + s, "arm_lower" + s), ("arm_lower" + s, "hand" + s), ("leg_upper" + s, "leg_lower" + s), ("leg_lower" + s, "ankle" + s), ("ankle" + s, "ball" + s)]
        for f in ("thumb", "index", "middle", "ring", "pinky"):
            joints = sorted(n for n in low if re.fullmatch(rf"finger_{f}_\d+{s}", n))
            out += list(zip(joints, joints[1:]))
    spine = [n for n in ("pelvis", *sorted(x for x in low if re.fullmatch(r"spine_\d+", x)), *sorted(x for x in low if re.fullmatch(r"neck_\d+", x)), "head") if n in low]
    return [(a, b) for a, b in [*out, *zip(spine, spine[1:])] if a in low and b in low]


TEXT = """This is {hero} from Deadlock, made by Deadlock Modding Studio.

Save with Ctrl+S. The studio sees it by itself and shows what you changed.

TO ANIMATE
- Pick the animation in the Action list of the Action Editor (at the bottom, open "Dope Sheet", then "Action Editor").
- The yellow handles move hands and feet. The arm or leg follows.
- To turn an arm yourself, click its handle, press N, open "Item", and set "Use this handle" to 0.
- Don't rename the animations. The studio knows by the name where each one belongs.

TO CHANGE THE BODY
- Click the bones, press Ctrl+Tab to leave Pose Mode, click the body, and press Tab.
- New pieces need "Vertex Groups" with the names of the bones they should follow.
- Colours and pictures are easier to change in the studio.

PLEASE DON'T
- rename or delete bones
- rename the materials
"""


def _hidden(glb: Path) -> list[str]:
    try:
        d = json.loads(glb.with_suffix(".hidden.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(x) for x in (d if isinstance(d, list) else d.get("hidden") or d.get("parts") or [])] if isinstance(d, (list, dict)) else []


def side_file(blend: Path) -> Path:
    """What the studio remembers about a Blender file, next to it."""
    return blend.with_suffix(".studio.npz")


def make(blender: str, hero: dict[str, Any], asset: Any, glb: Path, clips: list[tuple[str, str, Callable[[], Any]]], out: Path, pictures: dict[str, Path] | None = None, idle: Any = None,
         few: bool = False, handles: bool = True, step: Callable[[str], None] | None = None, stop: threading.Event | None = None) -> dict[str, float]:
    """`clips`: (path, name, what gives the motion as the preview plays it). Returns how many inches each is off, by name. The old file stays until the new one is whole."""
    with tempfile.TemporaryDirectory(prefix="dms_blend_") as tmp:
        return _make(Path(tmp), blender, hero, asset, glb, clips, out, pictures, idle, few, handles, step or (lambda _s: None), stop)


def _make(t: Path, blender: str, hero: dict[str, Any], asset: Any, glb: Path, clips: list[tuple[str, str, Callable[[], Any]]], out: Path, pictures: dict[str, Path] | None, idle: Any,
          few: bool, handles: bool, step: Callable[[str], None], stop: threading.Event | None) -> dict[str, float]:
    if (0,) < (v := setup_check.blender_version(blender)) < setup_check.LINK_FROM:
        raise _err(f"\"Open in Blender\" needs Blender 4.0 or newer, and this is {setup_check.blender_name(blender)}.\nBlender is free. Press Settings, then \"Check My Setup\", to get a newer one.")
    skel = asset.skeleton
    if getattr(skel, "_cloth_collider", None) is None:
        skel._cloth_collider = cloth_fix.collider_for(None, hero.get("model", ""), asset)
    baked_cloth = bool(getattr(skel, "_cloth_collider", None) is not None or skel._cloth is not None)
    rig, names = skel.rig, [b.name for b in skel.bones]
    low = {n.lower(): n for n in names}
    data: dict[str, Any] = {"names": np.array(names), "rest": _mats(rig.rest_wp, rig.rest_wq), "cloth": np.zeros(0, int), "drivers": np.zeros(0, int), "weights": np.zeros((0, 0))}
    if skel._cloth is not None:
        data["cloth"], data["drivers"], data["weights"] = skel._cloth
    off, todo, keep, used = {}, [], {}, set()
    held = in_hands(rig, idle)
    helpers = np.array(sorted({i for h in skel._twist for i in h[:2]}), int)
    for path, name, motion in clips:
        if stop is not None and stop.is_set():
            raise Stopped("Stopped.")
        step(f"reading {len(todo) + 1} {len(clips)}")
        m = motion()
        held = held or in_hands(rig, m)
        pos, rot = at_rate(m.pos, m.rot, m.fps)
        keys, worst = fewer(rig, pos, rot, held) if few else (np.arange(len(pos)), 0.0)
        action, n = name[:58], 2
        while action.lower() in used:
            action, n = f"{name[:55]} {n}", n + 1
        used.add(action.lower())
        j = len(todo)
        wp, wq = rig.fk(pos, rot)
        if baked_cloth:
            wp, wq = cloth_fix.solve_frames(asset, wp, wq, fps=float(FPS))
        np.savez(t / f"{j}.npz", p=wp.astype(np.float32), q=anim_core.qnorm(wq), k=keys)
        keep[f"q{j}"] = rot[:, helpers].astype(np.float32)
        todo.append({"path": path, "action": action})
        off[action] = worst
    if idle is not None:
        iwp, iwq = rig.fk(idle.pos[:1], idle.rot[:1])
        if baked_cloth:
            iwp, iwq = cloth_fix.solve_frames(asset, iwp, iwq, fps=float(FPS))
        data["idle"] = _mats(iwp, iwq)
    props = {names[k] for i in anim_core.props_of(rig) for k in range(rig.n) if anim_core.under(rig, k, i)}
    groups = [(g, [n for n in ns if n not in props and not n.startswith("$")]) for g, ns in skel.bone_groups]
    groups = [*groups, ("Guns", sorted(props))]
    hands = [{"name": f"Handle {low[f'{end}_{s}']}", "bone": f"{end}_{s}", "lower": f"{lower}_{s}"} for end, lower in HANDLES for s in "lr"
             if handles and {f"{end}_{s}", f"{lower}_{s}"} <= set(low)]
    out.parent.mkdir(parents=True, exist_ok=True)
    need = 60_000_000 + sum(f.stat().st_size for f in t.glob("*.npz")) * 2
    if shutil.disk_usage(out.parent).free < need:
        raise _err(f"There is not enough room on the disk for this Blender file.\nIt needs about {need // 1_000_000} MB.")
    np.savez(t / "data.npz", **data)
    glass_mats = sorted({p.material_name.split(".")[0].lower() for p in asset.primitives if p.blend == "blend" and p.opacity < 0.5})
    job = {"moves": str(t), "data": str(t / "data.npz"), "glb": str(glb), "out": str(t / out.name), "marks": str(t / "marks.json"), "name": hero["name"], "hero": hero.get("id", ""), "model": hero["model"], "fps": FPS,
           "chains": _chains(names), "held": {names[i]: names[h] for i, h in held.items()}, "handles": hands, "groups": groups, "clips": todo, "pictures": {k.lower(): str(v) for k, v in (pictures or {}).items()}, "glass": glass_mats, "hidden": _hidden(glb),
           "text": TEXT.format(hero=hero["name"]), "tall": float(max(p.v_rest[:, 2].max() for p in asset.primitives)), "pose": bool(todo), "baked_cloth": baked_cloth}
    log = _run(blender, _MAKE, job, t, step, stop)
    if not (t / "marks.json").exists():
        raise _err("Blender could not make the file.\n" + _why(log))
    marks = json.loads((t / "marks.json").read_text(encoding="utf-8"))
    part = out.with_name(out.name + ".new")
    shutil.copy2(t / out.name, part)
    try:
        os.replace(part, out)
    except OSError:
        part.unlink(missing_ok=True)
        raise _err(f"{out.name} is locked by another program.\nClose it in Blender and try again.") from None
    remember(out, {**marks, "first": marks["shape"]}, {"clips": np.array(json.dumps([c["action"] for c in todo])), "helpers": helpers, **keep})
    return off


def _why(log: str) -> str:
    err = [x.strip() for x in log.splitlines() if re.match(r"\s*(\w*Error|\w*Exception|Error)\b", x)]
    return (err[-1][:300] if err else "It closed without saying why.") + "\nChoose another Blender version in Settings, \"Check My Setup\"."


_HEAD = """import sys, zstandard
with open(sys.argv[1], "rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r: sys.stdout.buffer.write(r.read(24))"""


def _saved_with(blend: Path, blender: str) -> tuple[int, ...]:
    """The version of Blender that saved a file, () when it can't be told."""
    try:
        with blend.open("rb") as f:
            head = f.read(24)
        if head[:4] == b"\x28\xb5\x2f\xfd":
            exe = next(iter(sorted(Path(blender).parent.glob("*/python/bin/python.exe"), reverse=True)), None)
            head = subprocess.run([str(exe), "-I", "-c", _HEAD, str(blend)], capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout if exe else b""
        elif head[:2] == b"\x1f\x8b":
            with gzip.open(blend, "rb") as f:
                head = f.read(24)
    except (OSError, EOFError, subprocess.SubprocessError, zlib.error):
        return ()
    m = re.match(rb"BLENDER(?:\d\d-\d\dv(\d\d)(\d\d)|[-_][vV](\d)(\d\d))", head)
    return tuple(int(x) for x in m.groups() if x is not None) if m else ()


def not_read(blend: Path, blender: str, log: str) -> Exception:
    """Why a file could not be read."""
    if re.search(r"saved by (a )?newer|newer version of Blender", log) or (0,) < setup_check.blender_version(blender)[:2] < _saved_with(blend, blender):
        return _err(f"{blend.name} was saved with a newer Blender than the one chosen in the setup.\nChoose the newer one: press Settings, then \"Check My Setup\".")
    return _err(f"{blend.name} could not be read.\n" + _why(log))


def remember(blend: Path, marks: dict[str, Any], more: dict[str, Any] | None = None) -> None:
    """How the file is now, so that the next look finds what changed since."""
    f = side_file(blend)
    if more is None:
        more = {}
        if f.exists():
            with np.load(f, allow_pickle=False) as d:
                more = {k: d[k] for k in d.files if k != "marks"}
    if "first" not in marks:
        marks = {**marks, "first": _marks_in(f).get("first") or {}}
    tmp = f.with_name(f.name + ".new.npz")
    np.savez_compressed(tmp, marks=np.array(json.dumps(marks)), **more)
    os.replace(tmp, f)


def marks(blend: Path) -> dict[str, Any]:
    return _marks_in(side_file(blend))


def _marks_in(f: Path) -> dict[str, Any]:
    try:
        with np.load(f, allow_pickle=False) as d:
            return json.loads(str(d["marks"]))
    except (OSError, ValueError, KeyError):
        return {"shape": {}, "actions": {}}


def read(blender: str, blend: Path, everything: bool = False, stop: threading.Event | None = None, likely: bool = False) -> dict[str, Any]:
    """{"info", "marks", "changed" and "gone": objects, "moves": {action: (F, bones, 4, 4) from the rest pose}, "bones", "clips": {action: path}, "count": keys} for what changed"""
    return _read(blender, blend, everything, stop, lambda _s: None)


def _read(blender: str, blend: Path, everything: bool, stop: threading.Event | None, step: Callable[[str], None]) -> dict[str, Any]:
    from tools import model_read
    old = marks(blend)
    target = model_read.glb_cache_target(blend)
    with tempfile.TemporaryDirectory(prefix="dms_blend_") as tmp:
        t = Path(tmp)
        copy = t / "read.blend"
        shutil.copy2(blend, copy)
        tmp_glb = t / "body.glb"
        job = {"file": str(copy), "marks": old["actions"], "shape": old["shape"], "all": everything, "data": str(t / "data.npz"), "out": str(t / "out.json")}
        if not target.exists():
            job.update(glb_out=str(tmp_glb), src=str(blend.resolve()), export_code=model_read._EXPORT_OPEN_BLEND)
        log = _run(blender, _READ, job, t, step, stop)
        if not (t / "out.json").exists():
            if "NORIG" in log:
                raise _err(f"{blend.name} doesn't have the studio's bones in it any more.\nUndo that in Blender and save again.")
            raise not_read(blend, blender, log)
        if tmp_glb.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            model_read.write_glb_note(target, log)
            os.replace(tmp_glb, target)
        d = json.loads((t / "out.json").read_text(encoding="utf-8"))
        with np.load(t / "data.npz", allow_pickle=False) as z:
            bones, moves = [str(x) for x in z["bones"]], {n: z[f"a{i}"] for i, n in enumerate(d["todo"])}
    return {"info": d["info"], "marks": {"shape": d["shape"], "actions": d["marks"]}, "changed": [n for n, m in d["shape"].items() if old["shape"].get(n) != m],
            "gone": [n for n in old["shape"] if n not in d["shape"]], "bones": bones, "moves": moves, "count": d["count"], "clips": _places(d)}


def _places(d: dict[str, Any]) -> dict[str, str]:
    """The game's animation each action belongs to. A copy of an action, or one with a new name, still carries where it came from."""
    own = d["info"]["clips"]
    out = {n: own[n] for n in d["todo"] if n in own}
    for n in d["todo"]:
        if n not in own:
            home = d["clips"].get(n) or ""
            out[n] = "" if home in out.values() or any(p == home and a in d["clips"] for a, p in own.items()) else home
    return out


def _roll(rig: Any, local: np.ndarray, driver: int, axis: np.ndarray, upper: bool) -> np.ndarray:
    back = anim_core.qconj(rig.rot[driver])
    rel = anim_core.qmul(back, local) if upper else anim_core.qmul(local, back)
    ang = 2.0 * np.degrees(np.arctan2(rel[:, :3] @ axis, rel[:, 3]))
    return (ang + 180.0) % 360.0 - 180.0


TARGETS = (("leg_l_iktarget", "ankle_l"), ("leg_r_iktarget", "ankle_r"), ("arm_l_iktarget", "hand_l"), ("arm_r_iktarget", "hand_r"))


def motion_of(game: Any, asset: Any, clip: str, moved: np.ndarray, bones: list[str], blend: Path | None = None, action: str = "",
              was: dict[int, np.ndarray] | None = None) -> tuple[list[dict[str, Any]], np.ndarray, np.ndarray]:
    """(bones, local places, local turns) of an action on the skeleton of `clip`. `was`: see `_twists`."""
    import modkit
    skel = asset.skeleton
    rig = skel.rig
    here = {n.lower(): i for i, n in enumerate(bones)}
    world = np.zeros((len(moved), rig.n, 4, 4))
    rest = _mats(rig.rest_wp, rig.rest_wq)
    have = np.zeros(rig.n, bool)
    for i, n in enumerate(rig.names):
        if (k := here.get(n.lower())) is not None and not n.startswith("$"):
            world[:, i], have[i] = moved[:, k] @ rest[i], True
    wp, wq = world[..., :3, 3].copy(), np.zeros((len(moved), rig.n, 4))
    wq[..., 3] = 1.0
    wq[:, have] = _to_q(_rigid(world[:, have][..., :3, :3]))
    _twists(rig, skel._twist, wp, wq, have, blend, action, was)
    _fps, cb, op, oq = modkit.clip_motion(game, clip)
    src = anim_core.rig_for(cb)
    was_p, was_q = src.fk(op, oq)
    op, oq = at_rate(op, oq, _fps, count=len(moved))
    lp, lq = op.copy(), oq.copy()
    gp, gq = np.zeros_like(op), np.zeros_like(oq)
    at = {n.lower(): i for i, n in enumerate(rig.names)}
    for k, b in enumerate(cb):
        pa, i = int(src.parent[k]), at.get(b["name"].lower())
        if i is not None and have[i]:
            turn = anim_core.qmul(anim_core.qconj(rig.rest_wq[i]), src.rest_wq[k])
            gp[:, k], gq[:, k] = wp[:, i], anim_core.qmul(wq[:, i], np.broadcast_to(turn, (len(moved), 4)))
            if pa >= 0:
                inv = anim_core.qconj(gq[:, pa])
                lp[:, k], lq[:, k] = anim_core.qrot(inv, gp[:, k] - gp[:, pa]), anim_core.qmul(inv, gq[:, k])
            else:
                lp[:, k], lq[:, k] = gp[:, k], gq[:, k]
        else:
            gp[:, k] = op[:, k] if pa < 0 else gp[:, pa] + anim_core.qrot(gq[:, pa], op[:, k])
            gq[:, k] = oq[:, k] if pa < 0 else anim_core.qmul(gq[:, pa], oq[:, k])
    ours = {b["name"].lower(): k for k, b in enumerate(cb)}
    for target, limb in TARGETS:
        k, h = ours.get(target), ours.get(limb)
        if k is None or h is None or not (limb in at and have[at[limb]]) or (target in at and have[at[target]]):
            continue
        inv, pa = anim_core.qconj(was_q[:, h]), int(src.parent[k])
        off, turn = at_rate(anim_core.qrot(inv, was_p[:, k] - was_p[:, h])[:, None], anim_core.qmul(inv, was_q[:, k])[:, None], _fps, count=len(moved))
        p, q = gp[:, h] + anim_core.qrot(gq[:, h], off[:, 0]), anim_core.qmul(gq[:, h], turn[:, 0])
        back = anim_core.qconj(gq[:, pa]) if pa >= 0 else None
        lp[:, k], lq[:, k] = (p, q) if back is None else (anim_core.qrot(back, p - gp[:, pa]), anim_core.qmul(back, q))
    return cb, lp, anim_core.qnorm(lq)


def _twists(rig: Any, helpers: list[Any], wp: np.ndarray, wq: np.ndarray, have: np.ndarray, blend: Path | None, action: str,
            was: dict[int, np.ndarray] | None = None) -> None:
    """When a hand was turned, the skin of the forearm has to turn along. Changes `wq` of the helper bones that do that, unless they were moved by hand."""
    if (blend is None and was is None) or not helpers:
        return
    try:
        if was is None:
            with np.load(side_file(blend), allow_pickle=False) as d:
                j = json.loads(str(d["clips"])).index(action)
                was = {int(i): d[f"q{j}"][:, k].astype(float) for k, i in enumerate(d["helpers"])}
    except (OSError, ValueError, KeyError):
        return
    n = len(wq)
    was = {i: q[np.minimum(np.arange(n), len(q) - 1)] for i, q in was.items()}
    par = [int(p) for p in rig.parent]
    local = np.stack([wq[:, i] if par[i] < 0 or not have[par[i]] else anim_core.qmul(anim_core.qconj(wq[:, par[i]]), wq[:, i]) for i in range(rig.n)], 1)
    for t, driver, axis, frac, upper in helpers:
        if not (have[t] and have[driver] and par[t] >= 0) or anim_core.qangle(local[:, t], was[t]).max() > 1.0:
            continue
        d = _roll(rig, local[:, driver], driver, axis, upper) - _roll(rig, was[driver], driver, axis, upper)
        d = (d + 180.0) % 360.0 - 180.0
        d[np.abs(d) < 0.5] = 0.0
        if not d.any():
            continue
        half = np.radians(d * frac) / 2
        q = np.concatenate([np.sin(half)[:, None] * axis, np.cos(half)[:, None]], 1)
        wq[:, t] = anim_core.qmul(wq[:, par[t]], anim_core.qmul(q, local[:, t]))


def save_motion(file: Path, bones: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray, fps: float = FPS) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("wb") as f:
        np.savez_compressed(f, fps=np.array(float(fps)), names=np.array([b["name"] for b in bones]), pos=lp.astype(np.float32), rot=lq.astype(np.float32))


def load_motion(file: Path) -> tuple[float, list[str], np.ndarray, np.ndarray]:
    try:
        with np.load(file, allow_pickle=False) as d:
            return float(d["fps"]), [str(x) for x in d["names"]], d["pos"].astype(float), anim_core.qnorm(d["rot"].astype(float))
    except (OSError, ValueError, KeyError):
        raise _err(f"The animation {file.stem} is missing or damaged.\nSave the Blender file once more, or undo the change.") from None


def changes(game: Any, look: Any, blend: Path, got: dict[str, Any], project: dict[str, Any], names: list[str]) -> dict[str, Any]:
    """{"edits", "clips": [path], "parts": [name], "lost": actions that belong nowhere, "longer": {path: (seconds, the game's)}} for what `read` found."""
    import modkit
    asset, hero = look.asset, look.hero
    by_name = {Path(c).name.split(".")[0].lower(): c for c in names}
    out: dict[str, Any] = {"edits": [], "clips": [], "parts": [], "lost": [], "longer": {}}
    for action, moved in got["moves"].items():
        clip = got["clips"].get(action) or by_name.get(action.lower()) or ""
        if not clip or clip not in names or clip in out["clips"]:
            out["lost"].append(action)
            continue
        if game.additive(clip) if hasattr(game, "additive") else modkit.clip_info(game, clip)["additive"]:
            raise _err(modkit.ADDITIVE)
        bones, lp, lq = motion_of(game, asset, clip, moved, got["bones"], blend, action)
        with tempfile.TemporaryDirectory(prefix="dms_blend_") as tmp:
            f = Path(tmp) / (re.sub(r"[^A-Za-z0-9_-]+", "_", action) + EXT)
            save_motion(f, bones, lp, lq, got["info"]["fps"])
            kept = modkit.keep_import(f)
        fps, cb, op, oq = modkit.clip_motion(game, clip)
        body = np.array([bool(re.match(r"pelvis|spine|leg_|arm_|head", b["name"], re.I)) for b in cb])
        repeats = modkit.moves_or_repeats(game, clip)[1] and anim_core.loop_meets(op[0], oq[0], op[-1], oq[-1], body)
        old = modkit.find_edit(project, "animation", clip) or {}
        e = {"type": "animation", "path": clip, "file": kept, "from": blend.name, "loop": repeats, "hide_weapon": bool(old.get("hide_weapon")), "fit_time": bool(old.get("fit_time"))}
        out["edits"].append({**e, **({"id": old["id"]} if old.get("id") else {})})
        out["clips"].append(clip)
        mine, theirs = (len(lp) - 1) / got["info"]["fps"], (len(op) - 1) / fps
        if abs(mine - theirs) > 1.5 / FPS:
            out["longer"][clip] = (mine, theirs)
    if got["changed"] or got["gone"]:
        e, parts = _new_shape(game, look, blend, got, modkit.find_edit(project, "model", hero["model"]) or {})
        if e:
            out["edits"].append(e)
            out["parts"], out["lost_parts"] = parts, e.pop("_lost", [])
    return out


class _AsOwn:
    """The game's body seen as one of the user's, so that what was coloured on it can move to its copy from Blender."""

    def __init__(self, parts: Any, names: dict[str, str]) -> None:
        """`names`: {piece of the game's body: the same piece on the user's}."""
        self.parts, self.regions, self.back = parts, {new: parts.regions[k] for k, new in names.items()}, {new: k for k, new in names.items()}

    def valid(self, sel: dict[str, Any]) -> dict[str, Any]:
        return {k: m for k, m in ((k, self.parts.valid({self.back[k]: s}).get(self.back[k])) for k, s in sel.items()) if m is not None}


def _parts_along(look: Any, old: dict[str, Any], e: dict[str, Any], want: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """(the changed parts on the new body, names of those that have no place on it)"""
    import model_swap
    import part_edit
    todo, lost = old["parts"], []
    new = look.pieces_of(e)
    if old.get("file"):
        todo, lost = part_edit.carry(todo, look.pieces_of(old), new)
    keys = [k for k, r in look.pieces.regions.items() if model_swap.base_part(r.prim.mesh_name.split(".")[-1]) in want]
    on_it = [p for p in todo if p.get("sel") and set(p["sel"]) & set(keys)]
    if on_it and not old.get("file"):
        told = lambda r: (model_swap.base_part(re.sub(r"\.\d{3}$", "", r.prim.mesh_name).split(".")[-1]), re.sub(r"(_painted\d?|_color\d)?(\.\d{3})?$", "", r.prim.material_name.lower()))  # noqa: E731
        there = {told(r): k for k, r in new.regions.items() if k.startswith(part_edit.OWN)}
        names = {k: there.get(told(look.pieces.regions[k]), part_edit.OWN + k) for k in keys}
        ours = [{**p, "sel": {names[k]: s for k, s in p["sel"].items() if k in names}} for p in on_it]
        moved, gone = part_edit.carry(ours, _AsOwn(look.pieces, names), new)
        rest = {p.get("id"): p for p in moved}
        todo = [rest.get(p.get("id")) if p in on_it else p for p in todo]
        todo, lost = [p for p in todo if p], lost + gone
    return todo, lost


def _new_shape(game: Any, look: Any, blend: Path, got: dict[str, Any], old: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """The model with only those parts from Blender that are not the game's any more."""
    import model_swap
    import modkit
    part = lambda n: model_swap.base_part(re.sub(r"\.\d{3}$", "", n).split(".")[-1])  # noqa: E731
    first = marks(blend).get("first") or marks(blend)["shape"]
    now = got["marks"]["shape"]
    ours = set(look.parts)
    changed = [n for n, m in now.items() if first.get(n) != m]
    gone = {part(n) for n in first if n not in now} & ours - {part(n) for n in now}
    mine = [n for n in changed if n in first and part(n) in ours]
    new = [n for n in changed if n not in mine]
    e = {k: v for k, v in old.items() if k in ("id", "type", "path", "parts", "label", "hero", "all_points")} | {"type": "model", "path": look.hero["model"]}
    hidden = [p for p in (old.get("_hide_before") if old.get("file") else old.get("hide")) or [] if p not in gone]
    if not mine and not new:
        e["hide"] = [*hidden, *sorted(gone)]
        return e, sorted(gone)
    kept = modkit.keep_import(model_swap.to_glb(blend, game.blender), blend.stem)
    src = look.source(kept)
    size: dict[str, int] = {}
    for p in look.asset.primitives:
        size[part(p.mesh_name)] = size.get(part(p.mesh_name), 0) + len(p.v_rest)
    want = {part(n) for n in mine}
    if not want:
        body = [p for p in size if not any(q.is_default_prop for q in look.asset.primitives if part(q.mesh_name) == p) and p not in gone]
        want = {max(body or list(size), key=size.get)}
    still = {part(n) for n in now if n in first} - want
    names = list(dict.fromkeys(p.mesh_name for p in src.primitives))
    e.update(file=kept, replace=sorted(want, key=lambda p: -size.get(p, 0)), skip=[n for n in names if part(n) in still], hide=[*hidden, *sorted(gone)], _hide_before=hidden)
    e["from"] = blend.name
    e["parts"], lost = _parts_along(look, old, e, want) if old.get("parts") else (None, [])
    if lost:
        e["_lost"] = lost
    return e, [*sorted({part(n) for n in mine}), *new, *sorted(gone)]


__all__ = ["EXT", "FPS", "changes", "Stopped", "at_rate", "fewer", "load_motion", "make", "marks", "motion_of", "read", "remember", "save_motion", "side_file"]
