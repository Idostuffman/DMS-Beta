"""Reads the game's own screens: layouts, style sheets, and where everything ends up."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable

INHERITED = ("color", "font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-transform", "text-align", "text-shadow", "line-height", "white-space", "text-overflow")
NAMED = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "green": "#008000", "blue": "#0000ff", "yellow": "#ffff00", "orange": "#ffa500", "gray": "#808080", "grey": "#808080",
         "lightgreen": "#90ee90", "lightblue": "#add8e6", "transparent": "#00000000", "pink": "#ffc0cb", "purple": "#800080", "cyan": "#00ffff", "magenta": "#ff00ff", "darkred": "#8b0000", "gold": "#ffd700", "silver": "#c0c0c0"}


@dataclass(eq=False)
class Node:
    """One panel."""
    type: str
    id: str = ""
    classes: frozenset[str] = frozenset()
    layout: str = ""
    text: str = ""
    src: str = ""
    inline: dict[str, str] = field(default_factory=dict)
    kids: list["Node"] = field(default_factory=list)
    up: "Node | None" = None
    scaling: str = ""
    style: dict[str, str] = field(default_factory=dict)
    scale: float = 1.0
    outer: float = 1.0
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    tag: int = 0
    lines: Any = ()

    def walk(self) -> Any:
        yield self
        for k in self.kids:
            yield from k.walk()


_PART = re.compile(r"^(\*|[A-Za-z_][\w-]*)?((?:[#.:][\w-]+(?:\([^)]*\))?)*)$")


@lru_cache(maxsize=4096)
def _selector(text: str) -> tuple[Any, tuple[int, int, int]] | None:
    parts, weight, direct = [], [0, 0, 0], False
    for word in re.sub(r"\s*>\s*", " > ", text.strip()).split():
        if word == ">":
            direct = True
            continue
        m = _PART.match(word)
        if not m:
            return None
        ids, classes, without = "", set(), set()
        for kind, name, arg in re.findall(r"([#.:])([\w-]+)(?:\(([^)]*)\))?", m[2]):
            if kind == "#":
                ids = name
            elif kind == ".":
                classes.add(name)
            elif name == "not" and re.fullmatch(r"\s*\.[\w-]+\s*", arg):
                without.add(arg.strip()[1:])
            elif name == "not" and arg.strip().startswith(":"):
                pass
            else:
                return None
        kind = m[1] if m[1] and m[1] != "*" else ""
        parts.append((direct, kind, ids, frozenset(classes), frozenset(without)))
        weight[0] += bool(ids)
        weight[1] += len(classes) + len(without)
        weight[2] += bool(kind)
        direct = False
    return (tuple(parts), tuple(weight)) if parts else None


@lru_cache(maxsize=256)
def parse(text: str) -> tuple[dict[str, str], list[tuple[Any, tuple[int, int, int], dict[str, str]]]]:
    """(defined names, rules in their order: selector, weight, values)"""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    names = {k: v.strip() for k, v in re.findall(r"@define\s+([\w-]+)\s*:\s*([^;]+);", text)}
    text = re.sub(r"@define[^;]*;|@import[^;]*;", "", text)
    text = re.sub(r"@keyframes[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", text)
    rules = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
        values = {}
        for line in re.split(r";\s*(?:\n|$)", body):
            k, colon, v = line.partition(":")
            if colon and v.strip():
                values.update(_long(k.strip(), v.strip().rstrip(";")))
        for one in sel.split(","):
            if values and (s := _selector(" ".join(one.split()))):
                rules.append((s[0], s[1], values))
    return names, rules


def _long(k: str, v: str) -> dict[str, str]:
    """Short forms written out."""
    if k in ("margin", "padding"):
        p = v.split()
        if any("(" in x for x in p) or not p:
            return {}
        t, r, b, le = (p * 4)[:4] if len(p) == 1 else (p[0], p[1], p[0], p[1]) if len(p) == 2 else (p[0], p[1], p[2], p[1]) if len(p) == 3 else p[:4]
        return {f"{k}-top": t, f"{k}-right": r, f"{k}-bottom": b, f"{k}-left": le}
    if k == "align":
        p = v.split()
        return {"horizontal-align": p[0], "vertical-align": p[-1]}
    if k == "border":
        return {f"border-{s}": v for s in ("top", "right", "bottom", "left")}
    if k in ("border-color", "border-width", "border-style"):
        return {f"border-{s}-{k[7:]}": v for s in ("top", "right", "bottom", "left")}
    return {k: v}


class Styles:
    """Finds the values of each panel. `sheet(name)` gives a style sheet's text, `includes(layout)` the sheets a layout uses."""

    def __init__(self, sheet: Callable[[str], str], includes: Callable[[str], tuple[str, ...]]) -> None:
        self.sheet, self.includes = sheet, includes
        self._sets: dict[tuple[str, ...], tuple[dict[str, str], dict[str, list[Any]]]] = {}

    def _set(self, sheets: tuple[str, ...]) -> tuple[dict[str, str], dict[str, list[Any]]]:
        if sheets not in self._sets:
            names: dict[str, str] = {}
            table: dict[str, list[Any]] = {}
            for a, name in enumerate(sheets):
                d, rules = parse(self.sheet(name))
                names.update(d)
                for b, (parts, weight, values) in enumerate(rules):
                    _d, kind, ids, classes, _w = parts[-1]
                    key = "#" + ids if ids else "." + min(classes) if classes else kind or "*"
                    table.setdefault(key, []).append(((weight, a, b), parts, values))
            self._sets[sheets] = (names, table)
        return self._sets[sheets]

    def apply(self, root: Node, outside: tuple[Node, ...] = ()) -> None:
        """Fills `style` of every panel. Panels that are not shown are left out."""
        def one(n: Node, p: Any) -> bool:
            _d, kind, ids, classes, without = p
            return (not kind or kind == n.type) and (not ids or ids == n.id) and classes <= n.classes and not (without & n.classes)

        def fits(n: Node, parts: Any, k: int) -> bool:
            if not one(n, parts[k]):
                return False
            if k == 0:
                return True
            q = n.up
            while q is not None:
                if fits(q, parts, k - 1):
                    return True
                if parts[k][0]:
                    return False
                q = q.up
            return False

        def go(n: Node, sheets: tuple[str, ...], base: dict[str, str]) -> None:
            mine = self.includes(n.layout) if n.layout else sheets
            use = (*[s for s in sheets if s not in mine], *mine) if n.up is None or n.layout != n.up.layout else mine
            names, table = self._set(use)
            hits = [(order, values) for key in ("#" + n.id if n.id else "", *("." + c for c in n.classes), n.type, "*") if key for order, parts, values in table.get(key, ()) if fits(n, parts, len(parts) - 1)]
            own: dict[str, str] = {}
            for _o, values in sorted(hits, key=lambda t: t[0]):
                own.update(values)
            own = {k: value(v, names) for k, v in own.items()}
            own.update(n.inline)
            n.style = {**base, **own}
            if n.style.get("visibility") == "collapse":
                n.kids = []
                return
            down = {k: v for k, v in n.style.items() if k in INHERITED}
            for k in n.kids:
                go(k, mine, down)
            n.kids = [k for k in n.kids if k.style.get("visibility") != "collapse"]

        go(root, (), {})


_NAME = re.compile(r"(?<![\w-])([A-Za-z_]\w*)(&[0-9a-fA-F]{2})?(?![\w(-])")


def value(v: str, names: dict[str, str], seen: frozenset[str] = frozenset()) -> str:
    """With the defined names filled in; `name&80` is that colour, half see-through."""
    def put(m: re.Match[str]) -> str:
        new = names.get(m[1]) if m[1] not in seen else None
        if new is None:
            return NAMED.get(m[1].lower(), "#ffffff")[:7] + m[2][1:] if m[2] else m[0]
        new = value(new, names, seen | {m[1]})
        return new[:7] + m[2][1:] if m[2] and new.startswith("#") else new

    if '"' in v:
        return re.sub(r'"[^"]*"|[^"]+', lambda m: m[0] if m[0][0] == '"' else _NAME.sub(put, m[0]), v)
    return re.sub(r"(#[0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?&([0-9a-fA-F]{2})", r"\1\2", _NAME.sub(put, v))


def color(v: str) -> tuple[int, int, int, int] | None:
    v = NAMED.get(v.strip().lower(), v.strip())
    if m := re.fullmatch(r"#([0-9a-fA-F]{3,8})", v):
        h = m[1]
        h = "".join(c * 2 for c in h) if len(h) in (3, 4) else h
        return (int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) if len(h) == 8 else 255) if len(h) in (6, 8) else None
    if m := re.fullmatch(r"rgba?\(([^)]*)\)", v):
        p = [float(x) for x in m[1].split(",")]
        return (*(int(min(255, max(0, x))) for x in p[:3]), round(255 * min(1.0, p[3])) if len(p) > 3 else 255)
    return None


def number(v: str, std: float = 0.0) -> float:
    m = re.match(r"\s*(-?\d*\.?\d+)", v or "")
    return float(m[1]) if m else std


Measure = Callable[[Node, float], tuple[float, float]]


def _whole(v: float) -> float:
    return math.floor(v + 0.5)


def _len(v: str | None, scale: float, whole: float | None) -> float | None:
    """Points of the picture; None when it depends on what is inside."""
    if not v or v == "fit-children":
        return None
    if m := re.match(r"\s*(-?\d*\.?\d+)\s*(px|%)?", v):
        n = float(m[1])
        return (n / 100 * whole if whole is not None else None) if m[2] == "%" else n * scale
    return None


def _edge(n: Node, kind: str, scale: float, whole: tuple[float, float] = (0, 0)) -> tuple[float, float, float, float]:
    """left, top, right, bottom"""
    return tuple(_whole(_len(n.style.get(f"{kind}-{s}", "0px"), scale, whole[i % 2]) or 0.0) for i, s in enumerate(("left", "top", "right", "bottom")))  # type: ignore[return-value]


def border(n: Node, side: str) -> tuple[float, str]:
    v = n.style.get(f"border-{side}", "")
    w = n.style.get(f"border-{side}-width") or v
    c = n.style.get(f"border-{side}-color") or re.sub(r"^\s*[\d.]+px\s*|\b(solid|none)\b", "", v).strip()
    return (number(w) * n.scale if c and "none" not in v.split() else 0.0), c


def flow(n: Node) -> str:
    f = n.style.get("flow-children", "none").strip()
    return f if f in ("right", "left", "down", "up", "right-wrap", "down-wrap") else "none"


def _noclip(n: Node, axis: int) -> bool:
    p = n.style.get("overflow", "squish").split()
    return p[min(axis, len(p) - 1)] != "squish"


def place(root: Node, width: float, height: float, scale: float, measure: Measure) -> None:
    """Works out size and place of every panel, in points of the picture."""
    def scales(n: Node, s: float) -> None:
        n.outer = s
        n.scale = s * (number(n.style["ui-scale"], 100) / 100 if n.style.get("ui-scale") else 1)
        for k in n.kids:
            scales(k, n.scale)

    def inner(n: Node) -> tuple[float, float, float, float]:
        p = _edge(n, "padding", n.scale)
        b = [border(n, s)[0] for s in ("left", "top", "right", "bottom")]
        return tuple(p[i] + b[i] for i in range(4))  # type: ignore[return-value]

    def size(n: Node, room: tuple[float, float], whole: tuple[float | None, float | None], squish: tuple[bool, bool] = (True, True), fill: tuple[float | None, float | None] = (None, None)) -> tuple[float, float]:
        """room: what is left for it without its margins; whole: what percentages mean"""
        st, s, out = n.style, n.scale, [None, None]
        for a, key in enumerate(("width", "height")):
            v = st.get(key)
            if fill[a] is not None:
                out[a] = fill[a]
            elif v and "fill-parent-flow" in v:
                out[a] = room[a] if whole[a] is not None else None
            elif v and "-percentage" not in v:
                out[a] = _len(v, s, whole[a])
                if out[a] is not None and "%" in v and squish[a]:
                    out[a] = min(out[a], room[a])
        limit = [min(room[a] if squish[a] else 1e9, _len(st.get(f"max-{k}"), s, whole[a]) or 1e9) for a, k in enumerate(("width", "height"))]
        if None in out:
            e = inner(n)
            give = tuple(max(0.0, (out[a] if out[a] is not None else limit[a]) - e[a] - e[a + 2]) for a in (0, 1))
            fits = content(n, give, (None if out[0] is None else give[0], None if out[1] is None else give[1]))
            for a in (0, 1):
                if out[a] is None:
                    out[a] = fits[a] + e[a] + e[a + 2]
        for a, (key, other) in enumerate((("width", 1), ("height", 0))):
            if "-percentage" in st.get(key, ""):
                out[a] = out[other] * number(re.search(r"\(\s*([\d.]+)", st[key])[1]) / 100
        for a, key in enumerate(("width", "height")):
            if (m := _len(st.get(f"max-{key}"), s, whole[a])) is not None:
                out[a] = min(out[a], m)
            if (m := _len(st.get(f"min-{key}"), s, whole[a])) is not None:
                out[a] = max(out[a], m)
            if squish[a]:
                out[a] = min(out[a], max(0.0, room[a]))
        return _whole(max(0.0, out[0])), _whole(max(0.0, out[1]))

    def content(n: Node, room: tuple[float, float], whole: tuple[float | None, float | None]) -> tuple[float, float]:
        own = measure(n, room[0])
        f, along = flow(n), 0 if flow(n) in ("right", "left", "right-wrap") else 1
        got, line, left = [own[0], own[1]], [0.0, 0.0], list(room)
        for k in n.kids:
            m = _edge(k, "margin", k.outer)
            free = f == "none" or k.style.get("ignore-parent-flow") == "true"
            r = (room if free else left)
            w = size(k, (max(0.0, r[0] - m[0] - m[2]), max(0.0, r[1] - m[1] - m[3])), whole, (not _noclip(n, 0), not _noclip(n, 1)))
            box = [w[0] + m[0] + m[2], w[1] + m[1] + m[3]]
            if free:
                for a in (0, 1):
                    got[a] = max(got[a], box[a] + max(0.0, _pos(k, whole)[a]))
            else:
                line[along] += box[along]
                line[1 - along] = max(line[1 - along], box[1 - along])
                left[along] = max(0.0, left[along] - box[along])
        return max(got[0], line[0]), max(got[1], line[1])

    def _pos(n: Node, whole: tuple[float | None, float | None]) -> tuple[float, float]:
        p = n.style.get("position", "").split()
        x, y = (p[0], p[1]) if len(p) >= 2 else (n.style.get("x"), n.style.get("y"))
        return _len(x, n.outer, whole[0]) or 0.0, _len(y, n.outer, whole[1]) or 0.0

    def settle(n: Node) -> None:
        e = inner(n)
        room = (max(0.0, n.w - e[0] - e[2]), max(0.0, n.h - e[1] - e[3]))
        f, squish = flow(n), (not _noclip(n, 0), not _noclip(n, 1))
        along = 0 if f in ("right", "left", "right-wrap") else 1
        line = [k for k in n.kids if f != "none" and k.style.get("ignore-parent-flow") != "true"]
        margins = {k: _edge(k, "margin", k.outer) for k in n.kids}
        share: dict[Node, float] = {}
        if line:
            asks = [k for k in line if "fill-parent-flow" in k.style.get(("width", "height")[along], "")]
            rest = room[along]
            for k in line:
                m = margins[k]
                rest -= m[along] + m[along + 2]
                if k not in asks and asks:
                    rest -= size(k, (max(0.0, room[0] - m[0] - m[2]), max(0.0, room[1] - m[1] - m[3])), room, squish)[along]
            total = sum(number(re.search(r"\(\s*([\d.]+)", k.style[("width", "height")[along]])[1], 1) for k in asks) or 1
            share = {k: max(0.0, rest) * number(re.search(r"\(\s*([\d.]+)", k.style[("width", "height")[along]])[1], 1) / total for k in asks}
        at, high = [0.0, 0.0], 0.0
        for k in n.kids:
            m = margins[k]
            free = k not in line
            r = [room[0] - m[0] - m[2], room[1] - m[1] - m[3]]
            if not free:
                r[along] -= at[along]
            k.w, k.h = size(k, (max(0.0, r[0]), max(0.0, r[1])), (n.w, n.h) if free and f != "none" else room, squish, tuple(share.get(k) if a == along else None for a in (0, 1)))  # type: ignore[arg-type]
            if not free and f in ("right-wrap", "down-wrap") and at[along] and at[along] + (k.w, k.h)[along] + m[along] + m[along + 2] > room[along] + 0.5:
                at[along], at[1 - along], high = 0.0, at[1 - along] + high, 0.0
            spot = [e[0] + m[0], e[1] + m[1]]
            for a, key in enumerate(("horizontal-align", "vertical-align")):
                over = room[a] - m[a] - m[a + 2] - (k.w, k.h)[a]
                if free or a != along:
                    how = k.style.get(key, "left")
                    if not free:
                        spot[a] += at[a]
                    spot[a] += (over / 2 if "nopixelsnap" in how else _whole(over / 2)) if how.startswith(("center", "middle")) else over if how in ("right", "bottom") else 0
                elif f in ("left", "up"):
                    spot[a] += over - at[a]
                else:
                    spot[a] += at[a]
            if not free:
                box = ((k.w + m[0] + m[2]), (k.h + m[1] + m[3]))
                at[along] += box[along]
                high = max(high, box[1 - along])
            dx, dy = _pos(k, room)
            k.x, k.y = spot[0] + _whole(dx), spot[1] + _whole(dy)
            settle(k)

    scales(root, scale)
    root.w, root.h = width, height
    settle(root)


def matrix(n: Node) -> tuple[float, float, float, float, float, float]:
    """(a, b, c, d, e, f) that puts the panel into its parent: x' = a x + c y + e, y' = b x + d y + f. Turning away from the viewer is shown as narrowing."""
    def mul(p: Any, q: Any) -> Any:
        return (p[0] * q[0] + p[2] * q[1], p[1] * q[0] + p[3] * q[1], p[0] * q[2] + p[2] * q[3], p[1] * q[2] + p[3] * q[3], p[0] * q[4] + p[2] * q[5] + p[4], p[1] * q[4] + p[3] * q[5] + p[5])

    def deg(v: str) -> float:
        return math.radians(number(v))

    m: Any = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for name, args in re.findall(r"(\w+)\(([^)]*)\)", n.style.get("transform", "")):
        a = [x for x in re.split(r"[,\s]+", args.strip()) if x]
        lx = lambda v: _len(v, n.scale, n.w) or 0.0  # noqa: E731
        ly = lambda v: _len(v, n.scale, n.h) or 0.0  # noqa: E731
        if name in ("translate3d", "translate"):
            t = (1, 0, 0, 1, lx(a[0]), ly(a[1]) if len(a) > 1 else 0.0)
        elif name == "translateX":
            t = (1, 0, 0, 1, lx(a[0]), 0.0)
        elif name == "translateY":
            t = (1, 0, 0, 1, 0.0, ly(a[0]))
        elif name in ("rotateZ", "rotate", "rotate3d"):
            z = deg(a[-1]) if name != "rotate3d" else deg(a[1])
            t = (math.cos(z), math.sin(z), -math.sin(z), math.cos(z), 0.0, 0.0)
            if name == "rotate3d":
                t = mul(t, (math.cos(deg(a[2])), 0, 0, math.cos(deg(a[0])), 0.0, 0.0))
        elif name == "rotateX":
            t = (1, 0, 0, math.cos(deg(a[0])), 0.0, 0.0)
        elif name == "rotateY":
            t = (math.cos(deg(a[0])), 0, 0, 1, 0.0, 0.0)
        elif name in ("scale3d", "scale"):
            t = (number(a[0], 1), 0, 0, number(a[1], 1) if len(a) > 1 else number(a[0], 1), 0.0, 0.0)
        elif name == "scaleX":
            t = (number(a[0], 1), 0, 0, 1, 0.0, 0.0)
        elif name == "scaleY":
            t = (1, 0, 0, number(a[0], 1), 0.0, 0.0)
        elif name == "skew":
            t = (1, 0, math.tan(deg(a[0])), 1, 0.0, 0.0)
        else:
            continue
        m = mul(m, t)
    if v := n.style.get("pre-transform-rotate2d"):
        z = deg(v)
        m = mul(m, (math.cos(z), math.sin(z), -math.sin(z), math.cos(z), 0.0, 0.0))
    if v := n.style.get("pre-transform-scale2d"):
        p = [number(x, 1) for x in re.split(r"[,\s]+", v.strip()) if x]
        m = mul(m, (p[0], 0, 0, p[-1], 0.0, 0.0))
    o = (n.style.get("transform-origin", "50% 50%").split() * 2)[:2]
    ox, oy = _len(o[0], n.scale, n.w) or 0.0, _len(o[1], n.scale, n.h) or 0.0
    return mul((1, 0, 0, 1, n.x + ox, n.y + oy), mul(m, (1, 0, 0, 1, -ox, -oy)))


def layout(text: str, file: str) -> Node:
    """A layout file as panels, with everything that is written in it."""
    def make(el: ET.Element) -> Node:
        style = {}
        for one in (el.get("style") or "").split(";"):
            k, colon, v = one.partition(":")
            if colon:
                style.update(_long(k.strip(), v.strip()))
        n = Node(el.tag, el.get("id") or "", frozenset((el.get("class") or "").split()), file, el.get("text") or "", el.get("src") or "", style, scaling=el.get("scaling") or "")
        n.kids = [make(k) for k in el if isinstance(k.tag, str)]
        for k in n.kids:
            k.up = n
        return n

    root = ET.fromstring(re.sub(r"<!--.*?-->", "", text, flags=re.S))
    return make(next(e for e in root if e.tag not in ("styles", "snippets", "scripts")))
