"""The proxy maker (tools/cloth.py): made pieces of clothing, dirty meshes, and the clothes of the game beside the game's own proxies."""
import time

import where
import numpy as np

import cloth

n = [0, 0]


def ok(name, cond, extra=""):
    n[not cond] += 1
    print("PASS" if cond else "FAIL", name, extra, flush=True)


# --- Shapes: each gives (points, triangles) -----------------------------------------------------

def sheet(place, nu, nv, ring=False):
    """A net of `place(u, v)`, u and v from 0 to 1. A ring keeps two rows of points at its seam, as a texture seam does."""
    u, w = np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1), indexing="ij")
    v = np.stack(place(u.ravel(), w.ravel()), 1)
    i, j = (x.ravel() for x in np.meshgrid(np.arange(nu), np.arange(nv), indexing="ij"))
    a, b, c, d = i * (nv + 1) + j, (i + 1) * (nv + 1) + j, (i + 1) * (nv + 1) + j + 1, i * (nv + 1) + j + 1
    return v, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])


def join(*parts):
    at, vs, ts = 0, [], []
    for v, t in parts:
        vs.append(v)
        ts.append(t + at)
        at += len(v)
    return np.concatenate(vs), np.concatenate(ts)


def skirt(nu=48, nv=16, thick=0.3, waves=0.0, deep=0.0, tilt=0.0):
    def layer(less):
        def place(u, w):
            a = u * 2 * np.pi
            r = 6 + 8 * w - less + deep * w * np.sin(waves * a)
            return r * np.cos(a), r * np.sin(a), 40 - 24 * w + tilt * (1 - w) * np.cos(a)
        return place
    (v, t), (vi, ti) = sheet(layer(0), nu, nv), sheet(layer(thick), nu, nv)
    out = [(v, t), (vi, ti[:, ::-1])]
    for w in (0.0, 1.0):
        out.append(sheet(lambda u, k, w=w: tuple(layer(0)(u, w * np.ones_like(k))[x] * (1 - k) + layer(thick)(u, w * np.ones_like(k))[x] * k for x in range(3)), nu, 1))
    return join(*out)


def cape(thick=0.25, nu=30, nv=40):
    def layer(less):
        def place(u, w):
            a = (u - 0.5) * (2.2 + 0.6 * w)
            r = 8 + 6 * w - less
            return -r * np.cos(a), (r + 2) * np.sin(a), 60 - 48 * w
        return place
    (v, t), (vi, ti) = sheet(layer(0), nu, nv), sheet(layer(thick), nu, nv)
    return join((v, t), (vi, ti[:, ::-1]))


def tube(path, radius, nu=8, nv=20):
    def place(u, w):
        p = path(w)
        a = u * 2 * np.pi
        return p[0] + radius * np.cos(a), p[1] + radius * np.sin(a), p[2]
    return sheet(place, nu, nv)


def ball(r, at, count=400):
    k = np.arange(count) + 0.5
    z, a = 1 - 2 * k / count, k * 2.399963
    s = np.sqrt(1 - z * z)
    return np.stack([s * np.cos(a), s * np.sin(a), z], 1) * r + at


def body():
    """Points of a simple figure: legs, trunk, head."""
    up = np.linspace(0, 1, 40)
    a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    ring = lambda x, y, z, r: np.array([(x + r * np.cos(k), y + r * np.sin(k), h) for h in z for k in a])  # noqa: E731
    return np.concatenate([ring(0, 4, up * 36, 2.5), ring(0, -4, up * 36, 2.5), ring(0, 0, 36 + up * 24, 5), ball(4.5, (0, 0, 66))])


# --- What every proxy must be -------------------------------------------------------------------

def sound(p, most=250, least=1):
    """What is wrong with a proxy as a mesh, or nothing."""
    t = p.triangles()
    edge, count, _b, side = cloth._edges(t, len(p.v))
    bad = []
    if not least <= len(p.v) <= most:
        bad.append(f"{len(p.v)} points")
    if count.max() > 2:
        bad.append("an edge with more than two faces")
    if len(np.unique(side, axis=0)) != len(side):
        bad.append("faces turned against each other")
    if len(np.unique(t)) != len(p.v):
        bad.append("lone points")
    long = np.linalg.norm(p.v[edge[:, 0]] - p.v[edge[:, 1]], axis=1)
    if cloth._area(p.v, t).min() < 1e-3 * np.median(long) ** 2 or long.min() < 0.1 * np.median(long):
        bad.append("faces without area")
    if long.max() > 4.5 * np.median(long):
        bad.append(f"uneven: {long.max() / np.median(long):.1f}")
    if cloth._tunnels(p.v, t):
        bad.append("tunnels")
    if p.faces.shape[1] != 4 or not np.isfinite(p.v).all() or not np.isfinite(p.depth).all():
        bad.append("the shape of the lists")
    if not (0 <= p.hold.min() and p.hold.max() == 1 and p.depth.min() == 0 and abs(p.depth.max() - 1) < 1e-9):
        bad.append("the range of hold or depth")
    if any(not p.hold[p.part == k].any() for k in range(p.part.max() + 1)):
        bad.append("a piece that nothing holds")
    return bad


def off(p, q):
    """How far points are from the proxy."""
    t = p.triangles()
    f, w = cloth._nearest(q, p.v, t)
    return np.linalg.norm((p.v[t[f]] * w[..., None]).sum(1) - q, axis=1)


def loops(p):
    return len(cloth._loops(p.triangles(), len(p.v)))


def say(p):
    return f"{len(p.v)} points, {len(p.faces)} faces, {p.part.max() + 1} pieces"


def refused(v, t, **how):
    try:
        cloth.make(v, t, **how)
    except ValueError as e:
        return str(e)
    return ""


def shapes():
    man = body()
    v, t = skirt()
    t0 = time.time()
    p = cloth.make(v, t)
    ok("skirt with an inner side: a clean mesh", not sound(p, least=40), (sound(p), say(p), round(time.time() - t0, 2)))
    ok("skirt: one closed ring, waist and hem", p.part.max() == 0 and loops(p) == 2, (p.part.max() + 1, loops(p)))
    r = np.hypot(p.v[:, 0], p.v[:, 1])
    ok("skirt: only the outer layer", abs(r - (6 + 8 * (40 - p.v[:, 2]) / 24)).max() < 0.6, abs(r - (6 + 8 * (40 - p.v[:, 2]) / 24)).max())
    ok("skirt: looks away from the body", ((p.n[:, :2] * p.v[:, :2]).sum(1) > 0).all())
    ok("skirt: reaches waist and hem", p.v[:, 2].max() > 39 and p.v[:, 2].min() < 17, (p.v[:, 2].min(), p.v[:, 2].max()))
    ok("skirt: held above, free below", p.v[p.hold == 1, 2].min() > 35 and (p.hold[p.v[:, 2] > 39] == 1).all() and p.depth[p.v[:, 2] < 18].min() > 0.75)
    h = cloth.hold_of(p, v)
    half = len(v) // 2
    top, low = v[:, 2] > 39.9, v[:, 2] < 34
    ok("skirt: visible points at the waist are held, the lower ones free", h[top].max() < 0.02 and h[low].min() > 0.98, (h[top].max(), h[low].min()))
    a, b = h[:49 * 17], h[49 * 17:2 * 49 * 17]
    ok("skirt: both sides get the same", abs(a - b).max() < 0.25 and half > 0, abs(a - b).max())
    again = cloth.make(v, t)
    ok("the same clothing gives the same proxy", np.array_equal(again.v, p.v) and np.array_equal(again.faces, p.faces))
    p = cloth.make(*skirt(tilt=2.5))
    ok("a waist lower on one side is held all around", all((p.hold[r] == 1).all() for r in cloth._loops(p.triangles(), len(p.v)) if p.v[r, 2].mean() > 30) and not sound(p), sound(p))
    for name, how in (("soft waves", dict(waves=8, deep=1.2)), ("narrow pleats", dict(waves=24, deep=0.8, nu=192))):
        v, t = skirt(**how)
        p = cloth.make(v, t)
        ok(f"{name}: one layer, one ring", not sound(p) and p.part.max() == 0 and loops(p) == 2, (sound(p), say(p), loops(p)))
        ok(f"{name}: close to the clothing", np.percentile(off(p, v), 95) < 1.6, np.percentile(off(p, v), 95))

    v, t = cape()
    for kind, how in (("top", {}), ("body", {"body": man, "held": "body"})):
        p = cloth.make(v, t, **how)
        ok(f"cape held at the {kind}: a clean open sheet", not sound(p, least=40) and p.part.max() == 0 and loops(p) == 1, (sound(p), say(p), loops(p)))
        ok(f"cape held at the {kind}: looks away from the back", (p.n[:, 0] < 0.6).all() and p.n[abs(p.v[:, 1]) < 4, 0].max() < -0.5, p.n[:, 0].max())
        ends = v[[0, 40, 30 * 41, 30 * 41 + 40]]
        ok(f"cape held at the {kind}: reaches its four corners", off(p, ends).max() < 1.5, off(p, ends).round(2))
        ok(f"cape held at the {kind}: held at the shoulders", p.v[p.hold == 1, 2].min() > 50 and p.depth[p.v[:, 2] < 14].min() > 0.8, p.v[p.hold == 1, 2].min())
    flat, ft = sheet(lambda u, w: (0 * u - 7, 20 * u - 10, 60 - 40 * w), 10, 20)
    p = cloth.make(flat, ft)
    ok("a flat cape", not sound(p) and p.n[:, 0].max() < -0.95, (sound(p), p.n[:, 0].max()))
    p = cloth.make(flat, ft[:, ::-1])
    ok("a cape that is inside out looks away from the body too", not sound(p) and p.n[:, 0].max() < -0.95, p.n[:, 0].max())

    tails = join(*(sheet(lambda u, w, s=s: (-7 - 2 * w, s * (0.9 + 5 * u + w), 36 - 22 * w), 8, 24) for s in (-1, 1)))
    p = cloth.make(*tails, body=man, held="body")
    ok("coat tails: two pieces, each held above", not sound(p) and p.part.max() == 1 and all(p.v[(p.part == k) & (p.hold == 1), 2].min() > 30 for k in (0, 1)), (sound(p), say(p)))
    scarf, st = sheet(lambda u, w: (6 + np.sin(6 * w), 3 * u - 1.5 + 2 * w, 58 - 30 * w), 4, 40)
    p = cloth.make(scarf, st)
    ok("scarf: a narrow strip", not sound(p) and loops(p) == 1 and off(p, scarf).max() < 1.5, (sound(p), say(p), off(p, scarf).max()))
    tail = tube(lambda w: (-5 - 6 * np.sin(1.5 * w), 0 * w, 70 - 26 * w), 1.4, 12, 30)
    p = cloth.make(*tail, body=man, held="body")
    root = p.v[p.hold == 1]
    ok("ponytail: held at the head, free at the end", not sound(p) and root[:, 2].min() > 62 and p.depth[p.v[:, 2] < 46].min() > 0.8, (sound(p), say(p), root[:, 2].min()))
    rng = np.random.default_rng(3)
    locks = [tube(lambda w, a=a: ((4.8 + 2 * w) * np.cos(a), (4.8 + 2 * w) * np.sin(a), 68 - k * w), 0.5) for a, k in zip(np.linspace(1.4, 4.9, 26), rng.uniform(14, 22, 26))]
    v, t = join(*locks)
    p = cloth.make(v, t, body=man, held="body")
    ok("loose hair of 26 locks", not sound(p, 500), (sound(p, 500), say(p)))
    ok("loose hair: the net covers it", np.percentile(off(p, v), 95) < 2, np.percentile(off(p, v), 95))
    p = cloth.make(*skirt(), points=60)
    ok("fewer points when asked for", not sound(p, 60, 40), (sound(p, 60, 40), say(p)))
    p = cloth.make(*skirt(), points=9000)
    ok("never more than 500", not sound(p, 500), (sound(p, 500), say(p)))


def dirty():
    rng = np.random.default_rng(1)
    v, t = skirt()
    loose = v[t].reshape(-1, 3) + rng.normal(0, 0.004, (3 * len(t), 3))  # no triangle shares a point with another
    lt = np.arange(len(loose)).reshape(-1, 3)
    bad = np.concatenate([lt, lt[::3], lt[::5, ::-1], np.repeat(lt[:9, :1], 3, 1), [[0, 1, 10 ** 7], [-1, 2, 3]]])
    p = cloth.make(loose, bad)
    ok("loose, doubled, turned and empty triangles", not sound(p) and p.part.max() == 0 and loops(p) == 2, (sound(p), say(p), loops(p)))
    mixed = np.where(rng.random(len(t))[:, None] < 0.5, t, t[:, ::-1])
    p = cloth.make(v, mixed)
    ok("half of the faces turned over: still looks outwards", not sound(p) and ((p.n[:, :2] * p.v[:, :2]).sum(1) > 0).all(), sound(p))
    w = np.concatenate([v, [[np.nan] * 3, [1e9, 0, 0]]])
    ok("points that are no numbers or far away and unused", not sound(cloth.make(w, np.concatenate([t, [[0, 1, len(v)]]]))))
    crashed = []
    for seed in range(12):  # whatever it is: a sound proxy or a sentence
        rng = np.random.default_rng(seed)
        q = rng.normal(0, 8, (60, 3)) + [0, 0, 40]
        try:
            p = cloth.make(q, rng.integers(0, 60, (rng.integers(1, 80), 3)))
            crashed += [x for x in sound(p, 500) if "face" in x or "point" in x or "range" in x]
        except ValueError as e:
            crashed += [] if str(e).endswith(".") else [str(e)]
    ok("a heap of random triangles never breaks it", not crashed, crashed)
    say_ = [refused(np.zeros((0, 3)), np.zeros((0, 3), int)), refused(np.zeros((9, 3)), np.arange(9).reshape(3, 3)), refused(v * 0.001, t), refused(v, t, held="body")]
    ok("what cannot be used is refused in a sentence", all(s.endswith(".") and len(s) > 30 for s in say_), say_)
    v, t = skirt(nu=300, nv=48)
    cloth.make(*skirt())
    t0 = time.process_time(), time.time()
    p = cloth.make(v, t)
    mid = time.time()
    cloth.hold_of(p, v)
    ok(f"{len(t)} triangles in a short time", mid - t0[1] < 4 and time.time() - mid < 2 and not sound(p), (round(mid - t0[1], 2), round(time.time() - mid, 2)))  # 2 s on an idle computer


def game():
    import dmx_mesh
    import modkit
    from model_fit import hero_asset
    g = modkit.Game()
    for name, rings in (("Lady Geist", 1), ("Yamato", 2), ("Warden", 2), ("Paige", 0)):
        h = g.hero(name)
        a = hero_asset(g, h["model"])
        moves = np.array([b.name.startswith("$") for b in a.skeleton.bones])
        vs, ts, rest, at = [], [], [], 0
        for q in a.primitives:
            if not q.shown:
                continue
            f, pos = np.asarray(q.indices).reshape(-1, 3).astype(int), q.v_rest.astype(float)
            if moves.any():
                mine = ((q.joint_weights * moves[q.joint_indices]).sum(1) > 0.02)[f].all(1)
            else:
                mine = paige_skirt(q, pos, f)
            vs.append(pos)
            ts.append(f[mine] + at)
            rest.append(pos[np.unique(f[~mine])])
            at += len(pos)
        v, t, man = np.concatenate(vs), np.concatenate(ts), np.concatenate(rest)
        used, back = np.unique(t, return_inverse=True)
        v, t = v[used], back.reshape(-1, 3)
        for held in ("top", "body"):
            t0 = time.time()
            p = cloth.make(v, t, man, held)
            ok(f"{name}, held at the {held}: a clean mesh", not sound(p, least=40) and (not rings or loops(p) == rings), (sound(p), say(p), loops(p), f"{len(t)} triangles", round(time.time() - t0, 2)))
            d = off(p, v)
            ok(f"{name}, held at the {held}: close to the clothing", np.median(d) < 0.8 and np.percentile(d, 95) < 2.5, np.percentile(d, [50, 95, 100]).round(2))
            z = p.v[p.hold == 1, 2]
            ok(f"{name}, held at the {held}: held above", z.mean() > np.percentile(p.v[:, 2], 75), (z.mean().round(1), np.percentile(p.v[:, 2], 75).round(1)))
        for f in g.decompile(h["model"]).rglob("*cloth_proxy.dmx"):
            for e in dmx_mesh.read(f)[0]["skeleton"]["children"]:
                if e.kind == "DmeDag" and e.attrs.get("shape", (0, None))[1] is not None:
                    own = np.array(e["shape"]["currentState"]["position$0"], float)
                    low = own[own[:, 2] < p.v[:, 2].max() - 3]  # the game's proxies go on under the bodice
                    ok(f"{name}: the game's own proxy lies along ours", np.percentile(off(p, low), 90) < 3, (len(own), np.percentile(off(p, low), [50, 90]).round(2)))


def paige_skirt(q, pos, f):
    """Paige has no moving cloth. Her skirt: the piece of the lower body that is wide and ends above the knees."""
    if "lower" not in q.material_name:
        return np.zeros(len(f), bool)
    _u, same = np.unique(np.round(pos * 200).astype(int), axis=0, return_inverse=True)
    same = same.reshape(-1)
    lab = cloth._groups(same.max() + 1, *same[f].T)[same[f[:, 0]]]
    out = np.zeros(len(f), bool)
    for k in np.unique(lab):
        c = pos[f[lab == k]].reshape(-1, 3)
        out[lab == k] = np.ptp(c[:, 1]) > 25 and c[:, 2].min() > 30
    return out


def holding():
    """Where a piece is held when it isn't sewn on, and what lies flat."""
    a, f = (x.ravel() for x in np.meshgrid(np.linspace(0, 2 * np.pi, 48, endpoint=False), np.linspace(0, 1, 14)))
    i, j = (x.ravel() for x in np.meshgrid(np.arange(13), np.arange(48), indexing="ij"))
    t = np.concatenate([np.c_[i * 48 + j, i * 48 + 48 + j, i * 48 + 48 + (j + 1) % 48], np.c_[i * 48 + j, i * 48 + 48 + (j + 1) % 48, i * 48 + (j + 1) % 48]])
    v = np.c_[(9 + 6 * f) * np.cos(a), (9 + 6 * f) * np.sin(a), 46 - 22 * f]
    z = np.repeat(np.arange(0, 70, 1.0), 48)
    body = np.c_[2.5 + 6 * np.cos(np.tile(a[:48], 70)), 6 * np.sin(np.tile(a[:48], 70)), z]  # nearer in front
    for name, more in (("a wide waist", []), ("a wide waist with three chance points", [v[[200, 390, 610]]])):
        p = cloth.make(v, t, np.concatenate([body, *more]), "body")
        way = np.sort(np.degrees(np.arctan2(*p.v[p.hold > .5][:, [1, 0]].T)))
        ok(f"{name} is held all around", np.diff(np.r_[way, way[0] + 360]).max() < 90 and p.v[p.hold > .5][:, 2].min() > 36, len(way))
    x, y = (q.ravel() for q in np.meshgrid(np.linspace(-9, 9, 10), np.linspace(-9, 9, 10)))
    i, j = (q.ravel() for q in np.meshgrid(np.arange(9), np.arange(9), indexing="ij"))
    try:
        cloth.make(np.c_[x, y, x * 0 + 40], np.concatenate([np.c_[i * 10 + j, i * 10 + 10 + j, i * 10 + 11 + j], np.c_[i * 10 + j, i * 10 + 11 + j, i * 10 + 1 + j]]), body)
        ok("a flat piece says why it can't swing", False)
    except ValueError as exc:
        ok("a flat piece says why it can't swing", "lies flat" in str(exc), exc)


if __name__ == "__main__":
    holding()
    shapes()
    dirty()
    game()
    print(f"{n[0]} passed, {n[1]} failed", flush=True)
    raise SystemExit(1 if n[1] else 0)
