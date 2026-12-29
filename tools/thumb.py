"""Small pictures of models without a window: the accessories' previews."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image


def render(prims: list[dict[str, Any]], size: int = 160, yaw: float = 30, pitch: float = 12) -> Image.Image:
    """`prims`: {"v", "n", "uv", "tri", "color": picture or (r, g, b) from 0 to 1}; front +x, z up. The background is see-through."""
    n = size * 2
    a, b = np.radians([yaw, pitch])
    front = np.array([np.cos(a) * np.cos(b), np.sin(a) * np.cos(b), np.sin(b)])
    right = np.array([-np.sin(a), np.cos(a), 0])
    axes = np.stack([right, np.cross(front, right), front], 1)
    seen = [np.asarray(p["v"], float) @ axes for p in prims]
    pts = np.concatenate([q[np.unique(p["tri"])] for q, p in zip(seen, prims)])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    mid, k = (lo + hi) / 2, n * 0.92 / max((hi - lo)[:2].max(), 1e-6)
    depth, img, sun = np.full((n, n), -np.inf), np.zeros((n, n, 4)), np.array([0.35, 0.65, 0.67])
    for q, p in zip(seen, prims):
        x, y, z = (q[:, 0] - mid[0]) * k + n / 2, n / 2 - (q[:, 1] - mid[1]) * k, q[:, 2]
        nn = np.asarray(p["n"], float) @ axes
        tex = np.asarray(p["color"].convert("RGBA").resize((256, 256)), float) if isinstance(p.get("color"), Image.Image) else None
        flat = np.array([*(np.asarray(p.get("color") if tex is None and p.get("color") is not None else (0.6, 0.6, 0.6))[:3] * 255), 255])
        for t in np.asarray(p["tri"]).reshape(-1, 3):
            X, Y = x[t], y[t]
            x0, x1, y0, y1 = max(0, int(X.min())), min(n - 1, int(X.max()) + 1), max(0, int(Y.min())), min(n - 1, int(Y.max()) + 1)
            d = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
            if x0 > x1 or y0 > y1 or abs(d) < 1e-9:
                continue
            gx, gy = np.arange(x0, x1 + 1) + 0.5, (np.arange(y0, y1 + 1) + 0.5)[:, None]
            u = ((Y[1] - Y[2]) * (gx - X[2]) + (X[2] - X[1]) * (gy - Y[2])) / d
            v = ((Y[2] - Y[0]) * (gx - X[2]) + (X[0] - X[2]) * (gy - Y[2])) / d
            w = 1 - u - v
            zz = u * z[t[0]] + v * z[t[1]] + w * z[t[2]]
            on = (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6) & (zz > depth[y0:y1 + 1, x0:x1 + 1])
            if not on.any():
                continue
            s = np.stack([u[on], v[on], w[on]], 1)
            c = flat
            if tex is not None:
                at = (s @ np.asarray(p["uv"], float)[t] % 1 * 255).astype(int)
                c = tex[at[:, 1], at[:, 0]]
                if p.get("alpha") == "MASK":
                    see = c[:, 3] > 127
                    on[on] = see
                    s, c = s[see], c[see]
            m = s @ nn[t]
            m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
            m[m[:, 2] < 0] *= -1
            light = 0.42 + 0.62 * np.clip(m @ sun, 0, 1) + 0.25 * np.clip(m @ [0.2, 0.45, 0.87], 0, 1) ** 24
            depth[y0:y1 + 1, x0:x1 + 1][on] = zz[on]
            out = np.empty((len(s), 4))
            out[:, :3], out[:, 3] = np.broadcast_to(c, (len(s), 4))[:, :3] * light[:, None], 255
            img[y0:y1 + 1, x0:x1 + 1][on] = out
    img[..., :3] *= img[..., 3:] / 255
    im = np.asarray(Image.fromarray(img.clip(0, 255).astype(np.uint8), "RGBa").convert("RGBA").resize((size, size), Image.Resampling.LANCZOS))
    return Image.fromarray(im)


def render_pose(bones: list[str], parents: list[int], world_pos: np.ndarray, size: int = 160, yaw: float = 30, pitch: float = 12) -> Image.Image:
    """Render a 3D skeleton pose as a clean, depth-sorted figure thumbnail with transparent background."""
    from PIL import ImageDraw

    n = size * 2
    a, b = np.radians([yaw, pitch])
    front = np.array([np.cos(a) * np.cos(b), np.sin(a) * np.cos(b), np.sin(b)])
    right = np.array([-np.sin(a), np.cos(a), 0.0])
    axes = np.stack([right, np.cross(front, right), front], 1)

    keep = [i for i, nm in enumerate(bones) if any(k in nm.lower() for k in ("pelvis", "spine", "neck", "head", "clavicle", "upperarm", "forearm", "hand", "thigh", "calf", "foot", "toe", "arm", "leg", "hip", "chest"))]
    if len(keep) < 6:
        keep = [i for i, p in enumerate(parents) if p >= 0]
    keep_set = set(keep)
    pts = np.asarray(world_pos, float) @ axes
    used = pts[keep] if keep else pts
    lo, hi = used.min(axis=0), used.max(axis=0)
    mid, k = (lo + hi) / 2.0, n * 0.78 / max((hi - lo)[:2].max(), 1e-6)
    sx = (pts[:, 0] - mid[0]) * k + n / 2.0
    sy = n / 2.0 - (pts[:, 1] - mid[1]) * k
    sz = pts[:, 2]

    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    foot_y = float(sy[keep].max()) if keep else n * 0.85
    draw.ellipse((n * 0.24, min(n - 10, foot_y - 4), n * 0.76, min(n - 2, foot_y + 12)), fill=(16, 18, 22, 90))

    segs = []
    for i in keep:
        p = parents[i]
        if p < 0 or p not in keep_set:
            continue
        if float(np.hypot(sx[i] - sx[p], sy[i] - sy[p])) < 1.5:
            continue
        nl = bones[i].lower()
        thick = max(4, round(n * (0.045 if any(w in nl for w in ("spine", "pelvis", "chest", "thigh")) else 0.032 if any(w in nl for w in ("arm", "calf", "leg", "clavicle", "neck")) else 0.02)))
        col = (224, 152, 74, 245) if any(w in nl for w in ("hand", "head")) else (188, 198, 214, 240)
        segs.append((float((sz[i] + sz[p]) * 0.5), i, p, thick, col))
    segs.sort(key=lambda s: s[0])
    for _z, i, p, thick, col in segs:
        draw.line((sx[p], sy[p], sx[i], sy[i]), fill=col, width=thick)
        r = thick * 0.5
        draw.ellipse((sx[i] - r, sy[i] - r, sx[i] + r, sy[i] + r), fill=col)

    head_i = next((i for i in keep if "head" in bones[i].lower()), None)
    if head_i is not None:
        hr = max(8, round(n * 0.072))
        draw.ellipse((sx[head_i] - hr, sy[head_i] - hr, sx[head_i] + hr, sy[head_i] + hr), fill=(235, 165, 86, 250), outline=(42, 46, 54, 220), width=2)
    return im.resize((size, size), Image.Resampling.LANCZOS)
