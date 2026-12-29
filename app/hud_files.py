"""The game's HUD, put together from the installed game's own files."""

from __future__ import annotations

import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

import drawing
import hud
import modkit
import panorama
from app import hud_paint
from panorama import Node, number

HOME = Path(__file__).parent / "hud"
WIDE, HIGH = 2560, 1440
SCALE = HIGH / 1080
K = 1080 / HIGH
WEIGHT = {"thin": 100, "light": 300, "normal": 400, "medium": 500, "semi-bold": 600, "bold": 700, "black": 900}
MAP = ("Haze", "Abrams", "Infernus", "Seven", "Vindicta", "Kelvin", "Lady Geist", "Bebop", "Viscous", "Grey Talon")
LINE = {"valveoracle": 1.375, "radiance": 1.3, "valvepulp": 1.17}
_fonts: dict[str, list[str]] = {}
_loaded_files: dict[tuple[str, int], list[str]] = {}
_sys_font_map: dict[str, str] | None = None


def _plain(family: str) -> str:
    return re.sub(r"\W", "", family).lower()


def register_font(path: Path, alias: str = "") -> list[str]:
    """Load a .ttf/.otf file into Qt's font database and register it under its family names and optional alias."""
    try:
        key = (str(path.resolve()), path.stat().st_mtime_ns)
    except OSError:
        return []
    names = _loaded_files.get(key)
    if names is None:
        i = QFontDatabase.addApplicationFont(str(path))
        names = list(QFontDatabase.applicationFontFamilies(i)) if i >= 0 else []
        _loaded_files[key] = names
    for name in names:
        lst = _fonts.setdefault(_plain(name), [])
        if name not in lst:
            lst.append(name)
    if alias and names:
        lst = _fonts.setdefault(_plain(alias), [])
        for name in names:
            if name not in lst:
                lst.append(name)
    return names


def _sys_fonts() -> dict[str, str]:
    global _sys_font_map
    if _sys_font_map is None:
        _sys_font_map = {_plain(f): f for f in QFontDatabase.families()}
    return _sys_font_map


def load_fonts(folder: Path) -> None:
    """The game's fonts, by the family names its style sheets use."""
    if not _fonts:
        for f in sorted([*folder.glob("*.otf"), *folder.glob("*.ttf")]):
            register_font(f)


def font(style: dict[str, str], scale: float) -> QFont:
    known, sys_fams = _fonts, _sys_fonts()
    fams = [x.strip().strip('"') for x in style.get("font-family", "").split(",")]
    fams = [x for x in fams if x != "Radiance"] if len(fams) > 1 else fams
    picked = [known[_plain(x)][0] if _plain(x) in known else sys_fams[_plain(x)] for x in fams if _plain(x) in known or _plain(x) in sys_fams]
    f = QFont(picked or ["Arial"])
    f.setPixelSize(max(1, round(number(style.get("font-size", "18px"), 18) * scale)))
    w = style.get("font-weight", "normal").strip()
    f.setWeight(QFont.Weight(WEIGHT.get(w, int(number(w, 400)))))
    f.setItalic(style.get("font-style") == "italic")
    if v := number(style.get("letter-spacing", "0")):
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, v * scale)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def words(n: Node) -> str:
    s = html.unescape(re.sub(r"<[^>]*>", "", n.text))
    how = n.style.get("text-transform")
    return s.upper() if how == "uppercase" else s.lower() if how == "lowercase" else s


def line_height(n: Node, m: QFontMetricsF) -> float:
    k = LINE.get(_plain(m_family(n.style)))
    return k * number(n.style.get("font-size", "18px"), 18) * n.scale if k else m.ascent() + m.descent()


def m_family(style: dict[str, str]) -> str:
    return font(style, 1).families()[0]


def measure(n: Node, room: float, picture: Any = None) -> tuple[float, float]:
    s = words(n) if n.type == "Label" else ""
    if not s:
        w, h = picture(n.src) if n.src and picture else (0.0, 0.0)
        k = min(n.scale, room / w) if w else 0.0
        return w * k, h * k
    f = font(n.style, n.scale)
    line, high = n.style.get("line-height", ""), line_height(n, QFontMetricsF(f))
    wide = hud_paint.lines(s, f, number(n.style.get("font-size", "18px"), 18) * n.scale)[2]
    if (k := shrunk(n)) < 1:
        wide = wide * k + 7 * n.scale
    return wide, number(line) * n.scale if line.endswith("px") else high


def shrunk(n: Node) -> float:
    """Words that are too tall for their line are written smaller."""
    if n.style.get("text-overflow") != "shrink" or not n.style.get("max-height", "").endswith("px"):
        return 1.0
    return min(1.0, int(number(n.style["max-height"]) * n.scale) / max(1, int(line_height(n, QFontMetricsF(font(n.style, n.scale))))))


class Hud:
    def __init__(self, game: Any) -> None:
        self.game = game
        self.own: dict[str, QImage] = {}
        self.mine: dict[str, str] = {}
        self._bars: dict[str, QImage] = {}
        load_fonts(game.dir / "panorama" / "fonts")

    @lru_cache(maxsize=64)
    def _includes(self, layout: str) -> tuple[str, ...]:
        rel = layout.replace(".xml", ".vxml_c")
        if rel not in self.game.files:
            return ()
        f = next(iter(self.game.decompile(rel).rglob("*.xml")), None)
        return tuple(re.findall(r'<include src="s2r://panorama/styles/([^"]+)\.vcss', f.read_text(encoding="utf-8"))) if f else ()

    def tree(self, e: dict[str, Any]) -> Node:
        data = json.loads((HOME / "scene.json").read_text(encoding="utf-8"))
        low = bool(e.get("_low"))

        def make(d: dict[str, Any], up: Node | None) -> Node:
            cls = set(d.get("c", "").split())
            st = dict(d.get("st", {}))
            if low and d.get("id") in ("health_and_abilities_container", "hud_health_bars"):
                cls |= {"healthLow", "localPlayerLowHealth"}
            if low and d.get("id") == "health_bar_Left":
                full_h = number(st.get("height", "211.874893px"), 211.874893)
                bar_h = round(full_h * 0.22, 4)
                st = {**st, "height": f"{bar_h}px", "position": f"0.0px {round(full_h - bar_h, 4)}px 0.0px"}
            n = Node(d["t"], d.get("id", ""), frozenset(cls), data["layouts"][d["l"]], d.get("s", ""), inline=st, up=up)
            if low and "currentHealthLabel" in cls:
                n.text = str(max(1, round(int(n.text.strip()) * 0.22))) if n.text.strip().isdigit() else "150"
            n.tag, n.lines = d["i"], d.get("lines", ())
            n.kids = [make(k, n) for k in d.get("k", ())]
            return n

        root = make(data["root"], None)
        for n in root.walk():
            if "stack_divider" in n.classes:
                n.inline = {**n.inline, "position": f"{100 * (int(n.id[-1]) + 1) / 3:g}% 0px 0px"}
        new = hud.sheets(self.game, e, lenient=True)

        @lru_cache(maxsize=None)
        def sheet(name: str) -> str:
            return new.get(name) or (hud.sheet(self.game, name) if hud.rel(name) in self.game.files else "")

        panorama.Styles(sheet, self._includes).apply(root)
        for n in root.walk():
            if n.up and panorama.flow(n.up) != "none" and n.style.get("ignore-parent-flow") != "true":
                n.style.pop("position", None)
            self._source(n)
        panorama.place(root, WIDE, HIGH, SCALE, lambda n, room: measure(n, room, self.natural))
        return root


    @lru_cache(maxsize=64)
    def _layout(self, name: str) -> tuple[Node, ...]:
        rel = name.replace(".xml", ".vxml_c")
        if rel not in self.game.files:
            return ()
        text = next(self.game.decompile(rel).rglob("*.xml")).read_text(encoding="utf-8")
        out = []
        for el in re.findall(r"<\w*Image\b[^>]*>", text):
            a = dict(re.findall(r'(\w+)="([^"]*)"', el))
            out.append(Node("Image", a.get("id", ""), frozenset(a.get("class", "").split()), src=a.get("src", ""), scaling=a.get("scaling", "")))
        return tuple(out)

    @lru_cache(maxsize=1)
    def _who(self) -> dict[str, dict[str, str]]:
        """What the game's data says about heroes and items: their pictures, by name."""
        read = lambda f: next(self.game.decompile(f).rglob("*.vdata")).read_text(encoding="utf-8", errors="replace")  # noqa: E731
        heroes = {h["name"].upper(): h["id"] for h in self.game.heroes()}
        return {"heroes": heroes, "items": _pictures(read("scripts/abilities.vdata_c"), "m_strAbilityImage"), "shop": _pictures(read("scripts/abilities.vdata_c"), "m_strShopIconLarge", "m_strCSSClass"), "abilities": _abilities(read("scripts/heroes.vdata_c")),
                **{k: _pictures(read("scripts/heroes.vdata_c"), v) for k, v in (("small", "m_strIconImageSmall"), ("map", "m_strMinimapImage"), ("card", "m_strIconHeroCard"))}}

    def _hero(self, name: str, kind: str) -> str:
        who = self._who()
        return who[kind].get(who["heroes"].get(name.upper(), ""), "")

    def _source(self, n: Node) -> None:
        """Which picture an image panel shows. Some are written in the layout, the others the running game puts in: those of the heroes and items."""
        if "Image" not in n.type:
            return
        for k in self._layout(n.layout):
            if (n.id or k.id) and n.id == k.id or not n.id and not k.id and k.classes and k.classes <= n.classes:
                n.src, n.scaling = k.src if not (n.id == "MainImage" and "client_cone_fov" not in n.up.classes) else "", k.scaling
                if k.src:
                    break
        up = lambda want: next((u for u in _above(n) if want(u)), None)  # noqa: E731
        if n.id == "HeroImage" and (bar := up(lambda u: u.id.startswith("TopBarPlayer"))):
            n.src = self._hero(next((k.text for k in bar.walk() if "HeroName" in k.classes), ""), "card")
        elif n.id == "HeroImage" and (line := up(lambda u: "ChatMessage" in u.classes)):
            n.src = self._hero(next((k.text for k in line.walk() if "SenderName" in k.classes), ""), "small")
        elif n.id == "MainImage" and n.up and "localplayer" in n.up.classes:
            n.src = "s2r://panorama/images/minimap/player_marker_self_psd.vtex"
        elif n.id == "MainImage" and n.up and "player" in n.up.classes and "client_cone_fov" not in n.up.classes:
            same = [k for k in n.up.up.kids if "map_button" in k.classes and "player" in k.classes]
            n.src = self._hero(MAP[same.index(n.up) % len(MAP)], "map")
        elif n.id == "KillerImage":
            n.src = "s2r://panorama/images/npcs/turret_psd.vtex"
        elif n.id == "VictimImage" and (feed := up(lambda u: u.type == "CitadelHudInfoFeed")):
            n.src = self._hero(next((k.text for k in feed.walk() if "victimInfo" in k.classes), ""), "small")
        elif "assister" in n.classes:
            n.src = self._hero(MAP[n.up.kids.index(n) % 5], "small")
        elif n.id == "ModIconImage" and (box := up(lambda u: u.id == "modIconContainer")):
            n.src = next((v for c in sorted(box.classes) if (v := self._who()["shop"].get(c))), "")
        elif n.id == "ability_image" and (item := up(lambda u: u.id in self._who()["items"])):
            n.src = self._who()["items"][item.id]
        elif n.id == "ability_image" and (item := up(lambda u: u.type == "DraggableAbilityIcon")):
            n.src = next((v for c in sorted(item.classes) if (v := self._who()["shop"].get(c))), "")
        elif n.id == "ability_image" and (key := next((u for u in _above(n) if re.fullmatch(r"(AbilityButton|slot_signature_)?\d", u.id)), None) or up(lambda u: "ability_container" in u.classes)):
            i = int((re.findall(r"\d", key.id + " ".join(sorted(key.classes))) or ["1"])[0]) - 1
            mine = self._who()["abilities"].get(self._who()["heroes"]["HAZE"], [])
            n.src = self._who()["items"].get(mine[i], "") if 0 <= i < len(mine) else ""

    def _rel(self, address: str) -> str:
        return address.removeprefix("s2r://").removeprefix("file://").replace("{images}", "panorama/images") + "_c"

    @lru_cache(maxsize=512)
    def _svg(self, rel: str, how: str = "") -> tuple[QSvgRenderer, int, int]:
        e = json.loads(how or "{}")
        try:
            text = drawing.own(self.game, rel, e["file"]) if e.get("file") else drawing.text(self.game, rel)
        except modkit.ModError:
            return self._svg(rel)
        text = drawing.recolored(text, e["color"]) if e.get("color") else text
        return QSvgRenderer(QByteArray(text.encode("utf-8"))), *drawing.size(text)

    @lru_cache(maxsize=512)
    def _drawn(self, rel: str, longest: int, how: str = "") -> QImage:
        r, w, h = self._svg(rel, how)
        k = longest / max(w, h)
        im = QImage(max(1, round(w * k)), max(1, round(h * k)), hud_paint.FMT)
        im.fill(0)
        p = QPainter(im)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r.render(p, QRectF(0, 0, im.width(), im.height()))
        p.end()
        return im

    @lru_cache(maxsize=512)
    def _pixels(self, rel: str, how: str = "") -> QImage:
        if not how:
            return QImage(str(self.game.texture_png(rel))).convertToFormat(hud_paint.FMT)
        e, info = json.loads(how), self.game.texture_info(rel)
        try:
            im = modkit.own_picture(e["file"], rel, info["w"], info["h"]) if e.get("file") else modkit.open_picture(self.game.texture_png(rel))
        except modkit.ModError:
            return self._pixels(rel)
        a = np.ascontiguousarray(modkit.recolor(np.asarray(im), e.get("color") or {}))
        return QImage(a.data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).convertToFormat(hud_paint.FMT)

    def natural(self, address: str) -> tuple[float, float]:
        rel = self._rel(address)
        if rel not in self.game.files:
            return 0.0, 0.0
        if rel.endswith(drawing.EXT):
            return self._svg(rel, self.mine.get(rel, ""))[1:]
        im = self._pixels(rel, self.mine.get(rel, ""))
        return im.width(), im.height()

    def picture(self, address: str, w: float, h: float) -> QImage | None:
        if address in self.own:
            return self.own[address]
        rel = self._rel(address)
        if rel not in self.game.files:
            return None
        how = self.mine.get(rel, "")
        return self._drawn(rel, max(4, round(max(w, h) / 8 + 0.5) * 8), how) if rel.endswith(drawing.EXT) else self._pixels(rel, how)

    def paint(self, root: Node) -> hud_paint.Painter:
        """Everything it needs is unpacked first, several at once: each picture takes the game's unpacker a moment."""
        need = {self._rel(a) for n in root.walk() for a in (n.src, *(hud_paint.url(n.style.get(k, "")) for k in ("background-image", "opacity-mask"))) if a}
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(self.game.texture_png, [f for f in need if f in self.game.files and not f.endswith(drawing.EXT)]))
        return hud_paint.Painter(self.picture, words, font, shrunk, (WIDE, HIGH))


    def _changed(self, e: dict[str, Any]) -> None:
        for family, rel in (e.get("font_files") or {}).items():
            if rel:
                try:
                    register_font(modkit.source_path(rel), alias=family)
                except (modkit.ModError, OSError):
                    pass
        h, bar = e.get("health") or {}, e.get("bar") or {}
        self.mine = {k: json.dumps(v, sort_keys=True) for k, v in (e.get("images") or {}).items()}
        self.own = {}
        for k, path in (("fill", hud.FILL), ("low", hud.LOW)):
            if h.get(k):
                name = json.dumps([h[k], bar], sort_keys=True)
                if name not in self._bars:
                    try:
                        im = hud.health_bar(self.game, h[k], bar)
                    except modkit.ModError:
                        im = hud.health_bar(self.game, h[k], {})
                    self._bars = {**dict(list(self._bars.items())[-20:]), name: QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).convertToFormat(hud_paint.FMT)}
                self.own["s2r://" + path] = self._bars[name]

    def parts(self, e: dict[str, Any]) -> dict[str, tuple[int, int, QImage]]:
        """Each part of the screen by its name in `hud.PARTS`, with where it goes; "cross" is the crosshair and "" what belongs to none."""
        self._changed(e)
        root = self.tree({k: v for k, v in e.items() if k != "screen"})
        at = {n.id: n for n in root.walk() if n.id}
        tops = {k: at[part.select[1:]] for k, part in hud.PARTS.items() if part.select[1:] in at}
        if "crosshair" in at:
            tops["cross"] = at["crosshair"]
        painter, out = self.paint(root), {}
        for k, n in {**tops, "": root}.items():
            got = painter.part(n, tuple(reversed(list(_above(n)))), frozenset(m for m in tops.values() if m is not n))
            if got:
                out[k] = (got[0], got[1], hud_paint.shown(got[2]))
        return out

    def first(self) -> dict[str, tuple[int, int, QImage]]:
        """The same without changes; kept for the next time, as long as the game and this program stay the same."""
        from hashlib import sha1
        mark = sha1()
        for f in (HOME / "scene.json", *(Path(m.__file__) for m in (hud, panorama, hud_paint)), Path(__file__)):  # type: ignore[arg-type]
            mark.update(f.read_bytes())
        folder = self.game.cache / "hud" / mark.hexdigest()[:12]
        try:
            places = json.loads((folder / "places.json").read_text(encoding="utf-8"))
            out = {k: (x, y, QImage(str(folder / f"{k or 'rest'}.png")).convertToFormat(hud_paint.FMT)) for k, (x, y) in places.items()}
            if out and not any(im.isNull() for _x, _y, im in out.values()):
                return out
        except (OSError, ValueError):
            pass
        out = self.parts({})
        folder.mkdir(parents=True, exist_ok=True)
        if all([im.save(str(folder / f"{k or 'rest'}.png")) for k, (_x, _y, im) in out.items()]):
            (folder / "places.json").write_text(json.dumps({k: (x, y) for k, (x, y, _im) in out.items()}), encoding="utf-8")
        return out


def with_pictures(e: dict[str, Any], edits: list[dict[str, Any]]) -> dict[str, Any]:
    """The HUD's change with the pictures that the mod replaces or recolours, as modkit.build_files puts them together."""
    images = {x["path"]: {k: x[k] for k in ("file", "color") if x.get(k)} for x in edits if x["type"] == "image" and x.get("on", True) and x["path"].startswith("panorama/images/")}
    return {**e, "images": images, "bar": images.get(hud.GAME_FILL)}


def key(e: dict[str, Any]) -> str:
    """Changes with everything that changes how the parts look."""
    some = lambda k: {a: b for a, b in (e.get(k) or {}).items() if b}  # noqa: E731
    cross = [e.get("file"), (e.get("cross") or {}).get("only", True)] if e.get("file") else None
    look = [some("colors"), some("fonts"), some("font_files"), some("health"), cross, e.get("bar"), e.get("images"), str(e.get("css") or "").strip(), str(e.get("css_file") or ""), bool(e.get("_low"))]
    return json.dumps(look, sort_keys=True) if any(look) else ""


def _above(n: Node) -> Any:
    while n.up:
        n = n.up
        yield n


def _pictures(text: str, key: str, named: str = "") -> dict[str, str]:
    """name of each block (or what it says under `named`) -> the picture it names under `key`"""
    out: dict[str, str] = {}
    for m in re.finditer(r"^\t(\w+) = *\n?\t?\{(.*?)^\t\}", text, re.M | re.S):
        pic, name = re.search(rf'^\t\t{key} = panorama:"([^"]+)"', m[2], re.M), re.search(rf'^\t\t{named} = "([^"]+)"', m[2], re.M) if named else None
        if pic and (name or not named):
            key_ = name[1] if name else m[1]
            if key_ in out and re.sub(r"([A-Z])", r"_\1", key_).lower() != m[1].partition("_")[2]:
                continue
            out.__setitem__(key_, re.sub(r"\.(psd|png|svg)$", lambda e: ".vsvg" if e[1] == "svg" else f"_{e[1]}.vtex", pic[1]).replace("file://", "s2r://"))
    return out


def _abilities(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    now = ""
    for m in re.finditer(r'^\t(\w+) = *(?:$|\{)|ESlot_Signature_(\d) = "([^"]+)"', text, re.M):
        if m[1]:
            now = m[1]
        elif len(out.setdefault(now, [])) == int(m[2]) - 1:
            out[now].append(m[3])
    return out
