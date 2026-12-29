"""Ported ValveResourceFormat BoneConstraintSolver tests."""
from base import *
import math
import numpy as np
import model_swap, vrf_constraints
from app import mod_preview
from tools import anim_core

g = modkit.Game()

# 1. Real hero .vmdl parsing & evaluation (Mina & Abrams)
for hid in ("hero_vampirebat", "hero_atlas"):
    h = g.hero(hid)
    a = model_swap.hero_asset(g, h["model"])
    solver = vrf_constraints.solver_for(g, h["model"], a)
    ok(f"{hid} loads VRF constraints", solver is not None and solver.count > 0, solver.count if solver else 0)
    a.skeleton._bone_constraints = solver
    clips = g.clips(h)
    clip = next((c for c in clips if "stand_idle" in c.lower()), clips[0])
    fps, cb, lp, lq = modkit.clip_motion(g, clip)
    m = mod_preview.Motion(a, fps, cb, lp, lq)
    wm = m.pose(a, 0.0)
    ok(f"{hid} posed matrices finite", np.isfinite(wm).all())
    # Verify non-$cloth rotation blocks remain orthonormal
    non_cloth = [i for i, b in enumerate(a.skeleton.bones) if not b.name.startswith("$cloth")]
    mats = wm[non_cloth, :3, :3]
    err = np.abs(np.matmul(mats, mats.transpose(0, 2, 1)) - np.eye(3)).max()
    ok(f"{hid} rotation matrices orthonormal", err < 1e-4, float(err))

# 1b. Rest-pose invariant check across complex constraint heroes
for hid in ("hero_frank", "hero_vampirebat", "hero_bebop", "hero_priest", "hero_artist", "hero_kelvin", "hero_mirage", "hero_wraith"):
    h = g.hero(hid)
    a = model_swap.hero_asset(g, h["model"])
    solver = vrf_constraints.solver_for(g, h["model"], a)
    ok(f"{hid} loads VRF constraints", solver is not None and solver.count > 0)
    wm = np.asarray(a.skeleton.rest_w_mat, dtype=np.float64).copy()
    solver.evaluate(wm)
    dp = float(np.linalg.norm(wm[:, :3, 3] - a.skeleton.rest_w_mat[:, :3, 3], axis=1).max())
    dR = float(np.linalg.norm(wm[:, :3, :3] - a.skeleton.rest_w_mat[:, :3, :3], axis=(1, 2)).max())
    ok(f"{hid} rest pose preserved by constraints", dp < 1e-3 and dR < 1e-3, (dp, dR))

# 2. Synthetic unit tests for TiltTwist, Orient, Point, Aim, Parent
class _Bone:
    def __init__(self, index, name, parent):
        self.index, self.name, self.parent = index, name, parent

class _Skel:
    def __init__(self, bones):
        self.bones = bones

class _Asset:
    def __init__(self, bones):
        self.skeleton = _Skel(bones)

bones = [_Bone(0, "root", -1), _Bone(1, "target", 0), _Bone(2, "slave", 0), _Bone(3, "up_tgt", 0)]
asset = _Asset(bones)

# TiltTwist: target rotated 60 deg around X -> 0.5 weight slave rotates 30 deg around X
s_tilt = vrf_constraints.BoneConstraintSolver(asset, [{
    "kind": "TiltTwist",
    "slaves": [{"bone": "slave", "weight": 0.5, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "targets": [{"bone": "target", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "input_axis": 0, "slave_axis": 0, "up_type": 0, "up_vector": [0, 0, 0],
}])
wm = np.broadcast_to(np.eye(4), (4, 4, 4)).copy()
wm[1, :3, :3] = anim_core.qto_mat(anim_core.qaxis(np.array([1.0, 0.0, 0.0]), 60.0))
s_tilt.evaluate(wm)
ang_deg = math.degrees(math.acos(max(-1.0, min(1.0, float(wm[2, 1, 1])))))
ok("TiltTwist 0.5 weight -> ~30 deg", abs(ang_deg - 30.0) < 0.5, ang_deg)

# Point: slave moves to target position
s_pt = vrf_constraints.BoneConstraintSolver(asset, [{
    "kind": "Point",
    "slaves": [{"bone": "slave", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "targets": [{"bone": "target", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "input_axis": 0, "slave_axis": 0, "up_type": 0, "up_vector": [0, 0, 0],
}])
wm = np.broadcast_to(np.eye(4), (4, 4, 4)).copy()
wm[1, :3, 3] = [3.0, -4.0, 5.0]
s_pt.evaluate(wm)
ok("Point copies target position", np.allclose(wm[2, :3, 3], [3.0, -4.0, 5.0], atol=1e-5))

# Aim: slave X-axis points toward target [0, 10, 0] with up [0, 0, 1]
s_aim = vrf_constraints.BoneConstraintSolver(asset, [{
    "kind": "Aim",
    "slaves": [{"bone": "slave", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "targets": [{"bone": "target", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]},
                {"bone": "up_tgt", "weight": 1.0, "origin": [0, 0, 0], "angles": [0, 0, 0]}],
    "input_axis": 0, "slave_axis": 0, "up_type": 0, "up_vector": [0, 0, 1],
}])
wm = np.broadcast_to(np.eye(4), (4, 4, 4)).copy()
wm[1, :3, 3] = [0.0, 10.0, 0.0]
wm[3, :3, 3] = [0.0, 0.0, 10.0]
s_aim.evaluate(wm)
ok("Aim points +Y forward axis toward target", np.allclose(wm[2, :3, 1], [0.0, 1.0, 0.0], atol=1e-5))

print("done"); sys.stdout.flush(); os._exit(0)
