"""A hero as a model of the older Source games, for Source Filmmaker."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from tools import blender_link, other_formats, thinner

FOLDER = "deadlock_studio"
BONES = 127
TRIANGLES = 5000
PIECES = 30
POINTS = 59000
MOST = 65500
SCALE = 0.75
NOTE = "made_by_deadlock_studio.json"

_FINGERS = ("thumb", "index", "middle", "ring", "pinky")
_NAMES = {"pelvis": "bip_pelvis", "spine_0": "bip_spine_0", "spine_1": "bip_spine_1", "spine_2": "bip_spine_2", "spine_3": "bip_spine_3", "neck_0": "bip_neck", "head": "bip_head"}
for _s in "LR":
    _NAMES.update({f"clavicle_{_s}": f"bip_collar_{_s}", f"arm_upper_{_s}": f"bip_upperArm_{_s}", f"arm_lower_{_s}": f"bip_lowerArm_{_s}", f"hand_{_s}": f"bip_hand_{_s}",
                   f"leg_upper_{_s}": f"bip_hip_{_s}", f"leg_lower_{_s}": f"bip_knee_{_s}", f"ankle_{_s}": f"bip_foot_{_s}", f"ball_{_s}": f"bip_toe_{_s}"})
    _NAMES.update({f"finger_{f}_{i}_{_s}": f"bip_{f}_{i}_{_s}" for f in _FINGERS for i in range(3)})
_THEIRS = {k.lower(): v for k, v in _NAMES.items()}
OURS = {v.lower(): k for k, v in _NAMES.items()}


def _err(text: str) -> Exception:
    return other_formats._err(text)


def choose(asset: Any, parent: np.ndarray, limit: int = BONES) -> tuple[list[int], np.ndarray, int]:
    """(bones to keep, parents first; for each bone the kept one that takes its place; how many that have points were merged)."""
    rig = asset.skeleton.rig
    held = np.zeros(rig.n)
    for p in asset.primitives:
        if p.shown:
            np.add.at(held, p.joint_indices.reshape(-1), p.joint_weights.reshape(-1))
    must = [i for i, n in enumerate(rig.names) if n.lower() in _THEIRS]
    if not must:
        must = [int(held.argmax())]
    order = _down(parent)
    rest = [int(i) for i in np.argsort(-held) if held[i] > 0.01 and i not in must]
    keep = {*must, *rest[:max(0, limit - len(must))]}
    home = np.zeros(rig.n, int)
    top = next(i for i in order if i in keep)
    for i in order:
        home[i] = i if i in keep else home[parent[i]] if parent[i] >= 0 else top
    return [i for i in order if i in keep], home, sum(held[i] > 0.01 and i not in keep for i in range(rig.n))


def _down(parent: np.ndarray) -> list[int]:
    out: list[int] = []
    below: dict[int, list[int]] = {}
    for i, p in enumerate(parent.tolist()):
        below.setdefault(p, []).append(i)
    todo = below.get(-1, [])[::-1]
    while todo:
        i = todo.pop()
        out.append(i)
        todo += below.get(i, [])[::-1]
    return out


def vtf(im: Image.Image, limit: int = 2048, normal: bool = False, palette: bool = False) -> bytes:
    """A texture of the older Source games, with all its smaller sizes. A palette has none: its colours must not run into each other."""
    w, h = (min(limit, 2 ** max(2, round(np.log2(max(4, x))))) for x in im.size)
    im = im.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS) if im.size != (w, h) else im.convert("RGBA")
    clear = normal or im.getchannel("A").getextrema()[0] < 255
    kind, number = ("DXT5", 15) if clear else ("DXT1", 13)

    def packed(x: Image.Image, how: str) -> bytes:
        b = io.BytesIO()
        x.save(b, "DDS", pixel_format=how)
        return b.getvalue()[128:]

    sizes = []
    while True:
        sizes.append((w, h))
        if w == h == 1 or palette:
            break
        w, h = max(1, w // 2), max(1, h // 2)
    mips = [packed(im.resize(s, Image.Resampling.BOX) if s != im.size else im, kind) for s in sizes]
    small = packed(im.resize((16, 16), Image.Resampling.BOX), "DXT1")
    mean = (np.asarray(im.resize((1, 1), Image.Resampling.BOX))[0, 0, :3] / 255.0) ** 2.2
    flags = (0x2000 if clear else 0) | (0x80 if normal else 0) | (0x101 if palette else 0)
    head = struct.pack("<4s3I2H I2H 4x 3f 4x f I B I 2B H", b"VTF\0", 7, 2, 80, *im.size, flags, 1, 0, *mean.tolist(), 1.0, number, len(sizes), 13, 16, 16, 1)
    return head.ljust(80, b"\0") + small + b"".join(reversed(mips))


def _material(name: str, p: Any, folder: str, bumps: bool) -> str:
    rows = [f'"$basetexture" "{folder}/{name}"', '"$halflambert" "1"']
    if bumps:
        rows += [f'"$bumpmap" "{folder}/{name}_normal"', '"$phong" "1"', '"$phongexponent" "18"', '"$phongboost" "0.6"', '"$phongfresnelranges" "[0.3 0.5 1]"']
    if p.blend == "mask":
        rows += ['"$alphatest" "1"', f'"$alphatestreference" "{p.cutoff:.2f}"']
    elif p.blend == "blend":
        rows += ['"$translucent" "1"', f'"$alpha" "{p.opacity:.2f}"']
    elif p.blend == "add":
        rows += ['"$additive" "1"']
    if p.both_sides:
        rows += ['"$nocull" "1"']
    if p.glow:
        rows += ['"$selfillum" "1"', f'"$selfillumtint" "[{" ".join(f"{min(4.0, float(x)):.3f}" for x in p.glow)}]"']
    return '"VertexLitGeneric"\n{\n' + "".join(f"\t{r}\n" for r in rows) + "}\n"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "model"


def _light(asset: Any, stop: threading.Event | None, points: int = POINTS) -> tuple[list[Any], float]:
    """(the primitives that show, with few enough points; the share of triangles that was taken away)."""
    prims = [p for p in asset.primitives if p.shown]
    off = np.cumsum([0] + [len(p.v_rest) for p in prims])
    v, n = np.concatenate([p.v_rest for p in prims]), np.concatenate([p.n_rest for p in prims])
    uv = np.concatenate([p.uvs if p.uvs is not None else np.zeros((len(p.v_rest), 2)) for p in prims])
    tri, own = np.concatenate([p.indices.reshape(-1, 3).astype(np.int64) + o for p, o in zip(prims, off)]), np.repeat(np.arange(len(prims)), np.diff(off))
    if len(np.unique(tri)) <= points:
        return prims, 0.0
    to, n = thinner.weld(v, n, uv, own)
    tri = to[tri]
    spot = thinner.spots(v, n, own, tri)
    bone = np.concatenate([p.joint_indices[np.arange(len(p.v_rest)), p.joint_weights.argmax(1)] for p in prims])
    left, _which = thinner.thin(v, tri, spot, points, bone, stop=stop)
    other_formats._stopped(stop)
    if (count := len(np.unique(left))) > points + 3000:
        raise _err(f"This model has {count:,} points even in its simplest form, and Source Filmmaker takes 65,536 at most.")
    whose = own[left[:, 0]]
    return [replace(p, indices=(left[whose == i] - off[i]).reshape(-1).astype(np.uint32), n_rest=n[off[i]:off[i + 1]].astype(np.float32)) for i, p in enumerate(prims)], 1 - len(left) / len(tri)


def _pieces(prims_: list[Any]) -> list[tuple[str, list[tuple[Any, np.ndarray]]]]:
    """(name, [(primitive, triangles)]) with no piece too large for the format."""
    out: list[tuple[str, list[tuple[Any, np.ndarray]]]] = []
    by: dict[str, list[Any]] = {}
    for p in prims_:
        if len(p.indices):
            by.setdefault(slug(p.mesh_name.split(".")[-1]), []).append(p)
    if len(by) > PIECES:
        by = {"body": [p for ps in by.values() for p in ps]}
    most = TRIANGLES
    while sum(-(-sum(len(p.indices) // 3 for p in ps) // most) for ps in by.values()) > PIECES:
        most += 500
    for name, prims in by.items():
        now: list[tuple[Any, np.ndarray]] = []
        room, n = most, 1
        for p in prims:
            tri = p.indices.reshape(-1, 3)
            while len(tri):
                now.append((p, tri[:room]))
                tri, room = tri[room:], room - min(room, len(tri))
                if not room:
                    out.append((f"{name}_{n}", now))
                    now, room, n = [], most, n + 1
        if now:
            out.append((f"{name}_{n}" if n > 1 else name, now))
    return out


def _mesh(part: list[tuple[Any, np.ndarray]], home: np.ndarray, slot: dict[int, int], looks: dict[str, str]) -> str:
    out = []
    for p, tri in part:
        used, back = np.unique(tri, return_inverse=True)
        J, K = np.vectorize(slot.get)(home[p.joint_indices[used]]), p.joint_weights[used].astype(float)
        full = np.zeros((len(used), len(slot)))
        np.add.at(full, (np.repeat(np.arange(len(used)), J.shape[1]), J.reshape(-1)), K.reshape(-1))
        top = np.argsort(-full, axis=1, kind="stable")[:, :3]
        w = np.take_along_axis(full, top, 1)
        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        uv = p.uvs[used] if p.uvs is not None else np.zeros((len(used), 2))
        rows = []
        for v, n, u, j, k in zip(p.v_rest[used].tolist(), p.n_rest[used].tolist(), uv.tolist(), top.tolist(), w.tolist()):
            links = [(a, b) for a, b in zip(j, k) if b > 0.0005] or [(j[0], 1.0)]
            rows.append("%d %.5f %.5f %.5f %.5f %.5f %.5f %.6f %.6f %d %s\n" % (links[0][0], *v, *n, u[0], 1 - u[1], len(links), " ".join(f"{a} {b:.5f}" for a, b in links)))
        head = looks[p.material_name] + "\n"
        out += [head + rows[a] + rows[b] + rows[c] for a, b, c in back.reshape(-1, 3).tolist()]
    return "triangles\n" + "".join(out) + "end\n"


def compiler(paths: dict[str, Any]) -> tuple[Path, str] | None:
    """(Valve's model compiler, whose it is) on this PC."""
    sfm, tf2 = (Path(str(paths.get(k) or "?")) for k in ("sfm_dir", "tf2_dir"))
    for f, whose in ((sfm / "game" / "bin" / "studiomdl.exe", "SFM"), (tf2.parent / "bin" / "studiomdl.exe", "TF2"), (tf2 / "bin" / "studiomdl.exe", "TF2")):
        if f.is_file():
            return f, whose
    return None


def make(tool: Path, name: str, asset: Any, clips: list[tuple[str, Callable[[], Any]]], out: Path, texture: Callable[[Any], Image.Image | None], idle: Any = None,
         normal: Callable[[Any], Image.Image | None] = lambda _p: None, step: Callable[[str], None] = lambda _t: None, stop: threading.Event | None = None) -> dict[str, Any]:
    """Writes models/ and materials/ under `out`. `texture(primitive)`, `normal(primitive)`: its pictures. Gives {"files", "merged": bones, "bones", "sequences", "thinned": share}."""
    rig, key = asset.skeleton.rig, slug(name)
    motions, held = [], blender_link.in_hands(rig, idle)
    for k, (_n, m) in enumerate(clips):
        other_formats._stopped(stop)
        step(f"reading {k + 1} {len(clips)}")
        m = m()
        held = held or blender_link.in_hands(rig, m)
        motions.append((other_formats._bodies(asset, m, held), m.fps, m.round < m.count))
    parent = other_formats._parents(rig, held)
    keep, home, merged = choose(asset, parent)
    slot = {b: i for i, b in enumerate(keep)}
    up = np.array([next((slot[home[parent[b]]] for _ in [0] if parent[b] >= 0 and home[parent[b]] != b and slot[home[parent[b]]] < slot[b]), -1) for b in keep])
    names = [_THEIRS.get(rig.names[b].lower(), re.sub(r"[^A-Za-z0-9_]+", "_", rig.names[b])) for b in keep]
    head = "version 1\nnodes\n" + "".join(f'{i} "{n}" {up[i]}\n' for i, n in enumerate(names)) + "end\n"
    rest = blender_link._mats(rig.rest_wp, rig.rest_wq)[None][:, keep]
    with tempfile.TemporaryDirectory(prefix="dms_sfm_") as tmp:
        t = Path(tmp)
        src, game = t / "src", t / "game"
        src.mkdir()
        (game / "models").mkdir(parents=True)
        (game / "gameinfo.txt").write_text('"GameInfo"\n{\n\tgame "Deadlock Modding Studio"\n\tFileSystem\n\t{\n\t\tSteamAppId 440\n\t\tSearchPaths\n\t\t{\n\t\t\tgame+mod+mod_write+game_write+default_write_path |gameinfo_path|.\n'
                                          "\t\t}\n\t}\n}\n", encoding="utf-8")
        step("body")
        prims = [p for p in asset.primitives if p.shown]
        looks: dict[str, str] = {}
        plain: dict[str, Image.Image | None] = {}
        painted = {p.material_name for p in prims if p.vcolors is not None}
        pics = f"models/{FOLDER}/{key}"
        there = game / "materials" / pics
        there.mkdir(parents=True)

        def dress(m: str, p: Any, im: Image.Image, palette: bool = False) -> None:
            looks[m] = f = slug(m)
            if p.blend == "opaque":
                im = im.convert("RGB")
            (there / f"{f}.vtf").write_bytes(vtf(im, palette=palette))
            bumps = None if palette else normal(p)
            if bumps is not None:
                (there / f"{f}_normal.vtf").write_bytes(vtf(bumps, 1024, True))
            (there / f"{f}.vmt").write_text(_material(f, p, pics, bumps is not None), encoding="utf-8")

        for p in prims:
            if p.material_name in plain:
                continue
            other_formats._stopped(stop)
            im = plain[p.material_name] = texture(p)
            if p.material_name not in painted:
                dress(p.material_name, p, other_formats.times(im, p.base_color) if im else Image.new("RGB", (4, 4), tuple(int(255 * min(1, max(0, c)) ** (1 / 2.2)) for c in p.base_color[:3])))
        qc = [f'$modelname "{FOLDER}/{key}.mdl"', f'$cdmaterials "{pics}"', f"$scale {SCALE}", '$surfaceprop "flesh"', "$origin 0 0 0 -90"]
        moves: list[str] = []
        done: list[str] = []
        if not clips:
            motions, clips = [(rest, 30.0, True)], [("rest", None)]
        for (n, _m), (w, fps, loop) in zip(clips, motions):
            other_formats._stopped(stop)
            n = base = slug(n)[:60]
            i = 2
            while n in done:
                n, i = f"{base}_{i}", i + 1
            done.append(n)
            (src / f"a_{n}.smd").write_text(head + other_formats._frames(w if w is rest else w[:, keep], up), encoding="utf-8")
            moves.append(f'$sequence "{n}" "a_{n}.smd" fps {fps:g}' + (" loop" if loop else ""))
        made = game / "models" / FOLDER / f"{key}.mdl"
        points, thinned = POINTS, 0.0
        for last in (False, False, True):
            light, thinned = _light(asset, stop, points)
            light, new = other_formats.painted(light, plain)
            for m, (p, im, palette) in new.items():
                dress(m, p, im, palette)
            bodies = []
            for n, part in _pieces(light):
                other_formats._stopped(stop)
                (src / f"{n}.smd").write_text(head + other_formats._frames(rest, up) + _mesh(part, home, slot, looks), encoding="utf-8")
                bodies.append(f'$body "{n}" "{n}.smd"')
            (src / "model.qc").write_text("\n".join(qc + bodies + moves) + "\n", encoding="utf-8")
            step("compiling")
            made.unlink(missing_ok=True)
            log = _run(tool, game, src / "model.qc", stop)
            sizes = re.findall(r"^\s*total\s+(\d+) bytes", log, re.M)
            count = int(sizes[-1]) // 64 if sizes else 0
            if count <= MOST or last:
                break
            points = int(points * (MOST - 1500) / count)
        if not made.exists() or not made.with_suffix(".vvd").exists() or count > MOST:
            why = next((x.strip() for x in log.splitlines() if "ERROR" in x.upper()), "It closed without saying why.")
            raise _err(f"Valve's model compiler could not make {name}.\n{why[:300]}")
        step("saving")
        files = [f.relative_to(game).as_posix() for sub in ("models", "materials") for f in sorted((game / sub).rglob("*")) if f.is_file()]
        for f in files:
            to = out / f
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(game / f, to.with_name(to.name + ".new"))
        for f in files:
            os.replace((out / f).with_name((out / f).name + ".new"), out / f)
    return {"files": files, "merged": merged, "bones": len(keep), "sequences": done, "thinned": thinned, "log": log}


def _run(tool: Path, game: Path, qc: Path, stop: threading.Event | None) -> str:
    log = qc.with_name("log.txt")
    with open(log, "wb") as f:
        try:
            r = subprocess.Popen([str(tool), "-game", str(game), "-nop4", "-nox360", str(qc)], stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=qc.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            raise _err(f"Valve's model compiler did not start. ({exc})") from None
        while r.poll() is None:
            if stop is not None and stop.is_set():
                r.kill()
                r.wait()
                raise blender_link.Stopped("Stopped.")
            time.sleep(0.05)
    return log.read_text(encoding="utf-8", errors="replace")


def _line(info: Path) -> tuple[bytes, list[bytes], int, int]:
    """(what ends a line, the lines, where the search paths end, the line of our folder or -1) of SFM's gameinfo.txt."""
    raw = info.read_bytes()
    end = b"\r\n" if b"\r\n" in raw else b"\n"
    lines = raw.split(end)
    bare = [re.sub(rb"//.*", b"", x).strip() for x in lines]
    start = next((i for i, x in enumerate(bare) if re.match(rb'"?searchpaths"?\s*\{?$', x, re.I)), None)
    close = next((i for i in range(start + 1, len(bare)) if bare[i].startswith(b"}")), None) if start is not None else None
    if close is None:
        raise _err("The list of folders in SFM's file gameinfo.txt could not be read, so nothing was changed there.")
    mine = next((i for i in range(start, close) if re.match(rb'"?game"?\s+"?' + FOLDER.encode() + rb'"?$', bare[i], re.I)), -1)
    return end, lines, close, mine


def _write(info: Path, data: bytes) -> None:
    tmp = info.with_name(info.name + ".new")
    tmp.write_bytes(data)
    os.replace(tmp, info)


def mount(sfm: Path) -> None:
    """SFM looks into the studio's folder from its next start on. Its list as it was is kept next to it."""
    info = sfm / "game" / "usermod" / "gameinfo.txt"
    if not info.is_file():
        raise _err("Start Source Filmmaker once, so that it makes its folders. Then try again.")
    end, lines, close, mine = _line(info)
    if mine >= 0:
        return
    old = info.with_name("gameinfo.before_deadlock_studio.txt")
    if not old.exists():
        shutil.copy2(info, old)
    _write(info, end.join([*lines[:close], b"\t\t\tGame\t\t\t\t" + FOLDER.encode(), *lines[close:]]))


def note(sfm: Path) -> dict[str, list[str]]:
    """{hero: files} that the studio put there."""
    try:
        d = json.loads((sfm / "game" / FOLDER / NOTE).read_text(encoding="utf-8"))
        return {str(k): [str(x) for x in v] for k, v in d.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def remember(sfm: Path, hero: str, files: list[str]) -> None:
    root = sfm / "game" / FOLDER
    have = note(sfm)
    for f in set(have.get(hero, [])) - set(files):
        _gone(root, f)
    root.mkdir(parents=True, exist_ok=True)
    _write(root / NOTE, json.dumps({**have, hero: files}, indent=1).encode())


def _gone(root: Path, f: str) -> None:
    p = (root / f).resolve()
    if root.resolve() in p.parents:
        p.unlink(missing_ok=True)
        for d in p.parents:
            if d == root.resolve() or any(d.iterdir()):
                break
            d.rmdir()


def remove(sfm: Path) -> list[str]:
    """Takes out what the studio put into SFM, and nothing else. Gives the heroes that were there."""
    root, have = sfm / "game" / FOLDER, note(sfm)
    for files in have.values():
        for f in files:
            _gone(root, f)
    (root / NOTE).unlink(missing_ok=True)
    if root.is_dir() and any(root.iterdir()):
        return list(have)
    if root.is_dir():
        root.rmdir()
    info = sfm / "game" / "usermod" / "gameinfo.txt"
    if info.is_file():
        end, lines, _close, mine = _line(info)
        if mine >= 0:
            _write(info, end.join(lines[:mine] + lines[mine + 1:]))
        old = info.with_name("gameinfo.before_deadlock_studio.txt")
        if old.exists() and old.read_bytes() == info.read_bytes():
            old.unlink()
    return list(have)
