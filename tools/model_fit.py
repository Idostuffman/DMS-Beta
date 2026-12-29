"""Puts a model that was read onto a hero's skeleton."""

from __future__ import annotations

import copy
import re
from typing import TYPE_CHECKING, Any, Iterator

import numpy as np

from app.universal_glb import AssetPrimitive, load_glb_asset, LoadedAsset
from tools import anim_core, asset_catalog, dynamo_universe, taunt_studio_pipeline as pipe
from model_base import _err, _nearest, _thin, base_part, is_cloth, material_slug, measured, part_of, shown
from model_light import light

if TYPE_CHECKING:
    from modkit import Game


def hero_asset(game: "Game", model: str) -> LoadedAsset:
    asset = load_glb_asset(model, asset_catalog.extract_asset_glb(model, deadlock_dir=game.dir, log_cb=lambda _s: None))
    dynamo_universe.apply_to_asset(game, asset)
    return asset


def _names(a: LoadedAsset) -> list[str]:
    import modkit
    return [b["name"] for b in modkit.canonical([{"name": b.name} for b in a.skeleton.bones])]


def _world(a: LoadedAsset) -> np.ndarray:
    return np.linalg.inv(a.skeleton.inv_rest_w_mat.astype(np.float64))


def classify(a: LoadedAsset, hero: LoadedAsset) -> tuple[str, dict[str, int]]:
    names, usual = _names(a), _names(hero)
    at = {n: i for i, n in enumerate(usual)}
    same = {n: i for i, n in enumerate(names) if n in at}
    used = {i for p in a.primitives for i in np.unique(p.joint_indices[p.joint_weights > 0.004]).tolist()}
    if len(names) > 1 and sum(names[i] in at for i in used) >= max(1, 0.6 * len(used)) and (move := _same_pose(a, hero, same)) is not None:
        return "native", {**same, **_by_place(a, hero, same, move)}
    if len(names) == len(usual) == 1 and names == usual and _same_pose(a, hero, same) is not None:
        ours = {base_part(p.mesh_name).lower() for p in hero.primitives}
        if all(base_part(re.sub(r"\.\d{3}$", "", p.mesh_name)).lower() in ours for p in a.primitives):
            return "native", same
    pairs = {n: i for n, i in pipe._resolve_bone_map(names, set(usual), used, [b.parent for b in a.skeleton.bones]).items() if _BODY.match(n)}
    if {"pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R"} <= set(pairs):
        return "rigged", pairs
    return "loose", {}


def _by_place(a: LoadedAsset, hero: LoadedAsset, same: dict[str, int], move: np.ndarray) -> dict[str, int]:
    """{the hero's bone: the source's} for bones that got another name: they still sit at the same place on the same parent."""
    names, usual = _names(a), _names(hero)
    p, q = _world(a)[:, :3, 3] @ move[:3, :3].T + move[:3, 3], _world(hero)[:, :3, 3]
    got, back = dict(same), {i: n for n, i in same.items()}
    free = [i for i, n in enumerate(names) if i not in back]
    want = [k for k, n in enumerate(usual) if n not in same and not n.startswith("$")]
    for k in want:
        up = usual[hero.skeleton.bones[k].parent] if hero.skeleton.bones[k].parent >= 0 else ""
        if up not in got:
            continue
        near = [i for i in free if a.skeleton.bones[i].parent == got[up] and np.linalg.norm(p[i] - q[k]) < 0.25]
        twins = [x for x in want if x != k and usual[x] not in got and hero.skeleton.bones[x].parent == hero.skeleton.bones[k].parent and np.linalg.norm(q[x] - q[k]) < 0.25]
        if len(near) == 1 and not twins:
            got[usual[k]] = near[0]
            free.remove(near[0])
    return {n: i for n, i in got.items() if n not in same}


def put_right(a: LoadedAsset, hero: LoadedAsset) -> tuple[float, str, dict[str, str]]:
    """What was corrected on an edited copy of a hero: (how many times too large it was, how it lay, {the hero's bone: its new name})."""
    from tools import other_formats
    kind, pairs = classify(a, hero)
    move = _same_pose(a, hero, pairs) if kind == "native" else None
    if move is None:
        return 1.0, "", {}
    k = float(np.linalg.norm(move[:3, 0]))
    names = [b.name for b in a.skeleton.bones]
    here = set(_names(hero)) & set(_names(a))
    return 1 / max(k, 1e-9), other_formats._lies(move[:3, :3] / k), {n: names[i] for n, i in pairs.items() if n not in here}


def _same_pose(a: LoadedAsset, hero: LoadedAsset, same: dict[str, int]) -> np.ndarray | None:
    """The move, turn and scale that puts the source's joints on the hero's own, or None when it is another body."""
    at = {n: i for i, n in enumerate(_names(hero))}
    p, q = _world(a)[list(same.values()), :3, 3], _world(hero)[[at[n] for n in same], :3, 3]
    if np.median(np.linalg.norm(p - q, axis=1)) < 0.5:
        return np.eye(4)
    pc, qc = p.mean(0), q.mean(0)
    if len(p) < 6 or np.ptp(p, axis=0).max() < 1e-6:
        return None
    u, d, vt = np.linalg.svd((q - qc).T @ (p - pc))
    fix = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    m = np.eye(4)
    m[:3, :3] = u @ fix @ vt * ((d * np.diag(fix)).sum() / ((p - pc) ** 2).sum())
    m[:3, 3] = qc - m[:3, :3] @ pc
    return m if np.median(np.linalg.norm(p @ m[:3, :3].T + m[:3, 3] - q, axis=1)) < 0.5 else None


_BODY = re.compile(r"(pelvis|spine_\d|neck_0|head|(clavicle|(arm|leg)_(upper|lower)|hand|ankle|ball|finger_[a-z]+_\d)_[LR](_TWIST\d?)?)$")


def _upright(p: dict[str, np.ndarray]) -> np.ndarray:
    """Rotation that makes a character stand upright and face +X, judged from its joints."""
    feet = [p[n] for n in ("ankle_L", "ankle_R") if n in p]
    up = p["head"] - (np.mean(feet, 0) if feet else p["pelvis"])
    up /= max(np.linalg.norm(up), 1e-9)
    k = int(np.abs(up).argmax())
    if abs(up[k]) > np.cos(np.deg2rad(25)):
        up = np.eye(3)[k] * np.sign(up[k])
    left = p["leg_upper_L"] - p["leg_upper_R"]
    left = left - up * (left @ up)
    left /= max(np.linalg.norm(left), 1e-9)
    return np.stack([np.cross(left, up), left, up])


def _rot_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return anim_core.qto_mat(anim_core.qfrom_to(a / max(np.linalg.norm(a), 1e-9), b / max(np.linalg.norm(b), 1e-9)))


def _basis(aim: np.ndarray, side: np.ndarray) -> np.ndarray:
    x = aim / max(np.linalg.norm(aim), 1e-9)
    y = side - x * (side @ x)
    y /= max(np.linalg.norm(y), 1e-9)
    return np.stack([x, y, np.cross(x, y)], 1)


_AIM = {"pelvis": "spine_0", "spine_0": "spine_1", "spine_1": "spine_2", "spine_2": "spine_3", "spine_3": "neck_0", "neck_0": "head",
        "clavicle": "arm_upper", "arm_upper": "arm_lower", "arm_lower": "hand", "leg_upper": "leg_lower", "leg_lower": "ankle", "ankle": "ball",
        **{f"finger_{f}_{j}": f"finger_{f}_{j + 1}" for f in ("thumb", "index", "middle", "ring", "pinky") for j in range(2)}}


def _aim(name: str, have: dict[str, int]) -> str | None:
    side = name[-2:] if name[-2:] in ("_L", "_R") else ""
    nxt = _AIM.get(name[:-2] if side else name)
    while nxt:
        full = nxt + side if side else nxt
        if full in have:
            return full
        nxt = _AIM.get(nxt)
    return None


def _torso(a: LoadedAsset, pairs: dict[str, int]) -> float:
    at = _world(a)[:, :3, 3]
    return float(np.linalg.norm(at[pairs["neck_0" if "neck_0" in pairs else "head"]] - at[pairs["pelvis"]]))


def _thickness(sp: dict[str, np.ndarray], hp: dict[str, np.ndarray], pairs: dict[str, int]) -> float:
    """The hero's inches for one of the source: the joints all in all as far apart as the hero's."""
    links = [(n, m) for n in pairs if not n.startswith("finger") and (m := _aim(n, pairs))]
    return float(sum(np.linalg.norm(hp[n] - hp[m]) for n, m in links) / max(1e-6, sum(np.linalg.norm(sp[n] - sp[m]) for n, m in links)))


def same_thickness(e: dict[str, Any], old: LoadedAsset, new: LoadedAsset, hero: LoadedAsset) -> float | None:
    """The "thick" that a corrected version of a body needs to keep the size of the older one: longer legs would make all the rest thinner."""
    (was, mine), (now, pairs) = classify(old, hero), classify(new, hero)
    if was != "rigged" or now != "rigged":
        return None
    at, home = _world(old)[:, :3, 3], _world(hero)[:, :3, 3]
    hb = {n: i for i, n in enumerate(_names(hero))}
    k = e.get("thick") or _thickness({n: at[i] for n, i in mine.items()}, {n: home[hb[n]] for n in mine}, mine)
    unit = _torso(old, mine) / max(_torso(new, pairs), 1e-6)
    return round(k * (1.0 if 0.5 < unit < 2 else unit), 6)


def _body_fit(a: LoadedAsset, hero: LoadedAsset, pairs: dict[str, int], size: float, thick: float | None = None) -> dict[str, np.ndarray]:
    """For every matched bone, the matrix that carries the source's flesh from its own rest pose into the hero's."""
    usual = _names(hero)
    hb = {n: i for i, n in enumerate(usual)}
    sw, hw = _world(a)[:, :3, 3], _world(hero)[:, :3, 3]
    sp, hp = {n: sw[i] for n, i in pairs.items()}, {n: hw[hb[n]] for n in pairs}
    turn = _upright(sp)
    scale = thick or _thickness(sp, hp, pairs)
    rot = {"pelvis": turn}
    top = "neck_0" if "neck_0" in pairs else "head"
    back = _rot_between(turn @ (sp[top] - sp["pelvis"]), hp[top] - hp["pelvis"]) @ turn
    for n in sorted(pairs, key=lambda n: hb[n]):
        m, s = _aim(n, pairs), n[-2:]
        if n.startswith("spine"):
            rot[n] = back
        elif n == "head":
            rot[n] = turn
        elif n.startswith("ankle") and m:
            f, t = (turn @ (sp[m] - sp[n])) * [1, 1, 0], (hp[m] - hp[n]) * [1, 1, 0]
            rot[n] = _rot_between(f, t) @ turn
        elif n.startswith("hand") and "TWIST" not in n and (k := next((x for x in ("middle", "index", "ring") if f"finger_{x}_0{s}" in pairs), None)) and \
                (o := next((x for x in ("pinky", "ring", "thumb") if x != k and f"finger_{x}_0{s}" in pairs), None)):
            f, l = f"finger_{k}_0{s}", f"finger_{o}_0{s}"
            rot[n] = _basis(hp[f] - hp[n], hp[l] - hp[n]) @ _basis(sp[f] - sp[n], sp[l] - sp[n]).T
            low = "arm_lower" + s
            if low in rot:
                ax = (hp[n] - hp[low]) / max(np.linalg.norm(hp[n] - hp[low]), 1e-9)
                was, now = _basis(ax, rot[low] @ [0.3, 0.5, 0.8]), _basis(ax, rot[n] @ [0.3, 0.5, 0.8])
                deg = np.rad2deg(np.arctan2(was[:, 2] @ now[:, 1], was[:, 1] @ now[:, 1])) / 2
                rot[low] = anim_core.qto_mat(anim_core.qaxis(ax, float(deg))) @ rot[low]
        elif m:
            rot[n] = _rot_between(turn @ (sp[m] - sp[n]), hp[m] - hp[n]) @ turn
        else:
            j = hb[n]
            while (j := hero.skeleton.bones[j].parent) >= 0 and usual[j] not in rot:
                pass
            rot[n] = rot[usual[j]] if j >= 0 else turn
    out = {}
    for n in pairs:
        r = rot[n.split("_TWIST")[0]] if "TWIST" in n and n.split("_TWIST")[0] in rot else rot[n]
        out[n] = np.eye(4)
        out[n][:3, :3] = r * scale * size
        if re.match(r"(arm|leg)_(upper|lower)_[LR]$", n) and (m := _aim(n, pairs)):
            out[n][:3, :3] = _stretch(hp[m] - hp[n], np.linalg.norm(hp[m] - hp[n]) / max(1e-6, np.linalg.norm(sp[m] - sp[n]) * scale)) @ out[n][:3, :3]
        out[n][:3, 3] = hp[n] - out[n][:3, :3] @ sp[n]
    for s in "LR":
        if f"ankle_{s}" in out and f"ball_{s}" in out:
            out[f"ball_{s}"] = out[f"ankle_{s}"].copy()
    return out


def _stretch(axis: np.ndarray, k: float) -> np.ndarray:
    a = axis / max(np.linalg.norm(axis), 1e-9)
    return np.eye(3) + (np.clip(k, 0.6, 1.6) - 1) * np.outer(a, a)


def _skin(p: AssetPrimitive, mats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    v, n = np.zeros((len(p.v_rest), 3)), np.zeros((len(p.v_rest), 3))
    for k in range(p.joint_indices.shape[1]):
        m, w = mats[p.joint_indices[:, k]], p.joint_weights[:, k:k + 1]
        v += w * (np.einsum("nij,nj->ni", m[:, :3, :3], p.v_rest) + m[:, :3, 3])
        n += w * np.einsum("nij,nj->ni", m[:, :3, :3], p.n_rest)
    return v, n


def _lowest(prims: list[AssetPrimitive], bones: list[int], verts: list[np.ndarray] | None = None) -> float | None:
    """Height of the sole: the lowest vertex that belongs to these bones."""
    low = [v[on, 2].min() for p, v in zip(prims, verts or [p.v_rest for p in prims])
           if (on := (p.joint_weights * np.isin(p.joint_indices, bones)).sum(1) > 0.5).any()]
    return float(min(low)) if low else None


ARM = ("clavicle", "arm_", "hand", "finger", "thumb")


def _shared(prims: list[AssetPrimitive], loose: list[int], place: np.ndarray, back: dict[int, str], parent: list[int], home: list[str], names: list[str]) -> list[AssetPrimitive]:
    """Cloth points that hang from no joint are shared smoothly between the joints around them. When each goes whole to the nearest one, a coat"""
    n, joints = len(parent), [i for i in back if not back[i].startswith(("finger", "leg_lower", "ankle", "ball"))]
    arm = {i for i in joints if back[i].startswith(ARM)}
    meet = np.zeros((n, n), bool)
    for p in prims:
        for x in range(p.joint_indices.shape[1]):
            for y in range(p.joint_indices.shape[1]):
                on = (p.joint_weights[:, x] > 0.05) & (p.joint_weights[:, y] > 0.05)
                meet[p.joint_indices[on, x], p.joint_indices[on, y]] = True
    left, sewn, edge = set(loose), {}, {i: home[i].startswith(ARM) for i in range(n)}
    for i in loose:
        del edge[i]
    while left and edge:
        ring: dict[int, bool] = {}
        for i in left:
            if near := [k for k in edge if meet[i, k]]:
                ring[i] = edge[min(near, key=lambda k: float(np.linalg.norm(place[k] - place[i])))]
        sewn.update(ring)
        left -= set(ring)
        edge = ring
    sewn.update({i: False for i in left if is_cloth(names[i])})
    ends = [(i, k) for k in joints for i in (next((u for u in _up(k, parent) if u in back), -1),) if i in joints] + [(i, i) for i in joints]
    for k, bname in back.items():
        if bname.startswith("leg_lower_"):
            up = next((u for u in _up(k, parent) if u in back and u in joints), -1)
            if up >= 0:
                ends.append((up, k))
    who, one, two = np.array([i for i, _k in ends]), place[[i for i, _k in ends]], place[[k for _i, k in ends]]
    along = two - one
    long = np.maximum((along ** 2).sum(1), 1e-9)
    to, share = np.tile(np.arange(n)[:, None], (1, 4)), np.tile(np.array([1.0, 0, 0, 0]), (n, 1))
    pelvis = next((i for i, b in back.items() if b == "pelvis"), -1)
    for i in sewn:
        t = np.clip(((place[i] - one) * along).sum(1) / long, 0, 1)
        far = np.linalg.norm(one + t[:, None] * along - place[i], axis=1)
        best: dict[int, float] = {}
        for k, d in zip(who, far):
            if sewn[i] == (k in arm):
                best[int(k)] = min(best.get(int(k), np.inf), float(d))
        if not best:
            best = {int(who[far.argmin()]): 1.0}
        top = sorted(best, key=lambda k: best[k])[:4]
        w = np.array([1 / max(best[k], 0.5) ** 4 for k in top])
        w /= w.sum()
        if not sewn[i] and pelvis >= 0 and any(back[k].startswith("leg_") for k in top):
            if pelvis in top:
                pi = top.index(pelvis)
                if w[pi] < 0.5:
                    w = w * (0.5 / max(1.0 - w[pi], 1e-6))
                    w[pi] = 0.5
            else:
                top = (top[:3] + [pelvis])[:4]
                w = np.append(w[:3] / max(w[:3].sum(), 1e-6) * 0.5, 0.5)
        to[i, :len(top)], share[i, :len(top)] = top, w
        share[i, len(top):] = 0
    out, is_loose = [], np.isin(np.arange(n), list(sewn))
    for p in prims:
        if not (is_loose[p.joint_indices] & (p.joint_weights > 0)).any():
            out.append(p)
            continue
        j = to[p.joint_indices].reshape(len(p.joint_indices), -1)
        w = (p.joint_weights[:, :, None] * share[p.joint_indices]).reshape(len(j), -1)
        for x in range(j.shape[1]):
            for y in range(x):
                same = j[:, x] == j[:, y]
                w[same, y] += w[same, x]
                w[same, x] = 0
        order = np.argsort(-w, axis=1, kind="stable")[:, :max(4, p.joint_indices.shape[1])]
        j, w = np.take_along_axis(j, order, 1), np.take_along_axis(w, order, 1)
        p = copy.copy(p)
        p.joint_indices, p.joint_weights = j.astype(p.joint_indices.dtype), (w / np.maximum(w.sum(1, keepdims=True), 1e-9)).astype(p.joint_weights.dtype)
        out.append(p)
    return out


def _up(i: int, parent: list[int]) -> Iterator[int]:
    while (i := parent[i]) >= 0:
        yield i


def fit(a: LoadedAsset, hero: LoadedAsset, e: dict[str, Any], keep: list[str] | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Every source primitive as positions, normals and weights on the hero's skeleton, in the hero's rest pose."""
    if not (prims := shown(a, e)):
        raise _err("Every part of the imported model is turned off.")
    prims, _told = light(prims, e)
    kind, pairs = classify(a, hero)
    if e.get("fit") in ("loose", "native") and (e["fit"] == "loose" or pairs):
        kind = e["fit"]
    hb = {n: i for i, n in enumerate(_names(hero))}
    extra = np.array(e.get("offset") or [0, 0, 0], float)
    size = float(e.get("scale") or 1.0)
    out = []

    if kind in ("native", "rigged"):
        parent = [b.parent for b in a.skeleton.bones]
        back = {i: n for n, i in pairs.items()}
        above = set()
        for i in back:
            while (i := parent[i]) >= 0:
                above.add(i)
        place = _world(a)[:, :3, 3]
        solid = [i for i in back if not back[i].startswith("finger")]
        home, loose = [], []
        for i in range(len(parent)):
            top = i
            while i >= 0 and i not in back:
                top, i = i, parent[i] if parent[i] not in above else -1
            if i < 0 and top not in above and back.get(parent[top], "pelvis") != "pelvis":
                i = parent[top]
            elif i < 0 and top not in above:
                i = min(solid, key=lambda k: np.linalg.norm(place[k] - place[top]))
                loose.append(len(home))
            elif i < 0:
                i = next((k for k in _up(top, parent) if k in back), -1)
            home.append(back[i] if i >= 0 else "pelvis")
        if loose and kind == "rigged":
            prims = _shared(prims, loose, place, back, parent, home, _names(a))
        to = np.array([hb.get(n, 0) for n in home])
        if kind == "rigged":
            fits = _body_fit(a, hero, pairs, size, e.get("thick"))
            mats = np.array([fits[n] for n in home])
            for s in "LR":
                foot = [i for i, n in enumerate(home) if n in (f"ankle_{s}", f"ball_{s}")]
                now = _lowest(prims, foot, [_skin(p, mats)[0] for p in prims])
                want = _lowest(hero.primitives, [hb[n] for n in (f"ankle_{s}", f"ball_{s}") if n in hb])
                if now is not None and want is not None:
                    lift = float(np.clip(want - now, -8, 8))
                    mats[foot, 2, 3] += lift
                    if f"leg_lower_{s}" in pairs and f"ankle_{s}" in pairs:
                        knee, ankle = (_world(hero)[hb[f"{b}_{s}"], :3, 3] for b in ("leg_lower", "ankle"))
                        shin = [i for i, n in enumerate(home) if n.startswith(f"leg_lower_{s}")]
                        k = _stretch(knee - ankle, 1 - lift / max(1e-6, knee[2] - ankle[2]))
                        mats[shin, :3, 3] = (mats[shin, :3, 3] - knee) @ k.T + knee
                        mats[shin, :3, :3] = k @ mats[shin, :3, :3]
        else:
            base = _same_pose(a, hero, pairs)
            mats = np.tile(np.eye(4) if base is None else base, (len(parent), 1, 1))
            mats[:, :3] *= size
        for p in prims:
            v, nrm = _skin(p, mats)
            out.append(_prim(p, v + extra, nrm, to[p.joint_indices], p.joint_weights))
        return kind, _own_looks(out, hero, kind, e)

    yaw = np.deg2rad(float(e.get("turn") or 0.0))
    spin = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
    body = [p for p in hero.primitives if not p.is_default_prop] or hero.primitives
    if keep:
        body = [p for p in hero.primitives if part_of(p.mesh_name, keep)] or body
    hv = np.concatenate([p.v_rest for p in body]).astype(np.float32)
    k = max(p.joint_indices.shape[1] for p in body)
    pad = lambda x: np.pad(x, ((0, 0), (0, k - x.shape[1])))  # noqa: E731
    hj = np.concatenate([pad(p.joint_indices) for p in body])
    hwt = np.concatenate([pad(p.joint_weights) for p in body])
    cloth = np.array([is_cloth(b.name) for b in hero.skeleton.bones])
    if not e.get("cloth"):
        solid = (hwt * cloth[hj]).sum(1) < 0.01
        if solid.sum() > 8:
            hv, hj, hwt = hv[solid], hj[solid], hwt[solid]
    hv, hj, hwt = _thin(hv, hj, hwt)
    lo, hi = measured(prims)
    hlo, hhi = hv.min(0), hv.max(0)
    if hi[2] - lo[2] < 1e-3 * (hi - lo).max():
        raise _err("This model is completely flat, so it can't stand in for a character.")
    s = (hhi[2] - hlo[2]) / (hi[2] - lo[2]) * size
    mid, hmid = np.array([*(lo + hi)[:2] / 2, lo[2]]), np.array([*(hlo + hhi)[:2] / 2, hlo[2]])
    if not keep and all(n in hb for n in ("pelvis", "head", "ankle_L", "ankle_R")):
        at = _world(hero)[:, :2, 3]
        hmid[:2] = (at[hb["pelvis"]] + at[hb["head"]] + (at[hb["ankle_L"]] + at[hb["ankle_R"]]) / 2) / 3
    for p in prims:
        v = ((p.v_rest - mid) * s) @ spin.T + hmid + extra
        spots, at = np.unique(v.astype(np.float32), axis=0, return_inverse=True)
        j, w = _nearest(spots, hv, hj, hwt, len(hero.skeleton.bones))
        at = at.reshape(-1)
        out.append(_prim(p, v, p.n_rest @ spin.T, j[at], w[at]))
    return kind, _own_looks(out, hero, kind, e)


def _own_name(name: str, own: Any, kind: str) -> str:
    """File name for an imported material; one of the hero's own when it is that material (Blender may call it "coat.001")."""
    name = material_slug(name)
    plain = re.sub(r"(_color\d)?(_\d{3})?$", "", name)
    return plain if name not in own and kind == "native" and plain in own else name


def in_points(hero: LoadedAsset) -> set[str]:
    """Materials whose colours are in the points of the hero. New parts have no such colours, so on them the game would show these white."""
    return {material_slug(p.material_name) for p in hero.primitives if p.vcolors is not None and p.blend not in ("blend", "add")}


def _own_looks(prims: list[dict[str, Any]], hero: LoadedAsset, kind: str, e: dict[str, Any]) -> list[dict[str, Any]]:
    """Parts that keep the hero's own material show the game's picture, as the build will."""
    looks = {} if e.get("own_materials") else {material_slug(p.material_name): p for p in hero.primitives if material_slug(p.material_name) not in in_points(hero)}
    for d in prims:
        if h := looks.get(_own_name(d["material"], looks, kind)):
            d["texture"], d["color"], d["alpha"] = h.texture_rgba, h.base_color, h.alpha_mode
    return prims


def _prim(p: Any, v: np.ndarray, n: np.ndarray, j: np.ndarray, w: np.ndarray) -> dict[str, Any]:
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    uv = p.uvs if p.uvs is not None else np.zeros((len(v), 2), np.float32)
    return {"mesh": p.mesh_name, "material": p.material_name or "material", "v": v, "n": n, "uv": uv, "idx": p.indices.reshape(-1, 3), "j": j, "w": w,
            "texture": p.texture_rgba, "color": p.base_color, "alpha": p.alpha_mode, "both_sides": getattr(p, "double_sided", False),
            "surface": p.surface, "lighter": getattr(p, "lighter", None), "vmat": getattr(p, "vmat", None)}


def preview_asset(hero: LoadedAsset, prims: list[dict[str, Any]], hidden: list[str]) -> LoadedAsset:
    """What the game will show: the untouched original parts plus the fitted import, on the hero's skeleton."""
    keep = [p for p in hero.primitives if not part_of(p.mesh_name, hidden)]
    for d in prims:
        keep.append(AssetPrimitive(f"import {d['mesh']} ({d['material']})", d["mesh"], d["material"], np.ascontiguousarray(d["v"], np.float32),
                                   np.ascontiguousarray(d["n"], np.float32), np.ascontiguousarray(d["uv"], np.float32),
                                   np.ascontiguousarray(d["idx"].reshape(-1), np.uint32), np.ascontiguousarray(d["j"], np.int32),
                                   np.ascontiguousarray(d["w"], np.float32), d["color"], d["texture"], d["alpha"], False,
                                   blend="mask" if d["alpha"] == "MASK" else "opaque", both_sides=bool(d["both_sides"]), surface=d.get("surface")))
    return LoadedAsset(hero.vpk_path + "#preview", hero.skeleton, keep)
