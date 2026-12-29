"""The option "This part swings": the panel, cloth in the 3D preview and in the photo studio, and what is said about it. test_swing_page.py Paige|Haze"""
import sys
HERO = sys.argv[1] if len(sys.argv) > 1 else "Paige"
sys.argv[1:] = [HERO]
from base import *
import copy
import faulthandler
import numpy as np
from PIL import Image, ImageDraw
import accessories, cloth_build, cloth_sim, copy_look, model_parts, model_swap as ms, part_edit, publish, source1
from app import mod_preview, part_base
from app.mod_widgets import scroll
faulthandler.dump_traceback_later(170, exit=True)


def tube(rows, around, size, inner):
    """A ring that gets wider: `size`(0 to 1) gives (half depth, half width, height). `inner`: seen from the inside."""
    u = np.linspace(0, 2 * np.pi, around, endpoint=False)
    v = np.concatenate([np.c_[MID[0] + a * np.cos(u), MID[1] + b * np.sin(u), np.full(around, z)] for a, b, z in (size(i / (rows - 1)) for i in range(rows))])
    i, j = (x.ravel() for x in np.meshgrid(np.arange(rows - 1), np.arange(around), indexing="ij"))
    n = (j + 1) % around
    q = np.c_[i * around + j, (i + 1) * around + j, (i + 1) * around + n, i * around + n]
    t = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    return v, t[:, ::-1] if inner else t


def piece(name, v, t, colour):
    n, f = np.zeros_like(v), np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    for k in range(3):
        np.add.at(n, t[:, k], f)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return {"name": name, "v": v.astype(np.float32), "n": n.astype(np.float32), "uv": np.zeros((len(v), 2), np.float32), "tri": t, "color": colour}


w = make((1280, 720))
pv, st, mo = w.preview, w.studio, w.pages["models"]
pn = mo.panel
pump(until=lambda: pv.look is not None)
w.heroes.select(w.game.hero(HERO)["id"])
pump(until=lambda: pv.look and pv.look.hero["name"] == HERO)
idle(w)
w.show_page("models")
idle(w)
look = pv.look
parts = lambda: (modkit.find_edit(st.project, "model", look.hero["model"]) or {}).get("parts") or []  # noqa: E731

# a skirt that fits this hero, red outside and blue inside
A = look.asset
at = {b.name: A.skeleton.rest_w_mat[i][:3, 3] for i, b in enumerate(A.skeleton.bones)}
MID, knee = at["pelvis"], at["leg_lower_L"]
skin = np.concatenate([p.v_rest[np.unique(p.indices)] for p in A.primitives if p.shown and not p.is_default_prop])
near = lambda z: skin[(np.abs(skin[:, 2] - z) < 1.5) & (np.abs(skin[:, 1] - MID[1]) < 11)] - MID  # noqa: E731
top, low = MID[2] + 1.5, knee[2] - 1
a0, b0 = (float(np.percentile(np.abs(near(top)[:, k]), 97)) + .8 for k in (0, 1))
size = lambda d: lambda f: (a0 + 5 * f - d, b0 + 5 * f - d, top + (low - top) * f)  # noqa: E731
SKIRT, ALONE = T / "skirt.glb", T / "tiny.glb"
rows = 120 if HERO == "Haze" else 24
SKIRT.write_bytes(source1.glb([piece("outside", *tube(rows, 60, size(0), False), (.75, .08, .08)), piece("inside", *tube(rows, 60, size(.35), True), (.1, .15, .75))], {"name": "skirt"}))
ALONE.write_bytes(source1.glb([piece("tiny", np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float), np.array([[0, 1, 2]]), (1, 1, 0))], {"name": "tiny"}))


def pick(z):
    """The part of the hero that is there."""
    best = min(((float(np.linalg.norm(c - MID - [0, 0, z])), k, i) for k, r in look.pieces.regions.items() if r.prim.shown and not r.prim.is_default_prop
                for i in [int(np.linalg.norm(r.center - MID - [0, 0, z], axis=1).argmin())] for c in [r.center[i]]))
    pn.at = best[1:]
    pn._take(look.pieces.pick(*best[1:], model_parts.LEVELS[-1]))


def painted(view, wide=300, high=420, clear=False):
    """What the photo studio shows, drawn without OpenGL, which the windowless mode of Qt doesn't have. Only what faces the camera is drawn."""
    a = np.radians(view.yaw_deg)
    to, side = np.array([np.cos(a), np.sin(a), 0]), np.array([-np.sin(a), np.cos(a), 0])
    out, tris, shades = Image.new("RGB", (wide, high), (70, 74, 80)), [], []
    k = high / 92
    for q, (v, _n) in zip(p.asset.primitives, view._instance_buffers["hero"]):
        if not q.shown or q.is_default_prop:
            continue
        x = v[q.indices.reshape(-1, 3)].astype(float)
        n = np.cross(x[:, 1] - x[:, 0], x[:, 2] - x[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        see = n @ to > 0
        light = (.35 + .65 * np.clip(n[see] @ (to * .7 + side * .5 + [0, 0, .5]), 0, 1))[:, None]
        base = np.array({"outside": (.85, .15, .12), "inside": (.15, .25, .9)}.get(next((s for s in ("outside", "inside") if s in f"{q.mesh_name} {q.material_name}"), ""), (.75, .72, .68)))
        tris.append(x[see])
        shades.append(light * base * 255)
    x, c = np.concatenate(tris), np.concatenate(shades).astype(int)
    mid = p.motion.pose(p.asset, 0)[[b.name for b in A.skeleton.bones].index("pelvis")][:3, 3] if p.motion else MID
    flat = np.stack([wide / 2 + (x - mid) @ side * k, high - 12 - x[..., 2] * k], axis=2)
    d = ImageDraw.Draw(out)
    for i in np.argsort((x @ to).mean(axis=1)):
        d.polygon([tuple(q) for q in flat[i]], fill=tuple(c[i]))
    return out


def here(sel):
    """A box that puts a model on the part without moving or resizing it."""
    p = look.pieces.points(look.pieces.valid(sel))
    lo, hi = p.min(axis=0), p.max(axis=0)
    z = hi[2] - .12 * (hi[2] - lo[2])
    return [[float(lo[0]), float(lo[1]), float(z)], [float(hi[0]), float(hi[1]), float(z + 1)]]


# --- the panel ---
pick(0)
ok("not on the game's own parts", pn.part and not pn.box_swing.isVisibleTo(pn), (pn.part or {}).get("name"))
pn.part["swing"] = dict(part_base.SWING)
ok("and never stored for them", part_base.tidy(copy.deepcopy(pn.part)).get("swing") is None and not part_edit.changes(part_base.tidy(copy.deepcopy(pn.part))))
pn.part.pop("swing")
pn.add_model(str(SKIRT), True)
idle(w)
mid = here(pn.part["sel"])
b = np.array(mid)
pn._model_set(box=[[*(b[0][:2]).tolist(), b[0][2]], b[1].tolist()])
idle(w)
prim = next(p for p in pv.edited.primitives if p.key.startswith("model:"))
pn._model_set(move=(np.array([MID[0], MID[1], low]) - [*(prim.v_rest[:, :2].min(0) + prim.v_rest[:, :2].max(0)) / 2, prim.v_rest[:, 2].min()]).tolist())
idle(w)
prim = next(p for p in pv.edited.primitives if p.key.startswith("model:"))
ok("the skirt is where it belongs", abs(prim.v_rest[:, 2].min() - low) < .2 and abs(np.ptp(prim.v_rest[:, 2]) - (top - low)) < 1.5, (prim.v_rest.min(0).round(1).tolist(), prim.v_rest.max(0).round(1).tolist()))
ok("offered for a model on a part", pn.box_swing.isVisibleTo(pn) and not pn.more_swing.isVisibleTo(pn) and not pn.chk_swing.isChecked())
ok("nothing swings by itself", not pv.cloths() and not pv.edited.sways)
stiff_there = pn.chk_stiff.isVisibleTo(pn)


def frames(n=60):
    """Milliseconds the pose thread needs for one picture of the run, in the middle and at worst."""
    m, a, took = pv.motion, pv.showing(), []
    if c := pv.cloths():
        pv._timer.stop()
        pump(.1)
    for i in range(n):
        bufs, t0 = [None] * len(a.primitives), time.perf_counter()
        world = m.pose(a, i / 60 * m.fps % m.round)
        a.skin_into(world, bufs)
        if c:
            c.move(a, world, bufs, 1 / 60)
        took.append((time.perf_counter() - t0) * 1000)
    return round(float(np.median(took)), 1), round(max(took), 1)


pn.b_walk.click()
idle(w)
ok("the walk plays", pv.walks() and pv.playing and pn.b_walk.text() == "Stop walking", pv.clip)
plain = frames()
pn.b_walk.click()
ok("and stops", not pv.playing and pn.b_walk.text() == "Show it walking")
t0 = time.time()
pn.chk_swing.click()
ok("stored whole", parts()[0]["swing"] == {"loose": .35, "held": "top"}, parts()[0].get("swing"))
idle(w)
print("   ready after", round(time.time() - t0, 1), "s")
c = pv.cloths()
print("   mesh", c and len(c.cloths[0].made.proxy.v))
ok("the cloth is there", c and len(c.cloths) == 1 and not c.said and len(c.cloths[0].bound) == 2, c and c.said)
ok("the words", "swings" in pn.lbl_state.text() and "swings" in pn.done.item(0).text(), pn.lbl_state.text())
ok("no \"stiff\" beside it", stiff_there and not pn.chk_stiff.isVisibleTo(pn) and pn.more_swing.isVisibleTo(pn))
pump(until=lambda: c.left == 0 and not pv._pose_busy, limit=10)
ok("it comes to rest", c.left == 0 and not pv._pose_busy)
spot = [i for i, _s in pv.edited.sways]
ok("in the view", all(np.isfinite(pv.vp._instance_buffers["hero"][i][0]).all() for i in spot))
still = [pv.vp._instance_buffers["hero"][i][0].copy() for i in spot]
stamp = c.cloths[0].made
pn.s_loose.value_changed.emit(.9)
pump(.6)
ok("looser is felt at once", pv.cloths() is c and c.cloths[0].made is stamp and c.cloths[0].loose == .9 and np.abs(pv.vp._instance_buffers["hero"][spot[0]][0] - still[0]).max() > .05,
   round(float(np.abs(pv.vp._instance_buffers["hero"][spot[0]][0] - still[0]).max()), 2))
pn.s_loose.edit_finished.emit()
idle(w)
ok("and kept", parts()[0]["swing"] == {"loose": .9, "held": "top"} and pv.cloths() is c)
w.studio.undo()
idle(w)
ok("undone", parts()[0]["swing"]["loose"] == .35 and c.cloths[0].loose == .35 and abs(pn.s_loose.value() - .35) < 1e-6)
pn.b_walk.click()
idle(w)
pump(.7)
seen = []
for _ in range(12):
    pump(.05)
    seen.append(pv.vp._instance_buffers["hero"][spot[0]][0].copy())
ok("it moves while playing", pv.walks() and all(np.isfinite(x).all() for x in seen) and np.abs(seen[-1] - seen[0]).max() > .5)
swinging = frames()
print(f"   one picture: {plain[0]} ms without, {swinging[0]} ms with swing (worst {plain[1]} and {swinging[1]}); points of the skirt: {sum(len(pv.edited.primitives[i].v_rest) for i in spot)}")
ok("fast enough", swinging[0] < plain[0] + 25, (plain, swinging))
pv._timer.start()
pv.compare.setCurrent("original", emit=True)
idle(w)
pump(.2)
pv.compare.setCurrent("edited", emit=True)
idle(w)
pump(.2)
ok("there again after the original", pv.cloths() is c and pv.vp.shown is pv.edited and not c.said)
pn._change(color={"hue": 40, "saturation": 1, "brightness": 1, "contrast": 1, "tint": "#ffffff", "tint_amount": 0})
pump(.05)
ok("a colour keeps the cloth", pv.cloths() is c or pv.jobs.has("geo"))
idle(w)
ok("made once only", pv.cloths() is c)
st.undo()
idle(w)
pn.cmb_held.setCurrentIndex(1)
pn.cmb_held.activated.emit(1)
idle(w)
ok("held where it touches", parts()[0]["swing"]["held"] == "body" and (pv.cloths() is not c or pv.why_stiff(pn.part["id"])), pv.why_stiff(pn.part["id"]))
st.undo()
idle(w)
ok("back to the cloth that was made", pv.cloths() is c and pn.cmb_held.currentData() == "top")

# --- pictures: the photo studio, from the side and from the front ---
from app import photo_view
if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    photo_view.PhotoView.photo = lambda self, wide, high, clear=False: Image.new("RGB", (wide, high))
p = mw.PhotoWindow(w)
idle(w)
ok("the photo studio has its own cloth", p.cloths and p.cloths is not c and p.cloths.cloths[0].sim is not c.cloths[0].sim and p.cloths.cloths[0].loose == .35)
p._got_motion(pv.clip, pv.motion, 0.0)
p._moment(.2)
ok("a new moment starts again", p.cloths.left > 0)
im = p._photo()
ok("it hangs still for a photo", p.cloths.left == 0 and im.size == p._size())
MB = p.motion.round / p.motion.fps
strip = Image.new("RGB", (6 * 300, 3 * 420))
longer, deep = [], 0.0
for line, (yaw, swing) in enumerate(((90, True), (10, True), (90, False))):
    p.view.yaw_deg, keep = yaw, p.cloths
    p.cloths = p.cloths if swing else None
    p._run_up(0)
    for i in range(48):
        p._pose(i / 48 * MB, MB / 48)
        if swing:
            k = keep.cloths[0]
            e0, e1, rest = k.sim._all
            longer.append(np.linalg.norm(k.sim.x[e0] - k.sim.x[e1], axis=1) / rest - 1)
            deep = max(deep, float(k.sim.inside()[k.sim.free].max()))
        if i % 8 == 0:
            strip.paste(painted(p.view), (i // 8 * 300, line * 420))
    p.cloths = keep
strip.save(S / f"walk_{HERO}.png")
far = np.percentile(np.concatenate(longer), [50, 95, 100]).round(2).tolist()
ok("no wild cloth in the run", far[1] < .6 and deep < .05 and not p.cloths.said, (far, round(deep, 3)))
if p.chk_gun.isVisibleTo(p):
    p.chk_gun.setChecked(True)
    idx = [i for i, _s in p.asset.sways]
    ok("without the weapon", all(p.asset.primitives[i].key.startswith("model:") for i in idx) and len(idx) == 2, idx)
core.save_file = lambda *_a: str(T / "film.gif")
p.s_long.setValue(1.0)
moved, pose = [], p._pose
p._pose = lambda t=None, dt=0.0: (pose(t, dt), moved.append((dt, p.cloths.cloths[0].x.copy())))
p.save_film("gif")
pump(until=lambda: p.film is None, limit=60)
p._pose = pose
film = [x for dt, x in moved if abs(dt - 1 / 20) < 1e-9]
ok("a film moves it picture by picture", (T / "film.gif").is_file() and len(film) == 20 and [round(dt, 4) for dt, _x in moved[:30]] == [.0333] * 30 and np.abs(film[10] - film[0]).max() > .5,
   (len(film), p.lbl.text()))
p.done(0)

# --- a part that can't, and one whose cloth fails ---
bad = cloth_sim.Sim.step
cloth_sim.Sim.step = lambda self, *a: (_ for _ in ()).throw(ValueError("no"))
pump(.4)
cloth_sim.Sim.step = bad
ok("a cloth that fails is stiff, and it is said", pn.lbl_swing.isVisibleTo(pn) and "stiff in this view" in pn.lbl_swing.text() and not errors, pn.lbl_swing.text())
pv.still()
sel, old = pn.part["sel"], pn.part["id"]
st.put({**st.edit("model", look.hero["model"]), "parts": [*parts(), {"id": "p_tiny", "name": "Tiny", "sel": sel, "model": {"file": modkit.keep_import(ALONE), "add": True, "size": [.02, .02, .02]}, "swing": {"loose": .35, "held": "top"}}]})
look._cloths.clear()
pv._geo_key = ""
pv.refresh()
idle(w)
pn.open("p_tiny")
c = pv.cloths()
ok("one that can't swing says why", pn.lbl_swing.text().startswith('"Tiny" can\'t swing.') and pn.lbl_swing.isVisibleTo(pn) and not errors, pn.lbl_swing.text())
ok("and doesn't hold up the others", c and [x.made.id for x in c.cloths] == [old] and set(c.said) == {"p_tiny"})
pn.chk_swing.click()
idle(w)
ok("off again", "swing" not in next(x for x in parts() if x["id"] == "p_tiny") and not pn.more_swing.isVisibleTo(pn) and not pn.lbl_swing.isVisibleTo(pn))
pn.open(old)
pn._no_model()
idle(w)
ok("without the model it is gone", not any(x["id"] == old for x in parts()) and not pn.box_swing.isVisibleTo(pn))
st.undo()
idle(w)

# --- what is said elsewhere ---
e = st.edit("model", look.hero["model"])
text = publish.draft(st.project, {look.hero["id"]: HERO})
ok("the text for the page", f"{HERO} with cloth that swings" in text, text)
own = {"type": "model", "path": look.hero["model"], "parts": [{"id": "x", "sel": {"own:a|b": "x"}, "swing": dict(part_base.SWING)}]}
ok("copying a look says it stays behind", copy_look.found({"edits": [own]}, look.hero, [])["own"] == 1)
ok("own pieces keep it", part_base.tidy(own["parts"][0])["swing"] == part_base.SWING and part_base.summary(own["parts"][0]) == "swings")

# --- a piece of the user's own body ---
st.start(modkit.new_project("Own"), None)
idle(w)
OWN = T / "figure.glb"
ring = lambda f: (5, 6, 76 * f)  # noqa: E731
OWN.write_bytes(source1.glb([piece("body", *tube(30, 24, ring, True), (.6, .5, .4)), piece("outside", *tube(24, 60, size(0), False), (.75, .08, .08)),
                             piece("inside", *tube(24, 60, size(.35), True), (.1, .15, .75))], {"name": "figure"}))
mo.import_model(str(OWN))
idle(w)
P = pn.pieces
keys = [k for k in P.own if "|outside" in k or "|inside" in k]
pn.at = (keys[0], 0)
pn._take({k: np.ones(len(P.regions[k].tri), bool) for k in keys})
idle(w)
ok("offered for a piece of the own body", len(keys) == 2 and pn.box_swing.isVisibleTo(pn) and not pn.chk_swing.isChecked(), keys)
pn.chk_swing.click()
idle(w)
c = pv.cloths()
ok("it is not gone, and swings", c and len(c.cloths) == 1 and not c.said and sum(p.key in keys for p in pv.edited.primitives) == 2, c and c.said)
e = st.edit("model", look.hero["model"])
plan = part_edit.Plan(P, e["parts"], {*(e.get("hide") or []), *(e.get("replace") or [])})
src = ms.load_source(modkit.source_path(e["file"]), w.game.blender)
prims = part_edit.dressed(plan, ms.fit(src, A, e, e["replace"])[1], None, part_edit.own_space(P.kind, e))
built, = cloth_build.swing_parts(prims, plan.standing(), A.skeleton.bones)
here_ = c.cloths[0].made
print("   mesh", len(here_.proxy.v), "size", np.ptp(here_.proxy.v, axis=0).round(1), "part", np.ptp(np.concatenate([p.v_rest for p in pv.edited.primitives if p.key in keys]), axis=0).round(1), "held", int(here_.proxy.hold.sum()))
ok("the same cloth as in the build", len(built.proxy.v) == len(here_.proxy.v) and np.abs(built.proxy.v - here_.proxy.v).max() < .02 and np.array_equal(built.joints, here_.joints),
   (len(built.proxy.v), len(here_.proxy.v)))
pn.add_model(str(SKIRT), True)
idle(w)
ok("a model added to it is a part of its own", len(parts()) == 2 and parts()[0].get("swing") and not parts()[0].get("model") and parts()[1].get("model") and not parts()[1].get("swing"))
st.undo()
idle(w)
pn.open(parts()[0]["id"])
pn._reset()
idle(w)
ok("undo all changes takes it off", not parts() and not pv.cloths())
ok("no errors", not errors, errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed")
sys.stdout.flush()
os._exit(1 if n_ok[1] else 0)
