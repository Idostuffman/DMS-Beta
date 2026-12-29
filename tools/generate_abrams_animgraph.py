"""Pieces of an AnimGraph2 source file (KV3 CNmGraphDocument): pins, connections, states and transitions. `taunt_graph` puts them together."""

from __future__ import annotations

import uuid


def gid(tag: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"deadlocktauntmod.ag2.{tag}"))


def kv3_pin(pid: str, name: str, ptype: str, dyn: bool = False, multi: bool = False) -> str:
    return (
        "{\n"
        f'\t\t\t\t\t\t\tm_ID = "{pid}"\n'
        f'\t\t\t\t\t\t\tm_name = "{name}"\n'
        f'\t\t\t\t\t\t\tm_type = "{ptype}"\n'
        f'\t\t\t\t\t\t\tm_bIsDynamicPin = {"true" if dyn else "false"}\n'
        f'\t\t\t\t\t\t\tm_bAllowMultipleOutConnections = {"true" if multi else "false"}\n'
        "\t\t\t\t\t\t}"
    )


def kv3_conn(tag: str, from_node: str, out_pin: str, to_node: str, in_pin: str) -> str:
    return (
        "{\n"
        f'\t\t\t\t\t\t\tm_ID = "{gid("conn_" + tag)}"\n'
        f'\t\t\t\t\t\t\tm_fromNodeID = "{from_node}"\n'
        f'\t\t\t\t\t\t\tm_outputPinID = "{out_pin}"\n'
        f'\t\t\t\t\t\t\tm_toNodeID = "{to_node}"\n'
        f'\t\t\t\t\t\t\tm_inputPinID = "{in_pin}"\n'
        "\t\t\t\t\t\t}"
    )


def make_clip_state(
    state_name: str,
    clip_path: str,
    allow_looping: bool,
    pos_x: float,
    pos_y: float,
    execute_events: list[str] | None = None,
) -> tuple[str, str]:
    st_id = gid(f"state_{state_name}")
    fg_id = gid(f"fg_{state_name}")
    res_id = gid(f"res_{state_name}")
    res_in = gid(f"res_in_{state_name}")
    clip_id = gid(f"clip_{state_name}")
    clip_rev = gid(f"clip_rev_{state_name}")
    clip_rst = gid(f"clip_rst_{state_name}")
    clip_out = gid(f"clip_out_{state_name}")
    sec_fg_id = gid(f"sec_fg_{state_name}")
    sld_id = gid(f"sld_{state_name}")

    kv3 = f"""\t\t\t\t\t{{
\t\t\t\t\t\t_class = "CNmGraphDocStateNode"
\t\t\t\t\t\tm_ID = "{st_id}"
\t\t\t\t\t\tm_name = "{state_name}"
\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\tm_position = [{pos_x}, {pos_y}]
\t\t\t\t\t\tm_pChildGraph = {{
\t\t\t\t\t\t\t_class = "CNmGraphDocFlowGraph"
\t\t\t\t\t\t\tm_ID = "{fg_id}"
\t\t\t\t\t\t\tm_nodes = [
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocPoseResultNode"
\t\t\t\t\t\t\t\t\tm_ID = "{res_id}"
\t\t\t\t\t\t\t\t\tm_name = ""
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [500.0, 100.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(res_in, "Out", "Pose")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\t\t\t\tm_resultType = "Pose"
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocClipNode"
\t\t\t\t\t\t\t\t\tm_ID = "{clip_id}"
\t\t\t\t\t\t\t\t\tm_name = "{state_name}"
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [180.0, 100.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(clip_rev, "Play In Reverse", "Bool")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(clip_rst, "Reset Time", "Bool")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(clip_out, "Pose", "Pose")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_resultType = "Pose"
\t\t\t\t\t\t\t\t\tm_pDefaultVariationData = {{
\t\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocClipNode::CData"
\t\t\t\t\t\t\t\t\t\tm_clip = "{clip_path}"
\t\t\t\t\t\t\t\t\t\tm_variationTimeValue = -1.0
\t\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t\t\tm_overrides = []
\t\t\t\t\t\t\t\t\tm_bSampleRootMotion = false
\t\t\t\t\t\t\t\t\tm_bAllowLooping = {"true" if allow_looping else "false"}
\t\t\t\t\t\t\t\t\tm_flSpeedMultiplier = 1.0
\t\t\t\t\t\t\t\t\tm_nStartSyncEventOffset = 0
\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t\tm_graphType = "BlendTree"
\t\t\t\t\t\t\tm_viewOffset = [0.0, 0.0]
\t\t\t\t\t\t\tm_flViewZoom = 1.0
\t\t\t\t\t\t\tm_connections = [
\t\t\t\t\t\t\t\t{kv3_conn(state_name + "_pose", clip_id, clip_out, res_id, res_in)}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t}}
\t\t\t\t\t\tm_pSecondaryGraph = {{
\t\t\t\t\t\t\t_class = "CNmGraphDocFlowGraph"
\t\t\t\t\t\t\tm_ID = "{sec_fg_id}"
\t\t\t\t\t\t\tm_nodes = [
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocStateLayerDataNode"
\t\t\t\t\t\t\t\t\tm_ID = "{sld_id}"
\t\t\t\t\t\t\t\t\tm_name = ""
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [0.0, 0.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lw"), "Layer Weight", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lrw"), "Layer Root Motion Weight", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lm"), "Layer Mask", "BoneMask")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\t\t\t\tm_resultType = "Special"
\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t\tm_graphType = "ValueTree"
\t\t\t\t\t\t\tm_viewOffset = [0.0, 0.0]
\t\t\t\t\t\t\tm_flViewZoom = 1.0
\t\t\t\t\t\t\tm_connections = []
\t\t\t\t\t\t}}
\t\t\t\t\t\tm_inputPins = []
\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\tm_resultType = "Special"
\t\t\t\t\t\tm_type = "BlendTreeState"
\t\t\t\t\t\tm_cloneSourceStateID = "00000000-0000-0000-0000-000000000000"
\t\t\t\t\t\tm_events = []
\t\t\t\t\t\tm_entryEvents = []
\t\t\t\t\t\tm_executeEvents = [{", ".join(f'"{e}"' for e in (execute_events or []))}]
\t\t\t\t\t\tm_exitEvents = []
\t\t\t\t\t\tm_timeRemainingEvents = []
\t\t\t\t\t\tm_timeElapsedEvents = []
\t\t\t\t\t}}"""
    return st_id, kv3


def make_refgraph_state(state_name: str, graph_path: str, pos_x: float, pos_y: float) -> tuple[str, str]:
    st_id = gid(f"state_{state_name}")
    fg_id = gid(f"fg_{state_name}")
    res_id = gid(f"res_{state_name}")
    res_in = gid(f"res_in_{state_name}")
    ref_id = gid(f"ref_{state_name}")
    ref_out = gid(f"ref_out_{state_name}")
    sec_fg_id = gid(f"sec_fg_{state_name}")
    sld_id = gid(f"sld_{state_name}")

    kv3 = f"""\t\t\t\t\t{{
\t\t\t\t\t\t_class = "CNmGraphDocStateNode"
\t\t\t\t\t\tm_ID = "{st_id}"
\t\t\t\t\t\tm_name = "{state_name}"
\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\tm_position = [{pos_x}, {pos_y}]
\t\t\t\t\t\tm_pChildGraph = {{
\t\t\t\t\t\t\t_class = "CNmGraphDocFlowGraph"
\t\t\t\t\t\t\tm_ID = "{fg_id}"
\t\t\t\t\t\t\tm_nodes = [
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocPoseResultNode"
\t\t\t\t\t\t\t\t\tm_ID = "{res_id}"
\t\t\t\t\t\t\t\t\tm_name = ""
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [500.0, 100.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(res_in, "Out", "Pose")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\t\t\t\tm_resultType = "Pose"
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocReferencedGraphNode"
\t\t\t\t\t\t\t\t\tm_ID = "{ref_id}"
\t\t\t\t\t\t\t\t\tm_name = "Referenced Graph"
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [180.0, 100.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = []
\t\t\t\t\t\t\t\t\tm_outputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(ref_out, "Pose", "Pose")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_resultType = "Pose"
\t\t\t\t\t\t\t\t\tm_pDefaultVariationData = {{
\t\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocReferencedGraphNode::CData"
\t\t\t\t\t\t\t\t\t\tm_variation = "{graph_path}"
\t\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t\t\tm_overrides = []
\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t\tm_graphType = "BlendTree"
\t\t\t\t\t\t\tm_viewOffset = [0.0, 0.0]
\t\t\t\t\t\t\tm_flViewZoom = 1.0
\t\t\t\t\t\t\tm_connections = [
\t\t\t\t\t\t\t\t{kv3_conn(state_name + "_pose", ref_id, ref_out, res_id, res_in)}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t}}
\t\t\t\t\t\tm_pSecondaryGraph = {{
\t\t\t\t\t\t\t_class = "CNmGraphDocFlowGraph"
\t\t\t\t\t\t\tm_ID = "{sec_fg_id}"
\t\t\t\t\t\t\tm_nodes = [
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocStateLayerDataNode"
\t\t\t\t\t\t\t\t\tm_ID = "{sld_id}"
\t\t\t\t\t\t\t\t\tm_name = ""
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [0.0, 0.0]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lw"), "Layer Weight", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lrw"), "Layer Root Motion Weight", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gid(state_name + "_lm"), "Layer Mask", "BoneMask")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\t\t\t\tm_resultType = "Special"
\t\t\t\t\t\t\t\t}}
\t\t\t\t\t\t\t]
\t\t\t\t\t\t\tm_graphType = "ValueTree"
\t\t\t\t\t\t\tm_viewOffset = [0.0, 0.0]
\t\t\t\t\t\t\tm_flViewZoom = 1.0
\t\t\t\t\t\t\tm_connections = []
\t\t\t\t\t\t}}
\t\t\t\t\t\tm_inputPins = []
\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\tm_resultType = "Special"
\t\t\t\t\t\tm_type = "BlendTreeState"
\t\t\t\t\t\tm_cloneSourceStateID = "00000000-0000-0000-0000-000000000000"
\t\t\t\t\t\tm_events = []
\t\t\t\t\t\tm_entryEvents = []
\t\t\t\t\t\tm_executeEvents = []
\t\t\t\t\t\tm_exitEvents = []
\t\t\t\t\t\tm_timeRemainingEvents = []
\t\t\t\t\t\tm_timeElapsedEvents = []
\t\t\t\t\t}}"""
    return st_id, kv3


def make_global_transition_nodes(
    name: str,
    target_state_id: str,
    param_uuid: str,
    param_name: str,
    comparison: str,
    values: list[str],
    duration: float = 0.2,
    y_offset: float = 0.0,
) -> tuple[list[str], list[str]]:
    gt_id = gid(f"gt_{name}")
    gt_cond = gid(f"gt_cond_{name}")
    gt_dur = gid(f"gt_dur_{name}")
    gt_sync = gid(f"gt_sync_{name}")
    gt_bm = gid(f"gt_bm_{name}")
    gt_tsid = gid(f"gt_tsid_{name}")

    pref_id = gid(f"gt_pref_{name}")
    pref_out = gid(f"gt_pref_out_{name}")
    cmp_id = gid(f"gt_cmp_{name}")
    cmp_in = gid(f"gt_cmp_in_{name}")
    cmp_out = gid(f"gt_cmp_out_{name}")

    vals_str = ", ".join(f'"{v}"' for v in values)

    nodes = [
        f"""\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocGlobalTransitionNode"
\t\t\t\t\t\t\t\t\tm_ID = "{gt_id}"
\t\t\t\t\t\t\t\t\tm_name = "{name}"
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [100.0, {y_offset}]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gt_cond, "Condition", "Bool")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gt_dur, "Duration Override", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gt_sync, "Sync Event Override", "Float")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gt_bm, "Start Bone Mask", "BoneMask")},
\t\t\t\t\t\t\t\t\t\t{kv3_pin(gt_tsid, "Target Sync ID", "ID")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = []
\t\t\t\t\t\t\t\t\tm_resultType = "Special"
\t\t\t\t\t\t\t\t\tm_flDurationSeconds = {duration}
\t\t\t\t\t\t\t\t\tm_stateID = "{target_state_id}"
\t\t\t\t\t\t\t\t}}""",
        f"""\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocIDParameterReferenceNode"
\t\t\t\t\t\t\t\t\tm_ID = "{pref_id}"
\t\t\t\t\t\t\t\t\tm_name = "{param_name}"
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [-420.0, {y_offset}]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_inputPins = []
\t\t\t\t\t\t\t\t\tm_outputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(pref_out, "Value", "ID", multi=True)}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_resultType = "ID"
\t\t\t\t\t\t\t\t\tm_parameterValueType = "ID"
\t\t\t\t\t\t\t\t\tm_parameterUUID = "{param_uuid}"
\t\t\t\t\t\t\t\t\tm_parameterName = "{param_name}"
\t\t\t\t\t\t\t\t\tm_parameterGroup = "BaseParams"
\t\t\t\t\t\t\t\t}}""",
        f"""\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\t_class = "CNmGraphDocIDComparisonNode"
\t\t\t\t\t\t\t\t\tm_ID = "{cmp_id}"
\t\t\t\t\t\t\t\t\tm_name = ""
\t\t\t\t\t\t\t\t\tm_floatingComment = ""
\t\t\t\t\t\t\t\t\tm_position = [-180.0, {y_offset}]
\t\t\t\t\t\t\t\t\tm_pChildGraph = null
\t\t\t\t\t\t\t\t\tm_pSecondaryGraph = null
\t\t\t\t\t\t\t\t\tm_comparison = "{comparison}"
\t\t\t\t\t\t\t\t\tm_inputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(cmp_in, "ID", "ID")}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_outputPins = [
\t\t\t\t\t\t\t\t\t\t{kv3_pin(cmp_out, "Result", "Bool", multi=True)}
\t\t\t\t\t\t\t\t\t]
\t\t\t\t\t\t\t\t\tm_resultType = "Bool"
\t\t\t\t\t\t\t\t\tm_values = [ {vals_str} ]
\t\t\t\t\t\t\t\t}}""",
    ]
    conns = [
        kv3_conn(name + "_p2c", pref_id, pref_out, cmp_id, cmp_in),
        kv3_conn(name + "_c2gt", cmp_id, cmp_out, gt_id, gt_cond),
    ]
    return nodes, conns
