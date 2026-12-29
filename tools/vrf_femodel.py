"""Physics & cloth collision capsule extractor ported from Source 2 Viewer (ValveResourceFormat)."""

from __future__ import annotations

import re
from typing import Any


def physics_shapes(vmdl_text: str, bone_names: list[str]) -> list[dict[str, Any]]:
    """Extract `PhysicsShapeCapsule` and `PhysicsShapeSphere` entries from `.vmdl` `PhysicsShapeList`."""
    at = {b.lower(): i for i, b in enumerate(bone_names)}
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'\{([^{}]*\b_class\s*=\s*"PhysicsShape(Capsule|Sphere)"[^{}]*)\}', vmdl_text):
        blk, kind = m[1], m[2]
        pm = re.search(r'\bparent_bone\s*=\s*"([^"]*)"', blk)
        bone = at.get(pm[1].lower()) if pm else None
        if bone is None:
            continue

        def nums(key: str, count: int) -> list[float]:
            fm = re.search(rf"\b{key}\s*=\s*\[([^\]]*)\]", blk)
            vals = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", fm[1])] if fm else []
            return (vals + [0.0] * count)[:count]

        rm = re.search(r"\bradius\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", blk)
        rad = float(rm[1]) if rm else 0.0
        if rad <= 0.0:
            continue
        if kind == "Capsule":
            p0 = tuple(nums("point0", 3))
            p1 = tuple(nums("point1", 3))
            out.append({"bone": bone, "a": p0, "b": p1, "ra": rad, "rb": rad})
        else:
            c = tuple(nums("center", 3))
            out.append({"bone": bone, "a": c, "b": c, "ra": rad, "rb": rad})
    return out
