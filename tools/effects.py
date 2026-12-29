"""The colours of ability and weapon effects."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import numpy as np

import effect_motion

if TYPE_CHECKING:
    from modkit import Compiler, Game

GUN, OTHER = "gun", "other"
VERSION = 2
_REF = re.compile(r'm_ChildRef = resource:"([^"]+)"')
_ROW = re.compile(r'^(\s*)(\w+) = (\[ *-?[\d.][^\]]*\]|"[^"]*"|-?[\d.]+|true|false)\s*$')
_LOCK = threading.RLock()


_NAMES = ("m_Color", "m_ConstantColor", "m_ColorMin", "m_ColorMax", "m_ColorFade", "m_LiteralColor", "m_vLiteralValue", "m_OutlineColor")
_LEFT_OUT = {"C_INIT_RandomColor": ("m_ColorMin", "m_ColorMax"), "C_OP_ColorInterpolate": ("m_ColorFade",)}


class _Block:
    """One { } or [ ] of an effect."""

    def __init__(self, key: str, up: "_Block | None") -> None:
        self.key, self.up, self.line = key, up, 0
        self.vals: dict[str, str] = {}
        self.names: set[str] = set()

    def over(self, test: Callable[["_Block"], Any]) -> "_Block | None":
        """This block or the nearest one around it that passes."""
        b: _Block | None = self
        while b and not test(b):
            b = b.up
        return b


class _Colour:
    """One colour in the file. `role`: "base" the particles' own, "scale" an operator that multiplies it, "draw" a renderer's factor, "" anything"""

    def __init__(self, line: int, name: str, value: list[float], whole: bool, block: _Block) -> None:
        self.line, self.name, self.value, self.whole = line, name, value, whole
        self.role, self.rank, self.live = "", 0, True
        self.of = of = block.over(lambda b: "_class" in b.vals) or block
        kind = of.vals.get("_class", "").strip('"')
        typed = block.over(lambda b: "m_nType" in b.vals or b is of)
        if name == "m_Color":
            holder = block.over(lambda b: b.key == "m_Gradient" or b is of)
            pic = holder.up if holder is not of else None
            self.live = "GRADIENT" in typed.vals["m_nType"] if "m_nType" in typed.vals and typed is not of else pic is None or pic.vals.get("m_bReplaceTextureWithGradient", "true") == "true"
        if name == "m_ConstantColor" or kind in _LEFT_OUT:
            self.role = "base"
        elif kind in ("C_OP_SetVec", "C_INIT_InitVec") and of.vals.get("m_nOutputField", "6") == "6":
            self.role = "scale" if "_SCALE_" in of.vals.get("m_nSetMethod", "") else "base"
        elif kind.startswith("C_OP_Render") and name != "m_OutlineColor":
            self.role = "draw"
            self.rank = 1 if name == "m_Color" else 2 if re.search("Head|Tail", block.key) else 0

    @property
    def rgb(self) -> list[float]:
        top = 1.0 if self.whole else 255 / max(1.0, *self.value[:3])
        return [c * top for c in self.value[:3]]

    @property
    def strength(self) -> float:
        """How far from grey, 0 to 1."""
        return 1 - min(self.rgb) / max(self.rgb) if self.live and max(self.rgb) > 20 else 0.0

    @property
    def vivid(self) -> bool:
        return self.strength > 0.15


def _read(text: str) -> tuple[list[_Colour], list[_Block]]:
    """(colours, blocks with a class)"""
    out: list[tuple[int, str, list[float], _Block]] = []
    named: list[_Block] = []
    now = _Block("", None)
    key = ""
    for i, line in enumerate(text.split("\n")):
        s = line.strip()
        if s in ("{", "["):
            now = _Block(key, now)
            key = ""
        elif s in ("}", "},", "]", "],"):
            now = now.up or now
        elif m := _ROW.match(line):
            if m[3][0] == "[":
                now.names.add(m[2])
                if m[2] in _NAMES:
                    v = [float(x) for x in m[3].strip("[] ").rstrip(",").split(",")]
                    if len(v) >= 3:
                        out.append((i, m[2], v, now))
            else:
                now.vals[m[2]] = m[3]
                if m[2] == "_class":
                    now.line = i
                    named.append(now)
        elif s.endswith("="):
            key = s[:-1].strip()
    found = []
    for i, name, v, b in out:
        kind = b.vals.get("m_nType", "")
        c = _Colour(i, name, v, name != "m_vLiteralValue", b)
        if name == "m_LiteralColor" and kind != '"PVEC_TYPE_LITERAL_COLOR"':
            continue
        if name == "m_vLiteralValue" and (kind != '"PVEC_TYPE_LITERAL"' or not ("Color" in b.key or b.key == "m_InputValue" and c.role)):
            continue
        found.append(c)
    return found, named


def colors(text: str) -> list[tuple[int, str, list[float], bool]]:
    """(line, name, value, whole numbers) of every colour in an effect."""
    return [(c.line, c.name, c.value, c.whole) for c in _read(text)[0]]


def changed(rgb: Any, color: dict[str, Any]) -> list[int]:
    import modkit
    a = np.array([[[*(int(min(255, max(0, c))) for c in rgb[:3]), 255]]], np.uint8)
    return [int(c) for c in modkit.recolor(a, color)[0, 0, :3]]


def _half(color: dict[str, Any]) -> dict[str, Any]:
    """What a second factor of the same product gets: it turns with the hue and gives way to a tint, but doesn't get darker or tinted once more."""
    return {"hue": color.get("hue", 0.0), "saturation": min(1.0, color.get("saturation", 1.0)) * (1 - color.get("tint_amount", 0.0))}


def recolored(text: str, color: dict[str, Any]) -> str:
    """The effect with other colours. What is seen is a product: the particle's own colour times the renderer's colour times its gradient. The whole"""
    lines = text.split("\n")
    found, blocks = _read(text)
    white = changed([255, 255, 255], color)
    painted = [b for b in blocks if re.match(r'"C_OP_Render(?!Sound|ScreenShake|Rumble|StatusEffect|Text|ClothForce|Vibrat)', b.vals["_class"])]
    factors = {id(b): [c for c in found if c.of is b and c.role == "draw" and c.vivid] for b in painted}
    replaced = any(b.vals["_class"] == '"C_INIT_RandomColor"' for b in blocks) or any(c.role == "base" and "C_INIT_" in c.of.vals.get("_class", "") for c in found)
    ways: list[tuple[float, Any]] = [(1.25 * max((c.strength for c in found if c.role == "base" and c.vivid and not (replaced and c.name == "m_ConstantColor")), default=0.0), "base")]
    ways += [(c.strength, c.of) for c in found if c.role == "scale" and c.vivid]
    if painted and all(factors.values()):
        ways.append((min(max(c.strength for c in cs) for cs in factors.values()), "draw"))
    first = max(ways, key=lambda w: w[0])[1]
    lead = {k: max(cs, key=lambda c: c.strength).rank for k, cs in factors.items() if cs}
    half = _half(color)

    def whole(c: _Colour) -> bool:
        if not c.role or not c.live:
            return True
        if c.role == "draw":
            return id(c.of) not in factors or first == "draw" and c.rank == lead[id(c.of)]
        return c.of is first if c.role == "scale" else first == "base"

    for c in found:
        do, v = color if whole(c) else half, c.value
        head = lines[c.line][:lines[c.line].index("=") + 1]
        if c.whole:
            new = [str(x) for x in changed(v, do)] + [str(int(x)) for x in v[3:]]
        else:
            top = max(1.0, *v[:3])
            new = [f"{x / 255 * top:.4f}" for x in changed([x / top * 255 + 0.5 for x in v[:3]], do)] + [str(x) for x in v[3:]]
        lines[c.line] = f"{head} [ {', '.join(new)} ]"
    if first == "base" and white != [255] * 3:
        more = [(b.line, n) for b in blocks for n in _LEFT_OUT.get(b.vals["_class"].strip('"'), ()) if n not in b.names]
        if painted and not any(c.name == "m_ConstantColor" for c in found):
            more.append((next(b.line for b in blocks), "m_ConstantColor"))
        for at, name in sorted(more, reverse=True):
            tab = lines[at][:len(lines[at]) - len(lines[at].lstrip())]
            lines.insert(at + 1, f"{tab}{name} = [ {', '.join(map(str, white))}, 255 ]")
    return "\n".join(lines)


def palette(texts: list[str], most: int = 10) -> list[tuple[int, int, int]]:
    """The colours that stand out most in some effects, the frequent ones first."""
    count: dict[tuple[int, int, int], float] = {}
    for t in texts:
        for c in _read(t)[0]:
            rgb = tuple(int(min(255, max(0, x))) for x in c.rgb) if c.live else (0, 0, 0)
            if max(rgb) > 24:
                count[rgb] = count.get(rgb, 0) + 1 + 2 * (max(rgb) - min(rgb)) / 255
    out: list[tuple[int, int, int]] = []
    for c in sorted(count, key=count.get, reverse=True):
        if all(sum(abs(a - b) for a, b in zip(c, o)) > 60 for o in out):
            out.append(c)
            if len(out) == most:
                break
    return out


def _cache(game: "Game") -> Path:
    d = game.cache / "effects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def texts(game: "Game", rels: list[str]) -> dict[str, str]:
    """Source text of effects ("particles/….vpcf"). Unpacking is quick when it is done for many at once."""
    out: dict[str, str] = {}
    root = _cache(game) / "src"
    with _LOCK:
        def missing() -> list[str]:
            return [r for r in dict.fromkeys(rels) if r + "_c" in game.files and not (root / r).exists()]

        lost = missing()
        for i in [*range(0, len(lost), 200)] * 2:
            if not any(not (root / r).exists() for r in lost[i:i + 200]):
                continue
            tmp = _cache(game) / f"new_{os.getpid()}"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            game._cli("-i", str(game.pak), "-f", ",".join(r + "_c" for r in lost[i:i + 200]), "-o", str(tmp), "-d", "-e", "vpcf_c", "-q")
            for f in tmp.rglob("*.vpcf"):
                dst = root / f.relative_to(tmp)
                dst.parent.mkdir(parents=True, exist_ok=True)
                f.replace(dst)
            shutil.rmtree(tmp, ignore_errors=True)
        if lost and (lost := missing()):
            from modkit import ModError
            raise ModError(f"{len(lost)} of the game's effects could not be unpacked, for example {lost[0].rsplit('/', 1)[1]}. Try again; if it stays like this, let Steam check Deadlock's files.")
    for r in rels:
        if (root / r).exists():
            out[r] = (root / r).read_text(encoding="utf-8")
    return out


def _closure(game: "Game", roots: list[str]) -> dict[str, list[str]]:
    """The effects with everything they start, each with its children."""
    out: dict[str, list[str]] = {}
    todo = list(dict.fromkeys(roots))
    while todo:
        got = texts(game, todo)
        for r in todo:
            out[r] = [c.lower() for c in _REF.findall(got.get(r, ""))]
        todo = [c for c in dict.fromkeys(c for r in todo for c in out[r]) if c not in out and c + "_c" in game.files]
    return out


def _folder(rel: str) -> str:
    return "/".join(rel.split("/")[:3])


def _roots(game: "Game") -> dict[str, Any]:
    """{hero id: {"groups": {ability: name}, "roots": {ability: effects it names}}}, whom each effects folder belongs to and who uses each effect."""
    import sound_catalog as sc
    source = lambda f: next(game.decompile(f).rglob("*.vdata")).read_text(encoding="utf-8", errors="replace")  # noqa: E731
    blocks, body, tok = sc._blocks(source("scripts/heroes.vdata_c")), sc._blocks(source("scripts/abilities.vdata_c")), sc._tokens(game)
    heroes, votes = {}, {}
    named: dict[str, set[str]] = {}
    taken: set[str] = set()
    for h in game.heroes():
        x = sc._Hero(h, blocks.get(h["id"], ""), tok)
        names = {**{a: n for a, n in x.abilities.items()}, GUN: "Gun and bullets"}
        roots = {a: _named(body.get(a, "")) for a in x.abilities}
        roots[GUN] = list(dict.fromkeys(r for w in x.weapons for r in _named(body.get(w, ""))))
        heroes[h["id"]] = {"groups": names, "roots": roots}
        named[h["name"]] = {r for rs in roots.values() for r in rs} | set(_named(blocks.get(h["id"], "")))
        taken |= {*x.abilities, *x.weapons}
        for a, rs in roots.items():
            for r in rs:
                f = votes.setdefault(_folder(r), {})
                f[h["id"]] = f.get(h["id"], 0) + 1
    owner = {}
    for f, v in votes.items():
        top = max(v, key=v.get)
        if f.count("/") == 2 and f.startswith(("particles/abilities/", "particles/weapon_fx/")) and v[top] >= 0.7 * sum(v.values()):
            owner[f] = top
    for a, b in body.items():
        if a.startswith("upgrade_") and a not in taken and not re.search(r"m_bDisabled = true", b):
            named.setdefault(tok.get(a, sc.nice(a)), set()).update(_named(b))
    for f, who in (("scripts/npc_units.vdata_c", "Troopers and creatures"), ("scripts/misc.vdata_c", "Objects on the map")):
        if f in game.files:
            named[who] = set(_named(source(f)))
    starts: dict[str, list[str]] = {}

    def reach(roots: Any) -> set[str]:
        """These effects and all that they start."""
        out, todo = set(), [r for r in roots if r + "_c" in game.files]
        while todo:
            if (r := todo.pop()) in out:
                continue
            out.add(r)
            if r not in starts:
                starts[r] = [c for x in game.references(r + "_c") if (c := x.lower()).endswith(".vpcf") and c + "_c" in game.files]
            todo += starts[r]
        return out

    users: dict[str, list[str]] = {}
    for who, roots in named.items():
        for r in reach(roots):
            users.setdefault(r, []).append(who)
    title = {h["id"]: h["name"] for h in game.heroes()}
    alone: dict[str, set[str]] = {}
    for f in game.files:
        if f.endswith(".vpcf_c") and f[:-2] not in users and (o := owner.get(_folder(f))):
            alone.setdefault(title[o], set()).add(f[:-2])
    for who, roots in alone.items():
        for r in reach(roots):
            if who not in users.setdefault(r, []):
                users[r].append(who)
    return {"heroes": heroes, "owner": owner, "users": {r: sorted(u) for r, u in users.items()}, "names": title}


def _named(body: str) -> list[str]:
    return list(dict.fromkeys(r.lower() for r in re.findall(r'resource_name:"([^"]+\.vpcf)"', body)))


def _kept(path: Path, make: Callable[[], Any]) -> Any:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if d.get("version") == VERSION:
            return d["data"]
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    data = make()
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps({"version": VERSION, "data": data}), encoding="utf-8")
    tmp.replace(path)
    return data


def catalog(game: "Game", hero: str) -> dict[str, Any]:
    """{"groups": [{"key", "name", "files": this hero's effects}], "children": {effect: what it starts}, "shared": {effect: who else uses it}}"""
    def make() -> dict[str, Any]:
        with _LOCK:
            r = _kept(_cache(game) / "roots2.json", lambda: _roots(game))
        me = r["heroes"].get(hero)
        if not me:
            return {"groups": [], "children": {}, "shared": {}}
        mine = {f for f, h in r["owner"].items() if h == hero}
        folder = [f[:-2] for f in sorted(game.files) if f.endswith(".vpcf_c") and _folder(f) in mine]
        kids = _closure(game, [*(x for rs in me["roots"].values() for x in rs if x + "_c" in game.files), *folder])
        tops = {x for rs in me["roots"].values() for x in rs}
        others = lambda f: [u for u in r["users"].get(f, []) if u != r["names"][hero]]  # noqa: E731

        def own(f: str) -> bool:
            if _folder(f) in mine:
                return f in tops or not others(f)
            return f in tops and not others(f) and _folder(f) not in r["owner"] and f.startswith(("particles/abilities/", "particles/weapon_fx/"))

        where: dict[str, str] = {}
        seen: set[str] = set()
        for key, roots in me["roots"].items():
            todo = [x for x in roots if x in kids]
            while todo:
                f = todo.pop(0)
                if f not in seen:
                    seen.add(f)
                    if own(f):
                        where[f] = key
                    todo += [c for c in kids[f] if c in kids]
        words = {k: [w for w in re.split(r"[^a-z0-9]+", f"{k} {n}".lower()) if len(w) > 3 and w not in ("citadel", "ability", "bullets")] for k, n in me["groups"].items()}
        for f in kids:
            if own(f) and f not in where:
                stem = f.rsplit("/", 1)[1]
                key = GUN if "/weapon_fx/" in f or re.search(r"muzzle|tracer|bullet|reload|_gun", stem) else next((k for k, ws in words.items() if any(w in stem for w in ws if w not in hero)), OTHER)
                where[f] = key
        names = {**me["groups"], OTHER: "Other effects"}
        groups = [{"key": k, "name": n, "files": sorted(f for f, g in where.items() if g == k)} for k, n in names.items()]
        return {"groups": [g for g in groups if g["files"]], "children": {f: c for f, c in kids.items() if c}, "shared": {f: o for f in where if (o := others(f))}}
    return _kept(_cache(game) / f"{hero}_2.json", make)


def file_name(rel: str, hero: dict[str, Any], group: str = "") -> str:
    """A readable name of one effect."""
    skip = {*hero["id"].removeprefix("hero_").split("_"), *hero["name"].lower().split(), Path(hero["model"]).stem.split(".")[0], rel.split("/")[2] if rel.count("/") > 2 else ""}
    words = [w for w in rel.rsplit("/", 1)[1].removesuffix(".vpcf").split("_") if w and w not in skip]
    return " ".join(words).capitalize() or rel.rsplit("/", 1)[1]


def merged(edits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One edit per hero out of the project's effect edits."""
    out: dict[str, dict[str, Any]] = {}
    for e in edits:
        hero, group, *file = e["path"].split("/", 2)
        x = out.setdefault(hero, {"type": "effect", "path": hero, "hero": hero, "label": e.get("label", "").split(":")[0] + ": effects", "groups": {}, "files": {}})
        if e.get("motion"):
            x.setdefault("moves", {})[file[0] if file else group] = e["motion"]
        if file:
            x["files"][file[0]] = e.get("color") or {}
        else:
            x["groups"][group] = e.get("color") or {}
    return list(out.values())


def plan(cat: dict[str, Any], e: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{effect: its colour change}"""
    out = {}
    for g in cat["groups"]:
        for f in g["files"]:
            c = e["files"].get(f) or not cat["shared"].get(f) and (e["groups"].get(g["key"]) or e["groups"].get("*"))
            if c:
                out[f] = c
    return out


def moves(cat: dict[str, Any], e: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{effect: its size, speed and amount}; the same order of precedence as the colours."""
    out, m = {}, e.get("moves") or {}
    for g in cat["groups"] if m else []:
        for f in g["files"]:
            c = m.get(f) or not cat["shared"].get(f) and (m.get(g["key"]) or m.get("*"))
            if c and not effect_motion.neutral(c):
                out[f] = c
    return out


def notes(game: "Game", e: dict[str, Any]) -> list[str]:
    """What the user should know about these changes."""
    cat, out = catalog(game, e["path"]), []
    known, who = {f for g in cat["groups"] for f in g["files"]}, e.get("label", "").split(":")[0]
    lost = [k for k in {**e["groups"], **{k: 0 for k in e.get("moves") or {} if "/" not in k}} if k != "*" and k not in {g["key"] for g in cat["groups"]}] + [f.rsplit("/", 1)[-1] for f in {**e["files"], **{k: 0 for k in e.get("moves") or {} if "/" in k}} if f not in known]
    if lost:
        out.append(f"Note: the game no longer has these effects of {who}, so what you changed on them is left out: {', '.join(lost)}.")
    for f in {**plan(cat, e), **moves(cat, e)}:
        if also := cat["shared"].get(f):
            out.append(f"Note: the effect {f.rsplit('/', 1)[1]} of {who} also changes for {', '.join(also)}.")
    return out


def build(game: "Game", e: dict[str, Any], cc: "Compiler") -> dict[str, bytes]:
    """Effects of the hero's own are replaced. One that others use too gets a copy, which only the hero's effects start; a shared one that was"""
    import hashlib

    import modkit
    cat = catalog(game, e["path"])
    hue, move = plan(cat, e), moves(cat, e)
    todo = {f: (hue.get(f) or {}, move.get(f) or {}) for f in {**hue, **move}}
    if not todo:
        return {}
    mine = {f for g in cat["groups"] for f in g["files"] if f in todo or f not in cat["shared"]}
    src = texts(game, sorted({*todo, *cat["children"], *(c for cs in cat["children"].values() for c in cs)}))
    made: dict[str, str] = {}

    def new(f: str, how: tuple[dict[str, Any], dict[str, Any]]) -> str:
        t = src[f]
        return _pointed(effect_motion.changed(recolored(t, how[0]) if how[0] else t, how[1]), how)

    def copy_of(f: str, how: tuple[dict[str, Any], dict[str, Any]]) -> str:
        name = f"particles/dms/{e['path'].removeprefix('hero_')}/{hashlib.sha1((f + json.dumps(how, sort_keys=True)).encode()).hexdigest()[:8]}_{f.rsplit('/', 1)[1]}"
        if name not in made:
            made[name] = ""
            made[name] = new(f, how)
        return name

    def _pointed(text: str, how: tuple[dict[str, Any], dict[str, Any]]) -> str:
        def other(m: re.Match[str]) -> str:
            c = m[1].lower()
            return m[0] if c in mine or c not in src else f'm_ChildRef = resource:"{copy_of(c, how)}"'
        return _REF.sub(other, text)

    for f, how in todo.items():
        if f in src:
            made[f] = new(f, how)
    for f, t in made.items():
        p = cc.content / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8", newline="\n")
    return cc.run(sorted(made))
