# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-source Lucide preview icons for the Deadlock Blender panel."""

import os
import bpy.utils.previews

_pcoll = None

MAP = {
    "ARMATURE_DATA": "hero",
    "IMPORT": "download",
    "ADD": "plus",
    "WORLD": "globe",
    "LIGHT_SUN": "light",
    "EXPORT": "upload",
    "ACTION": "run",
    "VIEWZOOM": "search",
    "MATERIAL": "palette",
    "PACKAGE": "picture",
    "FILE_FOLDER": "folder",
    "MESH_DATA": "cube",
    "PLAY": "play",
    "RESTRICT_SELECT_OFF": "select",
    "X": "x",
    "CHECKMARK": "check",
    "ERROR": "alert-triangle",
    "CANCEL": "x-circle",
    "INFO": "info",
    "TIME": "clock",
}


def register():
    global _pcoll
    if _pcoll is not None:
        return
    pcoll = bpy.utils.previews.new()
    folder = os.path.join(os.path.dirname(__file__), "icons")
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith(".png"):
                pcoll.load(os.path.splitext(name)[0], os.path.join(folder, name), "IMAGE")
    _pcoll = pcoll


def unregister():
    global _pcoll
    if _pcoll is not None:
        bpy.utils.previews.remove(_pcoll)
        _pcoll = None


def icon_kwargs(name: str, fallback: str = "") -> dict:
    """Return `icon_value` for a loaded Lucide PNG icon, or built-in `icon` fallback."""
    if not name or name == "NONE":
        return {"icon": "NONE"}
    key = MAP.get(name, name)
    if _pcoll is not None and key in _pcoll:
        return {"icon_value": _pcoll[key].icon_id}
    return {"icon": fallback or name}
