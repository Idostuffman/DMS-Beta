# SPDX-License-Identifier: GPL-3.0-or-later
"""What could go wrong with the open model in the game. Nothing here changes the file."""

import json
import os

import bpy
import numpy as np

LIGHTER = 200_000
MOST = 524_288
BONES = 8
FAINT = 0.01
SOLID = {"MESH", "CURVE", "SURFACE", "FONT", "META"}


def rig():
    """The skeleton of a hero that the studio made."""
    return next((o for o in bpy.data.objects if o.type == "ARMATURE" and "dms" in o), None)


def is_part():
    """One part of a hero, made by the studio."""
    return "dms_part" in bpy.context.scene


def rest():
    """The grey, locked rest of the hero that lies beside such a part."""
    return [o for o in bpy.data.objects if o.get("dms_locked") and o.type == "MESH"]


def actors():
    """There are heroes in this file that only stand on the stage (cast.py)."""
    return any("dms_actor" in o for o in bpy.data.objects)


def shown():
    """Everything solid that goes to the studio."""
    return [o for o in bpy.context.view_layer.objects if o.type in SOLID and o.visible_get() and not o.get("dms_locked") and "dms_actor" not in o and "dms_map" not in o]


def fresh():
    """What is being changed in Edit Mode right now counts too."""
    for o in bpy.context.view_layer.objects:
        if o.mode == "EDIT":
            o.update_from_editmode()


def _corner_normals(me):
    out = np.zeros(3 * len(me.loops), np.float32)
    if hasattr(me, "corner_normals"):
        me.corner_normals.foreach_get("vector", out)
    else:
        me.calc_normals_split()
        me.loops.foreach_get("normal", out)
    return out.reshape(-1, 3)


def points_in(me):
    """How many points the game makes of a mesh: one point counts again wherever the texture, the shading or the material has an edge."""
    n = len(me.loops)
    if not n:
        return 0
    vert, uv = np.zeros(n, np.int32), np.zeros(2 * n, np.float32)
    me.loops.foreach_get("vertex_index", vert)
    if me.uv_layers.active:
        me.uv_layers.active.data.foreach_get("uv", uv)
    mat, size = np.zeros(len(me.polygons), np.int32), np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mat)
    me.polygons.foreach_get("loop_total", size)
    rows = [vert, np.repeat(mat, size), *np.round(uv.reshape(-1, 2) * 1e5).T, *np.round(_corner_normals(me) * 1e4).T]
    mix = np.zeros(n, np.uint64)
    with np.errstate(over="ignore"):
        for i, r in enumerate(rows):
            mix = (mix ^ r.astype(np.int64).astype(np.uint64)) * np.uint64(0x9E3779B97F4A7C15 + 2 * i)
            mix ^= mix >> np.uint64(29)
    return len(np.unique(mix))


def points_of(ob):
    """The same for an object with its modifiers."""
    e = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    try:
        me = e.to_mesh()
    except RuntimeError:
        return 0
    n = points_in(me) if me else 0
    e.to_mesh_clear()
    return n


def armature_of(ob):
    """The skeleton that moves an object."""
    if ob.parent_type == "ARMATURE" and ob.parent and ob.parent.type == "ARMATURE":
        return ob.parent
    return next((m.object for m in ob.modifiers if m.type == "ARMATURE" and m.object), None)


def real_bones(arm):
    """The names that count as bones of the hero."""
    if arm:
        return {b.name for b in arm.data.bones if b.use_deform}
    return {g.name for o in rest() for g in o.vertex_groups}


def lost_bones():
    """Bones of the hero that are gone or have another name."""
    arm = rig()
    if not arm:
        return []
    try:
        info = json.loads(arm["dms"])
    except ValueError:
        return []
    have = {b.name.lower() for b in arm.data.bones}
    return [n for n in info.get("bones") or [n for n in info.get("names") or [] if not n.startswith("$")] if n.lower() not in have]


def held(ob, bones):
    """(the points that follow no bone, those that follow more than the game takes)"""
    real = {g.index for g in ob.vertex_groups if g.name in bones}
    none, many = [], []
    for v in ob.data.vertices:
        w = [g.weight for g in v.groups if g.group in real and g.weight > 1e-4]
        if sum(w) < FAINT:
            none.append(v.index)
        elif len(w) > BONES:
            many.append(v.index)
    return none, many


def hangs(ob):
    """(its points should follow bones, the skeleton)"""
    if ob.type != "MESH" or ob.library or ob.data.library or ob.parent_type == "BONE" and ob.parent:
        return False, None
    if arm := armature_of(ob):
        return True, arm
    if arm := rig():
        return any(o.type == "MESH" and armature_of(o) is arm for o in bpy.data.objects), arm
    return is_part() and any(o.vertex_groups for o in rest()), None


def _pictures(tree, seen):
    for n in tree.nodes if tree else ():
        if n.type == "TEX_IMAGE" and n.image:
            yield n.image
        elif n.type == "GROUP" and n.node_tree and n.node_tree not in seen:
            seen.add(n.node_tree)
            yield from _pictures(n.node_tree, seen)


def lost_pictures():
    """Pictures of the model whose file is not there."""
    out = {}
    for o in shown():
        for s in o.material_slots:
            for im in _pictures(s.material.node_tree if s.material else None, set()):
                if im.source == "FILE" and not im.packed_file and not os.path.isfile(bpy.path.abspath(im.filepath, library=im.library)):
                    out[im.name] = im
    return list(out.values())


def file_name(im):
    return im.filepath.replace("\\", "/").split("/")[-1] or im.name


def words(names, most=6):
    return ", ".join(names[:most]) + (" and {} more".format(len(names) - most) if len(names) > most else "")


def _count(n, one):
    return "1 {}".format(one) if n == 1 else "{:,} {}s".format(n, one)


def nothing():
    """Why there is nothing to send."""
    return "The heroes on the stage are not sent, and there is no other model in this file." if actors() else "There is no model in this file, or it is hidden."


def negative_scales():
    """Visible meshes with an odd number of negative scale axes (inverted normals in Source 2)."""
    return [o for o in shown() if o.type == "MESH" and not o.library and o.matrix_world.determinant() < -1e-6]


def missing_uvs():
    """Visible meshes with faces but no UV map."""
    return [o for o in shown() if o.type == "MESH" and not o.library and len(o.data.polygons) > 0 and len(o.data.uv_layers) == 0]


def unnormalized(ob, bones):
    """Vertex indices whose deform bone weights don't add up to 1.0."""
    real = {g.index for g in ob.vertex_groups if g.name in bones}
    out = []
    for v in ob.data.vertices:
        w = [g.weight for g in v.groups if g.group in real and g.weight > 1e-4]
        s = sum(w)
        if s >= FAINT and len(w) <= BONES and abs(s - 1.0) > 0.05:
            out.append(v.index)
    return out


def animated_rig():
    """The skeleton to export an animation from."""
    if arm := rig():
        return arm
    ob = bpy.context.view_layer.objects.active
    if ob and ob.type == "ARMATURE" and "dms_actor" not in ob and "dms_map" not in ob:
        return ob
    for o in bpy.context.view_layer.objects:
        if o.type == "ARMATURE" and o.visible_get() and "dms_actor" not in o and "dms_map" not in o:
            if (o.animation_data and o.animation_data.action) or bpy.data.actions:
                return o
    return None


def look():
    """[{"kind", "stop", "text", "fix": [names of buttons]}], what is wrong; and how many points the game gets."""
    fresh()
    todo, total, out = shown(), 0, []
    for o in todo:
        total += points_of(o)
    if not todo or not total:
        return [{"kind": "empty", "stop": True, "text": nothing(), "fix": []}], 0
    if total > MOST:
        out.append({"kind": "points", "stop": True, "fix": ["lighter"], "text": "Too heavy: {:,} points in the game. It takes {:,} at most.".format(total, MOST)})
    elif total > LIGHTER:
        out.append({"kind": "points", "stop": False, "fix": ["lighter"], "text": "Heavy: {:,} points in the game. The studio makes the model lighter by itself, or you do it here.".format(total)})
    if gone := lost_bones():
        out.append({"kind": "bones", "stop": True, "fix": ["again"], "text": "{} of the hero {} gone or {} another name: {}. Press Ctrl+Z until they are back, or load the hero again.".format(
            _count(len(gone), "bone"), "is" if len(gone) == 1 else "are", "has" if len(gone) == 1 else "have", words(gone))})
    if lost := lost_pictures():
        out.append({"kind": "pictures", "stop": False, "fix": ["pictures", "folder"], "text": "{} not found: {}. The model has no colours there.".format(
            _count(len(lost), "picture"), words([file_name(im) for im in lost]))})
    none, many, unbal, bare, full, rough = 0, 0, 0, [], [], []
    for o in todo:
        does, arm = hangs(o)
        if not does:
            continue
        bones = real_bones(arm)
        a, b = held(o, bones)
        if arm and not armature_of(o):
            a = range(len(o.data.vertices))
        c = unnormalized(o, bones) if (armature_of(o) or not arm) else []
        none, many, unbal = none + len(a), many + len(b), unbal + len(c)
        bare += [o.name] * bool(a)
        full += [o.name] * bool(b)
        rough += [o.name] * bool(c)
    if none:
        out.append({"kind": "weights", "stop": False, "fix": ["weights"], "text": "{} {} no bone, in: {}. {} moves with whatever is nearest. Take the weights from the hero, so that it bends right.".format(
            _count(none, "point"), "follows" if none == 1 else "follow", words(bare), "It" if none == 1 else "That piece")})
    if many:
        out.append({"kind": "many", "stop": False, "fix": ["eight"], "text": "{} {} more than {} bones, in: {}. The game takes {}.".format(
            _count(many, "point"), "follows" if many == 1 else "follow", BONES, words(full), BONES)})
    if unbal:
        out.append({"kind": "norm", "stop": False, "fix": ["norm"], "text": "{} {} unbalanced bone weights, in: {}. Normalize them so animations bend cleanly.".format(
            _count(unbal, "point"), "has" if unbal == 1 else "have", words(rough))})
    if neg := negative_scales():
        out.append({"kind": "scale", "stop": False, "fix": ["scale"], "text": "Negative scale in: {}. Apply scale and recalculate normals so faces don't turn inside out.".format(
            words([o.name for o in neg]))})
    if no_uv := missing_uvs():
        out.append({"kind": "uv", "stop": False, "fix": ["uv"], "text": "No UV map on: {}. Add one so textures show up in Deadlock.".format(
            words([o.name for o in no_uv]))})
    return out, total
