# SPDX-License-Identifier: GPL-3.0-or-later
"""How the panel talks to Deadlock Modding Studio: small files in one folder that both look at. No network."""

import json
import os
import re
import time
import uuid

import bpy

V = 1
LATE = 15
FOLDERS = {}


def note():
    """Where the studio wrote down its folder when it added this panel."""
    return os.path.join(bpy.utils.user_resource("CONFIG"), "deadlock_studio.json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def folder():
    """The folder both look at, "" when it is not there."""
    for f in (note(), os.path.join(os.path.dirname(__file__), "place.json")):
        box = _read(f).get("box")
        if isinstance(box, str) and os.path.isdir(box):
            return box
    return ""


def home():
    """Where the studio keeps its Blender files."""
    box = folder()
    return os.path.dirname(os.path.abspath(box)) if box else ""


def status():
    """What the studio says about itself, None when it is closed."""
    box = folder()
    d = _read(os.path.join(box, "status.json")) if box else {}
    at = d.get("open")
    return d if isinstance(at, (int, float)) and abs(time.time() - at) < LATE else None


def new_id():
    return uuid.uuid4().hex


def ask(do, rid="", **more):
    """Puts a question into the folder; it is whole or not there. Returns its name."""
    rid = rid or new_id()
    path = os.path.join(folder(), rid + ".json")
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump({"v": V, "do": do, **more}, f)
    os.replace(path + ".part", path)
    return rid


def take_back(rid):
    """True: the studio had not seen it yet."""
    try:
        os.remove(os.path.join(folder(), rid + ".json"))
        return True
    except OSError:
        return False


def lost(rid, since):
    """The studio took it and was closed before it was done. `since`: when the one that is open now started."""
    try:
        return isinstance(since, (int, float)) and os.path.getmtime(os.path.join(folder(), "done", rid + ".json")) < since
    except OSError:
        return False


def answer(rid):
    """What the studio says to it, None while it says nothing."""
    path = os.path.join(folder(), rid + ".answer.json")
    d = _read(path)
    if "ok" not in d:
        return None
    try:
        os.remove(path)
    except OSError:
        pass
    return d


def stage(place):
    """The folder with the light of a map, "" when the studio did not make it."""
    path = os.path.join(folder(), "stage", str(place))
    return path if folder() and re.fullmatch("[a-z_]+", str(place)) and os.path.isfile(os.path.join(path, "stage.json")) else ""


def whole_map(place, file="parts.json"):
    """The folder with a map, "" when the studio did not make it. With "areas.json": the folder with what can be chosen of it."""
    path = os.path.join(folder(), "parts", str(place))
    return path if folder() and re.fullmatch("[a-z_]+", str(place)) and os.path.isfile(os.path.join(path, file)) else ""


def for_scene(rid, name):
    """The whole path of a hero that the studio made for the open scene, "" when it isn't one."""
    if not isinstance(name, str) or not name or os.path.basename(name) != name or not name.lower().endswith(".blend"):
        return ""
    path = os.path.join(folder(), rid, name)
    return path if folder() and os.path.isfile(path) else ""


def used(path):
    """Such a hero is in the scene, so its file can go."""
    try:
        os.remove(path)
        os.rmdir(os.path.dirname(path))
    except OSError:
        pass


def made(name):
    """The whole path of a file the studio made, "" when it isn't one."""
    if not isinstance(name, str) or not name or os.path.basename(name) != name or not name.lower().endswith(".blend"):
        return ""
    path = os.path.join(home(), name)
    return path if home() and os.path.isfile(path) else ""
