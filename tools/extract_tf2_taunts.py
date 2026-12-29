"""Extract official TF2 Heavy taunt animations (MDL v48) and audio from TF2 VPKs and retarget onto Abrams."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

try:
    from tools import anim_core
except ImportError:
    import anim_core

from generate_placeholder_taunts import (
    CLIPS_DIR,
    PROJECT_ROOT,
    SKEL_JSON,
    SOUNDS_DIR,
    q_euler,
    q_mul,
    q_norm,
    write_anim_dmx,
    write_vnmclip,
)

TF2_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Team Fortress 2\tf")

STUDIO_ANIM_RAWPOS = 0x01
STUDIO_ANIM_RAWROT = 0x02
STUDIO_ANIM_ANIMPOS = 0x04
STUDIO_ANIM_ANIMROT = 0x08
STUDIO_ANIM_DELTA = 0x10
STUDIO_ANIM_RAWROT2 = 0x20
STUDIO_DESC_DELTA = 0x04

TF2_TO_ABRAMS = {
    "bip_pelvis": "pelvis",
    "bip_spine_0": "spine_0",
    "bip_spine_1": "spine_1",
    "bip_spine_2": "spine_2",
    "bip_spine_3": "spine_3",
    "bip_neck": "neck_0",
    "bip_head": "head",
    "bip_collar_L": "clavicle_L",
    "bip_upperArm_L": "arm_upper_L",
    "bip_lowerArm_L": "arm_lower_L",
    "bip_hand_L": "hand_L",
    "bip_collar_R": "clavicle_R",
    "bip_upperArm_R": "arm_upper_R",
    "bip_lowerArm_R": "arm_lower_R",
    "bip_hand_R": "hand_R",
    "bip_hip_L": "leg_upper_L",
    "bip_knee_L": "leg_lower_L",
    "bip_foot_L": "ankle_L",
    "bip_hip_R": "leg_upper_R",
    "bip_knee_R": "leg_lower_R",
    "bip_foot_R": "ankle_R",
}


def load_vpk_index(vpk_dir_path: Path) -> tuple[int, dict[str, tuple[int, int, int, bytes]]]:
    entries: dict[str, tuple[int, int, int, bytes]] = {}
    with vpk_dir_path.open("rb") as f:
        sig, ver, tree_size = struct.unpack("<III", f.read(12))
        if sig != 0x55AA1234:
            raise RuntimeError(f"Bad VPK sig in {vpk_dir_path}")
        hdr = 28 if ver == 2 else 12
        if ver == 2:
            f.read(16)
        data_off = hdr + tree_size

        def rs() -> str:
            buf = bytearray()
            while True:
                c = f.read(1)
                if not c or c == b"\x00":
                    break
                buf.extend(c)
            return buf.decode("utf-8", errors="replace")

        while True:
            ext = rs()
            if not ext:
                break
            while True:
                p = rs()
                if not p:
                    break
                while True:
                    name = rs()
                    if not name:
                        break
                    _crc, preload, arch, off, length, _term = struct.unpack("<IHHIIH", f.read(18))
                    pb = f.read(preload) if preload else b""
                    rel = ("" if p == " " else p + "/") + name + "." + ext
                    entries[rel] = (arch, off, length, pb)
    return data_off, entries


def read_vpk_entry(vpk_dir_path: Path, data_off: int, entry: tuple[int, int, int, bytes]) -> bytes:
    arch, off, length, pb = entry
    out = bytearray(pb)
    if length > 0:
        prefix = vpk_dir_path.name.replace("_dir.vpk", "")
        src = vpk_dir_path if arch == 0x7FFF else vpk_dir_path.parent / f"{prefix}_{arch:03d}.vpk"
        with src.open("rb") as f:
            f.seek((data_off + off) if arch == 0x7FFF else off)
            out.extend(f.read(length))
    return bytes(out)


def q_conj(q: list[float]) -> list[float]:
    return [-q[0], -q[1], -q[2], q[3]]


def q_rot_vec(q: list[float], v: list[float]) -> list[float]:
    r = q_mul(q_mul(q, [v[0], v[1], v[2], 0.0]), q_conj(q))
    return [r[0], r[1], r[2]]


def euler_rad_to_quat(rx: float, ry: float, rz: float) -> list[float]:
    return q_euler(math.degrees(rx), math.degrees(ry), math.degrees(rz))


def float16_to_float(bits: int) -> float:
    sign = -1.0 if (bits & 0x8000) else 1.0
    exp = (bits >> 10) & 0x1F
    mant = bits & 0x3FF
    if exp == 0:
        return sign * (mant / 1024.0) * (2.0 ** -14)
    if exp == 31:
        return 0.0
    return sign * (1.0 + mant / 1024.0) * (2.0 ** (exp - 15))


def decode_quat48(raw: bytes) -> list[float]:
    x_raw, y_raw, z_raw = struct.unpack("<HHH", raw)
    x = (x_raw - 32768) / 32768.0
    y = (y_raw - 32768) / 32768.0
    z_val = z_raw & 0x7FFF
    z = (z_val - 16384) / 16384.0
    wsign = (z_raw >> 15) & 1
    w2 = max(0.0, 1.0 - (x * x + y * y + z * z))
    w = math.sqrt(w2)
    if wsign:
        w = -w
    return q_norm([x, y, z, w])


def decode_quat64(raw: bytes) -> list[float]:
    val = struct.unpack("<Q", raw)[0]
    xi = val & 0x1FFFFF
    yi = (val >> 21) & 0x1FFFFF
    zi = (val >> 42) & 0x1FFFFF
    wsign = (val >> 63) & 1
    x = (xi - 1048576) / 1048576.5
    y = (yi - 1048576) / 1048576.5
    z = (zi - 1048576) / 1048576.5
    w2 = max(0.0, 1.0 - (x * x + y * y + z * z))
    w = math.sqrt(w2)
    if wsign:
        w = -w
    return q_norm([x, y, z, w])


def decode_vec48(raw: bytes) -> list[float]:
    a, b, c = struct.unpack("<HHH", raw)
    return [float16_to_float(a), float16_to_float(b), float16_to_float(c)]


def read_anim_value(buf: bytes, offset: int, frame: int) -> int:
    """Decode Valve RLE mstudioanimvalue_t at byte offset for local frame index."""
    k = frame
    pos = offset
    while True:
        valid, total = buf[pos], buf[pos + 1]
        if total == 0:
            return 0
        if k < total:
            idx = min(k, max(0, valid - 1))
            return struct.unpack_from("<h", buf, pos + 2 + idx * 2)[0]
        k -= total
        pos += (1 + valid) * 2


def parse_mdl_bones(mdl: bytes) -> list[dict]:
    numbones, boneindex = struct.unpack_from("<ii", mdl, 156)
    bones = []
    for i in range(numbones):
        base = boneindex + i * 216
        sznameindex, parent = struct.unpack_from("<ii", mdl, base)
        end = mdl.find(b"\x00", base + sznameindex)
        name = mdl[base + sznameindex : end].decode("utf-8", errors="replace")
        pos = list(struct.unpack_from("<3f", mdl, base + 32))
        quat = list(struct.unpack_from("<4f", mdl, base + 44))
        rot = list(struct.unpack_from("<3f", mdl, base + 60))
        posscale = list(struct.unpack_from("<3f", mdl, base + 72))
        rotscale = list(struct.unpack_from("<3f", mdl, base + 84))
        bones.append(
            {
                "index": i,
                "name": name,
                "parent": parent,
                "pos": pos,
                "quat": quat,
                "rot": rot,
                "posscale": posscale,
                "rotscale": rotscale,
            }
        )
    return bones


def full_animations(mdl: bytes) -> list[dict[str, Any]]:
    """The animations in a .mdl that move the whole body, taunts first."""
    numlocalanim, localanimindex = struct.unpack_from("<ii", mdl, 180)
    anims = []
    for i in range(numlocalanim):
        base = localanimindex + i * 100
        sznameindex, fps, flags, numframes = struct.unpack_from("<ifii", mdl, base + 4)
        name_off = base + sznameindex
        name = mdl[name_off:mdl.find(b"\x00", name_off)].decode("utf-8", errors="replace")
        if not name or name.startswith("a_"):
            continue
        if flags & STUDIO_DESC_DELTA or numframes < 2:
            continue
        is_taunt = any(k in name.lower() for k in ("taunt", "laugh", "russian", "kazotsky", "conga", "mannrobics", "dance"))
        anims.append({
            "name": name,
            "fps": round(fps, 2),
            "frames": numframes,
            "duration": round((numframes - 1) / max(1.0, fps), 2),
            "is_taunt": is_taunt,
        })
    anims.sort(key=lambda a: (not a["is_taunt"], a["name"].lower()))
    return anims


def decode_mdl_anim(mdl: bytes, bones: list[dict], target_anim_name: str) -> tuple[float, int, list[list[tuple[list[float], list[float]]]]]:
    """Decode all frames of a named mstudioanimdesc_t into per-frame (pos, quat) for all MDL bones."""
    numlocalanim, localanimindex = struct.unpack_from("<ii", mdl, 180)
    anim_base = None
    for i in range(numlocalanim):
        b = localanimindex + i * 100
        sznameindex = struct.unpack_from("<i", mdl, b + 4)[0]
        end = mdl.find(b"\x00", b + sznameindex)
        nm = mdl[b + sznameindex : end].decode("utf-8", errors="replace")
        if nm == target_anim_name:
            anim_base = b
            break
    if anim_base is None:
        raise RuntimeError(f"Animation {target_anim_name!r} not found in heavy_animations.mdl")

    _baseptr, _szname, fps, anim_flags, numframes = struct.unpack_from("<iifii", mdl, anim_base)
    animblock, animindex = struct.unpack_from("<ii", mdl, anim_base + 52)
    sectionindex, sectionframes = struct.unpack_from("<ii", mdl, anim_base + 80)
    if animblock != 0:
        raise RuntimeError(f"Expected animblock==0 for {target_anim_name}, got {animblock}")

    is_delta = bool(anim_flags & STUDIO_DESC_DELTA)
    numbones = len(bones)
    frames_out: list[list[tuple[list[float], list[float]]]] = []

    for f in range(numframes):
        if sectionframes > 0 and sectionindex != 0:
            sec = f // sectionframes
            local_f = f % sectionframes
            if numframes > sectionframes and f == numframes - 1:

                sec, local_f = numframes // sectionframes + 1, 0
            _, sec_anim_off = struct.unpack_from("<ii", mdl, anim_base + sectionindex + sec * 8)
            cur = anim_base + sec_anim_off
        else:
            local_f = f
            cur = anim_base + animindex


        frame_pose: list[tuple[list[float], list[float]]] = [
            ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]) if is_delta else (list(b["pos"]), list(b["quat"]))
            for b in bones
        ]

        while True:
            bone_idx = mdl[cur]
            flags = mdl[cur + 1]
            nextoffset = struct.unpack_from("<h", mdl, cur + 2)[0]
            if bone_idx == 255 or bone_idx >= numbones:
                break

            ptr = cur + 4
            binfo = bones[bone_idx]
            pos = list(frame_pose[bone_idx][0])
            quat = list(frame_pose[bone_idx][1])

            if flags & STUDIO_ANIM_RAWROT2:
                quat = decode_quat64(mdl[ptr : ptr + 8])
                ptr += 8
            elif flags & STUDIO_ANIM_RAWROT:
                quat = decode_quat48(mdl[ptr : ptr + 6])
                ptr += 6

            if flags & STUDIO_ANIM_RAWPOS:
                pos = decode_vec48(mdl[ptr : ptr + 6])
                ptr += 6

            if flags & STUDIO_ANIM_ANIMROT:
                rot_hdr = ptr
                ox, oy, oz = struct.unpack_from("<hhh", mdl, rot_hdr)
                base = [0.0, 0.0, 0.0] if is_delta else binfo["rot"]
                rx = base[0] + (read_anim_value(mdl, rot_hdr + ox, local_f) * binfo["rotscale"][0] if ox else 0.0)
                ry = base[1] + (read_anim_value(mdl, rot_hdr + oy, local_f) * binfo["rotscale"][1] if oy else 0.0)
                rz = base[2] + (read_anim_value(mdl, rot_hdr + oz, local_f) * binfo["rotscale"][2] if oz else 0.0)
                quat = euler_rad_to_quat(rx, ry, rz)
                ptr += 6

            if flags & STUDIO_ANIM_ANIMPOS:
                pos_hdr = ptr
                px_off, py_off, pz_off = struct.unpack_from("<hhh", mdl, pos_hdr)
                px = (0.0 if is_delta else binfo["pos"][0]) + (read_anim_value(mdl, pos_hdr + px_off, local_f) * binfo["posscale"][0] if px_off else 0.0)
                py = (0.0 if is_delta else binfo["pos"][1]) + (read_anim_value(mdl, pos_hdr + py_off, local_f) * binfo["posscale"][1] if py_off else 0.0)
                pz = (0.0 if is_delta else binfo["pos"][2]) + (read_anim_value(mdl, pos_hdr + pz_off, local_f) * binfo["posscale"][2] if pz_off else 0.0)
                pos = [px, py, pz]
                ptr += 6

            frame_pose[bone_idx] = (pos, quat)
            if nextoffset <= 0:
                break
            cur += nextoffset

        frames_out.append(frame_pose)

    return fps, numframes, frames_out


def finish_local_frames(a_bones: list[dict], lp: np.ndarray, lq: np.ndarray, hide_props: bool = True) -> list[dict[str, tuple[list[float], list[float]]]]:
    """Set the game's foot IK targets and props to match a finished body animation, then split it into frames."""
    rig = anim_core.rig_for(a_bones)
    lp, lq = np.array(lp), np.array(lq)
    wp, wq = rig.fk(lp, lq)

    def place(name: str, pos: np.ndarray, rot: np.ndarray | None) -> None:
        i = rig.idx[name]
        pa = rig.parent[i]
        if pa < 0:
            lp[:, i] = pos
            if rot is not None:
                lq[:, i] = rot
            return
        inv = anim_core.qconj(wq[:, pa])
        lp[:, i] = anim_core.qrot(inv, pos - wp[:, pa])
        if rot is not None:
            lq[:, i] = anim_core.qmul(inv, rot)

    for ik, src in (("leg_L_IKTARGET", "ankle_L"), ("leg_R_IKTARGET", "ankle_R"), ("arm_L_IKTARGET", "hand_L"), ("arm_R_IKTARGET", "hand_R")):
        if ik in rig.idx and src in rig.idx:
            place(ik, wp[:, rig.idx[src]], wq[:, rig.idx[src]])
    if hide_props:
        for prop in ("weaponPivot", "book_0", "holster_book_0", "holster_gun_0"):
            if prop in rig.idx:
                place(prop, np.array([0.0, 0.0, -500.0]), None)
    elif "weaponPivot" in rig.idx and "pelvis" in rig.idx:
        w, p = rig.idx["weaponPivot"], rig.idx["pelvis"]
        place("weaponPivot", rig.rest_wp[w] + wp[:, p] - rig.rest_wp[p], None)
    return anim_core.arrays_to_frames(a_bones, lp, anim_core.qnorm(lq))


def add_laugh_performance(a_bones: list[dict], lp: np.ndarray, lq: np.ndarray, fps: float) -> np.ndarray:
    """Open the jaw in laugh bursts that follow how hard the body is heaving (the TF2 clip has no face animation)."""
    rig = anim_core.rig_for(a_bones)
    if "jaw" not in rig.idx or "head" not in rig.idx:
        return lq
    n = len(lq)
    wp, _ = rig.fk(lp, lq)
    speed = np.linalg.norm(np.gradient(wp[:, rig.idx["head"]], axis=0), axis=1)
    k = np.hanning(int(fps * 0.5) | 1)
    energy = np.convolve(np.pad(speed, len(k) // 2, mode="edge"), k / k.sum(), mode="valid")
    energy = np.clip(energy / max(1e-6, np.percentile(energy, 85)), 0.0, 1.0)
    t = np.arange(n) / fps
    phase = np.cumsum(3.6 + 1.3 * energy) / fps
    breath = 0.5 - 0.5 * np.cos(2.0 * np.pi * t / 1.7)
    ha = (0.5 - 0.5 * np.cos(2.0 * np.pi * phase)) ** 0.7
    deg = 5.0 + (8.0 + 11.0 * energy) * ha * (0.45 + 0.55 * breath)
    fade = np.clip(np.minimum(t / 0.3, (t[-1] - t) / 0.4), 0.0, 1.0)
    j = rig.idx["jaw"]
    axis = anim_core.qrot(anim_core.qconj(rig.rest_wq[j]), np.array([0.0, 1.0, 0.0]))
    lq = np.array(lq)
    lq[:, j] = anim_core.qmul(rig.rot[j], anim_core.qaxis(axis, deg * fade))
    return lq


def retarget_clip(
    h_bones: list[dict],
    h_frames: list[list[tuple[list[float], list[float]]]],
    a_bones: list[dict],
    fps: float = 30.0,
    add_laugh_jaw: bool = False,
    looping: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """TF2 frames -> hero local transforms, cleaned up and (when looping) cut to the part that loops without a pop."""
    lp, lq = anim_core.retarget_tf2(h_bones, h_frames, a_bones)
    rig = anim_core.rig_for(a_bones)
    lq = anim_core.push_arms_out(rig, lp, lq)
    if looping and len(lq) > 24:
        core = [rig.idx[n] for n in TF2_TO_ABRAMS.values() if n in rig.idx]
        s, e, _err = anim_core.find_loop(lq, lp[:, rig.idx["pelvis"]], core)
        lp, lq = anim_core.close_loop(lp[s:e + 1], lq[s:e + 1])
    if add_laugh_jaw:
        lq = add_laugh_performance(a_bones, lp, lq, fps)
    tail = [rig.idx[n] for n in [f"tail_{k}" for k in range(20)] + ["tail_end"] if n in rig.idx]
    lq = anim_core.simulate_chain(rig, lp, lq, tail, fps, looping)
    return lp, lq


def retarget_to_abrams(
    h_bones: list[dict],
    h_frames: list[list[tuple[list[float], list[float]]]],
    a_bones: list[dict],
    clip_name: str,
    add_laugh_jaw: bool = False,
    looping: bool = False,
    fps: float = 30.0,
    hide_props: bool = True,
) -> list[dict[str, tuple[list[float], list[float]]]]:
    lp, lq = retarget_clip(h_bones, h_frames, a_bones, fps, add_laugh_jaw, looping)
    print(f"[{clip_name}] {len(h_frames)} source frames -> {len(lq)} frames")
    return finish_local_frames(a_bones, lp, lq, hide_props)


def write_direct_dmx(a_bones: list[dict], frames: list[dict[str, tuple[list[float], list[float]]]], out_dmx: Path, clip_name: str, fps: int = 30,
                     model: str = "abrams") -> None:
    """Write KeyValues2 DMX directly from precomputed local (pos, quat) per bone."""


    from generate_placeholder_taunts import det_uuid

    children_map: dict[int, list[dict]] = {b["index"]: [] for b in a_bones}
    roots: list[dict] = []
    for b in a_bones:
        if b["parent"] < 0:
            roots.append(b)
        else:
            children_map[b["parent"]].append(b)

    num_frames = len(frames)
    duration = (num_frames - 1) / float(fps)
    times_str = ", ".join(f'"{i / float(fps):.7g}"' for i in range(num_frames))

    q_y2z = [0.5, 0.5, 0.5, 0.5]
    q_z2y = [-0.5, -0.5, -0.5, 0.5]

    pos_logs: dict[str, list[str]] = {b["name"]: [] for b in a_bones}
    rot_logs: dict[str, list[str]] = {b["name"]: [] for b in a_bones}
    for fr in frames:
        for b in a_bones:
            bn = b["name"]
            p, q = fr[bn]
            if b["parent"] < 0:
                q = q_norm(q_mul(q, q_y2z))
            elif b["parent"] == 0:
                p = q_rot_vec(q_z2y, p)
                q = q_norm(q_mul(q_z2y, q))
            pos_logs[bn].append(f'"{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}"')
            rot_logs[bn].append(f'"{q[0]:.6g} {q[1]:.6g} {q[2]:.6g} {q[3]:.6g}"')

    lines: list[str] = [
        "<!-- dmx encoding keyvalues2 4 format model 22 -->",
        '"DmElement"',
        "{",
        f'    "id" "elementid" "{det_uuid(clip_name, "root")}"',
        '    "name" "string" "root"',
        '    "skeleton" "DmeModel"',
        "    {",
        f'        "id" "elementid" "{det_uuid(clip_name, "skeleton")}"',
        f'        "name" "string" "{model}"',
        '        "transform" "DmeTransform"',
        "        {",
        f'            "id" "elementid" "{det_uuid(clip_name, "skel_xform")}"',
        '            "position" "vector3" "0 0 0"',
        '            "orientation" "quaternion" "0 0 0 1"',
        "        }",
        '        "shape" "element" ""',
        '        "visible" "bool" "1"',
        '        "children" "element_array"',
        "        [",
    ]

    def emit_joint(bone: dict, indent: str) -> None:
        bname = bone["name"]
        lines.append(f'{indent}"DmeJoint"')
        lines.append(f"{indent}{{")
        lines.append(f'{indent}    "id" "elementid" "{det_uuid(clip_name, "dag_" + bname)}"')
        lines.append(f'{indent}    "name" "string" "{bname}"')
        lines.append(f'{indent}    "transform" "element" "{det_uuid(clip_name, "xform_" + bname)}"')
        lines.append(f'{indent}    "shape" "element" ""')
        lines.append(f'{indent}    "visible" "bool" "1"')
        kids = children_map[bone["index"]]
        if not kids:
            lines.append(f'{indent}    "children" "element_array" [ ]')
        else:
            lines.append(f'{indent}    "children" "element_array"')
            lines.append(f"{indent}    [")
            for idx, k in enumerate(kids):
                emit_joint(k, indent + "        ")
                if idx < len(kids) - 1:
                    lines[-1] = lines[-1] + ","
            lines.append(f"{indent}    ]")
        lines.append(f"{indent}}}")

    for idx, r in enumerate(roots):
        emit_joint(r, "            ")
        if idx < len(roots) - 1:
            lines[-1] = lines[-1] + ","

    lines.extend(['        ]', '        "jointList" "element_array"', "        ["])
    for idx, b in enumerate(a_bones):
        comma = "," if idx < len(a_bones) - 1 else ""
        lines.append(f'            "element" "{det_uuid(clip_name, "dag_" + b["name"])}"{comma}')
    lines.extend(['        ]', '        "jointTransforms" "element_array"', "        ["])
    for idx, b in enumerate(a_bones):
        p = list(b["pos"])
        q = list(b["rot"])
        if b["parent"] < 0:
            p = q_rot_vec(q_y2z, p)
            q = q_norm(q_mul(q_y2z, q))
        elif b["parent"] == 0:
            p = q_rot_vec(q_z2y, p)
            q = q_norm(q_mul(q_z2y, q))
        lines.extend(
            [
                '            "DmeTransform"',
                "            {",
                f'                "id" "elementid" "{det_uuid(clip_name, "xform_" + b["name"])}"',
                f'                "name" "string" "{b["name"]}"',
                f'                "position" "vector3" "{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}"',
                f'                "orientation" "quaternion" "{q[0]:.6g} {q[1]:.6g} {q[2]:.6g} {q[3]:.6g}"',
                "            }" + ("," if idx < len(a_bones) - 1 else ""),
            ]
        )
    lines.extend(
        [
            "        ]",
            '        "baseStates" "element_array" [ ]',
            '        "axisSystem" "DmeAxisSystem"',
            "        {",
            f'            "id" "elementid" "{det_uuid(clip_name, "axissys")}"',
            '            "upAxis" "int" "3"',
            '            "forwardParity" "int" "1"',
            '            "coordSys" "int" "0"',
            "        }",
            "    }",
            '    "animationList" "DmeAnimationList"',
            "    {",
            f'        "id" "elementid" "{det_uuid(clip_name, "animlist")}"',
            '        "animations" "element_array"',
            "        [",
            '            "DmeChannelsClip"',
            "            {",
            f'                "id" "elementid" "{det_uuid(clip_name, "clip")}"',
            f'                "name" "string" "{clip_name}"',
            '                "timeFrame" "DmeTimeFrame"',
            "                {",
            f'                    "id" "elementid" "{det_uuid(clip_name, "tf")}"',
            '                    "start" "time" "0"',
            f'                    "duration" "time" "{duration:.7g}"',
            '                    "offset" "time" "0"',
            '                    "scale" "float" "1"',
            "                }",
            '                "color" "color" "0 0 0 0"',
            '                "text" "string" ""',
            '                "mute" "bool" "0"',
            '                "trackGroups" "element_array" [ ]',
            '                "displayScale" "float" "1"',
            '                "channels" "element_array"',
            "                [",
        ]
    )

    total_ch = len(a_bones) * 2
    ch_idx = 0
    for b in a_bones:
        bname = b["name"]
        xform_id = det_uuid(clip_name, "xform_" + bname)
        for attr, log_cls, layer_cls, arr_type, vals in [
            ("position", "DmeVector3Log", "DmeVector3LogLayer", "vector3_array", pos_logs[bname]),
            ("orientation", "DmeQuaternionLog", "DmeQuaternionLogLayer", "quaternion_array", rot_logs[bname]),
        ]:
            ch_idx += 1
            comma = "," if ch_idx < total_ch else ""
            suffix = "_p" if attr == "position" else "_o"
            lines.extend(
                [
                    '                    "DmeChannel"',
                    "                    {",
                    f'                        "id" "elementid" "{det_uuid(clip_name, "ch_" + bname + suffix)}"',
                    f'                        "name" "string" "{bname}{suffix}"',
                    '                        "fromElement" "element" ""',
                    '                        "fromAttribute" "string" ""',
                    '                        "fromIndex" "int" "0"',
                    f'                        "toElement" "element" "{xform_id}"',
                    f'                        "toAttribute" "string" "{attr}"',
                    '                        "toIndex" "int" "0"',
                    '                        "mode" "int" "3"',
                    f'                        "log" "{log_cls}"',
                    "                        {",
                    f'                            "id" "elementid" "{det_uuid(clip_name, "log_" + bname + suffix)}"',
                    '                            "layers" "element_array"',
                    "                            [",
                    f'                                "{layer_cls}"',
                    "                                {",
                    f'                                    "id" "elementid" "{det_uuid(clip_name, "lyr_" + bname + suffix)}"',
                    f'                                    "times" "time_array" [ {times_str} ]',
                    '                                    "curvetypes" "int_array" [ ]',
                    f'                                    "values" "{arr_type}" [ {", ".join(vals)} ]',
                    "                                }",
                    "                            ]",
                    "                        }",
                    f"                    }}{comma}",
                ]
            )

    lines.extend(
        [
            "                ]",
            f'                "frameRate" "float" "{fps}"',
            "            }",
            "        ]",
            "    }",
            "}",
            "",
        ]
    )

    out_dmx.parent.mkdir(parents=True, exist_ok=True)
    out_dmx.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    if not (TF2_DIR / "tf2_misc_dir.vpk").exists():
        raise RuntimeError(f"TF2 not found at {TF2_DIR}")

    a_bones = json.loads(SKEL_JSON.read_text(encoding="utf-8"))["bones"]

    misc_off, misc_ent = load_vpk_index(TF2_DIR / "tf2_misc_dir.vpk")
    mdl_bytes = read_vpk_entry(TF2_DIR / "tf2_misc_dir.vpk", misc_off, misc_ent["models/player/heavy_animations.mdl"])
    h_bones = parse_mdl_bones(mdl_bytes)

    for anim_name, clip_name, jaw in [
        ("@layer_taunt_laugh", "taunt_laugh", True),
        ("@taunt_russian", "taunt_kazotsky", False),
    ]:
        fps, nframes, h_frames = decode_mdl_anim(mdl_bytes, h_bones, anim_name)
        retargeted = retarget_to_abrams(h_bones, h_frames, a_bones, clip_name, add_laugh_jaw=jaw, looping=not jaw, fps=fps)
        out_dmx = CLIPS_DIR / f"{clip_name}.dmx"
        write_direct_dmx(a_bones, retargeted, out_dmx, clip_name, fps=int(round(fps)))
        write_vnmclip(CLIPS_DIR / f"{clip_name}.vnmclip", f"models/heroes_wip/abrams/clips/{clip_name}.dmx")
        print(f"Exported {clip_name}.dmx ({len(retargeted)} frames @ {fps}fps)")


    old_laugh = SOUNDS_DIR / "abrams_taunt_laugh.wav"
    if old_laugh.exists():
        old_laugh.unlink()

    vo_off, vo_ent = load_vpk_index(TF2_DIR / "tf2_sound_vo_english_dir.vpk")
    for idx, src_rel in enumerate(
        [
            "sound/vo/heavy_laughlong01.mp3",
            "sound/vo/heavy_laugherbigsnort01.mp3",
            "sound/vo/heavy_laughterbig04.mp3",
        ],
        start=1,
    ):
        dest = SOUNDS_DIR / f"abrams_taunt_laugh_0{idx}.mp3"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read_vpk_entry(TF2_DIR / "tf2_sound_vo_english_dir.vpk", vo_off, vo_ent[src_rel]))
        print(f"Extracted {src_rel} -> {dest.name}")

    smisc_off, smisc_ent = load_vpk_index(TF2_DIR / "tf2_sound_misc_dir.vpk")
    kaz_dest = SOUNDS_DIR / "abrams_taunt_kazotsky_lp.wav"
    kaz_dest.write_bytes(read_vpk_entry(TF2_DIR / "tf2_sound_misc_dir.vpk", smisc_off, smisc_ent["sound/music/cossack_sandvich.wav"]))
    print(f"Extracted sound/music/cossack_sandvich.wav -> {kaz_dest.name}")


if __name__ == "__main__":
    main()
