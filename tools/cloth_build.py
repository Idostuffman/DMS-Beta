"""Writes swinging cloth into a hero's model: the hidden helper mesh with its values, and the nodes that switch it on."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

import cloth
from model_base import _err, is_cloth

GRAVITY = 360.0
NAME = "dms_cloth"
BONES = 1000


def values(hold: np.ndarray, depth: np.ndarray, loose: float = 0.35, thick: float = 1.0) -> dict[str, np.ndarray]:
    """What the game reads for every point of the helper mesh. `hold` 1 = fixed to the body, `depth` 0..1 = way to the free end."""
    hold, depth, loose = np.asarray(hold, float), np.clip(np.asarray(depth, float), 0, 1), float(np.clip(loose, 0, 1))
    free = (hold < 0.5).astype(float)
    near, far = 0.75 - 0.4 * loose, 0.42 - 0.3 * loose
    one = np.ones(len(hold))
    return {
        "cloth_enable": free,
        "cloth_goal_strength_v2": np.where(free > 0, near + (far - near) * depth, 1.0),
        "cloth_goal_damping": 0.0 * one,
        "cloth_collision_radius": free * thick * (0.5 + 1.2 * depth),
        "cloth_ground_collision": 0.0 * one,
        "cloth_drag": 0.0 * one,
        "cloth_friction": 0.3 * free,
        "cloth_gravity": GRAVITY * one,
        "cloth_stray_radius": free * (1.0 + (2.0 + 14.0 * loose) * depth),
        "cloth_suspenders": free,
        "cloth_bend_stiffness": one,
    }


@dataclass
class Swing:
    """One part that swings. Everything is in the hero's rest pose, in inches."""
    id: str
    name: str
    loose: float
    held: str
    proxy: cloth.Proxy
    joints: np.ndarray
    weights: np.ndarray
    values: dict[str, np.ndarray]
    enable: dict[int, np.ndarray]


def carriers(bones: list[Any]) -> np.ndarray:
    """For every bone the one that carries it for good: itself, or what a bone of the hero's own cloth hangs from."""
    out = np.arange(len(bones))
    for i in range(len(bones)):
        k = i
        while k >= 0 and is_cloth(bones[k].name):
            k = bones[k].parent
        out[i] = max(k, 0)
    return out


def swing_parts(prims: list[dict[str, Any]], rest: np.ndarray, bones: list[Any]) -> list[Swing]:
    """The cloth of every part that swings. `prims`: everything that is shown of the user's own body and the added models, each a dict with v (n, 3),"""
    groups: dict[str, list[int]] = {}
    for i, d in enumerate(prims):
        if d.get("swing") and len(d["idx"]):
            groups.setdefault(d["swing"]["id"], []).append(i)
    if groups and len(bones) < 2:
        raise _err(f'"{prims[next(iter(groups.values()))[0]]["swing"]["name"]}" can\'t swing on this model, because it has no bones that move. Turn off "This part swings".')
    out = []
    solid = carriers(bones) if groups else np.zeros(0, int)
    points = int(np.clip((BONES - len(bones)) // max(len(groups), 1), cloth.FEWEST, 250))
    for id_, mine in groups.items():
        how = prims[mine[0]]["swing"]
        v = np.concatenate([np.asarray(prims[i]["v"], float) for i in mine])
        start = np.cumsum([0, *(len(prims[i]["v"]) for i in mine)])
        tri = np.concatenate([np.asarray(prims[i]["idx"]).astype(np.int64) + s for i, s in zip(mine, start)])
        body = np.concatenate([np.asarray(rest, float).reshape(-1, 3), *(np.asarray(d["v"], float)[np.unique(d["idx"])] for i, d in enumerate(prims) if i not in mine)])
        try:
            proxy = cloth.make(*_sorted(v, tri), body=np.unique(np.round(body, 3), axis=0), held=how["held"], points=points)
        except ValueError as exc:
            raise _err(f'"{how["name"]}" can\'t swing. {exc}') from None
        for i in mine:
            prims[i]["j"] = solid[prims[i]["j"]]
        used = np.unique(tri)
        k = max(prims[i]["j"].shape[1] for i in mine)
        j, w = (np.concatenate([np.pad(prims[i][key], ((0, 0), (0, k - prims[i][key].shape[1]))) for i in mine])[used] for key in ("j", "w"))
        joints, weights = _carried(proxy, v[used], j, w, len(bones))
        free = cloth.hold_of(proxy, v)
        enable = {i: free[a:b] for i, a, b in zip(mine, start, start[1:])}
        for i, x in enable.items():
            prims[i]["sways"], prims[i]["maps"] = x, _set(len(out), len(x))
        out.append(Swing(id_, how["name"], how["loose"], how["held"], proxy, joints, weights, values(proxy.hold, proxy.depth, how["loose"]), enable))
    return out


def _set(number: int, count: int) -> dict[str, np.ndarray]:
    """Marks points that belong to one proxy. Without it the compiler hangs a point on whatever cloth is nearest, a skirt on the cape in front of it."""
    return {f"cloth_bind_set_{NAME}{number + 1}": np.ones(count)}


def _sorted(v: np.ndarray, tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The same surface with points and triangles in an order of their own, so that the preview and the build, which cut it up in different ways, get the same proxy."""
    spots, back = np.unique(np.round(v, 3)[tri.reshape(-1)] + 0.0, axis=0, return_inverse=True)
    t = back.reshape(-1, 3)
    first = t.argmin(axis=1)[:, None]
    t = np.take_along_axis(t, (first + np.arange(3)) % 3, axis=1)
    return spots, np.unique(t, axis=0)


def _carried(proxy: cloth.Proxy, v: np.ndarray, j: np.ndarray, w: np.ndarray, count: int, near: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """Four bones for each point of the proxy: a soft mix of the visible points around it, evened out along the cloth."""
    p, k = proxy.v, min(near, len(v))
    sq = (v ** 2).sum(1)
    share = np.zeros((len(p), count))
    for s in range(0, len(p), 128):
        q = p[s:s + 128]
        d = np.maximum((q ** 2).sum(1)[:, None] + sq - 2 * q @ v.T, 0)
        at = np.argpartition(d, k - 1, axis=1)[:, :k]
        d = np.take_along_axis(d, at, 1)
        much = np.exp(-d / np.maximum(2 * d.mean(1, keepdims=True), 0.25)) + 1e-9
        rows = np.repeat(np.arange(s, s + len(q)), k * j.shape[1])
        np.add.at(share, (rows, j[at].reshape(-1)), (w[at] * much[..., None]).reshape(-1))
    share /= np.maximum(share.sum(1, keepdims=True), 1e-9)
    t = proxy.triangles()
    a, b = np.unique(np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0).T
    many = np.bincount(np.r_[a, b], minlength=len(p))[:, None]
    for _ in range(2):
        around = np.zeros_like(share)
        np.add.at(around, a, share[b])
        np.add.at(around, b, share[a])
        share = np.where(proxy.hold[:, None] > 0.5, share, 0.5 * share + 0.5 * around / np.maximum(many, 1))
    joints = np.argsort(-share, axis=1, kind="stable")[:, :4]
    weights = np.take_along_axis(share, joints, 1)
    if joints.shape[1] < 4:
        joints, weights = (np.pad(x, ((0, 0), (0, 4 - x.shape[1]))) for x in (joints, weights))
    weights[weights < 0.02] = 0
    joints[weights == 0] = 0
    return joints, weights / weights.sum(1, keepdims=True)


def missing_shapes(text: str, hero: Any) -> list[dict[str, Any]]:
    """What a swinging part needs to bump into and the hero doesn't have himself: hips and legs, in the form of cloth_sim.shapes_of ("bone" is a number)."""
    import cloth_sim
    names = [b.name for b in hero.skeleton.bones]
    there = {names[s["bone"]].split("_TWIST")[0] for s in cloth_sim.shapes_of(text, names)}
    return [s for s in cloth_sim.leg_shapes(hero) if names[s["bone"]] not in there]


def add_swings(text: str, swings: list[Swing], hero: Any, src: Path, content: Path, start: str) -> str:
    """Writes the proxies into the mod's folder `content`, as files whose names begin with `start`, and gives the model's description with them in it."""
    import dmx_mesh
    from model_build import mesh_files, to_joints
    bones = hero.skeleton.bones
    needed = {bones[i].name for s in swings for i in np.unique(s.joints[s.weights > 0])}
    files = list(dict.fromkeys(f for _n, f, _t in mesh_files(text) if (src / f).exists()))
    lists = {f: dmx_mesh.joint_names(src / f) for f in files[:8]}
    base = max(lists, key=lambda f: len(needed & set(lists[f])))
    shapes = [{**s, "bone": bones[s["bone"]].name} for s in missing_shapes(text, hero)]
    for k, s in enumerate(swings):
        p = s.proxy
        d = {"v": p.v, "n": p.n, "uv": np.zeros((len(p.v), 2)), "idx": p.faces, "j": s.joints.copy(), "w": s.weights.copy(), "smd_mat": "cloth",
             "maps": {**s.values, **_set(k, len(p.v))}}
        to_joints(hero, d, lists[base], False)
        file = f"{start}_swing{k + 1}.dmx"
        dmx_mesh.replace_geometry(src / base, content / file, [d])
        text = add_nodes(text, file, shapes if k == 0 else [], f"{NAME}_{k + 1}")
    return text


def _shape(s: dict[str, Any]) -> str:
    vec = lambda p: "[ " + ", ".join(f"{float(x):.4f}" for x in p) + " ]"  # noqa: E731
    layers = " ".join(f"cloth_collision_layer{i} = true" for i in range(4))
    return (f'{{ _class = "ClothShapeCapsule" name = "{NAME}_{s["bone"]}" parent_bone = "{s["bone"]}" {layers} radius0 = {s["ra"]:.4f} radius1 = {s["rb"]:.4f} '
            f'point0 = {vec(s["a"])} point1 = {vec(s["b"])} }}')


def add_nodes(text: str, file: str, shapes: list[dict[str, Any]], name: str = NAME) -> str:
    """The model's description with the helper mesh `file` added. `shapes` (bone name, a, b, ra, rb): what the cloth"""
    from model_build import _block
    node = (f'{{ _class = "ClothProxyMeshFile" name = "{name}" filename = "{file}" import_scale = 1.0 back_solve_joints = false '
            'back_solve_joints_drive_meshes = false flex_cloth_borders = false add_bones_to_render_mesh = true back_solve_influence_threshold = 0.05 }')
    a, b = _block(text, "ClothProxyMeshList")
    if a >= 0:
        end = _end_of_children(text, a, b)
        text = text[:end] + ("" if text[a:end].rstrip().endswith((",", "[")) else ",") + f"\n{node},\n" + text[end:]
    else:
        text = _after(text, f'{{ _class = "ClothProxyMeshList" children = [ {node}, ] }}')
    a, b = _block(text, "Softbody")
    if shapes:
        extra = ", ".join(_shape(s) for s in shapes) + ","
        m = re.search(r"children\s*=\s*\[", text[a:b]) if a >= 0 else None
        if m:
            text = text[:a + m.end()] + f"\n{extra}" + text[a + m.end():]
        else:
            text = _after(text, f'{{ _class = "Softbody" children = [ {{ _class = "ClothParams" new_style = true unitless_damping = true }}, {extra} ] }}')
    return text


def _end_of_children(text: str, a: int, b: int) -> int:
    """Where the list of children of the node from a to b ends."""
    m = re.search(r"children\s*=\s*\[", text[a:b])
    if not m:
        raise _err("The original model's description could not be read.")
    depth = 1
    for x in re.finditer(r'"[^"]*"|[\[\]]', text[a + m.end():b]):
        depth += {"[": 1, "]": -1}.get(x[0], 0)
        if not depth:
            return a + m.end() + x.start()
    raise _err("The original model's description could not be read.")


def _after(text: str, node: str) -> str:
    """A new top-level node behind the list of meshes, which every model has."""
    from model_build import _block
    _a, b = _block(text, "RenderMeshList")
    comma = "" if text[b:].lstrip().startswith(",") else ","
    if comma:
        return text[:b] + f",\n\t\t\t{node}" + text[b:]
    at = b + text[b:].index(",") + 1
    return text[:at] + f"\n\t\t\t{node}," + text[at:]
