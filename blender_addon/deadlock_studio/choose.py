# SPDX-License-Identifier: GPL-3.0-or-later
"""Choosing parts of a map on a view from above: what is where, what is chosen and how heavy that is. The studio wrote the folder for it (`areas` in tools/map_parts.py): areas.json, above.png and weigh.npz."""

import ctypes
import json
import os

import blf
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from mathutils.geometry import tessellate_polygon

LEAST = 256.0
BOXES = 32
CELL = 256.0
POINTS = {"full": 512, "small": 128, "none": 0}
KINDS = ("build", "small", "plant", "lamp", "skyline", "sticker")
DARK, PAPER, LINE, GOLD = (0.055, 0.06, 0.08, 0.97), (0.13, 0.14, 0.17, 1), (0.75, 0.77, 0.8, 1), (0.98, 0.75, 0.3, 1)
HELP = "Click an area to choose it, click again to leave it out. Hold the mouse and pull to draw a box, click a box to remove it. Wheel: nearer and further. Middle button: move. Esc: back."
PLAIN = "Hold the mouse and pull to draw a box around what you want, click a box to remove it. Wheel: nearer and further. Middle button: move. Esc: back."


def inside(poly, x, y):
    """Whether a place is inside a closed line. An edge at the left or below belongs to it, so that two neighbours never both have a place."""
    out = False
    for (ax, ay), (bx, by) in zip(poly, [*poly[1:], poly[0]]):
        if ay != by and (ay <= y) != (by <= y) and x >= ax + (y - ay) / (by - ay) * (bx - ax):
            out = not out
    return out


def _size(loops):
    out = 0.0
    for o in loops:
        p = np.array(o, float)
        q = np.roll(p, -1, 0)
        out += abs((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum()) / 2
    return out


def free():
    """MB of memory that are free on this computer, 0 when that can't be found out."""
    if os.name == "nt":
        class All(ctypes.Structure):
            _fields_ = [("len", ctypes.c_uint32), ("load", ctypes.c_uint32), *((k, ctypes.c_uint64) for k in ("total", "free", "tp", "ap", "tv", "av", "ae"))]
        a = All()
        a.len = ctypes.sizeof(a)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(a)):
                return a.free // 1_000_000
        except (AttributeError, OSError):
            pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            vals = {}
            for line in f:
                k, v = line.split(":", 1)
                vals[k] = int(v.strip().split()[0])
            kb = vals.get("MemAvailable") or vals.get("MemFree") or 0
            if kb > 0:
                return kb // 1000
    except (OSError, ValueError, IndexError):
        pass
    try:
        return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_AVPHYS_PAGES")) // 1_000_000
    except (AttributeError, ValueError, OSError):
        return 0


class Sheet:
    """What can be chosen of a map, and what a choice weighs. The same sums as `pick`, `heavy` and `weigh` in tools/map_parts.py."""

    kept = {}

    @classmethod
    def of(cls, folder):
        """Of a folder, None when it is not there."""
        try:
            at = os.path.getmtime(os.path.join(folder, "areas.json"))
            if cls.kept.get(folder, (0,))[0] != at:
                cls.kept[folder] = at, cls(folder)
            return cls.kept[folder][1]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def __init__(self, folder):
        with open(os.path.join(folder, "areas.json"), encoding="utf-8") as f:
            d = json.load(f)
        with np.load(os.path.join(folder, "weigh.npz"), allow_pickle=False) as z:
            self.z = {k: z[k] for k in z.files}
        self.folder, self.name, self.keys = folder, d["name"], [a["key"] for a in d["areas"]]
        self.areas = [a for a in d["areas"] if a["outline"]]
        self.rest = next((a for a in d["areas"] if not a["outline"]), None) if self.areas else None
        self.picture = os.path.join(folder, d["picture"]) if d.get("picture") else ""
        self.low, self.high = d["low"], d["high"]
        z = self.z
        if not self.areas:
            some = z["kind"] != KINDS.index("skyline")
            lo, hi = np.percentile(z["lo"][some][:, :2], 1, 0), np.percentile(z["hi"][some][:, :2], 99, 0)
            mid, half = (lo + hi) / 2, max(float((hi - lo).max()) / 2 * 1.1, 1000)
            self.low, self.high = (mid - half).tolist(), (mid + half).tolist()
        self.sizes = {a["key"]: _size(a["outline"]) for a in self.areas}

    def plan(self, most=6000):
        """[[x0, y0, x1, y1]] of the things, for a map without a picture from above."""
        z = self.z
        some = np.flatnonzero(np.isin(z["kind"], [KINDS.index(k) for k in ("build", "small", "plant")]))
        wide = (z["hi"] - z["lo"])[some, :2]
        big = wide.max(1) < 0.9 * (self.high[0] - self.low[0])
        some = some[big][np.argsort(-wide[big].prod(1))[:most]]
        return np.concatenate([z["lo"][some, :2], z["hi"][some, :2]], 1)

    def pick(self, c):
        """Which things a choice means, [bool]."""
        z = self.z
        out = np.ones(len(z["kind"]), bool)
        if c["areas"] != "all":
            out = (z["areas"] & np.uint32(sum(1 << self.keys.index(k) for k in c["areas"] if k in self.keys))) > 0
            at, size = (z["lo"] + z["hi"])[:, :2] / 2, (z["hi"] - z["lo"])[:, :2].max(1)
            who, q = z["pairs"][:, 0], z["pairs"][:, 1:] * CELL
            for x0, y0, x1, y1 in c["boxes"]:
                out |= (size <= CELL) & (at[:, 0] >= x0) & (at[:, 0] < x1) & (at[:, 1] >= y0) & (at[:, 1] < y1)
                out[who[(q[:, 0] + CELL > x0) & (q[:, 0] < x1) & (q[:, 1] + CELL > y0) & (q[:, 1] < y1)]] = True
        return out & np.isin(z["kind"], [KINDS.index(k) for k in c["kinds"]])

    def weigh(self, c):
        """{"things", "mb": memory with colours and light shown, "seconds": to bring it in}"""
        z, on = self.z, np.flatnonzero(self.pick(c))
        mesh = np.unique(z["mesh"][on])
        tri = int(z["light_tri" if c["detail"] == "light" else "mesh_tri"][mesh].sum())
        many = z["slot"][on + 1] - z["slot"][on]
        start = np.concatenate([[0], np.cumsum(many)])
        mats = len(np.unique(z["slots"][np.repeat(z["slot"][on] - start[:-1], many) + np.arange(start[-1])]))
        k, t = 1e-3, tri * 1e-6
        base = 335 + 34.4 * k * len(on) + 39.1 * k * len(mesh) + 122.5 * t
        return {"things": len(on), "mb": round(base + 2130 + 280 * t + 23 * k * len(mesh) + 640 + 4.6e-6 * mats * POINTS[c["pictures"]] ** 2), "seconds": round(1.5 + 0.17 * k * len(on) + 0.03 * k * len(mesh) + 0.8 * t, 1)}

    def words(self, c):
        """(how heavy a choice is, a warning or "")"""
        if c["areas"] != "all" and not c["areas"] and not c["boxes"]:
            return "Nothing is chosen yet.", ""
        w = self.weigh(c)
        if not w["things"]:
            return "There is nothing of these kinds in what you chose.", ""
        said, have = "{:,} things, about {:.1f} GB of memory.".format(w["things"], w["mb"] / 1000), free()
        if not have or w["mb"] < 0.7 * have:
            return said, ""
        more = "It will probably not fit. Choose fewer areas, light detail or no pictures." if w["mb"] > have else "It may get slow. Close other programs or choose fewer areas."
        return said, "Only {:.1f} GB are free. {}".format(have / 1000, more)


class Chosen:
    """Which areas and boxes are on."""

    def __init__(self, sheet, areas=(), boxes=()):
        self.sheet = sheet
        self.on = {k for k in (sheet.keys if areas == "all" else areas) if k in sheet.keys}
        self.boxes = [tuple(b) for b in boxes]

    def at(self, x, y):
        """The key of the area there, or None. The smallest counts where two lie over each other."""
        got = [(self.sheet.sizes[a["key"]], a["key"]) for a in self.sheet.areas if any(inside(o, x, y) for o in a["outline"])]
        return min(got)[1] if got else None

    def click(self, x, y):
        """Switches the area there on or off and returns its key. A box of the user's lies on top and goes away with a click."""
        for b in reversed(self.boxes):
            if b[0] <= x < b[2] and b[1] <= y < b[3]:
                self.boxes.remove(b)
                return "box"
        key = self.at(x, y)
        if key:
            self.on ^= {key}
        return key

    def box(self, x0, y0, x1, y1):
        """A box between two corners, in any order. False when it is too small or there are too many."""
        lo, hi = self.sheet.low, self.sheet.high
        b = [min(max(v, lo[i % 2]), hi[i % 2]) for i, v in enumerate((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))]
        if min(b[2] - b[0], b[3] - b[1]) < LEAST or len(self.boxes) >= BOXES:
            return False
        self.boxes.append(tuple(b))
        return True

    def all(self, on):
        self.on, self.boxes = set(self.sheet.keys) if on else set(), []

    def said(self):
        """(areas, boxes) as the studio wants them."""
        if self.on >= set(self.sheet.keys):
            return "all", []
        return [k for k in self.sheet.keys if k in self.on], [list(b) for b in self.boxes]


class View:
    """Where the view from above lies in the window: moved with the middle button, nearer and further with the wheel."""

    def __init__(self, sheet, width, height, margin=24, below=96, insets=(0, 0, 0, 0)):
        self.width, self.height = width, height
        left, right, top, _bottom = insets
        avail_w = max(8.0, width - left - right - 2 * margin)
        avail_h = max(8.0, height - top - margin - below)
        wide = max(sheet.high[0] - sheet.low[0], sheet.high[1] - sheet.low[1])
        self.scale = self.whole = min(avail_w, avail_h) / wide
        mid = [(a + b) / 2 for a, b in zip(sheet.low, sheet.high)]
        self.x, self.y = left + margin + avail_w / 2 - mid[0] * self.scale, below + avail_h / 2 - mid[1] * self.scale

    def pixel(self, x, y):
        return self.x + x * self.scale, self.y + y * self.scale

    def place(self, px, py):
        return (px - self.x) / self.scale, (py - self.y) / self.scale

    def zoom(self, px, py, times):
        """What is under the mouse stays there."""
        x, y = self.place(px, py)
        self.scale = max(self.whole * 0.5, min(self.whole * 20, self.scale * times))
        self.x, self.y = px - x * self.scale, py - y * self.scale

    def move(self, dx, dy):
        self.x, self.y = self.x + dx, self.y + dy


class Chooser:
    def __init__(self, sheet, width, height, choice, size=1.0, insets=(0, 0, 0, 0)):
        """`choice`: what is chosen now, with the kinds, pictures and detail. `size`: how large Blender's own texts are."""
        self.sheet, self.choice, self.size, self.insets = sheet, choice, size, tuple(insets)
        self.chosen = Chosen(sheet, choice["areas"], choice["boxes"])
        self.resize(width, height, self.insets)
        self.over = self.press = self.now = self.hold = None
        self.picture = None
        self.fills = {a["key"]: [(o, tessellate_polygon([[(*p, 0) for p in o]])) for o in a["outline"]] for a in sheet.areas}
        self.plan = None if sheet.picture else sheet.plan()
        self.weigh()

    def resize(self, width, height, insets=None):
        if insets is not None:
            self.insets = tuple(insets)
        s = self.size
        left, right, top, bottom = self.insets
        avail_w = max(120 * s, width - left - right - 32 * s)
        if not hasattr(self, "view"):
            self.view = View(self.sheet, width, height, insets=self.insets)
        else:
            self.view.width, self.view.height = width, height
        btns = self.buttons()
        btn_top = max((b[3] + b[5] for b in btns), default=bottom + 40 * s)
        rows = len(self._wrap(HELP if self.sheet.areas else PLAIN, avail_w, 13)) + 2
        below = min(max(bottom + 48 * s, btn_top + (12 + 17 * rows) * s), max(bottom + 48 * s, height - top - 64 * s))
        self.view = View(self.sheet, width, height, below=round(below), insets=self.insets)

    def weigh(self):
        areas, boxes = self.chosen.said()
        self.said = self.sheet.words({**self.choice, "areas": areas, "boxes": boxes})


    def buttons(self):
        """[(key, text, x, y, width, height)]"""
        s = self.size
        left, right, _top, bottom = self.insets
        pad = 16 * s
        max_x = max(left + pad + 80 * s, self.view.width - right - pad)
        blf.size(0, 15 * s)
        items = (("all", "Full map"), ("none", "Nothing"), *(((("rest", self.sheet.rest["name"])),) if self.sheet.rest else ()), ("load", "Open"), ("cancel", "Cancel"))
        rows, cur, x = [], [], left + pad
        for key, text in items:
            w = min(blf.dimensions(0, text)[0] + 24 * s, max_x - (left + pad))
            if cur and x + w > max_x:
                rows.append(cur)
                cur, x = [], left + pad
            cur.append((key, text, x, w))
            x += w + 8 * s
        if cur:
            rows.append(cur)
        h, gap, out = 28 * s, 6 * s, []
        for r_idx, row_items in enumerate(rows):
            y = bottom + 12 * s + (len(rows) - 1 - r_idx) * (h + gap)
            for key, text, bx, bw in row_items:
                out.append((key, text, bx, y, bw, h))
        return out

    def event(self, kind, value, x, y):
        """"go on", "pass" (not ours), "load" or "cancel"."""
        if kind == "ESC" and value == "PRESS":
            if self.press:
                self.press = None
                return "go on"
            return "cancel"
        if kind in ("RET", "NUMPAD_ENTER") and value == "PRESS":
            return self._do("load")
        if kind == "MOUSEMOVE":
            if self.hold:
                self.view.move(x - self.hold[0], y - self.hold[1])
                self.hold = (x, y)
            self.now = (x, y)
            self.over = None if self._button(x, y) else self.chosen.at(*self.view.place(x, y))
            return "go on"
        if kind == "MIDDLEMOUSE":
            self.hold = (x, y) if value == "PRESS" else None
            return "go on"
        if kind in ("WHEELUPMOUSE", "WHEELDOWNMOUSE"):
            self.view.zoom(x, y, 1.2 if kind == "WHEELUPMOUSE" else 1 / 1.2)
            return "go on"
        if kind == "LEFTMOUSE" and value == "PRESS":
            key = self._button(x, y)
            if key:
                return self._do(key)
            self.press = self.now = (x, y)
            return "go on"
        if kind == "LEFTMOUSE" and value == "RELEASE":
            if self.press:
                (px, py), self.press = self.press, None
                if self._pulled(px, py, x, y):
                    self.chosen.box(*self.view.place(px, py), *self.view.place(x, y))
                else:
                    self.chosen.click(*self.view.place(x, y))
                self.weigh()
            return "go on"
        return "go on" if kind in ("LEFTMOUSE", "RIGHTMOUSE") else "pass"

    @staticmethod
    def _pulled(ax, ay, bx, by):
        return abs(ax - bx) > 6 or abs(ay - by) > 6

    def _button(self, x, y):
        return next((b[0] for b in self.buttons() if b[2] <= x <= b[2] + b[4] and b[3] <= y <= b[3] + b[5]), None)

    def _do(self, key):
        if key == "cancel":
            return key
        if key == "load":
            areas, boxes = self.chosen.said()
            return "load" if areas or boxes else "go on"
        if key == "rest":
            self.chosen.on ^= {self.sheet.rest["key"]}
        else:
            self.chosen.all(key == "all")
        self.weigh()
        return "go on"


    def _shape(self, how, points, color, width=1.0, indices=None):
        line = how in ("LINES", "LINE_STRIP")
        sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR" if line else "UNIFORM_COLOR")
        sh.bind()
        sh.uniform_float("color", color)
        if line:
            sh.uniform_float("viewportSize", (self.view.width, self.view.height))
            sh.uniform_float("lineWidth", width)
        batch_for_shader(sh, how, {"pos": [(*p, 0) for p in points]}, indices=indices).draw(sh)

    def _rect(self, x0, y0, x1, y1, color, line=None, width=1.0):
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        self._shape("TRIS", c, color, indices=[(0, 1, 2), (0, 2, 3)])
        if line:
            self._shape("LINE_STRIP", [*c, c[0]], line, width)

    def _text(self, text, x, y, size, color=(1, 1, 1, 1), middle=False):
        blf.size(0, size * self.size)
        blf.enable(0, blf.SHADOW)
        blf.shadow(0, 5, 0, 0, 0, 1)
        blf.color(0, *color)
        blf.position(0, x - blf.dimensions(0, text)[0] / 2 if middle else x, y, 0)
        blf.draw(0, text)
        blf.disable(0, blf.SHADOW)

    def _wrap(self, text, width, size):
        """Lines that fit; a long word keeps a line of its own and is never cut."""
        blf.size(0, size * self.size)
        out = [""]
        for w in text.split():
            t = "{} {}".format(out[-1], w).strip()
            if out[-1] and blf.dimensions(0, t)[0] > width:
                out.append(w)
            else:
                out[-1] = t
        return out

    def _ground(self):
        v, s = self.view, self.sheet
        if self.plan is not None:
            p = self.plan * v.scale + np.array([v.x, v.y, v.x, v.y])
            corners = p[:, [0, 1, 2, 1, 2, 3, 0, 3]].reshape(-1, 2)
            n = np.arange(len(p))[:, None] * 4
            large = (self.plan[:, 2:] - self.plan[:, :2]).max(1) > CELL
            for some, color in ((large, (0.6, 0.65, 0.75, 0.03)), (~large, (0.6, 0.65, 0.75, 0.30))):
                if some.any():
                    self._shape("TRIS", corners.tolist(), color, indices=np.concatenate([n[some] + [0, 1, 2], n[some] + [0, 2, 3]]).tolist())
            self._shape("LINES", p[:, [0, 1, 2, 1, 2, 1, 2, 3, 2, 3, 0, 3, 0, 3, 0, 1]].reshape(-1, 2).tolist(), (0.6, 0.65, 0.75, 0.22))
            return
        (x0, y0), (x1, y1) = v.pixel(*s.low), v.pixel(*s.high)
        if self.picture is None:
            im = bpy.data.images.load(s.picture)
            im.colorspace_settings.name = "Non-Color"
            self.picture = gpu.texture.from_image(im)
            bpy.data.images.remove(im)
        sh = gpu.shader.from_builtin("IMAGE")
        sh.bind()
        sh.uniform_sampler("image", self.picture)
        batch_for_shader(sh, "TRI_FAN", {"pos": [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], "texCoord": [(0, 0), (1, 0), (1, 1), (0, 1)]}).draw(sh)

    def draw(self):
        v, a, u = self.view, self.chosen, self.size
        left, right, top, bottom = self.insets
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("NONE")
        self._rect(left, bottom, v.width - right, max(bottom, v.height - top), DARK)
        self._ground()
        for area in self.sheet.areas:
            on, over = area["key"] in a.on, area["key"] == self.over
            c = [x / 255 for x in area.get("color") or (190, 190, 200)]
            for o, tri in self.fills[area["key"]]:
                p = [v.pixel(*q) for q in o]
                self._shape("TRIS", p, (*c, 0.5 if on else 0.28 if over else 0.08), indices=tri)
                self._shape("LINE_STRIP", [*p, p[0]], GOLD if on else (*c, 1 if over else 0.7), 3.5 if on else 2.5 if over else 1.2)
        for b in a.boxes:
            self._rect(*v.pixel(*b[:2]), *v.pixel(*b[2:]), (*GOLD[:3], 0.25), GOLD, 2.5)
        if self.press and self.now and self._pulled(*self.press, *self.now):
            self._rect(*self.press, *self.now, (*GOLD[:3], 0.15), GOLD, 1.5)
        labels = self.labels()
        for key, rows, x, y, size in labels:
            for i, t in enumerate(rows):
                self._text(t, x, y + (len(rows) / 2 - i - 0.7) * size * 1.3 * u, size, GOLD if key in a.on else (1, 1, 1, 1), True)
        self._bar(len(labels) < len(self.sheet.areas))
        gpu.state.blend_set("NONE")

    def labels(self):
        """[(area, its name in rows, x, y, letter size)]: names never run over each other. Where there is no room for one, it is read in the bar below."""
        v, u = self.view, self.size
        for size in (13, 11.5, 10):
            out, taken = [], []
            for area in self.sheet.areas:
                x, y = v.pixel(*area["label"])
                rows = self._wrap(area["name"], 3300 * v.scale, size)
                w, h = max(blf.dimensions(0, t)[0] for t in rows) / 2 + 3 * u, len(rows) * size * 0.65 * u
                r = (x - w, y - h, x + w, y + h)
                if all(r[0] >= q[2] or r[2] <= q[0] or r[1] >= q[3] or r[3] <= q[1] for q in taken):
                    taken.append(r)
                    out.append((area["key"], rows, x, y, size))
            if len(out) == len(self.sheet.areas):
                break
        return out

    def _bar(self, unread=False):
        """What can be pressed, and what the choice weighs. unread: not every name had room on the map."""
        v, a, u = self.view, self.chosen, self.size
        left, right, top, bottom = self.insets
        pad = 16 * u
        avail_w = max(120 * u, v.width - left - right - 2 * pad)
        btns = self.buttons()
        btn_top = max((b[3] + b[5] for b in btns), default=bottom + 40 * u)
        help_ = self._wrap(HELP if self.sheet.areas else PLAIN, avail_w, 13)
        said = [*((t, LINE) for t in help_), *((t, (1, 1, 1, 1)) for t in self._wrap(self.said[0], avail_w, 13)), *((t, GOLD) for t in (self._wrap(self.said[1], avail_w, 13) if self.said[1] else ()))]
        if unread:
            name = next((x["name"] for x in self.sheet.areas if x["key"] == self.over), None)
            said.insert(len(help_), ("Under the mouse: {}".format(name) if name else "Point at an area to read its name.", LINE))
        max_bar_top = max(btn_top + 8 * u, v.height - top)
        max_lines = max(0, int((max_bar_top - btn_top - 16 * u) // (17 * u)))
        if len(said) > max_lines:
            status_n = len(said) - len(help_)
            keep_help = max(0, max_lines - status_n)
            said = [*said[:keep_help], *said[len(help_):]][-max_lines:] if max_lines else []
        bar_top = min(max_bar_top, btn_top + (14 + 17 * len(said)) * u)
        self._rect(left, bottom, v.width - right, bar_top, PAPER)
        for i, (t, c) in enumerate(said):
            self._text(t, left + pad, btn_top + (10 + 17 * (len(said) - 1 - i)) * u, 13, c)
        for key, t, x, y, w, h in btns:
            on = key == "load" and (a.on or a.boxes) or key == "rest" and self.sheet.rest["key"] in a.on
            self._rect(x, y, x + w, y + h, (*GOLD[:3], 0.9) if on else (0.24, 0.26, 0.31, 1), LINE, 1)
            self._text(t, x + 12 * u, y + 8 * u, 15, (0.05, 0.05, 0.05, 1) if on else (1, 1, 1, 1))
