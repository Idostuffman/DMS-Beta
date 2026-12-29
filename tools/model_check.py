"""Looks into finished models before they are packed: links to the animations, camera points, cloth, bones, and a material for every piece."""

from __future__ import annotations

import re
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np

import kit_game
from kit_base import ModError, in_words

if TYPE_CHECKING:
    from kit_game import Game

FAR = 0.1
TURNED = 0.01


class Found(NamedTuple):
    state: str
    text: str
    fix: str = ""
    files: list[str] = []


@dataclass
class Model:
    links: list[str] = field(default_factory=list)
    skeletons: list[str] = field(default_factory=list)
    bones: list[str] = field(default_factory=list)
    points: dict[str, tuple[tuple[str, ...], np.ndarray, np.ndarray]] = field(default_factory=dict)
    cloth: list[str] = field(default_factory=list)
    slots: list[tuple[str, str]] = field(default_factory=list)


def _list(text: str, key: str) -> str:
    """What stands between the brackets behind `key`."""
    at = text.find(f"\t{key} = ")
    if at < 0:
        return ""
    a = text.find("[", at)
    depth = 0
    for m in re.finditer(r'"[^"]*"|[\[\]]', text[a:]):
        depth += {"[": 1, "]": -1}.get(m[0], 0)
        if not depth:
            return text[a + 1:a + m.start()]
    return ""


def _numbers(text: str) -> np.ndarray:
    return np.array([float(x) for x in re.findall(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?", text)])


def parse(said: str) -> Model:
    """The unpacker's text of the blocks DATA, MDAT, PHYS and CTRL."""
    out, meshes = Model(), []
    for kind, text in re.findall(r'--- Data for block "(\w+)" ---\n(.*?)(?=\n--- Data for block |\Z)', said, re.S):
        if kind == "DATA":
            out.links = re.findall(r'm_hGraph = resource:"([^"]+)"', text)
            out.skeletons = re.findall(r'resource:"([^"]+)"', _list(text, "m_vecNmSkeletonRefs"))
            out.bones = re.findall(r'"([^"]*)"', _list(text, "m_boneName"))
        elif kind == "MDAT":
            meshes.append(re.findall(r'm_material = resource:"([^"]*)"', text))
            for name, body in re.findall(r'\n\t+key = "([^"]+)"\n\t+value = ?\n(.*?m_nInfluences = \d+)', _list(text, "m_attachments"), re.S):
                n = int(body.rsplit(" ", 1)[1])
                where, turn = _numbers(_list(body, "m_vInfluenceOffsets")), _numbers(_list(body, "m_vInfluenceRotations"))
                out.points.setdefault(name, (tuple(re.findall(r'"([^"]*)"', _list(body, "m_influenceNames"))[:n]), where[:3 * n], turn[:4 * n]))
        elif kind == "PHYS":
            out.cloth = re.findall(r'"([^"]*)"', _list(text, "m_CtrlName"))
        elif kind == "CTRL":
            names = re.findall(r'\n\t+m_Name = "([^"]*)"', text, re.I)
            out.slots = [(names[i] if i < len(names) else f"mesh {i + 1}", m) for i, ms in enumerate(meshes) for m in dict.fromkeys(ms)]
    if not out.slots:
        out.slots = [(f"mesh {i + 1}", m) for i, ms in enumerate(meshes) for m in dict.fromkeys(ms)]
    return out


def read(game: Game, data: bytes) -> Model:
    with tempfile.TemporaryDirectory(prefix="dms_model_") as d:
        f = Path(d) / "model.vmdl_c"
        f.write_bytes(data)
        said = game._cli("-i", str(f), "-b", "DATA,MDAT,PHYS,CTRL")
    if '--- Data for block "DATA" ---' not in said:
        raise ModError("The finished model can't be read.")

    parts = re.split(r'(?=\n--- Data for block ")', said)
    return parse("".join(sorted(parts, key=lambda p: '"CTRL"' in p[:40])))


def _games(game: Game, rel: str) -> Model:
    kept: dict[str, Model] = game.__dict__.setdefault("_checked_models", {})
    if rel not in kept:
        kept[rel] = read(game, game.read(rel))
    return kept[rel]


def _called(game: Game, rel: str) -> str:
    hero = next((h for h in [*game.heroes(), *game.forms()] if h.get("model") == rel), None)
    return hero["name"] if hero else f"the model \"{Path(rel).stem.split('.')[0]}\""


def _short(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def compare(was: Model, now: Model, name: str, there: Any) -> list[Found]:
    """`there(path)`: whether a file (without _c) is in the mod or in the game."""
    out: list[Found] = []
    lost = [x for x in [*was.links, *was.skeletons] if x not in now.links + now.skeletons]
    dead = [x for x in [*now.links, *now.skeletons] if not there(x)]
    if was.links and (not now.links or dead) or was.skeletons and not now.skeletons:
        what = f"it points to {in_words([_short(x) for x in dead])}, which doesn't exist" if dead else "its links are gone"
        out.append(Found("fix", f"{name} would stand still in an A-pose. The model has lost its connection to the game's animations: {what}.", "", dead or lost))
    elif lost:
        out.append(Found("note", f"{name} uses other animations than the game does: {in_words([_short(x) for x in lost])} is not used any more.", "That is fine if the mod is meant to change how the hero moves. Otherwise look at the hero in the Sandbox.", lost))
    cameras = [p for p in was.points if "camera" in p]
    gone = [p for p in was.points if p not in now.points]
    if away := [p for p in cameras if p in gone]:
        out.append(Found("note", f"{name} has lost {len(away)} camera point{'s' * (len(away) > 1)}: {in_words(away)}.", "The hero may be out of the picture in the menu and the shop. A model from before a game update needs a newer version from its author.", away))
    if gone := [p for p in gone if p not in cameras]:
        out.append(Found("note", f"{name} has lost {len(gone)} attachment point{'s' * (len(gone) > 1)}: {in_words(gone, 5)}.", "Effects, weapons or bars above the head may show at the wrong place. Look at them in the Sandbox.", gone))
    moved = []
    for p in (p for p in cameras if p in now.points):
        (b0, w0, t0), (b1, w1, t1) = was.points[p], now.points[p]
        if b0 != b1 or w0.shape != w1.shape or t0.shape != t1.shape or np.abs(w0 - w1).max(initial=0) > FAR or min(np.abs(t0 - t1).max(initial=0), np.abs(t0 + t1).max(initial=0)) > TURNED:
            moved.append(p)
    if moved:
        out.append(Found("note", f"{name} has a camera at another place than in this version of Deadlock: {in_words(moved)}.", "The hero may be cut off or too small in the menu and the shop. Look there. If the model is from an older mod, ask its author for a newer version.", moved))
    if gone := [b for b in was.bones if b not in now.bones]:
        out.append(Found("note", f"{name} has lost {len(gone)} bone{'s' * (len(gone) > 1)}: {in_words(gone, 5)}.", "What hangs on them will not move. Import the model again with all bones of the hero.", gone))
    if gone := [b for b in now.cloth if b[:1] != "$" and b not in now.bones]:
        out.append(Found("note", f"The cloth of {name} hangs on bones that the model doesn't have: {in_words(gone, 5)}.", "That cloth will stay stiff or fall apart. Make the cloth again.", gone))
    return out


def slots(now: Model, name: str, there: Any) -> list[Found]:
    """A piece without a material is red in the game."""
    bad = [(mesh, m) for mesh, m in now.slots if not m or not there(m)]
    if not bad:
        return []
    return [Found("note", f"Red spots on {name}: " + "; ".join(f"the material \"{Path(m).stem or 'without a name'}\" on the part {mesh} is missing" for mesh, m in bad[:6]) + (f"; and {len(bad) - 6} more" if len(bad) > 6 else "") + ".",
                  "Give that part a colour or a picture on the Body and clothes page, or import the model again with its materials.", [m for _mesh, m in bad])]


def check(game: Game, files: dict[str, bytes]) -> dict[str, list[Found]]:
    """{model: what was found} for each model of a mod that moves by the game's animations or lacks a material."""
    def there(path: str) -> bool:
        return path + "_c" in files or path + "_c" in game.files

    out: dict[str, list[Found]] = {}
    for rel, data in files.items():
        if not rel.endswith(".vmdl_c") or game.files.get(rel) is None and rel not in files:
            continue
        name = _called(game, rel)
        try:
            refs = kit_game.refs_in(data)
            moves = rel in game.files and any(".vnm" in r for r in game.references(rel))
            if not moves and all(there(r) for r in refs if r.endswith(".vmat")):
                continue
            now = read(game, data)
            out[rel] = [*(compare(_games(game, rel), now, name, there) if moves else []), *slots(now, name, there)]
            if moves and not out[rel]:
                out[rel] = [Found("ok", f"{name} has all links to its animations, all camera points and a material for every part.")]
        except (ModError, OSError, ValueError, IndexError, struct.error) as exc:
            out[rel] = [Found("note", f"{name[:1].upper() + name[1:]} could not be checked ({exc}).", "Look at it in the Sandbox.", [rel])]
    return out
