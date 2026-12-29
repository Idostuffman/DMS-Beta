"""The list of taunts, the motion of each kind of taunt, animation files of other programs, and the taunts-only mod. `taunt_build` makes its files."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from tools import places
from typing import Any, Callable

import numpy as np

from tools import anim_core
import build_mod
import build_vdata_and_audio
import extract_abrams_skel
from tools import extract_tf2_taunts
import import_tf2_taunt
from tools import rig_engine
from tools import taunt_game

PROJECT_ROOT = places.HOME
MANIFEST_PATH = PROJECT_ROOT / "taunts_manifest.json"
IMPORTS_DIR = PROJECT_ROOT / "imports"
DIST_DIR = PROJECT_ROOT / "dist"

TF2_CLASSES = [
    ("heavy", "Heavy", "models/player/heavy_animations.mdl"),
    ("scout", "Scout", "models/player/scout_animations.mdl"),
    ("soldier", "Soldier", "models/player/soldier_animations.mdl"),
    ("demoman", "Demoman", "models/player/demo_animations.mdl"),
    ("pyro", "Pyro", "models/player/pyro_animations.mdl"),
    ("engineer", "Engineer", "models/player/engineer_animations.mdl"),
    ("medic", "Medic", "models/player/medic_animations.mdl"),
    ("sniper", "Sniper", "models/player/sniper_animations.mdl"),
    ("spy", "Spy", "models/player/spy_animations.mdl"),
]

POSE_PRESETS: dict[str, dict[str, Any]] = {
    "victory_cheer": {
        "title": "Victory Cheer",
        "subtitle": "Fist Pump",
        "badge": "YES!",
        "looping": False,
        "duration": 2.4,
        "fps": 30,
        "keyframes": [
            {"t": 0.0, "pelvis_z": 0.0, "spine_pitch": 0.0, "spine_yaw": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "arm_l_raise": 0.0, "arm_r_raise": 0.0, "arm_l_swing": 0.0, "arm_r_swing": 0.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 0.0},
            {"t": 0.45, "pelvis_z": -4.0, "spine_pitch": 8.0, "spine_yaw": -6.0, "head_pitch": -10.0, "head_yaw": 0.0, "arm_l_raise": 35.0, "arm_r_raise": 45.0, "arm_l_swing": 10.0, "arm_r_swing": 15.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 12.0},
            {"t": 0.9, "pelvis_z": 3.0, "spine_pitch": -12.0, "spine_yaw": 0.0, "head_pitch": -22.0, "head_yaw": 0.0, "arm_l_raise": 135.0, "arm_r_raise": 145.0, "arm_l_swing": -15.0, "arm_r_swing": -15.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 22.0},
            {"t": 1.65, "pelvis_z": 1.0, "spine_pitch": -8.0, "spine_yaw": 8.0, "head_pitch": -18.0, "head_yaw": 8.0, "arm_l_raise": 125.0, "arm_r_raise": 135.0, "arm_l_swing": -10.0, "arm_r_swing": -10.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 18.0},
            {"t": 2.4, "pelvis_z": 0.0, "spine_pitch": 0.0, "spine_yaw": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "arm_l_raise": 0.0, "arm_r_raise": 0.0, "arm_l_swing": 0.0, "arm_r_swing": 0.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 0.0},
        ],
    },
    "friendly_wave": {
        "title": "Friendly Wave",
        "subtitle": "Greeting",
        "badge": "HI",
        "looping": False,
        "duration": 2.2,
        "fps": 30,
        "keyframes": [
            {"t": 0.0, "pelvis_z": 0.0, "spine_pitch": 0.0, "spine_yaw": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "arm_l_raise": 0.0, "arm_r_raise": 0.0, "arm_l_swing": 0.0, "arm_r_swing": 0.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 0.0},
            {"t": 0.4, "pelvis_z": 0.0, "spine_pitch": -4.0, "spine_yaw": 6.0, "head_pitch": -5.0, "head_yaw": -6.0, "arm_l_raise": 10.0, "arm_r_raise": 125.0, "arm_l_swing": 0.0, "arm_r_swing": -25.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 8.0},
            {"t": 0.85, "pelvis_z": 0.0, "spine_pitch": -4.0, "spine_yaw": 6.0, "head_pitch": -5.0, "head_yaw": 6.0, "arm_l_raise": 10.0, "arm_r_raise": 135.0, "arm_l_swing": 0.0, "arm_r_swing": 22.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 10.0},
            {"t": 1.3, "pelvis_z": 0.0, "spine_pitch": -4.0, "spine_yaw": 6.0, "head_pitch": -5.0, "head_yaw": -6.0, "arm_l_raise": 10.0, "arm_r_raise": 125.0, "arm_l_swing": 0.0, "arm_r_swing": -25.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 8.0},
            {"t": 2.2, "pelvis_z": 0.0, "spine_pitch": 0.0, "spine_yaw": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "arm_l_raise": 0.0, "arm_r_raise": 0.0, "arm_l_swing": 0.0, "arm_r_swing": 0.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 0.0},
        ],
    },
    "squat_dance": {
        "title": "Squat Dance",
        "subtitle": "Looping",
        "badge": "DANCE",
        "looping": True,
        "duration": 1.2,
        "fps": 30,
        "keyframes": [
            {"t": 0.0, "pelvis_z": -10.0, "spine_pitch": 8.0, "spine_yaw": -10.0, "head_pitch": -5.0, "head_yaw": 10.0, "arm_l_raise": 55.0, "arm_r_raise": 55.0, "arm_l_swing": 45.0, "arm_r_swing": 45.0, "leg_l_kick": 55.0, "leg_r_kick": -5.0, "jaw": 8.0},
            {"t": 0.3, "pelvis_z": -16.0, "spine_pitch": 12.0, "spine_yaw": 0.0, "head_pitch": -8.0, "head_yaw": 0.0, "arm_l_raise": 60.0, "arm_r_raise": 60.0, "arm_l_swing": 50.0, "arm_r_swing": 50.0, "leg_l_kick": 15.0, "leg_r_kick": 15.0, "jaw": 12.0},
            {"t": 0.6, "pelvis_z": -10.0, "spine_pitch": 8.0, "spine_yaw": 10.0, "head_pitch": -5.0, "head_yaw": -10.0, "arm_l_raise": 55.0, "arm_r_raise": 55.0, "arm_l_swing": 45.0, "arm_r_swing": 45.0, "leg_l_kick": -5.0, "leg_r_kick": 55.0, "jaw": 8.0},
            {"t": 0.9, "pelvis_z": -16.0, "spine_pitch": 12.0, "spine_yaw": 0.0, "head_pitch": -8.0, "head_yaw": 0.0, "arm_l_raise": 60.0, "arm_r_raise": 60.0, "arm_l_swing": 50.0, "arm_r_swing": 50.0, "leg_l_kick": 15.0, "leg_r_kick": 15.0, "jaw": 12.0},
            {"t": 1.2, "pelvis_z": -10.0, "spine_pitch": 8.0, "spine_yaw": -10.0, "head_pitch": -5.0, "head_yaw": 10.0, "arm_l_raise": 55.0, "arm_r_raise": 55.0, "arm_l_swing": 45.0, "arm_r_swing": 45.0, "leg_l_kick": 55.0, "leg_r_kick": -5.0, "jaw": 8.0},
        ],
    },
    "headbang": {
        "title": "Headbang",
        "subtitle": "Looping",
        "badge": "ROCK",
        "looping": True,
        "duration": 0.8,
        "fps": 30,
        "keyframes": [
            {"t": 0.0, "pelvis_z": -2.0, "spine_pitch": -6.0, "spine_yaw": 0.0, "head_pitch": -18.0, "head_yaw": 0.0, "arm_l_raise": 45.0, "arm_r_raise": 45.0, "arm_l_swing": 25.0, "arm_r_swing": 25.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 15.0},
            {"t": 0.4, "pelvis_z": -6.0, "spine_pitch": 22.0, "spine_yaw": 0.0, "head_pitch": 32.0, "head_yaw": 0.0, "arm_l_raise": 35.0, "arm_r_raise": 35.0, "arm_l_swing": 15.0, "arm_r_swing": 15.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 22.0},
            {"t": 0.8, "pelvis_z": -2.0, "spine_pitch": -6.0, "spine_yaw": 0.0, "head_pitch": -18.0, "head_yaw": 0.0, "arm_l_raise": 45.0, "arm_r_raise": 45.0, "arm_l_swing": 25.0, "arm_r_swing": 25.0, "leg_l_kick": 0.0, "leg_r_kick": 0.0, "jaw": 15.0},
        ],
    },
}


def auto_detect_paths() -> dict[str, str]:
    from tools import steam
    games = [lib / "steamapps" / "common" for lib in steam.libraries()]
    deadlock_candidates = [g / "Deadlock" / "game" / "citadel" for g in games]
    csdk_candidates = [places.PROGRAM.parent / "Reduced_CSDK_13", Path.home() / "Desktop" / "Modding" / "Reduced_CSDK_13", Path.home() / "Desktop" / "Reduced_CSDK_13", Path.home() / "Downloads" / "Reduced_CSDK_13"]
    tf2_candidates = [g / "Team Fortress 2" / "tf" for g in games]
    number = lambda p: [int(x) for x in re.findall(r"\d+", p.parent.name)]  # noqa: E731
    blender_candidates = sorted(Path(r"C:\Program Files\Blender Foundation").glob("Blender */blender.exe"), key=number, reverse=True)
    blender_candidates += [g / "Blender" / "blender.exe" for g in games]
    dl = next((str(p) for p in deadlock_candidates if (p / "pak01_dir.vpk").exists()), str(deadlock_candidates[0]))
    csdk = next((str(p) for p in csdk_candidates if (p / "game" / "bin" / "win64" / "resourcecompiler.exe").exists()), str(csdk_candidates[0]))
    tf2 = next((str(p) for p in tf2_candidates if (p / "tf2_misc_dir.vpk").exists()), str(tf2_candidates[0]))
    blender = next((str(p) for p in blender_candidates if p.exists()), shutil.which("blender") or "")
    return {
        "deadlock_citadel_dir": dl,
        "csdk_root_dir": csdk,
        "tf2_dir": tf2,
        "blender_exe": blender,
    }


def right_folder(key: str, path: str) -> str:
    """The folder that is meant when the one above or below it was picked."""
    marks = {"deadlock_citadel_dir": ("pak01_dir.vpk", ("game/citadel", "citadel", "Deadlock/game/citadel", "steamapps/common/Deadlock/game/citadel")),
             "csdk_root_dir": ("game/bin/win64/resourcecompiler.exe", ("Reduced_CSDK_13",)),
             "tf2_dir": ("tf2_misc_dir.vpk", ("tf", "Team Fortress 2/tf", "steamapps/common/Team Fortress 2/tf"))}
    if key not in marks or not path.strip():
        return path
    mark, below = marks[key]
    p = Path(path.strip().strip('"'))
    for q in (p, *(p / b for b in below), *list(p.parents)[:4], *(u / b for u in list(p.parents)[:2] for b in below)):
        if (q / mark).is_file():
            return str(q)
    return path


def default_manifest() -> dict[str, Any]:
    paths = auto_detect_paths()
    return {
        "version": 1,
        "hero": "abrams",
        "vpk_slot": 50,
        "paths": paths,
        "taunts": [
            {
                "id": "laugh",
                "title": "Laughing Taunt",
                "subtitle": "Schadenfreude",
                "badge": "HAHA",
                "looping": False,
                "duration": 5.0,
                "hide_props": True,
                "camera_distance": 75.0,
                "source_type": "tf2_mdl",
                "tf2_mdl": "models/player/heavy_animations.mdl",
                "tf2_anim": "@layer_taunt_laugh",
                "add_laugh_jaw": True,
                "audio_mode": "random",
                "audio_tf2_sources": [
                    "tf2_vo:sound/vo/heavy_laughlong01.mp3",
                    "tf2_vo:sound/vo/heavy_laugherbigsnort01.mp3",
                    "tf2_vo:sound/vo/heavy_laughterbig04.mp3",
                ],
                "audio_volume": 0.92,
            },
            {
                "id": "kazotsky",
                "title": "Kazotsky Kick",
                "subtitle": "Looping",
                "badge": "DANCE",
                "looping": True,
                "duration": 16.5333,
                "hide_props": True,
                "camera_distance": 75.0,
                "source_type": "tf2_mdl",
                "tf2_mdl": "models/player/heavy_animations.mdl",
                "tf2_anim": "@taunt_russian",
                "add_laugh_jaw": False,
                "audio_mode": "loop",
                "audio_tf2_sources": [
                    "tf2_misc:sound/music/cossack_sandvich.wav",
                ],
                "audio_volume": 0.85,
            },
        ],
    }


def write_safely(path: Path, text: str) -> None:
    """The old file stays whole until the new one is complete."""
    import modkit
    modkit.save_bytes(path, text.encode("utf-8"))


def _backup() -> Path:
    return MANIFEST_PATH.with_name(MANIFEST_PATH.name + ".bak")


def _read_manifest(path: Path) -> dict[str, Any] | None:
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    return m if isinstance(m, dict) and isinstance(m.get("paths"), dict) else None


def load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists() and not _backup().exists():
        m = default_manifest()
        save_manifest(m)
        return m
    m = _read_manifest(MANIFEST_PATH) or _read_manifest(_backup())
    if m is None:
        raise RuntimeError(f"{MANIFEST_PATH.name} is damaged, and so is its backup.\nIt holds your taunts and folders. Rename it to start with an empty list: {MANIFEST_PATH}")
    return m


def save_manifest(manifest: dict[str, Any]) -> dict[str, Any]:

    seen: set[str] = set()
    for t in manifest.get("taunts", []):
        raw_id = re.sub(r"[^a-z0-9_]+", "_", str(t.get("id", "taunt")).lower()).strip("_") or "taunt"
        tid = raw_id
        n = 2
        while tid in seen:
            tid = f"{raw_id}_{n}"
            n += 1
        seen.add(tid)
        t["id"] = tid
    if _read_manifest(MANIFEST_PATH):
        write_safely(_backup(), MANIFEST_PATH.read_text(encoding="utf-8"))
    elif MANIFEST_PATH.exists():
        shutil.copy2(MANIFEST_PATH, MANIFEST_PATH.with_name(MANIFEST_PATH.name + ".damaged"))
    write_safely(MANIFEST_PATH, json.dumps(manifest, indent=2))
    return manifest


def check_paths_health(manifest: dict[str, Any]) -> dict[str, Any]:
    p = manifest.get("paths", {})
    dl = Path(p.get("deadlock_citadel_dir", ""))
    csdk = Path(p.get("csdk_root_dir", ""))
    tf2 = Path(p.get("tf2_dir", ""))
    blender = p.get("blender_exe", "")
    return {
        "deadlock_ok": (dl / "pak01_dir.vpk").exists(),
        "csdk_ok": (csdk / "game" / "bin" / "win64" / "resourcecompiler.exe").exists(),
        "tf2_ok": (tf2 / "tf2_misc_dir.vpk").exists(),
        "blender_ok": bool(blender and Path(blender).exists()),
        "paint_ok": (paint := p.get("paint_exe", "")) == "Windows default" or bool(paint) and os.path.lexists(paint),
        "node_ok": shutil.which("node") is not None,
    }


def _apply_path_overrides(manifest: dict[str, Any]) -> None:
    p = manifest.get("paths", {})
    dl = Path(p["deadlock_citadel_dir"])
    csdk = Path(p["csdk_root_dir"])
    tf2 = Path(p.get("tf2_dir", ""))

    extract_abrams_skel.DEADLOCK_CITADEL = dl
    extract_abrams_skel.CSDK_ROOT = csdk
    extract_abrams_skel.CSDK_GAME_CITADEL = csdk / "game" / "citadel"
    extract_abrams_skel.RESOURCEINFO = csdk / "game" / "bin" / "win64" / "resourceinfo.exe"
    extract_abrams_skel.RESOURCECOMPILER = csdk / "game" / "bin" / "win64" / "resourcecompiler.exe"

    build_vdata_and_audio.DEADLOCK_CITADEL = dl
    build_vdata_and_audio.CSDK_GAME_CITADEL = csdk / "game" / "citadel"
    build_vdata_and_audio.RESOURCEINFO = csdk / "game" / "bin" / "win64" / "resourceinfo.exe"

    build_mod.CSDK_ROOT = csdk
    build_mod.CSDK_GAME_CITADEL = csdk / "game" / "citadel"
    build_mod.CSDK_ADDON_CONTENT = csdk / "content" / "citadel_addons" / "deadlock_taunt_mod"
    build_mod.CSDK_ADDON_GAME = csdk / "game" / "citadel_addons" / "deadlock_taunt_mod"
    build_mod.RESOURCECOMPILER = csdk / "game" / "bin" / "win64" / "resourcecompiler.exe"
    build_mod.RESOURCEINFO = csdk / "game" / "bin" / "win64" / "resourceinfo.exe"

    if tf2:
        extract_tf2_taunts.TF2_DIR = tf2


def list_tf2_classes(tf2_dir: str) -> list[dict[str, str]]:
    tf2 = Path(tf2_dir)
    if not (tf2 / "tf2_misc_dir.vpk").exists():
        return []
    _, entries = extract_tf2_taunts.load_vpk_index(tf2 / "tf2_misc_dir.vpk")
    out = []
    for cid, label, mdl in TF2_CLASSES:
        if mdl in entries:
            out.append({"id": cid, "label": label, "mdl": mdl})
    return out


def list_tf2_anims(tf2_dir: str, mdl_rel: str) -> list[dict[str, Any]]:
    tf2 = Path(tf2_dir)
    vpk = tf2 / "tf2_misc_dir.vpk"
    if not vpk.exists():
        return []
    off, entries = extract_tf2_taunts.load_vpk_index(vpk)
    if mdl_rel not in entries:
        return []
    return extract_tf2_taunts.full_animations(extract_tf2_taunts.read_vpk_entry(vpk, off, entries[mdl_rel]))


def list_tf2_sounds(tf2_dir: str, query: str = "", limit: int = 80) -> list[dict[str, str]]:
    tf2 = Path(tf2_dir)
    q = query.strip().lower()
    results: list[dict[str, str]] = []
    for prefix, vpk_name in [("tf2_vo", "tf2_sound_vo_english_dir.vpk"), ("tf2_misc", "tf2_sound_misc_dir.vpk")]:
        vpk = tf2 / vpk_name
        if not vpk.exists():
            continue
        _, entries = extract_tf2_taunts.load_vpk_index(vpk)
        for k in sorted(entries):
            if not (k.endswith(".mp3") or k.endswith(".wav")):
                continue
            if q and q not in k.lower():
                continue
            if not q and not any(w in k.lower() for w in ("laugh", "taunt", "cossack", "conga", "dance", "cheer")):
                continue
            results.append({"id": f"{prefix}:{k}", "label": f"[{prefix}] {k}"})
            if len(results) >= limit:
                return results
    return results


def synthesize_pose_frames(a_bones: list[dict], taunt: dict[str, Any]) -> tuple[int, list[dict[str, tuple[list[float], list[float]]]]]:
    """Legacy slider-based taunts: converted to bone tracks, then synthesized like any studio clip."""
    keyed = {**taunt, "keyframes": taunt.get("keyframes") or POSE_PRESETS["victory_cheer"]["keyframes"]}
    return synthesize_studio_3d_frames(a_bones, {**keyed, "tracks": rig_engine.pose_creator_to_tracks(keyed)})


def synthesize_studio_3d_frames(
    a_bones: list[dict],
    taunt: dict[str, Any],
) -> tuple[int, list[dict[str, tuple[list[float], list[float]]]]]:
    """Evaluate a studio clip with exactly the same curves the editor previews."""
    fps = int(taunt.get("fps", 30))
    last = max(2, int(round(float(taunt.get("duration", 2.0)) * fps)))
    looping = bool(taunt.get("looping", False))
    lp, lq = anim_core.tracks_to_local(
        a_bones, taunt.get("tracks") or {}, last + 1, str(taunt.get("interpolation", "smooth")), float(last) if looping else None
    )
    if looping and (taunt.get("base") or {}).get("bones"):
        body = np.isin([b["name"] for b in a_bones], taunt["base"]["bones"])
        if not anim_core.loop_meets(lp[0], lq[0], lp[-1], lq[-1], body):
            lp, lq = anim_core.close_loop(lp, lq)
    return fps, extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, bool(taunt.get("hide_props", True)))


_MIXAMO_MAP = {
    "Hips": "pelvis", "Spine": "spine_0", "Spine1": "spine_1", "Spine2": "spine_3", "Neck": "neck_0", "Head": "head",
    **{f"{long}{src}": f"{dst}_{s}" for long, s in (("Left", "L"), ("Right", "R")) for src, dst in {
        "Shoulder": "clavicle", "Arm": "arm_upper", "ForeArm": "arm_lower", "Hand": "hand",
        "UpLeg": "leg_upper", "Leg": "leg_lower", "Foot": "ankle", "ToeBase": "ball"}.items()},
    **{f"{long}Hand{f.title()}{j + 1}": f"finger_{f}_{j}_{s}" for long, s in (("Left", "L"), ("Right", "R"))
       for f in ("thumb", "index", "middle", "ring", "pinky") for j in range(3)},
}


_MMD_MAP = {
    "センター": "pelvis", "下半身": "pelvis", "上半身": "spine_0", "上半身2": "spine_2", "首": "neck_0", "頭": "head",
    "左肩": "clavicle_L", "左腕": "arm_upper_L", "左ひじ": "arm_lower_L", "左手首": "hand_L",
    "右肩": "clavicle_R", "右腕": "arm_upper_R", "右ひじ": "arm_lower_R", "右手首": "hand_R",
    "左足": "leg_upper_L", "左ひざ": "leg_lower_L", "左足首": "ankle_L", "左つま先": "ball_L",
    "右足": "leg_upper_R", "右ひざ": "leg_lower_R", "右足首": "ankle_R", "右つま先": "ball_R",
    **{f"{side}{jp}{j + 1}": f"finger_{en}_{j}_{s}"
       for side, s in (("左", "L"), ("右", "R"))
       for jp, en in (("親指", "thumb"), ("人指", "index"), ("中指", "middle"), ("薬指", "ring"), ("小指", "pinky"))
       for j in range(3)},
}


_VRM_RIGIFY_MAP = {
    "J_Bip_C_Hips": "pelvis", "J_Bip_C_Spine": "spine_0", "J_Bip_C_Chest": "spine_1", "J_Bip_C_UpperChest": "spine_3",
    "J_Bip_C_Neck": "neck_0", "J_Bip_C_Head": "head",
    **{f"J_Bip_{s}_{src}": f"{dst}_{s}" for s in "LR" for src, dst in {
        "Shoulder": "clavicle", "UpperArm": "arm_upper", "LowerArm": "arm_lower", "Hand": "hand",
        "UpperLeg": "leg_upper", "LowerLeg": "leg_lower", "Foot": "ankle", "ToeBase": "ball"}.items()},
    **{f"J_Bip_{s}_{f.title()}{j + 1}": f"finger_{f}_{j}_{s}" for s in "LR"
       for f in ("thumb", "index", "middle", "ring", "pinky") for j in range(3)},
    "DEF-spine": "pelvis", "DEF-spine.001": "spine_0", "DEF-spine.002": "spine_1", "DEF-spine.003": "spine_3",
    "DEF-spine.004": "neck_0", "DEF-spine.006": "head",
    **{f"DEF-{src}.{s}": f"{dst}_{s}" for s in "LR" for src, dst in {
        "shoulder": "clavicle", "upper_arm": "arm_upper", "forearm": "arm_lower", "hand": "hand",
        "thigh": "leg_upper", "shin": "leg_lower", "foot": "ankle", "toe": "ball"}.items()},
    **{f"DEF-f_{f}.0{j + 1}.{s}": f"finger_{f}_{j}_{s}" for s in "LR"
       for f in ("index", "middle", "ring", "pinky") for j in range(3)},
    **{f"DEF-thumb.0{j + 1}.{s}": f"finger_thumb_{j}_{s}" for s in "LR" for j in range(3)},
}


_CORE = ("pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R")

_WORDS = {word: bone for bone, words in {
    "pelvis": "hips hip pelvis", "spine": "spine chest upperchest torso waist abdomen", "neck": "neck", "head": "head",
    "clavicle": "clavicle shoulder collar collarbone", "arm_upper": "arm upperarm uparm armupper bicep biceps", "arm_lower": "forearm lowerarm lowarm armlower elbow", "hand": "hand wrist",
    "leg_upper": "upleg upperleg thigh legupper", "leg_lower": "leg lowerleg lowleg leglower calf shin knee", "ankle": "foot ankle", "ball": "toe toes toebase ball",
    **{f"finger_{f}": " ".join(p + w for p in ("", "hand", "finger", "f") for w in ws) for f, ws in
       {"thumb": ("thumb",), "index": ("index",), "middle": ("middle", "mid"), "ring": ("ring",), "pinky": ("pinky", "little")}.items()},
    "finger": "finger"}.items() for word in words.split()}
_HELPERS = {"twist", "roll", "ik", "fk", "pole", "end", "nub", "tip", "ctrl", "control", "target", "mch", "org", "share", "helper", "corrective", "socket", "metacarpal", "meta", "palm", "top", "upv"}


def _guess_bone_map(names: list[str], parents: list[int] | None = None) -> dict[str, int]:
    """Find a human skeleton by the words in its bone names. parents: only for telling the joints of one limb from other bones of its name."""

    def chain(ids: list[int]) -> list[int]:
        """The bones that hang one below the other, from the first on."""
        if parents is None:
            return ids
        line = ids[:1]
        for i in ids[1:]:
            j = parents[i]
            while j >= 0 and j != line[-1]:
                j = parents[j]
            if j >= 0:
                line.append(i)
        return line

    found: dict[tuple[str, str], list[int]] = {}
    for i, name in enumerate(names):
        clean = re.sub(r"^.*[:|]", "", name)
        clean = re.sub(r"^(ValveBiped|Bip\d*|Biped\d*|J_(Bip|Sec|Adj)|CC_Base|DEF|Character\d*|jnt|bn|b)[_ .-]+", "", clean, flags=re.I)
        parts = [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", clean)]
        side = next(("LR"[k] for k, w in enumerate((("l", "left"), ("r", "right"))) if set(w) & set(parts)), "")
        words = [w for w in parts if w not in ("l", "r", "c", "left", "right", "center", "jnt", "joint", "bone", "stretch", "x") and not w.isdigit()]
        bone = None if _HELPERS & set(words) else "pelvis" if parts == ["root", "x"] else _WORDS.get("".join(words))
        if bone == "pelvis" and side:
            bone = "hip"
        if bone == "finger":
            num = next((w for w in parts if w.isdigit()), "")
            bone = f"finger_{('thumb', 'index', 'middle', 'ring', 'pinky')[int(num[0])]}" if num and num[0] in "01234" else None
        if bone and (bool(side) or bone in ("pelvis", "spine", "neck", "head")):
            found.setdefault((bone, side), []).append(i)
    word = lambda i: re.sub(r"[^a-z]", "", names[i].lower())  # noqa: E731
    for s in "LR":
        if ("arm_upper", s) not in found and ("arm_lower", s) in found and ("clavicle", s) in found:
            found["arm_upper", s] = found.pop(("clavicle", s))[-1:]
        low = chain(found.get(("leg_lower", s), []))
        if ("leg_upper", s) not in found and len(low) > 1 and "leg" in word(low[0]):
            found["leg_upper", s], found["leg_lower", s] = low[:1], low[1:]
            for bone, i in zip(("ankle", "ball"), low[2:] if all("leg" in word(i) for i in low) else []):
                found.setdefault((bone, s), [i])
        arm = chain(found.get(("arm_upper", s), []))
        if ("arm_lower", s) not in found and len(arm) > 1:
            found["arm_upper", s], found["arm_lower", s] = arm[:1], arm[1:2]
            if arm[2:]:
                found.setdefault(("hand", s), arm[2:3])
        if hip := found.pop(("hip", s), []):
            found.setdefault(("leg_upper", s), hip)
    spine = found.pop(("spine", ""), [])
    if ("pelvis", "") not in found and spine:
        found["pelvis", ""] = [spine.pop(0)]
        if ("head", "") not in found and len(spine) >= 5:
            found["head", ""] = [spine.pop()]
            found["neck", ""] = spine[3:]
            spine = spine[:3]
    out = {}
    for (bone, s), ids in found.items():
        tail = f"_{s}" if s else ""
        if bone.startswith("finger"):
            out.update({f"{bone}_{j}{tail}": i for j, i in enumerate(ids[:3])})
        else:
            out[("neck_0" if bone == "neck" else bone) + tail] = ids[0]
    for i, k in zip(spine, {1: (1,), 2: (0, 3), 3: (0, 1, 3)}.get(len(spine), range(4))):
        out[f"spine_{k}"] = i
    if len(spine) > 4:
        out["spine_3"] = spine[-1]
    return out


def _resolve_bone_map(src_names: list[str], a_names: set[str], used: set[int] | None = None, parents: list[int] | None = None) -> dict[str, int]:
    """Map hero bone -> source bone index for TF2, Mixamo or native Deadlock rigs, or any rig with recognisable names."""
    table = {**anim_core.TF2_BODY, **anim_core.TF2_FINGERS, **_MIXAMO_MAP, **_MMD_MAP, **_VRM_RIGIFY_MAP}
    out: dict[str, int] = {}
    for i, name in enumerate(src_names):
        clean = re.sub(r"^(.*[:|])?(mixamorig\d*_|ValveBiped\.)?|\.\d{3}$", "", name)
        dst = clean if clean in a_names else table.get(name) or table.get(clean)
        if dst in a_names:
            out.setdefault(dst, i)
    if not all(n in out for n in _CORE):
        every = range(len(src_names))
        for some in ([i for i in every if used and i in used], [i for i in every if src_names[i].startswith("DEF-")], list(every)):
            at = {i: k for k, i in enumerate(some)}
            up = None
            if parents is not None:
                up = []
                for i in some:
                    while (i := parents[i]) >= 0 and i not in at:
                        pass
                    up.append(at.get(i, -1))
            guess = {n: some[k] for n, k in _guess_bone_map([src_names[i] for i in some], up).items() if n in a_names}
            if all(n in guess for n in _CORE):
                return guess
    return out


def _retarget_import(ref_p, ref_q, wp, wq, names: list[str], a_bones: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    pairs = _resolve_bone_map(names, {b["name"] for b in a_bones})
    if any(n not in pairs for n in _CORE if n in {b["name"] for b in a_bones}):
        raise RuntimeError("The bones in this animation don't look like a person this editor knows, so it can't be put on a hero.\n"
                           "Use an animation made for a Mixamo, Deadlock, Unreal, Unity or Team Fortress 2 character.")
    turn = anim_core.upright(ref_p, pairs)
    ref_p, wp = anim_core.qrot(turn, ref_p), anim_core.qrot(turn, wp)
    if "ankle_L" in pairs and "ankle_R" in pairs:
        c = (ref_p[pairs["ankle_L"]] + ref_p[pairs["ankle_R"]]) * np.array([0.5, 0.5, 0.0])
        ref_p, wp = ref_p - c, wp - c
    return anim_core.retarget_world(ref_p, anim_core.qmul(turn, ref_q), wp, anim_core.qmul(turn, wq), pairs, a_bones)


def _import_smd_frames(
    smd_path: Path, a_bones: list[dict], hide_props: bool, looping: bool = False, on_spot: float = 0, found: dict[str, Any] | None = None,
) -> list[dict[str, tuple[list[float], list[float]]]]:
    try:
        nodes, smd_frames = import_tf2_taunt.parse_smd_animation(smd_path)
        parents = import_tf2_taunt.parse_smd_parents(smd_path)
    except (ValueError, IndexError):
        raise RuntimeError(f"{smd_path.name} is damaged. Export it again.") from None
    if not smd_frames or not nodes:
        raise RuntimeError(f"{smd_path.name} has no animation in it. Export it again as an animation (sequence) SMD.")
    ids = sorted(nodes)
    slot = {sid: i for i, sid in enumerate(ids)}
    names = [nodes[sid] for sid in ids]

    pos = np.zeros((len(smd_frames), len(ids), 3))
    ang = np.zeros((len(smd_frames), len(ids), 3))
    for f, fr in enumerate(smd_frames):
        if f:
            pos[f], ang[f] = pos[f - 1], ang[f - 1]
        for sid, (p, r) in fr.items():
            if sid in slot:
                pos[f, slot[sid]], ang[f, slot[sid]] = p, r
    quat = anim_core.euler_to_q(ang)
    rig = anim_core.rig_for(a_bones)

    own = "pelvis" in names and "arm_upper_L" in names
    if own:
        lp = np.repeat(rig.pos[None], len(pos), axis=0)
        lq = np.repeat(rig.rot[None], len(pos), axis=0)
        for i, n in enumerate(names):
            if n in rig.idx:
                lq[:, rig.idx[n]] = quat[:, i]
                if n == "pelvis":
                    lp[:, rig.idx[n]] = pos[:, i]
        for top in anim_core.props_off_root(rig):
            for k in (k for k in range(rig.n) if anim_core.under(rig, k, top)):
                lq[:, k] = rig.rot[k]
        hung = [t for t in anim_core.props_of(rig) if t not in anim_core.props_off_root(rig)]
        for top in hung if found is not None else ():
            bones = {k: names.index(rig.names[k]) for k in range(rig.n) if anim_core.under(rig, k, top) and rig.names[k] in names}
            if any(anim_core.qangle(quat[:, i], rig.rot[k]).max() > 0.05 or np.abs(pos[:, i] - rig.pos[k]).max() > 1e-3 for k, i in bones.items()):
                for k, i in bones.items():
                    lp[:, k] = pos[:, i]
                found.setdefault("exact", []).extend(rig.names[k] for k in bones)
    else:
        src = anim_core.Rig([{"name": n, "parent": slot.get(parents.get(sid, -1), -1), "pos": pos[0, i], "rot": quat[0, i]}
                             for i, (sid, n) in enumerate(zip(ids, names))])

        lp, lq = _retarget_import(src.rest_wp, src.rest_wq, *src.fk(pos, quat), names, a_bones)
        step = anim_core.qangle(lq[:-1], lq[1:]).max(1)
        if len(lq) > 4 and step[0] > 15 and step[0] > 3 * np.percentile(step[1:], 95):
            lp, lq = lp[1:], lq[1:]
    lp, lq = _in_place(rig, lp, lq, looping, on_spot, found)
    if found is not None:
        found["own"] = own
    lq = _own_body(rig, lq)
    if not own or hide_props or found is None:
        return extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, hide_props)
    lp, lq = anim_core.frames_to_arrays(a_bones, extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, False))
    props = _smd_props(rig, names, [slot.get(parents.get(sid, -1), -1) for sid in ids], pos, quat, lp, lq)
    if looping and props:
        lp, lq = anim_core.close_loop(lp, lq)
    found["props"] = props
    return anim_core.arrays_to_frames(a_bones, lp, lq)


def _smd_props(rig: anim_core.Rig, names: list[str], parents: list[int], pos: np.ndarray, quat: np.ndarray, lp: np.ndarray, lq: np.ndarray) -> list[str]:
    """Guns that hang off the root and lie in a hand in an SMD made on the hero's own skeleton go along with that hand as they do there. One that was"""
    qmul, qconj, qrot = anim_core.qmul, anim_core.qconj, anim_core.qrot
    src = anim_core.Rig([{"name": n, "parent": parents[i], "pos": pos[0, i], "rot": quat[0, i]} for i, n in enumerate(names)])
    wp, wq = src.fk(pos, quat)
    at = {rig.idx[n]: i for i, n in enumerate(names) if n in rig.idx}
    hands = [rig.idx[h] for h in ("hand_R", "hand_L") if rig.idx.get(h) in at]
    out = []
    for top in anim_core.props_off_root(rig):
        bones = [k for k in range(rig.n) if anim_core.under(rig, k, top)]
        have = [k for k in bones if k in at]
        if top not in at or not hands:
            continue
        if all(np.abs(pos[:, at[k]] - rig.pos[k]).max() < 0.5 and anim_core.qangle(quat[:, at[k]], rig.rot[k]).max() < 2 for k in have):
            continue
        main = anim_core.carrier(rig, top)
        main = main if main in at else top
        gap = {h: np.linalg.norm(wp[:, at[main]] - wp[:, at[h]], axis=1) for h in hands}
        h = min(hands, key=lambda h: gap[h].mean())  # noqa: B023
        if gap[h].min() >= 16:
            continue
        n = min(len(lp), len(wp))
        gp, gq = rig.fk(lp, lq)
        inv = qconj(wq[:n, at[h]])
        for k in bones:
            pa = int(rig.parent[k])
            if k in at:
                p, q = gp[:, h] + qrot(gq[:, h], qrot(inv, wp[:n, at[k]] - wp[:n, at[h]])), qmul(gq[:, h], qmul(inv, wq[:n, at[k]]))
                back = qconj(gq[:, pa])
                lp[:, k], lq[:, k] = qrot(back, p - gp[:, pa]), anim_core.qnorm(qmul(back, q))
            gp[:, k], gq[:, k] = gp[:, pa] + qrot(gq[:, pa], lp[:, k]), qmul(gq[:, pa], lq[:, k])
        out.append(rig.names[top])
    return out


WALK, FAR = 12, 40


def _in_place(rig: anim_core.Rig, lp: np.ndarray, lq: np.ndarray, looping: bool, on_spot: float, found: dict[str, Any] | None) -> tuple[np.ndarray, np.ndarray]:
    def way(p: np.ndarray) -> float:
        i = rig.idx.get("pelvis")
        return float(np.linalg.norm((p[-1, i] - p[0, i])[:2])) if i is not None else 0.0

    before = way(lp)
    lp = anim_core.on_the_spot(rig, lp, WALK if on_spot is True else on_spot) if on_spot else lp
    lp, lq = _finish_loop(rig, lp, lq) if looping else (lp, lq)
    if found is not None:
        found["way"] = before - way(lp)
    return lp, lq


def _finish_loop(rig: anim_core.Rig, lp: np.ndarray, lq: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Make the last frame equal the first. A walk that travels stays on the spot instead of jumping back."""
    if "pelvis" in rig.idx and len(lp) > 2:
        i = rig.idx["pelvis"]
        pa = rig.parent[i]
        root = rig.rest_wq[pa] if pa >= 0 else anim_core.IDENT
        gap = anim_core.qrot(root, lp[-1, i] - lp[0, i]) * np.array([1.0, 1.0, 0.0])
        if np.linalg.norm(gap) > 4.0:
            lp = np.array(lp)
            lp[:, i] -= np.linspace(0, 1, len(lp))[:, None] * anim_core.qrot(anim_core.qconj(root), gap)
    return anim_core.close_loop(lp, lq)


_BODY = re.compile(r"(pelvis|spine_\d|neck_0|head|(clavicle|(arm|leg)_(upper|lower)|hand|ankle|ball)_[LR])$")


def _own_body(rig: anim_core.Rig, lq: np.ndarray) -> np.ndarray:
    """A bone that sits exactly at rest counts as "not animated" and is filled in from the clip being replaced, e.g. a crouch."""
    lq = np.array(lq)
    fingers = {n: m[1].upper() for n in rig.idx if (m := re.search(r"(?:finger|thumb)\w*_([LR])$", n, re.I))}
    posed = {s for n, s in fingers.items() if anim_core.qangle(lq[:, rig.idx[n]], np.broadcast_to(rig.rot[rig.idx[n]], lq[:, 0].shape)).max() > 1.0}
    for n, i in rig.idx.items():
        if (_BODY.match(n) or fingers.get(n) in posed) and anim_core.qangle(lq[:, i], np.broadcast_to(rig.rot[i], lq[:, i].shape)).max() < 0.1:
            lq[:, i] = anim_core.qmul(lq[:, i], anim_core.qaxis([0.0, 0.0, 1.0], 0.2))
    return lq


def run_blender(blender: str, script: Path, *args: object) -> str:
    """Run a script in Blender without a window; returns everything it printed."""
    try:
        r = subprocess.run([blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(script), "--", *map(str, args)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
    except OSError as exc:
        return f"NOSTART {exc}"
    return r.stdout + r.stderr


def blender_problem(src: Path, log: str) -> str:
    """What the user can do about a file Blender would not open."""
    if "NOSTART" in log:
        return "Blender did not start. Check its path in Settings."
    if log == "TIMEOUT":
        return f"Reading {src.name} took too long. Open it in Blender, simplify it and export it as .glb."
    if m := re.search(r"Version (\d+) unsupported|(ASCII FBX)", log):
        return (f"{src.name} is {'a text (ASCII) FBX' if m[2] else 'a very old FBX'}, which can't be read. "
                "Export it again as a binary FBX (2014 or newer) or as .glb.")
    if "newer" in log and src.suffix.lower() == ".blend":
        return f"{src.name} was saved by a newer Blender. Update Blender, or export the file as .glb."
    return f"{src.name} is damaged or isn't really a {src.suffix.lower()} file. Open it in Blender and export it as .glb, then import that."


_FBX_DUMP = r"""
import bpy, json, sys
from mathutils import Matrix
src, out, fps, want = sys.argv[sys.argv.index("--") + 1:]
fps = float(fps)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps, sc.render.fps_base = 60, 1.0  # keys of GLB and BVH land on this; FBX and BLEND bring their own rate
ext = src.rsplit(".", 1)[-1].lower()
if ext == "blend": bpy.ops.wm.open_mainfile(filepath=src)
elif ext in ("glb", "gltf"): bpy.ops.import_scene.gltf(filepath=src)
elif ext == "bvh": bpy.ops.import_anim.bvh(filepath=src, axis_forward="-Z", axis_up="Y", update_scene_fps=False, use_fps_scale=True)
else: bpy.ops.import_scene.fbx(filepath=src)
sc = bpy.context.scene
rate = sc.render.fps / sc.render.fps_base
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
if not arms: raise SystemExit("NOARMATURE")

def curves(act):
    try: return [c for l in act.layers for s in l.strips for bag in s.channelbags for c in bag.fcurves]
    except AttributeError: return list(act.fcurves)

def moves(act, arm):  # this skeleton's bones that it animates
    return {c.data_path.split('"')[1] for c in curves(act) if c.data_path.startswith('pose.bones["')} & set(arm.pose.bones.keys())

def dump(want):
    best, keyed, named = None, None, {}
    for arm in arms:
        ad = arm.animation_data
        now = ad.action if ad else None
        strips = [s.action for t in ad.nla_tracks for s in t.strips if s.action] if ad else []
        for act in [now, *strips, *bpy.data.actions]:
            if act is None or not (n := len(moves(act, arm))): continue
            a, b = act.frame_range
            if b - a > 0: named[act.name] = (b - a) / rate
            if want and act.name != want: continue
            score = (n >= 3, b - a > 2, act is now and ext == "blend", b - a, n)  # a file can hold a single-frame pose next to the real clip
            if best is None or score > best[0]: best = (score, arm, act)
    if want and not best:
        if len(wanted) > 1: return None
        raise SystemExit("NOACTION")
    if best:
        _s, arm, act = best
        ad = arm.animation_data or arm.animation_data_create()
        keyed = moves(act, arm)
        if ad.action is not act:
            for n in set().union(*(moves(x, arm) for x in bpy.data.actions)) - keyed: arm.pose.bones[n].matrix_basis = Matrix()  # left over from another movement
            ad.action = act
            if getattr(act, "slots", None) and ad.action_slot is None: ad.action_slot = next(iter(ad.action_suitable_slots), act.slots[0])
        for t in ad.nla_tracks: t.mute = True
        a, b = act.frame_range
    else:  # a control rig: bones driven by constraints from other animated objects
        arm = next((o for o in arms if any(b.constraints for b in o.pose.bones)), None)
        if arm is None or not bpy.data.actions: raise SystemExit("NOANIM")
        a, b = sc.frame_start, sc.frame_end
    arm.data.pose_position = "POSE"
    bones = list(arm.pose.bones)
    def tr(m):
        p, q, _ = m.decompose()
        return [*p, q.x, q.y, q.z, q.w]
    rest = [tr(arm.matrix_world @ b.bone.matrix_local) for b in bones]
    frames = []
    for k in range(max(2, round((b - a) / rate * fps) + 1)):
        f = min(b, a + k * rate / fps)
        sc.frame_set(int(f // 1), subframe=f % 1)
        frames.append([tr(arm.matrix_world @ p.matrix) for p in bones])
    return {"names": [b.name for b in bones], "parents": [bones.index(b.parent) if b.parent else -1 for b in bones], "rest": rest, "frames": frames, "keyed": sorted(keyed) if keyed is not None else [b.name for b in bones],
               "action": act.name if best else "", "actions": list(named.items())}

wanted = json.loads(want)
json.dump([dump(w) for w in wanted], open(out, "w"))
"""

_DUMPS: dict[tuple[Any, ...], dict[str, Any]] = {}


def _read_with_blender(src: Path, blender: str, fps: int, action: str = "", others: tuple[str, ...] = ()) -> dict[str, Any]:
    """`others`: animations that are wanted right after this one, so that they are read in the same run."""
    if not blender or not Path(blender).exists():
        raise RuntimeError(f"Reading {src.suffix} animations needs Blender (free). Set its path in Settings, or export the animation as .smd.")
    st = src.stat()
    file = (str(src), st.st_mtime_ns, st.st_size, fps)
    if hit := _DUMPS.get((*file, action)):
        return hit
    with tempfile.TemporaryDirectory(prefix="taunt_fbx_") as tmp:
        script, out = Path(tmp) / "dump_fbx.py", Path(tmp) / "anim.json"
        script.write_text(_FBX_DUMP, encoding="utf-8")
        want = [action, *(o for o in others if o != action and (*file, o) not in _DUMPS)]
        log = run_blender(blender, script, src, out, fps, json.dumps(want))
        if not out.exists():
            if "NOARMATURE" in log:
                raise RuntimeError(f"{src.name} has no skeleton in it, so it has no character animation to use.")
            if "NOACTION" in log:
                raise RuntimeError(f"{src.name} has no animation called \"{action}\" any more. Import the file again and choose another one.")
            if "NOANIM" in log:
                raise RuntimeError(f"{src.name} has a skeleton but no animation. Export it again with the animation (action) included.")
            raise RuntimeError(blender_problem(src, log))
        got = json.loads(out.read_text(encoding="utf-8"))
    if not got[0]:
        raise RuntimeError(f"{src.name} has no animation called \"{action}\" any more. Import the file again and choose another one.")
    for name, data in reversed([(n, d) for n, d in zip(want, got) if d]):
        data.update(rest=np.array(data["rest"]), frames=np.array(data["frames"]))
        for n in {name, data["action"]}:
            _DUMPS[(*file, n)] = data
    while len(_DUMPS) > max(8, 2 * len(want)):
        _DUMPS.pop(next(iter(_DUMPS)), None)
    return data


def animations_in(path: Path, blender: str, fps: int = 30) -> tuple[list[tuple[str, float]], str]:
    """The animations a file holds, as (name, seconds), and the one that is taken when nobody chooses."""
    if path.suffix.lower() not in (".fbx", ".glb", ".gltf", ".blend"):
        return [], ""
    data = _read_with_blender(path, blender, fps)
    return [(n, s) for n, s in data["actions"]], data["action"]


def _own_rig(rest: np.ndarray, names: list[str], rig: Any) -> bool:
    """Made on this hero's own skeleton, so nothing has to be corrected for another body."""
    both = [(i, rig.idx[n]) for i, n in enumerate(names) if n in rig.idx]
    if len(both) < 12 or not {"pelvis", "head", "arm_lower_L", "arm_lower_R", "leg_lower_L"} <= {names[i] for i, _j in both}:
        return False
    a, b = rest[[i for i, _j in both]], rig.rest_wp[[j for _i, j in both]]
    a, b = (np.linalg.norm(x[:, None] - x[None], axis=2) for x in (a, b))
    k = a.sum() / max(b.sum(), 1e-9)
    return bool(k > 0 and np.abs(a / k - b).max() < 1.0)


def _require_bind_pose(rest: np.ndarray, frames: np.ndarray, pairs: dict[str, int], name: str) -> None:
    """A skeleton-only FBX can come in with one of its frames as its rest pose; retargeting from a crouch or lean then goes wrong."""
    if np.abs(frames - rest).max((1, 2)).min() > 0.02 * max(1e-6, float(np.ptp(rest, axis=0).max())):
        return
    for s in "LR":
        hip, knee, foot = (pairs.get(f"{b}_{s}") for b in ("leg_upper", "leg_lower", "ankle"))
        if None in (hip, knee, foot):
            continue
        a, b = rest[knee] - rest[hip], rest[foot] - rest[knee]
        cos = float(a @ b / max(1e-9, np.linalg.norm(a) * np.linalg.norm(b)))
        if cos < math.cos(math.radians(30.0)):
            raise RuntimeError(f"{name} has no bind pose (a moment of the animation was used instead). Export it again with the "
                               "character mesh included (Mixamo: \"With Skin\"), then import that file.")


def _import_fbx_frames(
    fbx: Path, a_bones: list[dict], hide_props: bool, blender: str, fps: int = 30, looping: bool = False, on_spot: float = 0,
    action: str = "", found: dict[str, Any] | None = None,
) -> list[dict[str, tuple[list[float], list[float]]]]:
    data = _read_with_blender(fbx, blender, fps, action)
    rest, fr = data["rest"], data["frames"]
    if not (np.isfinite(rest).all() and np.isfinite(fr).all()):
        raise RuntimeError(f"{fbx.name} has broken bone positions. Export it again.")
    rig = anim_core.rig_for(a_bones)
    if not (own := _own_rig(rest[:, :3], data["names"], rig)):
        _require_bind_pose(rest[:, :3], fr[..., :3], _resolve_bone_map(data["names"], {b["name"] for b in a_bones}), fbx.name)
    lp, lq = _retarget_import(rest[:, :3], rest[:, 3:], fr[..., :3], fr[..., 3:], data["names"], a_bones)
    if not own:
        k = anim_core.girth(rig)
        lq = anim_core.push_arms_out(rig, lp, lq, 11.5 * k, 12.5 * k)
    lp, lq = _in_place(rig, lp, lq, looping, on_spot, found)
    lq = _own_body(rig, lq)
    if hide_props:
        return extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, True)
    lp, lq = anim_core.frames_to_arrays(a_bones, extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, False))
    props = _prop_motion(rest, fr, data["names"], set(data["keyed"]), a_bones, lp, lq)
    if looping and props:
        lp, lq = anim_core.close_loop(lp, lq)
    if found is not None:
        found.update(own=own, props=props)
    return anim_core.arrays_to_frames(a_bones, lp, lq)


def _prop_motion(rest: np.ndarray, fr: np.ndarray, names: list[str], keyed: set[str], a_bones: list[dict], lp: np.ndarray, lq: np.ndarray) -> list[str]:
    """Guns and other props that the file animates move as they do there, seen from the hand. Changes `lp` and `lq`; returns those props."""
    rig = anim_core.rig_for(a_bones)
    qmul, qconj, qrot = anim_core.qmul, anim_core.qconj, anim_core.qrot
    pairs = {rig.idx[n]: i for n, i in _resolve_bone_map(names, set(rig.names)).items()}
    hands = [rig.idx[h] for h in ("hand_R", "hand_L") if h in rig.idx and rig.idx[h] in pairs]
    if not any(t in pairs for t in anim_core.props_of(rig)):
        return []
    turn = anim_core.upright(rest[:, :3], {rig.names[k]: i for k, i in pairs.items()})
    rp, rq, wp, wq = qrot(turn, rest[:, :3]), qmul(turn, rest[:, 3:]), qrot(turn, fr[..., :3]), qmul(turn, fr[..., 3:])
    a, b = rig.idx["pelvis"], next(rig.idx[n] for n in ("ankle_L", "ankle_R", "leg_lower_L", "head") if rig.idx.get(n) in pairs)
    scale = float(np.linalg.norm(rig.rest_wp[a] - rig.rest_wp[b]) / max(1e-6, np.linalg.norm(rp[pairs[a]] - rp[pairs[b]])))
    out = []

    def turned(k: int) -> np.ndarray:
        """This bone's rotation in the file, on the hero's own axes."""
        return qmul(qmul(wq[:, pairs[k]], qconj(rq[pairs[k]])), rig.rest_wq[k])

    for top in anim_core.props_of(rig):
        bones = [k for k in range(rig.n) if anim_core.under(rig, k, top)]
        have = [k for k in bones if k in pairs]
        if top not in pairs or not hands:
            continue
        base = pairs.get(int(rig.parent[top]))
        bp, bq = (wp[:, base], qmul(wq[:, base], qconj(rq[base]))) if base is not None else (np.zeros(3), anim_core.IDENT)
        bp0 = rp[base] if base is not None else np.zeros(3)
        way = {k: np.linalg.norm(qrot(qconj(bq), wp[:, pairs[k]] - bp) - (rp[pairs[k]] - bp0), axis=-1).max() * scale for k in have}
        spin = max(anim_core.qangle(qmul(qconj(bq), qmul(wq[:, pairs[k]], qconj(rq[pairs[k]]))), anim_core.IDENT).max() for k in have)
        moved = bool({names[pairs[k]] for k in have} & keyed) and (max(way.values()) > 0.5 or spin > 2.0)
        main = anim_core.carrier(rig, top)
        main = main if main in pairs else top
        gap = {h: np.linalg.norm(wp[:, pairs[main]] - wp[:, pairs[h]], axis=1) * scale for h in hands}
        if not moved or (max(way[main], way[top]) < 3 and min(g.min() for g in gap.values()) >= 16):
            local = qmul(qconj(rig.rest_wq[rig.parent[top]]), qmul(qconj(bq), turned(top)))
            lq[:, top] = local if moved else rig.rot[top]
            for k in () if moved else bones:
                lp[:, k], lq[:, k] = (lp[:, k] if k == top else rig.pos[k]), rig.rot[k]
            continue
        h = min(hands, key=lambda h: gap[h].mean())  # noqa: B023
        gp, gq = rig.fk(lp, lq)
        inv = qconj(turned(h))
        for k in bones:
            pa = int(rig.parent[k])
            if k in pairs:
                p, q = gp[:, h] + qrot(gq[:, h], qrot(inv, wp[:, pairs[k]] - wp[:, pairs[h]]) * scale), qmul(gq[:, h], qmul(inv, turned(k)))
                back = qconj(gq[:, pa])
                lp[:, k], lq[:, k] = qrot(back, p - gp[:, pa]), anim_core.qnorm(qmul(back, q))
            gp[:, k], gq[:, k] = gp[:, pa] + qrot(gq[:, pa], lp[:, k]), qmul(gq[:, pa], lq[:, k])
        out.append(rig.names[top])
    return out


def import_animation_file(path: Path, a_bones: list[dict], hide_props: bool = True, blender: str = "", fps: int = 30,
                          looping: bool = False, on_spot: float = 0, action: str = "",
                          found: dict[str, Any] | None = None) -> list[dict[str, tuple[list[float], list[float]]]]:
    """`action`: which of the file's animations. `found` is filled with what the user should hear about: "way" (inches forward that were"""
    ext = path.suffix.lower()
    if not path.is_file() or not path.stat().st_size:
        raise RuntimeError(f"{path.name} is {'empty' if path.is_file() else 'missing'}. Import it again.")
    if ext == ".smd":
        return _import_smd_frames(path, a_bones, hide_props, looping, on_spot, found)
    if ext in (".fbx", ".glb", ".gltf", ".bvh", ".blend"):
        return _import_fbx_frames(path, a_bones, hide_props, blender, fps, looping, on_spot, action, found)
    raise RuntimeError(f"Unsupported animation format '{ext}'. Use FBX, GLB, GLTF, BVH, SMD or BLEND.")


_TF2_LISTS: dict[tuple[str, int], tuple[int, dict[str, Any]]] = {}
_TF2_MOVES: dict[tuple[str, int, str, str], tuple[list[dict], float, list]] = {}


def _tf2_file(vpk: Path, rel: str) -> bytes | None:
    if not vpk.exists():
        return None
    key = (str(vpk), vpk.stat().st_mtime_ns)
    if key not in _TF2_LISTS:
        _TF2_LISTS[key] = extract_tf2_taunts.load_vpk_index(vpk)
    off, entries = _TF2_LISTS[key]
    return extract_tf2_taunts.read_vpk_entry(vpk, off, entries[rel]) if rel in entries else None


def _tf2_move(vpk: Path, mdl_rel: str, anim: str) -> tuple[list[dict], float, list]:
    """(bones, frames a second, frames); the last few are kept, because every hero of a taunt asks for the same one."""
    key = (str(vpk), vpk.stat().st_mtime_ns, mdl_rel, anim)
    if key not in _TF2_MOVES:
        if (mdl := _tf2_file(vpk, mdl_rel)) is None:
            raise RuntimeError(f"Team Fortress 2 has no file named {mdl_rel}.")
        bones = extract_tf2_taunts.parse_mdl_bones(mdl)
        fps, _n, frames = extract_tf2_taunts.decode_mdl_anim(mdl, bones, anim)
        while len(_TF2_MOVES) > 12:
            _TF2_MOVES.pop(next(iter(_TF2_MOVES)))
        _TF2_MOVES[key] = bones, fps, frames
    return _TF2_MOVES[key]


def taunt_frames(manifest: dict[str, Any], taunt: dict[str, Any], a_bones: list[dict], hide_props: bool, found: dict[str, Any] | None = None) -> tuple[int, list[dict]]:
    """(frames a second, local bone frames) of any kind of taunt on the hero with these bones. `found`: see import_animation_file."""
    kind = taunt.get("source_type", "studio_3d")
    if kind == "studio_3d":
        return synthesize_studio_3d_frames(a_bones, {**taunt, "hide_props": hide_props})
    if kind == "pose_creator":
        return synthesize_pose_frames(a_bones, {**taunt, "hide_props": hide_props})
    looping, paths = bool(taunt.get("looping", False)), manifest.get("paths", {})
    if kind == "tf2_mdl":
        vpk = Path(paths.get("tf2_dir", "")) / "tf2_misc_dir.vpk"
        if not vpk.exists():
            raise RuntimeError(f"TF2 VPK not found at {vpk}. Check Settings.")
        h_bones, fps, h_frames = _tf2_move(vpk, taunt.get("tf2_mdl", "models/player/heavy_animations.mdl"), taunt["tf2_anim"])
        lp, lq = extract_tf2_taunts.retarget_clip(h_bones, h_frames, a_bones, fps, bool(taunt.get("add_laugh_jaw", False)), looping)
        return int(round(fps)), extract_tf2_taunts.finish_local_frames(a_bones, lp, lq, hide_props)
    if kind == "import_file":
        rel = taunt.get("import_anim_path", "")
        src = PROJECT_ROOT / rel
        if not rel or not src.exists():
            raise RuntimeError(f"Imported file not found: {rel or 'no file was chosen'}")
        fps = int(taunt.get("fps", 30))
        return fps, import_animation_file(src, a_bones, hide_props, paths.get("blender_exe", ""), fps, looping, action=taunt.get("action") or "", found=found)
    raise RuntimeError(f"This kind of taunt is not known: {kind}")


def as_it_is(taunt: dict[str, Any]) -> Path | None:
    """The DMX file of a taunt that is compiled without a change."""
    f = str(taunt.get("import_anim_path") or "")
    return PROJECT_ROOT / f if taunt.get("source_type") == "import_file" and f.lower().endswith(".dmx") else None


def taunt_sounds(manifest: dict[str, Any], taunt: dict[str, Any], out: Path) -> list[Path]:
    """The taunt's sound files, written into `out`. The game picks one of them, when there are several."""
    tid, custom, sources = taunt["id"], taunt.get("audio_import_path", ""), taunt.get("audio_tf2_sources") or []
    out.mkdir(parents=True, exist_ok=True)
    if custom:
        src = PROJECT_ROOT / custom
        if "audio_start" in taunt:
            import modkit
            dest, fps = out / f"abrams_taunt_{tid}.wav", int(taunt.get("fps", 30))
            modkit.write_clip_sound(modkit.source_path(custom), dest, float(taunt["audio_start"]), max(2, round(float(taunt["duration"]) * fps)) / fps, _sound_loops(taunt))
            return [dest]
        if not src.exists():
            return []
        return [Path(shutil.copy2(src, out / f"abrams_taunt_{tid}{src.suffix.lower()}"))]
    made, tf2 = [], Path(manifest["paths"].get("tf2_dir", ""))
    for i, spec in enumerate(sources, start=1):
        kind, rel = spec.split(":", 1)
        data = _tf2_file(tf2 / {"tf2_vo": "tf2_sound_vo_english_dir.vpk", "tf2_misc": "tf2_sound_misc_dir.vpk"}.get(kind, "?"), rel)
        if data is None:
            raise RuntimeError(f"TF2 sound '{spec}' not found for '{tid}'")
        dest = out / (f"abrams_taunt_{tid}_0{i}" if len(sources) > 1 else f"abrams_taunt_{tid}")
        dest = dest.with_name(dest.name + Path(rel).suffix.lower())
        dest.write_bytes(data)
        made.append(dest)
    return made


def load_taunt_preview_frames(
    manifest: dict[str, Any],
    taunt: dict[str, Any],
    a_bones: list[dict] | None = None,
) -> tuple[int, list[dict[str, tuple[list[float], list[float]]]], str | None]:
    """The frames of any taunt type, or the pose at rest and what went wrong."""
    if a_bones is None:
        a_bones = rig_engine.load_abrams_skeleton()
    try:
        if f := as_it_is(taunt):
            raise RuntimeError(f"{f.suffix} files have no 3D preview; they are compiled as they are.")
        return *taunt_frames(manifest, taunt, a_bones, bool(taunt.get("hide_props", True))), None
    except Exception as exc:
        if taunt.get("source_type") in ("import_file", "studio_3d", "pose_creator") and not isinstance(exc, RuntimeError):
            raise
        rest = [{b["name"]: (list(b["pos"]), list(b["rot"])) for b in a_bones}]
        return 30, rest, str(exc) if isinstance(exc, RuntimeError) else f"Could not load TF2 preview: {exc}"


def extract_tf2_sound_to_temp(manifest: dict[str, Any], spec: str) -> Path | None:
    """Extract a single TF2 sound spec ('tf2_vo:...' or 'tf2_misc:...') to a temp cache file."""
    if ":" not in spec:
        return None
    src_kind, vpk_rel = spec.split(":", 1)
    tf2_dir = Path(manifest.get("paths", {}).get("tf2_dir", ""))
    vpk_name = "tf2_sound_vo_english_dir.vpk" if src_kind == "tf2_vo" else "tf2_sound_misc_dir.vpk"
    vpk_path = tf2_dir / vpk_name
    if not vpk_path.exists():
        return None
    off, entries = extract_tf2_taunts.load_vpk_index(vpk_path)
    if vpk_rel not in entries:
        return None
    cache_dir = Path(tempfile.gettempdir()) / "deadlock_taunt_studio_audio"
    cache_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", vpk_rel)
    out_path = cache_dir / safe_name
    if not out_path.exists():
        out_path.write_bytes(extract_tf2_taunts.read_vpk_entry(vpk_path, off, entries[vpk_rel]))
    return out_path


def _sound_loops(t: dict[str, Any]) -> bool:
    return t.get("audio_mode") == "loop" or (bool(t.get("looping")) and t.get("audio_mode") != "once")


CAMERA_BACK = 75.0


def _cam_block(dist: float) -> str:
    return build_vdata_and_audio.TAUNT_CAMERA_BLOCK.replace("m_flSpringTarget = 75.0", f"m_flSpringTarget = {float(dist):.1f}")


def build_mod_from_manifest(manifest: dict[str, Any] | None = None, log_cb: Callable[[str], None] = print, game: Any = None,
                            under: dict[str, bytes] | None = None, used: set[str] | None = None) -> Path:
    """All taunts as a mod of their own. `under`: files of merged mods, which the taunts are built on top of where both change the same;"""
    if manifest is None:
        manifest = load_manifest()
    _apply_path_overrides(manifest)
    if not (Path(manifest["paths"].get("tf2_dir", "")) / "tf2_misc_dir.vpk").exists():
        if gone := [t for t in manifest["taunts"] if t.get("source_type") == "tf2_mdl"]:
            manifest = {**manifest, "taunts": [t for t in manifest["taunts"] if t.get("source_type") != "tf2_mdl"]}
            names = ", ".join(str(t.get("title") or t["id"]) for t in gone)
            if not manifest["taunts"]:
                raise RuntimeError(f"These taunts need Team Fortress 2, which was not found: {names}. Set its folder in Settings, or make a taunt of your own.")
            log_cb(f"[Left out] {names}: made from Team Fortress 2, which was not found. Set its folder in Settings to have them.")

    from tools import taunt_build
    files, cfg = taunt_build.build(manifest, log_cb, game, under or {}, set() if used is None else used)
    out_vpk = DIST_DIR / f"pak{int(manifest.get('vpk_slot', 50)):02d}_dir.vpk"
    out_vpk.parent.mkdir(parents=True, exist_ok=True)
    build_mod.build_vpk_v2(files, out_vpk)
    build_mod.verify_vpk(out_vpk, list(files))
    (DIST_DIR / "abrams_taunts.cfg").write_text(cfg, encoding="utf-8")
    log_cb(f"Built {out_vpk} ({out_vpk.stat().st_size:,} bytes)")
    return out_vpk


def install_to_deadlock(manifest: dict[str, Any] | None = None, log_cb: Callable[[str], None] = print) -> Path:
    if manifest is None:
        manifest = load_manifest()
    import modkit
    import dmm
    dmm.hands_off()
    game = modkit.Game(manifest)
    if whole := [i for i in modkit.installed_info(game) if i["name"]]:
        raise modkit.ModError(f"\"{whole[0]['name']}\" is installed, and this would replace it with only the taunts.\n"
                              "Open Deadlock Modding Studio, tick \"Include my taunts\" on the Taunts page and press \"Put it in my game\".")
    dst = modkit.check_install(game, manifest)
    if packs := [i["file"] for i in modkit.installed_info(game) if i["file"] != dst.name]:
        raise modkit.ModError(f"There is another taunt pack in Deadlock ({packs[0]}), and only one works at a time.\nTake it out of the addons folder first if you don't need it.")
    src_vpk = build_mod_from_manifest(manifest, log_cb=log_cb)
    return modkit.install(src_vpk, log_cb, game, manifest)


def export_share_zip(manifest: dict[str, Any] | None = None, log_cb: Callable[[str], None] = print) -> Path:
    if manifest is None:
        manifest = load_manifest()
    import modkit
    slot = int(manifest.get("vpk_slot", 50))
    src_vpk = build_mod_from_manifest(manifest, log_cb=log_cb)
    zip_path = DIST_DIR / f"DeadlockTauntMod_pak{slot:02d}.zip"
    install_txt = (
        "Deadlock Custom Taunt Mod\n"
        "=========================\n"
        f"1. Copy addons/pak{slot:02d}_dir.vpk into: Deadlock/game/citadel/addons/\n"
        "2. Copy cfg/abrams_taunts.cfg into: Deadlock/game/citadel/cfg/\n"
        "3. " + taunt_game.how_to_play(manifest, modkit.Game(manifest).heroes()) + "\n"
    )
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(src_vpk, f"addons/pak{slot:02d}_dir.vpk")
        zf.write(DIST_DIR / "abrams_taunts.cfg", "cfg/abrams_taunts.cfg")
        zf.writestr("INSTALL.txt", install_txt)
    log_cb(f"Exported shareable mod pack: {zip_path} ({zip_path.stat().st_size:,} bytes)")
    return zip_path
