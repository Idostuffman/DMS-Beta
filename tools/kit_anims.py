"""Animations: reading them from files, fitting them to a hero, and what they lose or gain."""

from __future__ import annotations

import hashlib
import re
import struct
from pathlib import Path
from typing import Any, Collection
import numpy as np
from tools import cache_care
import extract_abrams_skel
from tools import extract_tf2_taunts
from tools import taunt_studio_pipeline as pipe
from typing import TYPE_CHECKING
from kit_base import ModError, save_bytes
from kit_game import parse_skeleton
from kit_projects import ADDITIVE, source_path
from kit_vpk import _mod_file

if TYPE_CHECKING:
    from kit_game import Game


def fit_events(doc: str, old: int, new: int) -> tuple[str, int]:
    """Stretch the clip's events to the new length, and drop the sound cues the CSDK compiler doesn't know."""
    tracks = re.findall(r"\n\t\t\{\n.*?\n\t\t\},", doc, re.S)
    lost = [t for t in tracks if "CNmClipDocEvent_TaggedSound" in t]
    for t in lost:
        doc = doc.replace(t, "", 1)
    k = (new - 1) / max(1, old - 1)
    return re.sub(r"(m_flStartTime|m_flDuration) = ([\d.]+)", lambda m: f"{m[1]} = {float(m[2]) * k:.3f}", doc), len(lost)


def clip_info(game: Game, rel: str, file: Path | None = None) -> dict[str, Any]:
    """Skeleton and kind of one of the game's animations, or of a mod's version of it."""
    doc = (next(game.decompile_file(file).rglob("*.vnmclip")) if file else game.decompile(rel) / rel[:-2]).read_text(encoding="utf-8")
    skel, add = re.search(r'm_animationSkeletonName = "([^"]+)"', doc), re.search(r'm_additiveType = "(\w+)"', doc)
    src = re.search(r'm_sourceFilename = "([^"]+)"', doc)
    return {"skeleton": skel[1].replace("\\\\", "/").replace("\\", "/") if skel else "", "additive": bool(add and add[1] != "None"), "source": src[1] if src else ""}


def _clip_dmx(game: Game, rel: str, mod: Path | None = None) -> tuple[dict[str, Any], Path]:
    """(clip_info, resolved DMX path) for a game clip or modded clip."""
    info = clip_info(game, rel, mod)
    file = game.decompile_file(mod) / Path(info["source"]).name if mod else game.decompile(rel) / info["source"]
    if not mod and info["source"] and not file.is_file():
        file = next(game.decompile(rel).rglob(Path(info["source"]).name), file)
    return info, file


def _sample_channel(layers: Any, when: np.ndarray, fps: float, count: int) -> tuple[np.ndarray, np.ndarray]:
    t, v = layers[0]["times"].reshape(-1) / 10000, np.asarray(layers[0]["values"], float)
    n = min(len(t), len(v))
    near = np.abs(t[:n, None] - when[None]).argmin(0) if n * count < 4_000_000 else np.searchsorted(t[:n], when - 0.5 / fps).clip(0, n - 1)
    return v, near


def _read_clip(game: Game, rel: str, mod: Path | None = None) -> tuple[float, list[dict[str, Any]], np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """(fps, bones, local positions, local rotations, non-unit bone scales) of a game or mod clip."""
    from tools import anim_core
    import dmx_mesh
    info, file = _clip_dmx(game, rel, mod)
    if mod and info["additive"]:
        raise ModError(ADDITIVE)
    if not info["skeleton"] or not file.is_file():
        raise ModError(f"The motion of {Path(rel).name} could not be read.")
    bones = game.skeleton(info["skeleton"] + "_c")
    els = dmx_mesh.read(file)
    clip = next(e for e in els if e.kind == "DmeChannelsClip")
    model = next(e for e in els if e.kind == "DmeModel")
    joints = list(model["jointList"])
    at = {id(j["transform"]): i for i, j in enumerate(joints)}
    fps = float(clip["frameRate"])
    count = max(1, round(clip["timeFrame"]["duration"] / 10000 * fps) + 1)
    when = np.arange(count) / fps
    lp = np.tile(np.array([j["transform"]["position"] for j in joints], float), (count, 1, 1))
    lq = np.tile(np.array([j["transform"]["orientation"] for j in joints], float), (count, 1, 1))
    scales: dict[str, np.ndarray] = {}
    for ch in clip["channels"]:
        i, attr, layers = at.get(id(ch["toElement"])), ch["toAttribute"], ch["log"]["layers"]
        if i is None or attr not in ("position", "orientation", "scale") or not layers or not len(layers[0]["times"]):
            continue
        v, near = _sample_channel(layers, when, fps, count)
        if attr == "scale":
            sv = (v.mean(-1) if v.ndim > 1 else v.reshape(-1))[near]
            if np.abs(sv - 1.0).max() > 0.05:
                scales[joints[i].name.lower()] = sv
        else:
            (lp if attr == "position" else lq)[:, i] = v[near]
    up = {id(c): i for i, j in enumerate(joints) for c in j["children"]}
    src = anim_core.Rig([{"name": j.name.lower(), "parent": up.get(id(j), -1), "pos": lp[0, i], "rot": lq[0, i]} for i, j in enumerate(joints)])
    wp, wq = src.fk(lp, anim_core.qnorm(lq))
    rig = anim_core.rig_for(bones)
    op, oq = np.repeat(rig.pos[None], count, 0).astype(float), np.repeat(rig.rot[None], count, 0).astype(float)
    tp, tq = np.zeros_like(op), np.zeros_like(oq)
    for i, b in enumerate(bones):
        pa, k = rig.parent[i], src.idx.get(b["name"].lower())
        if pa >= 0 and k is not None:
            inv = anim_core.qconj(tq[:, pa])
            op[:, i], oq[:, i] = anim_core.qrot(inv, wp[:, k] - tp[:, pa]), anim_core.qmul(inv, wq[:, k])
        tp[:, i] = op[:, i] if pa < 0 else tp[:, pa] + anim_core.qrot(tq[:, pa], op[:, i])
        tq[:, i] = oq[:, i] if pa < 0 else anim_core.qmul(tq[:, pa], oq[:, i])
    return fps, bones, op, anim_core.qnorm(oq), scales


def clip_motion(game: Game, rel: str, mod: Path | None = None) -> tuple[float, list[dict[str, Any]], np.ndarray, np.ndarray]:
    """(fps, bones, local positions, local rotations) of one of the game's own animations, or of a mod's version of it."""
    return _read_clip(game, rel, mod)[:4]


def clip_motion_scales(game: Game, rel: str, mod: Path | None = None) -> tuple[float, list[dict[str, Any]], np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Like `clip_motion`, plus non-unit bone scale channels keyed by lowercase bone name."""
    return _read_clip(game, rel, mod)


def clip_scales(game: Game, rel: str, mod: Path | None = None) -> dict[str, np.ndarray]:
    """Non-unit bone scale channels from a clip's DMX, or {} if unavailable."""
    import dmx_mesh
    try:
        _info, file = _clip_dmx(game, rel, mod)
        if not file.is_file():
            return {}
        els = dmx_mesh.read(file)
        clip = next(e for e in els if e.kind == "DmeChannelsClip")
        model = next(e for e in els if e.kind == "DmeModel")
    except (ModError, OSError, StopIteration, RuntimeError, ValueError):
        return {}
    joints = list(model["jointList"])
    at = {id(j["transform"]): i for i, j in enumerate(joints)}
    fps = float(clip["frameRate"])
    count = max(1, round(clip["timeFrame"]["duration"] / 10000 * fps) + 1)
    when = np.arange(count) / fps
    scales: dict[str, np.ndarray] = {}
    for ch in clip["channels"]:
        i, layers = at.get(id(ch["toElement"])), ch["log"]["layers"]
        if i is None or ch["toAttribute"] != "scale" or not layers or not len(layers[0]["times"]):
            continue
        v, near = _sample_channel(layers, when, fps, count)
        sv = (v.mean(-1) if v.ndim > 1 else v.reshape(-1))[near]
        if np.abs(sv - 1.0).max() > 0.05:
            scales[joints[i].name.lower()] = sv
    return scales


def _mod_source(e: dict[str, Any]) -> Path | None:
    """The other mod's file that an edited animation was made from, if any."""
    while src := ((e.get("taunt") or {}).get("base") or {}).get("src"):
        if src.get("clip"):
            return source_path(src["clip"])
        e = src
    return None


def moves_or_repeats(game: Game, rel: str) -> tuple[bool, bool]:
    """(the game moves the hero during this animation, it repeats)"""
    from tools import anim_core
    _fps, bones, lp, lq = clip_motion(game, rel)
    body = np.array([bool(re.match(r"pelvis|spine|leg_|arm_|head", b["name"], re.I)) for b in bones])
    txt = game._cli("-i", str(game.loose(rel)), "-b", "DATA")
    block = re.search(r"m_rootMotion = .*?m_transforms = \s*\[(.*?)\]\s*m_nNumFrames", txt, re.S)
    path = np.array(re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", block[1]), float).reshape(-1, 8) if block else np.zeros((0, 8))
    return bool(len(path) > 1 and np.abs(path - path[0]).max() > 1e-3), len(lp) > 2 and (
        bool(_REPEATS.fullmatch(Path(rel).name.split(".")[0])) or anim_core.loop_meets(lp[0], lq[0], lp[-1], lq[-1], body))


_REPEATS = re.compile(r"(?!aim_|corner_lean|death|.*(reload|shoot|_to_))(\w*_)?((run|walk|sprint)\d*(_\w+)?_(n|ne|e|se|s|sw|w|nw)|(stand|crouch|hideout)_idle|loop(ing)?(_(up|down|apex|glide))?)|idle")


def import_options(game: Game, rel: str) -> dict[str, Any]:
    """What an animation file that replaces this clip starts with: whether it loops, and from which way forward on it is kept on the spot."""
    travels, repeats = moves_or_repeats(game, rel)
    _fps, bones, lp, _lq = clip_motion(game, rel)
    hips = next((i for i, b in enumerate(bones) if b["name"].lower() == "pelvis"), None)
    stays = hips is not None and np.linalg.norm((lp[-1, hips] - lp[0, hips])[:2]) < pipe.WALK
    return {"loop": repeats, "on_spot": True if travels or repeats else pipe.FAR if stays else None}


def add_travel(game: Game, rel: str, bones: list[dict[str, Any]], frames: list[dict[str, Any]], mod: Path | None = None) -> list[dict[str, Any]]:
    """Dashes, climbs and runs carry the hero through the world. A new motion made on the spot gets the original's path."""
    from tools import anim_core
    txt = game._cli("-i", str(mod or game.loose(rel)), "-b", "DATA")
    block = re.search(r"m_rootMotion = .*?m_transforms = \s*\[(.*?)\]\s*m_nNumFrames", txt, re.S)
    path = np.array(re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", block[1]), float).reshape(-1, 8) if block else np.zeros((0, 8))
    lp, lq = (np.array(a, float) for a in anim_core.frames_to_arrays(bones, frames))
    root = next(i for i, b in enumerate(bones) if b["parent"] < 0)
    if len(path) < 2 or np.abs(path - path[0]).max() < 1e-3 or np.ptp(lp[:, root], axis=0).max() > 1e-3:
        return frames
    at = np.linspace(0, len(path) - 1, len(lp))
    lp[:, root] += np.stack([np.interp(at, np.arange(len(path)), path[:, c]) for c in range(3)], 1)
    lq[:, root] = anim_core.qmul(path[at.round().astype(int), 4:], lq[:, root])
    return anim_core.arrays_to_frames(bones, lp, anim_core.qnorm(lq))


def canonical(bones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A few heroes spell the usual bone names differently (Kelvin has `Pelvis`)."""
    have = {b["name"] for b in bones}
    usual = {n.lower(): n for n in extract_tf2_taunts.TF2_TO_ABRAMS.values()}
    return [{**b, "name": usual[b["name"].lower()]} if b["name"].lower() in usual and usual[b["name"].lower()] not in have else b for b in bones]


def keep_original_parts(game: Game, rel: str, frames: list[dict[str, Any]], hide_weapon: bool = False, own: Collection[str] = (), exact: Collection[str] = ()) -> list[dict[str, Any]]:
    """What a new animation says nothing about (gun, book, fingers, face, clothes) stays as in the clip it replaces."""
    from tools import anim_core
    _fps, bones, op, oq = clip_motion(game, rel)
    bones = canonical(bones)
    rig = anim_core.rig_for(bones)
    lp, lq = (np.array(a, float) for a in anim_core.frames_to_arrays(bones, frames))
    n = len(lp)
    still = (np.abs(lp - rig.pos).max((0, 2)) < 1e-3) & (anim_core.qangle(lq, np.broadcast_to(rig.rot, lq.shape)).max(0) < 0.05)
    tipped = anim_core.qmul(anim_core.qconj(rig.rot), lq)
    owp, owq = rig.fk(op, oq)
    body = [i for i, b in enumerate(bones) if b["name"] == "pelvis"]
    inside = np.zeros(len(bones), bool)
    for i in range(len(bones)):
        inside[i] = i in body or (rig.parent[i] >= 0 and inside[rig.parent[i]])
    props = {k: i for i in anim_core.props_of(rig) for k in range(len(bones)) if anim_core.under(rig, k, i)}
    for i in range(len(bones)):
        if rig.parent[i] < 0 or i in body or bones[i]["name"] in exact or i in props and bones[props[i]]["name"] in own:
            continue
        if still[i]:
            lp[:, i], lq[:, i] = op[0, i], oq[0, i]
        elif i in props and (i != props[i] or inside[i]):
            lp[:, i], lq[:, i] = op[0, i] + lp[:, i] - rig.pos[i], anim_core.qmul(oq[0, i], tipped[:, i])
    if not body:
        return anim_core.arrays_to_frames(bones, lp, anim_core.qnorm(lq))
    for i, b in enumerate(bones):
        pa = rig.parent[i]
        if inside[i] or pa < 0 or inside[pa] or rig.parent[pa] >= 0 or "IK" in b["name"].upper():
            continue
        if hide_weapon:
            lp[:, i] = [0.0, 0.0, -500.0]
            continue
        if b["name"] in own:
            continue
        near = anim_core.holding_hand(rig, i, owp, owq)
        wp, wq = rig.fk(lp, anim_core.qnorm(lq))
        if near is not None:
            inv = anim_core.qconj(owq[0, near])
            gp = wp[:, near] + anim_core.qrot(wq[:, near], np.broadcast_to(anim_core.qrot(inv, owp[0, i] - owp[0, near]), (n, 3)))
            gq = anim_core.qmul(anim_core.qmul(wq[:, near], np.broadcast_to(anim_core.qmul(inv, owq[0, i]), (n, 4))), tipped[:, i])
            pinv = anim_core.qconj(wq[:, pa])
            lp[:, i], lq[:, i] = anim_core.qrot(pinv, gp - wp[:, pa]), anim_core.qmul(pinv, gq)
        else:
            lp[:, i], lq[:, i] = op[0, i], oq[0, i]
    return anim_core.arrays_to_frames(bones, lp, anim_core.qnorm(lq))


def new_motion(game: Game, e: dict[str, Any], found: dict[str, Any] | None = None) -> tuple[int, list[dict[str, Any]]]:
    """The finished motion of an animation edit on the hero's skeleton; the preview and the build both use it."""
    from tools import anim_core
    bones = game.skeleton(clip_info(game, e["path"])["skeleton"] + "_c")
    usual = canonical(bones)
    if e.get("clip"):
        fps, _b, lp, lq = clip_motion(game, e["path"], source_path(e["clip"]))
        return max(1, round(fps)), anim_core.arrays_to_frames(bones, lp, lq)
    if (e.get("taunt") or {}).get("base"):
        return _edited_motion(game, e, bones)
    if str(e.get("file") or "").endswith(".dmsm") or e.get("exact"):
        return _own_motion(game, e, bones, found)
    found = {} if found is None else found
    try:
        fps, frames = animation_frames(game, e, usual, found)
    except RuntimeError as exc:
        raise ModError(str(exc)) from None
    frames = keep_original_parts(game, e["path"], frames, bool(e.get("hide_weapon")), found.get("props") or (), found.get("exact") or ())
    return fps, anim_core.arrays_to_frames(bones, *anim_core.frames_to_arrays(usual, frames))


def _own_motion(game: Game, e: dict[str, Any], bones: list[dict[str, Any]], found: dict[str, Any] | None = None) -> tuple[int, list[dict[str, Any]]]:
    """An animation that came back from Blender or another program: on the game's own bones, so it is taken exactly as it is. `fit_time`: as long as the game's."""
    from tools import anim_core
    from tools import blender_link, other_formats
    try:
        fps, names, pos, rot = other_formats.motion(game, e, found) if e.get("exact") else blender_link.load_motion(source_path(e["file"]))
    except ModError:
        raise
    except RuntimeError as exc:
        raise ModError(str(exc)) from None
    _f, _b, op, oq = clip_motion(game, e["path"])
    if e.get("fit_time"):
        pos, rot = blender_link.at_rate(pos, rot, fps, count=max(1, round((len(op) - 1) / _f * fps) + 1))
    at = {n.lower(): i for i, n in enumerate(names)}
    lp, lq = np.repeat(op[:1], len(pos), 0).astype(float), np.repeat(oq[:1], len(pos), 0).astype(float)
    for i, b in enumerate(bones):
        if (k := at.get(b["name"].lower())) is not None:
            lp[:, i], lq[:, i] = pos[:, k], rot[:, k]
    rig = anim_core.rig_for(bones)
    body = np.array([bool(re.match(r"pelvis|spine|leg_|arm_|head", b["name"], re.I)) for b in bones])
    if e.get("loop") and not anim_core.loop_meets(lp[0], lq[0], lp[-1], lq[-1], body):
        lp, lq = anim_core.close_loop(lp, lq)
    if e.get("hide_weapon"):
        lp[:, anim_core.props_of(rig)] = [0.0, 0.0, -500.0]
    return max(1, round(fps)), anim_core.arrays_to_frames(bones, lp, lq)


def source_motion(game: Game, clip: str, src: dict[str, Any] | None) -> tuple[float, list[dict[str, Any]], np.ndarray, np.ndarray]:
    """Any version of an animation: the game's own (src None), or that of an animation edit."""
    from tools import anim_core
    if not src:
        return clip_motion(game, clip)
    if src.get("clip"):
        return clip_motion(game, clip, source_path(src["clip"]))
    bones = game.skeleton(clip_info(game, clip)["skeleton"] + "_c")
    fps, frames = new_motion(game, {**src, "path": clip})
    return fps, bones, *anim_core.frames_to_arrays(bones, frames)


def _edited_motion(game: Game, e: dict[str, Any], bones: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    """An animation that was opened in the Animation Editor: its keys over the animation it was made from."""
    from tools import anim_core
    t = e["taunt"]
    fps, base = int(t.get("fps", 30)), t["base"]
    last = max(2, int(round(float(t.get("duration", 2.0)) * fps)))
    _fps, _b, lp, lq = source_motion(game, base["path"], base.get("src"))
    rig = anim_core.rig_for(bones)
    name = {n.lower(): n for n in rig.names}
    tr = t.get("tracks") or {}
    tr = {**tr, **{k: {name.get(n.lower(), n): v for n, v in (tr.get(k) or {}).items()} for k in ("bones", "bones_pos")}}
    pel, hips = name.get("pelvis"), tr.pop("pelvis_pos", None)
    if hips and pel:
        tr["bones_pos"][pel] = hips
    kp, kq = anim_core.tracks_to_local(bones, tr, last + 1, str(t.get("interpolation", "smooth")), float(last) if t.get("looping") else None)
    under = anim_core.BaseMotion(rig, lp, lq, base["bones"])
    for n, (before, after) in (base.get("turns") or {}).items():
        i = rig.idx[n]
        d = anim_core.qmul(anim_core.qconj(rig.rot[i]), kq[:, i])
        kq[:, i] = anim_core.qmul(anim_core.qmul(np.array(before), d), np.array(after)) if under.keyed[i] else \
            anim_core.qmul(rig.rot[i], anim_core.qmul(anim_core.qmul(anim_core.qconj(np.array(after)), d), np.array(after)))
    if pel and base.get("hips"):
        kp[:, rig.idx[pel]] += np.array(base["hips"]) - rig.pos[rig.idx[pel]]
    lp, lq = under.merge(anim_core.base_time(base, np.arange(last + 1), last), kp, kq)
    body = under.keyed
    if t.get("looping") and not anim_core.loop_meets(lp[0], lq[0], lp[-1], lq[-1], body):
        lp, lq = anim_core.close_loop(lp, lq)
    if e.get("hide_weapon"):
        lp[:, under.props] = [0.0, 0.0, -500.0]
    return fps, anim_core.arrays_to_frames(bones, lp, lq)


def animation_frames(game: Game, e: dict[str, Any], bones: list[dict[str, Any]], found: dict[str, Any] | None = None) -> tuple[int, list[dict[str, Any]]]:
    fps = int(e.get("fps", 30))
    if e.get("taunt"):
        t = e["taunt"]
        if t.get("source_type") == "tf2_mdl":
            tf2 = Path(pipe.load_manifest()["paths"]["tf2_dir"]) / "tf2_misc_dir.vpk"
            if not tf2.exists():
                raise ModError("Team Fortress 2 was not found. Set its folder in Settings to use its animations.")
            off, idx = extract_tf2_taunts.load_vpk_index(tf2)
            mdl = extract_tf2_taunts.read_vpk_entry(tf2, off, idx[t["tf2_mdl"]])
            src = extract_tf2_taunts.parse_mdl_bones(mdl)
            rate, _n, fr = extract_tf2_taunts.decode_mdl_anim(mdl, src, t["tf2_anim"])
            return int(round(rate)), extract_tf2_taunts.retarget_to_abrams(src, fr, bones, "anim", looping=bool(t.get("looping")), fps=rate, hide_props=False)
        if t.get("source_type") == "import_file":
            return fps, pipe.import_animation_file(source_path(t["import_anim_path"]), bones, False, game.blender, fps, bool(t.get("looping")), action=t.get("action") or "", found=found)
        return pipe.synthesize_studio_3d_frames(bones, t)
    return fps, pipe.import_animation_file(source_path(e["file"]), bones, False, game.blender, fps, bool(e.get("loop")), e.get("on_spot") or 0,
                                           e.get("action") or "", found)


def mod_clip(game: Game, vpk: str | Path, rel: str) -> Path:
    """One animation out of a mod, as a file of its own."""
    vpk = Path(vpk)
    try:
        offset, idx = extract_abrams_skel.read_vpk_index(vpk)
        data = _mod_file(vpk, offset, idx[rel])
    except (OSError, KeyError, ValueError, struct.error):
        raise ModError(f"{Path(rel).name} could not be read from {vpk.name}. Was that mod changed or removed?") from None
    f = game.cache / "mod_clips" / hashlib.sha1(data).hexdigest()[:16] / Path(rel).name
    if f.exists():
        cache_care.touch(f)
    else:
        save_bytes(f, data)
    skel = clip_info(game, rel, f)["skeleton"] + "_c"
    if skel in idx and skel in game.files:
        own = f.with_name("own.vnmskel_c")
        save_bytes(own, _mod_file(vpk, offset, idx[skel]))
        if [b["name"].lower() for b in parse_skeleton(game, own)] != [b["name"].lower() for b in game.skeleton(skel)]:
            raise ModError(f"{vpk.name} gives this hero a different skeleton, so its animations don't fit the normal hero and can't be shown or changed here.")
    return f
