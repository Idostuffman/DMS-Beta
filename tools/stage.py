"""The light of a Deadlock map as a small folder for the Deadlock panel in Blender: `stage.json` and the sky as a picture."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import tempfile
import threading
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from tools import world

V = 2
PLACES = {**{k: v for k, v in world.PLACES.items()}, "sandbox": ("Sandbox", world.SANDBOX)}
WIDE = 2048
WANTED = ("light_environment", "env_sky", "env_cubemap_fog", "env_gradient_fog", "post_processing_volume", "env_combined_light_probe_volume", "info_team_spawn")
TONE = {"bias": "ExposureBias", "shoulder": "ShoulderStrength", "linear": "LinearStrength", "angle": "LinearAngle", "toe": "ToeStrength", "num": "ToeNum", "denom": "ToeDenom", "white": "WhitePoint"}
FAR = 4000.0
_LOCK = threading.Lock()


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _late(place: str, what: str) -> Exception:
    return _err(f"The {what} of the {PLACES[place][0]} could not be read.\nIf Steam is updating Deadlock, wait until it is done and try again.")


def linear(c: Any) -> np.ndarray:
    """Colours from 0 to 1 as light."""
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4)


def curve(x: Any, tone: dict[str, float], stops: float = 0.0) -> np.ndarray:
    """What the game makes of light, 0 to 1 and still linear. Measured on pictures from the game with a sky of known colours."""
    def f(v: Any) -> Any:
        a, b, c, d, e, g = (tone[k] for k in ("shoulder", "linear", "angle", "toe", "num", "denom"))
        return (v * (a * v + c * b) + d * e) / (v * (a * v + b) + d * g) - e / g
    return np.clip(f(np.maximum(np.asarray(x, float), 0) * 2 ** (tone["bias"] + stops)) / f(tone["white"]), 0, 1)


def _entities(game: Any, place: str) -> list[dict[str, str]]:
    m = PLACES[place][1]
    pak = Path(game.pak).parent / "maps" / f"{m}.vpk"
    if not pak.exists():
        raise _err(f"This Deadlock version has no map for the {PLACES[place][0]}.")
    with tempfile.TemporaryDirectory(dir=game.cache) as tmp:
        game._cli("-i", str(pak), "-f", f"maps/{m}/entities/default_ents.vents_c", "-o", tmp + "/", "-d", "-q")
        text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in Path(tmp).rglob("*") if f.is_file())
    out = []
    for block in re.split(r"^====\d+====$", text, flags=re.M):
        kind = re.search(r'^classname\s+"([^"]+)"', block, re.M)
        if kind and kind[1] in WANTED:
            out.append({k: re.sub(r'^resource_name:', "", v.strip()).strip('"') for k, v in re.findall(r"^(\S+)[ \t]+(.*)$", block, re.M)})
    return out


def _nums(e: dict[str, str], key: str, std: tuple[float, ...]) -> list[float]:
    got = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", e.get(key, ""))]
    return got if len(got) == len(std) and "nan" not in e.get(key, "") else list(std)


def _num(e: dict[str, str], key: str, std: float) -> float:
    return _nums(e, key, (std,))[0]


def _on(e: dict[str, str]) -> bool:
    return e.get("StartDisabled", "false") not in ("true", "1") and e.get("enabled", "true") not in ("false", "0")


def _color(e: dict[str, str], key: str) -> np.ndarray:
    return linear(np.array(_nums(e, key, (255, 255, 255))) / 255)


def _sun(e: dict[str, str]) -> dict[str, Any]:
    pitch, yaw, _roll = np.radians(_nums(e, "angles", (50, 0, 0)))
    at = -np.array([np.cos(pitch) * np.cos(yaw), np.cos(pitch) * np.sin(yaw), -np.sin(pitch)])
    return {"from": at.tolist(), "turn": float(np.degrees(np.arctan2(at[1], at[0]))), "height": float(np.degrees(np.arcsin(at[2]))), "color": _color(e, "color").tolist(),
            "strength": 2 ** _num(e, "brightness", 0) * _num(e, "brightnessscale", 1) if e and _on(e) else 0.0,
            "size": _num(e, "angulardiameter", 1)}


def _fog(ents: list[dict[str, str]], height: float) -> dict[str, Any]:
    """The fog that is seen the most where the players stand. Without a colour of its own it takes that of the sky."""
    got = []
    for e in ents:
        kind = {"env_cubemap_fog": "cubemapfog", "env_gradient_fog": "fog"}.get(e["classname"])
        if not kind or not _on(e):
            continue
        a, b, most, color = _num(e, kind + ("startdistance" if kind == "cubemapfog" else "start"), 0), _num(e, kind + ("enddistance" if kind == "cubemapfog" else "end"), 0), 1.0, None
        if kind == "fog":
            low, high = _num(e, "fogstartheight", 0), _num(e, "fogendheight", 0)
            up = min(1.0, max(0.0, (height - low) / (high - low))) if high != low else 0.0
            most = min(1.0, _num(e, "fogmaxopacity", 1)) * (1 - up) ** max(_num(e, "fogverticalexponent", 1), 0.01)
            color = (_color(e, "fogcolor") * _num(e, "fogstrength", 1)).tolist()
        if b > a:
            got.append({"start": a, "end": b, "falloff": _num(e, kind + "falloffexponent", 1), "most": most, "color": color})
    return max(got, key=lambda f: f["most"] * max(0.0, min(1.0, (FAR - f["start"]) / (f["end"] - f["start"]))) ** f["falloff"], default={})


def _room(game: Any, place: str, ents: list[dict[str, str]], at: list[float]) -> np.ndarray | None:
    """How bright it is all around where the players stand, from the picture the game keeps of that room for its reflections."""
    best = None
    for e in ents:
        if e["classname"] == "env_combined_light_probe_volume" and "cubemaptexture" in e:
            o, lo, hi = (np.array(_nums(e, k, (0, 0, 0))) for k in ("origin", "box_mins", "box_maxs"))
            if (at >= o + lo).all() and (at <= o + hi).all() and (best is None or np.prod(hi - lo) < best[0]):
                best = np.prod(hi - lo), int(_num(e, "array_index", 0)), e["cubemaptexture"]
    if best is None:
        return None
    text = game._cli("-i", str(Path(game.pak).parent / "maps" / f"{PLACES[place][1]}.vpk"), "-f", best[2] + "_c", "-b", "DATA")
    got = re.search(r"\d+ coefficients:([^\]]*)\]", text)
    c = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", got[1])] if got else []
    c = c[27 * best[1]:27 * best[1] + 27]
    return np.array(c[::9]) * 0.282095 if len(c) == 27 else None


def _post(game: Any, place: str, volumes: list[dict[str, str]]) -> dict[str, Any]:
    vols = [e for e in volumes if _on(e) and e.get("postprocessing")]
    files = [e["postprocessing"] for e in vols]
    file = max(files, key=files.count, default="")
    if not file or file + "_c" not in game.files:
        raise _late(place, "colours")
    text = next((f.read_text(encoding="utf-8") for f in game.decompile(file + "_c").rglob("*.vpost")), "")
    val = lambda k, std=None: float(m[1]) if (m := re.search(rf"\bm_fl{k} = (-?[\d.]+(?:[eE][+-]?\d+)?)", text)) else std  # noqa: E731
    tone = {k: val(n) for k, n in TONE.items()}
    if None in tone.values() or not tone["denom"] or not tone["white"]:
        raise _late(place, "colours")
    wide = max(vols, key=lambda e: _num(e, "maxlogexposure", 0) - _num(e, "minlogexposure", 0))
    add = _num(wide, "exposurecompensation", 0)
    return {"tone": tone, "exposure": [_num(wide, "minlogexposure", 0) + add, _num(wide, "maxlogexposure", 0) + add], "bloom": {"strength": val("BloomStrength", 0.0), "threshold": val("BloomThreshold", 1.0)}}


def write_exr(a: np.ndarray) -> bytes:
    """A picture [height, width, rgb] with half floats, packed. `world.read_exr` reads it, and so does Blender."""
    h, w, _c = a.shape
    px = np.clip(np.nan_to_num(a), 0, 65000).astype("<f2")
    attr = lambda n, k, d: n.encode() + b"\0" + k.encode() + b"\0" + struct.pack("<i", len(d)) + d  # noqa: E731
    box = struct.pack("<4i", 0, 0, w - 1, h - 1)
    head = struct.pack("<2i", 20000630, 2) + attr("channels", "chlist", b"".join(c + b"\0" + struct.pack("<4i", 1, 0, 1, 1) for c in (b"B", b"G", b"R")) + b"\0") + attr("compression", "compression", b"\3")
    head += attr("dataWindow", "box2i", box) + attr("displayWindow", "box2i", box) + attr("lineOrder", "lineOrder", b"\0") + attr("pixelAspectRatio", "float", struct.pack("<f", 1))
    head += attr("screenWindowCenter", "v2f", struct.pack("<2f", 0, 0)) + attr("screenWindowWidth", "float", struct.pack("<f", 1)) + b"\0"
    parts = []
    for y in range(0, h, 16):
        raw = np.frombuffer(px[y:y + 16, :, ::-1].transpose(0, 2, 1).tobytes(), np.uint8)
        b = np.concatenate([raw[0::2], raw[1::2]]).astype(np.int16)
        b[1:] = b[1:] - b[:-1] + 128
        data = zlib.compress(b.astype(np.uint8).tobytes(), 6)
        parts.append(struct.pack("<2i", y, min(len(data), len(raw))) + (data if len(data) < len(raw) else raw.tobytes()))
    at = np.cumsum([len(head) + 8 * len(parts)] + [len(p) for p in parts[:-1]])
    return head + at.astype("<u8").tobytes() + b"".join(parts)


def _picture(game: Any, place: str, vmat: str) -> tuple[np.ndarray, float, float]:
    """(the sky as light, stops it is brighter by, stops only what is seen of it is brighter by)"""
    from PIL import Image
    if vmat + "_c" not in game.files:
        raise _late(place, "sky")
    src = game.decompile(vmat + "_c")
    text = next((f.read_text(encoding="utf-8") for f in src.rglob("*.vmat")), "")
    pic = re.search(r'"SkyTexture"\s+"([^"]+)"', text)
    f = src / pic[1] if pic else None
    if f is None or not f.is_file():
        raise _late(place, "sky")
    if f.suffix.lower() == ".exr":
        try:
            a = world.read_exr(f.read_bytes())
        except (ValueError, KeyError, IndexError, struct.error, zlib.error):
            raise _late(place, "sky") from None
    else:
        a = linear(np.asarray(Image.open(f).convert("RGB"), np.float32) / 255)
    a = np.nan_to_num(a, posinf=65000).clip(0, 65000)
    n = -(-a.shape[1] // WIDE)
    h, w = a.shape[0] // n, a.shape[1] // n
    a = a[:h * n, :w * n].reshape(h, n, w, n, 3).mean((1, 3))
    stops = [float(m[1]) if (m := re.search(rf'"{k}"\s+"(-?[\d.]+)"', text)) else 0.0 for k in ("g_flBrightnessExposureBias", "g_flRenderOnlyExposureBias")]
    return a, stops[0], stops[1]


def _around(a: np.ndarray, low: float = -90, high: float = 90) -> np.ndarray:
    """The average colour of a sky between two heights in degrees."""
    up = 90 - (np.arange(len(a)) + 0.5) / len(a) * 180
    w = np.cos(np.radians(up)) * ((up >= low) & (up <= high))
    return (a.mean(1) * w[:, None]).sum(0) / w.sum()


def _lamps(game: Any, place: str, at: np.ndarray) -> list[dict[str, Any]]:
    """The Hideout's own room lamps near the spawn, relative to `at`."""
    if place != "hideout":
        return []
    import modkit
    from tools import map_ents
    pak = Path(game.pak).parent / "maps" / f"{PLACES[place][1]}.vpk"
    raw = modkit.read_vpk(pak).get(f"maps/{PLACES[place][1]}/entities/default_ents.vents_c")
    if not raw:
        return []
    scored = []
    for l in map_ents.read_lamps(raw):
        if not (l["baked"] or l["live"]) or l["strength"] <= 0:
            continue
        dist = float(np.linalg.norm(np.array(l["at"]) - at))
        if dist <= 750.0 and dist <= max(float(l["range"]), 600.0):
            scored.append((float(l["strength"]) / max(dist, 40.0) ** 2, l))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _score, l in scored[:12]:
        item = {k: l[k] for k in ("kind", "forward", "left", "up", "color", "strength", "range")}
        item["at"] = (np.array(l["at"]) - at).tolist()
        for k in ("outer", "inner", "barn"):
            if k in l:
                item[k] = l[k]
        out.append(item)
    return out


def _write(game: Any, place: str, out: Path) -> None:
    ents = _entities(game, place)
    kind = lambda k: [e for e in ents if e["classname"] == k]  # noqa: E731
    lamp = next((e for e in kind("light_environment") if _on(e)), {})
    skies = [e for e in kind("env_sky") if e.get("skyname")]
    if not skies:
        raise _late(place, "sky")
    lights = next((e for e in skies if lamp.get("skytexture") and e.get("targetname") == lamp["skytexture"]), None)
    seen = next((e for e in skies if e is not lights and _on(e)), skies[0])
    spawns = [_nums(e, "origin", (0, 0, 0)) for e in kind("info_team_spawn")] or [_nums(seen, "origin", (0, 0, 0))]
    at = np.array(spawns[0])

    sky, both, only = _picture(game, place, seen["skyname"])
    sky = sky * _color(seen, "tint_color") * _num(seen, "brightnessscale", 1) * 2 ** both
    other = seen.get("sky_lightingonly_name") or (lights or seen)["skyname"]
    lit, own = sky, lights is not None and lights["skyname"] == other
    tint = _color(lights, "tint_color") * _num(lights, "brightnessscale", 1) if own else _color(seen, "lighting_only_tint_color") if seen.get("sky_lightingonly_name") else None
    if other != seen["skyname"] or own and not np.allclose(tint, _color(seen, "tint_color") * _num(seen, "brightnessscale", 1)):
        lit, more, _only = _picture(game, place, other)
        lit = lit * (1 if tint is None else tint) * 2 ** more
    light = 2 ** _num(lamp, "skytexturescale", 0)
    if lights is None and (room := _room(game, place, ents, at)) is not None:
        grey = np.array([0.2126, 0.7152, 0.0722])
        light = float(np.clip(room @ grey / max(_around(lit) @ grey, 1e-6), 0.1, 20))

    fog = _fog(ents, float(at[2]))
    if fog and fog["color"] is None:
        fog["color"] = (_around(sky, -5, 20) * 2 ** only).tolist()
    d = {"v": V, "place": place, "name": PLACES[place][0], "game": game.version(), "sun": _sun(lamp), "sky": {"file": "sky.exr", "show": 2 ** only, "light": light}, "lamps": _lamps(game, place, at), "fog": fog, **_post(game, place, kind("post_processing_volume"))}
    (out / "sky.exr").write_bytes(write_exr(sky))
    if lit is not sky:
        (out / "light.exr").write_bytes(write_exr(lit))
        d["sky"]["light_file"] = "light.exr"
    (out / "stage.json").write_text(json.dumps(d, indent=1), encoding="utf-8")


def _kept(game: Any, place: str) -> Path:
    """The finished folder for this version of the game and of the map, which Steam may update alone."""
    pak = Path(game.pak).parent / "maps" / f"{PLACES[place][1]}.vpk"
    if not pak.exists():
        raise _err(f"This Deadlock version has no map for the {PLACES[place][0]}.")
    st = pak.stat()
    out = game.cache / "stage" / f"{place}_{V}_{zlib.crc32(repr((st.st_size, st.st_mtime_ns)).encode()):08x}"
    with _LOCK:
        if not (out / "stage.json").is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(prefix="new_", dir=out.parent))
            try:
                _write(game, place, tmp)
                shutil.rmtree(out, ignore_errors=True)
                try:
                    os.replace(tmp, out)
                except OSError:
                    if not (out / "stage.json").is_file():
                        raise
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return out


def make(game: Any, place: str, folder: Path | str) -> Path:
    """Writes the light of a place, one of PLACES, into that folder and returns it. `stage.json` comes last, so a folder that has it is whole."""
    if place not in PLACES:
        raise _err("Deadlock Modding Studio doesn't know this map.")
    try:
        src, out = _kept(game, place), Path(folder)
        sizes = lambda d: {f.name: f.stat().st_size for f in d.iterdir() if f.suffix != ".part"}  # noqa: E731
        if (out / "stage.json").is_file() and sizes(out) == sizes(src) and (out / "stage.json").read_bytes() == (src / "stage.json").read_bytes():
            return out
        out.mkdir(parents=True, exist_ok=True)
        (out / "stage.json").unlink(missing_ok=True)
        for f in sorted(src.iterdir(), key=lambda f: f.name == "stage.json"):
            part = out / f"{f.name}.{os.getpid()}.part"
            shutil.copyfile(f, part)
            os.replace(part, out / f.name)
        if not (src / "light.exr").exists():
            (out / "light.exr").unlink(missing_ok=True)
    except OSError as exc:
        raise _err(f"The light of the {PLACES[place][0]} could not be written.\n({exc})") from None
    return out
