# SPDX-License-Identifier: GPL-3.0-or-later
"""Heroes as actors in the scene that is open: brought in from a file the studio made, and taken away again."""

import json
import os
import re
import uuid
from contextlib import contextmanager

import bpy
import numpy as np
from mathutils import Matrix, Vector

from .fixes import Cannot

MARK = "dms_actor"
HERO = "dms_hero"
NEVER = {"CAMERA", "LIGHT", "LIGHT_PROBE", "SPEAKER"}
LEFT = ("scenes", "worlds", "cameras", "lights", "lightprobes", "speakers", "texts")
SAME = 0.02


def heroes(scene=None):
    """The collections with a hero in this scene."""
    have = (scene or bpy.context.scene).collection.children_recursive
    return [c for c in have if MARK in c and HERO in c]


def is_actor(ob):
    """It came with a hero, so it is no part of the user's model."""
    return MARK in ob


def rig_in(coll):
    """The skeleton of the hero in this collection."""
    return next((o for o in coll.all_objects if o.type == "ARMATURE" and o.get(MARK) == coll.get(MARK) and HERO in o), None)


def hero_of(ob):
    """The collection of the hero that an object belongs to, or None."""
    return next((c for c in heroes() if ob and MARK in ob and ob.get(MARK) == c[MARK] and ob.name in c.all_objects), None)


@contextmanager
def away():
    """The heroes are out of sight, so that a copy that is saved for the studio has only the user's own model to show."""
    was = [o for o in bpy.data.objects if is_actor(o) and not o.library and not o.hide_viewport]
    for o in was:
        o.hide_viewport = True
    try:
        yield
    finally:
        for o in was:
            o.hide_viewport = False


def _everything():
    """{place in memory: (its list, the thing itself)} for all that is in the file."""
    out = {}
    for p in bpy.data.bl_rna.properties:
        if p.type == "COLLECTION" and p.identifier != "all_ids":
            for x in getattr(bpy.data, p.identifier):
                out[x.as_pointer()] = p.identifier, x
    return out


def _drop(kind, x):
    lot = getattr(bpy.data, kind)
    if hasattr(lot, "remove"):
        lot.remove(x)
        return True
    return False


def _free(name, before):
    """The name, or with a number behind it, so that nothing that was there before has it."""
    have = [(k, x.name) for k, x in before.values()]
    taken = {n for k, n in have if k in ("objects", "collections", "armatures")}
    moves = tuple(n for k, n in have if k == "actions")
    n = 1
    while True:
        want = name if n == 1 else "{} {}".format(name, n)
        if want not in taken and not any(m.startswith(want + ": ") for m in moves):
            return want
        n += 1


def _object_mode():
    ob = bpy.context.view_layer.objects.active
    if ob and ob.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def _curves(act):
    if hasattr(act, "layers"):
        return [c for la in act.layers for s in la.strips for bag in s.channelbags for c in bag.fcurves]
    return list(act.fcurves)


def _stretch(act, by):
    """The same speed in a scene with another number of pictures per second."""
    for c in _curves(act):
        n = len(c.keyframe_points)
        for what in ("co", "handle_left", "handle_right"):
            x = np.zeros(2 * n, np.float32)
            c.keyframe_points.foreach_get(what, x)
            x[::2] *= by
            c.keyframe_points.foreach_set(what, x)
        c.update()
    if act.use_frame_range:
        act.frame_start, act.frame_end = act.frame_start * by, act.frame_end * by


def _go_round(act):
    """A movement that ends as it began, like standing, goes on for as long as the scene lasts."""
    ends = {}
    todo = [c for c in _curves(act) if len(c.keyframe_points) > 1]
    for c in todo:
        a, b = ends.setdefault(c.data_path, ([], []))
        a.append(c.keyframe_points[0].co[1])
        b.append(c.keyframe_points[-1].co[1])
    for path, (a, b) in ends.items():
        a, b = np.array(a), np.array(b)
        off = np.abs(a - b).max()
        if path.endswith("rotation_quaternion"):
            off = min(off, np.abs(a + b).max())
        if off > SAME:
            return False
    for c in todo:
        if not c.modifiers:
            c.modifiers.new("CYCLES")
    return bool(todo)


def free_spot(scene):
    """The 3D cursor, or beside it if a hero stands there already."""
    step = 1.6 / _unit(scene)
    have = [r.matrix_world.translation for r in map(rig_in, heroes(scene)) if r]
    at = Vector(scene.cursor.location)
    while any((r - at).xy.length < step * 0.6 for r in have):
        at.x += step
    return at


def _unit(scene):
    """How many metres one step of Blender is in this scene."""
    u = scene.unit_settings
    return u.scale_length if u.system != "NONE" and u.scale_length > 0 else 1.0


def _load(path):
    """Everything the objects of the file need, but nothing else. Returns (the objects, all that is new)."""
    before = _everything()
    try:
        with bpy.data.libraries.load(path, link=False) as (there, want):
            want.objects = there.objects
            want.actions = there.actions
    except (OSError, RuntimeError):
        _clear(before)
        raise Cannot("{} could not be opened. It is damaged, or it was saved by a newer Blender.".format(os.path.basename(path))) from None
    return [o for o in want.objects if o], before


def _new(before):
    return [(k, x) for p, (k, x) in _everything().items() if p not in before]


def _clear(before):
    """Takes away what is new since then."""
    for want in ("objects", ""):
        for k, x in _new(before):
            if k == want or not want and k != "shape_keys":
                _drop(k, x)


def add(context, path, at=None):
    """Puts the hero of that file into the open scene, with its feet at `at` or on the 3D cursor. Returns its collection."""
    scene, layer = context.scene, context.view_layer
    at = Vector(scene.cursor.location if at is None else at)
    if not os.path.isfile(path):
        raise Cannot("The file with the hero is not there any more. Load it again.")
    if scene.library or scene.override_library:
        raise Cannot("This scene comes from another file and can't be changed here.")
    _object_mode()
    obs, before = _load(path)
    arm = next((o for o in obs if o.type == "ARMATURE" and "dms" in o), None)
    try:
        if not arm:
            raise Cannot("There is no hero in {}.".format(os.path.basename(path)))
        try:
            info = json.loads(arm["dms"])
            feet, fps = Matrix(info["c"]).translation, float(info["fps"])
        except (ValueError, TypeError, KeyError):
            raise Cannot("{} is not as the studio made it. Load the hero again.".format(os.path.basename(path))) from None
        return _place(scene, layer, at, obs, before, arm, str(info.get("hero") or ""), feet, fps)
    except Exception:
        _clear(before)
        raise


def _place(scene, layer, at, obs, before, arm, hero, feet, fps):

    for o in [o for o in obs if o.type in NEVER]:
        obs.remove(o)
        bpy.data.objects.remove(o)
    for k in LEFT:
        for kind, x in _new(before):
            if kind == k:
                _drop(k, x)
    for kind, x in _new(before):
        if kind == "libraries" and not x.users_id:
            _drop(kind, x)

    name = _free(re.sub(r"\.\d{3,}$", "", arm.name), before)
    shapes = {b.custom_shape for o in obs if o.type == "ARMATURE" for b in o.pose.bones if b.custom_shape}
    coll = bpy.data.collections.new(name)
    scene.collection.children.link(coll)
    for o in obs:
        if o not in shapes:
            coll.objects.link(o)
    layer.update()


    if arm.parent:
        was = arm.matrix_world.copy()
        arm.parent = None
        arm.matrix_world = was
        layer.update()
    for o in obs:
        if o is not arm and o.parent is None and o not in shapes:
            o.parent = arm
            o.matrix_parent_inverse = arm.matrix_world.inverted()
    big = Matrix.Scale(1.0 / _unit(scene), 4)
    foot = arm.matrix_world @ feet
    arm.matrix_world = Matrix.Translation(at) @ big @ Matrix.Translation(-foot) @ arm.matrix_world


    uid = uuid.uuid4().hex
    arm.name, arm.data.name = name, name
    del arm["dms"]
    arm[HERO] = coll[HERO] = hero or name
    for kind, x in _new(before):
        if x.library:
            continue
        try:
            x[MARK] = uid
        except TypeError:
            continue
        if kind == "images" and x.source in {"FILE", "TILED"} and not x.packed_file and os.path.isfile(bpy.path.abspath(x.filepath)):
            try:
                x.pack()
            except RuntimeError:
                pass


    by = scene.render.fps / scene.render.fps_base / fps
    for kind, x in _new(before):
        if kind == "actions":
            x.name = "{}: {}".format(name, re.sub(r"\.\d{3,}$", "", x.name))
            x.use_fake_user = True
            if abs(by - 1) > 1e-4:
                _stretch(x, by)
    ad = arm.animation_data
    if ad and ad.action:
        if hasattr(ad, "action_slot") and ad.action_slot is None and len(ad.action.slots):
            ad.action_slot = ad.action.slots[0]
        _go_round(ad.action)

    for o in layer.objects:
        if o.select_get():
            o.select_set(False)
    arm.hide_viewport = arm.hide_select = False
    arm.select_set(True)
    layer.objects.active = arm
    layer.update()
    return coll


def _hangs_on(o, gone):
    """It is a piece of one of these, although it lies elsewhere now."""
    up = o.parent
    while up:
        if up in gone:
            return True
        up = up.parent
    return any(m.type == "ARMATURE" and m.object in gone for m in o.modifiers)


def remove(coll):
    """Takes a hero away with all that came with it. What the user added to it stays, where it is seen now."""
    if MARK not in coll:
        raise Cannot("{} is not a hero that the panel put here.".format(coll.name))
    _object_mode()
    uid = coll[MARK]
    gone = {o for o in coll.all_objects if o.get(MARK) == uid}
    shapes = {b.custom_shape for o in gone if o.type == "ARMATURE" for b in o.pose.bones if b.custom_shape and b.custom_shape.get(MARK) == uid}
    gone |= {o for o in bpy.data.objects if o.get(MARK) == uid and o not in gone and _hangs_on(o, gone)}

    for o in [o for o in bpy.data.objects if o.parent in gone and o not in gone]:
        was = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = was
    above = [c for c in [s.collection for s in bpy.data.scenes] + list(bpy.data.collections) if coll.name in c.children and c.children[coll.name] == coll]
    for up in above or [bpy.context.scene.collection]:
        for o in coll.objects:
            if o not in gone and o.name not in up.objects:
                up.objects.link(o)
        for c in coll.children:
            if c.get(MARK) != uid and c.name not in up.children:
                up.children.link(c)
    for o in gone:
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(coll)


    copied = any(o.get(MARK) == uid and o not in shapes for o in bpy.data.objects)

    def left():
        return [(k, x) for k, x in _everything().values() if k != "libraries" and not x.library and x.get(MARK) == uid]
    while [1 for k, x in left() if k != "shape_keys" and x.users <= (x.use_fake_user and not copied) and _drop(k, x)]:
        pass
    if not copied:
        for _k, x in left():
            del x[MARK]
    bpy.context.view_layer.update()
