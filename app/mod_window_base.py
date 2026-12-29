"""What the parts of the main window share: names, colours, and what kind of file somebody dropped."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import model_swap
from app import mod_core as core
from tools import other_formats


GOOD = "#4cc27a"
PAGE_OF = {"effect": "effects", "material": "skins", "model": "models", "animation": "animations", "sound": "sounds", "soundevent": "sounds", "image": "pictures", "vpk": "files", "file": "files"}
PICTURE_EXT, MODEL_EXT = core.PICTURE_EXT, core.MODEL_EXT
FAILED = "That didn't work."
KNOWN_FILES = (*PICTURE_EXT, *MODEL_EXT, *core.AUDIO_EXT, *core.FONT_EXT, *core.CSS_EXT, ".vpk", ".zip", ".bvh")
README = """{name}
{line}
A mod for Deadlock, made with Deadlock Modding Studio{by}.

With Deadlock Mod Manager
{manager}, then choose the zip. Replace the older file there when you get a new version.

Without it
1. Copy {vpk} into   Deadlock\\game\\citadel\\addons
   (Steam: right-click Deadlock > Manage > Browse local files){name_it}. If a file with that name is there already,
   give this one another free number between 01 and 99.
2. If you have never used mods, start Deadlock Mod Manager once. It turns mod loading on.
3. Restart Deadlock.

Skins, models, sounds and pictures show on your own screen. Other players don't see them.
To remove the mod, delete the file again.
{risk}
"""


def motion_and_mesh(file: Path, blender: str = "") -> tuple[bool, bool]:
    """(has an animation, has a 3D mesh), judged from the file without opening it in Blender."""
    ext = file.suffix.lower()
    if ext == ".bvh":
        return True, False
    if ext == ".smd":
        return other_formats.smd_holds(file)
    if ext == ".dmx":
        return other_formats.dmx_holds(file)
    if ext == ".blend":
        holds = model_swap.blend_holds(file, blender)
        return (True, True) if holds is None else ("AC" in holds, "ME" in holds or "AC" not in holds)
    raw = file.read_bytes()
    if ext == ".glb" and raw[:4] == b"glTF":
        g = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
        return bool(g.get("animations")), bool(g.get("meshes"))
    if ext == ".gltf":
        g = json.loads(raw)
        return bool(g.get("animations")), bool(g.get("meshes"))
    if ext == ".fbx":
        return b"AnimCurve" in raw or b"AnimationCurve" in raw, b"PolygonVertexIndex" in raw
    return False, True


def has_joints(file: Path, blender: str = "") -> bool:
    """A character, most likely. Told from the file as it is."""
    if file.suffix.lower() == ".blend":
        return "AR" in (model_swap.blend_holds(file, blender) or ())
    if file.suffix.lower() == ".smd":
        return True
    raw = file.read_bytes()
    if file.suffix.lower() == ".dmx":
        return b"DmeJoint" in raw
    if file.suffix.lower() == ".glb" and raw[:4] == b"glTF":
        return bool(json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]]).get("skins"))
    return b'"skins"' in raw if file.suffix.lower() == ".gltf" else b"LimbNode" in raw if file.suffix.lower() == ".fbx" else False
