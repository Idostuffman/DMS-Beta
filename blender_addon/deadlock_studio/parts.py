# SPDX-License-Identifier: GPL-3.0-or-later
"""The things of a map, each one an object of its own. The studio wrote the folder (tools/map_parts.py says what is in it); maps.py makes the scene around them and has the light."""

import io
import json
import os

import bpy
import numpy as np
from mathutils import Matrix

from . import stage
from .fixes import Cannot

THING, NAME = "dms_thing", "dms_name"
TABLE, INFO = "dms_things", "dms_package"
SURFACE = "dms_surface"
V = 1
SIDES = (("px", 2), ("nx", 3), ("py", 0), ("ny", 1), ("pz", 4), ("nz", 5))
ROWS = ("id", "kind", "areas", "mesh", "matrix", "tint", "rows", "lib", "group", "may")
CALLED = {"build": "Buildings and streets", "small": "Small objects", "plant": "Plants", "lamp": "Lamps and candles", "skyline": "Skyline far away", "sticker": "Signs, dirt and lines"}
FIXED = ("build", "skyline", "sticker")
BACK = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 0.0254]]) / 0.0254
TO = np.linalg.inv(BACK)


def read(folder):
    """What the studio wrote about the map."""
    try:
        with open(os.path.join(folder, "parts.json"), encoding="utf-8") as f:
            d = json.load(f)
        if d["v"] != V:
            raise Cannot("This panel and the studio don't fit together. In the studio, open Settings, then \"Check My Setup\", and update the panel.")
        f = d["files"]
        good = isinstance(d["name"], str) and len(d["start"]["at"]) == 3 and all(os.path.exists(os.path.join(folder, x)) for x in (f["things"], f["light"], f["stage"], f["lamps"], *f["libs"]))
    except (OSError, ValueError, KeyError, TypeError):
        good = False
    if not good:
        raise Cannot("The map is not there or not whole. Open it again.")
    return d


def _new_table(d, folder):
    """The table of the things in this folder, the numbers of their materials, and the light around them."""
    with np.load(os.path.join(folder, d["files"]["things"]), allow_pickle=False) as z:
        z = {k: z[k] for k in z.files}
    libs = [os.path.normpath(os.path.join(folder, x)) for x in d["files"]["libs"]]
    n = len(z["id"])
    t = {k: z[k] for k in ("id", "kind", "areas", "mesh", "matrix", "tint", "rows", "around")}
    t["lib"] = np.array(libs)[z["lib_of"][z["mesh"]]]
    t["slots"] = np.array([" ".join(map(str, z["slots"][a:b])) for a, b in zip(z["slot"], z["slot"][1:])])
    may = d.get("may") or {}
    of = [may.get(i) for i in z["id"].tolist()]
    t["group"] = np.array([x[0] if x else "" for x in of], dtype=str) if n else np.zeros(0, "U1")
    t["may"] = np.array([x[1] if x else "" for x in of], dtype=str) if n else np.zeros(0, "U1")
    return t


class Table:
    """The table of a map that is open, unpacked. Nothing in it is lost when it goes."""

    kept = {}

    def __init__(self, coll):
        with np.load(io.BytesIO(bytes(coll[TABLE])), allow_pickle=False) as z:
            self.t = {k: z[k] for k in z.files}
        self.at = {k: i for i, k in enumerate(self.t["id"].tolist())}
        self.groups = {}
        for i, g in enumerate(self.t["group"].tolist()):
            if g:
                self.groups.setdefault(g, []).append(i)
        self.mats = json.loads(coll[INFO])["materials"]

    @classmethod
    def of(cls, coll):
        uid, size = coll["dms_map"], (coll["dms_edition"], len(coll[TABLE]))
        if cls.kept.get(uid, (None,))[0] != size:
            cls.kept[uid] = size, cls(coll)
        return cls.kept[uid][1]


def keep(coll, key, raw):
    """Raw data on a collection. Blender cuts it off at its first zero byte when it is written over other raw data, so that has to go first."""
    if key in coll:
        del coll[key]
    coll[key] = raw


def _keep_table(coll, t):
    out = io.BytesIO()
    np.savez_compressed(out, **t)
    keep(coll, TABLE, out.getvalue())
    coll["dms_edition"] = coll.get("dms_edition", 0) + 1


def choice(coll):
    """What of the map is chosen."""
    return json.loads(coll[INFO])["choice"]


def _around():
    """The light around a thing, by where its surface looks: the object has six colours, dms_px to dms_nz."""
    g = next((g for g in bpy.data.node_groups if g.get(SURFACE) == "around"), None)
    if g:
        return g
    g = bpy.data.node_groups.new("Deadlock light around", "ShaderNodeTree")
    g[SURFACE] = "around"
    g.interface.new_socket("Light", in_out="OUTPUT", socket_type="NodeSocketVector")
    new, link = g.nodes.new, g.links.new

    def vec(how, *ins):
        n = new("ShaderNodeVectorMath")
        n.operation = how
        for sock, v in zip(n.inputs, ins):
            stage._put(sock, v)
        return n
    geo, last = new("ShaderNodeNewGeometry"), None
    for sign, sides in ((1, ("px", "py", "pz")), (-1, ("nx", "ny", "nz"))):
        up = vec("MAXIMUM", vec("MULTIPLY", geo.outputs["Normal"], (sign,) * 3).outputs[0], (0, 0, 0)).outputs[0]
        part = new("ShaderNodeSeparateXYZ")
        link(vec("MULTIPLY", up, up).outputs[0], part.inputs[0])
        for i, side in enumerate(sides):
            at = new("ShaderNodeAttribute")
            at.attribute_type, at.attribute_name = "OBJECT", "dms_" + side
            m = vec("SCALE", at.outputs["Vector"])
            link(part.outputs[i], m.inputs["Scale"])
            last = m.outputs[0] if last is None else vec("ADD", last, m.outputs[0]).outputs[0]
    link(last, new("NodeGroupOutput").inputs[0])
    stage._tidy(g)
    return g


def _picture(path, data, uid):
    im = bpy.data.images.load(path, check_existing=True)
    if "dms_map" not in im:
        im["dms_map"] = uid
        if data:
            im.colorspace_settings.name = "Non-Color"
        else:
            im.alpha_mode = "CHANNEL_PACKED"
    return im


def _material(m, folder, light, sunny, uid):
    """The picture times the baked light, instead of a surface that lamps shine on. `light`: the three pictures of the baked light, what it is multiplied with and what comes on top."""
    mat = bpy.data.materials.new(m["name"].rsplit("/", 1)[-1].removesuffix(".vmat") or "Map")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    t = mat.node_tree
    t.nodes.clear()
    new, socket = t.nodes.new, bpy.types.NodeSocket

    def vec(how, *ins):
        n = new("ShaderNodeVectorMath")
        n.operation = how
        for sock, v in zip(n.inputs, ins):
            stage._put(sock, v)
        return n.outputs["Value" if how == "DOT_PRODUCT" else "Vector"]

    def mix(by, a, b):
        n = new("ShaderNodeMix")
        n.data_type = "VECTOR"
        ins = [s for s in n.inputs if s.enabled]
        for sock, v in zip(ins, (by, a, b)):
            stage._put(sock, v)
        return next(s for s in n.outputs if s.enabled)

    def pic(file, uv="UVMap", data=False):
        n, at = new("ShaderNodeTexImage"), new("ShaderNodeUVMap")
        n.image, at.uv_map = _picture(os.path.normpath(os.path.join(folder, file)), data, uid), uv
        stage._put(n.inputs[0], at.outputs[0])
        return n
    paint = new("ShaderNodeAttribute")
    paint.attribute_name = "Color"
    tint = vec("MULTIPLY", paint.outputs["Color"], new("ShaderNodeObjectInfo").outputs["Color"])
    alpha, color = float(m.get("opacity", 1.0)), tuple(m["color"])
    if m.get("picture"):
        p = pic(m["picture"])
        color = p.outputs["Color"]
        if m.get("mask"):
            tint = mix(p.outputs["Alpha"], (1, 1, 1), tint)
        if m["how"] != "solid":
            alpha = p.outputs["Alpha"]
    color = vec("MULTIPLY", color, tint)
    if m.get("picture2") or m.get("color2"):
        second = pic(m["picture2"]).outputs["Color"] if m.get("picture2") else tuple(m["color2"])
        color = mix(paint.outputs["Alpha"], color, vec("MULTIPLY", second, paint.outputs["Color"]))
    if m["lit"]:
        at, pics = new("ShaderNodeAttribute"), []
        at.attribute_name = "Light"
        for im in light:
            n = new("ShaderNodeTexImage")
            n.image, n.extension = im, "EXTEND"
            stage._put(n.inputs[0], at.outputs["Vector"])
            pics.append(n.outputs["Color"])
        shine = vec("MULTIPLY_ADD", pics[2], vec("DOT_PRODUCT", pics[0], (1, 1, 1)), vec("MULTIPLY", pics[0], pics[1]))
    else:
        n = new("ShaderNodeGroup")
        n.node_tree = _around()
        shine = n.outputs[0]
    out = color if m.get("plain") else vec("MULTIPLY", color, shine)
    if m.get("glow") and max(m["glow"]) > 0.001:
        own = float(m.get("own", 0))
        g = vec("MULTIPLY", vec("MULTIPLY_ADD", color, (own,) * 3, (1 - own,) * 3), tuple(m["glow"]))
        if m.get("glow_picture"):
            g = vec("MULTIPLY", g, pic(m["glow_picture"], m.get("glow_uv", "UVMap"), bool(m.get("glow_mask"))).outputs["Color"])
        out = vec("ADD", out, g)
    if m["how"] == "add":
        n = new("ShaderNodeVectorMath")
        n.operation = "SCALE"
        stage._put(n.inputs[0], out)
        stage._put(n.inputs["Scale"], alpha)
        out = n.outputs[0]
    e = new("ShaderNodeEmission")
    stage._put(e.inputs["Color"], out)
    surface = e.outputs[0]

    def add(other):
        n = new("ShaderNodeAddShader")
        stage._put(n.inputs[0], surface)
        stage._put(n.inputs[1], other)
        return n.outputs[0]
    if m["how"] == "add":
        surface = add(new("ShaderNodeBsdfTransparent").outputs[0])
    elif sunny and not m.get("plain"):
        d = new("ShaderNodeBsdfDiffuse")
        stage._put(d.inputs["Color"], color)
        surface = add(d.outputs[0])
    if m["how"] in ("cut", "clear"):
        if m["how"] == "cut" and isinstance(alpha, socket):
            alpha = stage._math(t, "GREATER_THAN", alpha, 0.5)
        n = new("ShaderNodeMixShader")
        stage._put(n.inputs[0], alpha)
        stage._put(n.inputs[1], new("ShaderNodeBsdfTransparent").outputs[0])
        stage._put(n.inputs[2], surface)
        surface = n.outputs[0]
        mat.surface_render_method = "BLENDED" if m["how"] == "clear" else "DITHERED"
    stage._put(new("ShaderNodeOutputMaterial").inputs["Surface"], surface)
    mat.use_backface_culling = False
    stage._tidy(t)
    mat["dms_map"], mat[SURFACE] = uid, _made_from(m)
    return mat


def _made_from(m):
    return json.dumps(m, sort_keys=True)


def _surfaces(uid, folder, mats, light, sunny):
    """{number: material}. One that is in the file already is used again, so that what the user changed on it stays."""
    have = {m[SURFACE]: m for m in bpy.data.materials if m.get("dms_map") == uid and SURFACE in m}
    return {int(k): have.get(_made_from(m)) or _material(m, folder, light, sunny, uid) for k, m in mats.items()}


def _shapes(t, rows):
    """{(file, number): mesh} for these rows of the table, linked, or as they are here already."""
    out, want = {}, {}
    for f, m in sorted({*zip(t["lib"][rows].tolist(), t["mesh"][rows].tolist())}):
        want.setdefault(f, []).append(m)
    for f, some in want.items():
        lib = next((x for x in bpy.data.libraries if os.path.normcase(os.path.normpath(bpy.path.abspath(x.filepath))) == os.path.normcase(f)), None)
        have = {x.name: x for x in lib.users_id if isinstance(x, bpy.types.Mesh)} if lib else {}
        new = ["m{}".format(m) for m in some if "m{}".format(m) not in have]
        if new:
            if not os.path.isfile(f):
                raise Cannot("The shapes of the map are not there any more. Open the map again.")
            with bpy.data.libraries.load(f, link=True, relative=False) as (_there, here):
                here.meshes = list(new)
            have.update((n, x) for n, x in zip(new, here.meshes) if x)
        for m in some:
            if "m{}".format(m) not in have:
                raise Cannot("The map is not there or not whole. Open it again.")
            out[f, m] = have["m{}".format(m)]
    return out


def _linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4)


def _make(coll, t, rows, mats, surfaces, sunny):
    """New objects for these rows of the table."""
    uid, shapes = coll["dms_map"], _shapes(t, rows)
    colls = {c["dms_kind"]: c for c in coll.children_recursive if "dms_kind" in c}
    kinds = json.loads(coll[INFO])["kinds"]
    tints = np.concatenate([_linear(t["tint"][:, :3]), np.ones((len(t["tint"]), 1))], 1)
    out = []
    for i in rows.tolist():
        me = shapes[str(t["lib"][i]), int(t["mesh"][i])]
        o = bpy.data.objects.new(str(t["id"][i]), me)
        o.matrix_world = Matrix(t["matrix"][i].tolist())
        o.color = tints[i].tolist()
        o[THING], o["dms_map"], o[NAME] = str(t["id"][i]), uid, o.name
        slots = [int(x) for x in str(t["slots"][i]).split()]
        for s, m in zip(o.material_slots, slots):
            s.link, s.material = "OBJECT", surfaces[m]
        if not all(mats[str(m)]["lit"] for m in slots):
            for name, k in SIDES:
                o["dms_" + name] = t["around"][i, k].tolist()
        if not sunny:
            o.visible_shadow = False
        colls[kinds[t["kind"][i]]].objects.link(o)
        out.append(o)
    return out


def things(coll):
    """{number: object} of the things that came with the map, and the user's copies of them. A copy has the name of another object."""
    uid, first, more = coll["dms_map"], {}, []
    for o in bpy.data.objects:
        k = o.get(THING)
        if k is None or o.get("dms_map") != uid or o.library:
            continue
        was = first.get(k)
        if was is None:
            first[k] = o
        elif was.name != was.get(NAME) and o.name == o.get(NAME):
            first[k] = o
            more.append(was)
        else:
            more.append(o)
    return first, more


def _places(obs):
    """[n, 4, 4], where objects stand. As Blender last worked it out, so the view layer has to be up to date."""
    return np.array([o.matrix_world for o in obs], float).reshape(-1, 4, 4)


def moved(coll, first=None):
    """({number: where it stands now} of what was moved, [numbers] of what was deleted)"""
    tab, first = Table.of(coll), things(coll)[0] if first is None else first
    keys = [k for k in first if k in tab.at]
    if not keys:
        return {}, list(tab.at)
    now, was = _places([first[k] for k in keys]), tab.t["matrix"][[tab.at[k] for k in keys]]
    off = np.abs(now - was).max((1, 2)) > 1e-3
    return {keys[i]: now[i] for i in np.flatnonzero(off)}, [k for k in tab.at if k not in first]


def _untouched(o):
    return not o.children and not o.animation_data and not o.constraints and not o.modifiers and o.parent is None and (o.data is None or o.data.library is not None)


def show(coll, d, folder, light, sunny):
    """Makes the collection have what is in this folder. Returns how many things came, went, and stayed because the user changed them."""
    uid, t, had = coll["dms_map"], _new_table(d, folder), TABLE in coll
    used = sorted({int(x) for s in t["slots"].tolist() for x in s.split()})
    mats = {str(i): _whole(d["materials"][i], folder) for i in used}
    keep, old, first, was = {}, None, {}, None
    if had:
        _heal(uid)
        was, old = json.loads(coll[INFO]), Table.of(coll)
        first, _more = things(coll)
        there, _gone = moved(coll, first)
        same = was["map"] == d["map"]
        new = set(t["id"].tolist()) if same else set()
        leave = [k for k in first if k not in new]
        mine = {k for k in leave if k in there or k not in old.at or not _untouched(first[k])}
        go = [first[k] for k in leave if k not in mine]
        if same:
            keep = {k: old.at[k] for k in mine if k in old.at}
        else:
            for k in mine:
                _let_go(first[k])
            first = {}
        come = np.array([i for i, k in enumerate(t["id"].tolist()) if k not in first and not (same and k in old.at)], int)
    else:
        go, come = [], np.arange(len(t["id"]))
    if keep:
        rows = np.array(sorted(keep.values()))
        shift = len(d["materials"])
        slots = [[int(x) for x in s.split()] for s in old.t["slots"][rows].tolist()]
        mats.update({str(shift + x): old.mats[str(x)] for s in slots for x in s})
        more = {k: old.t[k][rows] for k in t if k != "slots"}
        more["slots"] = np.array([" ".join(str(shift + x) for x in s) for s in slots])
        t = {k: np.concatenate([t[k], more[k]]) for k in t}
    info = {"map": d["map"], "choice": d["choice"], "kinds": d["kinds"], "materials": mats, "stamp": d.get("stamp", "")}
    surfaces = _surfaces(uid, folder, mats, light, sunny)
    coll[INFO] = json.dumps(info)
    _make(coll, t, come, mats, surfaces, sunny)
    _keep_table(coll, t)
    if had and was["map"] == d["map"] and {k: was["choice"][k] for k in ("pictures", "detail")} != {k: d["choice"][k] for k in ("pictures", "detail")}:
        _dress(coll, first, surfaces)
    n = len(go)
    bpy.data.batch_remove(go)
    tidy(uid)
    return {"came": len(come), "went": n, "stayed": len(keep)}


def _whole(m, folder):
    """A material with whole paths, so that it can be made again later."""
    return {k: os.path.normpath(os.path.join(folder, v)) if k in ("picture", "picture2", "glow_picture") and v else v for k, v in m.items()}


def _dress(coll, first, surfaces):
    """Other pictures or another detail for the things that stay. A shape or material that the user gave to a thing is left alone."""
    tab = Table.of(coll)
    rows = [tab.at[k] for k in first if k in tab.at]
    shapes = _shapes(tab.t, np.array(rows, int)) if rows else {}
    for k, o in first.items():
        i = tab.at.get(k)
        if i is None or o.type != "MESH":
            continue
        if o.data.library:
            o.data = shapes[str(tab.t["lib"][i]), int(tab.t["mesh"][i])]
        for s, m in zip(o.material_slots, str(tab.t["slots"][i]).split()):
            if s.material and SURFACE in s.material and s.material.get("dms_map") == coll["dms_map"]:
                s.link, s.material = "OBJECT", surfaces[int(m)]


def _let_go(o):
    """This thing is the user's own from now on."""
    for k in (THING, NAME, "dms_map"):
        if k in o:
            del o[k]


def _ours(lib):
    """A file of shapes that the studio wrote: <map>/lib/full_....blend or light_....blend."""
    path = lib.filepath.replace("\\", "/").split("/")
    return len(path) > 2 and path[-2] == "lib" and path[-1].startswith(("full_", "light_")) and path[-3].split("_")[0] in ("sandbox", "hideout", "match")


def _heal(uid):
    """A file that was saved while the studio's files were there, and opened without them, has empty shapes and pictures. They are read again when the files are back."""
    for lib in list(bpy.data.libraries):
        if _ours(lib) and any(x.is_missing for x in lib.users_id if isinstance(x, bpy.types.Mesh)) and os.path.isfile(bpy.path.abspath(lib.filepath)):
            lib.reload()
    for im in bpy.data.images:
        if im.get("dms_map") == uid and im.source == "FILE" and not im.packed_file and not im.size[0]:
            im.reload()


def tidy(uid):
    """Shapes, materials and pictures of the map that nothing uses any more."""
    bpy.data.batch_remove([m for m in bpy.data.meshes if m.library and not m.users and _ours(m.library)])
    bpy.data.batch_remove([m for m in bpy.data.materials if m.get("dms_map") == uid and SURFACE in m and not m.users])
    bpy.data.batch_remove([i for i in bpy.data.images if i.get("dms_map") == uid and i.source == "FILE" and not i.users])
    bpy.data.batch_remove([g for g in bpy.data.node_groups if g.get(SURFACE) == "around" and not g.users])
    bpy.data.batch_remove([x for x in bpy.data.libraries if not x.users_id and _ours(x)])


def back(coll, some=None, light=(), sunny=False):
    """Puts things where the map has them, and brings back what was deleted. `some`: only these numbers. Returns how many."""
    tab, (first, _more) = Table.of(coll), things(coll)
    there, gone = moved(coll, first)
    want = set(there) if some is None else set(some) & set(there)
    for k in want:
        first[k].parent = None
        first[k].matrix_world = Matrix(tab.t["matrix"][tab.at[k]].tolist())
    lost = [tab.at[k] for k in gone if some is None or k in some]
    if lost:
        used = {x for i in lost for x in str(tab.t["slots"][i]).split()}
        surfaces = _surfaces(coll["dms_map"], "", {k: tab.mats[k] for k in used}, light, sunny)
        _make(coll, tab.t, np.array(lost, int), tab.mats, surfaces, sunny)
    return len(want) + len(lost)


def own_shape(o):
    """The shape of one thing becomes the user's own, so that it can be changed in Edit Mode."""
    o.data = o.data.copy()


def _change(old, new):
    """The change of a thing in the game's inches and axes, as 16 numbers: what is put on top of where it stands (from_blender in tools/map_things.py)."""
    return [float(x) for x in (BACK @ new @ np.linalg.inv(old) @ TO).ravel()]


def together(coll):
    """Pieces that the game keeps as one thing move together: the others follow the one that was moved last."""
    tab = Table.of(coll)
    many = {g: rows for g, rows in tab.groups.items() if len(rows) > 1}
    if not many:
        return False
    ids, out = tab.t["id"], False
    first = {str(ids[i]): None for rows in many.values() for i in rows}
    for o in bpy.data.objects:
        k = o.get(THING)
        if k in first and o.get("dms_map") == coll["dms_map"] and (first[k] is None or o.name == o.get(NAME)):
            first[k] = o
    seen = _SEEN.setdefault(coll["dms_map"], {})
    for g, rows in many.items():
        have = [(i, first[str(ids[i])]) for i in rows if first[str(ids[i])] is not None]
        if not have:
            continue
        by = [np.array(o.matrix_world, float) @ np.linalg.inv(tab.t["matrix"][i].astype(float)) for i, o in have]
        last = seen.get(g, np.eye(4))
        lead = next((b for b in by if np.abs(b - last).max() > 1e-3), None)
        if lead is not None and any(np.abs(b - lead).max() > 1e-3 for b in by):
            for (i, o), b in zip(have, by):
                if np.abs(b - lead).max() > 1e-3:
                    o.matrix_world = Matrix((lead @ tab.t["matrix"][i]).tolist())
                    out = True
        if lead is not None:
            seen[g] = lead
    return out


_SEEN = {}


def changes(coll):
    """({thing: "hide" or 16 numbers} for the game, {why not: how many}, how many copies the user made)"""
    tab, (first, more) = Table.of(coll), things(coll)
    there, gone = moved(coll, first)
    out, no = {}, {}
    for k, new in [*there.items(), *((k, None) for k in gone)]:
        i = tab.at[k]
        g, why = str(tab.t["group"][i]), str(tab.t["may"][i])
        if not g or why:
            no[why] = no.get(why, 0) + 1
        elif g not in out or out[g] == "hide":
            whole = [x for x in tab.groups[g] if str(tab.t["id"][x]) in first]
            if new is not None:
                out[g] = _change(tab.t["matrix"][i].astype(float), new)
            elif not whole:
                out[g] = "hide"
    return out, no, len(more)


def take(coll, want):
    """The other way: brings the studio's changes into the scene. Returns those whose things are not here."""
    tab, (first, _more) = Table.of(coll), things(coll)
    of = {str(tab.t["id"][i]): g for g, rows in tab.groups.items() for i in rows}
    rest = {}
    for k, c in want.items():
        rows = tab.groups.get(k) or tab.groups.get(of.get(k), [])
        if not rows:
            rest[k] = c
        for i in rows:
            o = first.get(str(tab.t["id"][i]))
            if o is None:
                continue
            if c == "hide":
                bpy.data.objects.remove(o)
            else:
                o.matrix_world = Matrix((TO @ np.array(c, float).reshape(4, 4) @ BACK @ tab.t["matrix"][i]).tolist())
        if rows and c != "hide":
            _SEEN.setdefault(coll["dms_map"], {})[str(tab.t["group"][rows[0]])] = TO @ np.array(c, float).reshape(4, 4) @ BACK
    return rest


def forget():
    """Another file is open."""
    Table.kept.clear()
    _SEEN.clear()
