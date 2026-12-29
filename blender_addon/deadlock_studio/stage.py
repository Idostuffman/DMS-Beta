# SPDX-License-Identifier: GPL-3.0-or-later
"""The open scene as a Deadlock stage: the sun, sky, fog and colours of a map from the game, and everything back as it was."""

import json
import math
import os
import uuid

import bpy
from mathutils import Matrix, Vector

from .fixes import Cannot

MARK = "dms_stage"
WORLD, NODES = "dms_stage_world", "dms_stage_nodes"
NAME = "Deadlock Stage"
AOV = "dms_sky"
V = 2
INCH = 0.0254
TURN = math.radians(-90)
OLD = bpy.app.version < (5, 0, 0)
EEVEE = "BLENDER_EEVEE_NEXT" if (4, 2, 0) <= bpy.app.version < (5, 0, 0) else "BLENDER_EEVEE"
VIEW = ("view_transform", "look", "exposure", "gamma", "use_curve_mapping", "use_white_balance")
SHADING = ("type", "use_scene_lights", "use_scene_world", "use_scene_lights_render", "use_scene_world_render", "use_compositor")
OWN = {"sun_strength": 1.0, "sky_strength": 1.0, "fog_strength": 1.0, "lamps_strength": 1.0, "lamp_shadows": False}
NEEDS = {"sky": ("file", "show", "light"), "sun": ("turn", "height", "color", "strength", "size"), "tone": ("bias", "shoulder", "linear", "angle", "toe", "num", "denom", "white"), "bloom": ("strength", "threshold")}
INCHES = {}


class Views:
    """The 3D views are no part of what Blender's undo brings back, so this is remembered beside it."""

    shown = None
    was = {}


def _state(scene):
    try:
        d = json.loads(scene.get(MARK, ""))
        return d if isinstance(d, dict) and "stage" in d else None
    except (ValueError, TypeError):
        return None


def on(scene):
    """This scene is a Deadlock stage."""
    return _state(scene) is not None


def place(scene):
    """Which map its light is from, as the studio calls it, "" without a stage."""
    s = _state(scene)
    return s["stage"]["place"] if s else ""


def name(scene):
    """The name of that map for the user."""
    s = _state(scene)
    return s["stage"]["name"] if s else ""


def has_lamps(scene):
    """This stage has room lamps from the map."""
    s = _state(scene)
    return bool(s and s["stage"].get("lamps"))


def is_ours(x):
    """The stage put it here, so it is no part of the user's model."""
    return bool(x) and MARK in x


def inch(scene):
    """How long one inch of the game is in this scene."""
    u = scene.unit_settings
    return INCH / (u.scale_length if u.system != "NONE" and u.scale_length > 0 else 1.0)


def _mine(lot, uid):
    return [x for x in lot if x.get(MARK) == uid]


def curve(x, tone, stops=0.0):
    """The game's own curve: light in, 0 to 1 out, still linear."""
    a, b, c, d, e, g = (tone[k] for k in ("shoulder", "linear", "angle", "toe", "num", "denom"))

    def f(v):
        return (v * (a * v + c * b) + d * e) / (v * (a * v + b) + d * g) - e / g
    return min(1.0, max(0.0, f(max(0.0, x) * 2 ** (tone["bias"] + stops)) / f(tone["white"])))


def _set(x, key, value):
    """Sets it if this Blender has it."""
    try:
        setattr(x, key, value)
        return True
    except (AttributeError, TypeError, ValueError):
        return False


def _get(x, keys):
    return {k: getattr(x, k) for k in keys if hasattr(x, k)}


def _node(tree, *kinds):
    """The first of these kinds that this Blender knows."""
    for k in kinds:
        try:
            return tree.nodes.new(k)
        except RuntimeError:
            pass
    raise Cannot("This version of Blender can't show the stage.")


def _put(sock, value):
    """A value, or what another node gives."""
    if isinstance(value, bpy.types.NodeSocket):
        sock.id_data.links.new(value, sock)
    else:
        sock.default_value = value


def _math(tree, how, a, b=0.0, clamp=False):
    n = _node(tree, "ShaderNodeMath", "CompositorNodeMath")
    n.operation, n.use_clamp = how, clamp
    _put(n.inputs[0], a)
    _put(n.inputs[1], b)
    return n.outputs[0]


def _mix(tree, how, by, a, b):
    try:
        n = tree.nodes.new("CompositorNodeMixRGB")
        x = n.inputs[0], n.inputs[1], n.inputs[2], n.outputs[0]
    except RuntimeError:
        n = tree.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        n.clamp_result = False
        x = n.inputs[0], n.inputs[6], n.inputs[7], n.outputs[2]
    n.blend_type = how
    for sock, value in zip(x, (by, a, b)):
        _put(sock, value)
    return x[3]


def _tidy(tree):
    """The nodes side by side, from left to right."""
    for i, n in enumerate(tree.nodes):
        n.location = (i % 6 * 220, -(i // 6) * 320)


def _curves_of(cm):
    return {"levels": [list(cm.black_level), list(cm.white_level)], "clip": [cm.use_clip, cm.clip_min_x, cm.clip_min_y, cm.clip_max_x, cm.clip_max_y], "tone": cm.tone, "extend": cm.extend,
            "curves": [[[p.location[0], p.location[1], p.handle_type] for p in c.points] for c in cm.curves]}


def _curves_to(cm, d):
    cm.use_clip = False
    for c, want in zip(cm.curves, d["curves"]):
        while len(c.points) > max(2, len(want)):
            c.points.remove(c.points[1])
        while len(c.points) < len(want):
            c.points.new(0.5, 0.5)
        for p, (x, y, kind) in zip(c.points, want):
            p.location, p.handle_type = (x, y), kind
    cm.clip_min_x, cm.clip_min_y, cm.clip_max_x, cm.clip_max_y = d["clip"][1:]
    cm.use_clip = d["clip"][0]
    cm.tone, cm.extend = d["tone"], d["extend"]
    cm.black_level, cm.white_level = d["levels"]
    cm.update()


def _look(scene, d):
    """The game's curve as the curves of the scene's colours, which the 3D view and every render go through."""
    vs = scene.view_settings
    good = _set(vs, "view_transform", "Standard")
    _set(vs, "look", "None")
    _set(vs, "use_white_balance", False)
    vs.exposure, vs.gamma = 0.0, 1.0
    vs.use_curve_mapping = True
    stops = d["exposure"][1]
    top = d["tone"]["white"] / 2 ** (d["tone"]["bias"] + stops)
    xs = [(i / 24) ** 2 for i in range(25)]
    line = [[0, 0, "AUTO"], [1, 1, "AUTO"]]
    _curves_to(vs.curve_mapping, {"levels": [[0, 0, 0], [top] * 3], "clip": [True, 0, 0, 1, 1], "tone": "STANDARD", "extend": "HORIZONTAL",
                                  "curves": [line, line, line, [[x, curve(x * top, d["tone"], stops), "AUTO"] for x in xs]]})
    return good


def _sun(scene, d, uid):
    c = bpy.data.collections.new(NAME)
    scene.collection.children.link(c)
    lamp = bpy.data.lights.new("Deadlock Sun", "SUN")
    lamp.color, lamp.angle = d["sun"]["color"], math.radians(d["sun"]["size"])
    ob = bpy.data.objects.new("Deadlock Sun", lamp)
    ob.hide_select = True
    c.objects.link(ob)
    for x in (c, lamp, ob):
        x[MARK] = uid
    for idx, l in enumerate(d.get("lamps") or []):
        ltype = "AREA" if l["kind"] in ("barn", "rect") else "SPOT" if l.get("outer", 180) < 179 else "POINT"
        ld = bpy.data.lights.new(f"Deadlock Lamp {idx + 1}", ltype)
        ld.color, ld.use_shadow = l["color"], False
        if ltype == "SPOT":
            ld.spot_size = math.radians(min(180.0, 2.0 * l["outer"]))
            ld.spot_blend = max(0.0, 1.0 - l.get("inner", l["outer"]) / max(l["outer"], 1e-3))
        elif ltype == "AREA":
            ld.shape = "RECTANGLE"
        lo = bpy.data.objects.new(f"Deadlock Lamp {idx + 1}", ld)
        lo.hide_select = True
        lo["dms_stage_lamp"] = idx
        c.objects.link(lo)
        for x in (ld, lo):
            x[MARK] = uid


def _sky(scene, d, folder, uid):
    w = bpy.data.worlds.new("Deadlock Sky")
    w[MARK] = uid
    if not w.node_tree:
        w.use_nodes = True
    t = w.node_tree
    t.nodes.clear()
    at = t.nodes.new("ShaderNodeTexCoord").outputs["Generated"]
    turn = t.nodes.new("ShaderNodeMapping")
    turn.inputs["Rotation"].default_value = (0, 0, math.pi - TURN)
    _put(turn.inputs["Vector"], at)
    lit = {}
    for key, file in (("show", d["sky"]["file"]), ("light", d["sky"].get("light_file") or d["sky"]["file"])):
        n = t.nodes.new("ShaderNodeTexEnvironment")
        same = lit.get("show") if file == d["sky"]["file"] else None
        if same:
            n.image = same
        else:
            n.image = bpy.data.images.load(os.path.join(folder, os.path.basename(file)))
            n.image.name = "Deadlock Sky"
            n.image[MARK] = uid
            n.image.pack()
        lit[key] = n.image
        _put(n.inputs[0], turn.outputs[0])
        b = t.nodes.new("ShaderNodeBackground")
        b.name = key
        _put(b.inputs["Color"], n.outputs[0])
    mix, out = t.nodes.new("ShaderNodeMixShader"), t.nodes.new("ShaderNodeOutputWorld")
    _put(mix.inputs[0], t.nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"])
    _put(mix.inputs[1], t.nodes["light"].outputs[0])
    _put(mix.inputs[2], t.nodes["show"].outputs[0])
    _put(out.inputs["Surface"], mix.outputs[0])
    a = t.nodes.new("ShaderNodeOutputAOV")
    if not _set(a, "aov_name", AOV):
        a.name = AOV
    a.inputs["Value"].default_value = 1.0
    _tidy(t)
    _set(w, "sun_threshold", 0.0)
    w.mist_settings.falloff = "LINEAR"
    scene.world = w


def _after(scene, d, uid, layer):
    """The fog and the glow, laid over the finished picture. Returns what the user should know, "" if all of it is there."""
    theirs, said = None, ""
    if OLD:
        if scene.use_nodes or (scene.node_tree and len(scene.node_tree.nodes)):
            return "Your scene has its own compositor, so the fog and the glow of the map are left out."
        scene.use_nodes = True
        t = scene.node_tree
        t.nodes.clear()
    else:
        theirs = scene.compositing_node_group if scene.render.use_compositing else None
        t = bpy.data.node_groups.new(NAME, "CompositorNodeTree")
        t[MARK] = uid
        t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    r = t.nodes.new("CompositorNodeRLayers")
    r.scene, r.layer = scene, layer.name
    img, alpha = r.outputs["Image"], r.outputs["Alpha"]
    fog = d["fog"]
    if fog and "Mist" in r.outputs and AOV in r.outputs:
        sky = r.outputs[AOV]
        env = r.outputs.get("Environment") or r.outputs.get("Env")
        far = r.outputs["Mist"]
        if bpy.app.version < (4, 2, 0):
            sky = _math(t, "MAXIMUM", sky, _math(t, "GREATER_THAN", far, 0.9999))
        solid = _math(t, "SUBTRACT", 1.0, sky, True)

        dist = _math(t, "DIVIDE", _math(t, "SUBTRACT", far, sky, True), _math(t, "MAXIMUM", solid, 1e-4), True)
        by = _math(t, "MULTIPLY", _math(t, "POWER", dist, fog["falloff"]), min(1.0, fog["most"]), True)
        full = _mix(t, "ADD", 1.0, env, _mix(t, "MULTIPLY", 1.0, (*fog["color"], 1), _mix(t, "MIX", solid, (0, 0, 0, 1), (1, 1, 1, 1))))
        img = _mix(t, "MIX", by, img, full)
        n = _node(t, "CompositorNodeSetAlpha")
        if not _set(n, "mode", "REPLACE_ALPHA"):
            n.inputs["Type"].default_value = "Replace Alpha"
        _put(n.inputs["Image"], img)
        _put(n.inputs["Alpha"], alpha)
        img = n.outputs[0]
    if theirs:
        n = t.nodes.new("CompositorNodeGroup")
        n.node_tree = theirs
        into, out = (next((s for s in lot if s.type == "RGBA"), None) for lot in (n.inputs, n.outputs))
        if out:
            if into:
                _put(into, img)
            if fog and not any(x.from_node.type == "GROUP_INPUT" and x.from_socket.type == "RGBA" for x in theirs.links):
                said = "Your scene has its own compositor, which takes the picture without the fog of the map. To see the fog, switch your compositor off and make the stage again."
            img = out
    glow = d["bloom"]
    if glow["strength"] > 0:
        n = t.nodes.new("CompositorNodeGlare")
        if "Type" in n.inputs:
            n.inputs["Type"].default_value = "Bloom"
        elif not _set(n, "glare_type", "BLOOM"):
            n.glare_type = "FOG_GLOW"
        for key, value in (("Threshold", glow["threshold"]), ("Strength", min(1.0, glow["strength"])), ("Size", 0.5)):
            if key in n.inputs:
                n.inputs[key].default_value = value
        if "Threshold" not in n.inputs:
            n.threshold, n.mix = glow["threshold"], min(0.0, glow["strength"] - 1)
        _put(n.inputs["Image"], img)
        img = n.outputs[0]
    if OLD:
        _put(t.nodes.new("CompositorNodeComposite").inputs[0], img)
    else:
        _put(t.nodes.new("NodeGroupOutput").inputs[0], img)
        scene.compositing_node_group = t
    _tidy(t)
    scene.render.use_compositing = True
    return said


def _views():
    """(its name, the shading) of every 3D view of the open file."""
    for s in bpy.data.screens:
        for i, a in enumerate(s.areas):
            for j, sp in enumerate(a.spaces):
                if sp.type == "VIEW_3D":
                    yield "{}|{}|{}".format(s.name, i, j), sp.shading


def _show():
    """The 3D views show the scene's own light. Returns how they were."""
    was = {}
    for key, sh in _views():
        was[key] = _get(sh, SHADING)
        if sh.type != "RENDERED":
            sh.type = "MATERIAL"
        for k in SHADING[1:5]:
            _set(sh, k, True)
        _set(sh, "use_compositor", "ALWAYS")
    return was


def _back(was):
    for key, sh in _views():
        for k, v in was.get(key, {}).items():
            _set(sh, k, v)


def settle():
    """After a step back or forward: the 3D views follow the stage that came or went with it."""
    now = any(on(s) for s in bpy.data.scenes)
    if Views.shown is not None and now != Views.shown:
        if now:
            Views.was = _show()
        else:
            _back(Views.was)
    Views.shown = now


def opened():
    """Another file is open, with 3D views of its own."""
    Views.shown, Views.was = None, {}
    INCHES.clear()


def _read(folder):
    try:
        with open(os.path.join(folder, "stage.json"), encoding="utf-8") as f:
            d = json.load(f)
        good = (d["v"] == V and all(k in d for k in ("place", "name", "fog")) and len(d["exposure"]) == 2 and all(k in d[part] for part, keys in NEEDS.items() for k in keys)
                and all(os.path.isfile(os.path.join(folder, os.path.basename(f))) for f in {d["sky"]["file"], d["sky"].get("light_file") or d["sky"]["file"]}))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise Cannot("The light of this map is not there or not whole. Load it again.")
    return d


def _others(scene):
    """What is on the other scenes that are a stage."""
    return [(s, d) for s, d in ((s, _state(s)) for s in bpy.data.scenes if s != scene) if d]


def _layer(scene):
    la = bpy.context.view_layer
    return la if any(la == x for x in scene.view_layers) else scene.view_layers[0]


def apply(scene, folder):
    """Makes the scene a Deadlock stage with the light in that folder; a stage that is there goes first. Returns what the user should know, one text for each."""
    if scene.library or scene.override_library:
        raise Cannot("This scene comes from another file and can't be changed here.")
    d = _read(folder)
    remove(scene)
    uid, layer, said = uuid.uuid4().hex, _layer(scene), []
    was = {"view": _get(scene.view_settings, VIEW), "curves": _curves_of(scene.view_settings.curve_mapping) if scene.view_settings.curve_mapping else None, "engine": scene.render.engine,
           "compositing": scene.render.use_compositing, "layer": layer.name, "passes": _get(layer, ("use_pass_mist", "use_pass_environment", "active_aov_index")), "old_nodes": False}

    if scene.world:
        scene[WORLD] = scene.world
    if not OLD and scene.compositing_node_group:
        scene[NODES] = scene.compositing_node_group
    state = {"v": V, "id": uid, "folder": os.path.abspath(folder), "stage": d, "was": was}
    scene[MARK] = json.dumps(state)
    try:
        if scene.render.engine == "BLENDER_WORKBENCH":
            scene.render.engine = EEVEE
        _sun(scene, d, uid)
        _sky(scene, d, folder, uid)
        if not _look(scene, d):
            said.append("This Blender has other colour settings, so the colours are not quite those of the game.")
        layer.use_pass_mist = layer.use_pass_environment = True
        if AOV not in layer.aovs:
            a = layer.aovs.add()
            a.name, a.type = AOV, "VALUE"
        had_nodes = OLD and scene.use_nodes
        why = _after(scene, d, uid, layer)
        was["old_nodes"] = OLD and not had_nodes and scene.use_nodes
        if why:
            said.append(why)
        shading = _show()
        before = _others(scene)
        was["shading"] = Views.was = before[0][1]["was"].get("shading", {}) if before else shading
        Views.shown = True
        scene[MARK] = json.dumps(state)
        own_values(scene)
    except Exception:
        scene[MARK] = json.dumps(state)
        remove(scene)
        raise
    n = sum(o.type == "LIGHT" and not is_ours(o) and not o.hide_render for o in scene.objects)
    if n:
        said.append("Your own {} still on. Hide {} to see only the light of the map.".format("light is" if n == 1 else "{} lights are".format(n), "it" if n == 1 else "them"))
    return said


def change(scene, where):
    """The light of another map: a folder, or the name of a place whose folder lies beside the one that is used now."""
    s = _state(scene)
    if s and not os.path.isdir(where):
        where = os.path.join(os.path.dirname(s["folder"]), os.path.basename(where))
    return apply(scene, where)


def remove(scene):
    """Takes the stage away and gives the scene back what it had. False: there was none."""
    s = _state(scene)
    if s is None:
        return False
    uid, was = s["id"], s["was"]
    mine = [w for w in _mine(bpy.data.worlds, uid)]
    if scene.world is None or scene.world in mine:
        scene.world = scene.get(WORLD)
    if OLD:
        if was["old_nodes"]:
            scene.node_tree.nodes.clear()
            scene.use_nodes = False
    else:
        now = scene.compositing_node_group
        if now is None or now.get(MARK) == uid:
            scene.compositing_node_group = scene.get(NODES)
    scene.render.use_compositing = was["compositing"]
    _set(scene.render, "engine", was["engine"])

    vs = scene.view_settings
    if was["curves"] and vs.curve_mapping:
        _curves_to(vs.curve_mapping, was["curves"])
    for k, v in was["view"].items():
        _set(vs, k, v)
    for layer in scene.view_layers:
        a = next((a for a in layer.aovs if a.name == AOV), None)
        if a or layer.name == was["layer"]:
            if a:
                layer.aovs.remove(a)
            for k, v in was["passes"].items():
                _set(layer, k, v)
    others = _others(scene)
    if not others:
        _back(was.get("shading", {}))
        Views.shown = False

    same = [s for s, d in others if d["id"] == uid]
    for c in _mine(scene.collection.children_recursive, uid):
        for o in list(c.objects):
            if o.get(MARK) == uid:
                continue
            for s in bpy.data.scenes:
                if s != scene and s not in same and c in s.collection.children_recursive and o.name not in s.collection.objects:
                    s.collection.objects.link(o)
            if o.name not in scene.collection.objects:
                scene.collection.objects.link(o)
        for x in c.children:
            if x.name not in scene.collection.children:
                scene.collection.children.link(x)
        if any(c in s.collection.children_recursive for s in same):
            if c.name in scene.collection.children:
                scene.collection.children.unlink(c)
            continue
        for o in list(c.objects):
            if o.get(MARK) == uid and not any(o.name in s.objects for s in same):
                bpy.data.objects.remove(o)
        bpy.data.collections.remove(c)
    for lot in (bpy.data.worlds, bpy.data.node_groups, bpy.data.lights, bpy.data.images):
        for x in _mine(lot, uid):
            if x.users == 0:
                lot.remove(x)
    for k in (MARK, WORLD, NODES):
        if k in scene:
            del scene[k]
    return True


def tell(_text):
    """What a button did. The panel puts its own in place of this."""


def _values(d):
    """What the map itself has, for the sliders."""
    turn = (math.radians(d["sun"]["turn"]) + TURN) % math.tau
    return {"sun_turn": turn, "sun_height": math.radians(d["sun"]["height"]), **OWN}


def own_values(scene):
    """The sliders go back to what the map has."""
    s = _state(scene)
    if s is None:
        return
    for k, v in _values(s["stage"]).items():
        setattr(scene.deadlock_stage, k, v)
    live(scene)


def live(scene):
    """Brings the sliders into the scene."""
    s, p = _state(scene), scene.deadlock_stage
    if s is None:
        return
    d, uid = s["stage"], s["id"]
    unit = INCHES[uid, scene.name] = inch(scene)
    for o in _mine(scene.objects, uid):
        if o.type == "LIGHT" and o.data.type == "SUN":
            to = Vector((math.cos(p.sun_height) * math.cos(p.sun_turn), math.cos(p.sun_height) * math.sin(p.sun_turn), math.sin(p.sun_height)))
            o.matrix_world = Matrix.Translation(to * 200 * unit) @ to.to_track_quat("Z", "Y").to_matrix().to_4x4()
            o.data.energy = math.pi * d["sun"]["strength"] * p.sun_strength
        elif "dms_stage_lamp" in o:
            l = d["lamps"][o["dms_stage_lamp"]]
            o.location = Vector((l["at"][1], -l["at"][0], l["at"][2])) * unit
            fwd = Vector((l["forward"][1], -l["forward"][0], l["forward"][2])).normalized()
            o.rotation_mode = "QUATERNION"
            o.rotation_quaternion = fwd.to_track_quat("-Z", "Y")
            if o.data.type == "AREA":
                bx, by = (l.get("barn") or {}).get("size") or [1.0, 1.0]
                o.data.size = max(0.05, float(bx) * unit)
                o.data.size_y = max(0.05, float(by) * unit)
            o.data.energy = 4.0 * l["strength"] * p.lamps_strength
            o.data.use_shadow = bool(p.lamp_shadows and o["dms_stage_lamp"] < 4)
    for w in _mine(bpy.data.worlds, uid):
        if w != scene.world:
            continue
        for k in ("show", "light"):
            n = w.node_tree.nodes.get(k)
            if n:
                n.inputs["Strength"].default_value = d["sky"][k] * p.sky_strength
        fog, m = d["fog"], w.mist_settings
        if fog and p.fog_strength > 0:
            m.start, m.depth = fog["start"] * unit, (fog["end"] - fog["start"]) * unit / p.fog_strength
        else:
            m.start, m.depth = 0.0, 1e9


def keep_up(scene):
    """The scene got another unit scale: the fog and the sun go along."""
    s = _state(scene)
    if s and INCHES.setdefault((s["id"], scene.name), inch(scene)) != inch(scene):
        live(scene)


def _live(self, _context):
    live(self.id_data)


class DeadlockStage(bpy.types.PropertyGroup):
    sun_turn: bpy.props.FloatProperty(name="Sun direction", description="Where the sun shines from, once around", subtype="ANGLE", soft_min=0, soft_max=math.tau, default=0, update=_live)
    sun_height: bpy.props.FloatProperty(name="Sun height", description="How high the sun stands", subtype="ANGLE", min=-math.pi / 2, max=math.pi / 2, soft_min=0, default=1, update=_live)
    sun_strength: bpy.props.FloatProperty(name="Sun strength", description="1 is as strong as on the map", min=0, soft_max=4, default=1, update=_live)
    sky_strength: bpy.props.FloatProperty(name="Sky strength", description="1 is as bright as on the map", min=0, soft_max=4, default=1, update=_live)
    lamps_strength: bpy.props.FloatProperty(name="Room lamps", description="1 is as bright as in the Hideout", min=0, soft_max=4, default=1, update=_live)
    lamp_shadows: bpy.props.BoolProperty(name="Lamp shadows", description="Cast shadows from the closest room lamps", default=False, update=_live)
    fog_strength: bpy.props.FloatProperty(name="Fog strength", description="1 is as thick as on the map. The fog of the maps begins far away", min=0, soft_max=20, default=1, update=_live)


class DEADLOCK_OT_stage_own(bpy.types.Operator):
    bl_idname = "deadlock.stage_own"
    bl_label = "The map's own values"
    bl_description = "Sun, sky and fog go back to what the map has"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return MARK in context.scene

    def execute(self, context):
        own_values(context.scene)
        tell("Sun, sky and fog are as on the map again.")
        return {"FINISHED"}


class DEADLOCK_OT_stage_remove(bpy.types.Operator):
    bl_idname = "deadlock.stage_remove"
    bl_label = "Take the stage away"
    bl_description = "The light of the map goes, and your scene gets back the settings it had"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return MARK in context.scene

    def execute(self, context):
        _object_mode(context)
        remove(context.scene)
        heroes = any("dms_actor" in c for c in context.scene.collection.children_recursive)
        tell("The stage is gone, and your scene has its old settings back." + " The heroes stay until you take them out." * heroes)
        return {"FINISHED"}


def _object_mode(context):
    """In Edit Mode, Blender's undo would keep only what was done to the mesh."""
    ob = context.view_layer.objects.active
    if ob and ob.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


CLASSES = (DeadlockStage, DEADLOCK_OT_stage_own, DEADLOCK_OT_stage_remove)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.deadlock_stage = bpy.props.PointerProperty(type=DeadlockStage)


def unregister():
    del bpy.types.Scene.deadlock_stage
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
