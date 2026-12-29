"""An FBX with a mesh, a skeleton and a short movement, made with Blender from the hero in the installed game."""
import subprocess
from pathlib import Path

import modkit
import where
from tools import extract_game_model

_CODE = """
import bpy, sys
src, dst = sys.argv[-2:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
arm = next(b for b in rig.pose.bones if "arm_upper_l" in b.name.lower())
arm.rotation_mode = "XYZ"
for frame, turn in ((1, 0.0), (15, 0.9), (30, 0.0)):
    arm.rotation_euler = (0, turn, 0)
    arm.keyframe_insert("rotation_euler", frame=frame)
bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 30
bpy.ops.export_scene.fbx(filepath=dst, add_leaf_bones=False, bake_anim=True)
"""


def fbx(folder: Path) -> Path:
    where.need("Blender", modkit.Game().blender)
    out, code = folder / "sample.fbx", folder / "sample_fbx.py"
    if not out.exists():
        glb = extract_game_model.extract_abrams_glb()
        code.write_text(_CODE)
        r = subprocess.run([modkit.Game().blender, "-b", "--factory-startup", "--python", str(code), "--", str(glb), str(out)],
                           capture_output=True, text=True, errors="replace", creationflags=modkit.NO_WINDOW, timeout=90)
        assert out.exists(), (r.stdout + r.stderr)[-800:]
    return out
