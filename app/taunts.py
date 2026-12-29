"""Taunts of the wheel as scenes of the Animation Editor, and back."""

from __future__ import annotations

from typing import Any, Callable

from app import mod_core as core
from app.scene_graph import SceneDocument, SceneObject, create_default_scene, empty_object_tracks, export_character_to_taunt_entry
from app.universal_glb import LoadedAsset
from modkit import ModError
from tools import rig_engine, taunt_heroes
from tools import taunt_studio_pipeline as pipe

KEPT = ("id", "subtitle", "badge", "camera_distance", "hide_props", "per_hero")


def as_scene(manifest: dict[str, Any], t: dict[str, Any], load: Callable[[str], tuple[dict[str, Any], LoadedAsset]] | None = None) -> SceneDocument:
    """Everything of it as keys. Taunts made here come back whole; others are turned into keys first."""
    if t.get("scene"):
        scene = SceneDocument.from_dict(t["scene"])
        scene.name = t.get("title") or scene.name
        return scene
    scene = create_default_scene()
    o, bones = scene.get_active_hero(), None
    if load and taunt_heroes.made_on(t) != taunt_heroes.ABRAMS:
        hero, asset = load(taunt_heroes.made_on(t))
        o = scene.switch_active_hero(hero["model"], hero["name"], asset)
        bones = asset.skeleton.bone_dicts
    if t.get("source_type") == "studio_3d":
        tracks, fps, seconds = t.get("tracks") or {}, int(t.get("fps", 30)), float(t.get("duration", 2.0))
        scene.interpolation = str(t.get("interpolation", "smooth"))
    else:
        bones = bones or rig_engine.load_abrams_skeleton()
        fps, frames, warn = pipe.load_taunt_preview_frames(manifest, t, bones)
        if warn or len(frames) < 2:
            raise ModError(warn or "This taunt has no animation.")
        names = rig_engine.ANIMATABLE_BONES + [b["name"] for b in bones if b["name"].startswith("tail_")]
        tracks, seconds = rig_engine.bake_raw_frames_to_tracks(bones, frames, names, bool(t.get("looping"))), (len(frames) - 1) / fps
        scene.interpolation = "smooth"
    o.tracks = SceneObject.from_dict({"tracks": {**empty_object_tracks(), "pelvis_pos": tracks.get("pelvis_pos") or [], "bones": tracks.get("bones") or {},
                                              **({"bones_pos": tracks["bones_pos"]} if tracks.get("bones_pos") else {})}}).tracks
    scene.name, scene.fps, scene.duration, scene.looping = t.get("title") or "Taunt", fps, seconds, bool(t.get("looping"))
    if t.get("audio_import_path") and "audio_start" in t:
        scene.audio = {"file": t["audio_import_path"], "start": round(float(t["audio_start"]) * fps), "volume": float(t.get("audio_volume", 0.9))}
    return scene


def whose(parent: Any, manifest: dict[str, Any], taunt_id: str, hero: dict[str, Any],
          heroes: Callable[[], list[dict[str, Any]]]) -> tuple[str, list[str] | str] | None:
    """Before a scene with this hero goes over a taunt: (the taunt to replace or "", who gets it). None when the user stops."""
    old = next((t for t in manifest.get("taunts") or [] if t.get("id") == taunt_id), None) if taunt_id else None
    if old is None:
        return "", [hero["id"]]
    if taunt_heroes.made_on(old) == hero["id"]:
        return taunt_id, taunt_heroes.wanted(old)
    name, first = hero["name"], next((h["name"] for h in heroes() if h["id"] == taunt_heroes.made_on(old)), "another hero")
    had = taunt_heroes.wanted(old)
    options = [("too", f"For {name} too: everybody who has it gets these moves"), ("only", f"Only for {name}: the others don't have it any more"), ("new", "Keep the old one and save this as a new taunt")]
    if hero["id"] in taunt_heroes.OWN_BODY:
        options = options[1:]
    a = core.ask(parent, "Another hero", f"\"{old.get('title') or taunt_id}\" was made on {first}, and now {name} is in the scene.\nMake it for {name} too, or replace it?", options)
    if not a:
        return None
    if a == "too":
        return taunt_id, had if had == taunt_heroes.ALL or hero["id"] in had else [*had, hero["id"]]
    return "" if a == "new" else taunt_id, [hero["id"]]


def store(manifest: dict[str, Any], scene: SceneDocument, asset: LoadedAsset | None, title: str, taunt_id: str = "",
          hero: str = taunt_heroes.ABRAMS, heroes: list[str] | str | None = None) -> dict[str, Any]:
    """Put the scene on the wheel: over the taunt with this id, or as a new one. Returns the entry; saving is up to the caller."""
    entry = export_character_to_taunt_entry(scene, scene.get_active_hero(), asset, title)
    entry.update(scene=scene.to_dict(), hero=hero, heroes=[hero] if heroes is None else heroes)
    taunts = manifest.setdefault("taunts", [])
    at = next((i for i, t in enumerate(taunts) if t.get("id") == taunt_id), None) if taunt_id else None
    if at is None:
        taunts.append(entry)
        return entry
    old = taunts[at]
    entry.update({k: old[k] for k in KEPT if k in old})
    if entry["subtitle"] in ("Looping", "One-Shot"):
        entry["subtitle"] = "Looping" if scene.looping else "One-Shot"

    wheel = old.get("wheel_audio") if "audio_start" in old else {k: v for k, v in old.items() if k.startswith("audio_")}
    if wheel and scene.looping != bool(old.get("looping")) and wheel.get("audio_mode") in ("loop", "once"):
        wheel = {**wheel, "audio_mode": "loop" if scene.looping else "once"}
    if scene.audio and wheel:
        entry["wheel_audio"] = wheel
    elif not scene.audio and wheel:
        for k in [k for k in entry if k.startswith("audio_")]:
            del entry[k]
        entry.update(wheel)
    taunts[at] = entry
    return entry


def without_scene(t: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in t.items() if k != "scene"}
