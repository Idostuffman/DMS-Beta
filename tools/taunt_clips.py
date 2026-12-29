"""The motion of a taunt on any hero."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import numpy as np

import modkit
from kit_base import ModError, load_cached, slug
from tools import anim_core, extract_tf2_taunts, taunt_heroes
from tools import taunt_studio_pipeline as pipe

if TYPE_CHECKING:
    from kit_game import Game

Frames = list[dict[str, Any]]
OUT_OF_SIGHT = np.array([0.0, 0.0, -500.0])

_STAYS = re.compile(r"leg_[LR]_OFFSET|attachWorld|root_attachment|hand_end_|palm_|glove|bracelet|cuff_|ability_|hip_flask|muzzle|weaponAimIntent", re.I)
_MOVED = re.compile(r"pelvis|spine_\d|neck_0|head|jaw|(clavicle|(arm|leg)_(upper|lower)|hand|ankle|ball)_[LR]|(finger_)?(thumb|index|middle|ring|pinky)_\w+_[LR]", re.I)


def skeleton_of(game: Game, hero: dict[str, Any]) -> str:
    return next((r for r in game.references(hero["model"]) if r.endswith(".vnmskel")), "")


def _model_rest(game: Game, model: str) -> dict[str, tuple[str, list[float]]]:
    """{bone: (its parent, how it is turned on it)} of the model at rest. Viscous rests in another pose than the skeleton he shares with Kelvin."""
    def find() -> dict[str, tuple[str, list[float]]]:
        t = game._cli("-i", str(game.loose(model)), "-b", "DATA")
        at = t.find("m_modelSkeleton")
        if at < 0:
            return {}

        def part(key: str) -> str:
            a = t.index("[", t.index(key + " =", at)) + 1
            return t[a:t.index("\n\t\t]", a)]

        num = lambda s: [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s)]  # noqa: E731
        names, parents, turns = re.findall(r'"([^"]*)"', part("m_boneName")), num(part("m_nParent")), num(part("m_boneRotParent"))
        return {n.lower(): (names[int(p)].lower() if p >= 0 else "", turns[i * 4:i * 4 + 4]) for i, (n, p) in enumerate(zip(names, parents))}
    return load_cached(game.cache / "skel" / f"model_{slug(model)}.pkl", find)


def body(game: Game, hero: dict[str, Any]) -> list[dict[str, Any]]:
    """The bones animations are written for, resting as the model does. Keys of the Animation Editor count from that pose."""
    bones = game.skeleton(skeleton_of(game, hero) + "_c")
    rest = _model_rest(game, hero["model"])
    out = []
    for b in bones:
        up = bones[b["parent"]] if b["parent"] >= 0 else None
        own = rest.get(b["name"].lower())
        turned = up and up["parent"] >= 0 and own and own[0] == up["name"].lower() and anim_core.qangle(np.array([own[1]]), np.array([b["rot"]]))[0] > 0.5
        out.append({**b, "rot": list(own[1])} if turned else b)
    return out


def idle(game: Game, hero: dict[str, Any]) -> str:
    """How the hero stands: fingers, face, clothes and props of a taunt are taken from it."""
    def find() -> str:
        clips = [c for c in game.clips(hero) if not c.rsplit("/", 1)[1].startswith("aim")]
        for w in ("weapon_stand_idle", "stand_idle", "idle"):
            for c in sorted((c for c in clips if w in c.rsplit("/", 1)[1]), key=len):
                if not modkit.clip_info(game, c)["additive"]:
                    return c
        return ""
    clip = load_cached(game.cache / "skel" / f"idle_{slug(hero['model'])}.pkl", find)
    if not clip:
        raise ModError(f"No standing animation of {hero['name']} was found, which a taunt starts from.")
    return clip


def _to_real(bones: list[dict[str, Any]], usual: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What did not move from the model's rest pose rests as the animation skeleton does, so that it counts as not animated."""
    lp, lq = np.array(lp), np.array(lq)
    for i, (b, u) in enumerate(zip(bones, usual)):
        if b["rot"] != u["rot"] and anim_core.qangle(lq[:, i], np.broadcast_to(u["rot"], lq[:, i].shape)).max() < 0.05:
            lq[:, i] = b["rot"]
    return lp, lq


def hide(rig: anim_core.Rig, lp: np.ndarray, lq: np.ndarray) -> np.ndarray:
    """Guns, books, bags and what else a hero carries go far under the floor."""
    wp, wq = rig.fk(lp, lq)
    lp = np.array(lp)
    for i in anim_core.props_of(rig):
        if not _STAYS.search(rig.names[i]):
            pa = rig.parent[i]
            lp[:, i] = anim_core.qrot(anim_core.qconj(wq[:, pa]), OUT_OF_SIGHT - wp[:, pa])
    return lp


def _finish(game: Game, hero: dict[str, Any], usual: list[dict[str, Any]], lp: np.ndarray, lq: np.ndarray, hidden: bool, found: dict[str, Any]) -> Frames:
    """Fingers, face, clothes and props as the hero has them when standing."""
    real = game.skeleton(skeleton_of(game, hero) + "_c")
    names = modkit.canonical(real)
    lp, lq = _to_real(names, usual, lp, lq)
    frames = extract_tf2_taunts.finish_local_frames(names, lp, lq, False)
    frames = modkit.keep_original_parts(game, idle(game, hero), frames, False, found.get("props") or (), found.get("exact") or ())
    lp, lq = anim_core.frames_to_arrays(names, frames)
    return anim_core.arrays_to_frames(real, hide(anim_core.rig_for(names), lp, lq) if hidden else lp, lq)


def _own(game: Game, manifest: dict[str, Any], t: dict[str, Any], hero: dict[str, Any], hidden: bool) -> tuple[int, Frames]:
    """On the hero it was made on, as the Animation Editor shows it."""
    real = game.skeleton(skeleton_of(game, hero) + "_c")
    if hero["id"] == taunt_heroes.ABRAMS:
        return pipe.taunt_frames(manifest, t, real, hidden)
    if (t.get("base") or {}).get("path"):
        fps, frames = modkit._edited_motion(game, {"taunt": t, "path": t["base"]["path"]}, real)
        lp, lq = anim_core.frames_to_arrays(real, frames)
    else:
        names = modkit.canonical(body(game, hero))
        fps, frames = pipe.taunt_frames(manifest, t, names, False)
        lp, lq = anim_core.frames_to_arrays(names, frames)
    names = modkit.canonical(real)
    if hidden:
        lp = hide(anim_core.rig_for(names), lp, lq)
    return fps, anim_core.arrays_to_frames(real, lp, lq)


def _moved(game: Game, manifest: dict[str, Any], t: dict[str, Any], made: dict[str, Any], hero: dict[str, Any]) -> tuple[int, Frames]:
    """A taunt from the Animation Editor on somebody else: through world space, fitted to the other body."""
    fps, frames = _own(game, manifest, t, made, False)
    src = modkit.canonical(body(game, made))
    rig = anim_core.rig_for(src)
    lp, lq = anim_core.frames_to_arrays(game.skeleton(skeleton_of(game, made) + "_c"), frames)
    animated = anim_core.qangle(lq, np.broadcast_to(rig.rot, lq.shape)).max(0) > 0.1
    keep = [i for i, n in enumerate(rig.names) if _MOVED.fullmatch(n) and (animated[i] or pipe._BODY.match(n))]
    wp, wq = rig.fk(lp, lq)
    usual = modkit.canonical(body(game, hero))
    to = anim_core.rig_for(usual)
    lp, lq = pipe._retarget_import(rig.rest_wp[keep], rig.rest_wq[keep], wp[:, keep], wq[:, keep], [rig.names[i] for i in keep], usual)
    k = anim_core.girth(to)
    lq = pipe._own_body(to, anim_core.push_arms_out(to, lp, lq, 11.5 * k, 12.5 * k))
    return fps, _finish(game, hero, usual, lp, lq, bool(t.get("hide_props", True)), {})


def frames_for(game: Game, manifest: dict[str, Any], t: dict[str, Any], hero: dict[str, Any]) -> tuple[int, list[dict[str, Any]], Frames]:
    """(frames a second, the hero's bones, the frames)"""
    if why := taunt_heroes.why_not(t, hero["id"]):
        raise ModError(why)
    real = game.skeleton(skeleton_of(game, hero) + "_c")
    made, hidden = taunt_heroes.made_on(t), bool(t.get("hide_props", True))
    drawn = t.get("source_type", "studio_3d") in ("studio_3d", "pose_creator")
    try:
        if made == hero["id"] and (drawn or made == taunt_heroes.ABRAMS):
            fps, frames = _own(game, manifest, t, hero, hidden)
        elif drawn:
            fps, frames = _moved(game, manifest, t, game.hero(made), hero)
        elif hero["id"] == taunt_heroes.ABRAMS:
            fps, frames = pipe.taunt_frames(manifest, t, real, hidden)
        else:
            usual, found = modkit.canonical(real), {}
            fps, frames = pipe.taunt_frames(manifest, t, usual, False, found)
            frames = _finish(game, hero, usual, *anim_core.frames_to_arrays(usual, frames), hidden, found)
    except ModError:
        raise
    except RuntimeError as exc:
        raise ModError(str(exc)) from None
    return fps, real, frames


def preview(game: Game, manifest: dict[str, Any], t: dict[str, Any], hero: dict[str, Any]) -> tuple[int, list[dict[str, Any]], Frames]:
    """The same, for drawing the hero's model: the bones rest as the model does."""
    if file := pipe.as_it_is(t):
        raise ModError(f"{file.suffix.upper()[1:]} files have no 3D preview. They are put into the game as they are.")
    fps, _bones, frames = frames_for(game, manifest, t, hero)
    return fps, body(game, hero), frames
