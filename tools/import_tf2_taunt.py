"""Import real TF2 Heavy taunt animations (.smd / .fbx) and audio (.wav / .mp3) from drop_tf2_assets_here/."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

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

DROP_DIR = PROJECT_ROOT / "drop_tf2_assets_here"
BLENDER_EXE = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")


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


def parse_smd_animation(smd_path: Path) -> tuple[dict[int, str], list[dict[int, tuple[list[float], list[float]]]]]:
    """Parse Source 1 SMD nodes and skeleton frames."""
    lines = smd_path.read_text(encoding="utf-8", errors="replace").splitlines()
    mode = None
    nodes: dict[int, str] = {}
    frames: list[dict[int, tuple[list[float], list[float]]]] = []
    cur_frame: dict[int, tuple[list[float], list[float]]] | None = None

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line in ("nodes", "skeleton", "triangles"):
            mode = line
            continue
        if line == "end":
            if cur_frame is not None:
                frames.append(cur_frame)
                cur_frame = None
            mode = None
            continue
        if mode == "nodes":

            parts = line.split('"')
            if len(parts) >= 3:
                idx = int(parts[0].strip())
                name = parts[1].strip()
                nodes[idx] = name
        elif mode == "skeleton":
            if line.startswith("time "):
                if cur_frame is not None:
                    frames.append(cur_frame)
                cur_frame = {}
            elif cur_frame is not None:
                toks = line.split()
                if len(toks) >= 7:
                    bidx = int(toks[0])
                    pos = [float(toks[1]), float(toks[2]), float(toks[3])]

                    rot_deg = [math.degrees(float(toks[4])), math.degrees(float(toks[5])), math.degrees(float(toks[6]))]
                    cur_frame[bidx] = (pos, rot_deg)
    return nodes, frames


def parse_smd_parents(smd_path: Path) -> dict[int, int]:
    parents: dict[int, int] = {}
    in_nodes = False
    for raw in smd_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line == "nodes":
            in_nodes = True
        elif line == "end" and in_nodes:
            break
        elif in_nodes and line.count('"') >= 2:
            head, _name, tail = line.split('"', 2)
            parents[int(head)] = int(tail)
    return parents


def smd_to_dmx(smd_path: Path, out_dmx: Path, clip_name: str, bones: list[dict]) -> None:
    nodes, frames = parse_smd_animation(smd_path)
    if not frames:
        raise RuntimeError(f"No skeleton frames found in {smd_path}")


    f0 = frames[0]
    mapped_frames: list[dict[str, tuple[list[float], list[float]]]] = []

    for fr in frames:
        bone_offsets: dict[str, tuple[list[float], list[float]]] = {}
        for idx, bname in nodes.items():
            abrams_bone = TF2_TO_ABRAMS.get(bname)
            if not abrams_bone or idx not in fr:
                continue
            pos, rot_deg = fr[idx]
            p0, r0 = f0.get(idx, (pos, rot_deg))
            dp = [pos[0] - p0[0], pos[1] - p0[1], pos[2] - p0[2]] if abrams_bone == "pelvis" else [0.0, 0.0, 0.0]
            dr = [rot_deg[0] - r0[0], rot_deg[1] - r0[1], rot_deg[2] - r0[2]]
            bone_offsets[abrams_bone] = (dp, dr)
        mapped_frames.append(bone_offsets)

    def frame_fn(f: int, _t: float, _dur: float) -> dict[str, tuple[list[float], list[float]]]:
        return mapped_frames[min(f, len(mapped_frames) - 1)]

    write_anim_dmx(bones, out_dmx, clip_name, fps=30, num_frames=len(mapped_frames), frame_fn=frame_fn)
    write_vnmclip(out_dmx.with_suffix(".vnmclip"), f"models/heroes_wip/abrams/clips/{clip_name}.dmx")


def fbx_to_smd_via_blender(fbx_path: Path, out_smd: Path) -> None:
    """Use Blender 5.2 in background mode to bake an FBX armature animation into a simple SMD."""
    if not BLENDER_EXE.exists():
        raise RuntimeError(f"Blender not found at {BLENDER_EXE}")

    script = f"""
import bpy, math
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=r"{fbx_path}")
arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
if arm is None:
    raise RuntimeError("No armature in FBX")
scene = bpy.context.scene
f_start = int(scene.frame_start)
f_end = int(scene.frame_end)
bones = list(arm.pose.bones)
with open(r"{out_smd}", "w", encoding="utf-8") as out:
    out.write("version 1\\nnodes\\n")
    for i, pb in enumerate(bones):
        pidx = bones.index(pb.parent) if pb.parent in bones else -1
        out.write(f'{{i}} "{{pb.name}}" {{pidx}}\\n')
    out.write("end\\nskeleton\\n")
    for f in range(f_start, f_end + 1):
        scene.frame_set(f)
        out.write(f"time {{f - f_start}}\\n")
        for i, pb in enumerate(bones):
            m = pb.matrix_basis
            loc = m.to_translation()
            eul = m.to_euler('XYZ')
            out.write(f"{{i}} {{loc.x:.6f}} {{loc.y:.6f}} {{loc.z:.6f}} {{eul.x:.6f}} {{eul.y:.6f}} {{eul.z:.6f}}\\n")
    out.write("end\\n")
"""
    with tempfile.NamedTemporaryFile(suffix=".py", delete=False, mode="w", encoding="utf-8") as tf:
        tf.write(script)
        py_path = Path(tf.name)
    try:
        subprocess.run([str(BLENDER_EXE), "--background", "--python", str(py_path)], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        py_path.unlink(missing_ok=True)


def has_user_assets() -> bool:
    if not DROP_DIR.exists():
        return False
    return any(
        p.suffix.lower() in {".smd", ".fbx", ".wav", ".mp3"}
        for p in DROP_DIR.iterdir()
        if p.is_file()
    )


def main() -> None:
    bones = json.loads(SKEL_JSON.read_text(encoding="utf-8"))["bones"]
    DROP_DIR.mkdir(parents=True, exist_ok=True)

    anim_targets = [
        ("taunt_laugh", ["taunt_laugh.smd", "taunt_laugh.fbx"]),
        ("taunt_kazotsky", ["taunt_kazotsky.smd", "taunt_russian.smd", "taunt_kazotsky.fbx", "taunt_russian.fbx"]),
    ]

    for clip_name, candidates in anim_targets:
        chosen = next((DROP_DIR / c for c in candidates if (DROP_DIR / c).exists()), None)
        if not chosen:
            continue
        out_dmx = CLIPS_DIR / f"{clip_name}.dmx"
        if chosen.suffix.lower() == ".smd":
            smd_to_dmx(chosen, out_dmx, clip_name, bones)
        elif chosen.suffix.lower() == ".fbx":
            with tempfile.NamedTemporaryFile(suffix=".smd", delete=False) as tf:
                tmp_smd = Path(tf.name)
            try:
                fbx_to_smd_via_blender(chosen, tmp_smd)
                smd_to_dmx(tmp_smd, out_dmx, clip_name, bones)
            finally:
                tmp_smd.unlink(missing_ok=True)
        print(f"Imported animation {chosen.name} -> {out_dmx}")

    audio_targets = [
        ("abrams_taunt_laugh", ["abrams_taunt_laugh.wav", "abrams_taunt_laugh.mp3", "taunt_laugh.wav", "taunt_laugh.mp3"]),
        ("abrams_taunt_kazotsky_lp", ["abrams_taunt_kazotsky_lp.wav", "abrams_taunt_kazotsky_lp.mp3", "taunt_kazotsky.wav", "taunt_kazotsky.mp3", "taunt_russian.wav", "taunt_russian.mp3"]),
    ]
    for dest_stem, candidates in audio_targets:
        chosen = next((DROP_DIR / c for c in candidates if (DROP_DIR / c).exists()), None)
        if not chosen:
            continue
        dest = SOUNDS_DIR / f"{dest_stem}{chosen.suffix.lower()}"
        dest.parent.mkdir(parents=True, exist_ok=True)

        for ext in (".wav", ".mp3"):
            old = SOUNDS_DIR / f"{dest_stem}{ext}"
            if old.exists() and old != dest:
                old.unlink()
        shutil.copy2(chosen, dest)
        print(f"Imported audio {chosen.name} -> {dest}")


if __name__ == "__main__":
    main()
