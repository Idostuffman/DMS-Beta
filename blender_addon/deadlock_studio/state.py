# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared state, IPC polling, and base operator classes for the Deadlock panel."""

import json
import os
import sys
import time

import bpy
from bpy.app.handlers import persistent

from . import box, cast, checks, maps, stage

VERSION = "1.6.0"
CLOSED = "Start Deadlock Modding Studio first."
NOT_HERE = "The map is not sent. To send a model, go to the scene it is in: the list of scenes is at the top right in Blender."
ONLY_HERE = "This is only for this PC. The map of real matches stays as it is."
FOR_PICTURES = "This map is for pictures and videos. It stays as it is in the game."
LONGEST = 600
OLDER = "This needs a newer version of the studio."
BARE = {"place": "", "name": "", "heroes": [], "lamps": False}
FIXES = {
    "lighter": ("Make it lighter", "deadlock.fix_lighter"),
    "weights": ("Copy bone weights", "deadlock.fix_weights"),
    "eight": ("Keep the strongest", "deadlock.fix_eight"),
    "norm": ("Normalize weights", "deadlock.fix_normalize"),
    "scale": ("Apply scale & normals", "deadlock.fix_scale"),
    "uv": ("Make UV map", "deadlock.fix_uv"),
    "pictures": ("Find pictures", "deadlock.fix_pictures"),
    "folder": ("Pick the folder", "deadlock.fix_folder"),
    "again": ("Load the hero again", "deadlock.load_again"),
}


class Now:
    """What the panel shows. It only draws this, and never works anything out while drawing."""

    studio = None
    asked = None
    said = ""
    bad = False
    ready = ""
    found = None
    points = 0
    picked = False
    scenes = {}
    maps = {}
    shown = None
    opened = None
    sheets = {}
    heavy = None
    file = 0
    dirty_scenes = True


def say(text, bad=False):
    Now.said, Now.bad = text, bad
    redraw()


def redraw():
    for wm in bpy.data.window_managers:
        for w in wm.windows:
            for a in w.screen.areas:
                if a.type == "VIEW_3D":
                    a.tag_redraw()


_items, _maps, _whole = [], [], []


def heroes(_self=None, _context=None):
    global _items
    want = [(str(h["key"]), str(h["name"]), "", i) for i, h in enumerate((Now.studio or {}).get("heroes") or [])] or [("", "No heroes", "", 0)]
    if want != _items:
        _items = want
    return _items


def _picked(_self, _context):
    Now.picked = True


def show_hero(key):
    """The hero that is open in the studio is the one in the list, until another one is picked."""
    wm = bpy.context.window_manager
    if any(i[0] == key for i in heroes()) and wm.deadlock_hero != key:
        wm.deadlock_hero = key
        Now.picked = False


def places(_self=None, _context=None):
    global _maps
    want = [(str(p["key"]), str(p["name"]), "", i) for i, p in enumerate((Now.studio or {}).get("places") or [])] or [("", "No maps", "", 0)]
    if want != _maps:
        _maps = want
    return _maps


def whole_maps(_self=None, _context=None):
    """The maps that can be opened."""
    global _whole
    want = [(str(p["key"]), str(p["name"]), "", i) for i, p in enumerate((Now.studio or {}).get("maps") or [])] or [("", "No maps", "", 0)]
    if want != _whole:
        _whole = want
    return _whole


def uid(scene):
    """It stays the same when the scene gets another name."""
    return getattr(scene, "session_uid", None) or scene.name


def see():
    """What is on the stage, for the panel to show."""
    Now.dirty_scenes = False
    any_ = any(cast.MARK in c for c in bpy.data.collections)
    now, there = {}, maps.look()
    for s in bpy.data.scenes:
        if any_ or stage.MARK in s:
            stage.keep_up(s)
            now[s.name] = {
                "place": stage.place(s),
                "name": stage.name(s),
                "heroes": [c.name for c in cast.heroes(s)] if any_ else [],
                "lamps": stage.has_lamps(s),
            }
    if (now, there) != (Now.scenes, Now.maps):
        Now.scenes, Now.maps = now, there
        redraw()


def show_place():
    """The map whose light is in the scene is the one in the list, until another one is picked."""
    scene = bpy.context.scene
    now = scene.name, (Now.scenes.get(scene.name) or BARE)["place"]
    if now[1] and now != Now.shown and any(i[0] == now[1] for i in places()):
        bpy.context.window_manager.deadlock_place = now[1]
    Now.shown = now


def show_choice():
    """What is chosen of the map in this scene is what the settings show, until something else is set."""
    scene, wm = bpy.context.scene, bpy.context.window_manager
    here = Now.maps.get(scene.name)
    c = here and here["choice"]
    now = scene.name, json.dumps(c)
    if c and now != Now.opened:
        if any(i[0] == here["place"] for i in whole_maps()):
            wm.deadlock_map = here["place"]
        wm.deadlock_how = "all" if c["areas"] == "all" else "parts"
        wm.deadlock_kinds, wm.deadlock_pictures, wm.deadlock_detail = set(c["kinds"]), c["pictures"], c["detail"]
        Now.heavy = None
    if c or Now.opened and Now.opened[0] != scene.name:
        Now.opened = now


def done(text, bad=False):
    """A button changed the stage."""
    Now.dirty_scenes = True
    see()
    show_place()
    show_choice()
    say(text, bad)


def working(win):
    """Something is being moved or drawn with the mouse, or a picture is being made. The scene must not change under it."""
    if hasattr(bpy.app, "is_job_running") and bpy.app.is_job_running("RENDER"):
        return True
    return any(o.bl_idname.startswith(("TRANSFORM_OT_", "MESH_OT_", "VIEW3D_OT_", "SCULPT_OT_", "PAINT_OT_", "OBJECT_OT_", "CURVES_OT_", "CURVE_OT_")) for o in getattr(win, "modal_operators", ()))


def put_in():
    """Brings what the studio made into the scene that asked for it. Tried again a fraction of a second later while the user is in the middle of something."""
    a = Now.asked
    wins = [w for wm in bpy.data.window_managers for w in wm.windows if a["do"] == "map" or uid(w.scene) == a["scene"]]
    why = ""
    pkg = sys.modules.get(__package__)
    is_working = getattr(pkg, "working", working)
    if a["file"] != Now.file:
        why = "Another file was opened meanwhile, so nothing was changed. Press the button again."
    elif not wins:
        why = "Another scene was opened meanwhile, so nothing was changed. Press the button again."
    elif is_working(wins[0]):
        return
    Now.asked = None
    try:
        if why:
            say(why, True)
            return
        go = {"stage": bpy.ops.deadlock.stage_put, "map": bpy.ops.deadlock.map_put}.get(a["do"], bpy.ops.deadlock.hero_put)
        more = {"want": json.dumps(a["want"])} if a["do"] == "map" else {}
        with bpy.context.temp_override(window=wins[0]):
            go("EXEC_DEFAULT", True, path=a["path"], **more)
    except RuntimeError as exc:
        say("Blender could not do it. {}".format(str(exc).strip().split("\n")[-1]), True)
    finally:
        if a["do"] == "hero":
            box.used(a["path"])


def open_file(path):
    """Opens a finished file in this window."""
    Now.ready = ""
    win = bpy.context.window or next((w for wm in bpy.data.window_managers for w in wm.windows), None)
    try:
        if win:
            with bpy.context.temp_override(window=win):
                bpy.ops.wm.open_mainfile(filepath=path)
        else:
            bpy.ops.wm.open_mainfile(filepath=path)
    except RuntimeError as exc:
        say("{} could not be opened. {}".format(os.path.basename(path), str(exc).strip()), True)
        return
    say("{} is open. Change what you like, then press \"Send to Studio\".".format(os.path.splitext(os.path.basename(path))[0]))


def listen():
    """What is new from the studio. Called by the timer (0.25 s while waiting, 1.5 s when idle)."""
    from . import ops_map

    seen = lambda d: (d is None, *((d or {}).get(k) for k in ("hero", "busy", "doing")), len((d or {}).get("parts") or []))  # noqa: E731
    was = seen(Now.studio)
    Now.studio = box.status()
    s = Now.studio or {}
    if s and not Now.picked:
        show_hero(s.get("hero"))
    if was != seen(Now.studio):
        redraw()
    maps.work()
    maps.settle()
    if Now.dirty_scenes:
        see()
    show_place()
    show_choice()
    if not Now.asked:
        return
    if Now.asked.get("path"):
        put_in()
        return
    got = box.answer(Now.asked["id"])
    if got is None:
        waited = time.time() - Now.asked["at"]
        if Now.studio is None and waited > 2 * box.LATE:
            why = "The studio was closed before it was done. Start it and try again."
        elif box.lost(Now.asked["id"], s.get("since")):
            why = "The studio was closed before it was done. Try again."
        elif waited > LONGEST and not s.get("doing"):
            why = "The studio gave no answer. Try again."
        else:
            if waited >= 3:
                redraw()
            return
        box.take_back(Now.asked["id"])
        Now.asked = None
        say(why, True)
        return
    if got["ok"] and Now.asked["do"] == "areas":
        a, Now.asked = Now.asked, None
        Now.sheets[a["place"]] = s.get("since")
        ops_map.go_on(a["place"], a["how"])
        return
    if got["ok"] and Now.asked["do"] == "map":
        a = Now.asked
        a["path"], a["want"] = box.whole_map(a["place"]), got.get("light") if isinstance(got.get("light"), dict) else {}
        if a["path"]:
            say("Blender brings the map in. It stands still for up to a minute.")
            a["wait"] = 1
        else:
            Now.asked = None
            say("What the studio made is not there. Try again.", True)
        return
    if got["ok"] and "scene" in Now.asked:
        a = Now.asked
        a["path"] = box.stage(a["place"]) if a["do"] == "stage" else box.for_scene(a["id"], got.get("file"))
        if a["path"]:
            put_in()
        else:
            Now.asked = None
            say("What the studio made is not there. Try again.", True)
        return
    more, Now.asked = Now.asked.get("said") or [], None
    say(" ".join([str(got.get("text") or ""), *(more if got["ok"] else ())]), not got["ok"])
    path = box.made(got.get("file")) if got["ok"] and got.get("file") else ""
    if not path:
        return
    if bpy.data.is_dirty:
        Now.ready = path
        redraw()
    else:
        open_file(path)


def tick():
    try:
        listen()
    except Exception as exc:  # noqa: BLE001
        print("Deadlock panel:", exc)
    return 0.25 if Now.asked else 1.5


@persistent
def forget(*_args):
    """Another file is open, or a step was taken back: what was found is not true any more."""
    Now.found = None
    Now.dirty_scenes = True
    stage.settle()
    maps.again()
    see()


@persistent
def another(*_args):
    Now.file += 1
    Now.opened = Now.heavy = None
    Now.dirty_scenes = True
    stage.opened()
    maps.opened()


@persistent
def saving(*_args):
    maps.settle(True)


@persistent
def changed(scene, graph):
    Now.dirty_scenes = True
    maps.moved(scene, graph)


def of_studio():
    """The open file is one that the studio made and keeps an eye on."""
    f = bpy.data.filepath
    return bool(f and box.home() and (checks.rig() or checks.is_part()) and os.path.normcase(os.path.dirname(os.path.abspath(f))) == os.path.normcase(box.home()))


class Asks:
    """A button that asks the studio for a file."""

    def send(self, do, text, rid="", keep=None, **more):
        try:
            Now.asked = {"id": box.ask(do, rid, **more), "do": do, "at": time.time(), **(keep or {})}
        except OSError as exc:
            say("The folder of the studio can't be written to. {}".format(exc.strerror or ""), True)
            return {"CANCELLED"}
        say(text)
        return {"FINISHED"}

    def closed(self):
        Now.studio = box.status()
        if Now.studio is None:
            say(CLOSED, True)
            self.report({"WARNING"}, CLOSED)
        return Now.studio is None

    def for_scene(self, scene):
        """What to remember when the answer goes into the open scene, None if it can't."""
        why = "" if (Now.studio or {}).get("places") else OLDER if (Now.studio or {}).get("heroes") else "The studio is still starting. Try again in a moment."
        if scene.library or scene.override_library:
            why = "This scene comes from another file and can't be changed here."
        if why:
            say(why, True)
        return None if why else {"scene": uid(scene), "file": Now.file}

    def load(self, key, scene=None):
        name = next((i[1] for i in heroes() if i[0] == key), "")
        if not name:
            say("The studio is still starting. Try again in a moment." if not (Now.studio or {}).get("heroes") else "The studio doesn't know this hero.", True)
            return {"CANCELLED"}
        text = "The studio makes {} ready. This takes about ten seconds.".format(name)
        if scene is None:
            return self.send("hero", text, hero=key)
        keep = self.for_scene(scene)
        return self.send("hero", text, keep=keep, hero=key, add=True) if keep else {"CANCELLED"}


class Puts:
    """What the timer calls when the studio is done, so that it is one step to undo."""

    bl_options = {"UNDO", "INTERNAL"}

    def work(self, context):
        raise NotImplementedError

    def execute(self, context):
        import traceback

        cast._object_mode()
        try:
            text = self.work(context)
        except Exception as exc:  # noqa: BLE001
            from . import fixes

            if isinstance(exc, fixes.Cannot):
                done(str(exc), True)
            else:
                traceback.print_exc()
                done("Something went wrong, and nothing was changed. Try again.", True)
            return {"CANCELLED"}
        Now.found = None
        done(text)
        return {"FINISHED"}
