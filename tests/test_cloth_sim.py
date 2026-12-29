"""The cloth in the preview: lengths, collision, rest, jumps, speed, the visible points on it, and a skirt on two heroes in their run. Needs no window"""
import time
from where import *
import numpy as np
from PIL import Image, ImageDraw
import cloth_sim as cs
n_ok = [0, 0]


def ok(name, c, extra=""):
    n_ok[0 if c else 1] += 1
    print("PASS" if c else "FAIL", name, extra, flush=True)


def ring(rows, around, size):
    """A skirt: `size(f)` = (middle, half width in x, half width in y, height) at the part f of its length, 0 to 1."""
    u, v = np.linspace(0, 2 * np.pi, around, endpoint=False), []
    for i in range(rows):
        m, a, b, z = size(i / (rows - 1))
        v.append(np.c_[m[0] + a * np.cos(u), m[1] + b * np.sin(u), np.full(around, z)])
    i, j = (x.ravel() for x in np.meshgrid(np.arange(rows - 1), np.arange(around), indexing="ij"))
    n = (j + 1) % around
    return np.concatenate(v), np.c_[i * around + j, (i + 1) * around + j, (i + 1) * around + n, i * around + n]


def turned(a, axis):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]] if axis == "y" else [[c, -s, 0], [s, c, 0], [0, 0, 1]])


V, F = ring(10, 25, lambda f: ((0, 0), (11 + 7 * f) * .85, 11 + 7 * f, 52 - 26 * f))
HOLD = (np.arange(len(V)) < 25).astype(float)
SHAPES = [dict(bone=i, a=(0, 0, 0), b=(0, 0, -18), ra=5.0, rb=4.0) for i in (1, 2)] + [dict(bone=0, a=(0, -3, 0), b=(0, 3, 0), ra=6.5, rb=6.5)]


def walker(t, far=.6, hz=1.2):
    """(where the body carries the skirt, bones) of hips and two swinging legs"""
    B, w, up = np.tile(np.eye(4), (3, 1, 1)), 2 * np.pi * hz, 1.2 * np.sin(4 * np.pi * hz * t)
    B[0, 2, 3] = 50 + up
    for i, s in ((1, 1), (2, -1)):
        B[i, :3, :3], B[i, :3, 3] = turned(far * s * np.sin(w * t), "y"), (0, 5 * s, 48 + up)
    return V + [0, 0, up], B


def sim(goal=.25, **k):
    return cs.Sim(V, F, HOLD, goal, .6, SHAPES, rest_bones=walker(0)[1], **k)


def play(S, dt, seconds=5.0):
    """(worst stretch, deepest free point, time of each step) while walking"""
    st, deep, ms = [], [], []
    for i in range(round(seconds / dt)):
        a = walker(i * dt)
        t = time.perf_counter()
        x = S.step(*a, dt)
        ms.append((time.perf_counter() - t) * 1000)
        st.append(S.stretch())
        deep.append(S.inside()[S.free].max())
        if not np.isfinite(x).all():
            return [9], [9], ms
    return st, deep, ms


# --- made shapes ---
for dt in (1 / 60, 1 / 30, 1 / 20):
    S = sim()
    st, deep, ms = play(S, dt)
    ok(f"walking, {round(1 / dt)} steps a second: the cloth keeps its length", np.percentile(st, 95) < .08 and max(st) < .12, (round(np.percentile(st, 95), 3), round(max(st), 3)))
    ok("  and stays out of the legs", max(deep) < .2, round(max(deep), 3))
    if dt == 1 / 60:
        ok("  in less than 3 ms a step (250 points)", np.percentile(ms, 25) < 3, (round(np.percentile(ms, 25), 2), round(float(np.median(ms)), 2)))
        a = walker(5.0)
        moved = np.linalg.norm(S.step(*a, dt)[-25:] - a[0][-25:], axis=1).max()
        ok("  the hem swings, the waist does not", moved > 1 and np.allclose(S.x[:25], a[0][:25]), round(float(moved), 1))
for goal in (0, .25, .6):
    S = sim(goal)
    play(S, 1 / 30, 1)
    a = walker(1.0)
    for _ in range(150):
        x = S.step(*a, 1 / 30)
    y = S.step(*a, 1 / 30)
    ok(f"goal {goal}: a pose that stands still comes to rest", np.abs(y - x).max() < .02 and S.stretch() < .08, float(np.abs(y - x).max()))
pull = [np.abs(cs.Sim(V, F, HOLD, g, .1, []).settle(V, np.eye(4)[None], 4) - V).max() for g in (.2, .35, .8)]
ok("the stronger the goal, the nearer to the animation", pull[0] > pull[1] > pull[2] and pull[2] < .3, np.round(pull, 2))
S = cs.Sim(V, F, 0, 1.0, .6, SHAPES)
S.step(V, walker(0)[1], 1 / 60)
ok("goal 1 stays exactly where the animation has it", np.allclose(S.step(V + 1.5, walker(0)[1], 1 / 60), V + 1.5))
S, a = sim(), walker(0)
S.step(*a, 1 / 60)
start = S.step(*a, 1 / 60)
far = a[1].copy()
far[:, 0, 3] += 300
there = S.step(a[0] + [300, 0, 0], far, 1 / 60)
ok("a jump starts again there", np.abs(there - [300, 0, 0] - start).max() < 4 and S.inside()[S.free].max() < .2 and np.abs(S.vel).max() < 1e-9, float(np.abs(there - [300, 0, 0] - start).max()))
rng, S, bad = np.random.default_rng(1), sim(), []
for _ in range(150):  # dragging the slider about, pauses, no time at all
    x = S.step(*walker(rng.uniform(0, 5), far=1.2), rng.choice([0, 1 / 240, 1 / 60, 1 / 20, .5, 30]))
    bad.append(not np.isfinite(x).all() or S.inside()[S.free].max() > .2 or np.linalg.norm(x - S._at, axis=1).max() > 60)
ok("jumping about in time: never lost, never inside", not any(bad), sum(bad))
x = S.step(np.full_like(V, np.nan), walker(0)[1], 1 / 60)
ok("bad numbers are passed over", np.isfinite(x).all() and np.isfinite(S.step(*walker(0), 1 / 60)).all())
tri = np.concatenate([F[:, :3], F[:, [0, 2, 3]]])
for name, f in (("triangles", tri), ("triangles with -1", np.c_[tri, np.full(len(tri), -1)])):
    S = cs.Sim(V, f, HOLD, .25, .6, SHAPES, rest_bones=walker(0)[1])
    st, deep, _ms = play(S, 1 / 30, 2)
    ok(f"made of {name}", np.percentile(st, 95) < .1 and max(deep) < .2, (round(max(st), 3), round(max(deep), 3)))
ok("no points, no faces", len(cs.Sim(np.zeros((0, 3)), np.zeros((0, 4), int), [], [], [], SHAPES).step(np.zeros((0, 3)), walker(0)[1], .1)) == 0
   and np.isfinite(cs.Sim(V, np.zeros((0, 4), int), HOLD, .25, .6, SHAPES).step(*walker(0), .1)).all())

# --- shapes ---
ends, size = np.array([[[0, 0, 0], [10, 0, 0]], [[0, 0, 5], [0, 8, 9]]], float), np.array([[4, 1], [1, 3.5]])
q = rng.uniform(-8, 16, (400, 3))
t = np.linspace(0, 1, 4001)
want = np.stack([(ra + (rb - ra) * t - np.linalg.norm(q[:, None] - (a + (b - a) * t[:, None]), axis=2)).max(axis=1) for (a, b), (ra, rb) in zip(ends, size)], 1)
ok("how deep a point is in a capsule with two thicknesses", np.abs(cs.Sim._depth(q, np.zeros(400), ends, cs.Sim._measure(ends, size))[0] - want).max() < 1e-3)
text = '''x = [ { _class = "ClothShapeCapsule" name = "a"
parent_bone = "Leg_L"
inverted_collision = false
radius0 = 1.5
radius1 = 2
point0 = [ 1.0, -2.0, 3e-1 ]
point1 = [ 4.0, 5.0, 6.0 ]
}, { _class = "ClothShapeSphere"
parent_bone = "pelvis"
radius = 5.52
center = [ -1.0, 0.5, 0.25 ]
}, { _class = "ClothShapeBox"
parent_bone = "pelvis"
origin = [ 1.0, 0.0, 0.0 ]
angles = [ 0.0, 90.0, 0.0 ]
dimensions = [ 20.0, 2.0, 6.0 ]
}, { _class = "ClothShapeSphere"
parent_bone = "nobody"
radius = 5.0
center = [ 0.0, 0.0, 0.0 ]
} ]'''
sh = cs.shapes_of(text, ["pelvis", "leg_L"])
ok("shapes are read from the model's text", [s["bone"] for s in sh] == [1, 0, 0, 0, 0] and sh[0]["a"] == (1, -2, .3) and (sh[0]["ra"], sh[0]["rb"]) == (1.5, 2) and sh[1]["a"] == sh[1]["b"] == (-1, .5, .25), len(sh))
box = np.array([[s["a"], s["b"]] for s in sh[2:]])
ok("a box becomes capsules along its long side", np.allclose(np.ptp(box[..., 1], axis=1), 18) and np.allclose(box[..., 0], 1) and np.allclose(sorted(box[:, 0, 2]), [-2, 0, 2]), box.round(1).tolist())

# --- the visible points ---
fine = np.repeat(V[F].mean(axis=1), 134, axis=0)[:30000] + rng.normal(0, 1.2, (len(F) * 134, 3))[:30000]
normal = fine / np.linalg.norm(fine, axis=1)[:, None]
t = time.time()
b = cs.follow(V, F, fine, 1.0, normal)
print("info follow for", len(fine), "points takes", round(time.time() - t, 2), "s")
ok("at rest the visible part is unchanged", np.abs(b.apply(V, fine, normal)[0] - fine).max() < 1e-3 and np.abs(b.apply(V, fine, normal)[1] - normal).max() < 1e-3)
R = turned(.7, "y") @ turned(1.1, "z")
got, gn = b.apply(V @ R.T + [5, 6, 7], fine, normal)
ok("turned as a whole it turns along, the normals too", np.abs(got - fine @ R.T - [5, 6, 7]).max() < 1e-3 and np.abs(gn - normal @ R.T).max() < 1e-3)
S = sim()
play(S, 1 / 30, 1.3)
got = b.apply(S.x, fine)
gap = np.sort(np.linalg.norm(got[:3000, None] - S.x[None], axis=2).min(axis=1) - np.linalg.norm(fine[:3000, None] - V[None], axis=2).min(axis=1))
ok("while it swings it stays on the cloth", np.abs(gap).max() < 2.5, round(float(np.abs(gap).max()), 2))
half = np.where(np.arange(len(fine)) % 3 == 0, 0, np.where(np.arange(len(fine)) % 3 == 1, .5, 1))
mix = cs.follow(V, F, fine, half).apply(S.x, fine)
ok("mixed by how much each point swings", np.array_equal(mix[::3], fine[::3].astype(np.float32)) and np.abs(mix[2::3] - got[2::3]).max() < 1e-4 and np.abs(mix[1::3] - (got[1::3] + fine[1::3]) / 2).max() < 1e-4)
f32, ms = fine.astype(np.float32), []
for _ in range(40):
    t = time.perf_counter()
    b.apply(S.x, f32, f32)
    ms.append((time.perf_counter() - t) * 1000)
ok("30 000 points with normals in less than 6 ms", np.percentile(ms, 25) < 6, round(float(np.median(ms)), 2))

# --- two heroes ---
from app import mod_core as core  # noqa: E402
from app.mod_preview import Look  # noqa: E402


def drawn(meshes, yaw, mid, scale=5.2, size=(300, 360)):
    f, r = np.array([np.cos(yaw), np.sin(yaw), 0]), np.array([-np.sin(yaw), np.cos(yaw), 0])
    pts, deep, col = [], [], []
    for v, tr, c in meshes:
        p = v[tr]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]
        pts.append(np.stack([size[0] / 2 + (p - mid) @ r * scale, size[1] / 2 - (p - mid)[..., 2] * scale], -1))
        deep.append((p @ f).mean(axis=1))
        col.append(np.clip(np.array(c) * (.35 + .65 * np.abs(n @ (f * .8 + r * .3 + [0, 0, .5])))[:, None], 0, 255).astype(int))
    pts, deep, col = map(np.concatenate, (pts, deep, col))
    im = Image.new("RGB", size, (225, 228, 232))
    d = ImageDraw.Draw(im)
    for k in np.argsort(deep):
        d.polygon([tuple(x) for x in pts[k]], fill=tuple(col[k]))
    return im


g = core.SafeGame()
for hero, clip, own in (("Haze", "weapon_run_n", False), ("Yamato", "weapon_run_n", True)):
    h = g.hero(hero)
    look = Look(g, h)
    a, at = look.asset, look.asset.skeleton.by_name
    names = [b.name for b in a.skeleton.bones]
    text = next(g.decompile(h["model"]).rglob("*.vmdl")).read_text(encoding="utf-8", errors="replace")
    shapes = [s for s in cs.shapes_of(text, names) if names[s["bone"]].startswith(("leg", "pelvis"))]
    legs = cs.leg_shapes(a)
    ok(f"{hero}: capsules measured on the skin", len(legs) == 5 and all(2 < s["ra"] < 11 and 1 < s["rb"] < 11 for s in legs), [round(s["ra"], 1) for s in legs])
    ok(f"{hero}: her own leg shapes are {'found' if own else 'missing, as expected'}", bool(shapes) == own, len(shapes))
    shapes = (shapes or []) + (legs if not own else [s for s in legs if names[s["bone"]] == "pelvis"])
    rest = a.skeleton.rest_w_mat
    hip = (rest[at["leg_upper_L"], :3, 3] + rest[at["leg_upper_R"], :3, 3]) / 2
    v, f = ring(10, 25, lambda k: ((hip[0], 0), 9.5 + 6 * k + min(k, .25) * 8, 10.5 + 6 * k + min(k, .25) * 8, hip[2] + 6 - 22 * k))
    S = cs.Sim(v, f, HOLD, .25, .7, shapes, rest_bones=rest)
    m = look.motion(next(c for c in g.clips(h) if c.endswith(f"/{clip}.vnmclip_c")), None)
    joints, weights = np.full((len(v), 1), at["pelvis"]), np.ones((len(v), 1))
    st, deep, ms, row, dt, tris = [], [], [], [], 1 / 30, np.concatenate([f[:, :3], f[:, [0, 2, 3]]])
    show = {round((1 + k / 6) * m.round / m.fps / dt) for k in range(6)}
    for i in range(120):
        B = m.pose(a, i * dt * m.fps % m.round)
        to = cs.carried(v, joints, weights, B @ a.skeleton.inv_rest_w_mat)
        t = time.perf_counter()
        x = S.step(to, B, dt)
        ms.append((time.perf_counter() - t) * 1000)
        long = np.linalg.norm(x[S.edges[:, 0]] - x[S.edges[:, 1]], axis=1) / np.linalg.norm(v[S.edges[:, 0]] - v[S.edges[:, 1]], axis=1) - 1
        st.append(long)
        deep.append(S.inside()[S.free].max())
        if i in show:
            buf = [None] * len(a.primitives)
            a.skin_into(B, buf)
            mesh = [(buf[k][0], p.indices.reshape(-1, 3), (205, 180, 165)) for k, p in enumerate(a.primitives) if p.shown and not p.is_default_prop]
            row.append([drawn(mesh + [(y, tris, c)], yaw, B[at["pelvis"], :3, 3] - [0, 0, 12]) for y, yaw, c in ((x, .35, (200, 60, 70)), (x, 1.75, (200, 60, 70)), (to, .35, (90, 150, 90)))])
    strip = Image.new("RGB", (300 * len(row), 1080))
    for i, ims in enumerate(row):
        for j, im in enumerate(ims):
            strip.paste(im, (300 * i, 360 * j))
    strip.save(S_ := str(Path(HAT).with_name(f"skirt_{hero}.png")))
    st = np.array(st)
    print("info", hero, "ms a step", round(float(np.median(ms)), 1), "worst edge, median of all pictures", round(float(np.median(st.max(axis=1))), 3), "picture", S_)
    ok(f"{hero}: {clip}, the skirt keeps its length", np.percentile(st, 97) < .08 and np.median(st.max(axis=1)) < .15, (round(float(np.percentile(st, 97)), 3), round(float(st.max()), 2)))
    ok(f"{hero}: and stays out of the legs", max(deep) < .2, round(max(deep), 3))
print(f"{n_ok[0]} passed, {n_ok[1]} failed")
sys.stdout.flush()
os._exit(1 if n_ok[1] else 0)
