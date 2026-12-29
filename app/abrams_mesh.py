"""Sculpted 3D Abrams character mesh & octahedral bone geometry in NumPy."""

from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from tools import rig_engine


@dataclass
class MeshPart:
    bone_idx: int
    verts: np.ndarray
    normals: np.ndarray
    indices: np.ndarray
    color: tuple[float, float, float, float]
    shininess: float = 24.0


def _normalize_rows(v: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms = np.maximum(norms, 1e-8)
    return (v / norms).astype(np.float32)


def _orthonormal_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    z = axis.astype(np.float64)
    n = np.linalg.norm(z)
    if n < 1e-6:
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])
    z /= n
    ref = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
    x = np.cross(ref, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return x, y, z


def make_tapered_capsule(
    p0: np.ndarray | list[float],
    p1: np.ndarray | list[float],
    r0: float,
    r1: float,
    segs: int = 14,
    cap_rings: int = 3,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = np.asarray(p0, dtype=np.float64)
    b = np.asarray(p1, dtype=np.float64)
    d = b - a
    length = float(np.linalg.norm(d))
    if length < 1e-4:
        return make_ellipsoid(a, [r0, r0, r0], stacks=8, slices=segs)

    x_ax, y_ax, z_ax = _orthonormal_basis(d)
    rings: list[tuple[np.ndarray, float]] = []


    for i in range(cap_rings):
        phi = -math.pi * 0.5 + (math.pi * 0.5) * (i / cap_rings)
        rings.append((a + z_ax * (r0 * math.sin(phi)), r0 * math.cos(phi)))

    rings.append((a, r0))
    rings.append((a + d * 0.5, 0.5 * (r0 + r1)))
    rings.append((b, r1))

    for i in range(1, cap_rings + 1):
        phi = (math.pi * 0.5) * (i / cap_rings)
        rings.append((b + z_ax * (r1 * math.sin(phi)), r1 * math.cos(phi)))

    verts = []
    norms = []
    for idx_r, (center, rad) in enumerate(rings):

        if idx_r < cap_rings:
            nz_bias = math.sin(-math.pi * 0.5 + (math.pi * 0.5) * (idx_r / cap_rings))
        elif idx_r > cap_rings + 2:
            k = idx_r - (cap_rings + 2)
            nz_bias = math.sin((math.pi * 0.5) * (k / cap_rings))
        else:
            nz_bias = (r0 - r1) / max(length, 1e-4)
        for s in range(segs):
            ang = (2.0 * math.pi * s) / segs
            ca, sa = math.cos(ang), math.sin(ang)
            radial = x_ax * ca + y_ax * sa
            pt = center + radial * rad
            nvec = radial * math.sqrt(max(0.0, 1.0 - nz_bias * nz_bias)) + z_ax * nz_bias
            verts.append(pt)
            norms.append(nvec)

    indices = []
    n_rings = len(rings)
    for r in range(n_rings - 1):
        row0 = r * segs
        row1 = (r + 1) * segs
        for s in range(segs):
            s_next = (s + 1) % segs
            i0, i1 = row0 + s, row0 + s_next
            i2, i3 = row1 + s, row1 + s_next
            indices.extend([i0, i1, i3, i0, i3, i2])

    return (
        np.asarray(verts, dtype=np.float32),
        _normalize_rows(np.asarray(norms, dtype=np.float32)),
        np.asarray(indices, dtype=np.uint32),
    )


def make_ellipsoid(
    center: np.ndarray | list[float],
    radii: np.ndarray | list[float],
    stacks: int = 12,
    slices: int = 16,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    c = np.asarray(center, dtype=np.float64)
    rx, ry, rz = float(radii[0]), float(radii[1]), float(radii[2])
    verts = []
    norms = []
    for i in range(stacks + 1):
        phi = -math.pi * 0.5 + math.pi * (i / stacks)
        cp, sp = math.cos(phi), math.sin(phi)
        for j in range(slices):
            theta = (2.0 * math.pi * j) / slices
            ct, st = math.cos(theta), math.sin(theta)
            nx, ny, nz = cp * ct, cp * st, sp
            verts.append([c[0] + rx * nx, c[1] + ry * ny, c[2] + rz * nz])
            norms.append([nx / max(rx, 1e-4), ny / max(ry, 1e-4), nz / max(rz, 1e-4)])

    indices = []
    for i in range(stacks):
        row0 = i * slices
        row1 = (i + 1) * slices
        for j in range(slices):
            jn = (j + 1) % slices
            i0, i1 = row0 + j, row0 + jn
            i2, i3 = row1 + j, row1 + jn
            indices.extend([i0, i1, i3, i0, i3, i2])

    return (
        np.asarray(verts, dtype=np.float32),
        _normalize_rows(np.asarray(norms, dtype=np.float32)),
        np.asarray(indices, dtype=np.uint32),
    )


def make_box(
    center: np.ndarray | list[float],
    half_extents: np.ndarray | list[float],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cx, cy, cz = [float(v) for v in center]
    hx, hy, hz = [float(v) for v in half_extents]
    faces = [
        ([1, 0, 0], [(cx + hx, cy - hy, cz - hz), (cx + hx, cy + hy, cz - hz), (cx + hx, cy + hy, cz + hz), (cx + hx, cy - hy, cz + hz)]),
        ([-1, 0, 0], [(cx - hx, cy + hy, cz - hz), (cx - hx, cy - hy, cz - hz), (cx - hx, cy - hy, cz + hz), (cx - hx, cy + hy, cz + hz)]),
        ([0, 1, 0], [(cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz + hz), (cx + hx, cy + hy, cz + hz)]),
        ([0, -1, 0], [(cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz + hz), (cx - hx, cy - hy, cz + hz)]),
        ([0, 0, 1], [(cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz), (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz)]),
        ([0, 0, -1], [(cx - hx, cy + hy, cz - hz), (cx + hx, cy + hy, cz - hz), (cx + hx, cy - hy, cz - hz), (cx - hx, cy - hy, cz - hz)]),
    ]
    verts, norms, indices = [], [], []
    for nrm, pts in faces:
        base = len(verts)
        for p in pts:
            verts.append(p)
            norms.append(nrm)
        indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return (
        np.asarray(verts, dtype=np.float32),
        np.asarray(norms, dtype=np.float32),
        np.asarray(indices, dtype=np.uint32),
    )


def make_curved_horn(
    base: np.ndarray | list[float],
    side_sign: float,
    segs: int = 10,
    steps: int = 7,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build Abrams' curved demon horn in world-oriented local coords (+X fwd, +Y left, +Z up)."""
    b = np.asarray(base, dtype=np.float64)
    spine_pts = []
    radii = []
    for i in range(steps):
        t = i / (steps - 1)

        pt = b + np.array([
            2.2 * math.sin(t * math.pi * 0.75) - 0.8 * t,
            side_sign * (3.6 * t + 1.1 * t * t),
            5.2 * t + 1.2 * (t * t),
        ])
        spine_pts.append(pt)
        radii.append(1.55 * (1.0 - 0.78 * t))

    verts, norms = [], []
    for i, (pt, rad) in enumerate(zip(spine_pts, radii)):
        if i == 0:
            tang = spine_pts[1] - spine_pts[0]
        elif i == steps - 1:
            tang = spine_pts[-1] - spine_pts[-2]
        else:
            tang = spine_pts[i + 1] - spine_pts[i - 1]
        x_ax, y_ax, _ = _orthonormal_basis(tang)
        for s in range(segs):
            ang = (2.0 * math.pi * s) / segs
            radial = x_ax * math.cos(ang) + y_ax * math.sin(ang)
            verts.append(pt + radial * rad)
            norms.append(radial)

    indices = []
    for i in range(steps - 1):
        r0, r1 = i * segs, (i + 1) * segs
        for s in range(segs):
            sn = (s + 1) % segs
            indices.extend([r0 + s, r0 + sn, r1 + sn, r0 + s, r1 + sn, r1 + s])

    return (
        np.asarray(verts, dtype=np.float32),
        _normalize_rows(np.asarray(norms, dtype=np.float32)),
        np.asarray(indices, dtype=np.uint32),
    )


def make_octahedron_bone(length: float, radius: float) -> tuple[np.ndarray, np.ndarray]:
    """Return triangle vertices & normals for a Blender-style octahedral bone from (0,0,0) to (0,0,length)."""
    mid = min(length * 0.22, radius * 1.4)
    p_start = np.array([0.0, 0.0, 0.0], dtype=np.float32)
    p_end = np.array([0.0, 0.0, length], dtype=np.float32)
    ring = [
        np.array([radius, 0.0, mid], dtype=np.float32),
        np.array([0.0, radius, mid], dtype=np.float32),
        np.array([-radius, 0.0, mid], dtype=np.float32),
        np.array([0.0, -radius, mid], dtype=np.float32),
    ]
    tris = []
    for i in range(4):
        j = (i + 1) % 4
        tris.append((p_start, ring[j], ring[i]))
        tris.append((p_end, ring[i], ring[j]))
    verts = []
    norms = []
    for a, b, c in tris:
        n = np.cross(b - a, c - a)
        nl = float(np.linalg.norm(n))
        n = (n / nl) if nl > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float32)
        verts.extend([a, b, c])
        norms.extend([n, n, n])
    return np.asarray(verts, dtype=np.float32), np.asarray(norms, dtype=np.float32)


def _world_to_bone_local(
    world_mat_inv: np.ndarray,
    verts: np.ndarray,
    normals: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    rot_inv = world_mat_inv[:3, :3]
    trans_inv = world_mat_inv[:3, 3]
    v_loc = (verts @ rot_inv.T) + trans_inv
    n_loc = _normalize_rows(normals @ rot_inv.T)
    return v_loc.astype(np.float32), n_loc.astype(np.float32)


def build_abrams_mesh_parts(bones: list[dict]) -> list[MeshPart]:
    """Construct sculpted Abrams anatomy in each bone's exact local space."""
    w_pos, _, w_mat, _ = rig_engine.compute_fk(bones)
    b_idx = {b["name"]: b["index"] for b in bones}
    w_inv = {i: np.linalg.inv(w_mat[i]).astype(np.float32) for i in range(len(bones))}


    C_SKIN = (0.29, 0.48, 0.66, 1.0)
    C_SKIN_DARK = (0.22, 0.37, 0.53, 1.0)
    C_COAT = (0.24, 0.17, 0.13, 1.0)
    C_COAT_DARK = (0.16, 0.12, 0.10, 1.0)
    C_SHIRT = (0.76, 0.70, 0.58, 1.0)
    C_TIE = (0.58, 0.16, 0.14, 1.0)
    C_PANTS = (0.14, 0.15, 0.18, 1.0)
    C_BOOTS = (0.11, 0.08, 0.07, 1.0)
    C_BELT = (0.13, 0.09, 0.06, 1.0)
    C_BRASS = (0.78, 0.60, 0.24, 1.0)
    C_HORN = (0.82, 0.78, 0.68, 1.0)
    C_EYE = (0.98, 0.70, 0.18, 1.0)

    parts: list[MeshPart] = []

    def add_world_geom(bname: str, geom: tuple[np.ndarray, np.ndarray, np.ndarray], color, shininess: float = 24.0):
        if bname not in b_idx:
            return
        bi = b_idx[bname]
        v_loc, n_loc = _world_to_bone_local(w_inv[bi], geom[0], geom[1])
        parts.append(MeshPart(bi, v_loc, n_loc, geom[2], color, shininess))

    def wp(bname: str) -> np.ndarray:
        return w_pos[b_idx[bname]].astype(np.float64)


    p_pelvis = wp("pelvis")
    add_world_geom("pelvis", make_ellipsoid(p_pelvis + [0.0, 0.0, -1.0], [10.5, 13.5, 8.5]), C_COAT, 16.0)
    add_world_geom("pelvis", make_box(p_pelvis + [1.2, 0.0, 2.5], [9.8, 13.2, 1.6]), C_BELT, 32.0)
    add_world_geom("pelvis", make_box(p_pelvis + [11.0, 0.0, 2.5], [0.8, 2.6, 2.0]), C_BRASS, 64.0)


    add_world_geom("pelvis", make_tapered_capsule(p_pelvis + [-5.5, 6.0, -2.0], p_pelvis + [-7.5, 8.0, -24.0], 7.5, 9.5), C_COAT, 14.0)
    add_world_geom("pelvis", make_tapered_capsule(p_pelvis + [-5.5, -6.0, -2.0], p_pelvis + [-7.5, -8.0, -24.0], 7.5, 9.5), C_COAT, 14.0)


    add_world_geom("spine_0", make_ellipsoid(wp("spine_0") + [0.5, 0.0, 3.0], [10.5, 13.2, 7.5]), C_COAT, 16.0)
    add_world_geom("spine_1", make_ellipsoid(wp("spine_1") + [1.0, 0.0, 4.0], [11.8, 15.0, 8.5]), C_COAT, 16.0)
    add_world_geom("spine_2", make_ellipsoid(wp("spine_2") + [1.5, 0.0, 4.5], [13.2, 17.5, 9.2]), C_COAT, 16.0)
    add_world_geom("spine_3", make_ellipsoid(wp("spine_3") + [1.2, 0.0, 3.5], [12.8, 18.2, 7.8]), C_COAT, 16.0)

    add_world_geom("spine_2", make_box(wp("spine_2") + [12.5, 0.0, 4.0], [1.6, 5.2, 8.5]), C_SHIRT, 12.0)
    add_world_geom("spine_2", make_box(wp("spine_2") + [13.8, 0.0, 3.0], [0.7, 1.3, 7.2]), C_TIE, 22.0)

    add_world_geom("spine_3", make_box(wp("spine_3") + [11.0, 5.5, 3.0], [2.0, 2.2, 6.0]), C_COAT_DARK, 14.0)
    add_world_geom("spine_3", make_box(wp("spine_3") + [11.0, -5.5, 3.0], [2.0, 2.2, 6.0]), C_COAT_DARK, 14.0)


    add_world_geom("neck_0", make_tapered_capsule(wp("spine_3") + [0.0, 0.0, 4.0], wp("head") + [0.0, 0.0, -2.0], 6.4, 5.6), C_SKIN, 28.0)
    p_head = wp("head")
    add_world_geom("head", make_ellipsoid(p_head + [0.8, 0.0, 2.2], [7.8, 6.8, 8.2]), C_SKIN, 32.0)

    add_world_geom("head", make_box(p_head + [6.8, 0.0, 4.2], [2.2, 5.4, 1.3]), C_SKIN_DARK, 28.0)

    add_world_geom("head", make_ellipsoid(p_head + [7.8, 2.5, 2.4], [1.1, 1.2, 0.85]), C_EYE, 96.0)
    add_world_geom("head", make_ellipsoid(p_head + [7.8, -2.5, 2.4], [1.1, 1.2, 0.85]), C_EYE, 96.0)

    add_world_geom("head", make_curved_horn(p_head + [4.2, 3.5, 7.6], +1.0), C_HORN, 48.0)
    add_world_geom("head", make_curved_horn(p_head + [4.2, -3.5, 7.6], -1.0), C_HORN, 48.0)

    p_jaw = wp("jaw")
    add_world_geom("jaw", make_box(p_jaw + [4.5, 0.0, -3.2], [4.2, 4.6, 2.6]), C_SKIN_DARK, 28.0)


    for side in ("L", "R"):
        add_world_geom(f"clavicle_{side}", make_tapered_capsule(wp(f"clavicle_{side}"), wp(f"arm_upper_{side}"), 6.2, 6.8), C_COAT, 16.0)
        add_world_geom(f"arm_upper_{side}", make_tapered_capsule(wp(f"arm_upper_{side}"), wp(f"arm_lower_{side}"), 6.4, 5.4), C_COAT, 16.0)
        add_world_geom(f"arm_lower_{side}", make_tapered_capsule(wp(f"arm_lower_{side}"), wp(f"hand_{side}"), 5.0, 4.0), C_COAT_DARK, 16.0)
        p_hand = wp(f"hand_{side}")
        p_mid = wp(f"finger_middle_0_{side}") if f"finger_middle_0_{side}" in b_idx else p_hand + [0.0, 0.0, -4.0]
        add_world_geom(f"hand_{side}", make_tapered_capsule(p_hand, p_mid, 3.6, 3.4), C_SKIN, 28.0)
        for fbase in ("thumb", "index", "middle", "ring", "pinky"):
            for seg in range(2):
                b0 = f"finger_{fbase}_{seg}_{side}"
                b1 = f"finger_{fbase}_{seg + 1}_{side}"
                if b0 in b_idx and b1 in b_idx:
                    rad = 1.15 if fbase == "thumb" else 0.85
                    add_world_geom(b0, make_tapered_capsule(wp(b0), wp(b1), rad, rad * 0.82, segs=8, cap_rings=2), C_SKIN_DARK, 26.0)


    for side in ("L", "R"):
        add_world_geom(f"leg_upper_{side}", make_tapered_capsule(wp(f"leg_upper_{side}"), wp(f"leg_lower_{side}"), 7.2, 5.8), C_PANTS, 14.0)
        add_world_geom(f"leg_lower_{side}", make_tapered_capsule(wp(f"leg_lower_{side}"), wp(f"ankle_{side}"), 5.5, 4.4), C_PANTS, 14.0)
        p_ank = wp(f"ankle_{side}")
        p_bal = wp(f"ball_{side}")
        add_world_geom(f"ankle_{side}", make_tapered_capsule(p_ank + [0.0, 0.0, 1.5], p_bal + [1.0, 0.0, 0.6], 4.6, 4.2), C_BOOTS, 36.0)
        add_world_geom(f"ball_{side}", make_box(p_bal + [3.5, 0.0, 0.5], [4.2, 3.6, 2.2]), C_BOOTS, 36.0)

    return parts
