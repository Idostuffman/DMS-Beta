"""Generate procedural placeholder DMX/VNMCLIP taunt animations and WAV audio for Abrams."""

from __future__ import annotations

import json
import math
import struct
import uuid
import wave
from pathlib import Path

from tools import places

PROJECT_ROOT = places.HOME
SKEL_JSON = places.SKELETON
CLIPS_DIR = PROJECT_ROOT / "content" / "models" / "heroes_wip" / "abrams" / "clips"
SOUNDS_DIR = PROJECT_ROOT / "content" / "sounds" / "taunts" / "abrams"


def q_mul(a: list[float], b: list[float]) -> list[float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


def q_norm(q: list[float]) -> list[float]:
    l = math.sqrt(sum(c * c for c in q))
    if l < 1e-8:
        return [0.0, 0.0, 0.0, 1.0]
    return [c / l for c in q]


def q_euler(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    """XYZ intrinsic Euler (degrees) -> [x, y, z, w]."""
    rx = math.radians(rx_deg) * 0.5
    ry = math.radians(ry_deg) * 0.5
    rz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    qx = [sx, 0.0, 0.0, cx]
    qy = [0.0, sy, 0.0, cy]
    qz = [0.0, 0.0, sz, cz]
    return q_norm(q_mul(qz, q_mul(qy, qx)))


def det_uuid(ns: str, tag: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"deadlocktauntmod.{ns}.{tag}"))


def write_anim_dmx(
    bones: list[dict],
    out_dmx: Path,
    clip_name: str,
    fps: int,
    num_frames: int,
    frame_fn,
) -> None:
    """Emit a KeyValues2 DMX file with DmeModel + DmeAnimationList for resourcecompiler."""
    children_map: dict[int, list[dict]] = {b["index"]: [] for b in bones}
    roots: list[dict] = []
    for b in bones:
        if b["parent"] < 0:
            roots.append(b)
        else:
            children_map[b["parent"]].append(b)

    ref_by_name = {b["name"]: b for b in bones}
    duration = (num_frames - 1) / float(fps)
    times = [f"{i / float(fps):.7g}" for i in range(num_frames)]
    times_str = ", ".join(f'"{t}"' for t in times)


    pos_logs: dict[str, list[str]] = {b["name"]: [] for b in bones}
    rot_logs: dict[str, list[str]] = {b["name"]: [] for b in bones}

    for f in range(num_frames):
        t = f / float(fps)
        offsets = frame_fn(f, t, duration)
        for b in bones:
            bname = b["name"]
            base_p = b["pos"]
            base_q = b["rot"]
            dp, dq_euler = offsets.get(bname, ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]))
            p = [base_p[0] + dp[0], base_p[1] + dp[1], base_p[2] + dp[2]]
            dq = q_euler(dq_euler[0], dq_euler[1], dq_euler[2])
            q = q_norm(q_mul(base_q, dq))
            pos_logs[bname].append(f'"{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}"')
            rot_logs[bname].append(f'"{q[0]:.6g} {q[1]:.6g} {q[2]:.6g} {q[3]:.6g}"')

    lines: list[str] = [
        "<!-- dmx encoding keyvalues2 4 format model 22 -->",
        '"DmElement"',
        "{",
        f'    "id" "elementid" "{det_uuid(clip_name, "root")}"',
        '    "name" "string" "root"',
        '    "skeleton" "DmeModel"',
        "    {",
        f'        "id" "elementid" "{det_uuid(clip_name, "skeleton")}"',
        '        "name" "string" "abrams"',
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
    for idx, b in enumerate(bones):
        comma = "," if idx < len(bones) - 1 else ""
        lines.append(f'            "element" "{det_uuid(clip_name, "dag_" + b["name"])}"{comma}')
    lines.extend(['        ]', '        "jointTransforms" "element_array"', "        ["])
    for idx, b in enumerate(bones):
        p = b["pos"]
        q = b["rot"]
        lines.extend(
            [
                '            "DmeTransform"',
                "            {",
                f'                "id" "elementid" "{det_uuid(clip_name, "xform_" + b["name"])}"',
                f'                "name" "string" "{b["name"]}"',
                f'                "position" "vector3" "{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}"',
                f'                "orientation" "quaternion" "{q[0]:.6g} {q[1]:.6g} {q[2]:.6g} {q[3]:.6g}"',
                "            }" + ("," if idx < len(bones) - 1 else ""),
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

    total_ch = len(bones) * 2
    ch_idx = 0
    for b in bones:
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


def write_vnmclip(out_vnmclip: Path, dmx_rel: str, skeleton: str = "models/heroes_wip/abrams/abrams.vnmskel") -> None:
    skeleton = skeleton.replace("/", r"\\")
    kv3 = f"""<!-- kv3 encoding:text:version{{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d}} format:generic:version{{7412167c-06e9-4698-aff2-e63eb59037e7}} -->
{{
\t_class = "CNmClipDocument"
\tm_nVersion = 1
\tm_sourceFilename = "{dmx_rel}"
\tm_animationSkeletonName = "{skeleton}"
\tm_secondaryAnimationSkeletonNames = [  ]
\tm_eventTracks = [  ]
\tm_nStartFrame = -1
\tm_nEndFrame = -1
\tm_flDurationOverrideSeconds = -1.0
\tm_additiveType = "None"
\tm_additiveBaseFilename = ""
\tm_additiveBaseFrame = "FirstFrame"
\tm_nAdditiveBaseFrameIdx = 0
\tm_bonesToSampleInModelSpace = [  ]
}}
"""
    out_vnmclip.parent.mkdir(parents=True, exist_ok=True)
    out_vnmclip.write_text(kv3, encoding="utf-8")


def laugh_frame(_f: int, t: float, duration: float) -> dict[str, tuple[list[float], list[float]]]:
    """Schadenfreude / Laughing Taunt (4.0s): lean back, shake chest, point right hand, jaw laughs."""
    env = math.sin(math.pi * min(1.0, max(0.0, t / duration))) ** 0.45
    shake = math.sin(t * 2.0 * math.pi * 4.5)
    jaw_open = max(0.0, math.sin(t * 2.0 * math.pi * 4.5))

    return {
        "pelvis": ([0.0, 0.0, -2.5 * env + 1.2 * abs(shake) * env], [0.0, -10.0 * env, 0.0]),
        "spine_0": ([0.0, 0.0, 0.0], [0.0, -8.0 * env + 5.0 * shake * env, 0.0]),
        "spine_1": ([0.0, 0.0, 0.0], [0.0, -10.0 * env + 6.0 * shake * env, 0.0]),
        "spine_2": ([0.0, 0.0, 0.0], [0.0, -8.0 * env + 5.0 * shake * env, 0.0]),
        "spine_3": ([0.0, 0.0, 0.0], [0.0, -6.0 * env + 4.0 * shake * env, 0.0]),
        "neck_0": ([0.0, 0.0, 0.0], [0.0, -12.0 * env + 6.0 * shake * env, 0.0]),
        "head": ([0.0, 0.0, 0.0], [0.0, -14.0 * env + 7.0 * shake * env, 4.0 * math.sin(t * 3.0) * env]),
        "jaw": ([0.0, 0.0, 0.0], [0.0, 22.0 * jaw_open * env, 0.0]),

        "clavicle_R": ([0.0, 0.0, 0.0], [0.0, 0.0, -12.0 * env]),
        "arm_upper_R": ([0.0, 0.0, 0.0], [-15.0 * env, -45.0 * env + 6.0 * shake * env, 30.0 * env]),
        "arm_lower_R": ([0.0, 0.0, 0.0], [0.0, 0.0, -15.0 * env]),

        "clavicle_L": ([0.0, 0.0, 0.0], [0.0, 0.0, 10.0 * env]),
        "arm_upper_L": ([0.0, 0.0, 0.0], [18.0 * env, 25.0 * env, -35.0 * env]),
        "arm_lower_L": ([0.0, 0.0, 0.0], [0.0, 0.0, 75.0 * env + 8.0 * shake * env]),

        "leg_upper_L": ([0.0, 0.0, 0.0], [0.0, 12.0 * env, 0.0]),
        "leg_lower_L": ([0.0, 0.0, 0.0], [0.0, -20.0 * env, 0.0]),
        "leg_upper_R": ([0.0, 0.0, 0.0], [0.0, 12.0 * env, 0.0]),
        "leg_lower_R": ([0.0, 0.0, 0.0], [0.0, -20.0 * env, 0.0]),
    }


def kazotsky_frame(_f: int, t: float, duration: float) -> dict[str, tuple[list[float], list[float]]]:
    """Kazotsky Kick (1.6s seamless 2-cycle loop): squat + folded arms + alternating kicks."""
    phase = (t / duration) * 2.0 * math.pi

    bounce = math.sin(phase * 2.0)
    kick_l = max(0.0, math.sin(phase))
    kick_r = max(0.0, -math.sin(phase))

    return {
        "pelvis": (
            [0.0, 0.0, -20.0 + 4.0 * bounce],
            [4.0 * math.cos(phase), 6.0, 8.0 * math.sin(phase)],
        ),
        "spine_0": ([0.0, 0.0, 0.0], [0.0, 6.0, 0.0]),
        "spine_1": ([0.0, 0.0, 0.0], [0.0, 5.0 + 3.0 * bounce, 0.0]),
        "spine_2": ([0.0, 0.0, 0.0], [0.0, 4.0, 0.0]),
        "head": ([0.0, 0.0, 0.0], [0.0, -10.0 - 4.0 * bounce, 6.0 * math.sin(phase)]),

        "clavicle_L": ([0.0, 0.0, 0.0], [0.0, 0.0, 15.0]),
        "arm_upper_L": ([0.0, 0.0, 0.0], [28.0, 38.0, -45.0]),
        "arm_lower_L": ([0.0, 0.0, 0.0], [0.0, 0.0, 92.0]),
        "clavicle_R": ([0.0, 0.0, 0.0], [0.0, 0.0, -15.0]),
        "arm_upper_R": ([0.0, 0.0, 0.0], [-28.0, 38.0, 45.0]),
        "arm_lower_R": ([0.0, 0.0, 0.0], [0.0, 0.0, -92.0]),

        "leg_upper_L": ([0.0, 0.0, 0.0], [0.0, 75.0 - 20.0 * kick_l, -12.0 * (1.0 - kick_l)]),
        "leg_lower_L": ([0.0, 0.0, 0.0], [0.0, -110.0 + 100.0 * kick_l, 0.0]),
        "ankle_L": ([0.0, 0.0, 0.0], [0.0, 30.0 - 20.0 * kick_l, 0.0]),

        "leg_upper_R": ([0.0, 0.0, 0.0], [0.0, 75.0 - 20.0 * kick_r, 12.0 * (1.0 - kick_r)]),
        "leg_lower_R": ([0.0, 0.0, 0.0], [0.0, -110.0 + 100.0 * kick_r, 0.0]),
        "ankle_R": ([0.0, 0.0, 0.0], [0.0, 30.0 - 20.0 * kick_r, 0.0]),
    }


def write_wav(path: Path, samples: list[float], sample_rate: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(clamped * 30000)))
        wf.writeframes(bytes(frames))


def generate_laugh_wav(out_path: Path) -> None:
    sr = 44100
    dur = 3.6
    n = int(sr * dur)
    samples = []

    bursts = [(0.05, 0.35, 130.0), (0.45, 0.32, 124.0), (0.85, 0.32, 118.0), (1.25, 0.35, 112.0), (1.70, 0.32, 108.0), (2.10, 0.34, 102.0), (2.55, 0.55, 96.0)]
    for i in range(n):
        t = i / sr
        val = 0.0
        for st, ln, f0 in bursts:
            if st <= t < st + ln:
                lt = (t - st) / ln
                env = math.sin(math.pi * lt) ** 0.7
                pitch = f0 * (1.0 - 0.12 * lt)

                val += env * (
                    0.55 * math.sin(2 * math.pi * pitch * t)
                    + 0.28 * math.sin(2 * math.pi * pitch * 2.0 * t)
                    + 0.14 * math.sin(2 * math.pi * pitch * 3.0 * t)
                )
        samples.append(val * 0.65)
    write_wav(out_path, samples, sr)


def generate_kazotsky_wav(out_path: Path) -> None:
    sr = 44100

    step = 0.2
    notes = [
        220.0, 329.63, 293.66, 329.63,
        261.63, 329.63, 293.66, 220.0,
        246.94, 349.23, 329.63, 293.66,
        261.63, 246.94, 220.0, 196.0,
    ]
    dur = len(notes) * step
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        idx = min(len(notes) - 1, int(t / step))
        lt = (t - idx * step) / step
        freq = notes[idx]
        env = math.sin(math.pi * lt) ** 0.4

        bass_f = 110.0 if (idx % 2 == 0) else 164.81
        mel = 0.45 * math.sin(2 * math.pi * freq * t) + 0.18 * math.sin(2 * math.pi * freq * 2.0 * t)
        bass = 0.30 * math.sin(2 * math.pi * bass_f * t)
        samples.append((mel * env + bass * math.exp(-3.0 * lt)) * 0.55)
    write_wav(out_path, samples, sr)


def main() -> None:
    if not SKEL_JSON.exists():
        raise RuntimeError(f"Missing {SKEL_JSON}; run extract_abrams_skel.py first.")
    bones = json.loads(SKEL_JSON.read_text(encoding="utf-8"))["bones"]

    laugh_dmx = CLIPS_DIR / "taunt_laugh.dmx"
    write_anim_dmx(bones, laugh_dmx, "taunt_laugh", fps=30, num_frames=121, frame_fn=laugh_frame)
    write_vnmclip(CLIPS_DIR / "taunt_laugh.vnmclip", "models/heroes_wip/abrams/clips/taunt_laugh.dmx")
    print(f"Generated {laugh_dmx} + .vnmclip")

    kaz_dmx = CLIPS_DIR / "taunt_kazotsky.dmx"
    write_anim_dmx(bones, kaz_dmx, "taunt_kazotsky", fps=30, num_frames=49, frame_fn=kazotsky_frame)
    write_vnmclip(CLIPS_DIR / "taunt_kazotsky.vnmclip", "models/heroes_wip/abrams/clips/taunt_kazotsky.dmx")
    print(f"Generated {kaz_dmx} + .vnmclip")

    enc_txt = PROJECT_ROOT / "content" / "sounds" / "encoding.txt"
    enc_txt.parent.mkdir(parents=True, exist_ok=True)
    enc_txt.write_text(
        '<!-- kv3 encoding:text:version{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d} format:generic:version{7412167c-06e9-4698-aff2-e63eb59037e7} -->\n'
        '{\n\tcompress =\n\t{\n\t\tformat = "mp3"\n\t\tminbitrate = 128\n\t\tmaxbitrate = 320\n\t\tvbr = 1\n\t}\n}\n',
        encoding="utf-8",
    )

    generate_laugh_wav(SOUNDS_DIR / "abrams_taunt_laugh.wav")
    generate_kazotsky_wav(SOUNDS_DIR / "abrams_taunt_kazotsky_lp.wav")
    print(f"Generated placeholder WAVs in {SOUNDS_DIR}")


if __name__ == "__main__":
    main()
