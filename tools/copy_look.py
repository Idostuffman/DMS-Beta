"""One hero's look onto another: colours, accessories and the pictures laid onto parts. Textures and whole models can't follow, as every hero has their own."""

from __future__ import annotations

import copy
import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

import accessories

if TYPE_CHECKING:
    from modkit import Game

KINDS = (("eyes", r"eye|iris|pupil"), ("teeth", r"teeth|tooth|tongue|mouth"), ("hair", r"hair|beard|brow|lash|fur|mane"), ("weapon", r"gun|weapon|rifle|pistol|sword|knife|blade|bullet|ammo|barrel"),
         ("glass", r"glass|lens"), ("head", r"head|face|skin"))


def kind_of(path: str) -> str:
    """What a material is on, told by its name."""
    name = Path(path).name.split(".")[0].lower()
    return next((k for k, pat in KINDS if re.search(rf"(?:^|_)(?:{pat})|(?:{pat})(?:_|$|\d)", name)), "body")


def _words(path: str) -> set[str]:
    return set(re.split(r"[_\W]+", Path(path).name.split(".")[0].lower())[1:])


def found(project: dict[str, Any], hero: dict[str, Any], mats: list[str]) -> dict[str, int]:
    """What there is to copy: {"colors", "accessories", "prints": how many}, and "own": things that can't follow."""
    out = {"colors": 0, "accessories": 0, "prints": 0, "own": 0}
    for e in project["edits"]:
        if not e.get("on", True):
            continue
        if e["type"] == "material" and e["path"] in mats:
            out["colors"] += bool(e.get("color"))
            out["own"] += bool(e.get("textures"))
        elif e["type"] == "model" and e["path"] == hero["model"]:
            out["own"] += bool(e.get("file"))
            for p in _parts(e):
                if (p.get("model") or {}).get("spot"):
                    out["accessories"] += 1
                else:
                    out["prints"] += len(p.get("prints") or [])
                    out["own"] += any(p.get(k) for k in ("hide", "model", "color", "picture", "move", "turn", "size", "swing"))
    return out


def _parts(e: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in e.get("parts") or [] if p.get("on", True)]


def colors(project: dict[str, Any], mine: list[str], theirs: list[str]) -> dict[str, dict[str, Any]]:
    """The colour change for each material of the other hero: from the one of the same kind whose name is closest."""
    have = {e["path"]: e["color"] for e in project["edits"] if e["type"] == "material" and e.get("on", True) and e.get("color") and e["path"] in mine}
    out = {}
    for path in theirs:
        same = [p for p in mine if kind_of(p) == kind_of(path)]
        near = max(same, key=lambda p: (len(_words(p) & _words(path)), p in have), default=None)
        if near in have:
            out[path] = copy.deepcopy(have[near])
    return out


def _surface(parts: Any) -> tuple[np.ndarray, np.ndarray, list[tuple[str, int]]]:
    keys = [k for k, r in parts.regions.items() if r.prim.shown and not r.prim.is_default_prop]
    c, n = (np.concatenate([getattr(parts.regions[k], a) for k in keys]) for a in ("center", "normal"))
    return c, n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9), [(k, i) for k in keys for i in range(len(parts.regions[k].tri))]


def prints(e: dict[str, Any], a: Any, a_parts: Any, b: Any, b_parts: Any) -> list[dict[str, Any]]:
    """The pictures on the first hero's parts as parts of the other one, at the same place of the body."""
    import model_parts
    import surface_print
    here, there = accessories.body(a), accessories.body(b)
    center, normal, face = _surface(b_parts)
    out: dict[tuple[str, bytes], dict[str, Any]] = {}
    for p in _parts(e):
        for q in p.get("prints") or []:
            at, way = surface_print.spot(q), surface_print.basis(q)[2]
            spots = [(s, here.spot(s)) for s in accessories.SPOTS]
            name, s = min(spots, key=lambda x: float(np.linalg.norm(x[1].at - at)) / x[1].size)
            t = there.spot(name)
            k = t.size / s.size
            goal = t.at + (at - s.at) * k
            off = np.linalg.norm(center - goal, axis=1) + 6 * k * (1 - normal @ way)
            i = int(off.argmin())
            key, tri = face[i]
            sel = b_parts.pick(key, tri)
            packed = model_parts.pack(sel)
            part = out.setdefault((key, sel[key].tobytes()), {"id": "p" + uuid.uuid4().hex[:6], "name": b_parts.name(sel), "sel": packed, "prints": []})
            near = (np.linalg.norm(center - center[i], axis=1) < 2.5) & (normal @ normal[i] > 0.2)
            n = normal[near].mean(axis=0)
            part["prints"].append({**{key: v for key, v in copy.deepcopy(q).items() if key not in ("move", "rot")},
                                   "at": [round(float(x), 3) for x in center[i]], "normal": [round(float(x), 4) for x in n / np.linalg.norm(n)],
                                   "width": round(float(q.get("width") or 6) * k, 2)})
    return list(out.values())


def copied(game: "Game", project: dict[str, Any], hero: dict[str, Any], other: dict[str, Any], what: set[str], names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """The other hero's edits with this look; what they had besides stays. `names`: of the other hero's materials."""
    import model_parts
    import model_swap
    out = []
    if "colors" in what:
        for path, color in colors(project, game.materials(hero["model"]), game.materials(other["model"])).items():
            old = next((e for e in project["edits"] if e["type"] == "material" and e["path"] == path), None) or {"type": "material", "path": path}
            out.append({**copy.deepcopy(old), "color": color, "hero": other["id"], "label": f"{other['name']}: {(names or {}).get(path) or Path(path).name.split('.')[0]}"})
    src = next((e for e in project["edits"] if e["type"] == "model" and e["path"] == hero["model"] and e.get("on", True)), None)
    if src and what & {"accessories", "prints"}:
        new = [{**copy.deepcopy(p), "id": "p" + uuid.uuid4().hex[:6]} for p in _parts(src) if (p.get("model") or {}).get("spot")] if "accessories" in what else []
        if "prints" in what and any(p.get("prints") for p in _parts(src)):
            a, b = (model_swap.hero_asset(game, h["model"]) for h in (hero, other))
            new += prints(src, a, model_parts.Parts(a), b, model_parts.Parts(b))
        if new:
            old = next((e for e in project["edits"] if e["type"] == "model" and e["path"] == other["model"]), None) or {"type": "model", "path": other["model"]}
            files = {(p.get("model") or {}).get("file") for p in new} - {None}
            rest = [p for p in old.get("parts") or [] if (p.get("model") or {}).get("file") not in files]
            out.append({**copy.deepcopy(old), "hero": other["id"], "label": old.get("label") or f"{other['name']}", "parts": [*rest, *new]})
    return out
