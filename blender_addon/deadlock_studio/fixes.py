# SPDX-License-Identifier: GPL-3.0-or-later
"""What the buttons under "Look for problems" do. Each returns what it did, in words, and is one step to undo."""

import math
import os
from contextlib import contextmanager

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import checks

GOAL = 190_000
SMALL = 300
SHAPES = {"ARRAY", "BEVEL", "BOOLEAN", "BUILD", "DECIMATE", "EDGE_SPLIT", "GEOMETRY_NODES", "NODES", "MASK", "MIRROR", "MULTIRES", "REMESH", "SCREW", "SKIN", "SOLIDIFY", "SUBSURF",
          "TRIANGULATE", "VOLUME_TO_MESH", "WELD", "WIREFRAME"}
OURS = "Lighter for Deadlock"


class Cannot(Exception):
    """Why a button can't do its work, for the user."""


@contextmanager
def object_mode():
    """Mesh data can only be changed safely in Object Mode; afterwards it is as it was."""
    ob = bpy.context.view_layer.objects.active
    was = ob.mode if ob else "OBJECT"
    if was != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    try:
        yield
    finally:
        if was != "OBJECT" and ob and ob.name in bpy.context.view_layer.objects:
            bpy.context.view_layer.objects.active = ob
            bpy.ops.object.mode_set(mode=was)


def _put_at(ob, mod, at):
    now = ob.modifiers.find(mod.name)
    if hasattr(ob.modifiers, "move"):
        ob.modifiers.move(now, at)
    else:
        with bpy.context.temp_override(object=ob, active_object=ob):
            bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=at)


def lighter(goal=GOAL):
    with object_mode():
        have = {o: checks.points_of(o) for o in checks.shown()}
        todo = {o: n for o, n in have.items() if o.type == "MESH" and n >= SMALL and not o.library}
        before = sum(have.values())
        if before <= goal:
            raise Cannot("The model is light enough already: {:,} points.".format(before))
        if not todo:
            raise Cannot("There is nothing here that could be made lighter.")
        fixed = before - sum(todo.values())
        share = max(0.01, (goal - fixed) / (before - fixed))
        mods = {}
        for o in todo:
            m = o.modifiers.get(OURS) or o.modifiers.new(OURS, "DECIMATE")
            m.decimate_type, m.ratio = "COLLAPSE", min(1.0, share * (m.ratio if m.ratio < 1 else 1.0))
            first = next((i for i, x in enumerate(o.modifiers) if x.type == "ARMATURE"), len(o.modifiers) - 1)
            if o.modifiers.find(m.name) > first:
                _put_at(o, m, first)
            mods[o] = m
        for turn in range(3):
            bpy.context.view_layer.update()
            now = sum(checks.points_of(o) for o in todo)
            if now + fixed <= goal * 1.02 or turn == 2:
                break
            for m in mods.values():
                m.ratio = max(0.005, m.ratio * (goal - fixed) / now * 0.98)
        stays = []
        for o, m in mods.items():
            if o.data.users > 1 or o.data.shape_keys or any(x.type in SHAPES and x != m for x in o.modifiers):
                stays.append(o.name)
                continue
            with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o], selected_editable_objects=[o]):
                bpy.ops.object.modifier_apply(modifier=m.name)
        bpy.context.view_layer.update()
        after = sum(checks.points_of(o) for o in checks.shown())
    text = "{:,} points before, {:,} now.".format(before, after)
    return text + (" In {} it is a modifier that you can still change.".format(checks.words(stays)) if stays else "")


class _Body:
    """The surface to take weights from, as triangles with the weights of their corners."""

    def __init__(self, obs, bones, posed):
        dg = bpy.context.evaluated_depsgraph_get()
        spots, tris, self.held = [], [], []
        for o in obs:
            e = o.evaluated_get(dg) if posed else None
            me = e.to_mesh() if posed else o.data
            M, start = np.array(o.matrix_world), len(self.held)
            names = {g.index: g.name for g in o.vertex_groups if g.name in bones}
            co = np.zeros(3 * len(me.vertices), np.float32)
            me.vertices.foreach_get("co", co)
            spots.append(co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3])
            mine = [{names[g.group]: g.weight for g in v.groups if g.group in names and g.weight > 1e-4} for v in me.vertices]
            self.held += mine
            me.calc_loop_triangles()
            t = np.zeros(3 * len(me.loop_triangles), np.int32)
            me.loop_triangles.foreach_get("vertices", t)
            t = t.reshape(-1, 3)
            has = np.array([bool(w) for w in mine], bool)
            tris.append(t[has[t].all(1)] + start if len(t) else t)
            if posed:
                e.to_mesh_clear()
        self.spots = np.concatenate(spots) if spots else np.zeros((0, 3))
        self.tris = np.concatenate(tris) if tris else np.zeros((0, 3), int)
        self.tree = BVHTree.FromPolygons(self.spots.tolist(), self.tris.tolist()) if len(self.tris) else None

    def at(self, p):
        """{bone: weight} of the closest place on the surface."""
        q, _n, i, _d = self.tree.find_nearest(Vector(p))
        a, b, c = self.tris[i]
        A, B, C = (self.spots[k] for k in (a, b, c))
        e, f, g = B - A, C - A, np.array(q) - A
        ee, ef, ff, ge, gf = e @ e, e @ f, f @ f, g @ e, g @ f
        d = ee * ff - ef * ef
        v, w = ((ff * ge - ef * gf) / d, (ee * gf - ef * ge) / d) if d > 1e-20 else (0.0, 0.0)
        out = {}
        for k, x in ((a, 1 - v - w), (b, v), (c, w)):
            for n, y in self.held[k].items():
                out[n] = out.get(n, 0.0) + y * max(0.0, float(x))
        best = {n: y for n, y in sorted(out.items(), key=lambda t: -t[1])[:checks.BONES] if y > 1e-3}
        s = sum(best.values())
        return {n: y / s for n, y in best.items()} if s > 1e-6 else {}


def _bind(ob, arm, got):
    """Hangs a loose piece on the skeleton, so that it stays where it is seen now although the hero stands in a pose."""
    if ob.data.users > 1:
        ob.data = ob.data.copy()
    back = np.linalg.inv(np.array(arm.matrix_world))
    M = np.array(ob.matrix_world)
    moved = {b.name: np.array(b.matrix @ b.bone.matrix_local.inverted()) for b in arm.pose.bones}
    keys = ob.data.shape_keys.key_blocks if ob.data.shape_keys else [ob.data]
    for block in keys:
        data = block.vertices if block is ob.data else block.data
        co = np.zeros(3 * len(data), np.float32)
        data.foreach_get("co", co)
        p = co.reshape(-1, 3) @ (back @ M)[:3, :3].T + (back @ M)[:3, 3]
        for i, w in got.items():
            if w:
                m = sum(x * moved[n] for n, x in w.items())
                p[i] = (np.linalg.inv(m) @ [*p[i], 1.0])[:3]
        data.foreach_set("co", p.astype(np.float32).ravel())
    ob.data.update()
    ob.parent, ob.parent_type = arm, "OBJECT"
    ob.matrix_parent_inverse = Matrix.Identity(4)
    ob.matrix_basis = Matrix.Identity(4)
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = arm


def _give(ob, i, weights, real):
    """`weights` for one point, in place of what it had on the hero's bones."""
    for k in [g.group for g in ob.data.vertices[i].groups]:
        if k in real and ob.vertex_groups[k].name not in weights:
            ob.vertex_groups[k].remove([i])
    for n, w in weights.items():
        (ob.vertex_groups.get(n) or ob.vertex_groups.new(name=n)).add([i], w, "REPLACE")


def weights(everything=False):
    """Bone weights from the closest place on the hero, for the points that have none; `everything`: for all points of the picked objects."""
    with object_mode():
        bpy.context.view_layer.update()
        picked = [o for o in checks.shown() if checks.hangs(o)[0] and (o.select_get() or not everything)]
        if everything and not picked:
            raise Cannot("Click the piece that should get new weights first.")
        done, names = 0, []
        for o in picked:
            arm = checks.armature_of(o)
            bones = checks.real_bones(arm or checks.rig())
            loose = not arm and checks.rig()
            todo = range(len(o.data.vertices)) if everything or loose else checks.held(o, bones)[0]
            if not len(todo):
                continue
            if o.data.users > 1:
                o.data = o.data.copy()
            others = checks.rest() + [x for x in checks.shown() if x.type == "MESH" and x is not o and x not in picked * bool(everything)]
            from_ = [x for x in others if (checks.armature_of(x) is (arm or loose) or x.get("dms_locked"))] + [o] * (not everything and not loose)
            body = _Body([x for x in from_ if any(g.name in bones for g in x.vertex_groups)], bones, posed=not arm)
            if body.tree is None:
                raise Cannot("There is no hero in this file to take weights from. Load the hero, then add your model with File, Append.")
            dg = bpy.context.evaluated_depsgraph_get()
            M = np.array((o.evaluated_get(dg) if not arm else o).matrix_world)
            got = {i: body.at((M @ [*o.data.vertices[i].co, 1.0])[:3]) for i in todo}
            if loose:
                _bind(o, loose, got)
            real = {g.index for g in o.vertex_groups if g.name in bones}
            for i, w in got.items():
                if w:
                    _give(o, i, w, real)
            done += sum(bool(w) for w in got.values())
            names.append(o.name)
        if not done:
            raise Cannot("Every point follows a bone already.")
        bpy.context.view_layer.update()
    return "{:,} points follow the hero now, in: {}.".format(done, checks.words(names))


def eight():
    """Only the strongest bones stay."""
    with object_mode():
        done = 0
        for o in checks.shown():
            does, arm = checks.hangs(o)
            if not does:
                continue
            bones = checks.real_bones(arm)
            real = {g.index for g in o.vertex_groups if g.name in bones}
            for i in checks.held(o, bones)[1]:
                all_ = {o.vertex_groups[g.group].name: g.weight for g in o.data.vertices[i].groups if g.group in real}
                best = dict(sorted(all_.items(), key=lambda t: -t[1])[:checks.BONES])
                s = sum(best.values())
                _give(o, i, {n: w / s for n, w in best.items()}, real)
                done += 1
        if not done:
            raise Cannot("No point follows more than {} bones.".format(checks.BONES))
        bpy.context.view_layer.update()
    return "{:,} points follow {} bones now.".format(done, checks.BONES)


def pictures(where=""):
    """Looks for lost pictures in a folder and the folders in it, and puts them into the file."""
    lost = checks.lost_pictures()
    if not lost:
        raise Cannot("No picture is missing.")
    where = where or (os.path.dirname(bpy.data.filepath) if bpy.data.filepath else "")
    if not where:
        raise Cannot("This file has no folder yet. Press \"Pick the folder\" and show where the pictures are.")
    want = {}
    for im in lost:
        if not im.library:
            want.setdefault(checks.file_name(im).lower(), []).append(im)
    found, seen, top = 0, 0, os.path.abspath(where)
    for at, folders, files in os.walk(top):
        if at[len(top):].count(os.sep) >= 5:
            folders.clear()
        folders[:] = [f for f in folders if not f.startswith((".", "$"))]
        for f in files:
            for im in want.pop(f.lower(), []):
                im.filepath = os.path.join(at, f)
                im.reload()
                im.pack()
                found += 1
        seen += len(files)
        if not want or seen > 50_000:
            break
    if not found:
        raise Cannot("They are not in {} either. Press \"Pick the folder\" and show where they are.".format(os.path.basename(top) or top))
    return "{} in the file now.".format("1 picture is" if found == 1 else "{} pictures are".format(found)) + (
        " Still missing: {}.".format(checks.words([checks.file_name(im) for v in want.values() for im in v])) if want else "")


def fix_scale():
    """Apply negative scale and recalculate face normals outward."""
    with object_mode():
        todo = checks.negative_scales()
        if not todo:
            raise Cannot("No object has negative scale.")
        names = []
        for o in todo:
            if o.data.users > 1:
                o.data = o.data.copy()
            with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o], selected_editable_objects=[o]):
                bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(o.data)
            bm.free()
            o.data.update()
            names.append(o.name)
        bpy.context.view_layer.update()
    return "Applied scale and fixed normals on: {}.".format(checks.words(names))


def fix_uv():
    """Add a Smart UV Project map to meshes without UVs."""
    with object_mode():
        todo = checks.missing_uvs()
        if not todo:
            raise Cannot("Every mesh already has a UV map.")
        names = []
        for o in todo:
            if o.data.users > 1:
                o.data = o.data.copy()
            o.data.uv_layers.new(name="UVMap")
            for ob in bpy.context.selected_objects:
                ob.select_set(False)
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
            bpy.ops.object.mode_set(mode="OBJECT")
            names.append(o.name)
        bpy.context.view_layer.update()
    return "Added UV maps to: {}.".format(checks.words(names))


def normalize_weights():
    """Scale deform bone weights so each vertex adds up to 1.0."""
    with object_mode():
        done = 0
        for o in checks.shown():
            does, arm = checks.hangs(o)
            if not does or (arm and not checks.armature_of(o)):
                continue
            bones = checks.real_bones(arm)
            real = {g.index for g in o.vertex_groups if g.name in bones}
            for i in checks.unnormalized(o, bones):
                vals = {o.vertex_groups[g.group].name: g.weight for g in o.data.vertices[i].groups if g.group in real and g.weight > 1e-4}
                s = sum(vals.values())
                if s > 1e-6:
                    _give(o, i, {n: w / s for n, w in vals.items()}, real)
                    done += 1
        if not done:
            raise Cannot("All bone weights are already balanced.")
        bpy.context.view_layer.update()
    return "Balanced weights on {:,} {}.".format(done, "point" if done == 1 else "points")


def pack_pictures():
    """Pack all external images referenced by shown materials into the .blend."""
    packed = 0
    seen = set()
    for o in checks.shown():
        for s in o.material_slots:
            for im in checks._pictures(s.material.node_tree if s.material else None, set()):
                if im in seen:
                    continue
                seen.add(im)
                if im.source == "FILE" and not im.packed_file and not im.library and os.path.isfile(bpy.path.abspath(im.filepath)):
                    im.pack()
                    packed += 1
    if not packed:
        raise Cannot("All pictures are already packed in the file.")
    return "Packed {} {} into the file.".format(packed, "picture" if packed == 1 else "pictures")


def make_material():
    """Create a Deadlock-ready PBR material and assign it to selected meshes."""
    with object_mode():
        picked = [o for o in bpy.context.selected_objects if o.type == "MESH" and not o.library and not o.get("dms_locked")]
        if not picked and (act := bpy.context.view_layer.objects.active) and act.type == "MESH" and not act.library and not act.get("dms_locked"):
            picked = [act]
        if not picked:
            raise Cannot("Click a mesh first.")
        mat = bpy.data.materials.new("Deadlock Material")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) or nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (220, 0)
        specs = (
            ("Color", "Color", -360, 260, None),
            ("Normal", "Normal", -360, 0, "Non-Color"),
            ("Roughness", "Roughness", -360, -240, "Non-Color"),
            ("Metalness", "Metalness", -360, -480, "Non-Color"),
            ("Ambient Occlusion", "Ambient Occlusion", -680, 260, "Non-Color"),
            ("Emission Mask", "Emission Mask", -680, 0, "Non-Color"),
        )
        for label_txt, name_txt, x, y, _cs in specs:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.name = name_txt
            tex.label = label_txt
            tex.location = (x, y)
            if name_txt == "Normal":
                nmap = nt.nodes.new("ShaderNodeNormalMap")
                nmap.location = (-80, 0)
                nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
                nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        for o in picked:
            if o.data.users > 1:
                o.data = o.data.copy()
            if o.data.materials:
                o.data.materials[0] = mat
            else:
                o.data.materials.append(mat)
    return "Added Deadlock Material to: {}.".format(checks.words([o.name for o in picked]))
