"""Extract Abrams' exact skeleton from Deadlock's pak01_dir.vpk and generate source DMX + .vnmskel."""

from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import tempfile
import uuid
from pathlib import Path

from tools import places

PROJECT_ROOT = places.HOME
DEADLOCK_CITADEL = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Deadlock\game\citadel")
CSDK_ROOT = Path("no CSDK yet")
RESOURCEINFO = CSDK_ROOT / "game" / "bin" / "win64" / "resourceinfo.exe"
RESOURCECOMPILER = CSDK_ROOT / "game" / "bin" / "win64" / "resourcecompiler.exe"
CSDK_GAME_CITADEL = CSDK_ROOT / "game" / "citadel"

SKEL_REL = "models/heroes_wip/abrams/abrams.vnmskel_c"
VANILLA_CLIP_RELS = [
    "models/heroes_wip/abrams/clips/ability_charge.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_charge_inair.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_charge_inair_down.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_charge_precast.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_leap_dive_intro.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_leap_dive_loop.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_leap_hover.vnmclip_c",
    "models/heroes_wip/abrams/clips/ability_leap_upwards.vnmclip_c",
]


def read_vpk_index(vpk_dir_file: Path) -> tuple[int, dict[str, tuple[int, int, int, bytes]]]:
    entries: dict[str, tuple[int, int, int, bytes]] = {}
    with vpk_dir_file.open("rb") as f:
        sig, ver, tree_size = struct.unpack("<III", f.read(12))
        if sig != 0x55AA1234:
            raise RuntimeError(f"Invalid VPK signature: {hex(sig)}")
        hdr_size = 28 if ver == 2 else 12
        if ver == 2:
            f.read(16)
        data_offset = hdr_size + tree_size

        def read_cstr() -> str:
            buf = bytearray()
            while True:
                b = f.read(1)
                if not b or b == b"\x00":
                    break
                buf.extend(b)
            return buf.decode("utf-8", errors="replace")

        while True:
            ext = read_cstr()
            if not ext:
                break
            while True:
                path = read_cstr()
                if not path:
                    break
                while True:
                    name = read_cstr()
                    if not name:
                        break
                    _crc, preload_bytes, archive_idx, offset, length, _term = struct.unpack("<IHHIIH", f.read(18))
                    preload = f.read(preload_bytes) if preload_bytes else b""
                    rel = ("" if path == " " else path + "/") + name + ("" if ext == " " else "." + ext)
                    entries[rel] = (archive_idx, offset, length, preload)
    return data_offset, entries


def extract_vpk_entry(vpk_dir: Path, data_offset: int, entry: tuple[int, int, int, bytes]) -> bytes:
    archive_idx, offset, length, preload = entry
    out = bytearray(preload)
    if length > 0:
        if archive_idx == 0x7FFF:
            src = vpk_dir / "pak01_dir.vpk"
            seek_pos = data_offset + offset
        else:
            src = vpk_dir / f"pak01_{archive_idx:03d}.vpk"
            seek_pos = offset
        with src.open("rb") as f:
            f.seek(seek_pos)
            out.extend(f.read(length))
    return bytes(out)


def parse_vnmskel_kv3(kv3_text: str) -> dict:
    def extract_array_block(key: str) -> str:
        m = re.search(rf"\b{re.escape(key)}\s*=\s*\[", kv3_text)
        if not m:
            raise RuntimeError(f"Could not find {key} in vnmskel DATA")
        start = m.end()
        depth = 1
        i = start
        while i < len(kv3_text) and depth > 0:
            c = kv3_text[i]
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
            i += 1
        return kv3_text[start : i - 1]

    bone_ids = re.findall(r'"([^"]+)"', extract_array_block("m_boneIDs"))
    parent_indices = [int(x) for x in re.findall(r"-?\d+", extract_array_block("m_parentIndices"))]
    pose_block = extract_array_block("m_parentSpaceReferencePose")


    poses = []

    for arr_match in re.finditer(r"\[([^\[\]]+)\]", pose_block):
        nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", arr_match.group(1))]
        if len(nums) == 8:
            poses.append(
                {
                    "pos": nums[0:3],
                    "scale": nums[3],
                    "rot": nums[4:8],
                }
            )

    if not (len(bone_ids) == len(parent_indices) == len(poses)):
        raise RuntimeError(
            f"Skeleton array mismatch: bones={len(bone_ids)}, parents={len(parent_indices)}, poses={len(poses)}"
        )

    bones = []
    for i, name in enumerate(bone_ids):
        bones.append(
            {
                "index": i,
                "name": name,
                "parent": parent_indices[i],
                "pos": poses[i]["pos"],
                "rot": poses[i]["rot"],
                "scale": poses[i]["scale"],
            }
        )
    return {"bones": bones}


def det_uuid(tag: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"deadlocktauntmod.abrams.{tag}"))


def format_vec3(v: list[float]) -> str:
    return f"{v[0]:.7g} {v[1]:.7g} {v[2]:.7g}"


def format_quat(q: list[float]) -> str:
    return f"{q[0]:.7g} {q[1]:.7g} {q[2]:.7g} {q[3]:.7g}"


def write_abrams_skel_dmx(bones: list[dict], out_path: Path) -> None:
    children_map: dict[int, list[dict]] = {b["index"]: [] for b in bones}
    roots: list[dict] = []
    for b in bones:
        if b["parent"] < 0:
            roots.append(b)
        else:
            children_map[b["parent"]].append(b)

    lines: list[str] = [
        "<!-- dmx encoding keyvalues2 4 format model 22 -->",
        '"DmElement"',
        "{",
        f'    "id" "elementid" "{det_uuid("root")}"',
        '    "name" "string" "root"',
        '    "skeleton" "DmeModel"',
        "    {",
        f'        "id" "elementid" "{det_uuid("skeleton")}"',
        '        "name" "string" "abrams"',
        '        "transform" "DmeTransform"',
        "        {",
        f'            "id" "elementid" "{det_uuid("skel_xform")}"',
        '            "position" "vector3" "0 0 0"',
        '            "orientation" "quaternion" "0 0 0 1"',
        "        }",
        '        "shape" "element" ""',
        '        "visible" "bool" "1"',
        '        "children" "element_array"',
        "        [",
    ]

    def emit_dag(bone: dict, indent: str) -> None:
        bname = bone["name"]
        dag_id = det_uuid(f"dag_{bname}")
        xform_id = det_uuid(f"xform_{bname}")
        lines.append(f'{indent}"DmeJoint"')
        lines.append(f"{indent}{{")
        lines.append(f'{indent}    "id" "elementid" "{dag_id}"')
        lines.append(f'{indent}    "name" "string" "{bname}"')
        lines.append(f'{indent}    "transform" "element" "{xform_id}"')
        lines.append(f'{indent}    "shape" "element" ""')
        lines.append(f'{indent}    "visible" "bool" "1"')
        kids = children_map[bone["index"]]
        if not kids:
            lines.append(f'{indent}    "children" "element_array" [ ]')
        else:
            lines.append(f'{indent}    "children" "element_array"')
            lines.append(f"{indent}    [")
            for idx, k in enumerate(kids):
                emit_dag(k, indent + "        ")
                if idx < len(kids) - 1:
                    lines[-1] = lines[-1] + ","
            lines.append(f"{indent}    ]")
        lines.append(f"{indent}}}")

    for idx, r in enumerate(roots):
        emit_dag(r, "            ")
        if idx < len(roots) - 1:
            lines[-1] = lines[-1] + ","

    lines.extend(
        [
            "        ]",
            '        "jointList" "element_array"',
            "        [",
        ]
    )
    for idx, b in enumerate(bones):
        comma = "," if idx < len(bones) - 1 else ""
        lines.append(f'            "element" "{det_uuid("dag_" + b["name"])}"{comma}')
    lines.extend(
        [
            "        ]",
            '        "jointTransforms" "element_array"',
            "        [",
        ]
    )
    def _qmul(a: list[float], b: list[float]) -> list[float]:
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return [
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ]

    def _qrot(q: list[float], v: list[float]) -> list[float]:
        r = _qmul(_qmul(q, [v[0], v[1], v[2], 0.0]), [-q[0], -q[1], -q[2], q[3]])
        return r[:3]

    q_y2z = [0.5, 0.5, 0.5, 0.5]
    q_z2y = [-0.5, -0.5, -0.5, 0.5]

    for idx, b in enumerate(bones):
        pos = list(b["pos"])
        rot = list(b["rot"])
        if b["parent"] < 0:
            pos = _qrot(q_y2z, pos)
            rot = _qmul(q_y2z, rot)
        elif b["parent"] == 0:
            pos = _qrot(q_z2y, pos)
            rot = _qmul(q_z2y, rot)
        lines.append('            "DmeTransform"')
        lines.append("            {")
        lines.append(f'                "id" "elementid" "{det_uuid("xform_" + b["name"])}"')
        lines.append(f'                "name" "string" "{b["name"]}"')
        lines.append(f'                "position" "vector3" "{format_vec3(pos)}"')
        lines.append(f'                "orientation" "quaternion" "{format_quat(rot)}"')
        lines.append("            }" + ("," if idx < len(bones) - 1 else ""))
    lines.extend(
        [
            "        ]",
            '        "baseStates" "element_array" [ ]',
            '        "upAxis" "string" "Z"',
            "    }",
            "}",
            "",
        ]
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_abrams_vnmskel(out_path: Path, bones: list[dict]) -> None:
    high_lod = ",\n".join(f'\t\t"{b["name"]}"' for b in bones[30:])
    kv3 = f"""<!-- kv3 encoding:text:version{{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d}} format:generic:version{{7412167c-06e9-4698-aff2-e63eb59037e7}} -->
{{
\t_class = "CNmSkeletonDocument"
\tm_nVersion = 0
\tm_sourceFilename = "models/heroes_wip/abrams/dmx/mesh/abrams_skel.dmx"
\tm_rootBoneName = "root_motion"
\tm_flGlobalScale = 1.0
\tm_bIsAttachableProp = false
\tm_secondarySkeletons = [  ]
\tm_highLODBones =
\t[
{high_lod}
\t]
\tm_boneMaskSetDefinitions = [  ]
\tm_previewModelName = "models/heroes_wip/abrams/abrams.vmdl"
}}
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(kv3, encoding="utf-8")


def main() -> None:
    data_offset, entries = read_vpk_index(DEADLOCK_CITADEL / "pak01_dir.vpk")
    if SKEL_REL not in entries:
        raise RuntimeError(f"{SKEL_REL} not found in Deadlock pak01_dir.vpk")

    skel_bytes = extract_vpk_entry(DEADLOCK_CITADEL, data_offset, entries[SKEL_REL])
    with tempfile.NamedTemporaryFile(suffix=".vnmskel_c", delete=False) as tf:
        tf.write(skel_bytes)
        tmp_path = Path(tf.name)

    try:
        res = subprocess.run(
            [
                str(RESOURCEINFO),
                "-game",
                str(CSDK_GAME_CITADEL),
                "-i",
                tmp_path.name,
                "-b",
                "DATA",
                "-baremode",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            cwd=tmp_path.parent,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        skel_data = parse_vnmskel_kv3(res.stdout)
    finally:
        tmp_path.unlink(missing_ok=True)

    json_path = places.SKELETON
    json_path.write_text(json.dumps(skel_data, indent=2), encoding="utf-8")
    print(f"Saved {len(skel_data['bones'])} Abrams bones to {json_path}")

    dmx_path = PROJECT_ROOT / "content" / "models" / "heroes_wip" / "abrams" / "dmx" / "mesh" / "abrams_skel.dmx"
    write_abrams_skel_dmx(skel_data["bones"], dmx_path)
    print(f"Wrote {dmx_path}")

    vnmskel_path = PROJECT_ROOT / "content" / "models" / "heroes_wip" / "abrams" / "abrams.vnmskel"
    write_abrams_vnmskel(vnmskel_path, skel_data["bones"])
    print(f"Wrote {vnmskel_path}")


    csdk_skel_c = CSDK_GAME_CITADEL / SKEL_REL
    csdk_skel_c.parent.mkdir(parents=True, exist_ok=True)
    csdk_skel_c.write_bytes(skel_bytes)
    print(f"Staged vanilla {SKEL_REL} into CSDK game/citadel")


    for rel in VANILLA_CLIP_RELS:
        dest = CSDK_GAME_CITADEL / rel
        if not dest.exists() and rel in entries:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(extract_vpk_entry(DEADLOCK_CITADEL, data_offset, entries[rel]))
            print(f"Staged vanilla ref into CSDK: {rel}")


if __name__ == "__main__":
    main()
