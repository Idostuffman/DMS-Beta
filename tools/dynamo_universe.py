"""Bake Dynamo's in-game cosmic universe head texture from Deadlock's particle sprites."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

_VOID_MAT = "dynamo_void"
_CACHE_NAME = "dynamo_universe_v1.png"
_SIZE = 1024

_GLOW_VTEX = "materials/particle/glows/glow05.vtex_c"
_NEBULA_VTEX = "materials/particle/smoke/nebula/smoke_nebula.vtex_c"
_FLARE_VTEX = "materials/particle/particle_flare_sheet.vtex_c"


def _extract_vtex_frames(game: Any, vtex_rel: str) -> list[np.ndarray]:
    """Extract all PNG frames from a Source 2 `.vtex_c` sprite sheet as float32 RGBA."""
    src = game.loose(vtex_rel)
    with tempfile.TemporaryDirectory(prefix="dms_vtex_") as tmp:
        tmp_dir = Path(tmp)
        game._cli("-i", str(src), "-o", str(tmp_dir) + "/", "-d", "-q")
        pngs = sorted(tmp_dir.rglob("*.png"))
        seq = [p for p in pngs if "_seq" in p.stem]
        chosen = seq or pngs
        frames: list[np.ndarray] = []
        for p in chosen:
            with Image.open(p) as im:
                arr = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
                frames.append(arr)
        return frames


def _rasterize_dome_directions(prim: Any, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Map each covered UV pixel of `dynamo_void` to its 3D unit direction from dome center."""
    v = np.asarray(prim.v_rest, dtype=np.float64)
    uv = np.asarray(prim.uvs, dtype=np.float64)
    idx = np.asarray(prim.indices, dtype=np.int64).reshape(-1, 3)

    used_v = v[np.unique(idx)]
    center = np.array(
        [
            0.5 * (used_v[:, 0].min() + used_v[:, 0].max()),
            0.5 * (used_v[:, 1].min() + used_v[:, 1].max()),
            used_v[:, 2].min() + 0.55 * (used_v[:, 2].max() - used_v[:, 2].min()),
        ],
        dtype=np.float64,
    )
    rel = v - center[None, :]

    dir_buf = np.zeros((size, size, 3), dtype=np.float32)
    mask = np.zeros((size, size), dtype=bool)

    px_u = uv[:, 0] * (size - 1)
    px_v = (1.0 - uv[:, 1]) * (size - 1)

    for i0, i1, i2 in idx:
        u0, v0 = px_u[i0], px_v[i0]
        u1, v1 = px_u[i1], px_v[i1]
        u2, v2 = px_u[i2], px_v[i2]
        area = (u1 - u0) * (v2 - v0) - (v1 - v0) * (u2 - u0)
        if abs(area) < 1e-6:
            continue

        x0 = max(0, int(math.floor(min(u0, u1, u2))) - 1)
        x1 = min(size - 1, int(math.ceil(max(u0, u1, u2))) + 1)
        y0 = max(0, int(math.floor(min(v0, v1, v2))) - 1)
        y1 = min(size - 1, int(math.ceil(max(v0, v1, v2))) + 1)
        if x1 < x0 or y1 < y0:
            continue

        xs = np.arange(x0, x1 + 1, dtype=np.float64)[None, :]
        ys = np.arange(y0, y1 + 1, dtype=np.float64)[:, None]

        w0 = ((u1 - xs) * (v2 - ys) - (v1 - ys) * (u2 - xs)) / area
        w1 = ((u2 - xs) * (v0 - ys) - (v2 - ys) * (u0 - xs)) / area
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not np.any(inside):
            continue

        p = (
            w0[inside, None] * rel[i0]
            + w1[inside, None] * rel[i1]
            + w2[inside, None] * rel[i2]
        )
        norms = np.linalg.norm(p, axis=1, keepdims=True)
        p /= np.maximum(norms, 1e-8)

        sub_dir = dir_buf[y0 : y1 + 1, x0 : x1 + 1]
        sub_mask = mask[y0 : y1 + 1, x0 : x1 + 1]
        sub_dir[inside] = p.astype(np.float32)
        sub_mask[inside] = True


    for _ in range(3):
        if np.all(mask):
            break
        grown = mask.copy()
        new_dir = dir_buf.copy()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            shifted_m = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
            shifted_d = np.roll(np.roll(dir_buf, dy, axis=0), dx, axis=1)
            fill = (~grown) & shifted_m
            if np.any(fill):
                new_dir[fill] = shifted_d[fill]
                grown |= fill
        dir_buf = new_dir
        mask = grown


    if not np.all(mask):
        dir_buf[~mask] = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    return dir_buf, mask


def _sample_sprite_on_dome(
    dirs: np.ndarray,
    sprite: np.ndarray,
    center_dir: tuple[float, float, float],
    scale: float,
    angle_rad: float,
) -> np.ndarray:
    """Project an RGBA particle sprite onto the 3D dome via a tangent-plane billboard."""
    c = np.array(center_dir, dtype=np.float32)
    c /= max(float(np.linalg.norm(c)), 1e-8)

    ref = np.array([0.0, 0.0, 1.0], dtype=np.float32) if abs(c[2]) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=np.float32)
    t1 = np.cross(ref, c)
    t1 /= max(float(np.linalg.norm(t1)), 1e-8)
    t2 = np.cross(c, t1)

    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    u_axis = ca * t1 + sa * t2
    v_axis = -sa * t1 + ca * t2

    dot = dirs[..., 0] * c[0] + dirs[..., 1] * c[1] + dirs[..., 2] * c[2]
    front = dot > 0.05

    u = (dirs[..., 0] * u_axis[0] + dirs[..., 1] * u_axis[1] + dirs[..., 2] * u_axis[2]) / scale + 0.5
    v = (dirs[..., 0] * v_axis[0] + dirs[..., 1] * v_axis[1] + dirs[..., 2] * v_axis[2]) / scale + 0.5
    valid = front & (u >= 0.0) & (u < 1.0) & (v >= 0.0) & (v < 1.0)

    out = np.zeros((*dirs.shape[:2], 4), dtype=np.float32)
    if not np.any(valid):
        return out

    sh, sw = sprite.shape[:2]
    fx = u[valid] * (sw - 1)
    fy = v[valid] * (sh - 1)
    x0 = np.floor(fx).astype(np.int32)
    y0 = np.floor(fy).astype(np.int32)
    x1 = np.minimum(x0 + 1, sw - 1)
    y1 = np.minimum(y0 + 1, sh - 1)
    tx = (fx - x0)[:, None]
    ty = (fy - y0)[:, None]

    c00 = sprite[y0, x0]
    c10 = sprite[y0, x1]
    c01 = sprite[y1, x0]
    c11 = sprite[y1, x1]
    sampled = (
        (1.0 - tx) * (1.0 - ty) * c00
        + tx * (1.0 - ty) * c10
        + (1.0 - tx) * ty * c01
        + tx * ty * c11
    )
    fade = np.clip((dot[valid] - 0.05) / 0.25, 0.0, 1.0)[:, None]
    sampled *= fade
    out[valid] = sampled
    return out


def _bake_universe_png(game: Any, prim: Any, out_path: Path) -> Path:
    """Bake Dynamo's cosmic nebula + core glow + star flares onto `dynamo_void`'s UV layout."""
    glows = _extract_vtex_frames(game, _GLOW_VTEX)
    nebulas = _extract_vtex_frames(game, _NEBULA_VTEX)
    flares = _extract_vtex_frames(game, _FLARE_VTEX)

    dirs, _mask = _rasterize_dome_directions(prim, _SIZE)


    front_bias = np.clip(dirs[..., 0] * 0.65 + dirs[..., 2] * 0.50, 0.0, 1.0)
    col = np.zeros((_SIZE, _SIZE, 3), dtype=np.float32)
    col[..., 0] = 0.031 + 0.087 * (front_bias ** 1.8)
    col[..., 1] = 0.020 + 0.043 * (front_bias ** 2.0)
    col[..., 2] = 0.016 + 0.008 * (front_bias ** 2.2)


    nebula_placements = [
        ((0.88, 0.02, 0.46), 1.35, 0.20, 0, (1.00, 0.70, 0.30), 1.15),
        ((0.76, -0.45, 0.46), 1.25, 1.15, 1, (0.94, 0.60, 0.26), 0.90),
        ((0.76, 0.45, 0.46), 1.25, -0.85, 2, (0.98, 0.66, 0.28), 0.90),
        ((0.25, -0.06, 0.96), 1.30, 2.10, 3, (0.90, 0.56, 0.24), 0.85),
        ((0.15, -0.85, 0.50), 1.25, 0.75, 0, (0.82, 0.50, 0.22), 0.75),
        ((0.15, 0.85, 0.50), 1.25, -1.40, 2, (0.84, 0.52, 0.23), 0.75),
        ((-0.55, -0.55, 0.62), 1.35, 1.70, 1, (0.72, 0.42, 0.19), 0.60),
        ((-0.55, 0.55, 0.62), 1.35, -0.40, 3, (0.72, 0.42, 0.19), 0.60),
        ((-0.88, 0.00, 0.45), 1.35, 2.60, 0, (0.65, 0.38, 0.17), 0.55),
        ((0.92, 0.20, 0.14), 1.05, 0.90, 2, (0.95, 0.62, 0.27), 0.75),
        ((0.92, -0.20, 0.14), 1.05, -1.10, 1, (0.95, 0.62, 0.27), 0.75),
    ]
    for cdir, sc, ang, fi, tint, weight in nebula_placements:
        tex = nebulas[fi % len(nebulas)]
        s = _sample_sprite_on_dome(dirs, tex, cdir, sc, ang)
        a = s[..., 3:4] * weight
        rgb = s[..., :3] * np.array(tint, dtype=np.float32)[None, None, :]
        col += rgb * a


    if glows:
        gtex = glows[0]
        glow_placements = [
            ((0.88, 0.00, 0.46), 1.15, 0.0, (1.00, 0.80, 0.50), 1.50),
            ((0.92, 0.14, 0.34), 0.72, 0.4, (1.00, 0.86, 0.62), 1.10),
            ((0.25, -0.20, 0.94), 0.95, -0.3, (0.96, 0.72, 0.44), 0.65),
            ((0.15, 0.85, 0.45), 0.90, 0.6, (0.90, 0.64, 0.38), 0.50),
            ((0.15, -0.85, 0.45), 0.90, -0.6, (0.90, 0.64, 0.38), 0.50),
        ]
        for cdir, sc, ang, tint, weight in glow_placements:
            s = _sample_sprite_on_dome(dirs, gtex, cdir, sc, ang)
            a = s[..., 3:4] * weight
            rgb = s[..., :3] * np.array(tint, dtype=np.float32)[None, None, :]
            col += rgb * a


    sharp_flares = [flares[i] for i in (0, 3, 4, 5) if i < len(flares)] or flares
    flare_placements = [
        ((0.88, 0.02, 0.46), 0.46, 0.15, 0, 1.75),
        ((0.78, 0.38, 0.50), 0.36, 0.75, 1, 1.45),
        ((0.76, -0.40, 0.50), 0.34, -0.45, 2, 1.40),
        ((0.46, 0.18, 0.86), 0.32, 1.10, 3, 1.25),
        ((0.46, -0.24, 0.85), 0.30, -1.20, 0, 1.20),
        ((0.93, -0.15, 0.28), 0.26, 0.35, 1, 1.15),
        ((0.91, 0.24, 0.26), 0.24, -0.60, 2, 1.10),
        ((0.25, 0.78, 0.58), 0.28, 0.50, 3, 1.00),
        ((0.25, -0.78, 0.58), 0.28, 1.40, 0, 1.00),
        ((-0.22, 0.65, 0.72), 0.26, -0.80, 1, 0.90),
        ((-0.22, -0.65, 0.72), 0.26, 0.90, 2, 0.90),
        ((-0.72, 0.35, 0.58), 0.26, 0.25, 3, 0.85),
        ((-0.72, -0.35, 0.58), 0.26, -0.95, 0, 0.85),
        ((0.66, 0.62, 0.20), 0.22, 0.40, 1, 0.90),
        ((0.66, -0.62, 0.20), 0.22, -0.30, 2, 0.90),
        ((0.86, 0.10, -0.10), 0.20, 0.65, 3, 0.85),
        ((0.86, -0.10, -0.10), 0.20, -0.55, 0, 0.85),
        ((-0.86, 0.05, 0.50), 0.25, 1.05, 1, 0.80),
    ]
    flare_tint = np.array([1.0, 0.90, 0.75], dtype=np.float32)[None, None, :]
    for cdir, sc, ang, fi, weight in flare_placements:
        tex = sharp_flares[fi % len(sharp_flares)]
        s = _sample_sprite_on_dome(dirs, tex, cdir, sc, ang)
        a = s[..., 3:4] * weight
        col += flare_tint * (0.45 + 0.55 * s[..., :3]) * a


    rng = np.random.default_rng(42)
    for _ in range(45):
        sdir = rng.normal(size=3).astype(np.float32)
        sdir[2] = abs(sdir[2]) * 0.85 + 0.05
        sdir /= max(float(np.linalg.norm(sdir)), 1e-8)
        dot_s = np.clip(dirs[..., 0] * sdir[0] + dirs[..., 1] * sdir[1] + dirs[..., 2] * sdir[2], -1.0, 1.0)
        dist2 = np.maximum(0.0, 2.0 * (1.0 - dot_s))
        sigma2 = float(rng.uniform(0.00018, 0.00055))
        bright = float(rng.uniform(0.65, 1.35))
        star = np.exp(-dist2 / sigma2)[..., None] * bright
        col += star * np.array([1.0, 0.92, 0.76], dtype=np.float32)[None, None, :]


    col = col / (1.0 + 0.32 * col)
    rgb_u8 = np.clip(col * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba_u8 = np.dstack([rgb_u8, np.full((_SIZE, _SIZE), 255, dtype=np.uint8)])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba_u8, mode="RGBA").save(out_path, format="PNG")
    return out_path


def apply_to_asset(game: Any, asset: Any) -> Path | None:
    """Attach Dynamo's baked cosmic universe texture to `dynamo_void` primitives on `asset`."""
    void_prims = [
        p for p in getattr(asset, "primitives", ())
        if p.material_name.split(".")[0].lower() == _VOID_MAT and p.uvs is not None and len(p.indices) >= 3
    ]
    if not void_prims:
        return None

    cache_path = Path(game.cache) / "png" / _CACHE_NAME
    if not cache_path.exists():
        _bake_universe_png(game, void_prims[0], cache_path)

    with Image.open(cache_path) as im:
        rgba = im.convert("RGBA")
        w, h = rgba.size
        raw = rgba.tobytes()

    for p in void_prims:
        p.texture_rgba = (w, h, raw)
        p.base_color = (1.0, 1.0, 1.0, 1.0)
        p.glow = None
        p.surface = {"glass_mode": 3, "si_scale": 1.15}
        p.gl_tex_id = 0

    setattr(asset, "_dynamo_universe_path", cache_path)
    return cache_path


def apply_to_asset_lazy(asset: Any) -> Path | None:
    """Apply Dynamo's universe texture on demand when an asset was loaded without `Game`."""
    if getattr(asset, "_dynamo_universe_path", None) is not None:
        return None
    if not any(p.material_name.split(".")[0].lower() == _VOID_MAT for p in getattr(asset, "primitives", ())):
        return None
    try:
        import modkit
        return apply_to_asset(modkit.Game(), asset)
    except Exception:
        return None


def default_pictures(asset: Any, pics: dict[str, Path] | None = None) -> dict[str, Path]:
    """Include Dynamo's universe PNG in `pictures` for exports unless already overridden."""
    out = dict(pics or {})
    uni = getattr(asset, "_dynamo_universe_path", None)
    if uni is None or not Path(uni).exists():
        return out
    for p in getattr(asset, "primitives", ()):
        mat = p.material_name
        if mat.split(".")[0].lower() == _VOID_MAT and mat not in out and _VOID_MAT not in out:
            out[mat] = Path(uni)
    return out
