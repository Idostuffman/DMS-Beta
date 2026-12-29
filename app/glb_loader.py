"""Pure-Python + NumPy skinned GLB loader with Kabsch alignment to Deadlock's Z-up skeleton."""

from __future__ import annotations

import base64
import io
import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from tools import rig_engine

_COMP_DTYPES: dict[int, tuple[np.dtype, float]] = {
    5120: (np.dtype("<i1"), 127.0),
    5121: (np.dtype("<u1"), 255.0),
    5122: (np.dtype("<i2"), 32767.0),
    5123: (np.dtype("<u2"), 65535.0),
    5125: (np.dtype("<u4"), 4294967295.0),
    5126: (np.dtype("<f4"), 1.0),
}

_TYPE_COUNTS: dict[str, int] = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


@dataclass
class SkinnedPrimitive:
    name: str
    v_rest: np.ndarray
    n_rest: np.ndarray
    uvs: np.ndarray | None
    indices: np.ndarray
    joint_indices: np.ndarray
    joint_weights: np.ndarray
    base_color: tuple[float, float, float, float]
    texture_rgba: tuple[int, int, bytes] | None
    alpha_mode: str
    is_prop: bool
    v_skinned: np.ndarray
    n_skinned: np.ndarray
    gl_tex_id: int = 0


class RealAbramsModel:
    def __init__(
        self,
        primitives: list[SkinnedPrimitive],
        rest_mats: np.ndarray,
        alignment_rms: float,
    ) -> None:
        self.primitives = primitives
        self.inv_rest_mats = np.linalg.inv(rest_mats).astype(np.float32)
        self.alignment_rms = alignment_rms
        self.total_verts = sum(len(p.v_rest) for p in primitives)
        self.total_tris = sum(len(p.indices) // 3 for p in primitives)

    def skin(self, world_mats: np.ndarray, include_props: bool = False) -> None:
        """Vectorized Linear Blend Skinning in Deadlock Z-up inches."""
        D = np.matmul(world_mats.astype(np.float32), self.inv_rest_mats)
        for p in self.primitives:
            if p.is_prop and not include_props:
                continue
            j = p.joint_indices
            w = p.joint_weights
            k_count = j.shape[1]
            R_blend = w[:, 0:1, None] * D[j[:, 0], :3, :3]
            t_blend = w[:, 0:1] * D[j[:, 0], :3, 3]
            for k in range(1, k_count):
                wk = w[:, k:k + 1]
                R_blend = R_blend + wk[:, :, None] * D[j[:, k], :3, :3]
                t_blend = t_blend + wk * D[j[:, k], :3, 3]

            p.v_skinned = np.ascontiguousarray(
                np.einsum("vij,vj->vi", R_blend, p.v_rest) + t_blend,
                dtype=np.float32,
            )
            n_sk = np.einsum("vij,vj->vi", R_blend, p.n_rest)
            norms = np.linalg.norm(n_sk, axis=1, keepdims=True)
            norms = np.maximum(norms, 1e-8)
            p.n_skinned = np.ascontiguousarray(n_sk / norms, dtype=np.float32)


def _read_accessor(gltf: dict[str, Any], bin_data: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dtype, norm_div = _COMP_DTYPES[acc["componentType"]]
    n_comp = _TYPE_COUNTS[acc["type"]]
    count = int(acc["count"])
    offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    elem_bytes = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)

    if stride == elem_bytes:
        arr = np.frombuffer(bin_data, dtype=dtype, count=count * n_comp, offset=offset).reshape(count, n_comp)
    else:
        arr = np.empty((count, n_comp), dtype=dtype)
        for i in range(count):
            arr[i] = np.frombuffer(bin_data, dtype=dtype, count=n_comp, offset=offset + i * stride)

    if acc.get("normalized", False) and acc["componentType"] != 5126:
        arr = arr.astype(np.float32) / norm_div
    if n_comp == 1:
        return arr.reshape(-1)
    return arr


def _trs_to_mat4(node: dict[str, Any]) -> np.ndarray:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T
    t = node.get("translation", [0.0, 0.0, 0.0])
    q = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rig_engine.quat_to_mat3(q) * np.asarray(s, dtype=np.float64)[None, :]
    m[:3, 3] = np.asarray(t, dtype=np.float64)
    return m


def _compute_gltf_node_worlds(gltf: dict[str, Any]) -> list[np.ndarray]:
    nodes = gltf.get("nodes", [])
    n = len(nodes)
    parents = [-1] * n
    for pi, nd in enumerate(nodes):
        for ci in nd.get("children", []):
            parents[ci] = pi

    worlds: list[np.ndarray | None] = [None] * n

    def get_w(i: int) -> np.ndarray:
        if worlds[i] is not None:
            return worlds[i]  # type: ignore[return-value]
        loc = _trs_to_mat4(nodes[i])
        pa = parents[i]
        w = loc if pa < 0 else (get_w(pa) @ loc)
        worlds[i] = w
        return w

    return [get_w(i) for i in range(n)]


def _solve_kabsch_similarity(src_pts: np.ndarray, dst_pts: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, float]:
    """Solve dst ~= scale * (R @ src) + t with det(R)=+1."""
    mu_s = src_pts.mean(axis=0)
    mu_d = dst_pts.mean(axis=0)
    xs = src_pts - mu_s
    xd = dst_pts - mu_d
    var_s = float(np.sum(xs * xs))
    cov = (xd.T @ xs) / max(len(src_pts), 1)
    U, S_vals, Vt = np.linalg.svd(cov)
    d_sign = 1.0 if np.linalg.det(U @ Vt) >= 0.0 else -1.0
    D_mat = np.diag([1.0, 1.0, d_sign])
    R = U @ D_mat @ Vt
    scale = float(np.sum(S_vals * np.array([1.0, 1.0, d_sign])) * len(src_pts) / max(var_s, 1e-8))
    t = mu_d - scale * (R @ mu_s)
    aligned = (scale * (src_pts @ R.T)) + t
    rms = float(np.sqrt(np.mean(np.sum((aligned - dst_pts) ** 2, axis=1))))
    return scale, R, t, rms


def _decode_glb_texture(
    gltf: dict[str, Any],
    bin_data: bytes,
    mat: dict[str, Any],
    glb_dir: Path,
) -> tuple[tuple[int, int, bytes] | None, tuple[float, float, float, float], str]:
    pbr = mat.get("pbrMetallicRoughness") or {}
    bcf = tuple(float(c) for c in pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]))
    alpha_mode = str(mat.get("alphaMode", "OPAQUE"))
    tex_info = pbr.get("baseColorTexture")
    if not tex_info:
        return None, bcf, alpha_mode  # type: ignore[return-value]
    tex_idx = int(tex_info["index"])
    img_idx = int(gltf["textures"][tex_idx]["source"])
    img_def = gltf["images"][img_idx]
    if "bufferView" in img_def:
        bv = gltf["bufferViews"][int(img_def["bufferView"])]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        raw_img = bin_data[off:off + ln]
    elif "uri" in img_def:
        uri = img_def["uri"]
        if uri.startswith("data:"):
            b64 = uri.split(",", 1)[1]
            raw_img = base64.b64decode(b64)
        else:
            img_file = glb_dir / uri
            if not img_file.exists():
                return None, bcf, alpha_mode  # type: ignore[return-value]
            raw_img = img_file.read_bytes()
    else:
        return None, bcf, alpha_mode  # type: ignore[return-value]
    im = Image.open(io.BytesIO(raw_img))
    im = im.convert("RGB").convert("RGBA") if alpha_mode == "OPAQUE" else im.convert("RGBA")
    return (im.width, im.height, im.tobytes()), bcf, alpha_mode  # type: ignore[return-value]


def load_real_abrams_model(bones: list[dict[str, Any]], glb_path: Path) -> RealAbramsModel:
    raw = glb_path.read_bytes()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67 or ver != 2:
        raise ValueError(f"Invalid GLB header in {glb_path}")

    pos = 12
    gltf: dict[str, Any] = {}
    bin_data = b""
    while pos < length:
        clen, ctype = struct.unpack_from("<II", raw, pos)
        cdata = raw[pos + 8:pos + 8 + clen]
        if ctype == 0x4E4F534A:
            gltf = json.loads(cdata.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_data = cdata
        pos += 8 + clen

    s_pos, _, s_rest_mat, _ = rig_engine.compute_fk(bones)
    b_idx = {b["name"]: b["index"] for b in bones}
    g_worlds = _compute_gltf_node_worlds(gltf)
    nodes = gltf.get("nodes", [])


    align_names = [
        "pelvis", "spine_0", "spine_1", "spine_2", "spine_3", "neck_0", "head",
        "arm_upper_L", "arm_lower_L", "hand_L", "arm_upper_R", "arm_lower_R", "hand_R",
        "leg_upper_L", "leg_lower_L", "ankle_L", "leg_upper_R", "leg_lower_R", "ankle_R",
    ]
    g_pts, d_pts = [], []
    node_by_name = {nd.get("name"): i for i, nd in enumerate(nodes) if nd.get("name")}
    for bn in align_names:
        if bn in node_by_name and bn in b_idx:
            g_pts.append(g_worlds[node_by_name[bn]][:3, 3])
            d_pts.append(s_pos[b_idx[bn]].astype(np.float64))

    scale, R_align, t_align, rms = _solve_kabsch_similarity(np.asarray(g_pts), np.asarray(d_pts))
    M_align = np.eye(4, dtype=np.float64)
    M_align[:3, :3] = scale * R_align
    M_align[:3, 3] = t_align


    mat_cache: list[tuple[tuple[int, int, bytes] | None, tuple[float, float, float, float], str, str]] = []
    for m in gltf.get("materials", []):
        tex_rgba, bcf, amode = _decode_glb_texture(gltf, bin_data, m, glb_path.parent)
        mat_cache.append((tex_rgba, bcf, amode, str(m.get("name", ""))))


    node_parents = [-1] * len(nodes)
    for pi, nd in enumerate(nodes):
        for ci in nd.get("children", []):
            node_parents[ci] = pi

    def resolve_abrams_bone_for_node(ni: int) -> int:
        cur = ni
        while cur >= 0:
            nm = nodes[cur].get("name", "")
            if nm in b_idx:
                return b_idx[nm]
            cur = node_parents[cur]
        return 0

    skins = gltf.get("skins", [])
    skin_joint_maps: list[np.ndarray] = []
    for sk in skins:
        jmap = np.array([resolve_abrams_bone_for_node(int(nj)) for nj in sk.get("joints", [])], dtype=np.int32)
        skin_joint_maps.append(jmap)

    primitives: list[SkinnedPrimitive] = []
    meshes = gltf.get("meshes", [])

    for ni, nd in enumerate(nodes):
        if "mesh" not in nd:
            continue
        mesh = meshes[int(nd["mesh"])]
        mesh_name = str(mesh.get("name", ""))
        skin_idx = nd.get("skin")
        jmap = skin_joint_maps[int(skin_idx)] if skin_idx is not None else None
        mesh_world_to_dl = M_align @ g_worlds[ni]
        rot_to_dl = R_align @ (g_worlds[ni][:3, :3] / max(float(np.cbrt(np.linalg.det(g_worlds[ni][:3, :3]))), 1e-6))

        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            v_raw = _read_accessor(gltf, bin_data, attrs["POSITION"]).astype(np.float64)
            v_rest = (v_raw @ mesh_world_to_dl[:3, :3].T) + mesh_world_to_dl[:3, 3]

            if "NORMAL" in attrs:
                n_raw = _read_accessor(gltf, bin_data, attrs["NORMAL"]).astype(np.float64)
                n_rest = n_raw @ rot_to_dl.T
                nl = np.linalg.norm(n_rest, axis=1, keepdims=True)
                n_rest = n_rest / np.maximum(nl, 1e-8)
            else:
                n_rest = np.tile([0.0, 0.0, 1.0], (len(v_rest), 1))

            uvs = _read_accessor(gltf, bin_data, attrs["TEXCOORD_0"]).astype(np.float32) if "TEXCOORD_0" in attrs else None
            if "indices" in prim:
                indices = _read_accessor(gltf, bin_data, prim["indices"]).astype(np.uint32)
            else:
                indices = np.arange(len(v_rest), dtype=np.uint32)

            if jmap is not None and "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                j0 = jmap[_read_accessor(gltf, bin_data, attrs["JOINTS_0"]).astype(np.int32)]
                w0 = _read_accessor(gltf, bin_data, attrs["WEIGHTS_0"]).astype(np.float32)
                if "JOINTS_1" in attrs and "WEIGHTS_1" in attrs:
                    j1 = jmap[_read_accessor(gltf, bin_data, attrs["JOINTS_1"]).astype(np.int32)]
                    w1 = _read_accessor(gltf, bin_data, attrs["WEIGHTS_1"]).astype(np.float32)
                    j_all = np.concatenate([j0, j1], axis=1)
                    w_all = np.concatenate([w0, w1], axis=1)
                else:
                    j_all, w_all = j0, w0
                w_sum = np.maximum(np.sum(w_all, axis=1, keepdims=True), 1e-6)
                w_all = (w_all / w_sum).astype(np.float32)
            else:
                bi = resolve_abrams_bone_for_node(ni)
                j_all = np.full((len(v_rest), 1), bi, dtype=np.int32)
                w_all = np.ones((len(v_rest), 1), dtype=np.float32)

            mat_idx = prim.get("material")
            if mat_idx is not None and int(mat_idx) < len(mat_cache):
                tex_rgba, bcf, amode, mat_name = mat_cache[int(mat_idx)]
            else:
                tex_rgba, bcf, amode, mat_name = None, (0.8, 0.8, 0.8, 1.0), "OPAQUE", ""

            lname = f"{mesh_name} {mat_name}".lower()
            is_prop = any(k in lname for k in ("gun", "book", "weapon", "holster", "fx", "glow", "particle"))

            v_f32 = np.ascontiguousarray(v_rest, dtype=np.float32)
            n_f32 = np.ascontiguousarray(n_rest, dtype=np.float32)
            primitives.append(
                SkinnedPrimitive(
                    name=f"{mesh_name}:{mat_name}",
                    v_rest=v_f32,
                    n_rest=n_f32,
                    uvs=np.ascontiguousarray(uvs, dtype=np.float32) if uvs is not None else None,
                    indices=np.ascontiguousarray(indices, dtype=np.uint32),
                    joint_indices=np.ascontiguousarray(j_all, dtype=np.int32),
                    joint_weights=np.ascontiguousarray(w_all, dtype=np.float32),
                    base_color=bcf,
                    texture_rgba=tex_rgba,
                    alpha_mode=amode,
                    is_prop=is_prop,
                    v_skinned=v_f32.copy(),
                    n_skinned=n_f32.copy(),
                )
            )

    return RealAbramsModel(primitives=primitives, rest_mats=s_rest_mat, alignment_rms=rms)
