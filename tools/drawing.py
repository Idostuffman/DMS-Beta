"""The game's icons that are drawings (SVG) instead of pictures: reading, recolouring, and turning a painted picture into one."""

from __future__ import annotations

import os
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

EXT = ".vsvg_c"
_PNG = threading.Lock()
_PAINT = re.compile(r"(\b(?:fill|stroke|stop-color|flood-color|color)\s*[=:]\s*[\"']?\s*)(#[0-9a-fA-F]{3,8}\b|white\b|black\b|rgb\([^)]*\))", re.I)


def is_drawing(path: str) -> bool:
    return path.endswith(EXT)


def text(game: Any, rel: str) -> str:
    import modkit, vrf_icons
    try:
        return vrf_icons.read_vsvg(game.read(rel))
    except Exception:
        pass
    f = next(iter(game.decompile(rel).rglob("*.svg")), None)
    if f is None:
        raise modkit.ModError(f"Could not read the icon {Path(rel).name.split('.')[0]}.")
    return f.read_text(encoding="utf-8", errors="replace")


def size(svg: str) -> tuple[int, int]:
    """Width and height it is drawn for."""
    head = re.search(r"<svg\b[^>]*>", svg, re.S)
    if not head:
        return 64, 64
    if box := re.search(r'viewBox\s*=\s*"\s*[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)', head[0]):
        w, h = float(box[1]), float(box[2])
    else:
        w, h = (float(m[1]) if (m := re.search(rf'\b{k}\s*=\s*"([\d.]+)', head[0])) else 64.0 for k in ("width", "height"))
    return max(1, round(w)), max(1, round(h))


def raster(svg: str, longest: int = 512) -> Image.Image:
    """As a picture with a see-through background."""
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    import modkit
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not r.isValid():
        raise modkit.ModError("This SVG drawing could not be read.")
    w, h = size(svg)
    k = longest / max(w, h)
    im = QImage(max(1, round(w * k)), max(1, round(h * k)), QImage.Format.Format_RGBA8888)
    im.fill(Qt.GlobalColor.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, im.width(), im.height()))
    p.end()
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].reshape(im.height(), im.width(), 4)
    return Image.fromarray(a.copy())


def recolored(svg: str, color: dict[str, Any]) -> str:
    """Every colour in it changed the way the same sliders change a picture."""
    import modkit

    def new(m: re.Match[str]) -> str:
        c = m[2].lower()
        if c.startswith("rgb"):
            nums = [float(x) for x in re.findall(r"[\d.]+", c)[:3]]
            if len(nums) < 3:
                return m[0]
            rgb = [round(min(255, x)) for x in nums]
        else:
            c = {"white": "#ffffff", "black": "#000000"}.get(c, c)
            h = c[1:] if len(c) > 5 else "".join(x * 2 for x in c[1:])
            rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        out = modkit.recolor(np.array([[[*rgb, 255]]], np.uint8), {**color, "tint_amount": 0})[0, 0]
        if k := float(color.get("tint_amount") or 0):
            t = [int(color.get("tint", "#ffffff").lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
            light = max(int(x) for x in out[:3]) / 255
            out = [round(int(a) * (1 - k) + b * light * k) for a, b in zip(out, t)]
        return f"{m[1]}#{out[0]:02x}{out[1]:02x}{out[2]:02x}"

    return _PAINT.sub(new, svg)


def trace(im: Image.Image, width: int, height: int, colors: int = 12, detail: int = 400) -> str:
    """A painted picture as a drawing: a few flat colours, each with a smooth outline. `detail`: points along its shorter side, so that thin"""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPainterPath, QRegion

    import modkit
    im = im.convert("RGBA")
    k = min(detail / min(im.size), 1024 / max(im.size))
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)
    a = np.asarray(im)
    seen = a[..., 3] > 110
    if not seen.any():
        raise modkit.ModError("This picture is completely see-through.")
    flat = np.where(seen[..., None], a[..., :3], a[..., :3][seen].mean(axis=0).astype(np.uint8)).astype(np.uint8)
    q = Image.fromarray(flat).quantize(32, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    index, palette = np.array(q), np.array(q.getpalette(), np.uint8).reshape(-1, 3)
    counts = np.bincount(index[seen], minlength=len(palette))
    keep: list[int] = []
    for i in np.argsort(-counts).tolist():
        if counts[i] and len(keep) < colors and all(np.abs(palette[i].astype(int) - palette[j].astype(int)).sum() > 60 for j in keep) and (counts[i] > 0.004 * seen.sum() or not keep):
            keep.append(i)
    near = np.array(keep)[np.argmin(((palette[:, None].astype(int) - palette[keep][None].astype(int)) ** 2).sum(axis=2), axis=1)]
    index = np.asarray(Image.fromarray(near[index].astype(np.uint8)).filter(ImageFilter.ModeFilter(3)))
    kinds = sorted((int(i) for i in np.unique(index[seen])), key=lambda i: -int((index[seen] == i).sum()))
    sx, sy = width / im.width, height / im.height
    out = []
    left = seen.copy()
    for i in kinds:
        region = QRegion()
        for y in range(left.shape[0]):
            edge = np.flatnonzero(np.diff(np.concatenate([[0], left[y].astype(np.int8), [0]])))
            for x0, x1 in edge.reshape(-1, 2):
                region += QRect(int(x0), y, int(x1 - x0), 1)
        path = QPainterPath()
        path.addRegion(region)
        d = []
        for poly in path.simplified().toSubpathPolygons():
            p = np.array([(v.x(), v.y()) for v in poly])
            if len(p) > 1 and (p[0] == p[-1]).all():
                p = p[:-1]
            if len(p) < 3:
                continue
            p = _fewer(_smooth(p)) * (sx, sy)
            if len(p) < 3:
                continue
            d.append("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in p) + "Z")
        if d:
            out.append(f'<path fill="#{palette[i][0]:02x}{palette[i][1]:02x}{palette[i][2]:02x}" fill-rule="evenodd" d="{"".join(d)}"/>')
        left &= index != i
    return f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg">\n' + "\n".join(out) + "\n</svg>\n"


def _smooth(p: np.ndarray) -> np.ndarray:
    """The stairs of the pixels as slopes; long straight edges and their corners stay."""
    step = np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1)
    out = []
    for i in range(len(p)):
        a, b, n = p[i], p[(i + 1) % len(p)], step[i]
        if n <= 6:
            out.append((a + b) / 2)
        else:
            out += [a + (b - a) * (1.0 / n), b - (b - a) * (1.0 / n)]
    return np.array(out)


def _fewer(p: np.ndarray, off: float = 0.35) -> np.ndarray:
    """Without the points that hardly change the outline."""
    keep = np.zeros(len(p) + 1, bool)
    q = np.concatenate([p, p[:1]])
    far = int(np.argmax(((p - p[0]) ** 2).sum(axis=1)))
    keep[[0, far, len(p)]] = True
    todo = [(0, far), (far, len(p))]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d = q[b] - q[a]
        v = q[a + 1:b] - q[a]
        dist = np.abs(d[0] * v[:, 1] - d[1] * v[:, 0]) / max(float(np.hypot(*d)), 1e-9)
        i = int(np.argmax(dist))
        if dist[i] > off:
            m = a + 1 + i
            keep[m] = True
            todo += [(a, m), (m, b)]
    return p[keep[:-1]]


def info(game: Any, rel: str) -> dict[str, Any]:
    if not is_drawing(rel):
        return game.texture_info(rel)
    w, h = size(text(game, rel))
    k = max(1, 512 // max(w, h))
    return {"w": w * k, "h": h * k, "mips": 1, "format": "drawing"}


def png(game: Any, rel: str) -> Path:
    if not is_drawing(rel):
        return game.texture_png(rel)
    with _PNG:
        return _png(game, rel)


def _png(game: Any, rel: str) -> Path:
    import modkit
    out = game.cache / "png" / f"{modkit.slug(rel)}.svg.png"
    if not out.exists():
        i = info(game, rel)
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(f".{os.getpid()}.part")
        raster(text(game, rel), max(i["w"], i["h"])).save(part, "PNG")
        part.replace(out)
    return out


def cleaned(data: bytes, name: str = "The drawing") -> str:
    """Only what is drawn. Programs write folders, names and links to files of this PC into their drawings, and the mod keeps the text as it is."""
    import xml.etree.ElementTree as ET

    import modkit
    svg, link = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError) as exc:
        raise modkit.ModError(f"{name} is damaged or not an SVG drawing.\n({exc})") from None
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise modkit.ModError(f"{name} is not an SVG drawing.")
    known = lambda tag: tag[0] != "{" or tag[1:].split("}")[0] in (svg, link)  # noqa: E731
    css = lambda t: re.sub(r"@import[^;]*;?|-inkscape-[^;}]*;?|url\(\s*[\"']?(?!#|data:)[^)]*\)", "", t)  # noqa: E731

    def walk(el: ET.Element) -> None:
        for k, v in list(el.attrib.items()):
            if not known(k) or k.rsplit("}", 1)[-1] == "href" and not v.strip().startswith(("#", "data:")):
                del el.attrib[k]
            else:
                el.attrib[k] = css(v)
        for c in list(el):
            if not known(c.tag) or c.tag.rsplit("}", 1)[-1] in ("metadata", "title", "desc", "script", "foreignObject"):
                el.remove(c)
            else:
                walk(c)
        if el.tag.rsplit("}", 1)[-1] == "style":
            el.text = css(el.text or "")

    walk(root)
    ET.register_namespace("", svg)
    ET.register_namespace("xlink", link)
    if root.tag == "svg":
        root.set("xmlns", svg)
    return ET.tostring(root, encoding="unicode")


def own(game: Any, rel: str, file: str) -> str:
    """The user's picture as the drawing that goes into the mod. The Icons and portraits page and the HUD show this one too."""
    import modkit
    return _own(game, rel, file, modkit.source_path(file).stat().st_mtime_ns)


@lru_cache(maxsize=64)
def _own(game: Any, rel: str, file: str, _saved: int) -> str:
    import modkit
    f = modkit.source_path(file)
    if f.suffix.lower() == ".svg":
        return cleaned(f.read_bytes(), f.name)
    i = info(game, rel)
    return trace(modkit.own_picture(file, rel, i["w"], i["h"]), *size(text(game, rel)))


def build(game: Any, e: dict[str, Any], cc: Any) -> dict[str, bytes]:
    rel = e["path"][:-2]
    new = own(game, e["path"], e["file"]) if e.get("file") else text(game, e["path"])
    if e.get("color"):
        new = recolored(new, e["color"])
    p = cc.content / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new, encoding="utf-8")
    return cc.run([rel])


def recolored_pixels(a: np.ndarray, color: dict[str, Any]) -> np.ndarray:
    """What `recolored` does, on the picture of a drawing."""
    import modkit
    out = modkit.recolor(a, {**color, "tint_amount": 0})
    if k := float(color.get("tint_amount") or 0):
        t = np.array([int(color.get("tint", "#ffffff").lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], np.float32)
        c = out[..., :3].astype(np.float32)
        out = np.dstack([(c * (1 - k) + t * c.max(axis=2, keepdims=True) / 255 * k + 0.5).astype(np.uint8), out[..., 3:]])
    return out
