"""Paints panels that `panorama` has put in their places: colours, pictures, masks, shadows and words, the way the game does it."""

from __future__ import annotations

import math
import re
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QTransform

from panorama import Node, border, color, matrix, number

FMT = QImage.Format.Format_RGBA8888_Premultiplied
LIGHT = QImage.Format.Format_RGBA16FPx4_Premultiplied
HINTS = QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing
SOFT = 1.5


def firm(strength: float | None) -> float:
    return 1.0 if strength is None else 2.5 * max(0.0, strength - 1)


Pictures = Callable[[str, float, float], "QImage | None"]


def blank(w: int, h: int) -> QImage:
    im = QImage(max(1, w), max(1, h), LIGHT)
    im.fill(0)
    return im


def pixels(im: QImage) -> np.ndarray:
    """The picture's own memory: changing it changes the picture."""
    return np.frombuffer(im.bits(), np.float16).reshape(im.height(), im.bytesPerLine() // 8, 4)[:, :im.width()]


def to_light(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def to_screen(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)


_LUT = to_light(np.arange(256) / 255).astype(np.float32)


def lit(im: QImage) -> QImage:
    """An ordinary picture as light."""
    im = im.convertToFormat(QImage.Format.Format_RGBA8888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine() // 4, 4)[:, :im.width()]
    out = blank(im.width(), im.height())
    alpha = a[..., 3:].astype(np.float32) / 255
    pixels(out)[:] = np.dstack([_LUT[a[..., :3]] * alpha, alpha])
    return out


def shown(im: QImage, behind: float = 0.25) -> QImage:
    """For the screen. There things are laid over each other by their numbers, so the opacity is made such that it comes out right over black and over a rather dark street."""
    a = pixels(im).astype(np.float32).clip(0, 1)
    c = to_screen(a[..., :3])
    over = to_screen(a[..., :3] + (1 - a[..., 3:]) * float(to_light(np.float32(behind))))
    alpha = (1 - (over - c).mean(-1, keepdims=True) / behind).clip(0, 1)
    out = (np.dstack([np.minimum(c, alpha), alpha]) * 255).round().astype(np.uint8)
    return QImage(out.tobytes(), im.width(), im.height(), im.width() * 4, FMT).copy()

def qcolor(v: str) -> QColor | None:
    c = color(v)
    return QColor.fromRgbF(*(float(_LUT[v]) for v in c[:3]), c[3] / 255) if c else None


def url(v: str) -> str:
    m = re.search(r'url\(\s*"?([^")]+)"?\s*\)', v or "")
    return m[1] if m else ""


def shape(n: Node, grow: float = 0) -> QPainterPath:
    """The panel with its round corners."""
    r = [(number(v[:-1]) / 100 * min(n.w, n.h) if v.endswith("%") else number(v) * n.scale) for v in n.style.get("border-radius", "0").split("/")[0].split()] or [0]
    r = [r[0], r[1 % len(r)], r[2 % len(r)] if len(r) > 2 else r[0], r[3] if len(r) > 3 else r[1 % len(r)]]
    r = [max(0.0, min(v, n.w / 2, n.h / 2) + (grow if v else 0)) for v in r]
    x, y, w, h = -grow, -grow, n.w + 2 * grow, n.h + 2 * grow
    p = QPainterPath()
    if len(set(r)) == 1:
        p.addRoundedRect(QRectF(x, y, w, h), r[0], r[0])
        return p
    p.moveTo(x + r[0], y)
    p.lineTo(x + w - r[1], y)
    p.arcTo(x + w - 2 * r[1], y, 2 * r[1], 2 * r[1], 90, -90)
    p.lineTo(x + w, y + h - r[2])
    p.arcTo(x + w - 2 * r[2], y + h - 2 * r[2], 2 * r[2], 2 * r[2], 0, -90)
    p.lineTo(x + r[3], y + h)
    p.arcTo(x, y + h - 2 * r[3], 2 * r[3], 2 * r[3], 270, -90)
    p.lineTo(x, y + r[0])
    p.arcTo(x, y, 2 * r[0], 2 * r[0], 180, -90)
    p.closeSubpath()
    return p


def brush(v: str, n: Node) -> QBrush | None:
    """A colour or a gradient."""
    if not v or v.strip() == "none":
        return None
    if c := qcolor(v):
        return QBrush(c) if c.alpha() else None
    m = re.match(r"\s*gradient\(\s*(linear|radial)\s*,(.*)\)\s*$", v, re.S)
    if not m:
        return None
    at = lambda s, whole: number(s) / 100 * whole if "%" in s else number(s) * n.scale  # noqa: E731
    head = re.split(r",\s*(?=from|to|color-stop)", m[2], maxsplit=1)[0]
    pts = [p.split() for p in head.split(",")]
    if m[1] == "linear":
        g: Any = QLinearGradient(at(pts[0][0], n.w), at(pts[0][1], n.h), at(pts[1][0], n.w), at(pts[1][1], n.h))
    else:
        rx, ry = at(pts[2][0], n.w), at(pts[2][1], n.h)
        cx, cy = at(pts[0][0], n.w), at(pts[0][1], n.h)
        g = QRadialGradient(0, 0, 1)
    stops = [(0.0 if k == "from" else 1.0, c) for k, c in re.findall(r"\b(from|to)\(\s*((?:rgba?\([^)]*\)|[^()\s])+)\s*\)", v)]
    stops += [(number(a), c) for a, c in re.findall(r"color-stop\(\s*([\d.]+)\s*,\s*((?:rgba?\([^)]*\)|[^()\s])+)\s*\)", v)]
    for a, c in sorted(stops, key=lambda t: t[0]):
        if q := qcolor(c):
            g.setColorAt(min(1.0, max(0.0, a)), q)
    b = QBrush(g)
    if m[1] == "radial":
        b.setTransform(QTransform(rx or 1, 0, 0, ry or 1, cx, cy))
    return b


def blurred(im: QImage, radius: float) -> QImage:
    if radius < 0.3:
        return im
    a = pixels(im).astype(np.float32)
    k = int(math.ceil(radius * 3))
    w = np.exp(-0.5 * (np.arange(-k, k + 1) / radius) ** 2).astype(np.float32)
    w /= w.sum()
    for axis in (0, 1):
        out = a * w[k]
        for i in range(1, k + 1):
            if i < a.shape[axis]:
                first, last = (np.s_[:-i], np.s_[i:]) if axis == 0 else (np.s_[:, :-i], np.s_[:, i:])
                out[last] += a[first] * w[k + i]
                out[first] += a[last] * w[k + i]
        a = out
    pixels(im)[:] = a
    return im


class Shadow:
    """x, y, blur, strength (or how much bigger), colour"""

    def __init__(self, v: str, scale: float) -> None:
        self.on = False
        c = re.search(r"#[0-9a-fA-F]+|rgba?\([^)]*\)|[a-zA-Z]+\s*$", v or "")
        q = qcolor(c[0]) if c else None
        if q is None or not q.alpha():
            return
        n = [float(x) for x in re.findall(r"(?<![#\w.])-?\d*\.?\d+(?=px|\s|$)", re.sub(r"#[0-9a-fA-F]+|rgba?\([^)]*\)", "", v))]
        self.x, self.y, self.blur = ((n + [0, 0, 0])[i] * scale for i in range(3))
        self.more = n[3] if len(n) > 3 else None
        self.color, self.on = q, True


class Painter:
    def __init__(self, pictures: Pictures, words: Callable[[Node], str], font: Callable[[dict[str, str], float], QFont], shrunk: Callable[[Node], float], size: tuple[int, int]) -> None:
        self.pictures, self.words, self.font, self.shrunk, self.size = pictures, words, font, shrunk, size
        self._solid: dict[str, bool] = {}

    def solid(self, address: str) -> bool:
        if address not in self._solid:
            pic = self.pictures(address, 64, 64)
            im = pic.scaled(32, 32).convertToFormat(QImage.Format.Format_RGBA8888) if pic else None
            self._solid[address] = im is not None and min(bytes(im.constBits())[3::4]) == 255
        return self._solid[address]


    def part(self, n: Node, up: tuple[Node, ...] = (), skip: frozenset[Node] = frozenset()) -> tuple[int, int, QImage] | None:
        """The panel with all that is in it: where, and the picture cut to what there is."""
        t, dim = QTransform(), 1.0
        for u in up:
            t = QTransform(*matrix(u)) * t
            dim *= number(u.style.get("opacity", "1"), 1)
        self.skip = skip
        im = blank(*self.size)
        p = QPainter(im)
        p.setRenderHints(HINTS)
        p.setOpacity(dim)
        self.panel(p, n, t)
        p.end()
        a = pixels(im)[..., 3]
        ys, xs = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
        if not len(ys):
            return None
        x, y = int(xs[0]), int(ys[0])
        return x, y, im.copy(x, y, int(xs[-1]) + 1 - x, int(ys[-1]) + 1 - y)

    def _bounds(self, n: Node, t: QTransform) -> QRectF:
        """What a panel can reach, with its children and shadows."""
        s = n.style
        g = 2 + 24 * n.scale if any(s.get(k, "none") != "none" for k in ("img-shadow", "box-shadow", "text-shadow")) else 2
        r = t.mapRect(QRectF(-g, -g, n.w + 2 * g, n.h + 2 * g))
        for k in n.kids:
            if k not in self.skip and number(k.style.get("opacity", "1"), 1) > 0:
                r = r.united(self._bounds(k, QTransform(*matrix(k)) * t))
        return r

    def panel(self, p: QPainter, n: Node, up: QTransform) -> None:
        s = n.style
        dim = number(s.get("opacity", "1"), 1)
        if n in self.skip or dim <= 0 or (n.w < 0.5 or n.h < 0.5) and not n.kids:
            return
        t = QTransform(*matrix(n)) * up
        wash, clip = qcolor(s.get("wash-color", "none")), s.get("clip", "")
        full = re.match(r"radial\([^,]*,[^,]*,\s*-?360(\.0+)?deg", clip)
        light, grey = number(s.get("brightness", "1"), 1), number(s.get("saturation", "1"), 1)
        mask, fade = s.get("opacity-mask", ""), brush(s.get("opacity-brush", ""), n)
        wash = wash if wash and wash.alpha() and wash.name(QColor.NameFormat.HexArgb) != "#ffffffff" else None
        clip = "" if full or clip == "none" else clip
        cut = s.get("overflow", "squish").split()[0] in ("clip", "scroll") or (n.kids and s.get("border-radius", "0px").strip("0px %") and s.get("overflow", "squish").split()[0] == "squish")
        if not (wash or clip or light != 1 or grey != 1 or url(mask) or fade or cut or dim < 1 and (n.kids or s.get("background-image", "none") != "none")):
            old = p.opacity()
            p.setOpacity(old * dim)
            self.content(p, n, t)
            p.setOpacity(old)
            return
        b = self._bounds(n, t).toAlignedRect().intersected(self._sheet(p))
        if b.isEmpty():
            return
        im = blank(b.width(), b.height())
        q = QPainter(im)
        q.setRenderHints(HINTS)
        inside = t * QTransform.fromTranslate(-b.x(), -b.y())
        self.content(q, n, inside)
        q.end()
        if wash or light != 1 or grey != 1:
            a = pixels(im)
            c = a[..., :3].astype(np.float32)
            if wash:
                k = wash.alphaF()
                c *= 1 - k + k * np.array([wash.redF(), wash.greenF(), wash.blueF()], np.float32)
            if grey != 1:
                g = c @ np.array([0.2126, 0.7152, 0.0722], np.float32)
                c = g[..., None] + (c - g[..., None]) * grey
            if light != 1:
                c *= light
            a[..., :3] = np.clip(c, 0, 60)
        if clip or url(mask) or fade or cut:
            for kind in ("cut",) * bool(cut) + ("clip",) * bool(clip) + ("mask",) * bool(url(mask)) + ("fade",) * bool(fade):
                m = blank(b.width(), b.height())
                q = QPainter(m)
                q.setRenderHints(HINTS)
                q.setTransform(inside)
                if kind == "cut":
                    q.fillPath(shape(n), Qt.GlobalColor.white)
                elif kind == "clip":
                    q.fillPath(self._clip(clip, n), Qt.GlobalColor.white)
                elif kind == "fade":
                    q.fillRect(QRectF(0, 0, n.w, n.h), fade)
                elif pic := self.pictures(url(mask), n.w, n.h):
                    q.drawImage(QRectF(0, 0, n.w, n.h), lit(pic.scaled(max(1, round(n.w)), max(1, round(n.h)), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)))
                    strength = number(re.sub(r"url\([^)]*\)", "", mask), 1)
                    q.end()
                    a = pixels(m)
                    if self.solid(url(mask)):
                        a[..., 3] = to_screen(a[..., :3].astype(np.float32).mean(-1))
                    if strength < 1:
                        a[..., 3] = a[..., 3] * strength + (1 - strength)
                    q = QPainter(m)
                q.end()
                q = QPainter(im)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                q.drawImage(0, 0, m)
                q.end()
        p.save()
        p.resetTransform()
        p.setOpacity(p.opacity() * dim)
        p.drawImage(b.topLeft(), im)
        p.restore()

    @staticmethod
    def _sheet(p: QPainter) -> QRect:
        return QRect(0, 0, p.device().width(), p.device().height())

    @staticmethod
    def _clip(v: str, n: Node) -> QPainterPath:
        path = QPainterPath()
        a = [x.strip() for x in v[v.index("(") + 1:v.rindex(")")].split(",")]
        if v.startswith("rect"):
            f = [number(x) / 100 if "%" in x else None for x in a]
            top, right, bottom, left = (n.h if i % 2 == 0 else n.w for i in range(4))
            y0, x1, y1, x0 = (f[i] * whole if f[i] is not None else number(a[i]) * n.scale for i, whole in enumerate((top, right, bottom, left)))
            path.addRect(QRectF(x0, y0, x1 - x0, y1 - y0))
            return path
        c = a[0].split()
        x, y = number(c[0]) / 100 * n.w, number(c[1]) / 100 * n.h
        r = math.hypot(n.w, n.h)
        path.moveTo(x, y)
        path.arcTo(QRectF(x - r, y - r, 2 * r, 2 * r), 90 - number(a[1]), -abs(number(a[2])))
        path.closeSubpath()
        return path

    @staticmethod
    def _line(points: list[QPointF]) -> QPainterPath:
        """Round through all points."""
        path = QPainterPath(points[0])
        for a, b in zip(points[1:], points[2:]):
            path.quadTo(a, (a + b) / 2)
        path.lineTo(points[-1])
        return path


    def content(self, p: QPainter, n: Node, t: QTransform) -> None:
        s = n.style
        p.setTransform(t)
        sh = Shadow(s.get("box-shadow", ""), n.scale)
        body = shape(n)
        if sh.on:
            grow = (sh.more or 0) * n.scale
            path = shape(n, grow).translated(sh.x, sh.y)
            path = path.subtracted(body) if "fill" not in s["box-shadow"] else path
            self._soft(p, t, path, sh.color, sh.blur / 2)
        if b := brush(s.get("background-color", ""), n):
            p.fillPath(body, b)
        if (u := url(s.get("background-image", ""))) and n.w >= 0.5 and n.h >= 0.5:
            self._background(p, n, t, u, body)
        self._border(p, n, body)
        if n.src and n.w >= 0.5 and n.h >= 0.5 and (pic := self.pictures(n.src, n.w, n.h)):
            r = QRectF(0, 0, n.w, n.h)
            if n.scaling not in ("stretch-to-fit", "stretch"):
                k = min(n.w / pic.width(), n.h / pic.height())
                r = QRectF((n.w - pic.width() * k) / 2, (n.h - pic.height() * k) / 2, pic.width() * k, pic.height() * k)
            self._picture(p, n, t, pic, r, body if s.get("border-radius", "0px").strip("0px %") else None)
        if n.type == "Label" and n.text:
            self._words(p, n, t)
        for c, thick, points in n.lines:
            if q := qcolor(c):
                pen = QPen(q, thick * n.w / 100, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                p.strokePath(self._line([QPointF(x * n.w / 100, y * n.h / 100) for x, y in points]), pen)
        for k in sorted(n.kids, key=lambda k: number(k.style.get("z-index", "0"))):
            self.panel(p, k, t)
            p.setTransform(t)

    def _soft(self, p: QPainter, t: QTransform, path: QPainterPath, c: QColor, blur: float, times: float = 1) -> None:
        """A shape with soft edges."""
        if blur < 0.3:
            p.fillPath(path, c)
            return
        g = blur * 3 + 2
        r = t.mapRect(path.boundingRect()).adjusted(-g, -g, g, g).toAlignedRect().intersected(self._sheet(p))
        if r.isEmpty():
            return
        im = blank(r.width(), r.height())
        q = QPainter(im)
        q.setRenderHints(HINTS)
        q.setTransform(t * QTransform.fromTranslate(-r.x(), -r.y()))
        full = QColor(c)
        full.setAlpha(255)
        q.fillPath(path, full)
        q.end()
        self._lay(p, r.topLeft(), blurred(im, blur), c, times)

    def _lay(self, p: QPainter, at: Any, im: QImage, c: QColor, times: float) -> None:
        if times != 1:
            a = pixels(im)
            k = np.minimum(a[..., 3].astype(np.float32) * times, 1)
            for i, v in enumerate((c.redF(), c.greenF(), c.blueF())):
                a[..., i] = k * v
            a[..., 3] = k
        p.save()
        p.resetTransform()
        p.setOpacity(p.opacity() * c.alphaF())
        p.drawImage(at, im)
        p.restore()

    def _picture(self, p: QPainter, n: Node, t: QTransform, pic: QImage, r: QRectF, inside: QPainterPath | None) -> None:
        size = t.mapRect(r).size()
        turned = abs(t.m12()) + abs(t.m21()) > 1e-6
        if not turned and (size.width() < pic.width() * 0.7 or size.height() < pic.height() * 0.7):
            pic = pic.scaled(max(1, round(size.width())), max(1, round(size.height())), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        elif turned and r.width() < pic.width() * 0.7:
            pic = pic.scaled(max(1, round(r.width() * 1.4)), max(1, round(r.height() * 1.4)), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pic = lit(pic)
        sh = Shadow(n.style.get("img-shadow", ""), n.scale)
        if sh.on:
            blur = sh.blur / 2
            g = blur * 3 + 2 + abs(sh.x) + abs(sh.y)
            b = t.mapRect(r).adjusted(-g, -g, g, g).toAlignedRect().intersected(self._sheet(p))
            if not b.isEmpty():
                im = blank(b.width(), b.height())
                q = QPainter(im)
                q.setRenderHints(HINTS)
                q.setTransform(QTransform.fromTranslate(sh.x, sh.y) * t * QTransform.fromTranslate(-b.x(), -b.y()))
                q.drawImage(r, pic)
                q.end()
                q = QPainter(im)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                full = QColor(sh.color)
                full.setAlpha(255)
                q.fillRect(im.rect(), full)
                q.end()
                self._lay(p, b.topLeft(), blurred(im, max(blur, SOFT * n.scale)), sh.color, firm(sh.more))
        p.save()
        if inside is not None:
            p.setClipPath(inside, Qt.ClipOperation.IntersectClip)
        p.setOpacity(p.opacity() * number(n.style.get("background-img-opacity", "1"), 1) if inside is not None else p.opacity())
        p.drawImage(r, pic)
        p.restore()

    def _background(self, p: QPainter, n: Node, t: QTransform, u: str, body: QPainterPath) -> None:
        s = n.style
        v = s.get("background-size", "auto").strip()
        first = self.pictures(u, n.w, n.h)
        if first is None:
            return
        iw, ih = first.width() / first.devicePixelRatio(), first.height() / first.devicePixelRatio()
        if v in ("contain", "cover"):
            k = (min if v == "contain" else max)(n.w / iw, n.h / ih)
            w, h = iw * k, ih * k
        else:
            a = v.split()
            one = lambda x, whole: None if x == "auto" else number(x) / 100 * whole if "%" in x else number(x) * n.scale  # noqa: E731
            w, h = one(a[0], n.w), one(a[1], n.h) if len(a) > 1 else None
            if w is None and h is None:
                w, h = iw * n.scale, ih * n.scale
                if texture := s.get("background-texture-size"):
                    b = texture.split()
                    w, h = number(b[0]) * n.scale, number(b[-1]) * n.scale
            w, h = (h * iw / ih if w is None else w), (w * ih / iw if h is None else h)
        pos = s.get("background-position", "0% 0%").split()
        name = {"left": "0%", "top": "0%", "center": "50%", "middle": "50%", "right": "100%", "bottom": "100%"}
        if len(pos) == 1:
            pos = ["50%", pos[0]] if pos[0] in ("top", "bottom") else [pos[0], "50%"]
        x, y = (number(name.get(q, q)) / 100 * room if "%" in name.get(q, q) else number(q) * n.scale for q, room in zip(pos, (n.w - w, n.h - h)))
        if u.endswith("vsvg"):
            first = self.pictures(u, w, h) or first
        self._picture(p, n, t, first, QRectF(x, y, w, h), body)

    def _border(self, p: QPainter, n: Node, body: QPainterPath) -> None:
        sides = [border(n, k) for k in ("left", "top", "right", "bottom")]
        if not any(w for w, _c in sides):
            return
        w, c = sides[1]
        if len(set(sides)) == 1 and (q := qcolor(c)):
            if q.alpha():
                m = Node(n.type, style=n.style, scale=n.scale, w=n.w, h=n.h)
                p.fillPath(body.subtracted(shape(m, -w)), q)
            return
        for (w, c), r in zip(sides, (lambda w: QRectF(0, 0, w, n.h), lambda w: QRectF(0, 0, n.w, w), lambda w: QRectF(n.w - w, 0, w, n.h), lambda w: QRectF(0, n.h - w, n.w, w))):
            if w and (q := qcolor(c)) and q.alpha():
                p.fillRect(r(w), q)

    def _words(self, p: QPainter, n: Node, t: QTransform) -> None:
        s, c = n.style, qcolor(n.style.get("color", "white"))
        text = self.words(n)
        if not text.strip() or c is None:
            return
        pad = [number(s.get(f"padding-{k}", "0")) * n.scale for k in ("left", "top", "right", "bottom")]
        room = n.w - pad[0] - pad[2]
        path, small, wide, up = lines(text, self.font(s, n.scale), number(s.get("font-size", "18px"), 18) * n.scale)
        how = s.get("text-align", "left")
        x = pad[0] + {"center": (room - wide) / 2, "right": room - wide}.get(how, 0)
        k = min(self.shrunk(n), room / wide if s.get("text-overflow") == "shrink" and wide > room > 0 else 1)
        if k < 1:
            small_, x = QTransform.fromScale(k, k), pad[0] if how == "left" else x + wide * (1 - k) / 2
            path, small, up = small_.map(path), small_.map(small), (up[0] * k, up[1] * k)
        y = pad[1] + up[0] + (max(0.0, (n.h - pad[1] - pad[3] - up[0] - up[1]) / 2) if s.get("line-height") else 0)
        path, small = path.translated(x, y), small.translated(x, y)
        sh = Shadow(s.get("text-shadow", ""), n.scale)
        if sh.on:
            self._soft(p, t, (path + small).translated(sh.x, sh.y), sh.color, max(sh.blur / 2, SOFT * n.scale if sh.more else 0), firm(sh.more))
        p.fillPath(path, c)
        if not small.isEmpty():
            c.setAlphaF(c.alphaF() * 0.4)
            p.fillPath(small, c)


def lines(text: str, f: QFont, size: float) -> tuple[QPainterPath, QPainterPath, float, tuple[float, float]]:
    """The letters as shapes, the small k of thousands on its own, how wide they are, and how far up and down the font goes."""
    f = QFont(f)
    f.setWordSpacing(f.wordSpacing() * 100 / f.pixelSize())
    f.setPixelSize(100)
    f.setKerning(False)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, f.letterSpacing() * 100 / size)
    t = QTransform.fromScale(size / 100, size / 100)
    m = QFontMetricsF(f)
    path, small, k = QPainterPath(), QPainterPath(), thousands(text)
    first = text[:-1] if k else text
    path.setFillRule(Qt.FillRule.WindingFill)
    path.addText(QPointF(0, 0), f, first)
    wide = m.horizontalAdvance(first)
    if k:
        f.setPixelSize(70)
        small.addText(QPointF(wide, 0), f, "k")
        wide += QFontMetricsF(f).horizontalAdvance("k")
    return t.map(path), t.map(small), wide * size / 100, (m.ascent() * size / 100, m.descent() * size / 100)


def thousands(text: str) -> bool:
    return len(text) > 1 and text[-1] == "k" and text[-2].isdigit()
