"""A part that swings, from the project to the compiled model: who swings, the proxy, its bones and values, and what the game's compiler makes of it. Needs no window"""
import re, shutil
from where import *
import numpy as np
import modkit, model_swap as ms, model_build as mb, model_parts, part_edit, cloth_build, cloth_sim, dmx_mesh, source1
from model_base import is_cloth
from app.universal_glb import load_glb_asset
n_ok = [0, 0]


def ok(name, c, extra=""):
    n_ok[0 if c else 1] += 1
    print("PASS" if c else "FAIL", name, extra, flush=True)


def grid(rows, cols, at, closed, turn):
    """Points `at`(row, column), both 0 to 1, and their triangles."""
    v = np.array([at(i / (rows - 1), j / (cols if closed else cols - 1)) for i in range(rows) for j in range(cols)], float)
    i, j = (x.ravel() for x in np.meshgrid(np.arange(rows - 1), np.arange(cols if closed else cols - 1), indexing="ij"))
    n = (j + 1) % cols
    t = np.concatenate([np.c_[i * cols + j, (i + 1) * cols + j, (i + 1) * cols + n], np.c_[i * cols + j, (i + 1) * cols + n, i * cols + n]])
    return v, t[:, ::-1] if turn else t


def piece(name, v, t, colour):
    n, f = np.zeros_like(v), np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    for k in range(3):
        np.add.at(n, t[:, k], f)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return {"name": name, "v": v.astype(np.float32), "n": n.astype(np.float32), "uv": np.c_[(v[:, 1] + 30) / 60, v[:, 2] / 80].astype(np.float32), "tri": t, "color": colour}


ring = lambda a, b, z, x=0, y=0: lambda f, s: (x + a(f) * np.cos(2 * np.pi * s), y + b(f) * np.sin(2 * np.pi * s), z(f))
skirt = lambda d: ring(lambda f: (8 + 6 * f - d) * .9, lambda f: 8 + 6 * f - d, lambda f: 46 - 24 * f)
cape = lambda d: lambda f, s: (-7 - 5 * f + d, (s - .5) * (14 + 14 * f), 62 - 44 * f)
cloak = [piece("cloak", *grid(20, 14, cape(0), False, True), (.1, .6, .1)), piece("cloak_in", *grid(20, 14, cape(.4), False, False), (.1, .6, .6))]
FIG, CLOAK = S / "figure.glb", S / "cloak.glb"
FIG.write_bytes(source1.glb([piece("body", *grid(30, 24, ring(lambda f: 6.5, lambda f: 7.5, lambda f: 78 * f), True, True), (.6, .5, .4)),
                             piece("skirt_out", *grid(14, 36, skirt(0), True, False), (.7, .1, .1)), piece("skirt_in", *grid(14, 36, skirt(.4), True, True), (.1, .1, .7)),
                             piece("cape", *grid(20, 14, cape(0), False, True), (.1, .6, .1)), piece("cape_in", *grid(20, 14, cape(.4), False, False), (.1, .6, .6)),
                             piece("tail", *grid(14, 8, ring(lambda f: 1.6 - f, lambda f: 1.6 - f, lambda f: 64 - 26 * f, 9), True, False), (.6, .6, .1))], {"name": "figure"}))
CLOAK.write_bytes(source1.glb(cloak, {"name": "cloak"}))
G = modkit.Game()
MESH = {"Paige": ["bookworm", "head"], "Billy": ["punkgoat_model"], "Haze": ["body"], "Yamato": ["yamato_model"]}
SW = {"loose": 0.35, "held": "top"}


def hero(name):
    return next(h for h in G.heroes() if h["name"] == name)["model"]


def own(name, parts=()):
    return {"id": "e1", "type": "model", "path": hero(name), "file": str(FIG), "replace": MESH[name][:1], "hide": MESH[name][1:], "parts": list(parts)}


def pieces(name):
    a, e = ms.hero_asset(G, hero(name)), own(name)
    return a, part_edit.with_own(model_parts.Parts(a), ms.load_source(FIG, G.blender), a, e)


def sel(P, *names, only=None):
    return model_parts.pack({k: np.ones(len(P.regions[k].tri), bool) if only is None else only(P.regions[k]) for k in P.own if k.split("|")[1] in names})


# --- the project and the plan ---
A, P = pieces("Billy")
one = {"id": "s1", "name": "Skirt", "sel": sel(P, "skirt_out", "skirt_in"), "swing": SW}
ok("swinging alone counts as a change", part_edit.changes(one) and not part_edit.changes({**one, "swing": None}))
ok("what the triangles get", part_edit.swing_of(one) == {"id": "s1", "name": "Skirt", **SW} and part_edit.swing_of({"id": "x"}) is None, part_edit.swing_of(one))
plan = part_edit.Plan(P, [one], {"punkgoat_model"})
g = [x for v in plan.groups.values() for x in v]
ok("a part that only swings is not gone", len(g) == 2 and all(x.swing and not x.gone and x.move is None and x.look is None for x in g))
half = {"id": "s2", "name": "Hem", "sel": sel(P, "skirt_out", only=lambda r: r.center[:, 2] < np.median(r.center[:, 2])), "swing": {"loose": 0.9, "held": "body"}}
key = next(k for k in P.own if "|skirt_out" in k)
got = {x.swing["id"]: x for x in part_edit.Plan(P, [half, one], set()).groups[key]}
ok("the smaller part wins", set(got) == {"s1", "s2"} and got["s2"].swing["loose"] == .9 and not (got["s1"].faces & got["s2"].faces).any() and (got["s1"].faces | got["s2"].faces).all())
red = {**half, "swing": None, "color": {"hue": 90}, "move": [0, 0, 1]}
got = part_edit.Plan(P, [red, one], set()).groups[key]
ok("a smaller part with another change swings along", all(x.swing["id"] == "s1" for x in got) and sum(bool(x.look and x.move) for x in got) == 1, len(got))
got = part_edit.Plan(P, [{**half, "swing": None, "hide": True}, one], set()).groups[key]
ok("hidden stays hidden", sum(x.gone for x in got) == 1 and next(x for x in got if x.gone).swing is None)
game = next(k for k in P.regions if not k.startswith("own:"))
ok("the game's own pieces never swing", not part_edit.Plan(P, [{"id": "g", "sel": model_parts.pack({game: np.ones(len(P.regions[game].tri), bool)}), "swing": SW}], set()).groups)
got = part_edit.Plan(P, [{**one, "model": {"file": str(CLOAK), "add": True}}], set())
ok("an added model swings alone", not any(x.swing for v in got.groups.values() for x in v) and len(got.models) == 1)
ok("the preview makes its shape again", part_edit.shape_key([one]) != part_edit.shape_key([{**one, "swing": None}]))
stiff = {**one, "model": {"file": str(CLOAK), "stiff": True}}
place = lambda e: part_edit.place_model(ms.load_source(CLOAK, G.blender), A, P, e, P.valid(e["sel"]))  # noqa: E731
ok("stiff doesn't count when it swings", len(np.unique(place(stiff)[0]["w"], axis=0)) > 5 and len(np.unique(place({**stiff, "swing": None})[0]["w"], axis=0)) == 1)
lost = {"punkgoat_model"}
stand, full = part_edit.Plan(P, [one], lost).standing(), part_edit.Plan(P, [one], set()).standing()
ok("the rest of the hero", len(stand) < len(full) and len(full) > 10000, (len(stand), len(full)))

# --- the cloth ---
bones = A.skeleton.bones
prims = part_edit.dressed(plan, ms.fit(ms.load_source(FIG, G.blender), A, own("Billy"), MESH["Billy"][:1])[1], None, np.eye(3))
ok("the pieces know what they swing with", [d["material"] for d in prims if d.get("swing")] == ["skirt_out", "skirt_in"], [d["material"] for d in prims])
seen = []  # the same as the preview has it: other lists of points, other order, single precision
for d in reversed(prims):
    c = d["idx"][::-1].reshape(-1)
    seen.append({"v": d["v"][c].astype(np.float32), "j": d["j"][c], "w": d["w"][c].astype(np.float32), "idx": np.arange(len(c)).reshape(-1, 3), **({"swing": d["swing"]} if "swing" in d else {})})
s, = cloth_build.swing_parts(prims, stand, bones)
s2, = cloth_build.swing_parts(seen, stand, bones)
far = np.linalg.norm(s.proxy.v[:, None] - s2.proxy.v, axis=2).min(1).max()
ok("preview and build get the same proxy", len(s.proxy.v) == len(s2.proxy.v) and far < .05, (len(s.proxy.v), len(s2.proxy.v), round(float(far), 4)))
ok("both sides in one cloth", len(s.enable) == 2 and all(len(x) == len(prims[i]["v"]) and x.min() == 0 and x.max() == 1 and np.array_equal(prims[i]["sways"], x) for i, x in s.enable.items()))
names = np.array([b.name for b in bones])
ok("bones of the proxy", s.joints.shape == (len(s.proxy.v), 4) and np.allclose(s.weights.sum(1), 1) and not any(is_cloth(n) for n in names[s.joints].ravel()))
low = s.proxy.depth > .8
legs = sum((s.weights * (np.char.find(names[s.joints], f"_{x}") > 0) * (np.char.find(names[s.joints], "leg_") == 0)).sum(1)[low].mean() for x in "LR")
ok("the hem follows the legs", legs > .5, round(float(legs), 2))
free = s.proxy.hold < .5
v = s.values
ok("the values of the game", (v["cloth_enable"] == free).all() and .5 < v["cloth_goal_strength_v2"][free].max() < .65 and .28 < v["cloth_goal_strength_v2"][free].min() < .4 and 6 < v["cloth_stray_radius"].max() < 9,
   {k: (round(float(x.min()), 2), round(float(x.max()), 2)) for k, x in v.items()})
fake = [type("B", (), {"name": n, "parent": p}) for n, p in (("pelvis", -1), ("leg", 0), ("$cloth_m0p1", 1), ("$cloth_m0p2", 2))]
ok("a bone of the hero's own cloth is led back", cloth_build.carriers(fake).tolist() == [0, 1, 1, 1])
plain = [{k: x for k, x in d.items() if k not in ("swing", "sways", "maps")} for d in prims]
ok("nothing happens without it", cloth_build.swing_parts(plain, stand, bones) == [] and not any("sways" in d or "maps" in d for d in plain))
try:
    cloth_build.swing_parts([{**prims[0], "idx": prims[0]["idx"][:1] * 0, "swing": {"id": "a", "name": "Tiny bit", **SW}}], stand, bones)
    said = ""
except modkit.ModError as exc:
    said = str(exc)
ok("a part that can't swing is named", said.startswith('"Tiny bit" can\'t swing. ') and said.endswith(".") and "..." not in said, said)

# --- the model's description ---
add = {}
for h in MESH:
    t = (G.decompile(hero(h)) / hero(h)[:-2]).read_text("utf-8")
    a = ms.hero_asset(G, hero(h))
    add[h] = sorted(a.skeleton.bones[x["bone"]].name for x in cloth_build.missing_shapes(t, a))
five = ["leg_lower_L", "leg_lower_R", "leg_upper_L", "leg_upper_R", "pelvis"]
ok("legs to bump into, where there are none", add == {"Paige": [], "Billy": five, "Haze": five, "Yamato": []}, add)
two = cloth_build.add_nodes(cloth_build.add_nodes(t, "a.dmx", [], "n1"), "b.dmx", [], "n2")
a, b = mb._block(two, "ClothProxyMeshList")
ok("behind the hero's own cloth, whose numbers stay", [f.rsplit("/")[-1] for f in re.findall(r'filename = "([^"]*)"', two[a:b])] == ["yamato_cloth_proxy.dmx", "a.dmx", "b.dmx"])


# --- the game's compiler ---
def build(e):
    cc = modkit.Compiler(G, lambda *_: None)
    cc.reset()
    try:
        return mb.build(G, e, cc)
    finally:
        cc.clear()


def check(label, e, want):
    """`want`: {material or mesh of what swings: name of the part}, in the order of the parts"""
    kept, was = [], cloth_build.add_swings
    cloth_build.add_swings = lambda t, sw, *a: (kept.extend(sw), was(t, sw, *a))[1]
    try:
        raw = build(e)[e["path"]]
    finally:
        cloth_build.add_swings = was
    ok(f"{label}: compiled", [x.name for x in kept] == want, [(x.name, len(x.proxy.v)) for x in kept])
    before = G.read(e["path"])
    refs = lambda d: {x for x in re.findall(rb"[\w/+.]+\.(?:vnmgraph|vnmskel)[\w/+.]*", d)}  # noqa: E731
    ok(f"{label}: animations and skeleton as before", refs(raw) == refs(before) and len(refs(raw)) > 1, len(refs(raw)))
    f = S / f"{label.split()[0]}.vmdl_c"
    f.write_bytes(raw)
    out = G.decompile_file(f, "*.vmdl")
    t = next(out.rglob("*.vmdl")).read_text("utf-8")
    a, b = mb._block(t, "ClothProxyMeshList")
    olds = len(re.findall('"ClothProxyMeshFile"', (G.decompile(e["path"]) / e["path"][:-2]).read_text("utf-8")))
    ok(f"{label}: every proxy is there", len(re.findall('"ClothProxyMeshFile"', t[a:b])) == olds + len(kept), olds)
    ok(f"{label}: legs to bump into", all(f'parent_bone = "{x}"' in t for x in five))
    swinging = 0
    for p in out.rglob("*.dmx"):
        if "proxy" not in p.name and "lod" not in p.name:
            swinging += sum(x.kind == "DmeVertexData" and "cloth_enable$0" in x.attrs and x["cloth_enable$0"].max() > .5 for x in dmx_mesh.read(p))
    ok(f"{label}: the visible mesh keeps cloth_enable", swinging >= 2, swinging)
    o = S / f"glb_{f.stem}"
    shutil.rmtree(o, ignore_errors=True)
    o.mkdir()
    G._cli("-i", str(f), "-o", str(o) + "/", "-d", "--gltf_export_format", "glb", "--game", str(G.dir))
    m = load_glb_asset(f"swing::{label}", next(o.rglob("*.glb")))
    names, at = [b.name for b in m.skeleton.bones], np.asarray(m.skeleton.rest_w_mat)[:, :3, 3]
    tied = np.array([is_cloth(n) for n in names])
    hangs = {}
    for q in m.primitives:
        u = np.unique(q.indices)
        ids = q.joint_indices[u][(q.joint_weights[u] > .02) & tied[q.joint_indices[u]]]
        for k, x in enumerate(kept):
            if len(ids) and np.linalg.norm(q.v_rest[u].mean(0) - x.proxy.v.mean(0)) < 4 and len(u) < 2000:
                hangs.setdefault(k, []).append({names[i].split("p")[0] for i in np.unique(ids)})
    ok(f"{label}: each part hangs on its own proxy only", len(hangs) == len(kept) and all(len(x) == 1 for v in hangs.values() for x in v) and len({next(iter(v[0])) for v in hangs.values()}) == len(kept), hangs)
    here = {n for n in names if not is_cloth(n)}
    ok(f"{label}: the hero's bones are all there", {b.name for b in ms.hero_asset(G, e["path"]).skeleton.bones if not is_cloth(b.name)} <= here and len(names) < 1024, len(names))


def part(P, i, name, *mats, **more):
    return {"id": f"s{i}", "name": name, "sel": sel(P, *mats), "swing": SW, **more}


check("Billy 1", own("Billy", [part(P, 1, "Skirt", "skirt_out", "skirt_in")]), ["Skirt"])
a, P2 = pieces("Yamato")
check("Yamato 3", own("Yamato", [part(P2, 1, "Skirt", "skirt_out", "skirt_in"), part(P2, 2, "Cape", "cape", "cape_in", color={"hue": 90}), part(P2, 3, "Tail", "tail", move=[0, 0, 1])]), ["Skirt", "Cape", "Tail"])
a, P2 = pieces("Paige")
check("Paige 2", own("Paige", [part(P2, 1, "Skirt", "skirt_out", "skirt_in"), part(P2, 2, "Cape", "cape", "cape_in", swing={"loose": .8, "held": "body"})]), ["Skirt", "Cape"])
a = ms.hero_asset(G, hero("Haze"))
P2 = model_parts.Parts(a)
top = model_parts.pack({k: r.center[:, 2] > 40 for k, r in P2.regions.items() if k.startswith("body|")})
check("Haze added", {"id": "e1", "type": "model", "path": hero("Haze"), "parts": [{"id": "b1", "name": "Cloak", "sel": top, "swing": SW, "model": {"file": str(CLOAK), "add": True}}]}, ["Cloak"])
import accessories
worn = {"id": "b1", "name": "Cloak", "swing": SW, "model": {"file": str(CLOAK), "spot": "back", "from": accessories.measure(ms.load_source(CLOAK, G.blender).primitives, "back")}}
f = build(own("Billy", [worn]))[hero("Billy")]
(S / "worn.vmdl_c").write_bytes(f)
out = G.decompile_file(S / "worn.vmdl_c", "*.vmdl")
out = out if out.is_dir() else out.parent
where_ = [p.name for p in out.rglob("*.dmx") for x in dmx_mesh.read(p) if x.kind == "DmeFaceSet" and re.search(r"/[0-9a-f]{6}_cloak", x["material"]["mtlName"])]
ok("a model put on a body of one's own goes into that body, not into a mesh that is mostly hidden", where_ and all("punkgoat_model" in x for x in where_), where_)
try:
    cloth_build.swing_parts([{"swing": {"id": "x", "name": "Flag", "loose": .3, "held": "top"}, "idx": np.array([[0, 1, 2]]), "v": np.eye(3)}], np.zeros((0, 3)), A.skeleton.bones[:1])
    ok("a model without moving bones says so", False)
except modkit.ModError as exc:
    ok("a model without moving bones says so", "no bones that move" in str(exc), exc)
code = (R / "tools/kit_compile.py").read_text(encoding="utf-8")
ok("a changed cloth builds again", all(f'"{n}.py"' in code for n in ("cloth", "cloth_build", "cloth_sim")))
print(f"{n_ok[0]} passed, {n_ok[1]} failed")
sys.stdout.flush()
os._exit(0 if not n_ok[1] else 1)
