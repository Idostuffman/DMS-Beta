"""Colour changes and sizes of pictures."""

from __future__ import annotations

import colorsys
from pathlib import Path
from typing import Any
import numpy as np
from PIL import Image, ImageOps
from kit_base import Locked, ModError


COLOR_DEFAULTS = {"hue": 0.0, "saturation": 1.0, "brightness": 1.0, "contrast": 1.0, "tint": "#ffffff", "tint_amount": 0.0}


def recolor(rgb: np.ndarray, adj: dict[str, Any]) -> np.ndarray:
    """Colour changes on a (…, 3+) uint8 picture. The preview and the build both use this, so they always match."""
    a = {**COLOR_DEFAULTS, **(adj or {})}
    if all(a[k] == v for k, v in COLOR_DEFAULTS.items() if k != "tint"):
        return rgb
    out = rgb.copy()
    c = rgb[..., :3].astype(np.float32) / 255.0
    w = np.array([0.299, 0.587, 0.114], np.float32)
    if a["hue"]:
        t = np.deg2rad(a["hue"])
        k, cs, sn = 1 / 3, np.cos(t), np.sin(t)
        s = np.sqrt(k) * sn
        d, p, q = cs + k * (1 - cs), k * (1 - cs) - s, k * (1 - cs) + s
        c = c @ np.array([[d, p, q], [q, d, p], [p, q, d]], np.float32).T
    lum = (c @ w)[..., None]
    if a["saturation"] != 1:
        c = lum + (c - lum) * a["saturation"]
    if a["tint_amount"]:
        tint = np.array([int(a["tint"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0
        h, l, s = colorsys.rgb_to_hls(*tint)
        pure = np.array(colorsys.hls_to_rgb(h, 0.5, s), np.float32)
        x = np.clip(lum * (0.35 + 1.3 * l), 0, 1)
        top = np.maximum(tint, pure)
        light = np.where(x < 0.25, 2 * x, 1 - 0.5 * ((1 - np.maximum(x, 0.25)) / 0.75) ** 3)
        painted = light * (pure + (top - pure) * np.clip(2 * x - 1, 0, 1))
        c = c + (painted - c) * a["tint_amount"]
    if a["contrast"] != 1:
        c = (c - 0.5) * a["contrast"] + 0.5
    if a["brightness"] != 1:
        c = c * a["brightness"]
    out[..., :3] = (np.clip(c, 0, 1) * 255 + 0.5).astype(np.uint8)
    return out


def open_picture(path: str | Path, mode: str = "RGBA") -> Image.Image:
    try:
        if str(path).lower().endswith(".svg"):
            import drawing
            return drawing.raster(Path(path).read_text(encoding="utf-8", errors="replace")).convert(mode)
        im = Image.open(path)
        psd = im.format == "PSD"
        im = ImageOps.exif_transpose(im)
        if im.mode[0] in "IF":
            a = np.asarray(im, np.float64)
            top = 255.0 if im.mode[0] == "F" and a.max(initial=0) <= 1 else 1.0 if a.max(initial=0) <= 255 else 1 / 257
            im = Image.fromarray(np.clip(a * top, 0, 255).astype(np.uint8))
        if psd and im.mode == "RGBA":
            a = np.asarray(im, np.float32)
            k = a[..., 3:] / 255
            if (a[..., :3] >= 255 * (1 - k) - 2).all():
                color = np.where(k > 0, (a[..., :3] - 255 * (1 - k)) / np.maximum(k, .001), 255)
                im = Image.fromarray(np.dstack([np.clip(np.round(color), 0, 255), a[..., 3]]).astype(np.uint8))
        return im.convert(mode)
    except FileNotFoundError:
        raise ModError(f"The picture {path} is missing. Import it again.") from None
    except PermissionError:
        raise Locked(f"{Path(path).name} is held by another program at the moment. Close it there, or wait a little, then try again.") from None
    except ModError:
        raise
    except Exception as exc:
        raise ModError(f"{Path(path).name} is not a picture this editor can read. Use PNG, JPG, TGA, BMP, PSD or WEBP.\n({exc})") from None


def resize(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Pillow blackens see-through pixels when it resizes RGBA, but game textures often keep colour under alpha 0."""
    if im.size == size:
        return im
    if im.mode != "RGBA":
        return im.resize(size, Image.Resampling.LANCZOS)
    out = im.convert("RGB").resize(size, Image.Resampling.LANCZOS)
    out.putalpha(im.getchannel("A").resize(size, Image.Resampling.LANCZOS))
    return out


def game_sized(im: Image.Image, limit: int = 4096) -> Image.Image:
    """Textures need power-of-two sides."""
    size = tuple(min(limit, max(4, 2 ** round(np.log2(s)))) for s in im.size)
    return resize(im, size)
