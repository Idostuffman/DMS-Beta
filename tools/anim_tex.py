"""Animated textures and GIFs: frame extraction, power-of-two flipbook packing, and Source 2 pbr.vfx DynamicParams."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageSequence

_ANIM_EXTS = {".gif", ".webp", ".png", ".apng"}
_GRIDS = ((2, 1), (2, 2), (4, 2), (4, 4), (8, 4), (8, 8))


def is_animated(path: str | Path) -> bool:
    """True when `path` is a multi-frame animated image (e.g. animated GIF or WebP)."""
    p = Path(path)
    if p.suffix.lower() not in _ANIM_EXTS or not p.is_file():
        return False
    try:
        with Image.open(p) as im:
            return int(getattr(im, "n_frames", 1)) > 1
    except (OSError, ValueError):
        return False


def load_frames(path: str | Path, max_frames: int = 32, max_side: int = 1024) -> tuple[list[Image.Image], float]:
    """Read composited RGBA frames from an animated image and return `(frames, fps)`."""
    frames: list[Image.Image] = []
    durations: list[float] = []
    with Image.open(path) as im:
        for fr in ImageSequence.Iterator(im):
            dur = float(fr.info.get("duration", im.info.get("duration", 100)) or 100)
            durations.append(min(1000.0, max(20.0, dur)))
            rgba = fr.convert("RGBA")
            if max(rgba.size) > max_side:
                s = max_side / max(rgba.size)
                rgba = rgba.resize((max(4, round(rgba.width * s)), max(4, round(rgba.height * s))), Image.Resampling.LANCZOS)
            frames.append(rgba)
    if not frames:
        raise ValueError(f"No frames in {path}")
    avg_ms = sum(durations) / len(durations) if durations else 100.0
    fps = min(30.0, max(1.0, 1000.0 / avg_ms))
    if len(frames) > max_frames:
        idx = [int(i * len(frames) / max_frames) for i in range(max_frames)]
        frames = [frames[i] for i in idx]
    return frames, fps


def choose_grid(n: int) -> tuple[int, int]:
    """Pick a `(cols, rows)` power-of-two grid whose cell count fits `n` frames."""
    target = max(2, min(64, int(n)))
    for cols, rows in _GRIDS:
        if cols * rows >= target:
            return cols, rows
    return _GRIDS[-1]


def _pow2(v: int, lo: int = 64, hi: int = 2048) -> int:
    return min(hi, max(lo, 2 ** round(math.log2(max(1, v)))))


def pack_flipbook(frames: list[Image.Image], fps: float, max_atlas: int = 2048,
                  cols_rows: tuple[int, int] | None = None) -> tuple[Image.Image, int, int, float]:
    """Pack `frames` into a power-of-two RGBA flipbook atlas and return `(atlas, cols, rows, eff_fps)`."""
    if len(frames) == 1:
        frames = [frames[0], frames[0]]
    cols, rows = cols_rows or choose_grid(len(frames))
    k_cells = cols * rows
    sampled = [frames[int(i * len(frames) / k_cells)] for i in range(k_cells)]
    eff_fps = float(fps) * (k_cells / max(1, len(frames)))
    w0, h0 = sampled[0].size
    tile_w = min(max_atlas // cols, _pow2(w0, 64, max_atlas // cols))
    tile_h = min(max_atlas // rows, _pow2(h0, 64, max_atlas // rows))
    atlas = Image.new("RGBA", (tile_w * cols, tile_h * rows), (0, 0, 0, 0))
    for i, fr in enumerate(sampled):
        tile = fr if fr.size == (tile_w, tile_h) else fr.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        c, r = i % cols, i // cols
        atlas.paste(tile, (c * tile_w, r * tile_h))
    return atlas, cols, rows, eff_fps


def apply_vmat_flipbook(vals: dict[str, str], cols: int, rows: int, fps: float) -> None:
    """Configure Source 2 `pbr.vfx` texture transforms + `DynamicParams` for flipbook playback."""
    sx, sy = 1.0 / cols, 1.0 / rows
    vals["F_ENABLE_TEXTURE_TRANSFORMS"] = "1"
    vals["g_vAlbedoTexcoordScale1"] = f"[{sx:.6f} {sy:.6f} 0.0 0.0]"
    vals["g_vAlbedoTexcoordOffset1"] = "[0.0 0.0 0.0 0.0]"
    row_rate = float(fps) / cols
    expr = f"return float2(floor(time*{fps:.4f})*{sx:.6f},floor(time*{row_rate:.4f})*{sy:.6f});"
    vals["{DynamicParams}"] = f'\t"DynamicParams"\n\t{{\n\t\t"g_vAlbedoTexcoordOffset1"\t"{expr}"\n\t}}'


def part_animated_files(part: dict[str, Any], resolve: Callable[[str], Path]) -> list[str]:
    """Return animated file references used on `part` (whole-part texture or enabled decals)."""
    out: list[str] = []
    if pic := part.get("picture"):
        if is_animated(resolve(pic)):
            out.append(pic)
    for q in part.get("prints") or ():
        if q.get("on", True) is not False and (f := q.get("file")):
            if is_animated(resolve(f)):
                out.append(f)
    return out
