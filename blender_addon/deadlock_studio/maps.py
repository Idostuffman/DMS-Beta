# SPDX-License-Identifier: GPL-3.0-or-later
"""A map from the game in a scene of its own, with the light that is built into it: the Sandbox, the Hideout, or the map of real matches, whole or in parts. Its lamps are Blender lights, and what is changed on them is seen on the walls at once."""

import io
import json
import math
import os
import time
import uuid

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import cast, choose, parts, stage
from .fixes import Cannot

MARK = "dms_map"
LAMP = "dms_lamp"
OWN = "dms_own"
INFO, VIEW = "dms_lamps", "dms_view"
SUNNY = "dms_sun"
REST, FROM = "dms_rest", "dms_from"
PLACES = ("sandbox", "hideout", "match")
INTO = ("sandbox", "hideout")
SUN = {"hideout"}
INCH = 0.0254
MOST = 4.0
GREY = np.array([0.2126, 0.7152, 0.0722])
SETTLED = 1.5


class Held:
    """What is worked out for one map, so that a change is quick. Nothing in it is lost when it goes."""

    all = {}

    def __init__(self, coll):
        t = parts.Table.of(coll).t
        if VIEW in coll:
            with np.load(io.BytesIO(bytes(coll[VIEW])), allow_pickle=False) as z:
                d = {k: z[k] for k in z.files}
        else:
            no = {"start": np.zeros(1, int), "parts": np.zeros((0, 3), np.uint8), "alls": np.zeros(0, np.uint8)}
            d = {"ids": [], "live": np.zeros(0, bool), "blocks": np.zeros(0, np.uint32), "points": np.zeros(0, np.uint32), **no, **{k + "2": v for k, v in no.items()}}
            d["light"] = np.zeros((int(t["rows"].max(initial=0)) + 1, 6, 3), np.float32)
            d["light"][t["rows"]] = t["around"]
            d["light"] = d["light"].reshape(-1, 3)
        self.ids, self.live = [str(x) for x in d["ids"]], d["live"]
        self.at = {k: i for i, k in enumerate(self.ids)}
        self.walls = d["start"], d["blocks"].astype(np.int64), d["parts"], d["alls"]
        self.points = d["start2"], d["points"].astype(np.int64), d["parts2"], d["alls2"]
        self.light = d["light"].astype(np.float32)
        self.pixels = None
        self.edition = coll["dms_edition"]
        self.reset()

    def reset(self):
        """As in the game."""
        self.now, self.whole, self.sums = {}, None, None
        self.more = [None, None]
        self.shown = None

    def _part(self, lot, i):
        start, who, parts, alls = lot
        s = slice(start[i], start[i + 1])
        return who[s], parts[s], alls[s, None]

    def change(self, lamps, whole):
        """The light when these lamps give something else, {number: (factor, rest) as in `turned`}: (what the walls' light is multiplied by and what comes on top or None, the light of the points),"""
        first = self.sums is None
        if first:
            self.sums = [np.ones((int(n), 3), np.float32) for n in (SIDE * SIDE, len(self.light))]
            for s, lot in zip(self.sums, (self.walls, self.points)):
                for i in np.flatnonzero(self.live):
                    who, p, _q = self._part(lot, i)
                    s[who] -= p / np.float32(255)
        new, moved, none = {k: f for k, f in lamps.items() if k in self.at}, False, (1.0, (0.0,) * 3)
        for k in {*self.now, *new}:
            a, b, i = self.now.get(k, none), new.get(k, none), self.at[k]
            if a == b:
                continue
            moved = True
            for n, lot in enumerate(() if self.live[i] else (self.walls, self.points)):
                who, p, q = self._part(lot, i)
                self.sums[n][who] += p * np.float32((b[0] - a[0]) / 255)
                if a[1] != b[1]:
                    if self.more[n] is None:
                        self.more[n] = np.zeros_like(self.sums[n])
                    self.more[n][who] += q * ((np.array(b[1]) - a[1]) / 255).astype(np.float32)
        out = []
        for n, (s, lot) in enumerate(zip(self.sums, (self.walls, self.points))):
            if not first and not moved and self.whole and self.whole[n] == whole[n]:
                out.append(None)
                continue
            g = np.maximum(s, 0) * np.array(whole[n], np.float32)
            top = None if self.more[n] is None else np.maximum(self.more[n], 0) * np.array(whole[n], np.float32)
            for i in np.flatnonzero(self.live):
                (who, p, q), (f, rest) = self._part(lot, i), new.get(self.ids[i], none)
                g[who] += p * np.float32(f / 255)
                if any(rest):
                    top = np.zeros_like(g) if top is None else top
                    top[who] += q * (np.array(rest) / 255).astype(np.float32)
            out.append((g, top))
        self.now, self.whole = new, whole
        if out[1] is not None:
            g, top = out[1]
            out[1] = g * self.light if top is None else g * self.light + top * self.light.sum(1, keepdims=True)
        return tuple(out)


SIDE = 2048


class Now:
    """What still has to be done."""

    due = False
    keep = {}
    seen = []
    fresh = False
    dirty = True
    counted = {}


def state(scene):
    """{"id", "place", "name"} of the map in this scene, or None."""
    try:
        d = json.loads(scene.get(MARK, ""))
        return d if isinstance(d, dict) and d.get("place") in PLACES and "id" in d else None
    except (ValueError, TypeError):
        return None


def scene_of(place):
    """The scene with this map, or None."""
    return next((s for s in bpy.data.scenes if (state(s) or {}).get("place") == place and not s.library), None)


def is_ours(x):
    """It came with the map, so it is no part of the user's model."""
    return bool(x) and MARK in x


def _mine(lot, uid):
    return [x for x in lot if x.get(MARK) == uid]


def _top(scene, uid):
    """The collection that holds the map."""
    return next((c for c in scene.collection.children_recursive if c.get(MARK) == uid and parts.TABLE in c), None)


def _infos(coll):
    return {x["id"]: x for x in json.loads(coll[INFO])}


def lamps(scene, uid):
    """{number: the light of the map}. Of a lamp the user has doubled, the first one counts."""
    out = {}
    for o in scene.objects:
        if o.type == "LIGHT" and o.get(MARK) == uid and LAMP in o:
            k = o[LAMP]
            if k not in out or (o.name != o.get("dms_name"), o.name) < (out[k].name != out[k].get("dms_name"), out[k].name):
                out[k] = o
    return out


def sun_of(scene, uid):
    return next((o for o in scene.objects if o.type == "LIGHT" and o.get(MARK) == uid and "dms_sun" in o), None)


def chosen(ob):
    """The lamp that is picked: its light, else None."""
    return ob if ob and ob.type == "LIGHT" and MARK in ob and LAMP in ob else None


def _linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4)


def _screen(c):
    c = np.asarray(c, float).clip(0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def gains(strength, color):
    """One factor for each colour, as the studio takes a strength and a tint (_gains in tools/map_light.py)."""
    c = [float(x) for x in color]
    lin = np.ones(3) if max(c) == min(c) else _linear(c)
    grey = float(lin @ GREY) if max(c) != min(c) else 1.0
    if grey < 1e-6:
        lin, grey = np.ones(3), 1.0
    return tuple(float(x) for x in strength * lin / grey)


def wanted(own, e):
    """The light a lamp should have, where `own` is what it has in the game, as the studio does it (lamp_light in tools/map_light.py)."""
    most = max(own)
    if e.get("light") is not None:
        return e.get("strength", 1.0) * most * _linear(e["light"])
    want = np.asarray(own, float) * gains(e.get("strength", 1.0), e.get("color") or (1, 1, 1))
    over = float(want.max()) / (MOST * most) if most > 0 else 0.0
    return want / over if over > 1 else want


def turned(own, want):
    """(factor, rest) for this lamp, as the studio does it (turned in tools/map_lamps.py): factor * own + rest * (red + green + blue of own) is what it should give."""
    c, w = np.asarray(own, float), np.asarray(want, float)
    if not c.max() > 0:
        return 1.0, (0.0,) * 3
    g = float((w[c > 0] / c[c > 0]).min())
    rest = w - g * c
    rest[rest < 5e-4 * c.max()] = 0
    return (g, tuple(float(x) for x in rest / c.sum())) if rest.any() else (float(w.max() / c.max()), (0.0,) * 3)


def _shines(light):
    """What a light gives for each colour, with all of Blender's own settings for it."""
    c = np.array(light.color[:], float)
    if getattr(light, "use_temperature", False):
        c = c * np.array(light.temperature_color[:], float)
    return np.maximum(c * light.energy * 2 ** getattr(light, "exposure", 0.0), 0)


def _set_on(o):
    """What the user has set on a lamp, in the words of the studio, and nothing when it is as in the game: {"strength": how bright its brightest colour is, "light": its colour if that is another one}."""
    if o is None:
        return {"strength": 0.0}
    now, was = _shines(o.data), np.array(o.data.get(OWN, (1, 1, 1, 1))[:], float)
    was = was[:3] * was[3]
    top, own = float(now.max()), float(was.max())
    if own <= 0:
        return {}
    e = {"strength": round(top / own, 4)}
    if e["strength"] > 0 and np.abs(_screen(now / top) - _screen(was / own)).max() > 1e-3:
        e["light"] = [round(float(x), 5) for x in _screen(now / top)]
    return {} if "light" not in e and abs(e["strength"] - 1) < 2e-3 else e


def _sun_set(o):
    """Only what is different from the game."""
    own = json.loads(o["dms_sun"])
    out, said, light = {}, "", o.data
    c = np.array(light.color[:], float)
    if getattr(light, "use_temperature", False):
        c = c * np.array(light.temperature_color[:], float)
    top = max(1.0, float(c.max()))
    times = light.energy * 2 ** getattr(light, "exposure", 0.0) * top / own["energy"]
    if abs(times - 1) > 2e-3:
        out["strength"] = round(min(times, MOST), 4)
        said = "The sun can be at most 4 times as strong as in the game." if times > MOST + 1e-3 else said
    if np.abs(c / top - own["color"]).max() > 1e-3:
        out["color"] = [round(float(x), 5) for x in _screen(c / top)]
    z = o.matrix_world.to_3x3().col[2].normalized()
    x, y = -z.y, z.x
    height = math.degrees(math.asin(max(-1.0, min(1.0, z.z))))
    turn = math.degrees(math.atan2(y, x))
    if height < -0.05:
        said = "The sun can't go below the horizon, so it will stand right on it."
    if (Vector(own["from"]) - Vector((x, y, z.z))).length > 2e-3:
        out["height"] = round(max(0.0, min(90.0, height)), 3)
        if abs(z.z) < 0.9999:
            out["turn"] = round(turn, 3)
    return out, said


def settings(scene):
    """(the settings for the studio, [what the user should know about them])"""
    s, p, said = state(scene), scene.deadlock_map, []
    if s is None:
        raise Cannot("There is no map in this scene. Open one first.")
    if s["place"] not in INTO:
        raise Cannot("The map of real matches is only for pictures and videos. It stays as it is in the game.")
    out = {"place": s["place"], **{k: {"strength": round(getattr(p, k + "_strength"), 4), "color": [round(x, 5) for x in getattr(p, k + "_color")]} for k in ("walls", "heroes")}}
    if s["place"] in SUN:
        o = sun_of(scene, s["id"])
        got, why = _sun_set(o) if o else ({"strength": 0.0}, "")
        said += [why] * bool(why)
        if got:
            out["sun"] = got
    else:
        out["sky"] = {"strength": round(p.sky_strength, 4), "color": [round(x, 5) for x in p.sky_color]}
    out_, many = changed(scene)
    if out_:
        out["lamps"] = out_
    if many:
        said.append("{} lamp{} brighter than the studio can make {}, which is 4 times as in the game.".format(many, " is" if many == 1 else "s are", "it" if many == 1 else "them"))
    top = _top(scene, s["id"])
    bpy.context.view_layer.update()
    things, no, copies = parts.changes(top)
    things = {**json.loads(top.get(REST, "{}")), **things}
    if things:
        out["things"], out["things_of"] = things, json.loads(top[parts.INFO])["stamp"]
    for why, n in no.items():
        said.append("{} you changed {} in Blender only. {}".format("1 thing" if n == 1 else "{} things".format(n), "stays" if n == 1 else "stay", why).strip())
    if copies or theirs(scene) > copies:
        said.append("What you added stays in Blender.")
    return out, said


def changed(scene):
    """({number: what is set} of the lamps that are not as in the game, how many of them are brighter than the studio can make them). One that was deleted is off."""
    s = state(scene)
    top = _top(scene, s["id"]) if s else None
    if top is None:
        return {}, 0
    have = lamps(scene, s["id"])
    out = {k: e for k, e in ((k, _set_on(have.get(k))) for k in top["dms_ids"].split()) if e}
    many = sum(e["strength"] > MOST + 1e-3 for e in out.values())
    return {k: {**e, "strength": min(e["strength"], MOST)} for k, e in out.items()}, many


def take(scene, d):
    """The other way: brings the studio's settings into the scene."""
    s, p = state(scene), scene.deadlock_map
    for k in ("walls", "heroes", "sky"):
        e = d.get(k) or {}
        setattr(p, k + "_strength", e.get("strength", 1.0))
        setattr(p, k + "_color", e.get("color", (1, 1, 1)))
    top = _top(scene, s["id"])
    infos, want = _infos(top), d.get("lamps") or {}
    _missing(scene, top, infos)
    for k, o in lamps(scene, s["id"]).items():
        _as_game(o, infos[k])
        if k in want:
            c = wanted(infos[k]["color"], want[k])
            most = float(c.max())
            if most > 0:
                o.data.color = [float(x) for x in c / most]
            o.data.energy = infos[k]["energy"] * most
    if s["place"] in SUN:
        _sun_in(scene, top, d.get("sun") or {})
    Now.due = True


def _take_things(scene, d):
    """What the studio has set for things, into a map that has just come. Returns what the user should know."""
    top = _top(scene, state(scene)["id"])
    if not d.get("things"):
        return ""
    if d.get("things_of") != json.loads(top[parts.INFO])["stamp"]:
        return "Deadlock was updated since you moved things in this map, so they stand where the game has them now."
    top[REST] = json.dumps(parts.take(top, d["things"]))
    return ""


def _axes(v):
    """From the game's axes to Blender's, as the studio's heroes stand."""
    return Vector((v[1], -v[0], v[2]))


def _info(lamp, n):
    """What Blender needs of a lamp of the map. Its brightest colour is full, and the energy carries the rest: so 1 on the panel's slider is as bright as in the game."""
    d, far, top = {"id": lamp["id"], "name": "Lamp {}".format(n), "live": lamp["live"], "blocks": lamp.get("blocks", 1000)}, lamp["range"], max(lamp["color"])
    d["color"] = [x / top for x in lamp["color"]] if top > 0 else [1.0, 1.0, 1.0]
    x, y, z = -_axes(lamp["left"]), _axes(lamp["up"]), -_axes(lamp["forward"])
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = _axes(lamp["at"]) * INCH
    d["matrix"] = [list(r) for r in m]
    d["energy"] = 4 * lamp["strength"] * max(top, 0)
    d["range"], d["angle"], d["blend"] = far * INCH, 0.0, 0.0
    if lamp["kind"] == "barn":
        b = lamp["barn"]
        d["angle"] = 2 * math.atan(max(b["size"]) * (1 + b["spread"] * far) / far)
        d["blend"] = min(1.0, max(b["soft"]))
    elif lamp["outer"] < 85:
        d["angle"], d["blend"] = 2 * math.radians(lamp["outer"]), 1 - min(1.0, lamp["inner"] / max(lamp["outer"], 1e-3))
    return d


def _as_game(o, d):
    li = o.data
    for k, v in (("use_temperature", False), ("exposure", 0.0), ("normalize", True)):
        stage._set(li, k, v)
    li.color, li.energy = d["color"], d["energy"]
    li[OWN] = [*d["color"], max(d["energy"], 1e-6)]
    o.hide_viewport = o.hide_render = False
    if o.name in bpy.context.view_layer.objects:
        o.hide_set(False)
    _back(o, d)


def _back(o, d):
    """Puts a lamp where it belongs. True: it was somewhere else."""
    m = Matrix(d["matrix"])
    if o.parent is None and all(abs(a - b) < 1e-3 for r, q in zip(o.matrix_basis, m) for a, b in zip(r, q)):
        return False
    o.parent = None
    o.matrix_basis = m
    return True


def _missing(scene, top, infos):
    """Makes the lamps that are not there."""
    uid = top[MARK]
    have, coll = lamps(scene, uid), next((c for c in top.children if "dms_lights" in c), None)
    if coll is None:
        coll = bpy.data.collections.new("Lamps")
        coll[MARK], coll["dms_lights"] = uid, 1
        top.children.link(coll)
    others = next((c for c in bpy.data.collections if c.get(MARK) == uid and "dms_link" in c), None)
    for k, d in infos.items():
        if k in have:
            continue
        li = bpy.data.lights.new(d["name"], "SPOT" if d["angle"] else "POINT")
        if d["angle"]:
            li.spot_size, li.spot_blend = min(d["angle"], math.pi), d["blend"]
        li.shadow_soft_size = 0.05
        li.use_shadow = False
        li.use_custom_distance, li.cutoff_distance = True, max(d["range"], 0.01)
        o = bpy.data.objects.new(d["name"], li)
        o[LAMP], o["dms_name"] = k, o.name
        o[MARK] = li[MARK] = uid
        if not d["live"] and d["blocks"] < 20:
            o["dms_faint"] = 1
        o.lock_location = o.lock_rotation = o.lock_scale = (True,) * 3
        o.empty_display_size = 0.2
        o.show_in_front = True
        coll.objects.link(o)
        if others:
            o.light_linking.receiver_collection = others
        _as_game(o, d)


def _sun_in(scene, top, want):
    """The sun as in the game, with what is set. One that was deleted is made again."""
    o = sun_of(scene, top[MARK])
    if o is None and SUNNY not in top:
        return
    if o is None:
        d = json.loads(top[SUNNY])
        o = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
        o.data.angle = d["angle"]
        top.objects.link(o)
        _sun_marks(o, top[MARK], d)
    own, li = json.loads(o["dms_sun"]), o.data
    for k, v in (("use_temperature", False), ("exposure", 0.0)):
        stage._set(li, k, v)
    o.hide_viewport = o.hide_render = False
    li.color = [float(x) for x in _linear(want["color"])] if "color" in want else own["color"]
    li.energy = own["energy"] * want.get("strength", 1.0)
    f = own["from"]
    turn, height = math.radians(want.get("turn", math.degrees(math.atan2(f[1], f[0])))), math.radians(want.get("height", math.degrees(math.asin(max(-1, min(1, f[2]))))))
    to = _axes((math.cos(height) * math.cos(turn), math.cos(height) * math.sin(turn), math.sin(height)))
    o.parent = None
    o.matrix_basis = Matrix.Translation(Vector(own["at"])) @ to.to_track_quat("Z", "Y").to_matrix().to_4x4()


def _world(scene, d):
    """The sky gets a node for its tint, and one for the light it gives to heroes."""
    t = scene.world.node_tree
    for key in ("show", "light"):
        b = t.nodes[key]
        n = t.nodes.new("ShaderNodeVectorMath")
        n.operation, n.name = "MULTIPLY", "map " + key
        stage._put(n.inputs[0], b.inputs["Color"].links[0].from_socket)
        n.inputs[1].default_value = (1, 1, 1)
        stage._put(b.inputs["Color"], n.outputs[0])


def load(context, folder, want=None):
    """Opens the map of that folder in a scene of its own, which `context.window` then shows. If it is open already, things come and go until it is what was chosen now, and all that the user did stays."""
    if bpy.app.version < (4, 3, 0):
        raise Cannot("Your Blender is too old to show a map. It needs Blender 4.3 or newer.")
    d = parts.read(folder)
    if d["place"] not in PLACES:
        raise Cannot("This panel doesn't know this map. In the studio, open Settings, then \"Check My Setup\", and update the panel.")
    win, scene = context.window, scene_of(d["place"])
    back = win.scene
    Now.dirty = True
    if scene is not None:
        win.scene = scene
        many = _again(scene, d, folder)
        work(True)
        return scene, many, ""
    scene = bpy.data.scenes.new("Deadlock " + d["name"])
    before, uid = cast._everything(), uuid.uuid4().hex
    try:
        win.scene = scene
        many = _build(context, scene, d, folder, uid)
        take(scene, want or {})
        said = _take_things(scene, want or {})
        work(True)
    except Exception:
        _clear(scene)
        cast._clear(before)
        win.scene = back
        bpy.data.scenes.remove(scene)
        raise
    return scene, many, said


def _baked(uid, folder, d):
    """The picture with the baked light."""
    light = bpy.data.images.load(os.path.join(folder, d["files"]["light"]))
    if not light.size[0]:
        bpy.data.images.remove(light)
        raise Cannot("The map is not there or not whole. Open it again.")
    light[MARK], light["dms_light"] = uid, 1
    light.pack()
    return light


def _light_pictures(uid, folder, d):
    """The baked light, what it is multiplied with, and what comes on top."""
    light = _baked(uid, folder, d)
    light.name = "Deadlock baked light"
    change = bpy.data.images.new("Deadlock changed light", SIDE, SIDE, float_buffer=True, is_data=True)
    change.generated_color = (1, 1, 1, 1)
    more = bpy.data.images.new("Deadlock added light", SIDE, SIDE, float_buffer=True, is_data=True)
    more.generated_color = (0, 0, 0, 1)
    change["dms_change"], more["dms_more"] = 1, 1
    change[MARK] = more[MARK] = uid
    return light, change, more


def _pictures(uid):
    """The same three, as they are in the file."""
    return tuple(next(i for i in _mine(bpy.data.images, uid) if k in i) for k in ("dms_light", "dms_change", "dms_more"))


def _lamps_of(top, d, folder):
    """The lamps that belong to what is chosen, as `_info` has them, and those the user has changed before. Those of the Sandbox and the Hideout are always all there, as they go into the game together."""
    with open(os.path.join(folder, d["files"]["lamps"]), encoding="utf-8") as f:
        told = json.load(f)
    some = [(n, x) for n, x in enumerate(told["lamps"]) if x["baked"] or x["live"]]
    c = d["choice"]
    sheet = choose.Sheet.of(folder) if d["place"] not in INTO and c["areas"] != "all" else None
    if sheet:
        on = choose.Chosen(sheet, c["areas"], c["boxes"])

        def here(x, y):
            return any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in on.boxes) or (on.at(x, y) or (sheet.rest or {}).get("key")) in on.on
        some = [(n, x) for n, x in some if here(*x["at"][:2])]
    return {x["id"]: _info(x, n + 1) for n, x in some}, told["sun"] or {}


def _view_in(top, d, folder):
    """Which part of the light is from which lamp, if the studio found that out."""
    if d["files"].get("view"):
        with open(os.path.join(folder, d["files"]["view"]), "rb") as f:
            parts.keep(top, VIEW, f.read())
    elif VIEW in top and json.loads(top[parts.INFO])["map"] != d["map"]:
        del top[VIEW]


def _build(context, scene, d, folder, uid):
    top = bpy.data.collections.new("Deadlock " + d["name"])
    walls = bpy.data.collections.new("The map")
    scene.collection.children.link(top)
    top.children.link(walls)
    top[MARK] = walls[MARK] = uid
    walls["dms_walls"] = 1
    pictures = _light_pictures(uid, folder, d)
    top[FROM] = d["files"]["light"]
    for k in d["kinds"]:
        c = bpy.data.collections.new(parts.CALLED.get(k, k))
        c[MARK], c["dms_kind"] = uid, k
        c.hide_select = k in parts.FIXED
        walls.children.link(c)
    many = parts.show(top, d, folder, pictures, d["place"] in SUN)
    _view_in(top, d, folder)
    infos, told = _lamps_of(top, d, folder)
    top[INFO], top["dms_ids"] = json.dumps(list(infos.values())), " ".join(infos)

    link = bpy.data.collections.new("Not for the map")
    link[MARK], link["dms_link"] = uid, 1
    link.use_fake_user = True
    link.children.link(walls)
    link.collection_children[0].light_linking.link_state = "EXCLUDE"

    scene[MARK] = json.dumps({"id": uid, "place": d["place"], "name": d["name"]})
    stage.apply(scene, os.path.join(folder, d["files"]["stage"]))
    _world(scene, d)
    sun = next(o for o in scene.objects if stage.is_ours(o) and o.type == "LIGHT")
    if d["place"] in SUN:
        _adopt(scene, sun, top, uid, d, told)
    elif d["place"] in INTO:
        sun.hide_viewport = sun.hide_render = True
    _missing(scene, top, infos)
    _start(context, scene, _where(d, folder, top), top, uid)
    return many


def _again(scene, d, folder):
    """The map that is open gets other parts, pictures or a newer light. What the user set stays."""
    uid = state(scene)["id"]
    top = _top(scene, uid)
    if top is None:
        raise Cannot("The collection with the map was deleted. Close this map and open it again.")
    pictures, same = _pictures(uid), json.loads(top[parts.INFO])["map"] == d["map"]
    if top.get(FROM) != d["files"]["light"]:
        new = _baked(uid, folder, d)
        pictures[0].user_remap(new)
        bpy.data.images.remove(pictures[0])
        new.name = "Deadlock baked light"
        pictures, top[FROM] = (new, *pictures[1:]), d["files"]["light"]
    _view_in(top, d, folder)
    set_ = changed(scene)[0] if same else {}
    many = parts.show(top, d, folder, pictures, d["place"] in SUN)
    infos, _sun = _lamps_of(top, d, folder)
    old, have = _infos(top), lamps(scene, uid)
    infos.update({k: old[k] for k in set_ if k not in infos and k in old})
    off = {k for k, e in set_.items() if k not in have}
    bpy.data.batch_remove([o for k, o in have.items() if k not in infos])
    top[INFO], top["dms_ids"] = json.dumps(list(infos.values())), " ".join(infos)
    _missing(scene, top, {k: x for k, x in infos.items() if k not in off})
    if not same:
        top[REST] = "{}"
    Held.all.pop(uid, None)
    return many


def _where(d, folder, top):
    """Where to look from first: {"at", "turn"}, with "above" when it is a place in the air."""
    c = d["choice"]
    sheet = choose.Sheet.of(folder)
    if c["areas"] == "all" or not sheet:
        return d["start"]
    some = [a for a in sheet.areas if a["key"] in c["areas"]]
    begin = next((a["start"] for a in some if a.get("start")), None)
    if begin and begin.get("at"):
        return begin
    if c["boxes"]:
        b = c["boxes"][0]
        x, y, wide = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(b[2] - b[0], b[3] - b[1])
    elif some:
        (x, y), wide = some[0]["label"], math.sqrt(sheet.sizes[some[0]["key"]])
    else:
        return d["start"]
    z, on = sheet.z, sheet.pick(c)
    near = on & (np.abs((z["lo"] + z["hi"])[:, :2] / 2 - (x, y)).max(1) < wide / 2)
    high = float(np.percentile(z["hi"][near if near.any() else on][:, 2], 50))
    return {"at": [x, y, high], "turn": 90.0, "above": wide * 0.6}


def _sun_marks(sun, uid, d):
    sun["dms_sun"] = json.dumps({k: d[k] for k in ("energy", "color", "from", "at")})
    sun[MARK] = sun.data[MARK] = uid
    sun.data[OWN] = [*d["color"], d["energy"]]
    sun.lock_scale = (True,) * 3


def _adopt(scene, sun, top, uid, d, told):
    """The stage's sun becomes one that the user turns by hand."""
    f = told.get("from") or json.loads(scene[stage.MARK])["stage"]["sun"]["from"]
    at = _axes(d["start"]["at"]) * INCH + Vector((0, 0, 6))
    own_ = {"energy": max(sun.data.energy, 1e-6), "color": list(sun.data.color), "from": f, "at": list(at), "angle": sun.data.angle}
    top[SUNNY] = json.dumps(own_)
    for c in list(sun.users_collection):
        c.objects.unlink(sun)
    top.objects.link(sun)
    for x in (sun, sun.data):
        del x[stage.MARK]
    _sun_marks(sun, uid, own_)
    sun.name = sun.data.name = "Sun"
    sun.hide_select = False


def _start(context, scene, start, top, uid):
    """The view, the camera and the 3D cursor where the players begin."""
    at, a = _axes(start["at"]) * INCH, math.radians(start["turn"])
    ahead = _axes((math.cos(a), math.sin(a), 0))
    scene.cursor.location = at
    up = start.get("above", 0) * INCH
    eye = at - ahead * (up or 4) + Vector((0, 0, up or 2.6))
    look = (ahead + Vector((0, 0, -1 if up else -0.08))).to_track_quat("-Z", "Y")
    cam = bpy.data.cameras.new("Deadlock Camera")
    cam.lens, cam.clip_end = 20, 2000
    o = bpy.data.objects.new("Deadlock Camera", cam)
    o.matrix_world = Matrix.Translation(eye) @ look.to_matrix().to_4x4()
    o[MARK] = cam[MARK] = uid
    top.objects.link(o)
    scene.camera = o
    if not any(state(s) for s in bpy.data.scenes if s != scene):
        Now.seen = [(sp.clip_end, r.view_perspective, r.view_rotation.copy(), r.view_distance, r.view_location.copy()) for sp, r in _spaces(context)]
    for sp, _r in _spaces(context):
        sp.clip_end = max(sp.clip_end, 2000)
    _look(context, [("PERSP", look, up or 4, eye + look @ Vector((0, 0, -(up or 4))))] * len(_spaces(context)))


def _spaces(context):
    """[(a 3D view, where it looks)]"""
    return [(a.spaces.active, a.spaces.active.region_3d) for a in context.window.screen.areas if a.type == "VIEW_3D" and a.spaces.active.region_3d]


def _look(context, ways):
    for (_sp, r), w in zip(_spaces(context), ways):
        r.view_perspective, r.view_rotation, r.view_distance, r.view_location = w


def _clear(scene):
    """Takes away what is ours in this scene. What the user put in stays."""
    s = state(scene)
    if s is None:
        return
    uid = s["id"]
    stage.remove(scene)
    colls = _mine(scene.collection.children_recursive, uid)
    gone = [o for o in bpy.data.objects if o.get(MARK) == uid and all(x == scene for x in o.users_scene)]
    for o in [o for o in bpy.data.objects if o.parent in gone and o not in gone]:
        was = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = was
    for c in colls:
        for o in c.objects:
            if o.get(MARK) != uid and o.name not in scene.collection.objects:
                scene.collection.objects.link(o)
        for x in c.children:
            if x.get(MARK) != uid and x.name not in scene.collection.children:
                scene.collection.children.link(x)
    bpy.data.batch_remove(gone)
    bpy.data.batch_remove(colls + [c for c in bpy.data.collections if c.get(MARK) == uid and "dms_link" in c and c not in colls])
    for lot in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.lights, bpy.data.cameras):
        bpy.data.batch_remove([x for x in _mine(lot, uid) if x.users == 0])
    if MARK in scene:
        del scene[MARK]
    parts.tidy(uid)
    Held.all.pop(uid, None)
    parts.Table.kept.pop(uid, None)
    Now.keep.pop(uid, None)


def close(context, scene):
    """The scene with the map goes, with all that is in it, and the one from before is shown."""
    if state(scene) is None:
        raise Cannot("There is no map in this scene.")
    uid = state(scene)["id"]
    _clear(scene)
    others = [s for s in bpy.data.scenes if s != scene]
    to = next((s for s in others if state(s) is None), others[0] if others else None) or bpy.data.scenes.new("Scene")
    for w in context.window_manager.windows:
        if w.scene == scene:
            w.scene = to
    heroes = cast.heroes(scene)
    for c in heroes:
        cast.remove(c)
    bpy.data.batch_remove([o for o in scene.objects if all(s == scene for s in o.users_scene)])
    bpy.data.scenes.remove(scene)
    parts.tidy(uid)
    if not any(state(s) for s in bpy.data.scenes):
        for (sp, _r), w in zip(_spaces(context), Now.seen):
            sp.clip_end = w[0]
        _look(context, [w[1:] for w in Now.seen])
        Now.seen = []


def theirs(scene):
    """How many things of the user's own are in this scene, heroes not counted. A copy of a thing of the map is one too."""
    s, seen, n = state(scene), set(), 0
    for o in scene.objects:
        if s and o.get(MARK) == s["id"]:
            k = o.get(parts.THING)
            n += k is not None and k in seen
            seen.add(k)
        elif not is_ours(o) and not cast.is_actor(o) and not stage.is_ours(o):
            n += 1
    return n


def count(scene):
    """For the panel: {"changed": lamps, "theirs", "moved": things that are moved or gone, "lamps": whether it is known what each lamp lights, "choice"}. Counted only after something has changed."""
    s = state(scene)
    if Now.dirty or s["id"] not in Now.counted:
        top = _top(scene, s["id"])
        if top is None:
            return {"changed": 0, "theirs": theirs(scene), "moved": 0, "lamps": True, "choice": None}
        there, gone = parts.moved(top)
        Now.counted[s["id"]] = {"changed": len(changed(scene)[0]), "theirs": theirs(scene), "moved": len(there) + len(gone), "lamps": VIEW in top, "choice": parts.choice(top)}
    return Now.counted[s["id"]]


def own_things(scene, some=None):
    """Things of the map back in their place, those that were deleted too. `some`: objects, else all. Returns how many."""
    s = state(scene)
    top = _top(scene, s["id"])
    keys = None if some is None else {o[parts.THING] for o in some if o.get(MARK) == s["id"] and parts.THING in o}
    if keys:
        tab = parts.Table.of(top)
        keys |= {str(tab.t["id"][i]) for k in list(keys) if k in tab.at for i in tab.groups.get(str(tab.t["group"][tab.at[k]]), [])}
    if some is None:
        top[REST] = "{}"
    parts._SEEN.pop(s["id"], None)
    n = parts.back(top, keys, _pictures(s["id"]), s["place"] in SUN)
    Now.dirty = Now.fresh = True
    return n


def thing(ob):
    """A thing of the map that is picked: {"may": "" when it can be changed in the game, else why not, "into": whether this map goes into the game at all, "linked"}, or None."""
    scene = bpy.context.scene
    s = state(scene)
    if not s or not ob or parts.THING not in ob or ob.get(MARK) != s["id"]:
        return None
    top = _top(scene, s["id"])
    tab = parts.Table.of(top) if top else None
    i = tab.at.get(ob[parts.THING]) if tab else None
    return None if i is None else {"may": str(tab.t["may"][i]), "into": s["place"] in INTO, "linked": bool(ob.data and ob.data.library), "copy": ob.name != ob.get(parts.NAME)}


def fixed(scene, value=None):
    """Whether walls and floors are left out when the user clicks. With a value, it is set."""
    s = state(scene)
    some = [c for c in _mine(bpy.data.collections, s["id"]) if c.get("dms_kind") in parts.FIXED] if s else []
    if value is not None:
        for c in some:
            c.hide_select = value
    return bool(some) and all(c.hide_select for c in some)


def own(scene):
    """Everything as in the game."""
    take(scene, {})


def own_lamps(scene, some):
    """These lamps as in the game."""
    s = state(scene)
    infos = _infos(_top(scene, s["id"]))
    n = 0
    for o in some:
        if o.get(MARK) == s["id"] and o.get(LAMP) in infos:
            _as_game(o, infos[o[LAMP]])
            n += 1
    Now.due = True
    return n


def moved(scene, graph):
    """Blender has changed something. Only looks whether it may be a lamp or a thing."""
    if MARK not in scene:
        return
    if not Now.dirty and any(isinstance(u.id, (bpy.types.Object, bpy.types.Scene, bpy.types.Collection)) for u in graph.updates):
        Now.dirty = True
    if not Now.due and any(isinstance(u.id, (bpy.types.Light, bpy.types.Scene)) or isinstance(u.id, bpy.types.Object) and u.id.type == "LIGHT" for u in graph.updates):
        soon()


def look():
    """Once a second: pieces of one thing stay together, and what the panel shows is counted anew."""
    out, was = {}, Now.dirty
    for scene in bpy.data.scenes:
        s = state(scene)
        if not s or scene.library:
            continue
        if was and scene == bpy.context.scene:
            bpy.context.view_layer.update()
            top = _top(scene, s["id"]) if s["place"] in INTO else None
            if top and parts.together(top):
                bpy.context.view_layer.update()
        out[scene.name] = {"place": s["place"], "name": s["name"], **count(scene)}
    Now.dirty = False
    return out


def soon():
    Now.due = True
    if not bpy.app.background and not bpy.app.timers.is_registered(_later):
        bpy.app.timers.register(_later, first_interval=0.02)


def _later():
    try:
        work()
    except Exception as exc:  # noqa: BLE001
        print("Deadlock panel:", exc)
    return None


def tell(_text):
    """What the user should know. The panel puts its own in place of this."""


def work(all_=False):
    """Brings what was changed into the pictures. `all_`: also when nothing seems to be different."""
    if not Now.due and not all_ and not Now.fresh:
        return
    all_ = all_ or Now.fresh
    Now.due = Now.fresh = False
    for scene in bpy.data.scenes:
        s = state(scene)
        top = _top(scene, s["id"]) if s and not scene.library else None
        if top:
            _show(scene, s, top, all_)
    Now.due = False


def _show(scene, s, top, all_):
    uid, p = s["id"], scene.deadlock_map
    infos = _infos(top)
    for k, o in lamps(scene, uid).items():
        if _back(o, infos[k]):
            tell("A lamp can't be moved, because its shadows are built into the map. It is back in its place.")
    held = Held.all.get(uid)
    if held is None or held.edition != top["dms_edition"]:
        try:
            held = Held.all[uid] = Held(top)
        except Cannot as exc:
            tell(str(exc))
            return
        all_ = True
    if all_:
        held.reset()
    whole = gains(p.walls_strength, p.walls_color), gains(p.heroes_strength, p.heroes_color)
    walls, points = held.change({k: turned(infos[k]["color"], wanted(infos[k]["color"], e)) for k, e in changed(scene)[0].items()}, whole)
    for key, light in zip(("dms_change", "dms_more"), walls or ()):
        im = next((i for i in _mine(bpy.data.images, uid) if key in i), None)
        if im is None or light is None and not im.get("dms_used") and not all_:
            continue
        if held.pixels is None:
            held.pixels = np.ones((SIDE, SIDE, 4), np.float32)
        held.pixels[::-1, :, :3] = 0 if light is None else light.reshape(SIDE, SIDE, 3)
        im.pixels.foreach_set(held.pixels.ravel())
        im.update()
        im["dms_used"] = light is not None
        Now.keep[uid] = time.time()
    if points is not None:
        _points(scene, uid, held, points)

    grey = float(np.array(whole[1]) @ GREY)
    live = {k for k, i in held.at.items() if held.live[i]}
    for k, o in lamps(scene, uid).items():
        if k not in live and abs(o.data.diffuse_factor - grey) > 1e-4:
            o.data.diffuse_factor = o.data.specular_factor = grey
    t = scene.world.node_tree if scene.world and scene.world.get(stage.MARK) else None
    if t:
        for key, g in (("map show", gains(p.sky_strength, p.sky_color) if s["place"] not in SUN else (1, 1, 1)), ("map light", whole[1])):
            n = t.nodes.get(key)
            if n and any(abs(a - b) > 1e-5 for a, b in zip(n.inputs[1].default_value, g)):
                n.inputs[1].default_value = g


def _points(scene, uid, held, light):
    """Things without baked light carry the light around them, from six sides."""
    tab, was = parts.Table.of(_top(scene, uid)), held.shown
    rows = tab.t["rows"]
    new = light[(rows[:, None] * 6 + np.arange(6)).ravel()].reshape(-1, 6, 3)
    other = np.ones(len(rows), bool) if was is None or was.shape != new.shape else np.abs(new - was).max((1, 2)) > 1e-5
    if other.any():
        for o in scene.objects:
            k = o.get(parts.THING)
            if k is None or o.get(MARK) != uid or "dms_px" not in o or not other[tab.at.get(k, 0)] or k not in tab.at:
                continue
            for name, i in parts.SIDES:
                o["dms_" + name] = new[tab.at[k], i].tolist()
            o.update_tag()
    held.shown = new


def settle(at_once=False):
    """Keeps the picture with the change in the file. It takes a moment, so only when nothing has moved for a while, and before saving."""
    for uid, since in list(Now.keep.items()):
        if at_once or time.time() - since > SETTLED:
            Now.keep.pop(uid)
            for im in _mine(bpy.data.images, uid):
                if "dms_change" in im or "dms_more" in im and im.is_dirty:
                    im.pack()


def again():
    """A step back or forward: what is shown is made anew."""
    Now.fresh = any(MARK in s for s in bpy.data.scenes)
    Now.dirty = True
    if Now.fresh:
        work()


def opened():
    """Another file is open."""
    Held.all.clear()
    Now.keep.clear()
    Now.seen = []
    Now.counted.clear()
    parts.forget()
    Now.due = Now.fresh = False
    Now.dirty = True


def _changed(_self, _context):
    soon()


def _color(name, text):
    return bpy.props.FloatVectorProperty(name=name, description=text, subtype="COLOR_GAMMA", size=3, min=0, max=1, default=(1, 1, 1), update=_changed)


def _strength(name, text):
    return bpy.props.FloatProperty(name=name, description=text, min=0, max=MOST, default=1, step=5, update=_changed)


ONE = "1 is as in the game"
TINT = "White is as in the game. A colour does not make the light brighter or darker"


class DeadlockMap(bpy.types.PropertyGroup):
    walls_strength: _strength("Walls and floor", ONE)
    walls_color: _color("Colour on walls and floor", TINT)
    heroes_strength: _strength("Heroes and things", ONE)
    heroes_color: _color("Colour on heroes and things", TINT)
    sky_strength: _strength("Sky", ONE + ". The sky does not light the houses")
    sky_color: _color("Colour of the sky", TINT)


def _own_energy(light):
    o = light.get(OWN)
    return float(o[3]) if o else 1.0


def _times(self):
    return self.energy / _own_energy(self)


def _set_times(self, value):
    self.energy = value * _own_energy(self)


def register():
    bpy.utils.register_class(DeadlockMap)
    bpy.types.Scene.deadlock_map = bpy.props.PointerProperty(type=DeadlockMap)
    bpy.types.Light.deadlock_times = bpy.props.FloatProperty(name="Strength", description=ONE, min=0, max=MOST, step=5, get=_times, set=_set_times)


def unregister():
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
    Held.all.clear()
    del bpy.types.Light.deadlock_times
    del bpy.types.Scene.deadlock_map
    bpy.utils.unregister_class(DeadlockMap)
