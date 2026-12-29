"""The place where taunts go into a hero's animation graph."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import generate_abrams_animgraph as ag2
from kit_base import ModError, load_cached, save_bytes, slug

if TYPE_CHECKING:
    from kit_game import Game

PLACE = "BASE_HeroGraph/PlayerControl/RG_BASE_PlayerControl"
KEPT = "animgraphs/dms/taunts/{}_control.vnmgraph"
STATE = "hero_state"

FREE_HANDS = ["TAG_WeaponPivotFollow_DISABLE", "TAG_WeaponFollowHand_R_DISABLE", "TAG_WeaponFollowHand_L_DISABLE", "TAG_WeaponHAndIK_L_DISABLE",
              "TAG_WeaponHAndIK_R_DISABLE", "TAG_LegIK_DISABLE"]
EMOTE = "AE_TAG_EMOTE"


class Control(NamedTuple):
    path: str
    params: list[tuple[str, str]]
    skeleton: str
    data: bytes


class State(NamedTuple):
    name: str
    clip: str
    loops: bool
    hides_weapon: bool


def _list(name: str, text: str) -> list[str]:
    m = re.search(rf"\b{name} = \s*\[(.*?)\n\t\]", text, re.S)
    return re.findall(r'"([^"]*)"', m[1]) if m else []


def _data(game: Game, data: bytes) -> str:
    f = game.cache / "taunt_graphs" / f"{hashlib.sha1(data).hexdigest()[:16]}.vnmgraph_c"
    if not f.exists():
        save_bytes(f, data)
    return game._cli("-i", str(f), "-b", "DATA")


def _read(game: Game, data: bytes) -> dict[str, Any]:
    def find() -> dict[str, Any]:
        t = _data(game, data)
        kinds = re.findall(r'"CNmControlParameter(\w+)Node::CDefinition"', t)
        skel = re.search(r'm_skeleton = resource:"([^"]+)"', t)
        return {"params": list(zip(_list("m_controlParameterIDs", t), kinds)), "skeleton": skel[1] if skel else "", "files": _list("m_resources", t)}
    return load_cached(game.cache / "taunt_graphs" / f"read_{hashlib.sha1(data).hexdigest()[:16]}.pkl", find)


def place(game: Game, hero: dict[str, Any]) -> str:
    """Path of the hero's control graph, "" when they have none, like Calico as a cat."""
    def find() -> str:
        top = next((r for r in game.references(hero["model"]) if r.startswith("animgraphs/animgraph2/hero/hero.vnmgraph+")), "")
        if not top or top + "_c" not in game.files:
            return ""
        t = _data(game, game.read(top + "_c"))
        nodes, slots = _list("m_nodePaths", t), dict(re.findall(r"m_nNodeIdx = (\d+)\s*m_dataSlotIdx = (-?\d+)", t))
        at = int(slots.get(str(nodes.index(PLACE)), -1)) if PLACE in nodes else -1
        files = _list("m_resources", t)
        return files[at] if 0 <= at < len(files) else ""
    return load_cached(game.cache / "taunt_graphs" / f"place_{slug(hero['model'])}.pkl", find)


def control(game: Game, hero: dict[str, Any], mod: dict[str, bytes] | None = None) -> Control:
    """`mod`: files of merged mods. When one of them changes this graph, theirs is the one to play."""
    path = place(game, hero)
    if not path or path + "_c" not in game.files:
        raise ModError(f"{hero['name']} has no place for taunts in this version of Deadlock.")
    data, kept = game.read(path + "_c"), KEPT.format(hero["id"])
    if theirs := (mod or {}).get(path + "_c"):
        files = _read(game, theirs)["files"]
        if kept in files and kept + "_c" in mod:
            data = mod[kept + "_c"]
        elif not any("/taunt_" in f for f in files):
            data = theirs
    got = _read(game, data)
    if (STATE, "ID") not in got["params"] or not got["skeleton"]:
        raise ModError(f"The animations of {hero['name']} work in another way in this version of Deadlock, so taunts can't be added.")
    return Control(path, got["params"], got["skeleton"], data)


def variation(path: str) -> str:
    return path.split("+")[1].removesuffix(".vnmgraph") if "+" in path else ""


def source(hero_id: str, path: str) -> str:
    """Where the new graph's source goes. One like "hero_playercontrol.vnmgraph+haze.vnmgraph" is a variation, which the compiler makes"""
    return f"animgraphs/dms/src/{hero_id}/{Path(path.split('+')[0]).name}" if variation(path) else path


def made_as(hero_id: str, path: str) -> str:
    v = variation(path)
    return source(hero_id, path) + (f"+{v}.vnmgraph" if v else "") + "_c"


def doc(kept: str, c: Control, states: list[State]) -> str:
    pid = {n: ag2.gid(f"param_{n}") for n, _k in c.params}
    params = "".join(
        f'{{ _class = "CNmGraphDoc{k}ControlParameterNode" m_name = "{n}" m_ID = "{pid[n]}" m_position = [0.0, 0.0] m_floatingComment = "" m_pChildGraph = null '
        f'm_pSecondaryGraph = null m_inputPins = [] m_outputPins = [ {ag2.kv3_pin(ag2.gid("param_out_" + n), "Value", k, multi=True)} ] '
        f'm_resultType = "{k}" m_parameterGroup = "BaseParams" }},\n' for n, k in c.params)
    made = [ag2.make_refgraph_state("PlayerControl", kept, 0.0, 0.0)]
    ways = []
    for i, s in enumerate(states):
        made.append(ag2.make_clip_state(f"Taunt_{s.name}", s.clip, s.loops, 320.0, 240.0 + i * 180, execute_events=[*(FREE_HANDS if s.hides_weapon else []), EMOTE]))
        ways.append((f"Taunt_{s.name}", made[-1][0], pid[STATE], STATE, "Matches", [s.name], 0.15))
    ways.append(("PlayerControl", made[0][0], pid[STATE], STATE, "DoesntMatch", [s.name for s in states], 0.2))
    nodes: list[str] = []
    conns: list[str] = []
    for i, w in enumerate(ways):
        n, k = ag2.make_global_transition_nodes(*w, y_offset=i * 140.0)
        nodes += n
        conns += k
    bare = 'm_floatingComment = "" m_position = [0.0, 0.0] m_pChildGraph = null'

    def flow(tag: str, kind: str, inside: str = "", wires: str = "") -> str:
        return (f'{{ _class = "CNmGraphDocFlowGraph" m_ID = "{ag2.gid(tag)}" m_nodes = [ {inside} ] m_graphType = "{kind}" m_viewOffset = [0.0, 0.0] '
                f'm_flViewZoom = 1.0 m_connections = [ {wires} ] }}')

    def conduit(cls: str, tag: str, graph: str) -> str:
        return (f'{{ _class = "{cls}" m_ID = "{ag2.gid(tag)}" m_name = "" {bare} m_pSecondaryGraph = {graph} m_inputPins = [] m_outputPins = [] '
                f'm_resultType = "Special" }}')

    entry = conduit("CNmGraphDocEntryStateOverrideConduitNode", "entry_override_conduit", flow(
        "entry_override_fg", "EntryOverrideTree", f'{{ _class = "CNmGraphDocEntryStateOverrideConditionsNode" m_ID = "{ag2.gid("entry_override_conds")}" '
        f'm_name = "" {bare} m_pSecondaryGraph = null m_inputPins = [] m_outputPins = [] m_resultType = "Special" m_pinToStateMapping = [] }}'))
    everywhere = conduit("CNmGraphDocGlobalTransitionConduitNode", "global_transition_conduit",
                         flow("global_transition_fg", "GlobalTransitionConduit", ",\n".join(nodes), ",\n".join(conns)))
    machine, out, end, end_in = (ag2.gid(t) for t in ("sm_dms", "sm_out", "root_res", "root_res_in"))
    inside = ",\n".join([entry, everywhere, *(k for _id, k in made)])
    var = variation(c.path)
    more = f', {{ m_ID = "{var}" m_parentID = "Default" m_skeleton = resource_name:"{c.skeleton}" }}' if var else ""
    return f'''<!-- kv3 encoding:text:version{{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d}} format:generic:version{{7412167c-06e9-4698-aff2-e63eb59037e7}} -->
{{
\t_class = "CNmGraphDocument"
\tm_nVersion = 1
\tm_pRootGraph = {{ _class = "CNmGraphDocFlowGraph" m_ID = "{ag2.gid("root_fg")}" m_nodes = [
{{ _class = "CNmGraphDocPoseResultNode" m_ID = "{end}" m_name = "" {bare} m_pSecondaryGraph = null m_inputPins = [ {ag2.kv3_pin(end_in, "Out", "Pose")} ] m_outputPins = [] m_resultType = "Pose" }},
{params}
{{ _class = "CNmGraphDocStateMachineNode" m_ID = "{machine}" m_name = "DMS_Taunts" m_position = [320.0, 120.0] m_floatingComment = "" m_pChildGraph = {{ _class = "CNmGraphDocStateMachineGraph" m_ID = "{ag2.gid("sm_fg")}" m_nodes = [
{inside}
] m_graphType = "StateMachine" m_viewOffset = [0.0, 0.0] m_flViewZoom = 1.0 m_entryStateID = "{made[0][0]}" }} m_pSecondaryGraph = null m_inputPins = [] m_outputPins = [ {ag2.kv3_pin(out, "Pose", "Pose")} ] m_resultType = "Pose" }}
] m_graphType = "BlendTree" m_viewOffset = [0.0, 0.0] m_flViewZoom = 1.0 m_connections = [ {ag2.kv3_conn("root_sm_to_out", machine, out, end, end_in)} ] }}
\tm_variationHierarchy = {{ m_variations = [ {{ m_ID = "Default" m_parentID = "" m_skeleton = resource_name:"{c.skeleton}" }}{more} ] }}
}}
'''


def read_back(game: Game, data: bytes) -> dict[str, Any]:
    """What a compiled graph holds, for checks: "params", "skeleton", "files" and "variation"."""
    m = re.search(r'm_variationID = "([^"]*)"', _data(game, data))
    return {**_read(game, data), "variation": m[1] if m else ""}
