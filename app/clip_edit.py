"""Opens an existing hero animation as editable keys, and keeps the parts the keys can't hold underneath them."""

from __future__ import annotations

import copy
import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

import model_swap
import modkit
from app import mod_core as core
from app.mod_preview import Motion
from app.scene_graph import SceneDocument, SceneObject, create_default_scene, empty_object_tracks
from app.universal_glb import LoadedAsset
from tools import anim_core


def _motion(game: modkit.Game, asset: LoadedAsset, base: dict[str, Any]) -> tuple[Motion, list[dict[str, Any]]]:
    fps, bones, lp, lq = modkit.source_motion(game, base["path"], base.get("src"))
    return Motion(asset, fps, bones, lp, lq), bones


def load_base(game: modkit.Game, asset: LoadedAsset, obj: SceneObject) -> None:
    """Make the animation under this object's keys available to the editor."""
    if obj.base and obj.base_key() not in asset.bases:
        m, bones = _motion(game, asset, obj.base)
        asset.bases[obj.base_key()] = _under(asset, bones, m, obj.base["bones"])


def _under(asset: LoadedAsset, bones: list[dict[str, Any]], m: Motion, names: list[str]) -> anim_core.BaseMotion:
    rig = asset.skeleton.rig
    at, held = {n.lower(): i for i, n in enumerate(rig.names)}, []
    for b in bones:
        i, h = at.get(b["name"].lower()), at.get(bones[b["parent"]]["name"].lower()) if b["parent"] >= 0 else None
        if i is not None and h is not None and rig.parent[i] >= 0 and rig.parent[i] != h and not {rig.names[h].lower(), rig.names[rig.parent[i]].lower()} & {"root_motion"}:
            held.append((i, h))
    return anim_core.BaseMotion(rig, m.pos, m.rot, names, held)


def _rests(asset: LoadedAsset, bones: list[dict[str, Any]], same_parent: Any) -> dict[str, Any]:
    """Some models rest in another pose than the skeleton their animations are made for. Keys count from the model's;"""
    rig, src = asset.skeleton.rig, anim_core.rig_for(bones)
    at = {n.lower(): i for i, n in enumerate(src.names)}
    turns = {}
    for i, n in enumerate(rig.names):
        k = at.get(n.lower())
        if k is None or not same_parent(n):
            continue
        after = anim_core.qmul(anim_core.qconj(rig.rest_wq[i]), src.rest_wq[k])
        pa = int(src.parent[k])
        parent = rig.rest_wq[rig.parent[i]] if rig.parent[i] >= 0 else np.array([0.0, 0.0, 0.0, 1.0])
        before = anim_core.qmul(anim_core.qmul(anim_core.qconj(src.rest_wq[pa]), parent), rig.rot[i]) if pa >= 0 else rig.rot[i]
        if max(anim_core.qangle(after[None], np.array([[0.0, 0.0, 0.0, 1.0]]))[0], anim_core.qangle(before[None], src.rot[k][None])[0]) > 0.02:
            turns[src.names[k]] = [[round(float(c), 7) for c in before], [round(float(c), 7) for c in after]]
    pel = next((i for i, n in enumerate(rig.names) if n.lower() == "pelvis"), None)
    return {**({"turns": turns} if turns else {}), **({"hips": [round(float(c), 4) for c in rig.pos[pel]]} if pel is not None else {})}


def put_in_hands(game: modkit.Game, glb: Path, clip: str) -> list[str]:
    """In the saved hero, guns and books lie at the feet. Hang them on the hand that holds them in `clip`, so they go along when it is animated."""
    _fps, bones, lp, lq = modkit.clip_motion(game, clip)
    rig = anim_core.rig_for(bones)
    wp, wq = rig.fk(lp, lq)
    raw = glb.read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20:20 + n])
    at = {node.get("name", "").lower(): i for i, node in enumerate(g["nodes"])}
    done = []
    for top in anim_core.props_of(rig):
        off = int(rig.parent[rig.parent[top]]) < 0
        h, i = anim_core.holding_hand(rig, top, wp, wq) if off else int(rig.parent[top]), at.get(rig.names[top].lower())
        if not off and np.linalg.norm(lp[0, top] - rig.pos[top]) < 4:
            continue
        if h is None or i is None or (hand := at.get(rig.names[h].lower())) is None:
            continue
        back = anim_core.qconj(wq[0, h])
        for node in g["nodes"]:
            if i in node.get("children", []):
                node["children"].remove(i)
                if not node["children"]:
                    del node["children"]
        g["nodes"][hand].setdefault("children", []).append(i)
        g["nodes"][i].pop("matrix", None)
        g["nodes"][i].update(translation=[float(c) * 0.0254 for c in anim_core.qrot(back, wp[0, top] - wp[0, h])],
                             rotation=[float(c) for c in anim_core.qnorm(anim_core.qmul(back, wq[0, top]))])
        for k in range(rig.n):
            if k != top and anim_core.under(rig, k, top) and (j := at.get(rig.names[k].lower())) is not None:
                g["nodes"][j].update(translation=[float(c) * 0.0254 for c in lp[0, k]], rotation=[float(c) for c in lq[0, k]])
        done.append(rig.names[top])
    if done:
        js = json.dumps(g, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        rest = raw[20 + n:]
        modkit.save_bytes(glb, struct.pack("<4sII", b"glTF", 2, 20 + len(js) + len(rest)) + struct.pack("<I4s", len(js), b"JSON") + js + rest)
    return done


def open_clip(game: modkit.Game, hero: dict[str, Any], clip: str, version: dict[str, Any] | None) -> tuple[SceneDocument, LoadedAsset]:
    """A scene with the hero and one animation as keys. `version`: an animation edit, or None for the game's own."""
    asset = model_swap.hero_asset(game, hero["model"])
    if getattr(asset.skeleton, "_cloth_collider", None) is None:
        import cloth_fix
        asset.skeleton._cloth_collider = cloth_fix.collider_for(game, hero["model"], asset)
    if version and version.get("scene"):
        scene = SceneDocument.from_dict(version["scene"])
        scene.looping = bool(version["taunt"].get("looping"))
        load_base(game, asset, scene.get_active_hero())
        return scene, asset
    if modkit.clip_info(game, clip)["additive"]:
        raise modkit.ModError(modkit.ADDITIVE)
    src = {k: copy.deepcopy(v) for k, v in version.items() if k in ("file", "taunt", "clip", "loop", "fps", "on_spot", "action", "exact", "fit_time")} if version else None
    base = {"path": clip, "src": src}
    m, bones = _motion(game, asset, base)
    rig = asset.skeleton.rig
    parent = {b["name"].lower(): bones[b["parent"]]["name"].lower() if b["parent"] >= 0 else "" for b in bones}
    roots = {"", "root_motion"}

    def same_parent(n: str) -> bool:
        i = rig.idx[n]
        a, b = rig.names[rig.parent[i]].lower() if rig.parent[i] >= 0 else "", parent.get(n.lower())
        return a == b or (a in roots and b in roots)

    names = [n for n in asset.skeleton.animatable_bones if same_parent(n) and not n.startswith("$")]
    pos, rot = m.pos, m.rot
    under = _under(asset, bones, m, names)
    last = m.count - 1
    if version and not version.get("clip"):
        loops = bool(version.get("loop") or (version.get("taunt") or {}).get("looping"))
    else:
        hips = next((i for i, n in enumerate(rig.names) if n.lower() == "pelvis"), 0)
        loops = bool(np.max(anim_core.qangle(rot[0], rot[-1])) < 1.0 and np.linalg.norm(pos[-1, hips] - pos[0, hips]) < 4.0)
    if last < 2:
        (pos, rot), last = under.at(np.linspace(0, 1, 3)), 2
    scene = create_default_scene()
    obj = scene.get_active_hero()
    obj.uid, obj.name, obj.asset_vpk_path = "hero_main", hero["name"], hero["model"]
    obj.submesh_visibility = {p.submesh_key: p.shown for p in asset.primitives}
    obj.tracks = {**empty_object_tracks(), **anim_core.local_to_tracks(asset.skeleton.bone_dicts, pos, rot, names, 0.2, 0.05, loop=last > 2 and loops)}
    obj.base = {**base, "bones": names, "frames": last, "hide": bool((version or {}).get("hide_weapon")), **_rests(asset, bones, same_parent)}
    asset.bases[obj.base_key()] = under
    scene.name = f"{hero['name']}: {core.clip_name(clip)}"
    scene.fps = max(1, round(m.fps * (2 if m.count == 2 else 1))) if m.count > 1 else 30
    scene.duration, scene.looping, scene.interpolation = last / scene.fps, m.count > 3 and loops, "smooth"
    return scene, asset
